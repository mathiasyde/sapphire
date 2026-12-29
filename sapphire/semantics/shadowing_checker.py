"""Identifier and generic type-parameter no-shadowing enforcement.

Sapphire forbids redeclaring an identifier in the same scope as well as
shadowing any visible declaration or type in an enclosing scope (outer blocks,
function/method/lambda parameters, module declarations, imports, and built-ins).
Disjoint sibling scopes, wildcard ``_``, and implicit ``self`` rebinding inside
``clone { ... }`` initializer blocks remain permitted.
"""

from __future__ import annotations

from typing import Any

from sapphire.common.diagnostics import RelatedSpan
from sapphire.parser.ast import (
  ASTNode,
  ForNode,
  ParameterNode,
  VarDeclNode,
)
from sapphire.semantics.symbol_table import VariableSymbol


def _related_prev_decl(
  checker: Any, name: str, decl_node: ASTNode | None
) -> list[RelatedSpan] | None:
  """Builds a single-item RelatedSpan list pointing at *decl_node* if valid."""
  rel = checker.make_related_span(
    f"previous declaration of '{name}' is here", decl_node
  )
  return [rel] if rel is not None else None


def check_binding_not_shadowed(
  checker: Any,
  name: str,
  node: ASTNode,
  *,
  allow_from_declare_globals: bool = False,
) -> bool:
  """Rejects same-scope redeclaration and enclosing-scope shadowing.

  Returns True when *name* may be bound in the current scope, or False after
  logging an ``E_DUPLICATE_SYMBOL`` diagnostic with a ``RelatedSpan`` pointing
  at the outer declaration when available.
  """
  if not name or name == "_":
    return True
  existing = checker.symbol_table.lookup(name)
  if existing is not None:
    # Module-level `@extern` globals and type aliases are pre-registered in
    # Pass 1 (`from_declare_globals`) and revisited during Pass 4 in the same
    # root scope; allow that single pass-2 handoff without false duplicates.
    if (
      allow_from_declare_globals
      and existing.scope_defined is checker.symbol_table.current_scope
      and isinstance(existing, VariableSymbol)
      and existing.from_declare_globals
    ):
      return True
    related = _related_prev_decl(checker, name, existing.ast_decl)
    if existing.scope_defined is checker.symbol_table.current_scope:
      checker.error(
        f"Identifier '{name}' is already defined in this scope.",
        node=node,
        code="E_DUPLICATE_SYMBOL",
        related=related,
      )
    else:
      checker.error(
        f"Identifier '{name}' shadows an existing declaration in an enclosing "
        "scope.",
        node=node,
        code="E_DUPLICATE_SYMBOL",
        hint=f"Rename '{name}' to avoid shadowing the outer declaration.",
        related=related,
      )
    return False

  # Also reject value bindings that hide a visible type name (such as built-in
  # `String`/`Coroutine`/`WeakRef`, generic type params, or module types).
  existing_type = checker.symbol_table.lookup_type(name)
  if existing_type is not None:
    related = _related_prev_decl(
      checker, name, getattr(existing_type, "ast_decl", None)
    )
    if name in checker.symbol_table.current_scope.types:
      checker.error(
        f"Identifier '{name}' is already defined in this scope.",
        node=node,
        code="E_DUPLICATE_SYMBOL",
        related=related,
      )
    else:
      checker.error(
        f"Identifier '{name}' shadows an existing type in an enclosing scope.",
        node=node,
        code="E_DUPLICATE_SYMBOL",
        hint=f"Rename '{name}' to avoid shadowing type '{name}'.",
        related=related,
      )
    return False
  return True


def check_var_decl_names(checker: Any, node: VarDeclNode) -> bool:
  """Validates every target name in a `let`/`var` declaration."""
  seen_in_decl: set[str] = set()
  for name in node.names:
    if name == "_":
      continue
    if name in seen_in_decl:
      checker.error(
        f"Identifier '{name}' is already defined in this scope.",
        node=node,
        code="E_DUPLICATE_SYMBOL",
      )
      return False
    seen_in_decl.add(name)
    if not check_binding_not_shadowed(
      checker, name, node, allow_from_declare_globals=True
    ):
      return False
  return True


