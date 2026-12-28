"""Match statement/expression and `yield` codegen mixin for LuaTranspiler.

Extracted from `sapphire/code_gen/lua_control_flow_emitter.py`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sapphire.parser.ast import (
  ASTNode,
  BlockNode,
  EllipsisPatternNode,
  FuncDeclNode,
  IdentifierNode,
  LambdaNode,
  MatchExprNode,
  YieldNode,
)
from sapphire.semantics.types import (
  ArrayType,
  GenericTypeParameter,
  MapType,
  StructType,
  TraitType,
)

_LUA_MATCH_EQ_TYPES = (
  ArrayType,
  MapType,
  StructType,
  TraitType,
  GenericTypeParameter,
)

if TYPE_CHECKING:
  from sapphire.code_gen.lua_transpiler import (
    LuaTranspiler as _LuaTranspilerBase,
  )
else:
  _LuaTranspilerBase = object


class LuaMatchMixin(_LuaTranspilerBase):
  """Emits Lua `match` statements/expressions and `yield` nodes."""

  def _scan_match_yield_arity(self, node: MatchExprNode) -> int:
    """Returns the output arity (>= 1) of a MatchExprNode."""
    from sapphire.semantics.types import MultiReturnType

    inferred = self.get_inferred_type(node)
    if isinstance(inferred, MultiReturnType):
      return max(1, len(inferred.types))
    max_arity = 1

    def _walk(n: Any) -> None:
      nonlocal max_arity
      if n is None or isinstance(n, (MatchExprNode, LambdaNode, FuncDeclNode)):
        return
      if isinstance(n, YieldNode):
        exprs = n.expressions
        if len(exprs) > max_arity:
          max_arity = len(exprs)
        return
      if isinstance(n, list):
        for item in n:
          _walk(item)
        return
      if isinstance(n, ASTNode):
        for k, v in n.iter_fields():
          if not k.startswith("_") and isinstance(v, (ASTNode, list)):
            _walk(v)

    for case in node.cases:
      if isinstance(case.body, BlockNode):
        _walk(case.body)
    return max_arity

  def _emit_match_case_header(
    self,
    case: Any,
    idx: int,
    total_cases: int,
    subj_var: str,
    raw_subj_t: Any,
    subj_t: Any,
    subj_is_nested_opt: bool,
  ) -> None:
    """Emits the `if` / `elseif` / `else` pattern guard for one match arm."""
    from sapphire.code_gen.base_transpiler import optional_depth
    from sapphire.code_gen.lua_expr_emitter import _unwrap_ref_opt_type

    has_ellipsis = any(
      isinstance(p, EllipsisPatternNode) for p in case.patterns
    )
    self.newline()
    if has_ellipsis:
      if idx == 0:
        self.emit("if true then")
      elif idx == total_cases - 1:
        self.emit("else")
      else:
        self.emit("elseif true then")
      return

    kw = "if" if idx == 0 else "elseif"
    self.emit(f"{kw} ")
    for p_idx, pat in enumerate(case.patterns):
      if p_idx > 0:
        self.emit(" or ")
      if isinstance(pat, EllipsisPatternNode):
        self.emit("true")
        continue
      raw_pat_t = self.get_inferred_type(pat)
      pat_t = _unwrap_ref_opt_type(raw_pat_t)
      is_nested_opt_cmp = subj_is_nested_opt or optional_depth(raw_pat_t) >= 2
      # Value-typed composites and nested optionals cannot use Lua's reference
      # `==` operator and must delegate to structural runtime equality helpers.
      if (
        is_nested_opt_cmp
        or isinstance(subj_t, _LUA_MATCH_EQ_TYPES)
        or isinstance(pat_t, _LUA_MATCH_EQ_TYPES)
      ):
        eq_fn = (
          "_SP_RT._sapphire_array_eq"
          if not is_nested_opt_cmp
          and isinstance(subj_t, ArrayType)
          and isinstance(pat_t, ArrayType)
          else "_SP_RT._sapphire_eq"
        )
        p_wraps = self._nested_opt_wraps(pat, raw_subj_t)
        self.emit(f"{eq_fn}({subj_var}, ")
        if p_wraps > 0:
          self.emit("_SP_RT._some(" * p_wraps)
        self._emit_match_pattern_lua(pat, raw_subj_t)
        if p_wraps > 0:
          self.emit(")" * p_wraps)
        self.emit(")")
      else:
        self.emit(f"{subj_var} == ")
        self._emit_match_pattern_lua(pat, raw_subj_t)
    self.emit(" then")

  def _emit_match_case_body(
    self, case: Any, target_var: str | None, match_res_t: Any
  ) -> None:
    """Emits one match arm body with scoped branch-depth RAII tracking."""
    self.indent()
    self._branch_depth += 1
    try:
      if isinstance(case.body, BlockNode):
        self.visit(case.body)
      elif target_var:
        self._lift_match_expressions(case.body)
        self.newline()
        self.emit(f"{target_var} = ")
        self._emit_nested_opt_wrapped_lua(
          case.body, match_res_t, copy_fixed_array=True
        )
      else:
        self._emit_expr_stmt(case.body)
      self._drain_pending_null_vars("nil")
    finally:
      self._branch_depth -= 1
    self.dedent()

  def _emit_match_statement(
    self, node: MatchExprNode, target_var: str | None = ""
  ) -> str:
    self._lift_match_expressions(node.subject)

    if target_var == "":
      arity = self._scan_match_yield_arity(node)
      base_var = self._next_temp_name("_match_res")
      if arity > 1:
        target_var = ", ".join(f"{base_var}_{i + 1}" for i in range(arity))
        self.newline()
        self.emit(f"local {target_var}")
      else:
        target_var = base_var
        self.newline()
        self.emit(f"local {target_var} = nil")

    subj_var = self._next_temp_name("_subj")
    self.newline()
    self.emit(f"local {subj_var} = ")
    self.visit(node.subject)
    self._drain_pending_null_vars("nil")

    from sapphire.code_gen.base_transpiler import optional_depth
    from sapphire.code_gen.lua_expr_emitter import _unwrap_ref_opt_type

    raw_subj_t = self.get_inferred_type(node.subject)
    subj_t = _unwrap_ref_opt_type(raw_subj_t)
    subj_is_nested_opt = optional_depth(raw_subj_t) >= 2
    match_res_t = self.get_inferred_type(node)

    done_flag: str | None = None
    if target_var and any(
      self._arm_needs_done_flag(c.body) for c in node.cases
    ):
      done_flag = self._next_temp_name("_match_done")
      self.newline()
      self.emit(f"local {done_flag} = false")

    # Save/restore match state so nested match expressions inside arms isolate
    # their result targets, done flags, and loop-break depths.
    prev_state = (
      self._current_match_target,
      self._current_match_node,
      self._current_match_done_flag,
      self._match_loop_depth,
    )
    self._current_match_target = target_var
    self._current_match_node = node
    self._current_match_done_flag = done_flag
    self._match_loop_depth = 0
    try:
      total_cases = len(node.cases)
      for idx, case in enumerate(node.cases):
        self._emit_match_case_header(
          case,
          idx,
          total_cases,
          subj_var,
          raw_subj_t,
          subj_t,
          subj_is_nested_opt,
        )
        self._emit_match_case_body(case, target_var, match_res_t)
      self.newline()
      self.emit("end")
    finally:
      (
        self._current_match_target,
        self._current_match_node,
        self._current_match_done_flag,
        self._match_loop_depth,
      ) = prev_state
    return target_var or ""

  def visit_YieldNode(self, node: YieldNode) -> None:
    from sapphire.semantics.types import CoroutineType, MultiReturnType

    exprs = node.expressions
    self._lift_match_expressions(exprs)
    target = self._current_match_target
    done_flag = self._current_match_done_flag
    self.newline()
    # Inside a match expression arm, `yield` assigns the lifted match target
    # rather than suspending a Lua coroutine.
    if target:
      match_node = self._current_match_node
      match_t = (
        self.get_inferred_type(match_node) if match_node is not None else None
      )
      if isinstance(match_t, MultiReturnType):
        yield_types: list[Any] = list(match_t.types)
      elif match_t is not None:
        yield_types = [match_t]
      else:
        yield_types = []
      self.emit(f"{target} = ")
      if not exprs:
        self.emit("nil")
      else:
        for idx, expr in enumerate(exprs):
          if idx > 0:
            self.emit(", ")
          y_t = yield_types[idx] if idx < len(yield_types) else None
          self._emit_nested_opt_wrapped_lua(expr, y_t, copy_fixed_array=True)
      if done_flag:
        self.newline()
        self.emit(f"{done_flag} = true")
        if self._match_loop_depth > 0:
          self._emit_loop_destructors()
          self.newline()
          if self._loop_stack and self._loop_stack[-1]:
            self.emit("_break_outer = true")
            self.newline()
          self.emit("break")
    else:
      coro_yield_t: Any = None
      if self._current_return_types:
        ret_t = self._current_return_types[0]
        resolved_ret = (
          self.get_inferred_type(ret_t) if isinstance(ret_t, ASTNode) else ret_t
        )
        if isinstance(resolved_ret, CoroutineType):
          coro_yield_t = resolved_ret.yield_type
      if not exprs:
        self.emit("_SP_RT._co_yield()")
      elif len(exprs) == 1:
        self.emit("_SP_RT._co_yield(")
        self._emit_nested_opt_wrapped_lua(
          exprs[0], coro_yield_t, copy_fixed_array=True
        )
        self.emit(")")
      else:
        self.emit("_SP_RT._co_yield(")
        for idx, expr in enumerate(exprs):
          if idx > 0:
            self.emit(", ")
          self.visit(expr)
        self.emit(")")

  def visit_MatchExprNode(self, node: MatchExprNode) -> None:
    if id(node) not in self._lifted_matches:
      self._lifted_matches[id(node)] = self._emit_match_statement(node)
    self.emit(self._lifted_matches[id(node)])

  def _emit_match_pattern_lua(self, pat: ASTNode, subj_t: Any) -> None:
    """Emits a match pattern, resolving unqualified enum shorthands."""
    from sapphire.common.string_escapes import (
      decode_sapphire_string,
      encode_lua_string,
    )
    from sapphire.semantics.types import EnumType, OptionalType

    if isinstance(pat, IdentifierNode):
      enum_t = subj_t.base_type if isinstance(subj_t, OptionalType) else subj_t
      if isinstance(enum_t, EnumType) and pat.name in enum_t.variants:
        val = enum_t.variants[pat.name]
        if isinstance(val, str):
          self.emit(encode_lua_string(decode_sapphire_string(val)))
        else:
          self.emit(str(val))
        return
    self.visit(pat)

  def visit_EllipsisPatternNode(self, node: EllipsisPatternNode) -> None:
    pass
