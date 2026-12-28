"""Unit tests for shared backend-agnostic lowering plans and Python lambda lifting.

Validates `OptionalExtractPlan`, `MapGetOrInsertPlan`, and unified Python
capture-bearing lambda lowering (`_lambda_needs_py_lifting` ->
`_emit_lifted_lambda`) across Python and Lua backends.
"""

from __future__ import annotations

import subprocess
import sys
import unittest

from sapphire.code_gen.base_transpiler_lowering import OptionalExtractKind
from sapphire.code_gen.lua_transpiler import LuaTranspiler
from sapphire.code_gen.python_transpiler import PythonTranspiler
from sapphire.parser.ast import (
  ArgumentNode,
  CallNode,
  IdentifierNode,
  IndexExprNode,
  LiteralNode,
  MemberAccessNode,
)
from sapphire.parser.ast_builder import ASTBuilder
from sapphire.parser.parse_utils import parse_source
from sapphire.semantics.type_checker import TypeChecker
from sapphire.semantics.types import (
  ArrayType,
  MapType,
  OptionalType,
  PrimitiveType,
  RefType,
  SharedRefType,
)


def _check_ast(source: str):
  """Parses and type-checks *source*, returning `(ast, semantic_context)`."""
  tree = parse_source(source).tree
  ast = ASTBuilder().visit(tree)
  checker = TypeChecker()
  checker.check(ast)
  if checker.errors:
    raise AssertionError(f"Type errors:\n{checker.errors}")
  return ast, checker.context


def _run_py(source: str) -> str:
  """Compiles *source* to Python and returns stripped stdout."""
  ast, ctx = _check_ast(source)
  py_code = PythonTranspiler(semantic_context=ctx).transpile(ast)
  proc = subprocess.run(
    [sys.executable, "-c", py_code],
    capture_output=True,
    text=True,
    check=True,
  )
  return proc.stdout.strip()


