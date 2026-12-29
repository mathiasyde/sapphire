"""Unit tests for unused import and unused variable semantic warnings."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from sapphire.common.error_codes import WarningCode
from sapphire.semantics.type_checker import SemanticError, TypeChecker
from testing.test_utils import parse_source


def _check(
  code: str, *, file_path: str | None = None
) -> TypeChecker:
  ast = parse_source(code, file_path=file_path)
  checker = TypeChecker(source_file_path=file_path, source_content=code)
  checker.check(ast)
  return checker


class UnusedLintsTest(unittest.TestCase):
  """Tests W_UNUSED_IMPORT and W_UNUSED_VARIABLE diagnostics and edge cases."""

  def test_unused_import_simple_and_aliased(self):
    code = (
      "import std.math;\n"
      "import std.os as os_lib;\n"
      "func main() {}\n"
    )
    checker = _check(code)
    self.assertEqual(len(checker.diagnostics), 2)
    d0, d1 = checker.diagnostics
    self.assertEqual(d0.severity, "warning")
    self.assertEqual(d0.code, WarningCode.W_UNUSED_IMPORT)
    self.assertEqual(d0.tags, ["unnecessary"])
    self.assertEqual(d0.line, 1)
    self.assertIn("Unused import 'std.math'", d0.message)

    self.assertEqual(d1.code, WarningCode.W_UNUSED_IMPORT)
    self.assertEqual(d1.tags, ["unnecessary"])
    self.assertEqual(d1.line, 2)
    self.assertIn("Unused import 'std.os' as 'os_lib'", d1.message)

  def test_import_used_via_calls_types_inheritance_traits_and_exports(self):
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      (root / "helper.sp").write_text(
        "export {\n"
        "  Base,\n"
        "  Drawable,\n"
        "  Dir,\n"
        "  SIZE,\n"
        "  make_base,\n"
        "}\n"
        "let SIZE = 3;\n"
        "enum Dir { North, South }\n"
        "trait Drawable { func draw(); }\n"
        "struct Base { var id: int = 0; }\n"
        "impl Base { func __init__(id: int) { self.id = id; } }\n"
        "func make_base(): Base { return Base(1); }\n",
        encoding="utf-8",
      )
      (root / "reexport_src.sp").write_text(
        "export { Tag }\nenum Tag { A, B }\n",
        encoding="utf-8",
      )
      (root / "generic_src.sp").write_text(
        "export { id_int }\nfunc id_int(v: int): int { return v; }\n",
        encoding="utf-8",
      )

      # 1. Used via inheritance, base initializer, trait impl, match, array size
      main_sp = root / "main.sp"
      main_code = (
        "import helper;\n"
        "import reexport_src;\n"
        "import generic_src;\n"
        "export { reexport_src.Tag }\n"
        "struct Child: helper.Base {}\n"
        "impl Child {\n"
        "  func __init__(id: int): helper.Base(id) {}\n"
        "}\n"
        "impl helper.Drawable for Child {\n"
        "  func draw() {}\n"
        "}\n"
        "func uninstantiated_generic<T>(val: T): T {\n"
        "  let _n = generic_src.id_int(1);\n"
        "  return val;\n"
        "}\n"
        "func demo(d: helper.Dir, arr: [int; helper.SIZE]): int {\n"
        "  let b = helper.make_base();\n"
        "  let delta = match d {\n"
        "    helper.Dir.North -> 1,\n"
        "    ... -> 0,\n"
        "  };\n"
        "  return b.id + delta + arr[0];\n"
        "}\n"
      )
      main_sp.write_text(main_code, encoding="utf-8")
      checker = _check(main_code, file_path=str(main_sp))
      self.assertEqual(checker.warnings, [])

  def test_shadowed_import_still_warns_unused(self):
    code = (
      "import std.math;\n"
      "func demo(): int {\n"
      "  let math = 42;\n"
      "  return math;\n"
      "}\n"
    )
    checker = _check(code)
    self.assertEqual(len(checker.diagnostics), 1)
    self.assertEqual(checker.diagnostics[0].code, WarningCode.W_UNUSED_IMPORT)
    self.assertIn("std.math", checker.diagnostics[0].message)

    code_param = (
      "import std.math;\n"
      "func demo(math: int): int {\n"
      "  return math;\n"
      "}\n"
    )
    checker_param = _check(code_param)
    self.assertEqual(len(checker_param.diagnostics), 1)
    self.assertEqual(
      checker_param.diagnostics[0].code, WarningCode.W_UNUSED_IMPORT
    )

  def test_unused_local_multi_binding_and_exact_span(self):
    code = (
      "func pair(): int, int { return 1, 2; }\n"
      "func main() {\n"
      "  let used, unused_b = pair();\n"
      "  print(f\"{used}\");\n"
      "}\n"
    )
    checker = _check(code)
    self.assertEqual(len(checker.diagnostics), 1)
    diag = checker.diagnostics[0]
    self.assertEqual(diag.code, WarningCode.W_UNUSED_VARIABLE)
    self.assertEqual(diag.tags, ["unnecessary"])
    self.assertEqual(diag.line, 3)
    self.assertEqual(diag.column, len("  let used, "))
    self.assertEqual(diag.length, len("unused_b"))
    self.assertIn("Unused variable 'unused_b'", diag.message)

  def test_assigned_only_var_warns_while_field_index_compound_and_move_use(
    self,
  ):
    code = (
      "struct Box { var n: int; }\n"
      "func main() {\n"
      "  var dead = 0;\n"
      "  dead = 1;\n"
      "  var acc = 0;\n"
      "  acc += 1;\n"
      "  var b = Box { n = 1 };\n"
      "  b.n = 2;\n"
      "  var arr = [1, 2];\n"
      "  arr[0] = 3;\n"
      "  let src = Box { n = 5 };\n"
      "  let dst = move src;\n"
      "  let snap = copy dst;\n"
      "  let cb = () -> int { return snap.n; };\n"
      "  print(f\"{cb()}\");\n"
      "}\n"
    )
    checker = _check(code)
    self.assertEqual(len(checker.diagnostics), 1)
    self.assertEqual(checker.diagnostics[0].code, WarningCode.W_UNUSED_VARIABLE)
    self.assertIn("Unused variable 'dead'", checker.diagnostics[0].message)

  def test_shadowing_and_redeclaration_rhs_evaluation_order(self):
    code = (
      "func main() {\n"
      "  let outer_unused = 1;\n"
      "  let outer_used = 10;\n"
      "  {\n"
      "    let outer_unused = 2;\n"
      "    print(f\"{outer_unused}\");\n"
      "    let outer_used = outer_used + 1;\n"
      "    let _ = outer_used;\n"
      "  }\n"
      "}\n"
    )
    checker = _check(code)
    self.assertEqual(len(checker.diagnostics), 1)
    self.assertEqual(checker.diagnostics[0].line, 2)
    self.assertIn("outer_unused", checker.diagnostics[0].message)

  def test_for_if_let_and_guard_let_bindings(self):
    code = (
      "func demo(opt: int?, m: [String: int]) {\n"
      "  for i in range(3) {\n"
      "    print(\"tick\");\n"
      "  }\n"
      "  for k, v in m {\n"
      "    print(f\"{v}\");\n"
      "  }\n"
      "  for _, v2 in m {\n"
      "    print(f\"{v2}\");\n"
      "  }\n"
      "  if let val ?= opt {\n"
      "    print(\"present\");\n"
      "  }\n"
      "  let outer = 5;\n"
      "  guard let g ?= opt else {\n"
      "    print(f\"{outer}\");\n"
      "    return;\n"
      "  }\n"
      "  let _ = g;\n"
      "}\n"
    )
    checker = _check(code)
    names = [d.message for d in checker.diagnostics]
    self.assertEqual(len(names), 3, names)
    self.assertIn("Unused variable 'i'", names[0])
    self.assertIn("Unused variable 'k'", names[1])
    self.assertIn("Unused variable 'val'", names[2])
    self.assertIn("!= none", checker.diagnostics[2].hint or "")

  def test_module_vars_exports_extern_array_size_and_raii_guards(self):
    code = (
      "export {\n"
      "  PUBLIC_CONST,\n"
      "}\n"
      "let PUBLIC_CONST = 1;\n"
      "let PRIVATE_UNUSED = 2;\n"
      "let _IGNORED = 3;\n"
      "let ARR_LEN = 2;\n"
      "@extern\n"
      "var host_global: int;\n"
      "struct Guard { var id: int; }\n"
      "impl Guard { func __del__() {} }\n"
      "struct Holder { var g: Guard; }\n"
      "func demo(unused_param: int): int {\n"
      "  let arr: [int; ARR_LEN] = [1, 2];\n"
      "  let g = Guard { id = 1 };\n"
      "  let h = Holder { g = Guard { id = 2 } };\n"
      "  let _discarded = 99;\n"
      "  let _ = 100;\n"
      "  return arr[0];\n"
      "}\n"
    )
    checker = _check(code)
    self.assertEqual(len(checker.diagnostics), 1)
    self.assertEqual(checker.diagnostics[0].code, WarningCode.W_UNUSED_VARIABLE)
    self.assertIn("PRIVATE_UNUSED", checker.diagnostics[0].message)

  def test_semantic_errors_suppress_cascading_unused_warnings(self):
    code = (
      "import std.math;\n"
      "func main() {\n"
      "  let x: int = \"bad\";\n"
      "}\n"
    )
    ast = parse_source(code)
    checker = TypeChecker(source_content=code)
    with self.assertRaises(SemanticError):
      checker.check(ast)
    self.assertEqual(checker.warnings, [])

  def test_clone_while_yield_ternary_cast_map_and_optional_raii(self):
    code = (
      "proto Unit { var hp: int = 10; }\n"
      "struct Guard { var id: int; }\n"
      "impl Guard { func __del__() {} }\n"
      "func gen(limit: int): Coroutine<int> {\n"
      "  var n = 0;\n"
      "  while n < limit {\n"
      "    yield n;\n"
      "    n += 1;\n"
      "  }\n"
      "}\n"
      "func demo(flag: bool): float {\n"
      "  var arena = Arena();\n"
      "  let base = Unit { hp = 10 } in arena;\n"
      "  let boost = 5;\n"
      "  let cloned = clone base { self.hp = boost; };\n"
      "  let opt_guard: Guard? = Guard { id = 1 };\n"
      "  let ref_guard = Ref(Guard { id = 2 });\n"
      "  let key = \"k\";\n"
      "  let tbl: [String: int] = { key: cloned.hp };\n"
      "  let picked = flag ? tbl[key] : 0;\n"
      "  if let hdr = picked; hdr > 0 {\n"
      "    print(\"pos\");\n"
      "  }\n"
      "  let unused_hdr_opt: int = 1;\n"
      "  if let h2 = unused_hdr_opt; true {\n"
      "    print(\"unused_header\");\n"
      "  }\n"
      "  return (picked as float);\n"
      "}\n"
    )
    checker = _check(code)
    self.assertEqual(len(checker.diagnostics), 1)
    self.assertEqual(checker.diagnostics[0].code, WarningCode.W_UNUSED_VARIABLE)
    self.assertIn("Unused variable 'h2'", checker.diagnostics[0].message)
    self.assertIn("Prefix with '_h2'", checker.diagnostics[0].hint or "")

  def test_generics_function_types_multi_expr_and_statement_match(self):
    code = (
      "struct Box<T> { var v: T; }\n"
      "trait Wrap<T> { func get(): T; }\n"
      "impl Wrap<T> for Box<T> {\n"
      "  func get(): T { return self.v; }\n"
      "}\n"
      "func id<T>(x: T): T { return x; }\n"
      "func apply(fn: (int) -> int, x: int): int { return fn(x); }\n"
      "func demo(opt: int?): int {\n"
      "  let a, b = 1, 2;\n"
      "  guard let g ?= opt; g > 0 else { return a; }\n"
      "  let boxed = Box<int> { v = g };\n"
      "  let inc = (n: int) -> n + b;\n"
      "  let out = apply(inc, id<int>(boxed.get()));\n"
      "  match out {\n"
      "    0 -> print(\"zero\"),\n"
      "    ... -> print(f\"{out}\"),\n"
      "  }\n"
      "  return out;\n"
      "}\n"
    )
    checker = _check(code)
    self.assertEqual(checker.warnings, [])

  def test_module_type_alias_used_only_in_type_annotations(self):
    """Issue #297: module-level type aliases in type positions are used."""
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      (root / "models.sp").write_text(
        "export { Widget, Drawable, Box, id }\n"
        "struct Widget { var value: int = 0; }\n"
        "trait Drawable { func draw(): int; }\n"
        "impl Drawable for Widget {\n"
        "  func draw(): int { return self.value; }\n"
        "}\n"
        "struct Box<T> { var item: T; }\n"
        "func id<T>(x: T): T { return copy x; }\n",
        encoding="utf-8",
      )
      main_sp = root / "main.sp"
      main_code = (
        "import models;\n"
        "export { ExportedWidget }\n"
        "let ExportedWidget = models.Widget;\n"
        "let _IgnoredWidget = models.Widget;\n"
        "let Widget = models.Widget;\n"
        "let FieldWidget = models.Widget;\n"
        "let OptWidget = models.Widget;\n"
        "let ArrWidget = models.Widget;\n"
        "let MapWidget = models.Widget;\n"
        "let FnArgWidget = models.Widget;\n"
        "let FnRetWidget = models.Widget;\n"
        "let GenArgWidget = models.Widget;\n"
        "let CallArgWidget = models.Widget;\n"
        "let DynDrawable = models.Drawable;\n"
        "let ChainedBase = models.Widget;\n"
        "let ChainedWidget = ChainedBase;\n"
        "let RetWidget = models.Widget;\n"
        "struct Holder {\n"
        "  var inner: FieldWidget;\n"
        "}\n"
        "func read_value(w: Widget): int {\n"
        "  return w.value;\n"
        "}\n"
        "func check_types(\n"
        "  h: Holder,\n"
        "  opt: OptWidget?,\n"
        "  arr: [ArrWidget],\n"
        "  tbl: [String: MapWidget],\n"
        "  cb: (FnArgWidget) -> FnRetWidget,\n"
        "  boxed: models.Box<GenArgWidget>,\n"
        "  chained: ChainedWidget,\n"
        "  dyn_item: DynDrawable\n"
        "): RetWidget {\n"
        "  let _ = opt;\n"
        "  let _ = arr;\n"
        "  let _ = tbl;\n"
        "  let _ = cb;\n"
        "  let _ = boxed;\n"
        "  let _ = read_value(h.inner) + dyn_item.draw();\n"
        "  return models.id<CallArgWidget>(chained);\n"
        "}\n"
      )
      main_sp.write_text(main_code, encoding="utf-8")
      checker = _check(main_code, file_path=str(main_sp))
      self.assertEqual(checker.warnings, [])

  def test_type_aliases_in_inheritance_impls_inits_and_generics(self):
    """Covers aliases in parents, impls, struct literals, and generic ctors."""
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      (root / "models.sp").write_text(
        "export { Base, Drawable, Plain, Box, CtorBox }\n"
        "struct Base { var id: int = 0; }\n"
        "impl Base { func __init__(id: int) { self.id = id; } }\n"
        "trait Drawable { func draw(): int; }\n"
        "struct Plain { var n: int = 0; }\n"
        "struct Box<T> { var v: T; }\n"
        "struct CtorBox<T> { var v: T; }\n"
        "impl CtorBox<T> { func __init__(v: T) { self.v = v; } }\n",
        encoding="utf-8",
      )
      main_sp = root / "main.sp"
      main_code = (
        "import models;\n"
        "let BaseAlias = models.Base;\n"
        "let DrawAlias = models.Drawable;\n"
        "let PlainAlias = models.Plain;\n"
        "let BoxAlias = models.Box;\n"
        "let CtorBoxAlias = models.CtorBox;\n"
        "struct Child: BaseAlias {}\n"
        "impl Child {\n"
        "  func __init__(id: int): BaseAlias(id) {}\n"
        "}\n"
        "impl DrawAlias for Child {\n"
        "  func draw(): int { return self.id; }\n"
        "}\n"
        "func demo(): int {\n"
        "  let p = PlainAlias { n = 1 };\n"
        "  let b = BoxAlias<int> { v = 2 };\n"
        "  let c = CtorBoxAlias<int>(3);\n"
        "  let ch = Child(4);\n"
        "  return p.n + b.v + c.v + ch.draw();\n"
        "}\n"
      )
      main_sp.write_text(main_code, encoding="utf-8")
      checker = _check(main_code, file_path=str(main_sp))
      self.assertEqual(checker.warnings, [])

  def test_type_alias_shadowing_local_aliases_and_unused_warnings(self):
    """Unused aliases still warn; type params and local aliases shadow."""
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      (root / "models.sp").write_text(
        "export { Widget, Guard }\n"
        "struct Widget { var value: int = 0; }\n"
        "struct Guard { var id: int = 0; }\n"
        "impl Guard { func __del__() {} }\n",
        encoding="utf-8",
      )
      main_sp = root / "main.sp"
      main_code = (
        "import models;\n"
        "let UnusedWidget = models.Widget;\n"
        "let T = models.Widget;\n"
        "let ShadowedByParam = models.Widget;\n"
        "let UsedWithSameParam = models.Widget;\n"
        "let ShadowedByLocal = models.Widget;\n"
        "func generic_id<T>(x: T): T { return x; }\n"
        "func value_shadow(ShadowedByParam: int): int {\n"
        "  return ShadowedByParam;\n"
        "}\n"
        "func type_still_visible(\n"
        "  UsedWithSameParam: int,\n"
        "  raw: models.Widget\n"
        "): int {\n"
        "  let w: UsedWithSameParam = raw;\n"
        "  return UsedWithSameParam + w.value;\n"
        "}\n"
        "func local_aliases(raw: models.Widget): int {\n"
        "  let LocalWidget = models.Widget;\n"
        "  let _IgnoredLocal = models.Widget;\n"
        "  let ShadowedByLocal = models.Widget;\n"
        "  let UnusedLocalGuard = models.Guard;\n"
        "  let a: LocalWidget = raw;\n"
        "  let b: ShadowedByLocal = raw;\n"
        "  return a.value + b.value + generic_id<int>(1);\n"
        "}\n"
      )
      main_sp.write_text(main_code, encoding="utf-8")
      checker = _check(main_code, file_path=str(main_sp))
      codes = [d.code for d in checker.diagnostics]
      self.assertEqual(
        codes,
        [WarningCode.W_UNUSED_VARIABLE] * 5,
        checker.diagnostics,
      )
      messages = [d.message for d in checker.diagnostics]
      self.assertIn("Unused variable 'UnusedWidget'.", messages)
      self.assertIn("Unused variable 'T'.", messages)
      self.assertIn("Unused variable 'ShadowedByParam'.", messages)
      self.assertIn("Unused variable 'ShadowedByLocal'.", messages)
      self.assertIn("Unused variable 'UnusedLocalGuard'.", messages)


if __name__ == "__main__":
  unittest.main()
