"""Unconditional-recursion and duplicate `@export` alias semantic lints.

Split from `program_lints.py` to keep each post-typecheck lint module focused
and well within the repository's module/function size guardrails.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Sequence
from typing import Any

from sapphire.common.error_codes import WarningCode
from sapphire.parser.ast import (
  AnnotationNode,
  ArrayLiteralNode,
  AssignmentNode,
  ASTNode,
  BinaryOpNode,
  BlockNode,
  BreakNode,
  CallNode,
  CastExprNode,
  CloneNode,
  ContinueNode,
  CopyNode,
  ExprStmtNode,
  ForNode,
  FuncDeclNode,
  GuardStmtNode,
  IdentifierNode,
  IfNode,
  ImplBlockNode,
  IndexExprNode,
  InterpolatedStringNode,
  LambdaNode,
  MapLiteralNode,
  MatchExprNode,
  MemberAccessNode,
  ProgramNode,
  ReturnNode,
  StructInitializerNode,
  TernaryExprNode,
  UnaryOpNode,
  VarDeclNode,
  WhileNode,
  YieldNode,
)
from sapphire.semantics.symbol_table import StructType


def find_ancestor_with_method(
  checker: Any, struct_name: str, method_name: str
) -> str | None:
  """Returns nearest parent struct name defining *method_name*, or None."""
  st = checker.symbol_table.lookup_type(struct_name)
  if not isinstance(st, StructType):
    return None
  visited: set[str] = {st.name}
  queue: deque[StructType] = deque(st.parent_types)
  while queue:
    parent = queue.popleft()
    if parent.name in visited:
      continue
    visited.add(parent.name)
    if method_name in parent.methods:
      return parent.name
    queue.extend(parent.parent_types)
  return None


def _get_export_alias(decl: FuncDeclNode) -> tuple[AnnotationNode, str] | None:
  """Returns `(annotation, host_alias)` if *decl* carries `@export`."""
  for ann in decl.annotations:
    if ann.name == "export":
      return ann, (ann.arg or decl.name)
  return None


def _first_expr_hit(
  exprs: Sequence[ASTNode | None], is_self_call: Callable[[CallNode], bool]
) -> CallNode | None:
  """Returns the first guaranteed self-call across a sequence of expressions."""
  for expr in exprs:
    hit = _expr_unconditionally_calls(expr, is_self_call)
    if hit is not None:
      return hit
  return None


def _match_unconditionally_calls(
  expr: MatchExprNode, is_self_call: Callable[[CallNode], bool]
) -> CallNode | None:
  """Returns a self-call if match subject or every arm always recurses."""
  hit = _expr_unconditionally_calls(expr.subject, is_self_call)
  if hit is not None or not expr.cases:
    return hit
  first_hit: CallNode | None = None
  for case in expr.cases:
    if isinstance(case.body, BlockNode):
      c_hit, _ = _stmts_unconditionally_call(case.body.statements, is_self_call)
    else:
      c_hit = _expr_unconditionally_calls(case.body, is_self_call)
    if c_hit is None:
      return None
    if first_hit is None:
      first_hit = c_hit
  return first_hit


def _expr_unconditionally_calls(
  expr: ASTNode | None, is_self_call: Callable[[CallNode], bool]
) -> CallNode | None:
  """Returns a self-call node if evaluating *expr* always invokes self."""
  if expr is None or isinstance(expr, LambdaNode):
    return None
  match expr:
    case CallNode():
      hit = _expr_unconditionally_calls(expr.callee, is_self_call)
      if hit is not None:
        return hit
      hit = _first_expr_hit([a.expr for a in expr.arguments], is_self_call)
      if hit is not None:
        return hit
      return expr if is_self_call(expr) else None
    case BinaryOpNode():
      # Short-circuit operators do not guarantee evaluation of the RHS.
      hit = _expr_unconditionally_calls(expr.left, is_self_call)
      if hit is not None or expr.op in ("&&", "||", "??"):
        return hit
      return _expr_unconditionally_calls(expr.right, is_self_call)
    case TernaryExprNode():
      hit = _expr_unconditionally_calls(expr.condition, is_self_call)
      if hit is not None:
        return hit
      t_hit = _expr_unconditionally_calls(expr.true_expr, is_self_call)
      f_hit = _expr_unconditionally_calls(expr.false_expr, is_self_call)
      return t_hit if (t_hit is not None and f_hit is not None) else None
    case MatchExprNode():
      return _match_unconditionally_calls(expr, is_self_call)
    case UnaryOpNode() | CopyNode() | CastExprNode():
      return _expr_unconditionally_calls(expr.expr, is_self_call)
    case MemberAccessNode():
      return _expr_unconditionally_calls(expr.receiver, is_self_call)
    case IndexExprNode():
      return _first_expr_hit([expr.array, expr.index], is_self_call)
    case ArrayLiteralNode():
      return _first_expr_hit(expr.elements, is_self_call)
    case MapLiteralNode():
      pairs: list[ASTNode] = []
      for entry in expr.entries:
        pairs.append(entry.key)
        pairs.append(entry.value)
      return _first_expr_hit(pairs, is_self_call)
    case InterpolatedStringNode():
      return _first_expr_hit(expr.parts, is_self_call)
    case StructInitializerNode():
      return _first_expr_hit(
        [a.expr for a in expr.fields] + [expr.arena_expr], is_self_call
      )
    case CloneNode():
      return _first_expr_hit([expr.expr, expr.arena_expr], is_self_call)
  return None


def _if_unconditionally_calls(
  stmt: IfNode, is_self_call: Callable[[CallNode], bool]
) -> tuple[CallNode | None, bool]:
  """Analyzes an `if` / `else` chain for guaranteed self-calls or early exit."""
  # Only the first header binding or condition is evaluated unconditionally.
  if stmt.bindings:
    hit = _expr_unconditionally_calls(stmt.bindings[0].expr, is_self_call)
    if hit is not None:
      return hit, False
  elif stmt.condition is not None:
    hit = _expr_unconditionally_calls(stmt.condition, is_self_call)
    if hit is not None:
      return hit, False

  then_hit, then_exited = (
    _stmts_unconditionally_call(stmt.then_block.statements, is_self_call)
    if stmt.then_block is not None
    else (None, False)
  )
  if stmt.else_block is None:
    return (None, True) if then_exited else (None, False)

  if isinstance(stmt.else_block, IfNode):
    else_hit, else_exited = _if_unconditionally_calls(
      stmt.else_block, is_self_call
    )
  else:
    else_hit, else_exited = _stmts_unconditionally_call(
      stmt.else_block.statements, is_self_call
    )
  if then_hit is not None and else_hit is not None:
    return then_hit, False
  if then_exited or else_exited:
    return None, True
  return None, False


def _guard_unconditionally_calls(
  stmt: GuardStmtNode, is_self_call: Callable[[CallNode], bool]
) -> tuple[CallNode | None, bool]:
  """Analyzes a `guard`; its `else` branch may exit without recursing."""
  if stmt.clauses:
    first = stmt.clauses[0]
    hit = _first_expr_hit(
      [
        first.binding.expr if first.binding is not None else None,
        first.condition,
      ],
      is_self_call,
    )
    if hit is not None:
      return hit, False
  elif stmt.condition is not None:
    hit = _expr_unconditionally_calls(stmt.condition, is_self_call)
    if hit is not None:
      return hit, False
  return None, True


def _stmt_unconditionally_calls(
  stmt: ASTNode, is_self_call: Callable[[CallNode], bool]
) -> tuple[CallNode | None, bool]:
  """Returns `(guaranteed_call, exited_without_call)` for a single statement."""
  match stmt:
    case ReturnNode():
      hit = _first_expr_hit(stmt.expressions, is_self_call)
      return (hit, False) if hit is not None else (None, True)
    case BreakNode() | ContinueNode():
      return None, True
    case YieldNode():
      return _first_expr_hit(stmt.expressions, is_self_call), False
    case ExprStmtNode():
      return _expr_unconditionally_calls(stmt.expr, is_self_call), False
    case VarDeclNode():
      return _first_expr_hit(stmt.exprs, is_self_call), False
    case AssignmentNode():
      return (
        _first_expr_hit(list(stmt.targets) + list(stmt.exprs), is_self_call),
        False,
      )
    case BlockNode():
      return _stmts_unconditionally_call(stmt.statements, is_self_call)
    case GuardStmtNode():
      return _guard_unconditionally_calls(stmt, is_self_call)
    case IfNode():
      return _if_unconditionally_calls(stmt, is_self_call)
    case WhileNode():
      # Loop bodies may execute zero times; only the condition runs once.
      return _expr_unconditionally_calls(stmt.condition, is_self_call), False
    case ForNode():
      return _expr_unconditionally_calls(stmt.iterable, is_self_call), False
  return None, False


def _stmts_unconditionally_call(
  stmts: Sequence[ASTNode], is_self_call: Callable[[CallNode], bool]
) -> tuple[CallNode | None, bool]:
  """Returns `(guaranteed_call, exited_without_call)` for a statement block."""
  for stmt in stmts:
    hit, exited = _stmt_unconditionally_calls(stmt, is_self_call)
    if hit is not None or exited:
      return hit, exited
  return None, False


def _make_self_call_matcher(
  target_name: str, struct_name: str | None, is_static: bool
) -> Callable[[CallNode], bool]:
  """Builds a predicate matching direct self-calls for a function or method."""
  if struct_name is None:
    return lambda call: (
      isinstance(call.callee, IdentifierNode)
      and call.callee.name == target_name
    )
  expected_recv = struct_name if is_static else "self"
  return lambda call: (
    isinstance(call.callee, MemberAccessNode)
    and not call.callee.is_optional
    and call.callee.member == target_name
    and isinstance(call.callee.receiver, IdentifierNode)
    and call.callee.receiver.name == expected_recv
  )


def check_func_unconditional_recursion(
  checker: Any,
  func_decl: FuncDeclNode,
  *,
  struct_name: str | None = None,
  is_static: bool = False,
) -> None:
  """Warns when a function or method unconditionally calls itself."""
  if func_decl.body is None or not func_decl.body.statements:
    return
  if any(a.name == "extern" for a in func_decl.annotations):
    return
  if func_decl.name in ("__init__", "__del__", "__copy__"):
    return

  target_name = func_decl.name
  matcher = _make_self_call_matcher(target_name, struct_name, is_static)
  hit, _ = _stmts_unconditionally_call(func_decl.body.statements, matcher)
  if hit is None:
    return

  # Tailor the hint when a child struct method overrides a parent method, since
  # `self.method()` inside a child trait impl is a common infinite-loop trap.
  if struct_name is not None and not is_static:
    parent_name = find_ancestor_with_method(checker, struct_name, target_name)
    if parent_name is not None:
      hint = (
        f"To call the inherited method, use "
        f"'{parent_name}.{target_name}(self, ...)' instead of "
        f"'self.{target_name}(...)'."
      )
    else:
      hint = "Add a terminating base case before calling 'self' recursively."
    label = f"Method '{struct_name}.{target_name}'"
  elif struct_name is not None:
    label = f"Static method '{struct_name}.{target_name}'"
    hint = "Add a terminating base case before recursing."
  else:
    label = f"Function '{target_name}'"
    hint = "Add a terminating base case before recursing."

  checker.warning(
    f"{label} unconditionally calls itself and will recurse infinitely at "
    "runtime.",
    node=hit,
    code=str(WarningCode.W_UNCONDITIONAL_RECURSION),
    hint=hint,
  )


def check_duplicate_export_aliases(checker: Any, program: ProgramNode) -> None:
  """Warns when multiple concrete declarations share an `@export` alias."""
  seen_top: dict[str, str] = {}
  seen_by_struct: dict[str, dict[str, str]] = {}

  for decl in program.declarations:
    if getattr(decl, "is_monomorphized", False):
      continue
    if isinstance(decl, FuncDeclNode):
      exp = _get_export_alias(decl)
      if exp is None:
        continue
      ann, alias = exp
      prev = seen_top.get(alias)
      if prev is not None:
        checker.warning(
          f"Duplicate '@export' alias '{alias}' on function '{decl.name}' "
          f"(previously exported by '{prev}').",
          node=ann,
          code=str(WarningCode.W_DUPLICATE_EXPORT_ALIAS),
          hint=(
            "Use distinct '@export' names so the later definition does not "
            "overwrite the earlier host export."
          ),
        )
      else:
        seen_top[alias] = decl.name
    elif isinstance(decl, ImplBlockNode):
      struct_exports = seen_by_struct.setdefault(decl.struct_name, {})
      for member in decl.members:
        exp = _get_export_alias(member.func_decl)
        if exp is None:
          continue
        ann, alias = exp
        prev = struct_exports.get(alias)
        if prev is not None:
          checker.warning(
            f"Duplicate '@export' alias '{alias}' on "
            f"'{decl.struct_name}.{member.func_decl.name}' "
            f"(previously exported by '{decl.struct_name}.{prev}').",
            node=ann,
            code=str(WarningCode.W_DUPLICATE_EXPORT_ALIAS),
            hint=(
              "Use distinct '@export' names; duplicate aliases overwrite each "
              "other on exported host tables."
            ),
          )
        else:
          struct_exports[alias] = member.func_decl.name
