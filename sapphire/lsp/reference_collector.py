"""Scoped and semantic reference collection for Sapphire LSP refactoring.

Collects exact identifier `SourceSpan` occurrences for any canonical
`SymbolTarget` within a parsed Sapphire document, and checks same-scope name
collisions before edits are emitted.
"""

from __future__ import annotations

from typing import Any, override

from sapphire.lsp.symbol_resolver import (
  resolve_call_target_decl,
  resolve_member_access_target,
)
from sapphire.lsp.symbol_target import (
  SymbolKind,
  SymbolTarget,
  find_root_struct_method,
  find_struct_field_target,
  resolve_module_export_target,
  targets_match,
  unwrap_receiver_type,
  uri_for_decl,
)
from sapphire.lsp.workspace_store import normalize_uri
from sapphire.parser.ast import (
  ArrayTypeNode,
  ASTNode,
  BasicTypeNode,
  CallNode,
  EnumDeclNode,
  ExportSpecifierNode,
  ForNode,
  FuncDeclNode,
  HeaderBindingNode,
  IdentifierNode,
  ImplBlockNode,
  ImportStmtNode,
  LambdaParamNode,
  MemberAccessNode,
  MoveNode,
  NamedSpan,
  ParameterNode,
  ProgramNode,
  SourceSpan,
  StructDeclNode,
  StructInitializerNode,
  TraitDeclNode,
  TraitMemberNode,
  VarDeclNode,
)
from sapphire.parser.ast_walker import ScopedASTWalker, iter_child_nodes
from sapphire.semantics.symbol_table import (
  ModuleSymbol,
  StructType,
  Symbol,
  TraitType,
)

# Symbol kinds that can only ever be referenced inside their defining document.
LOCAL_ONLY_KINDS: frozenset[SymbolKind] = frozenset(
  {
    SymbolKind.LOCAL_VAR,
    SymbolKind.LAMBDA_PARAM,
    SymbolKind.TYPE_PARAM,
    SymbolKind.IMPORT_ALIAS,
  }
)


def _binding_span_for_name(node: ASTNode, name: str) -> SourceSpan | None:
  """Returns the exact declaration `SourceSpan` for *name* on a binding node."""
  match node:
    case VarDeclNode() | HeaderBindingNode():
      for info in node.binding_spans:
        if info.name == name:
          return info.span
      return node.name_span
    case ForNode():
      if node.key_var == name and node.key_var_span is not None:
        return node.key_var_span
      if node.val_var == name and node.val_var_span is not None:
        return node.val_var_span
      if node.loop_var == name and node.loop_var_span is not None:
        return node.loop_var_span
    case LambdaParamNode() | ParameterNode():
      return node.name_span
  return None


class _LocalRefWalker(ScopedASTWalker[list[dict[str, ASTNode]]]):
  """Collects declaration and usage spans for a single local/param binding."""

  def __init__(self, target: SymbolTarget) -> None:
    self._target = target
    self.spans: list[SourceSpan] = []
    self._seen_decl = False

  @override
  def snapshot_scope(
    self, state: list[dict[str, ASTNode]]
  ) -> list[dict[str, ASTNode]]:
    return [dict(frame) for frame in state]

  @override
  def restore_scope(
    self,
    state: list[dict[str, ASTNode]],
    saved: list[dict[str, ASTNode]],
  ) -> None:
    state[:] = saved

  @override
  def bind_name(
    self,
    state: list[dict[str, ASTNode]],
    name: str,
    *,
    node: ASTNode | None = None,
  ) -> None:
    if node is None or not name:
      return
    if (
      not self._seen_decl
      and node is self._target.decl_node
      and name == self._target.name
    ):
      span = _binding_span_for_name(node, name)
      if span is not None:
        self.spans.append(span)
      self._seen_decl = True
    state[-1][name] = node

  @override
  def visit_node(
    self, node: ASTNode, state: list[dict[str, ASTNode]]
  ) -> None:
    if isinstance(node, IdentifierNode | MoveNode):
      # Base-initializer qualified callees (`mod.Base`) are type references,
      # never local variables.
      if isinstance(node, IdentifierNode) and node.path_spans:
        return
      if node.name == self._target.name and node.name_span is not None:
        for frame in reversed(state):
          if node.name in frame:
            if frame[node.name] is self._target.decl_node:
              self.spans.append(node.name_span)
            break
      return
    self.walk_children(node, state)


