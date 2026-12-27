"""Core symbol-target model, lexical lookup, and semantic target helpers.

Shared by `symbol_resolver`, `reference_collector`, and `rename_provider`.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, override

from pygls.uris import from_fs_path, to_fs_path

from sapphire.lsp.workspace_store import normalize_uri
from sapphire.parser.ast import (
  ASTNode,
  EnumDeclNode,
  ExportSpecifierNode,
  FuncDeclNode,
  ImplBlockNode,
  ImplMemberNode,
  LambdaParamNode,
  ProgramNode,
  SourceSpan,
  StructDeclNode,
  TraitDeclNode,
  TraitMemberNode,
  VarDeclNode,
)
from sapphire.parser.ast_walker import ScopedASTWalker, iter_child_nodes
from sapphire.semantics.module_resolver import find_sapphire_lib_dir
from sapphire.semantics.symbol_table import (
  ModuleSymbol,
  OptionalType,
  RefType,
  SharedRefType,
  StructMethod,
  StructType,
  Symbol,
  TraitType,
  Type,
)

# Keywords, primitive types, and special dunders that cannot be renamed or used
# as a target identifier name.
SAPPHIRE_KEYWORDS: frozenset[str] = frozenset(
  {
    "enum",
    "proto",
    "let",
    "var",
    "func",
    "struct",
    "impl",
    "trait",
    "for",
    "in",
    "static",
    "clone",
    "move",
    "copy",
    "if",
    "else",
    "guard",
    "while",
    "break",
    "continue",
    "none",
    "return",
    "match",
    "yield",
    "true",
    "false",
    "self",
    "import",
    "export",
    "as",
    "__init__",
    "__proto__",
    "int",
    "float",
    "bool",
  }
)

RESERVED_SPECIAL_NAMES: frozenset[str] = frozenset(
  {"__del__", "__copy__", "_", "void"}
)

BUILTIN_TYPE_NAMES: frozenset[str] = frozenset(
  {
    "String",
    "Array",
    "Map",
    "Arena",
    "Ref",
    "SharedRef",
    "WeakRef",
    "Coroutine",
    "Dynamic",
  }
)

NON_RENAMEABLE_NAMES: frozenset[str] = (
  SAPPHIRE_KEYWORDS | RESERVED_SPECIAL_NAMES | BUILTIN_TYPE_NAMES
)


class SymbolKind(StrEnum):
  """Canonical categories of renameable Sapphire symbols."""

  LOCAL_VAR = "local_var"
  PARAMETER = "parameter"
  LAMBDA_PARAM = "lambda_param"
  TYPE_PARAM = "type_param"
  IMPORT_ALIAS = "import_alias"
  GLOBAL_VAR = "global_var"
  FUNCTION = "function"
  STRUCT = "struct"
  ENUM = "enum"
  TRAIT = "trait"
  STRUCT_FIELD = "struct_field"
  STRUCT_METHOD = "struct_method"
  TRAIT_METHOD = "trait_method"
  ENUM_MEMBER = "enum_member"
  EXPORT_ALIAS = "export_alias"


@dataclass(frozen=True, slots=True)
class SymbolTarget:
  """Canonical description of a renameable symbol under the cursor."""

  kind: SymbolKind
  name: str
  defining_uri: str
  decl_node: ASTNode
  cursor_span: SourceSpan
  owner_name: str | None = None
  owner_decl: ASTNode | None = None
  enclosing_type_name: str | None = None


def targets_match(candidate: SymbolTarget | None, target: SymbolTarget) -> bool:
  """Returns True when *candidate* refers to the same canonical symbol."""
  if candidate is None or candidate.kind != target.kind:
    return False
  return (
    candidate.name == target.name
    and candidate.defining_uri == target.defining_uri
    and candidate.owner_name == target.owner_name
    and candidate.enclosing_type_name == target.enclosing_type_name
  )


def has_extern_annotation(node: ASTNode) -> bool:
  """Returns True when *node* carries an `@extern` FFI binding annotation."""
  annotations = getattr(node, "annotations", None)
  if not isinstance(annotations, list):
    return False
  return any(getattr(ann, "name", None) == "extern" for ann in annotations)


def workspace_root_paths(ls: Any) -> list[Path]:
  """Collects resolved filesystem root Paths from the LSP workspace."""
  workspace = getattr(ls, "workspace", None)
  if workspace is None:
    return []
  roots: list[Path] = []
  folders = getattr(workspace, "folders", None)
  if isinstance(folders, dict):
    for folder_uri in folders:
      if isinstance(folder_uri, str) and folder_uri.startswith("file://"):
        fs_path = to_fs_path(folder_uri)
        if fs_path:
          roots.append(Path(fs_path).resolve())
  root_uri = getattr(workspace, "root_uri", None)
  if isinstance(root_uri, str) and root_uri.startswith("file://"):
    fs_path = to_fs_path(root_uri)
    if fs_path:
      root_path = Path(fs_path).resolve()
      if root_path not in roots:
        roots.append(root_path)
  return roots


def is_readonly_uri(
  ls: Any, uri: str, *, request_uri: str | None = None
) -> bool:
  """Returns True if *uri* points into bundled stdlib or outside workspace."""
  if not uri or uri.startswith("untitled:") or not uri.startswith("file://"):
    return False
  fs_path = to_fs_path(uri)
  if not fs_path:
    return False
  resolved = Path(fs_path).resolve()

  lib_dir = find_sapphire_lib_dir()
  if lib_dir and resolved.is_relative_to(Path(lib_dir).resolve()):
    return True

  # When workspace roots exist, allow files inside any root, currently open
  # buffers, or siblings of the open requesting file (for ad-hoc directories).
  roots = workspace_root_paths(ls)
  if not roots:
    return False
  if any(resolved.is_relative_to(root) for root in roots):
    return False
  if ls.store.is_open(uri):
    return False
  if request_uri and request_uri.startswith("file://"):
    req_fs = to_fs_path(request_uri)
    if req_fs:
      req_parent = Path(req_fs).resolve().parent
      if req_parent != req_parent.parent and resolved.is_relative_to(
        req_parent
      ):
        return False
  return True


def _span_contains_point(node: ASTNode, line: int, col: int) -> bool:
  if node.start_line is None or node.end_line is None:
    return False
  if not (node.start_line <= line <= node.end_line):
    return False
  if (
    node.start_column is not None
    and line == node.start_line
    and col < node.start_column
  ):
    return False
  return not (
    node.end_column is not None
    and line == node.end_line
    and col >= node.end_column
  )


def find_node_path_at_position(
  root: ASTNode, line: int, col: int
) -> list[ASTNode]:
  """Returns the AST ancestor chain from *root* to the innermost node at
  (1-based *line*, 0-based *col*).
  """
  if not _span_contains_point(root, line, col):
    return []
  for child in iter_child_nodes(root):
    sub = find_node_path_at_position(child, line, col)
    if sub:
      return [root, *sub]
  return [root]


def unwrap_receiver_type(typ: Type | None) -> Type | None:
  """Strips `OptionalType`, `RefType`, and `SharedRefType` wrappers."""
  cur = typ
  while isinstance(cur, OptionalType | RefType | SharedRefType):
    cur = cur.base_type if isinstance(cur, OptionalType) else cur.inner_type
  return cur


@dataclass(slots=True)
class LocalBinding:
  """Lexical binding recorded during a scoped AST walk."""

  kind: SymbolKind
  name: str
  decl_node: ASTNode
  owner_decl: ASTNode | None
  enclosing_type_name: str | None = None


class _LocalLookupWalker(ScopedASTWalker[list[dict[str, LocalBinding]]]):
  """Resolves the exact lexically-visible local binding for a target AST node.
  """

  def __init__(self, target: ASTNode, name: str) -> None:
    self._target = target
    self._name = name
    self.found: LocalBinding | None = None

  @override
  def snapshot_scope(
    self, state: list[dict[str, LocalBinding]]
  ) -> list[dict[str, LocalBinding]]:
    return [dict(frame) for frame in state]

  @override
  def restore_scope(
    self,
    state: list[dict[str, LocalBinding]],
    saved: list[dict[str, LocalBinding]],
  ) -> None:
    state[:] = saved

  @override
  def bind_name(
    self,
    state: list[dict[str, LocalBinding]],
    name: str,
    *,
    node: ASTNode | None = None,
  ) -> None:
    if node is None or not name:
      return
    kind = (
      SymbolKind.LAMBDA_PARAM
      if isinstance(node, LambdaParamNode)
      else SymbolKind.LOCAL_VAR
    )
    state[-1][name] = LocalBinding(
      kind=kind, name=name, decl_node=node, owner_decl=None
    )

  @override
  def visit_node(
    self, node: ASTNode, state: list[dict[str, LocalBinding]]
  ) -> None:
    if self.found is not None:
      return
    if node is self._target:
      for frame in reversed(state):
        if self._name in frame:
          self.found = frame[self._name]
          return
      return
    self.walk_children(node, state)


def find_local_binding_for_node(
  path: list[ASTNode], target: ASTNode, name: str
) -> LocalBinding | None:
  """Finds the lexically-bound local/param/lambda-param visible at *target*."""
  enclosing_fn: FuncDeclNode | TraitMemberNode | None = None
  for anc in reversed(path):
    if isinstance(anc, FuncDeclNode | TraitMemberNode):
      enclosing_fn = anc
      break
  if enclosing_fn is None:
    return None

  enclosing_type_name: str | None = None
  for anc in reversed(path):
    if isinstance(anc, ImplBlockNode):
      enclosing_type_name = anc.trait_name or anc.struct_name
      break
    if isinstance(anc, TraitDeclNode):
      enclosing_type_name = anc.name
      break

  param_frame: dict[str, LocalBinding] = {}
  for param in enclosing_fn.parameters:
    if param.name and param.name != "self":
      param_frame[param.name] = LocalBinding(
        kind=SymbolKind.PARAMETER,
        name=param.name,
        decl_node=param,
        owner_decl=enclosing_fn,
        enclosing_type_name=enclosing_type_name,
      )
  state: list[dict[str, LocalBinding]] = [param_frame, {}]
  walker = _LocalLookupWalker(target, name)
  if enclosing_fn.body is not None:
    walker.walk(enclosing_fn.body.statements, state)
  if walker.found is None and isinstance(enclosing_fn, FuncDeclNode):
    walker.walk(enclosing_fn.base_initializers, state)
  return walker.found


def extract_decl_ast(sym: Symbol | Type | None) -> ASTNode | None:
  """Extracts the declaring ASTNode from a semantic Symbol or Type."""
  if isinstance(sym, Symbol):
    if sym.ast_decl is not None:
      return sym.ast_decl
    if sym.symbol_type is not None:
      return sym.symbol_type.ast_decl
    return None
  return sym.ast_decl if isinstance(sym, Type) else None


def _ast_contains_decl(ast_node: ProgramNode, target: ASTNode) -> bool:
  for decl in ast_node.declarations:
    if decl is target:
      return True
    if isinstance(decl, StructDeclNode) and any(
      f is target for f in decl.fields
    ):
      return True
    if isinstance(decl, EnumDeclNode | TraitDeclNode) and any(
      m is target for m in decl.members
    ):
      return True
    if isinstance(decl, ImplBlockNode) and any(
      m.func_decl is target for m in decl.members
    ):
      return True
  if ast_node.export_block is not None and any(
    s is target for s in ast_node.export_block.specifiers
  ):
    return True
  return any(imp is target for imp in ast_node.imports)


def uri_for_decl(ls: Any, decl: ASTNode, fallback_uri: str) -> str:
  """Returns the canonical defining URI for *decl*."""
  if decl.file_uri:
    return normalize_uri(decl.file_uri)
  for cached_uri, cached_ast in ls.ast_cache.items():
    if _ast_contains_decl(cached_ast, decl):
      return normalize_uri(cached_ast.file_uri or cached_uri)
  return normalize_uri(fallback_uri)


def resolve_module_ast_and_uri(
  ls: Any, mod_sym: ModuleSymbol
) -> tuple[str | None, ProgramNode | None, Any | None]:
  """Returns `(normalized_uri, ast, sym_table)` for an imported module."""
  if not mod_sym.file_path:
    return None, None, None
  mod_uri = from_fs_path(str(Path(mod_sym.file_path).resolve()))
  if not mod_uri:
    return None, None, None
  norm = normalize_uri(mod_uri)
  return norm, ls.ast_cache.get(norm), ls.symbol_table_cache.get(norm)


def target_from_top_level_decl(
  ls: Any,
  decl: ASTNode,
  fallback_uri: str,
  cursor_span: SourceSpan,
  *,
  name_override: str | None = None,
) -> SymbolTarget | None:
  """Constructs a `SymbolTarget` for a top-level declaration node."""
  if has_extern_annotation(decl):
    return None
  defining_uri = uri_for_decl(ls, decl, fallback_uri)
  match decl:
    case StructDeclNode(name=name):
      kind = SymbolKind.STRUCT
    case EnumDeclNode(name=name):
      kind = SymbolKind.ENUM
    case TraitDeclNode(name=name):
      kind = SymbolKind.TRAIT
    case FuncDeclNode(name=name):
      kind = SymbolKind.FUNCTION
    case VarDeclNode():
      name = name_override or decl.name
      kind = SymbolKind.GLOBAL_VAR
    case ExportSpecifierNode(alias=alias) if alias:
      name = alias
      kind = SymbolKind.EXPORT_ALIAS
    case _:
      return None
  if not name or name in NON_RENAMEABLE_NAMES:
    return None
  return SymbolTarget(
    kind=kind,
    name=name,
    defining_uri=defining_uri,
    decl_node=decl,
    cursor_span=cursor_span,
  )


def resolve_module_export_target(
  ls: Any,
  mod_sym: ModuleSymbol,
  member_name: str,
  cursor_span: SourceSpan,
) -> SymbolTarget | None:
  """Resolves `mod.member_name` to its canonical `SymbolTarget`."""
  mod_uri, mod_ast, mod_sym_table = resolve_module_ast_and_uri(ls, mod_sym)
  if mod_uri is None:
    return None

  # Check explicit export block first so `export { Foo as Bar }` resolves
  # external `mod.Bar` to the export alias rather than internal `Foo`.
  if mod_ast is not None and mod_ast.export_block is not None:
    for spec in mod_ast.export_block.specifiers:
      if spec.exported_name != member_name:
        continue
      if spec.alias:
        return SymbolTarget(
          kind=SymbolKind.EXPORT_ALIAS,
          name=spec.alias,
          defining_uri=mod_uri,
          decl_node=spec,
          cursor_span=cursor_span,
        )
      if spec.module_prefix and mod_sym_table is not None:
        sub_mod = mod_sym_table.lookup(spec.module_prefix)
        if isinstance(sub_mod, ModuleSymbol):
          return resolve_module_export_target(
            ls, sub_mod, spec.symbol, cursor_span
          )
      break

  decl = extract_decl_ast(mod_sym.lookup_export(member_name))
  if decl is None and mod_sym_table is not None:
    fallback = mod_sym_table.lookup(member_name) or mod_sym_table.lookup_type(
      member_name
    )
    decl = extract_decl_ast(fallback)
  if decl is None:
    return None
  return target_from_top_level_decl(
    ls, decl, mod_uri, cursor_span, name_override=member_name
  )


def _lookup_trait_for_struct(
  ls: Any, struct_type: StructType, trait_name: str, sym_table: Any
) -> TraitType | None:
  """Resolves *trait_name* implemented by *struct_type*, including cross-file
  module-qualified impl blocks (`impl mod.Trait for Struct`).
  """
  direct = sym_table.lookup_type(trait_name)
  if isinstance(direct, TraitType):
    return direct

  # Check the struct's defining module for `impl mod.Trait for Struct` so
  # module-qualified trait impls resolve accurately even when the caller did
  # not import the trait directly.
  struct_decl = struct_type.ast_decl
  if struct_decl is not None:
    def_uri = uri_for_decl(ls, struct_decl, "")
    def_ast = ls.ast_cache.get(def_uri) if def_uri else None
    def_sym = ls.symbol_table_cache.get(def_uri) if def_uri else None
    if isinstance(def_ast, ProgramNode) and def_sym is not None:
      for decl in def_ast.declarations:
        if (
          isinstance(decl, ImplBlockNode)
          and decl.struct_name == struct_type.name
          and decl.trait_name
        ):
          resolved = _lookup_qualified_trait(def_sym, decl.trait_name)
          if isinstance(resolved, TraitType) and resolved.name == trait_name:
            return resolved

  # Fall back to cached symbol tables in the workspace.
  for cached_sym in ls.symbol_table_cache.values():
    cand = cached_sym.lookup_type(trait_name)
    if isinstance(cand, TraitType):
      return cand
  return None


def _lookup_qualified_trait(sym_table: Any, name: str) -> TraitType | None:
  if "." in name:
    mod_name, sym_name = name.split(".", 1)
    mod_sym = sym_table.lookup(mod_name)
    if isinstance(mod_sym, ModuleSymbol):
      exp = mod_sym.lookup_export(sym_name)
      if isinstance(exp, TraitType):
        return exp
      if isinstance(exp, Symbol) and isinstance(exp.symbol_type, TraitType):
        return exp.symbol_type
  typ = sym_table.lookup_type(name)
  return typ if isinstance(typ, TraitType) else None


def resolve_trait_method_for_struct(
  ls: Any,
  struct_type: StructType,
  method_name: str,
  sym_table: Any,
  fallback_uri: str,
  cursor_span: SourceSpan,
) -> SymbolTarget | None:
  """Returns the `TRAIT_METHOD` target if *struct_type* implements a trait
  declaring *method_name*, keeping trait and impl methods synchronized.
  """
  for trait_name in getattr(struct_type, "implemented_traits", ()):
    trait_type = _lookup_trait_for_struct(
      ls, struct_type, trait_name, sym_table
    )
    if not isinstance(trait_type, TraitType) or not isinstance(
      trait_type.ast_decl, TraitDeclNode
    ):
      continue
    for member in trait_type.ast_decl.members:
      if member.name == method_name:
        return SymbolTarget(
          kind=SymbolKind.TRAIT_METHOD,
          name=method_name,
          defining_uri=uri_for_decl(ls, trait_type.ast_decl, fallback_uri),
          decl_node=member,
          cursor_span=cursor_span,
          owner_name=trait_type.ast_decl.name,
          owner_decl=trait_type.ast_decl,
        )
  return None


def _iter_parent_structs(
  struct_type: StructType, sym_table: Any
) -> list[StructType]:
  """Returns parent `StructType`s using resolved `parent_types` first."""
  parents: list[StructType] = [
    p
    for p in getattr(struct_type, "parent_types", ())
    if isinstance(p, StructType)
  ]
  seen_names = {p.name for p in parents}
  for parent_name in struct_type.parent_names:
    if parent_name in seen_names:
      continue
    parent_type = sym_table.lookup_type(parent_name)
    if isinstance(parent_type, StructType):
      parents.append(parent_type)
      seen_names.add(parent_type.name)
  return parents


def find_root_struct_method(
  ls: Any,
  struct_type: StructType,
  method_name: str,
  sym_table: Any,
  fallback_uri: str,
  cursor_span: SourceSpan,
) -> SymbolTarget | None:
  """Resolves a struct method to its trait contract or highest ancestor decl."""
  best_struct: StructType | None = None
  best_decl: ASTNode | None = None
  visited: set[str] = set()
  queue: list[StructType] = [struct_type]
  while queue:
    cur = queue.pop(0)
    if cur.name in visited:
      continue
    visited.add(cur.name)
    # Trait contracts take precedence over concrete impls at every level.
    cur_trait = resolve_trait_method_for_struct(
      ls, cur, method_name, sym_table, fallback_uri, cursor_span
    )
    if cur_trait is not None:
      return cur_trait
    method = cur.methods.get(method_name)
    if isinstance(method, StructMethod) and method.ast_decl is not None:
      best_struct = cur
      best_decl = (
        method.ast_decl.func_decl
        if isinstance(method.ast_decl, ImplMemberNode)
        else method.ast_decl
      )
    queue.extend(_iter_parent_structs(cur, sym_table))

  if (
    best_struct is None
    or best_decl is None
    or has_extern_annotation(best_decl)
  ):
    return None
  owner_decl = best_struct.ast_decl
  return SymbolTarget(
    kind=SymbolKind.STRUCT_METHOD,
    name=method_name,
    defining_uri=uri_for_decl(ls, owner_decl or best_decl, fallback_uri),
    decl_node=best_decl,
    cursor_span=cursor_span,
    owner_name=best_struct.name,
    owner_decl=owner_decl,
  )


def find_struct_field_target(
  ls: Any,
  struct_type: StructType,
  field_name: str,
  sym_table: Any,
  fallback_uri: str,
  cursor_span: SourceSpan,
) -> SymbolTarget | None:
  """Resolves *field_name* on *struct_type* or its inherited ancestors."""
  visited: set[str] = set()
  queue: list[StructType] = [struct_type]
  while queue:
    cur = queue.pop(0)
    if cur.name in visited:
      continue
    visited.add(cur.name)
    if isinstance(cur.ast_decl, StructDeclNode):
      for field in cur.ast_decl.fields:
        if field.name == field_name:
          return SymbolTarget(
            kind=SymbolKind.STRUCT_FIELD,
            name=field_name,
            defining_uri=uri_for_decl(ls, cur.ast_decl, fallback_uri),
            decl_node=field,
            cursor_span=cursor_span,
            owner_name=cur.name,
            owner_decl=cur.ast_decl,
          )
    queue.extend(_iter_parent_structs(cur, sym_table))
  return None
