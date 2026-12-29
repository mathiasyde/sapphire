"""Call argument binding, ownership/invariance, and eval-order checking mixin.

Extracted from `sapphire/semantics/call_visitor.py`.
"""

from __future__ import annotations

from typing import Any

from sapphire.parser.ast import (
  ArgumentNode,
  ArrayLiteralNode,
  ASTNode,
  BinaryOpNode,
  CallNode,
  CastExprNode,
  CloneNode,
  CopyNode,
  IdentifierNode,
  IndexExprNode,
  InterpolatedStringNode,
  LiteralNode,
  MapLiteralNode,
  MemberAccessNode,
  StructInitializerNode,
  TernaryExprNode,
  UnaryOpNode,
)
from sapphire.semantics.member_access_visitor import MemberAccessVisitorMixin
from sapphire.semantics.symbol_table import (
  FunctionType,
  ModuleSymbol,
  NoneType,
  OptionalType,
  PrimitiveType,
  RefType,
  SharedRefType,
  StructType,
  TraitType,
  Type,
  VariableSymbol,
  describe_invariance_mismatch,
  is_invariant_compatible,
  is_void_type,
)
from sapphire.semantics.testing_assertions import check_testing_assertion_call


class CallArgCheckerMixin(MemberAccessVisitorMixin):
  """Validates call argument binding, ownership, invariance, and eval order."""

  def _is_expr_pure(self, expr: Any) -> bool:
    """Returns True when evaluating expr cannot cause or observe side effects.
    """
    if expr is None or isinstance(expr, (LiteralNode, IdentifierNode)):
      return True
    if isinstance(expr, (UnaryOpNode, CastExprNode)):
      return self._is_expr_pure(expr.expr)
    if isinstance(expr, BinaryOpNode):
      return self._is_expr_pure(expr.left) and self._is_expr_pure(expr.right)
    if isinstance(expr, TernaryExprNode):
      return (
        self._is_expr_pure(expr.condition)
        and self._is_expr_pure(expr.true_expr)
        and self._is_expr_pure(expr.false_expr)
      )
    if isinstance(expr, MemberAccessNode):
      return self._is_expr_pure(expr.receiver)
    if isinstance(expr, IndexExprNode):
      return self._is_expr_pure(expr.array) and self._is_expr_pure(expr.index)
    if isinstance(expr, InterpolatedStringNode):
      return all(self._is_expr_pure(p) for p in expr.parts)
    if isinstance(expr, ArrayLiteralNode):
      return all(self._is_expr_pure(e) for e in expr.elements)
    if isinstance(expr, MapLiteralNode):
      return all(
        self._is_expr_pure(e.key) and self._is_expr_pure(e.value)
        for e in expr.entries
      )
    return False

  def _visit_call_arg_expr(
    self, expr: ASTNode, expected: Type | None
  ) -> Type:
    """Visits an argument expression with optional expected type context."""
    old_expected = self.expected_type
    self.expected_type = expected
    try:
      arg_type = self.visit(expr)
    finally:
      self.expected_type = old_expected
    if (
      self.is_in_del
      and isinstance(expr, IdentifierNode)
      and expr.name == "self"
    ):
      self.error(
        "Cannot pass 'self' as an argument from destructor '__del__'; "
        "'self' cannot escape destruction.",
        node=expr,
      )
    return arg_type

  def _check_consuming_argument(
    self,
    arg: ArgumentNode,
    arg_type: Type,
    param_type: Type,
    param_label: str,
  ) -> None:
    """Enforces explicit ownership transfer at a consuming `move` call site."""
    from sapphire.semantics.collection_checker import CollectionChecker

    expr = arg.expr
    if isinstance(expr, IdentifierNode):
      if arg_type.is_move_only_type(self.symbol_table):
        self.error(
          f"Parameter '{param_label}' consumes ownership of move-only type "
          f"'{arg_type}'; pass explicit 'move {expr.name}'.",
          node=arg,
          code="E_OWNERSHIP_TRANSFER",
        )
      else:
        self.error(
          f"Parameter '{param_label}' consumes ownership; pass explicit "
          f"'move {expr.name}' or 'copy {expr.name}'.",
          node=arg,
          code="E_OWNERSHIP_TRANSFER",
        )
      return
    if isinstance(expr, (MemberAccessNode, IndexExprNode)):
      self.error(
        f"Parameter '{param_label}' consumes ownership and cannot take an "
        "unmoved field or element directly; use '.extract()', '.pop()', "
        "'.remove()', or 'copy'.",
        node=arg,
        code="E_OWNERSHIP_TRANSFER",
      )
      return
    if CollectionChecker.is_borrowed_collection_view(self, expr):
      self.error(
        f"Parameter '{param_label}' consumes ownership and cannot take a "
        "borrowed collection view; use '.pop()', '.remove()', or 'copy'.",
        node=arg,
        code="E_OWNERSHIP_TRANSFER",
      )
      return
    if isinstance(expr, (TernaryExprNode, BinaryOpNode)):
      self._check_value_ownership_transfer(expr, param_type, node=arg)

  def _apply_ref_auto_borrow(
    self,
    arg: ArgumentNode,
    arg_type: Type,
    param_type: Type,
    *,
    param_is_var: bool,
    param_is_move: bool,
  ) -> Type:
    """Applies automatic Ref<T>/SharedRef<T> borrowing for non-move params."""
    if param_is_move:
      return arg_type
    unwrapped = (
      param_type.base_type
      if isinstance(param_type, OptionalType)
      else param_type
    )
    if isinstance(arg_type, RefType) and not isinstance(unwrapped, RefType):
      self.context.auto_borrow_args.add(arg)
      return arg_type.inner_type
    if isinstance(arg_type, SharedRefType) and not isinstance(
      unwrapped, SharedRefType
    ):
      if param_is_var:
        self.error(
          f"Cannot pass 'SharedRef<{arg_type.inner_type}>' as mutable "
          "'var' parameter; shared references are read-only borrows."
        )
        return arg_type
      self.context.auto_borrow_args.add(arg)
      return arg_type.inner_type
    return arg_type

  def _check_var_arg_invariance(
    self,
    idx: int,
    arg: ArgumentNode,
    arg_type: Type,
    effective_arg_type: Type,
    param_type: Type,
  ) -> None:
    """Enforces type invariance on mutable `var` arguments."""
    is_fresh_opt_rvalue = (
      isinstance(param_type, OptionalType)
      and self._get_lvalue_path(arg.expr) is None
      and isinstance(
        arg.expr,
        (
          LiteralNode,
          StructInitializerNode,
          ArrayLiteralNode,
          MapLiteralNode,
          CopyNode,
          CloneNode,
        ),
      )
      and (
        isinstance(effective_arg_type, NoneType)
        or is_invariant_compatible(effective_arg_type, param_type.base_type)
      )
    )
    is_var_trait_borrow = isinstance(param_type, TraitType) and isinstance(
      effective_arg_type, StructType
    )
    if (
      not is_fresh_opt_rvalue
      and not is_var_trait_borrow
      and not is_invariant_compatible(effective_arg_type, param_type)
    ):
      reason = describe_invariance_mismatch(effective_arg_type, param_type)
      suffix = f" ({reason})" if reason else ""
      self.error(
        f"Argument type mismatch at position {idx + 1}. "
        f"Expected '{param_type}', got '{arg_type}'{suffix}.",
        node=arg,
      )

  def _check_single_argument(
    self,
    idx: int,
    arg: ArgumentNode,
    arg_type: Type,
    param_idx: int,
    expected_param_types: list[Type],
    expected_mutabilities: list[bool],
    expected_moves: list[bool] | None = None,
    expected_param_names: list[str] | None = None,
  ) -> None:
    """Validates mode and type compatibility for a single resolved argument."""
    param_type = expected_param_types[param_idx]
    param_is_var = (
      param_idx < len(expected_mutabilities)
      and expected_mutabilities[param_idx]
    )
    param_is_move = bool(
      expected_moves
      and param_idx < len(expected_moves)
      and expected_moves[param_idx]
    )
    if self._is_type_expression(arg.expr):
      self.error(
        f"Cannot pass type '{arg_type}' as a runtime value at argument "
        f"position {idx + 1}.",
        node=arg,
      )
      return
    if is_void_type(arg_type):
      self.error(
        f"Cannot pass 'void' expression as argument at position {idx + 1}.",
        node=arg,
      )
      return

    effective_arg_type = self._apply_ref_auto_borrow(
      arg, arg_type, param_type,
      param_is_var=param_is_var, param_is_move=param_is_move,
    )
    if param_is_move:
      p_label = (
        expected_param_names[param_idx]
        if expected_param_names and param_idx < len(expected_param_names)
        else f"#{idx + 1}"
      )
      self._check_consuming_argument(arg, arg_type, param_type, p_label)

    # Ternary and `??` expressions materialize a temporary rvalue rather than
    # borrowing a single lvalue, so move-only branches must explicitly `move`
    # (preventing shallow copies into call-scoped temporaries that double-drop).
    if (
      not param_is_move
      and arg_type.is_move_only_type(self.symbol_table)
      and (
        isinstance(arg.expr, TernaryExprNode)
        or (isinstance(arg.expr, BinaryOpNode) and arg.expr.op == "??")
      )
    ):
      self._check_value_ownership_transfer(arg.expr, arg_type, node=arg)

    if not effective_arg_type.is_compatible(param_type):
      self.error(
        f"Argument type mismatch at position {idx + 1}. "
        f"Expected '{param_type}', got '{arg_type}'.",
        node=arg,
      )
    elif param_is_var:
      self._check_var_arg_invariance(
        idx, arg, arg_type, effective_arg_type, param_type
      )
    if param_is_var:
      encap = self._find_encapsulated_field_in_chain(arg.expr)
      if encap is not None:
        self._emit_encapsulation_error(encap[0], encap[1], arg)
      self._widen_dynamic_array_sizes_for_lvalue(arg.expr)

  def _check_range_arguments(
    self,
    arguments: list[ArgumentNode],
    call_node: CallNode | None = None,
  ) -> None:
    """Validates positional and named arguments for built-in range()."""
    if len(arguments) < 1:
      for arg in arguments:
        self._visit_call_arg_expr(arg.expr, PrimitiveType("int"))
      self.error(
        "Not enough arguments passed to call. Expected at least 1, got 0.",
        node=call_node,
      )
      return

    seen_named = False
    pos_count = 0
    named_args: dict[str, ArgumentNode] = {}
    int_t = PrimitiveType("int")

    for idx, arg in enumerate(arguments):
      if arg.name:
        seen_named = True
        if arg.name not in ("start", "stop", "step"):
          self.error(f"Unexpected named argument '{arg.name}'.", node=arg)
        elif arg.name in named_args:
          self.error(
            f"Multiple values provided for parameter '{arg.name}'.",
            node=arg,
          )
        else:
          named_args[arg.name] = arg
      else:
        if seen_named:
          self.error(
            "Positional argument cannot follow a named argument.",
            node=arg,
          )
        pos_count += 1

      arg_type = self._visit_call_arg_expr(arg.expr, int_t)
      if not arg_type.is_compatible(int_t):
        self.error(
          f"Argument type mismatch at position {idx + 1}. "
          f"Expected 'int', got '{arg_type}'.",
          node=arg,
        )

    if len(arguments) > 3:
      self.error("Too many arguments passed to call.", node=call_node)
      return

    # Single-arg `range(n)` maps positional slot 0 to `stop`, whereas 2/3-arg
    # forms map slots sequentially to `(start, stop[, step])`.
    conflict_keys = {
      1: ("start",),
      2: ("start", "stop"),
      3: ("start", "stop", "step"),
    }.get(pos_count, ())
    for key in conflict_keys:
      if key in named_args:
        self.error(
          f"Multiple values provided for parameter '{key}'.",
          node=named_args[key],
        )
    if "stop" not in named_args and (
      pos_count == 0
      or (pos_count == 1 and "start" not in named_args and "step" in named_args)
    ):
      self.error(
        "Missing required argument for parameter 'stop'.",
        node=call_node,
      )

  def _is_extern_or_stdlib_callee(
    self, callee_node: ASTNode | None, signature: FunctionType
  ) -> bool:
    """Returns True if *callee_node* targets an `@extern` or `std.*`/`lib.*`
    host function that does not use Sapphire's boxed `var`-parameter ABI.
    """
    ast_decl = getattr(signature, "ast_decl", None)
    if ast_decl is not None and any(
      getattr(a, "name", None) == "extern"
      for a in getattr(ast_decl, "annotations", [])
    ):
      return True
    if isinstance(callee_node, MemberAccessNode):
      recv_t = self.context.get_type(callee_node.receiver)
      if isinstance(recv_t, TraitType) and recv_t.is_extern_handle:
        return True
    cur = callee_node
    while isinstance(cur, MemberAccessNode):
      cur = cur.receiver
    if isinstance(cur, IdentifierNode):
      sym = self.symbol_table.lookup(cur.name)
      if isinstance(sym, VariableSymbol) and sym.is_extern:
        return True
      if isinstance(sym, ModuleSymbol) and sym.module_path.startswith(
        ("std.", "lib.")
      ):
        return True
    return False

  def _finalize_call_eval_order(
    self,
    call_node: CallNode,
    arguments: list[ArgumentNode],
    callee_node: ASTNode | None,
    bound_slots: dict[int, ArgumentNode],
    arg_param_indices: list[int | None],
    expected_mutabilities: list[bool] | None = None,
    expected_moves: list[bool] | None = None,
    is_extern_callee: bool = False,
    skip_explicit_self_slot: bool = False,
  ) -> None:
    """Attaches canonicalized argument order and eval-temp flags for codegen."""
    call_res = self.context.get_or_create_call(call_node)
    if not bound_slots:
      call_res.resolved_arguments = []
      call_res.omitted_arg_slots = set()
      call_res.requires_eval_order_temps = False
      call_res.eval_order_slots = []
      call_res.var_param_slots = set()
      call_res.move_param_slots = set()
      return

    max_idx = max(bound_slots.keys())
    call_res.resolved_arguments = [
      bound_slots[i].expr if i in bound_slots else LiteralNode(None, "none")
      for i in range(max_idx + 1)
    ]
    call_res.omitted_arg_slots = {
      i for i in range(max_idx + 1) if i not in bound_slots
    }
    if not is_extern_callee and expected_mutabilities:
      call_res.var_param_slots = {
        i
        for i in bound_slots
        if i < len(expected_mutabilities)
        and expected_mutabilities[i]
        and not (skip_explicit_self_slot and i == 0)
      }
    else:
      call_res.var_param_slots = set()
    if expected_moves:
      call_res.move_param_slots = {
        i
        for i in bound_slots
        if i < len(expected_moves)
        and expected_moves[i]
        and not (skip_explicit_self_slot and i == 0)
      }
    else:
      call_res.move_param_slots = set()
    valid_slots = [p for p in arg_param_indices if p is not None]
    is_reordered = any(
      valid_slots[k] > valid_slots[k + 1] for k in range(len(valid_slots) - 1)
    )
    eval_exprs: list[Any] = [a.expr for a in arguments]
    if isinstance(callee_node, MemberAccessNode):
      eval_exprs.append(callee_node.receiver)
    elif callee_node is not None and not isinstance(
      callee_node, IdentifierNode
    ):
      eval_exprs.append(callee_node)
    has_side_effects = any(not self._is_expr_pure(e) for e in eval_exprs)
    # Only emit evaluation-order temporaries when named args reorder impure
    # exprs.
    call_res.requires_eval_order_temps = bool(is_reordered and has_side_effects)
    call_res.eval_order_slots = valid_slots

  def _check_testing_assertion_call(
    self,
    arguments: list[ArgumentNode],
    callee_node: ASTNode | None = None,
    call_node: CallNode | None = None,
  ) -> Type:
    """Validates std.testing assertion calls and resolves their return type."""
    return check_testing_assertion_call(
      self, arguments, callee_node=callee_node, call_node=call_node
    )

  def _bind_call_argument(
    self,
    idx: int,
    arg: ArgumentNode,
    *,
    seen_named: bool,
    has_named_params: bool,
    expected_param_names: list[str],
    num_params: int,
    bound_slots: dict[int, ArgumentNode],
  ) -> tuple[int | None, bool, bool]:
    """Resolves a single call argument to its parameter slot index.

    Returns `(param_idx, updated_seen_named, had_binding_error)`.
    """
    if arg.name:
      if not has_named_params:
        self.error(
          f"Named argument '{arg.name}' is not supported when calling "
          "an unnamed function type.",
          node=arg,
        )
        return None, True, True
      if arg.name not in expected_param_names:
        self.error(f"Unexpected named argument '{arg.name}'.", node=arg)
        return None, True, True
      cand_idx = expected_param_names.index(arg.name)
      if cand_idx in bound_slots:
        self.error(
          f"Multiple values provided for parameter '{arg.name}'.",
          node=arg,
        )
        return None, True, True
      bound_slots[cand_idx] = arg
      return cand_idx, True, False

    if seen_named:
      self.error(
        "Positional argument cannot follow a named argument.",
        node=arg,
      )
      return None, True, True
    if idx >= num_params:
      self.error("Too many arguments passed to call.", node=arg)
      return None, False, True
    bound_slots[idx] = arg
    return idx, False, False

  def _check_missing_required_args(
    self,
    min_required: int,
    bound_slots: dict[int, ArgumentNode],
    expected_param_names: list[str],
    call_node: CallNode | None,
  ) -> bool:
    has_missing = False
    for m_idx in range(min_required):
      if m_idx not in bound_slots:
        p_name = (
          expected_param_names[m_idx]
          if m_idx < len(expected_param_names)
          else f"p{m_idx}"
        )
        self.error(
          f"Missing required argument for parameter '{p_name}'.",
          node=call_node,
        )
        has_missing = True
    return has_missing

  @staticmethod
  def _slice_signature_params(
    signature: FunctionType,
    callee_node: ASTNode | None,
    is_constructor: bool,
  ) -> tuple[list[Type], list[str], list[bool], list[bool], bool]:
    """Extracts expected param metadata, slicing off implicit `self`."""
    p_types = signature.param_types
    p_names = signature.param_names or []
    p_muts = signature.param_mutabilities or []
    p_moves = signature.param_moves or []
    has_implicit_self = (
      signature.has_self
      and bool(p_names)
      and p_names[0] == "self"
      and len(p_types) == len(p_names)
      and (isinstance(callee_node, MemberAccessNode) or is_constructor)
    )
    if has_implicit_self:
      return p_types[1:], p_names[1:], p_muts[1:], p_moves[1:], True
    return p_types, p_names, p_muts, p_moves, False