def find_enclosing_callable(
  ast: ProgramNode, target_decl: ASTNode
) -> FuncDeclNode | TraitMemberNode | None:
  """Locates the `FuncDeclNode` or `TraitMemberNode` containing *target_decl*.
  """
  for decl in ast.declarations:
    if isinstance(decl, FuncDeclNode):
      if _subtree_contains(decl, target_decl):
        return decl
    elif isinstance(decl, ImplBlockNode):
      for member in decl.members:
        if _subtree_contains(member.func_decl, target_decl):
          return member.func_decl
    elif isinstance(decl, TraitDeclNode):
      for member in decl.members:
        if _subtree_contains(member, target_decl):
          return member
  return None


def _subtree_contains(root: ASTNode, target: ASTNode) -> bool:
  if root is target:
    return True
  return any(
    _subtree_contains(child, target) for child in iter_child_nodes(root)
  )


def _collect_local_or_param_body_refs(
  ast: ProgramNode, target: SymbolTarget
) -> list[SourceSpan]:
  """Collects declaration and lexically-scoped body refs for a local/param."""
  owner_fn: FuncDeclNode | TraitMemberNode | None = None
  if isinstance(target.owner_decl, FuncDeclNode | TraitMemberNode):
    owner_fn = target.owner_decl
  else:
    owner_fn = find_enclosing_callable(ast, target.decl_node)
  if owner_fn is None:
    return []

  walker = _LocalRefWalker(target)
  param_frame: dict[str, ASTNode] = {}
  for param in owner_fn.parameters:
    if param.name and param.name != "self":
      param_frame[param.name] = param
      if (
        target.kind == SymbolKind.PARAMETER
        and param is target.decl_node
        and param.name_span is not None
      ):
        walker.spans.append(param.name_span)

  state: list[dict[str, ASTNode]] = [param_frame, {}]
  if owner_fn.body is not None:
    walker.walk(owner_fn.body.statements, state)
  if isinstance(owner_fn, FuncDeclNode) and owner_fn.base_initializers:
    walker.walk(owner_fn.base_initializers, state)
  return walker.spans


def _collect_type_param_refs(target: SymbolTarget) -> list[SourceSpan]:
  """Collects generic `<T>` declaration and type references within owner."""
  owner = target.owner_decl
  if owner is None:
    return []
  spans: list[SourceSpan] = [
    ns.span
    for ns in getattr(owner, "type_param_spans", ())
    if ns.name == target.name
  ]

  def _walk(node: ASTNode) -> None:
    # Stop descending into nested generic items that re-declare the same name.
    if node is not owner and target.name in getattr(node, "type_params", ()):
      return
    if (
      isinstance(node, BasicTypeNode)
      and len(node.path_spans) <= 1
      and node.name == target.name
      and node.name_span is not None
    ):
      spans.append(node.name_span)
    for child in iter_child_nodes(node):
      _walk(child)

  _walk(owner)
  return spans


class _ImportAliasRefWalker(ScopedASTWalker[list[set[str]]]):
  """Collects all occurrences of an explicit local `import ... as alias;`."""

  def __init__(self, alias: str) -> None:
    self._alias = alias
    self.spans: list[SourceSpan] = []

  @override
  def snapshot_scope(self, state: list[set[str]]) -> list[set[str]]:
    return [set(frame) for frame in state]

  @override
  def restore_scope(
    self, state: list[set[str]], saved: list[set[str]]
  ) -> None:
    state[:] = saved

  @override
  def bind_name(
    self,
    state: list[set[str]],
    name: str,
    *,
    node: ASTNode | None = None,
  ) -> None:
    if name:
      state[-1].add(name)

  def _is_shadowed(self, state: list[set[str]]) -> bool:
    return any(self._alias in frame for frame in state)

  def _check_prefix(self, path_spans: list[NamedSpan]) -> None:
    if len(path_spans) >= 2 and path_spans[0].name == self._alias:
      self.spans.append(path_spans[0].span)

  @override
  def visit_node(self, node: ASTNode, state: list[set[str]]) -> None:
    match node:
      case ExportSpecifierNode(
        module_prefix=prefix, module_prefix_span=p_span
      ):
        if prefix == self._alias and p_span is not None:
          self.spans.append(p_span)
      case StructDeclNode(parent_path_spans=parent_paths):
        for segs in parent_paths:
          self._check_prefix(segs)
      case ImplBlockNode(trait_path_spans=trait_paths):
        self._check_prefix(trait_paths)
      case BasicTypeNode(path_spans=p_spans) | StructInitializerNode(
        path_spans=p_spans
      ):
        self._check_prefix(p_spans)
      case ArrayTypeNode(size_expr_path_spans=s_spans):
        self._check_prefix(s_spans)
      case FuncDeclNode() | TraitMemberNode():
        saved = self.snapshot_scope(state)
        try:
          for param in node.parameters:
            self.bind_name(state, param.name)
          self.walk_children(node, state)
        finally:
          self.restore_scope(state, saved)
        return
      case IdentifierNode():
        if len(node.path_spans) >= 2:
          self._check_prefix(node.path_spans)
        elif (
          node.name == self._alias
          and node.name_span is not None
          and not self._is_shadowed(state)
        ):
          self.spans.append(node.name_span)
        return
    self.walk_children(node, state)