def check_header_binding_name(
  checker: Any, name: str, node: ASTNode, seen_in_binding: set[str]
) -> bool:
  """Validates one bound name in an `if`/`guard` header binding."""
  if name == "_":
    return False
  if name in seen_in_binding:
    checker.error(
      f"Identifier '{name}' is already defined in this scope.",
      node=node,
      code="E_DUPLICATE_SYMBOL",
    )
    return False
  seen_in_binding.add(name)
  return check_binding_not_shadowed(checker, name, node)


def check_for_loop_vars(
  checker: Any, node: ForNode, val_var_name: str
) -> tuple[bool, bool]:
  """Validates `for-in` key and value loop variables against shadowing."""
  key_ok = True
  if node.key_var is not None and node.key_var != "_":
    key_ok = check_binding_not_shadowed(checker, node.key_var, node)
  val_ok = True
  if val_var_name and val_var_name != "_":
    if node.key_var is not None and val_var_name == node.key_var:
      checker.error(
        f"Identifier '{val_var_name}' is already defined in this scope.",
        node=node,
        code="E_DUPLICATE_SYMBOL",
      )
      val_ok = False
    else:
      val_ok = check_binding_not_shadowed(checker, val_var_name, node)
  return key_ok, val_ok


def check_param_shadowing(
  checker: Any, parameters: list[ParameterNode]
) -> None:
  """Rejects function/method parameters that shadow enclosing declarations."""
  seen: set[str] = set()
  for p in parameters:
    if p.name in ("self", "_") or p.name in seen:
      continue
    seen.add(p.name)
    check_binding_not_shadowed(checker, p.name, p)


def check_type_param_list_shadowing(
  checker: Any, type_params: list[str], node: ASTNode
) -> None:
  """Rejects generic type parameters that shadow enclosing declarations."""
  seen: set[str] = set()
  for tp in type_params:
    if not tp or tp in seen:
      continue
    seen.add(tp)
    existing_sym = checker.symbol_table.lookup(tp)
    existing_type = checker.symbol_table.lookup_type(tp)
    if existing_sym is None and existing_type is None:
      continue
    prev_decl = (
      existing_sym.ast_decl
      if existing_sym is not None and existing_sym.ast_decl is not None
      else getattr(existing_type, "ast_decl", None)
    )
    checker.error(
      f"Type parameter '{tp}' shadows an existing declaration in an enclosing "
      "scope.",
      node=node,
      code="E_DUPLICATE_SYMBOL",
      hint=f"Rename type parameter '{tp}' to avoid shadowing '{tp}'.",
      related=_related_prev_decl(checker, tp, prev_decl),
    )


def define_checked_params(
  checker: Any,
  parameters: list[ParameterNode],
  resolved_params: list[Any],
  *,
  skip_self: bool = True,
) -> None:
  """Checks parameter shadowing and defines valid parameter symbols in scope."""
  seen: set[str] = set()
  for p, ptype in zip(parameters, resolved_params, strict=False):
    if (skip_self and p.name == "self") or p.name == "_" or p.name in seen:
      continue
    seen.add(p.name)
    if not check_binding_not_shadowed(checker, p.name, p):
      continue
    checker.symbol_table.define(
      p.name,
      VariableSymbol(
        p.name,
        ptype,
        p.is_mutable,
        is_parameter=not p.is_move,
        is_consuming_param=p.is_move,
        ast_decl=p,
      ),
    )


def check_generic_impl_members(checker: Any, node: Any) -> None:
  """Checks type-param and parameter shadowing across generic impl members."""
  for member in node.members:
    if member.func_decl.type_params:
      check_type_param_list_shadowing(
        checker, member.func_decl.type_params, member.func_decl
      )
    check_param_shadowing(checker, member.func_decl.parameters)
    non_self = [p for p in member.func_decl.parameters if p.name != "self"]
    resolved = [checker._resolve_type_node(p.param_type) for p in non_self]
    checker._check_non_void_params(non_self, resolved)