class TestBaseTranspilerLoweringPlans(unittest.TestCase):
  """Tests for `_plan_optional_extract` and `_plan_map_get_or_insert`."""

  def test_plan_optional_extract_all_receiver_kinds(self) -> None:
    """Classifies IDENT, MEMBER, ARRAY_INDEX, MAP_INDEX, and unsupported calls."""
    pt = PythonTranspiler()
    lt = LuaTranspiler()

    # Non-member callee returns None.
    plain_call = CallNode(IdentifierNode("extract"), [])
    self.assertIsNone(pt._plan_optional_extract(plain_call))
    self.assertIsNone(lt._plan_optional_extract(plain_call))

    # Unsupported receiver (e.g. literal) returns None.
    lit_call = CallNode(
      MemberAccessNode(LiteralNode(1, "int"), "extract", False), []
    )
    self.assertIsNone(pt._plan_optional_extract(lit_call))

    # IDENT receiver.
    ident_recv = IdentifierNode("opt_val")
    ident_call = CallNode(MemberAccessNode(ident_recv, "extract", False), [])
    for backend in (pt, lt):
      plan = backend._plan_optional_extract(ident_call)
      assert plan is not None
      self.assertIs(plan.kind, OptionalExtractKind.IDENT)
      self.assertIs(plan.receiver, ident_recv)

    # MEMBER receiver (fallback mangling when no SemanticContext is attached).
    owner = IdentifierNode("holder")
    mem_recv = MemberAccessNode(owner, "from", False)
    mem_call = CallNode(MemberAccessNode(mem_recv, "extract", False), [])
    py_mem = pt._plan_optional_extract(mem_call)
    assert py_mem is not None
    self.assertIs(py_mem.kind, OptionalExtractKind.MEMBER)
    self.assertIs(py_mem.receiver, owner)
    self.assertEqual(py_mem.member_name, pt._mangle_name("from"))

    # ARRAY_INDEX and MAP_INDEX unwrap Optional/Ref/SharedRef container types.
    int_t = PrimitiveType("int")
    str_t = PrimitiveType("String")
    arr_expr = IdentifierNode("arr_box")
    map_expr = IdentifierNode("map_box")
    idx_expr = LiteralNode(0, "int")
    key_expr = LiteralNode("k", "string")
    arr_idx_call = CallNode(
      MemberAccessNode(IndexExprNode(arr_expr, idx_expr), "extract", False), []
    )
    map_idx_call = CallNode(
      MemberAccessNode(IndexExprNode(map_expr, key_expr), "extract", False), []
    )
    wrapped_arr_t = OptionalType(RefType(ArrayType(OptionalType(int_t))))
    wrapped_map_t = SharedRefType(MapType(str_t, OptionalType(int_t)))

    class _FakeCtx:
      def __init__(self) -> None:
        self._types = {id(arr_expr): wrapped_arr_t, id(map_expr): wrapped_map_t}

      def get_type(self, node):
        return self._types.get(id(node))

      def get_member_resolution(self, _node):
        return None

    pt.semantic_context = _FakeCtx()
    lt.semantic_context = _FakeCtx()
    for backend in (pt, lt):
      arr_plan = backend._plan_optional_extract(arr_idx_call)
      map_plan = backend._plan_optional_extract(map_idx_call)
      assert arr_plan is not None and map_plan is not None
      self.assertIs(arr_plan.kind, OptionalExtractKind.ARRAY_INDEX)
      self.assertIs(arr_plan.container_expr, arr_expr)
      self.assertIs(arr_plan.index_expr, idx_expr)
      self.assertIs(map_plan.kind, OptionalExtractKind.MAP_INDEX)
      self.assertIs(map_plan.container_expr, map_expr)
      self.assertIs(map_plan.index_expr, key_expr)

  def test_plan_map_get_or_insert_positional_named_and_invalid(self) -> None:
    """Produces typed MapGetOrInsertPlan for positional/named args or None."""
    pt = PythonTranspiler()
    self.assertIsNone(
      pt._plan_map_get_or_insert(CallNode(IdentifierNode("f"), []))
    )
    recv = IdentifierNode("cache")
    k_expr = LiteralNode("a", "string")
    d_expr = LiteralNode(42, "int")
    incomplete = CallNode(
      MemberAccessNode(recv, "get_or_insert", False),
      [ArgumentNode(None, k_expr)],
    )
    self.assertIsNone(pt._plan_map_get_or_insert(incomplete))

    named_call = CallNode(
      MemberAccessNode(recv, "get_or_insert", False),
      [ArgumentNode("default", d_expr), ArgumentNode("key", k_expr)],
    )
    plan = pt._plan_map_get_or_insert(named_call)
    assert plan is not None
    self.assertIs(plan.receiver, recv)
    self.assertIs(plan.key_expr, k_expr)
    self.assertIs(plan.default_expr, d_expr)
    self.assertIsNone(plan.value_type)

  def test_unified_python_capture_bearing_lambda_lifting(self) -> None:
    """Capture-bearing Python lambdas lift cleanly without double-IIFEs."""
    source = """
    struct Box {
      var val: int;
    }
    func main() {
      var x = 10;
      let f_copy = [copy x] (y: int) -> x + y;
      x = 99;
      let shared = SharedRef(Box { val = 7 });
      let f_shared = () -> shared.val;
      var loop_fns: [() -> int] = [];
      for i in range(0, 3) {
        loop_fns.push(() -> i * 10);
      }
      var picked_val = 5;
      let f_cond = true ? [copy picked_val] () -> picked_val : () -> 0;
      picked_val = 500;
      let trivial = (n: int) -> n + 1;
      print(f"{f_copy(5)},{f_shared()},{loop_fns[0]()},{loop_fns[2]()},{f_cond()},{trivial(4)}");
    }
    """
    ast, ctx = _check_ast(source)
    py_code = PythonTranspiler(semantic_context=ctx).transpile(ast)
    # Capture-bearing lambdas use lifted factory defs instead of double IIFEs.
    self.assertNotIn("((lambda ", py_code)
    self.assertIn("def _make__lambda_", py_code)
    # Capture-free expression lambda inside a function is still hoisted.
    self.assertIn("def _sp_fn_", py_code)
    self.assertEqual(_run_py(source), "15,7,0,20,5,5")


if __name__ == "__main__":
  unittest.main()