def _collect_import_alias_refs(
  ast: ProgramNode, target: SymbolTarget
) -> list[SourceSpan]:
  spans: list[SourceSpan] = []
  if (
    isinstance(target.decl_node, ImportStmtNode)
    and target.decl_node.alias_span is not None
  ):
    spans.append(target.decl_node.alias_span)
  walker = _ImportAliasRefWalker(target.name)
  walker.walk(ast, [set()])
  spans.extend(walker.spans)
  return spans


class _SemanticDocRefWalker(ScopedASTWalker[list[set[str]]]):
  """Collects references to a module-level, type, member, export-alias, or
  named-parameter `SymbolTarget` within a single parsed document.
  """

  def __init__(
    self,
    ls: Any,
    doc_uri: str,
    ast: ProgramNode,
    sym_table: Any,
    node_types: dict[Any, Any],
    target: SymbolTarget,
  ) -> None:
    self._ls = ls
    self._uri = normalize_uri(doc_uri)
    self._ast = ast
    self._sym_table = sym_table
    self._node_types = node_types
    self._target = target
    self._is_defining_doc = self._uri == target.defining_uri
    self._impl_stack: list[ImplBlockNode] = []
    self._type_param_stack: list[set[str]] = []
    self.spans: list[SourceSpan] = []

  @override
  def snapshot_scope(self, state: list[set[str]]) -> list[set[str]]:
    return [set(frame) for frame in state]

  @override
  def restore_scope(
    self, state: list[set[str]], saved: list[set[str]]
  ) -> None:
    state[:] = saved

  @override
  def bind_name(
    self,
    state: list[set[str]],
    name: str,
    *,
    node: ASTNode | None = None,
  ) -> None:
    if name:
      state[-1].add(name)

  def _is_locally_shadowed(self, state: list[set[str]], name: str) -> bool:
    return any(name in frame for frame in state)

  def _is_type_param_shadowed(self, name: str) -> bool:
    return any(name in frame for frame in self._type_param_stack)

  def _match_qualified_export(
    self, mod_name: str, sym_name: str, span: SourceSpan | None
  ) -> None:
    if span is None or sym_name != self._target.name:
      return
    mod_sym = self._sym_table.lookup(mod_name)
    if not isinstance(mod_sym, ModuleSymbol):
      return
    resolved = resolve_module_export_target(self._ls, mod_sym, sym_name, span)
    if targets_match(resolved, self._target):
      self.spans.append(span)

  def _check_path_spans(
    self, path_spans: list[NamedSpan], *, allow_unqualified: bool
  ) -> None:
    if len(path_spans) >= 2:
      self._match_qualified_export(
        path_spans[0].name, path_spans[-1].name, path_spans[-1].span
      )
    elif (
      allow_unqualified
      and self._is_defining_doc
      and len(path_spans) == 1
      and path_spans[0].name == self._target.name
    ):
      self.spans.append(path_spans[0].span)

  def _check_export_specifier(self, spec: ExportSpecifierNode) -> None:
    if (
      self._target.kind == SymbolKind.EXPORT_ALIAS
      and self._is_defining_doc
      and spec.alias == self._target.name
      and spec.alias_span is not None
    ):
      self.spans.append(spec.alias_span)
      return
    if spec.module_prefix:
      self._match_qualified_export(
        spec.module_prefix, spec.symbol, spec.symbol_span
      )
    elif (
      self._is_defining_doc
      and spec.symbol == self._target.name
      and spec.symbol_span is not None
      and self._target.kind
      in (
        SymbolKind.FUNCTION,
        SymbolKind.STRUCT,
        SymbolKind.ENUM,
        SymbolKind.TRAIT,
        SymbolKind.GLOBAL_VAR,
      )
    ):
      self.spans.append(spec.symbol_span)

  def _check_member_access(self, node: MemberAccessNode) -> None:
    if node.member != self._target.name or node.member_span is None:
      return
    path: list[ASTNode] = [*self._impl_stack, node]
    resolved = resolve_member_access_target(
      self._ls,
      self._ast,
      self._sym_table,
      self._node_types,
      self._uri,
      path,
      node,
      node.member_span.start_line or 0,
      node.member_span.start_column or 0,
    )
    if targets_match(resolved, self._target):
      self.spans.append(node.member_span)

  def _check_struct_init(self, node: StructInitializerNode) -> None:
    kind = self._target.kind
    if kind in (SymbolKind.STRUCT, SymbolKind.EXPORT_ALIAS):
      spans = node.path_spans or (
        [NamedSpan(node.struct_name, node.name_span)]
        if node.name_span is not None
        else []
      )
      self._check_path_spans(spans, allow_unqualified=kind == SymbolKind.STRUCT)
    if kind == SymbolKind.STRUCT_FIELD:
      init_type = unwrap_receiver_type(self._node_types.get(node))
      if not isinstance(init_type, StructType):
        init_type = _lookup_struct_type(self._sym_table, node.struct_name)
      if isinstance(init_type, StructType):
        for arg in node.fields:
          if (
            arg.name is None
            or arg.name != self._target.name
            or arg.name_span is None
          ):
            continue
          resolved = find_struct_field_target(
            self._ls,
            init_type,
            arg.name,
            self._sym_table,
            self._uri,
            arg.name_span,
          )
          if targets_match(resolved, self._target):
            self.spans.append(arg.name_span)

  def _check_call_named_args(self, node: CallNode) -> None:
    if self._target.kind != SymbolKind.PARAMETER:
      return
    matching_args = [
      arg
      for arg in node.arguments
      if arg.name == self._target.name and arg.name_span is not None
    ]
    if not matching_args:
      return
    resolved = resolve_call_target_decl(
      self._ls,
      self._ast,
      self._sym_table,
      self._node_types,
      self._uri,
      node,
      path=list(self._impl_stack),
    )
    if resolved is None:
      return
    fn_decl, fn_uri, enc_type = resolved
    if (
      fn_uri == self._target.defining_uri
      and fn_decl.name == self._target.owner_name
      and enc_type == self._target.enclosing_type_name
    ):
      for arg in matching_args:
        if arg.name_span is not None:
          self.spans.append(arg.name_span)

  def _check_impl_block_header_and_methods(self, node: ImplBlockNode) -> None:
    kind = self._target.kind
    if (
      kind == SymbolKind.STRUCT
      and self._is_defining_doc
      and node.struct_name == self._target.name
      and node.struct_name_span is not None
    ):
      self.spans.append(node.struct_name_span)
    if (
      kind in (SymbolKind.TRAIT, SymbolKind.EXPORT_ALIAS)
      and node.trait_path_spans
    ):
      self._check_path_spans(
        node.trait_path_spans, allow_unqualified=kind == SymbolKind.TRAIT
      )
    if kind == SymbolKind.TRAIT_METHOD and node.trait_name:
      trait_type = _lookup_trait_type(self._sym_table, node.trait_name)
      if isinstance(trait_type, TraitType) and isinstance(
        trait_type.ast_decl, TraitDeclNode
      ):
        t_uri = uri_for_decl(self._ls, trait_type.ast_decl, self._uri)
        if (
          t_uri == self._target.defining_uri
          and trait_type.ast_decl.name == self._target.owner_name
        ):
          for member in node.members:
            fn = member.func_decl
            if fn.name == self._target.name and fn.name_span is not None:
              self.spans.append(fn.name_span)
    elif kind == SymbolKind.STRUCT_METHOD and node.trait_name is None:
      st = self._sym_table.lookup_type(node.struct_name)
      if isinstance(st, StructType):
        for member in node.members:
          fn = member.func_decl
          if fn.name != self._target.name or fn.name_span is None:
            continue
          root = find_root_struct_method(
            self._ls, st, fn.name, self._sym_table, self._uri, fn.name_span
          )
          if targets_match(root, self._target):
            self.spans.append(fn.name_span)

  def _check_top_level_decls(self, node: ASTNode) -> None:
    kind = self._target.kind
    match node:
      case StructDeclNode():
        if (
          self._is_defining_doc
          and kind == SymbolKind.STRUCT
          and node.name == self._target.name
          and node.name_span is not None
        ):
          self.spans.append(node.name_span)
        if (
          self._is_defining_doc
          and kind == SymbolKind.STRUCT_FIELD
          and node.name == self._target.owner_name
        ):
          for fld in node.fields:
            if fld.name == self._target.name and fld.name_span is not None:
              self.spans.append(fld.name_span)
        if kind in (SymbolKind.STRUCT, SymbolKind.EXPORT_ALIAS):
          for segs in node.parent_path_spans:
            self._check_path_spans(
              segs, allow_unqualified=kind == SymbolKind.STRUCT
            )
      case EnumDeclNode():
        if (
          self._is_defining_doc
          and kind == SymbolKind.ENUM
          and node.name == self._target.name
          and node.name_span is not None
        ):
          self.spans.append(node.name_span)
        if (
          self._is_defining_doc
          and kind == SymbolKind.ENUM_MEMBER
          and node.name == self._target.owner_name
        ):
          for mem in node.members:
            if mem.name == self._target.name and mem.name_span is not None:
              self.spans.append(mem.name_span)
      case TraitDeclNode():
        if (
          self._is_defining_doc
          and kind == SymbolKind.TRAIT
          and node.name == self._target.name
          and node.name_span is not None
        ):
          self.spans.append(node.name_span)
        if (
          self._is_defining_doc
          and kind == SymbolKind.TRAIT_METHOD
          and node.name == self._target.owner_name
        ):
          for mem in node.members:
            if mem.name == self._target.name and mem.name_span is not None:
              self.spans.append(mem.name_span)

  @override
  def visit_node(self, node: ASTNode, state: list[set[str]]) -> None:
    # Dispatch semantic reference checks by AST node kind while preserving
    # lexical and generic type-parameter shadowing frames for children.
    raw_tp: list[str] = getattr(node, "type_params", [])
    tp_names: set[str] = set(raw_tp) if raw_tp else set()
    if tp_names:
      self._type_param_stack.append(tp_names)
    try:
      self._visit_node_inner(node, state)
    finally:
      if tp_names:
        self._type_param_stack.pop()

  def _check_basic_type(self, node: BasicTypeNode) -> None:
    if self._target.kind not in (
      SymbolKind.STRUCT,
      SymbolKind.ENUM,
      SymbolKind.TRAIT,
      SymbolKind.EXPORT_ALIAS,
    ):
      return
    spans = node.path_spans or (
      [NamedSpan(node.name, node.name_span)]
      if node.name_span is not None
      else []
    )
    allow_unqual = (
      self._target.kind != SymbolKind.EXPORT_ALIAS
      and not self._is_type_param_shadowed(node.name)
    )
    self._check_path_spans(spans, allow_unqualified=allow_unqual)

  def _check_identifier_or_move(
    self, node: IdentifierNode | MoveNode, state: list[set[str]]
  ) -> None:
    kind = self._target.kind
    if isinstance(node, IdentifierNode) and node.path_spans:
      if kind in (SymbolKind.STRUCT, SymbolKind.EXPORT_ALIAS):
        self._check_path_spans(
          node.path_spans, allow_unqualified=kind == SymbolKind.STRUCT
        )
      return
    if (
      self._is_defining_doc
      and kind
      in (
        SymbolKind.GLOBAL_VAR,
        SymbolKind.FUNCTION,
        SymbolKind.STRUCT,
        SymbolKind.ENUM,
        SymbolKind.TRAIT,
      )
      and node.name == self._target.name
      and node.name_span is not None
      and not self._is_locally_shadowed(state, node.name)
    ):
      self.spans.append(node.name_span)

  def _visit_node_inner(self, node: ASTNode, state: list[set[str]]) -> None:
    # Match concrete AST node forms to record exact identifier spans while
    # updating lexical parameter and impl-block scopes before descending.
    kind = self._target.kind
    match node:
      case ExportSpecifierNode():
        self._check_export_specifier(node)
        return
      case StructDeclNode() | EnumDeclNode() | TraitDeclNode():
        self._check_top_level_decls(node)
      case ImplBlockNode():
        self._check_impl_block_header_and_methods(node)
        self._impl_stack.append(node)
        try:
          self.walk_children(node, state)
        finally:
          self._impl_stack.pop()
        return
      case FuncDeclNode() | TraitMemberNode():
        if (
          isinstance(node, FuncDeclNode)
          and not self._impl_stack
          and self._is_defining_doc
          and kind == SymbolKind.FUNCTION
          and node.name == self._target.name
          and node.name_span is not None
        ):
          self.spans.append(node.name_span)
        saved = self.snapshot_scope(state)
        try:
          for param in node.parameters:
            self.bind_name(state, param.name)
          self.walk_children(node, state)
        finally:
          self.restore_scope(state, saved)
        return
      case MemberAccessNode():
        self._check_member_access(node)
      case StructInitializerNode():
        self._check_struct_init(node)
      case CallNode():
        self._check_call_named_args(node)
      case BasicTypeNode():
        self._check_basic_type(node)
      case ArrayTypeNode():
        if kind in (SymbolKind.GLOBAL_VAR, SymbolKind.EXPORT_ALIAS):
          self._check_path_spans(
            node.size_expr_path_spans,
            allow_unqualified=kind == SymbolKind.GLOBAL_VAR,
          )
      case IdentifierNode() | MoveNode():
        self._check_identifier_or_move(node, state)
        return
    self.walk_children(node, state)


