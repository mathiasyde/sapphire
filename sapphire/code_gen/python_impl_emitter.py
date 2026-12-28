"""Impl-member, teardown, and parameter-setup codegen for PythonTranspiler.

Extracted from `sapphire/code_gen/python_decl_emitter.py`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, override

from sapphire.code_gen.base_transpiler import is_coroutine_func
from sapphire.parser.ast import (
  ASTNode,
  FuncDeclNode,
  ImplMemberNode,
  LambdaNode,
  MatchExprNode,
  ReturnNode,
  StructFieldNode,
  YieldNode,
)

if TYPE_CHECKING:
  from sapphire.code_gen.python_transpiler import (
    PythonTranspiler as _PythonTranspilerBase,
  )
else:
  _PythonTranspilerBase = object


class PythonImplMixin(_PythonTranspilerBase):
  """Emits Python impl methods, RAII teardowns, and function parameter setup."""

  def _emit_py_diamond_del_guard(self, cls_name: str) -> None:
    """Emits per-class destruction tracking for diamond-destructible structs."""
    self.newline()
    self.emit(
      "_sp_destroyed = _sp_builtins.getattr("
      "self, '_sapphire_destroyed_classes_', None)"
    )
    self.newline()
    self.emit("if _sp_destroyed is None:")
    self.indent()
    self.newline()
    self.emit("_sp_destroyed = _sp_builtins.set()")
    self.newline()
    self.emit("self._sapphire_destroyed_classes_ = _sp_destroyed")
    self.dedent()
    self.newline()
    self.emit(f"if '{cls_name}' in _sp_destroyed:")
    self.indent()
    self.newline()
    self.emit("return")
    self.dedent()
    self.newline()
    self.emit(f"_sp_destroyed.add('{cls_name}')")

  def _emit_py_mark_disposed(
    self, struct_name: str | None, cls_name: str
  ) -> None:
    """Marks the instance disposed at the end of `_sapphire_destroy`."""
    needs_type_check = bool(
      cls_name
      and struct_name
      and (
        struct_name in self._local_parent_names
        or struct_name in self._exported_symbols
      )
    )
    self.newline()
    if needs_type_check:
      self.emit(
        f"if _sp_builtins.type(self)._sapphire_destroy "
        f"is {cls_name}._sapphire_destroy:"
      )
      self.indent()
      self.newline()
      self.emit("self._sapphire_disposed_ = True")
      self.dedent()
    else:
      self.emit("self._sapphire_disposed_ = True")

  @classmethod
  def _body_has_coroutine_yield(cls, node: Any) -> bool:
    """Returns True if *node* contains a coroutine YieldNode (outside match)."""
    if node is None:
      return False
    if isinstance(node, YieldNode):
      return True
    if isinstance(node, (MatchExprNode, LambdaNode, FuncDeclNode)):
      return False
    if isinstance(node, list):
      return any(cls._body_has_coroutine_yield(item) for item in node)
    if isinstance(node, ASTNode):
      for k, v in node.iter_fields():
        if (
          not k.startswith("_")
          and isinstance(v, (ASTNode, list))
          and cls._body_has_coroutine_yield(v)
        ):
          return True
    return False

  @classmethod
  def _body_has_return(cls, node: Any) -> bool:
    """Returns True if *node* contains a ReturnNode (outside nested funcs)."""
    if node is None:
      return False
    if isinstance(node, ReturnNode):
      return True
    if isinstance(node, (LambdaNode, FuncDeclNode)):
      return False
    if isinstance(node, list):
      return any(cls._body_has_return(item) for item in node)
    if isinstance(node, ASTNode):
      for k, v in node.iter_fields():
        if (
          not k.startswith("_")
          and isinstance(v, (ASTNode, list))
          and cls._body_has_return(v)
        ):
          return True
    return False

  def _emit_struct_auto_teardown(
    self, struct_name: str, call_parents: bool = True
  ) -> None:
    """Emits LIFO `_sapphire_del` calls for destructible fields and parents."""
    emitted = False
    for f_name in reversed(
      self.struct_destructible_fields.get(struct_name, [])
    ):
      self.newline()
      self.emit(
        "_sapphire_del(_sp_builtins.getattr("
        f"self, '{self._mangle_name(f_name)}', None))"
      )
      emitted = True
    if call_parents:
      for p_name in reversed(self.struct_parent_names.get(struct_name, [])):
        if p_name in self.structs_with_destructor:
          self.newline()
          self.emit(f"{self._mangle_dotted(p_name)}._sapphire_destroy(self)")
          emitted = True
    if not emitted:
      self.newline()
      self.emit("pass")

  @override
  def visit_StructFieldNode(self, node: StructFieldNode) -> None:
    # Fields are dynamically initialized in __init__, so we do not declare them
    # at class level.
    pass

  def _emit_coro_impl_member(
    self,
    node: ImplMemberNode,
    func: FuncDeclNode,
    func_name: str,
    params: list[str],
    raw_params: list[str],
    assigned_globals: set[str],
    cur_cls: str,
  ) -> None:
    """Emits a coroutine impl method and its backing Python generator."""
    needs_dummy_yield = not self._body_has_coroutine_yield(func.body)
    is_static = node.modifier == "static"
    arg_tail = f", {', '.join(raw_params)}" if raw_params else ""
    if cur_cls:
      gen_name = f"_sp_gen_{func_name}"
      self.newline()
      if is_static:
        self.emit("@_sp_builtins.staticmethod")
        self.newline()
      self.emit(f"def {gen_name}({', '.join(raw_params)}):")
      self.indent()
      if assigned_globals:
        self.newline()
        self.emit(f"global {', '.join(sorted(assigned_globals))}")
      self.visit(func.body)
      if needs_dummy_yield:
        self.newline()
        self.emit("if False: yield")
      self.dedent()
      self.newline()
      if is_static:
        self.emit("@_sp_builtins.staticmethod")
        self.newline()
      self.emit(f"def {func_name}({', '.join(params)}):")
      self.indent()
      self._emit_deferred_default_inits(func.parameters)
      self.newline()
      self.emit(f"return _SapphireCoroutine({cur_cls}.{gen_name}{arg_tail})")
      self.dedent()
      return

    self.newline()
    if is_static:
      self.emit("@_sp_builtins.staticmethod")
      self.newline()
    self.emit(f"def {func_name}({', '.join(params)}):")
    self.indent()
    self._emit_deferred_default_inits(func.parameters)
    self.newline()
    self.emit(f"def _gen_{func_name}({', '.join(raw_params)}):")
    self.indent()
    if assigned_globals:
      self.newline()
      self.emit(f"global {', '.join(sorted(assigned_globals))}")
    self.visit(func.body)
    if needs_dummy_yield:
      self.newline()
      self.emit("if False: yield")
    self.dedent()
    self.newline()
    self.emit(f"return _SapphireCoroutine(_gen_{func_name}{arg_tail})")
    self.dedent()

  def _emit_regular_impl_member(
    self,
    node: ImplMemberNode,
    func: FuncDeclNode,
    func_name: str,
    params: list[str],
    assigned_globals: set[str],
    cur_struct: str | None,
    cur_cls: str,
  ) -> None:
    """Emits a non-coroutine impl method, including `__del__` teardown hooks."""
    self.newline()
    if node.modifier == "static":
      self.emit("@_sp_builtins.staticmethod")
      self.newline()
    self.emit(f"def {func_name}({', '.join(params)}):")
    self.indent()
    if func.name == "__del__" and (
      not cur_struct or cur_struct in self._diamond_destructible_structs
    ):
      self._emit_py_diamond_del_guard(cur_cls)
    if assigned_globals:
      self.newline()
      self.emit(f"global {', '.join(sorted(assigned_globals))}")
    self._emit_deferred_default_inits(func.parameters)
    if func.name == "__init__" and func.base_initializers:
      self._emit_base_initializers(func.base_initializers)
    has_auto_teardown = bool(
      func.name == "__del__"
      and cur_struct
      and cur_struct not in self.proto_structs
      and (
        self.struct_destructible_fields.get(cur_struct)
        or any(
          p in self.structs_with_destructor
          for p in self.struct_parent_names.get(cur_struct, [])
        )
      )
    )
    if func.name != "__del__":
      self.visit(func.body)
      self.dedent()
      return

    # Wrap `__del__` in `try/finally` when it contains an early `return` so
    # field/parent LIFO teardown and disposal marking still run.
    if self._body_has_return(func.body):
      self.newline()
      self.emit("try:")
      self.indent()
      self.visit(func.body)
      self.dedent()
      self.newline()
      self.emit("finally:")
      self.indent()
      if has_auto_teardown and cur_struct is not None:
        self._emit_struct_auto_teardown(cur_struct, call_parents=True)
      self._emit_py_mark_disposed(cur_struct, cur_cls)
      self.dedent()
    else:
      self.visit(func.body)
      if has_auto_teardown and cur_struct is not None:
        self._emit_struct_auto_teardown(cur_struct, call_parents=True)
      self._emit_py_mark_disposed(cur_struct, cur_cls)
    self.dedent()

  @override
  def visit_ImplMemberNode(self, node: ImplMemberNode) -> None:
    func = node.func_decl
    if any(a.name == "test" for a in func.annotations) and not self.test_mode:
      return

    # Rename __init__ -> _init_sapphire and __del__ -> _sapphire_destroy
    if func.name == "__init__":
      func_name = "_init_sapphire"
    elif func.name == "__del__":
      func_name = "_sapphire_destroy"
    else:
      func_name = self._mangle_name(func.name)

    params: list[str] = []
    raw_params: list[str] = []
    param_raw_names: set[str] = set()
    if node.modifier != "static":
      params.append("self")
      raw_params.append("self")
      param_raw_names.add("self")
    for p in func.parameters:
      if p.name != "self":
        params.append(self._format_param(p))
        raw_params.append(self._mangle_name(p.name))
        param_raw_names.add(p.name)

    prev_state = (
      self._lexical_scopes,
      self._identifier_map,
      self._var_param_boxes,
      self._current_func_globals,
      self._loop_vars_stack,
      self._plain_local_containers,
      self._current_return_types,
      self._current_coro_yield_type,
    )
    assigned_globals = self._find_assigned_globals(
      [func.base_initializers, func.body], local_params=set(raw_params)
    )
    self._lexical_scopes = [set(param_raw_names)]
    export_ann = next((a for a in func.annotations if a.name == "export"), None)
    unboxed_names = (
      self._get_method_unboxed_var_param_names(node, self._current_struct_name)
      if self._current_struct_name
      else set()
    )
    self._setup_py_func_params(
      func.parameters,
      func.body,
      unboxed_names=set() if export_ann else unboxed_names,
      skip_boxing=bool(export_ann),
    )
    self._current_func_globals = set(assigned_globals)
    self._loop_vars_stack = []
    self._plain_local_containers = set()
    self._current_return_types = self._resolve_func_return_types(func)
    self._current_coro_yield_type = self._resolve_coro_yield_type(func)
    self._in_function_depth += 1
    try:
      cur_struct = self._current_struct_name
      cur_cls = self._mangle_name(cur_struct) if cur_struct else ""
      if is_coroutine_func(func):
        self._emit_coro_impl_member(
          node, func, func_name, params, raw_params, assigned_globals, cur_cls
        )
      else:
        self._emit_regular_impl_member(
          node,
          func,
          func_name,
          params,
          assigned_globals,
          cur_struct,
          cur_cls,
        )
    finally:
      self._in_function_depth -= 1
      (
        self._lexical_scopes,
        self._identifier_map,
        self._var_param_boxes,
        self._current_func_globals,
        self._loop_vars_stack,
        self._plain_local_containers,
        self._current_return_types,
        self._current_coro_yield_type,
      ) = prev_state

    if export_ann and export_ann.arg:
      alias_name = self._mangle_name(export_ann.arg)
      if alias_name != func_name:
        self.newline()
        self.emit(f"{alias_name} = {func_name}")

  def _setup_py_func_params(
    self,
    parameters: list[Any],
    body: Any,
    *,
    unboxed_names: set[str] | None = None,
    skip_boxing: bool = False,
  ) -> None:
    """Resets `var`-param boxes and registers consuming `move`-param RAII."""
    self._identifier_map = {}
    self._var_param_boxes = {}
    if not skip_boxing:
      skip_set = unboxed_names or set()
      for p in parameters:
        if (
          p.name != "self"
          and self._is_var_param(p)
          and p.name not in skip_set
        ):
          mangled_p = self._mangle_name(p.name)
          self._var_param_boxes[p.name] = mangled_p
          self._identifier_map[p.name] = f"{mangled_p}[0]"
    self._register_consuming_param_destructibles(parameters, body)