def _lookup_struct_type(sym_table: Any, name: str) -> StructType | None:
  if "." in name:
    mod_name, sym_name = name.split(".", 1)
    mod_sym = sym_table.lookup(mod_name)
    if isinstance(mod_sym, ModuleSymbol):
      exp = mod_sym.lookup_export(sym_name)
      if isinstance(exp, StructType):
        return exp
      if isinstance(exp, Symbol) and isinstance(exp.symbol_type, StructType):
        return exp.symbol_type
  typ = sym_table.lookup_type(name)
  return typ if isinstance(typ, StructType) else None


def _lookup_trait_type(sym_table: Any, name: str) -> TraitType | None:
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


def collect_references_in_doc(
  ls: Any, doc_uri: str, target: SymbolTarget
) -> list[SourceSpan]:
  """Collects all `SourceSpan` occurrences of *target* in cached *doc_uri*."""
  norm_uri = normalize_uri(doc_uri)
  ast = ls.ast_cache.get(norm_uri)
  sym_table = ls.symbol_table_cache.get(norm_uri)
  if ast is None or sym_table is None:
    return []
  node_types = ls.node_types_cache.get(norm_uri, {})

  if target.kind in (SymbolKind.LOCAL_VAR, SymbolKind.LAMBDA_PARAM):
    if norm_uri != target.defining_uri:
      return []
    return _collect_local_or_param_body_refs(ast, target)
  if target.kind == SymbolKind.TYPE_PARAM:
    if norm_uri != target.defining_uri:
      return []
    return _collect_type_param_refs(target)
  if target.kind == SymbolKind.IMPORT_ALIAS:
    if norm_uri != target.defining_uri:
      return []
    return _collect_import_alias_refs(ast, target)

  spans: list[SourceSpan] = []
  if target.kind == SymbolKind.PARAMETER and norm_uri == target.defining_uri:
    spans.extend(_collect_local_or_param_body_refs(ast, target))

  # Top-level global variable declarations live in ProgramNode.declarations,
  # which ScopedASTWalker would otherwise treat as local bindings.
  if target.kind == SymbolKind.GLOBAL_VAR and norm_uri == target.defining_uri:
    for decl in ast.declarations:
      if isinstance(decl, VarDeclNode):
        spans.extend(
          info.span for info in decl.binding_spans if info.name == target.name
        )

  walker = _SemanticDocRefWalker(
    ls, norm_uri, ast, sym_table, node_types, target
  )
  # Walk top-level ProgramNode parts directly so top-level VarDeclNodes do not
  # pollute the local shadowing frame for function bodies.
  if ast.export_block is not None:
    walker.walk(ast.export_block, [set()])
  for decl in ast.declarations:
    if isinstance(decl, VarDeclNode):
      walker.walk(decl.val_types, [set()])
      walker.walk(decl.exprs, [set()])
    else:
      walker.walk(decl, [set()])

  spans.extend(walker.spans)
  return spans
