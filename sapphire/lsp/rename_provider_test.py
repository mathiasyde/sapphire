"""Unit tests for sapphire.lsp.symbol_resolver and sapphire.lsp.rename_provider.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from lsprotocol.types import (
  Position,
  PrepareRenameParams,
  RenameParams,
  TextDocumentIdentifier,
  WorkspaceEdit,
)
from pygls.exceptions import JsonRpcInvalidParams

from sapphire.lsp.rename_provider import RenameProvider, validate_new_name
from sapphire.lsp.semantic_tokens import codepoint_to_utf16, utf16_to_codepoint
from sapphire.lsp.server import create_server, validate_source
from sapphire.lsp.symbol_resolver import SymbolKind, resolve_symbol_at_position
from sapphire.semantics.type_checker import TypeChecker
from testing.test_utils import FakeWorkspace, parse_source


def _make_server(
  docs: dict[str, str], *, root_uri: str | None = None
):
  ws = FakeWorkspace(docs, root_uri=root_uri)
  ls = create_server(workspace=ws)
  ls.text_document_publish_diagnostics = MagicMock()
  for uri, src in docs.items():
    validate_source(ls, uri, src)
  return ls


def _pos_of(src: str, needle: str, *, offset: int = 0, occurrence: int = 0) -> Position:
  """Returns the LSP UTF-16 Position of the Nth occurrence of *needle*."""
  idx = -1
  start = 0
  for _ in range(occurrence + 1):
    idx = src.index(needle, start)
    start = idx + 1
  idx += offset
  line = src.count("\n", 0, idx)
  line_start = src.rfind("\n", 0, idx) + 1
  line_end = src.find("\n", line_start)
  line_text = src[line_start : (len(src) if line_end == -1 else line_end)]
  u16_col = codepoint_to_utf16(line_text, idx - line_start)
  return Position(line=line, character=u16_col)


class TestValidateNewName(unittest.TestCase):
  """Tests Sapphire identifier validation for rename targets."""

  def test_accepts_valid_identifiers(self):
    for name in ("foo", "_bar", "Point2D", "MAX_COUNT"):
      validate_new_name(name)

  def test_rejects_invalid_keywords_and_reserved_names(self):
    bad_names = [
      "",
      "123abc",
      "foo-bar",
      "foo bar",
      "func",
      "let",
      "struct",
      "self",
      "__init__",
      "__proto__",
      "__del__",
      "__copy__",
      "_",
      "int",
      "void",
      "String",
      "SharedRef",
    ]
    for bad in bad_names:
      with self.subTest(bad=bad), self.assertRaises(JsonRpcInvalidParams):
        validate_new_name(bad)


class TestPrepareRename(unittest.TestCase):
  """Tests cursor resolution and `prepareRename` guardrails."""

  def test_prepare_rename_all_renameable_symbol_kinds(self):
    src = "\n".join(
      [
        "export { Box, helper as public_helper }",
        "let LIMIT: int = 4;",
        "enum Color { Red, Blue }",
        "trait Drawable<T> {",
        "  func draw(item: T): int;",
        "}",
        "struct Box<T> {",
        "  var count: int;",
        "  var fixed: [int; LIMIT];",
        "}",
        "impl<T> Drawable<T> for Box<T> {",
        "  func draw(item: T): int {",
        "    return self.count;",
        "  }",
        "}",
        "func helper(delta: int): int {",
        "  let local_v = delta;",
        "  let f = (p: int) -> p + local_v;",
        "  let b = Box<int> { count = 1, fixed = [0, 0, 0, 0] };",
        "  let c = Color.Red;",
        "  let _ = c;",
        "  return f(b.draw(item = 2)) + helper(delta = 3);",
        "}",
      ]
    )
    uri = "file:///sample.sp"
    ls = _make_server({uri: src})

    cases = [
      ("LIMIT", 0, 0, "LIMIT", SymbolKind.GLOBAL_VAR),
      ("LIMIT", 1, 0, "LIMIT", SymbolKind.GLOBAL_VAR),
      ("Color", 0, 0, "Color", SymbolKind.ENUM),
      ("Red", 0, 0, "Red", SymbolKind.ENUM_MEMBER),
      ("Red", 1, 0, "Red", SymbolKind.ENUM_MEMBER),
      ("Drawable", 0, 0, "Drawable", SymbolKind.TRAIT),
      ("Drawable", 1, 0, "Drawable", SymbolKind.TRAIT),
      ("draw", 0, 0, "draw", SymbolKind.TRAIT_METHOD),
      ("draw", 1, 0, "draw", SymbolKind.TRAIT_METHOD),
      ("draw", 2, 0, "draw", SymbolKind.TRAIT_METHOD),
      ("Box", 1, 0, "Box", SymbolKind.STRUCT),
      ("count", 0, 0, "count", SymbolKind.STRUCT_FIELD),
      ("count", 1, 0, "count", SymbolKind.STRUCT_FIELD),
      ("count", 2, 0, "count", SymbolKind.STRUCT_FIELD),
      ("func helper", 0, 5, "helper", SymbolKind.FUNCTION),
      ("public_helper", 0, 0, "public_helper", SymbolKind.EXPORT_ALIAS),
      ("delta", 0, 0, "delta", SymbolKind.PARAMETER),
      ("delta", 2, 0, "delta", SymbolKind.PARAMETER),
      ("local_v", 0, 0, "local_v", SymbolKind.LOCAL_VAR),
      ("local_v", 1, 0, "local_v", SymbolKind.LOCAL_VAR),
      ("p: int", 0, 0, "p", SymbolKind.LAMBDA_PARAM),
      ("T>", 0, 0, "T", SymbolKind.TYPE_PARAM),
    ]
    for needle, occ, off, expected_name, expected_kind in cases:
      with self.subTest(needle=needle, occ=occ):
        pos = _pos_of(src, needle, offset=off, occurrence=occ)
        target = resolve_symbol_at_position(ls, uri, pos)
        self.assertIsNotNone(target)
        assert target is not None
        self.assertEqual(target.name, expected_name)
        self.assertEqual(target.kind, expected_kind)

        prep = RenameProvider.prepare_rename(
          ls,
          PrepareRenameParams(
            text_document=TextDocumentIdentifier(uri=uri), position=pos
          ),
        )
        self.assertIsNotNone(prep)
        assert prep is not None
        self.assertEqual(prep.placeholder, expected_name)

  def test_prepare_rename_end_of_identifier_and_emoji_utf16(self):
    src = (
      "func demo(): int {\n"
      '  let _tag = "😀🚀"; let value = 42;\n'
      "  return value;\n"
      "}\n"
    )
    uri = "file:///emoji.sp"
    ls = _make_server({uri: src})

    # Place cursor right AFTER `value` on the emoji line (`value|`)
    end_pos = _pos_of(src, "value = 42", offset=len("value"))
    prep = RenameProvider.prepare_rename(
      ls,
      PrepareRenameParams(
        text_document=TextDocumentIdentifier(uri=uri), position=end_pos
      ),
    )
    self.assertIsNotNone(prep)
    assert prep is not None
    self.assertEqual(prep.placeholder, "value")
    start_pos = _pos_of(src, "value = 42")
    self.assertEqual(prep.range.start, start_pos)
    self.assertEqual(prep.range.end.character, start_pos.character + 5)

  def test_prepare_rename_rejects_keywords_specials_builtins_extern_and_syntax_errors(
    self,
  ):
    src = "\n".join(
      [
        "@extern func host_fn(): int { return 0; }",
        '@export("host_entry") func entry(): int { return 1; }',
        "struct Item {",
        "  var n: int;",
        "}",
        "impl Item {",
        "  func __init__(n: int) { self.n = n; }",
        "  func __del__() {}",
        "}",
        "func run(): int {",
        "  let arr = [1, 2];",
        "  let _ = arr.size();",
        "  print(1);",
        "  return entry();",
        "}",
      ]
    )
    uri = "file:///rejects.sp"
    ls = _make_server({uri: src})

    rejected_positions = [
      ("func run", 0),       # keyword `func`
      ("host_fn", 0),        # @extern declaration
      ("__init__", 0),       # special constructor
      ("__del__", 0),        # special destructor
      ("self.n", 0),         # `self`
      ("_ = arr", 0),        # discard `_`
      ("size()", 0),         # built-in array method
      ("print(1)", 0),       # built-in function
      ("1, 2", 0),           # numeric literal
      ("int {", 0),          # primitive type
    ]
    for needle, occ in rejected_positions:
      with self.subTest(needle=needle):
        pos = _pos_of(src, needle, occurrence=occ)
        prep = RenameProvider.prepare_rename(
          ls,
          PrepareRenameParams(
            text_document=TextDocumentIdentifier(uri=uri), position=pos
          ),
        )
        self.assertIsNone(prep)

    # @export("...") IS allowed because external ABI name is decoupled.
    entry_pos = _pos_of(src, "entry():")
    prep_entry = RenameProvider.prepare_rename(
      ls,
      PrepareRenameParams(
        text_document=TextDocumentIdentifier(uri=uri), position=entry_pos
      ),
    )
    self.assertIsNotNone(prep_entry)
    assert prep_entry is not None
    self.assertEqual(prep_entry.placeholder, "entry")

    # Syntax error in buffer must reject prepareRename even with cached AST.
    broken = src + "\nfunc broken( {"
    ls.workspace.put_document(uri, broken)
    validate_source(ls, uri, broken)
    self.assertTrue(ls.store.has_syntax_errors(uri))
    self.assertIsNone(
      RenameProvider.prepare_rename(
        ls,
        PrepareRenameParams(
          text_document=TextDocumentIdentifier(uri=uri), position=entry_pos
        ),
      )
    )

  def test_prepare_rename_rejects_stdlib_and_unaliased_import_allows_alias(
    self,
  ):
    with tempfile.TemporaryDirectory() as tmp:
      mod_path = Path(tmp) / "helper.sp"
      mod_path.write_text("export { ping }\nfunc ping(): int { return 1; }\n", encoding="utf-8")
      main_path = Path(tmp) / "main.sp"
      main_src = "\n".join(
        [
          "import std.math;",
          "import helper as h;",
          "func demo(): float {",
          "  let _ = h.ping();",
          "  return math.abs(-1.0);",
          "}",
        ]
      )
      main_path.write_text(main_src, encoding="utf-8")
      main_uri = main_path.resolve().as_uri()
      root_uri = Path(tmp).resolve().as_uri()
      ls = _make_server({main_uri: main_src}, root_uri=root_uri)

      # Unaliased std.math import path & stdlib symbol `abs` are rejected.
      self.assertIsNone(
        RenameProvider.prepare_rename(
          ls,
          PrepareRenameParams(
            text_document=TextDocumentIdentifier(uri=main_uri),
            position=_pos_of(main_src, "std.math"),
          ),
        )
      )
      self.assertIsNone(
        RenameProvider.prepare_rename(
          ls,
          PrepareRenameParams(
            text_document=TextDocumentIdentifier(uri=main_uri),
            position=_pos_of(main_src, "abs"),
          ),
        )
      )
      self.assertIsNone(
        RenameProvider.prepare_rename(
          ls,
          PrepareRenameParams(
            text_document=TextDocumentIdentifier(uri=main_uri),
            position=_pos_of(main_src, "math.abs"),
          ),
        )
      )

      # Explicit import alias `h` IS renameable at declaration and usage.
      for needle, off in (("as h;", 3), ("h.ping", 0)):
        prep = RenameProvider.prepare_rename(
          ls,
          PrepareRenameParams(
            text_document=TextDocumentIdentifier(uri=main_uri),
            position=_pos_of(main_src, needle, offset=off),
          ),
        )
        self.assertIsNotNone(prep)
        assert prep is not None
        self.assertEqual(prep.placeholder, "h")

      # Workspace module symbol `ping` IS renameable from caller.
      prep_ping = RenameProvider.prepare_rename(
        ls,
        PrepareRenameParams(
          text_document=TextDocumentIdentifier(uri=main_uri),
          position=_pos_of(main_src, "ping"),
        ),
      )
      self.assertIsNotNone(prep_ping)
      assert prep_ping is not None
      self.assertEqual(prep_ping.placeholder, "ping")


def _apply_workspace_edit(
  docs: dict[str, str], edit: WorkspaceEdit | None
) -> dict[str, str]:
  """Applies LSP UTF-16 TextEdits from *edit* to an in-memory copy of *docs*."""
  updated = dict(docs)
  if edit is None or not edit.changes:
    return updated
  for uri, edits in edit.changes.items():
    lines = updated[uri].splitlines(keepends=True)
    # Apply in reverse document order so earlier offsets remain stable.
    ordered = sorted(
      edits,
      key=lambda e: (e.range.start.line, e.range.start.character),
      reverse=True,
    )
    for te in ordered:
      ln = te.range.start.line
      assert ln == te.range.end.line
      line_text = lines[ln]
      s_cp = utf16_to_codepoint(line_text, te.range.start.character)
      e_cp = utf16_to_codepoint(line_text, te.range.end.character)
      lines[ln] = line_text[:s_cp] + te.new_text + line_text[e_cp:]
    updated[uri] = "".join(lines)
  return updated


def _assert_valid_sapphire(
  src: str, *, source_file_path: str | None = None
) -> None:
  ast = parse_source(src, file_path=source_file_path)
  TypeChecker(source_content=src, source_file_path=source_file_path).check(ast)


class TestSingleFileRename(unittest.TestCase):
  """Tests scoped single-file rename accuracy, UTF-16 safety, and collisions."""

  def _rename(
    self,
    src: str,
    needle: str,
    new_name: str,
    *,
    occurrence: int = 0,
    offset: int = 0,
    uri: str = "file:///single.sp",
  ) -> tuple[str, WorkspaceEdit | None]:
    ls = _make_server({uri: src})
    pos = _pos_of(src, needle, occurrence=occurrence, offset=offset)
    edit = RenameProvider.provide_rename(
      ls,
      RenameParams(
        text_document=TextDocumentIdentifier(uri=uri),
        position=pos,
        new_name=new_name,
      ),
    )
    updated = _apply_workspace_edit({uri: src}, edit)[uri]
    return updated, edit

  def test_local_variable_shadowing_move_and_fstring(self):
    src = "\n".join(
      [
        "struct Box { var v: int; }",
        "func demo(): int {",
        "  let x = 10;",
        '  let msg = f"outer={x}";',
        "  let _ = msg;",
        "  if true {",
        "    let x = x + 1;",
        "    let _ = x;",
        "  }",
        "  let b = Box { v = x };",
        "  let b2 = move b;",
        "  return b2.v + x;",
        "}",
      ]
    )
    # Renaming outer `x` -> `outer_x` disambiguates the shadowed buffer into
    # valid Sapphire while updating RHS `x` and leaving inner `let x` untouched.
    out, _ = self._rename(src, "let x = 10", "outer_x", offset=4)
    _assert_valid_sapphire(out)
    self.assertIn("let outer_x = 10;", out)
    self.assertIn('f"outer={outer_x}"', out)
    self.assertIn("let x = outer_x + 1;", out)
    self.assertIn("let _ = x;", out)
    self.assertIn("Box { v = outer_x }", out)
    self.assertIn("return b2.v + outer_x;", out)

    # Renaming inner `x` -> `inner_x` also produces valid Sapphire and leaves outer `x` untouched.
    out_inner, _ = self._rename(src, "let x = x + 1", "inner_x", offset=4)
    _assert_valid_sapphire(out_inner)
    self.assertIn("let x = 10;", out_inner)
    self.assertIn("let inner_x = x + 1;", out_inner)
    self.assertIn("let _ = inner_x;", out_inner)

    # Rename `b` (including `move b`) -> `boxed` on the disambiguated valid source.
    out_move, _ = self._rename(out_inner, "move b", "boxed", offset=5)
    _assert_valid_sapphire(out_move)
    self.assertIn("let boxed = Box", out_move)
    self.assertIn("move boxed;", out_move)

  def test_if_let_guard_for_and_lambda_scoping(self):
    # Error-tolerant rename on a buffer with shadowed guard/lambda bindings
    # isolates each binding cleanly; renaming both yields valid Sapphire.
    src = "\n".join(
      [
        "func demo(opt: int?, items: [String: int]): int {",
        "  let val = 100;",
        "  guard let val ?= opt else {",
        "    return val;",
        "  }",
        "  if let v ?= opt {",
        "    let fn = (v: int) -> v + 1;",
        "    let _ = fn(v);",
        "  }",
        "  var total = val;",
        "  for key, num in items {",
        "    let _ = key;",
        "    total += num;",
        "  }",
        "  return total;",
        "}",
      ]
    )
    # Guard binding `val` must NOT rename the `return val;` inside `else`!
    out_guard, _ = self._rename(src, "guard let val", "unwrapped", offset=10)
    self.assertIn("guard let unwrapped ?= opt else {", out_guard)
    self.assertIn("return val;", out_guard)
    self.assertIn("var total = unwrapped;", out_guard)

    # Lambda param `v` must NOT rename outer `if let v ?= opt` or `fn(v)`!
    out_lam, _ = self._rename(out_guard, "(v: int)", "arg_v", offset=1)
    _assert_valid_sapphire(out_lam)
    self.assertIn("(arg_v: int) -> arg_v + 1;", out_lam)
    self.assertIn("if let v ?= opt {", out_lam)
    self.assertIn("let _ = fn(v);", out_lam)

    # For-loop key and val vars rename cleanly on the valid disambiguated source.
    out_for, _ = self._rename(out_lam, "for key, num", "entry_val", offset=9)
    _assert_valid_sapphire(out_for)
    self.assertIn("for key, entry_val in items {", out_for)
    self.assertIn("total += entry_val;", out_for)

  def test_parameter_vs_local_named_arguments(self):
    src = "\n".join(
      [
        "func scale(factor: int, base: int = 1): int {",
        "  return factor * base;",
        "}",
        "func caller(): int {",
        "  let factor = 3;",
        "  return scale(factor = factor, base = 2);",
        "}",
      ]
    )
    # Renaming parameter `factor` renames body + named arg LHS, NOT local RHS!
    out_param, _ = self._rename(src, "factor: int", "mult")
    _assert_valid_sapphire(out_param)
    self.assertIn("func scale(mult: int, base: int = 1)", out_param)
    self.assertIn("return mult * base;", out_param)
    self.assertIn("let factor = 3;", out_param)
    self.assertIn("scale(mult = factor, base = 2);", out_param)

    # Renaming local `factor` renames local + named arg RHS, NOT param LHS!
    out_local, _ = self._rename(src, "let factor = 3", "my_factor", offset=4)
    _assert_valid_sapphire(out_local)
    self.assertIn("func scale(factor: int", out_local)
    self.assertIn("let my_factor = 3;", out_local)
    self.assertIn("scale(factor = my_factor, base = 2);", out_local)

    # Renaming starting from the named argument label itself also works!
    out_from_arg, _ = self._rename(src, "base = 2", "offset")
    _assert_valid_sapphire(out_from_arg)
    self.assertIn("offset: int = 1", out_from_arg)
    self.assertIn("factor * offset;", out_from_arg)
    self.assertIn("offset = 2);", out_from_arg)

  def test_struct_field_proto_clone_optional_and_inheritance(self):
    src = "\n".join(
      [
        "struct Base {",
        "  var hp: int;",
        "}",
        "struct Hero : Base {",
        "  var name: String;",
        "}",
        "proto Unit {",
        "  var hp: int = 10;",
        "}",
        "impl Hero {",
        "  func read_hp(): int { return self.hp; }",
        "}",
        "func demo(maybe_hero: Hero?): int {",
        "  var arena = Arena();",
        '  let h = Hero { hp = 50, name = "Ari" };',
        "  let opt_hp = maybe_hero?.hp ?? 0;",
        "  let u = Unit { hp = 5 } in arena;",
        "  let u2 = clone u { self.hp = 9; };",
        "  let _ = u2.hp;",
        "  return h.hp + h.read_hp() + opt_hp;",
        "}",
      ]
    )
    # Renaming Base.hp updates Base, Hero.self.hp, Hero { hp = ... },
    # maybe_hero?.hp, and h.hp — while leaving unrelated Unit.hp untouched!
    out, _ = self._rename(src, "h.hp", "health", offset=2)
    _assert_valid_sapphire(out)
    self.assertIn("var health: int;", out)
    self.assertIn("return self.health;", out)
    self.assertIn('Hero { health = 50, name = "Ari" }', out)
    self.assertIn("maybe_hero?.health ?? 0;", out)
    self.assertIn("return h.health + h.read_hp()", out)
    # Unrelated `Unit.hp` must stay untouched.
    self.assertIn("var hp: int = 10;", out)
    self.assertIn("Unit { hp = 5 }", out)
    self.assertIn("clone u { self.hp = 9; }", out)

    # Renaming Unit.hp updates Unit decl, Unit init, clone { self.hp }, u2.hp.
    out_proto, _ = self._rename(src, "self.hp = 9", "vitality", offset=5)
    _assert_valid_sapphire(out_proto)
    self.assertIn("var vitality: int = 10;", out_proto)
    self.assertIn("Unit { vitality = 5 }", out_proto)
    self.assertIn("clone u { self.vitality = 9; }", out_proto)
    self.assertIn("let _ = u2.vitality;", out_proto)
    self.assertIn("var hp: int;", out_proto)

  def test_trait_method_and_inherited_struct_method_rename(self):
    src = "\n".join(
      [
        "trait Drawable {",
        "  func draw(): int;",
        "}",
        "struct Circle { var r: int; }",
        "struct Square { var s: int; }",
        "impl Drawable for Circle {",
        "  func draw(): int { return self.r; }",
        "}",
        "impl Drawable for Square {",
        "  func draw(): int { return self.s; }",
        "}",
        "struct Base { var n: int; }",
        "struct Child : Base {}",
        "impl Base {",
        "  func tick(): int { return self.n; }",
        "}",
        "impl Child {",
        "  func tick(): int { return Base.tick(self) + 1; }",
        "}",
        "func run(): int {",
        "  let c = Circle { r = 2 };",
        "  let sq = Square { s = 3 };",
        "  let ch = Child { n = 4 };",
        "  return c.draw() + sq.draw() + ch.tick();",
        "}",
      ]
    )
    # Rename `draw` from Circle's impl -> updates trait, Circle, Square, calls!
    out_trait, _ = self._rename(src, "func draw(): int { return self.r", "render", offset=5)
    _assert_valid_sapphire(out_trait)
    self.assertEqual(out_trait.count("render"), 5)
    self.assertNotIn("draw", out_trait)

    # Rename `tick` from `Base.tick(self)` -> updates Base, Child, ancestor call, ch.tick()!
    out_inh, _ = self._rename(src, "Base.tick(self)", "step", offset=5)
    _assert_valid_sapphire(out_inh)
    self.assertEqual(out_inh.count("step"), 4)
    self.assertNotIn("tick", out_inh)

    # Rename `Base` -> `Root`: updates struct decl, Child : Root, impl Root, Base.tick(self)!
    out_base, _ = self._rename(src, "Base.tick(self)", "Root")
    _assert_valid_sapphire(out_base)
    self.assertIn("struct Root {", out_base)
    self.assertIn("struct Child : Root {}", out_base)
    self.assertIn("impl Root {", out_base)
    self.assertIn("Root.tick(self)", out_base)

  def test_enum_variant_global_const_type_param_and_emoji_utf16(self):
    src = "\n".join(
      [
        "let MAX_ITEMS: int = 3;",
        "enum State { Idle, Active }",
        "struct Holder<T> {",
        "  var value: T;",
        "  var buf: [int; MAX_ITEMS];",
        "}",
        "func inspect(s: State): int {",
        '  let _icon = "😀🚀"; let res = match s {',
        "    State.Idle -> 0,",
        "    State.Active -> MAX_ITEMS,",
        "  };",
        "  return res + res;",
        "}",
      ]
    )
    # Enum variant `Idle` -> `Waiting`
    out_enum, _ = self._rename(src, "State.Idle", "Waiting", offset=6)
    _assert_valid_sapphire(out_enum)
    self.assertIn("enum State { Waiting, Active }", out_enum)
    self.assertIn("State.Waiting -> 0,", out_enum)

    # Global const `MAX_ITEMS` -> `CAP` (updates `[int; CAP]` too!)
    out_const, _ = self._rename(src, "MAX_ITEMS]", "CAP")
    _assert_valid_sapphire(out_const)
    self.assertIn("let CAP: int = 3;", out_const)
    self.assertIn("var buf: [int; CAP];", out_const)
    self.assertIn("State.Active -> CAP,", out_const)

    # Generic type param `T` -> `Elem`
    out_tp, _ = self._rename(src, "Holder<T>", "Elem", offset=7)
    _assert_valid_sapphire(out_tp)
    self.assertIn("struct Holder<Elem> {", out_tp)
    self.assertIn("var value: Elem;", out_tp)

    # Multiple edits + non-BMP emoji UTF-16 line (`res` -> `result`)
    out_emoji, _ = self._rename(src, "let res =", "result", offset=4)
    _assert_valid_sapphire(out_emoji)
    self.assertIn('let _icon = "😀🚀"; let result = match s {', out_emoji)
    self.assertIn("return result + result;", out_emoji)

  def test_noop_rename_and_same_scope_collision_rejections(self):
    src = "\n".join(
      [
        "export { alpha as pub_a, beta as pub_b }",
        "enum Kind { One, Two }",
        "trait Runner { func start(); func stop(); }",
        "struct Pair<A, B> { var x: A; var y: B; }",
        "func alpha(p1: int, p2: int): int {",
        "  let a = p1;",
        "  let b = p2;",
        "  let lam = (u: int, v: int) -> u + v;",
        "  return lam(a, b);",
        "}",
        "func beta(): int { return 0; }",
      ]
    )
    uri = "file:///collisions.sp"
    ls = _make_server({uri: src})

    # No-op rename returns empty WorkspaceEdit.
    noop = RenameProvider.provide_rename(
      ls,
      RenameParams(
        text_document=TextDocumentIdentifier(uri=uri),
        position=_pos_of(src, "let a = p1", offset=4),
        new_name="a",
      ),
    )
    self.assertEqual(noop, WorkspaceEdit(changes={}))

    collision_cases = [
      ("let a = p1", 4, "b"),       # sibling local var
      ("let a = p1", 4, "p1"),      # enclosing parameter
      ("p1: int", 0, "p2"),         # sibling parameter
      ("p1: int", 0, "a"),          # direct body local var
      ("(u: int", 1, "v"),          # sibling lambda param
      ("Pair<A, B>", 5, "B"),       # sibling type param
      ("var x: A", 4, "y"),         # sibling struct field
      ("func start", 5, "stop"),    # sibling trait method
      ("One, Two", 0, "Two"),       # sibling enum member
      ("func alpha", 5, "beta"),    # sibling top-level func
      ("pub_a", 0, "pub_b"),        # sibling export alias
    ]
    for needle, off, target_name in collision_cases:
      with self.subTest(needle=needle, target_name=target_name):
        with self.assertRaises(JsonRpcInvalidParams):
          RenameProvider.provide_rename(
            ls,
            RenameParams(
              text_document=TextDocumentIdentifier(uri=uri),
              position=_pos_of(src, needle, offset=off),
              new_name=target_name,
            ),
          )


class TestWorkspaceCrossFileRename(unittest.TestCase):
  """Tests cross-file rename across open buffers and closed workspace files."""

  def _write_files(
    self, root: Path, files: dict[str, str]
  ) -> dict[str, tuple[Path, str]]:
    written: dict[str, tuple[Path, str]] = {}
    for rel, content in files.items():
      path = (root / rel).resolve()
      path.parent.mkdir(parents=True, exist_ok=True)
      path.write_text(content, encoding="utf-8")
      written[rel] = (path, path.as_uri())
    return written

  def test_rename_struct_and_field_updates_open_and_closed_importers(self):
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      files = {
        "models.sp": "\n".join(
          [
            "export { Player, boost }",
            "struct Player {",
            "  var hp: int;",
            "}",
            "func boost(amount: int): int {",
            "  return amount + 1;",
            "}",
          ]
        )
        + "\n",
        "open_caller.sp": "\n".join(
          [
            "import models;",
            "func heal(p: models.Player): int {",
            "  return p.hp + models.boost(amount = 5);",
            "}",
          ]
        )
        + "\n",
        "closed_caller.sp": "\n".join(
          [
            "import models as m;",
            "func spawn(): int {",
            "  let hero = m.Player { hp = 20 };",
            "  return hero.hp + m.boost(amount = 3);",
            "}",
          ]
        )
        + "\n",
      }
      written = self._write_files(root, files)
      models_uri = written["models.sp"][1]
      open_uri = written["open_caller.sp"][1]
      closed_uri = written["closed_caller.sp"][1]

      # Only models.sp and open_caller.sp are open; closed_caller.sp stays closed!
      ls = _make_server(
        {models_uri: files["models.sp"], open_uri: files["open_caller.sp"]},
        root_uri=root.resolve().as_uri(),
      )

      # 1. Rename `Player` -> `Hero` from models.sp updates all 3 files.
      edit = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=models_uri),
          position=_pos_of(files["models.sp"], "struct Player", offset=7),
          new_name="Hero",
        ),
      )
      all_docs = {
        models_uri: files["models.sp"],
        open_uri: files["open_caller.sp"],
        closed_uri: files["closed_caller.sp"],
      }
      updated = _apply_workspace_edit(all_docs, edit)
      self.assertIn("export { Hero, boost }", updated[models_uri])
      self.assertIn("struct Hero {", updated[models_uri])
      self.assertIn("func heal(p: models.Hero): int", updated[open_uri])
      self.assertIn("let hero = m.Hero { hp = 20 };", updated[closed_uri])

      # 2. Rename field `hp` -> `health` starting from open_caller.sp updates all 3!
      edit_field = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=open_uri),
          position=_pos_of(files["open_caller.sp"], "p.hp", offset=2),
          new_name="health",
        ),
      )
      updated_f = _apply_workspace_edit(all_docs, edit_field)
      self.assertIn("var health: int;", updated_f[models_uri])
      self.assertIn("return p.health +", updated_f[open_uri])
      self.assertIn("m.Player { health = 20 }", updated_f[closed_uri])
      self.assertIn("return hero.health +", updated_f[closed_uri])

      # 3. Rename parameter `amount` -> `delta` updates body + cross-file named args!
      edit_param = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=open_uri),
          position=_pos_of(files["open_caller.sp"], "amount = 5"),
          new_name="delta",
        ),
      )
      updated_p = _apply_workspace_edit(all_docs, edit_param)
      self.assertIn("func boost(delta: int): int {", updated_p[models_uri])
      self.assertIn("return delta + 1;", updated_p[models_uri])
      self.assertIn("models.boost(delta = 5)", updated_p[open_uri])
      self.assertIn("m.boost(delta = 3)", updated_p[closed_uri])

  def test_unsaved_open_buffer_takes_precedence_over_disk(self):
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      disk_mod = "export { calc }\nfunc calc(): int { return 1; }\n"
      disk_caller = (
        "import mod;\nfunc run(): int { return mod.calc(); }\n"
      )
      written = self._write_files(
        root, {"mod.sp": disk_mod, "caller.sp": disk_caller}
      )
      mod_uri = written["mod.sp"][1]
      caller_uri = written["caller.sp"][1]

      # Unsaved in-memory edit in caller.sp adds a second `mod.calc()` call.
      unsaved_caller = (
        "import mod;\nfunc run(): int { return mod.calc() + mod.calc(); }\n"
      )
      ls = _make_server(
        {mod_uri: disk_mod, caller_uri: unsaved_caller},
        root_uri=root.resolve().as_uri(),
      )
      edit = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=mod_uri),
          position=_pos_of(disk_mod, "func calc", offset=5),
          new_name="compute",
        ),
      )
      updated = _apply_workspace_edit(
        {mod_uri: disk_mod, caller_uri: unsaved_caller}, edit
      )
      self.assertEqual(
        updated[caller_uri],
        "import mod;\nfunc run(): int { return mod.compute() + mod.compute(); }\n",
      )

  def test_reexport_chain_export_alias_and_import_alias_boundaries(self):
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      files = {
        "base.sp": (
          "export { Widget, helper as pub_helper }\n"
          "struct Widget { var id: int; }\n"
          "func helper(): int { return 7; }\n"
        ),
        "middle.sp": (
          "import base as b;\n"
          "export { b.Widget, b.pub_helper }\n"
        ),
        "app.sp": (
          "import middle as mid;\n"
          "func run(): int {\n"
          "  let w = mid.Widget { id = 1 };\n"
          "  return w.id + mid.pub_helper();\n"
          "}\n"
        ),
      }
      written = self._write_files(root, files)
      base_uri = written["base.sp"][1]
      middle_uri = written["middle.sp"][1]
      app_uri = written["app.sp"][1]
      all_docs = {
        base_uri: files["base.sp"],
        middle_uri: files["middle.sp"],
        app_uri: files["app.sp"],
      }

      ls = _make_server(
        {base_uri: files["base.sp"], app_uri: files["app.sp"]},
        root_uri=root.resolve().as_uri(),
      )

      # 1. Transitive re-export: renaming `Widget` updates base, middle, app!
      edit_w = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=base_uri),
          position=_pos_of(files["base.sp"], "struct Widget", offset=7),
          new_name="Gadget",
        ),
      )
      upd_w = _apply_workspace_edit(all_docs, edit_w)
      self.assertIn("export { Gadget, helper as pub_helper }", upd_w[base_uri])
      self.assertIn("export { b.Gadget, b.pub_helper }", upd_w[middle_uri])
      self.assertIn("mid.Gadget { id = 1 }", upd_w[app_uri])

      # 2. Internal name `helper` in `export { helper as pub_helper }`:
      # renames internal `helper` only, leaving `pub_helper` and importers intact!
      edit_int = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=base_uri),
          position=_pos_of(files["base.sp"], "func helper", offset=5),
          new_name="internal_helper",
        ),
      )
      upd_int = _apply_workspace_edit(all_docs, edit_int)
      self.assertIn("internal_helper as pub_helper", upd_int[base_uri])
      self.assertIn("func internal_helper(): int", upd_int[base_uri])
      self.assertEqual(upd_int[middle_uri], files["middle.sp"])
      self.assertEqual(upd_int[app_uri], files["app.sp"])

      # 3. Export alias `pub_helper`: updates export alias + middle + app,
      # leaving internal `func helper` untouched!
      edit_pub = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=app_uri),
          position=_pos_of(files["app.sp"], "mid.pub_helper", offset=4),
          new_name="public_fn",
        ),
      )
      upd_pub = _apply_workspace_edit(all_docs, edit_pub)
      self.assertIn("helper as public_fn", upd_pub[base_uri])
      self.assertIn("func helper(): int", upd_pub[base_uri])
      self.assertIn("b.public_fn", upd_pub[middle_uri])
      self.assertIn("mid.public_fn()", upd_pub[app_uri])

      # 4. Local import alias `mid` in app.sp: updates only app.sp!
      edit_alias = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=app_uri),
          position=_pos_of(files["app.sp"], "as mid;", offset=3),
          new_name="m_alias",
        ),
      )
      upd_alias = _apply_workspace_edit(all_docs, edit_alias)
      self.assertIn("import middle as m_alias;", upd_alias[app_uri])
      self.assertIn("m_alias.Widget", upd_alias[app_uri])
      self.assertIn("m_alias.pub_helper()", upd_alias[app_uri])
      self.assertEqual(upd_alias[middle_uri], files["middle.sp"])

  def test_cross_file_trait_impl_and_struct_inheritance_rename(self):
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      files = {
        "contracts.sp": (
          "export { Drawable, Base }\n"
          "trait Drawable {\n"
          "  func draw(): int;\n"
          "}\n"
          "struct Base {\n"
          "  var x: int;\n"
          "}\n"
          "impl Base {\n"
          "  func score(): int { return self.x; }\n"
          "}\n"
        ),
        "entities.sp": (
          "import contracts;\n"
          "export { Sprite }\n"
          "struct Sprite : contracts.Base {}\n"
          "impl contracts.Drawable for Sprite {\n"
          "  func draw(): int { return self.x + self.score(); }\n"
          "}\n"
        ),
        "scene.sp": (
          "import entities;\n"
          "func render(): int {\n"
          "  let s = entities.Sprite { x = 4 };\n"
          "  return s.draw() + s.score();\n"
          "}\n"
        ),
      }
      written = self._write_files(root, files)
      c_uri = written["contracts.sp"][1]
      e_uri = written["entities.sp"][1]
      s_uri = written["scene.sp"][1]
      all_docs = {
        c_uri: files["contracts.sp"],
        e_uri: files["entities.sp"],
        s_uri: files["scene.sp"],
      }

      # Open only scene.sp — contracts.sp and entities.sp are closed!
      ls = _make_server(
        {s_uri: files["scene.sp"]}, root_uri=root.resolve().as_uri()
      )

      # Rename trait method `draw` -> `paint` from scene.sp!
      edit_draw = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=s_uri),
          position=_pos_of(files["scene.sp"], "s.draw()", offset=2),
          new_name="paint",
        ),
      )
      upd_draw = _apply_workspace_edit(all_docs, edit_draw)
      self.assertIn("func paint(): int;", upd_draw[c_uri])
      self.assertIn("func paint(): int { return self.x", upd_draw[e_uri])
      self.assertIn("return s.paint() + s.score();", upd_draw[s_uri])

      # Rename inherited method `score` -> `points` from scene.sp!
      edit_score = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=s_uri),
          position=_pos_of(files["scene.sp"], "s.score()", offset=2),
          new_name="points",
        ),
      )
      upd_score = _apply_workspace_edit(all_docs, edit_score)
      self.assertIn("func points(): int { return self.x; }", upd_score[c_uri])
      self.assertIn("self.points()", upd_score[e_uri])
      self.assertIn("s.points()", upd_score[s_uri])

  def test_server_handlers_constructors_base_init_and_full_alias_sites(self):
    from sapphire.lsp.server import (
      prepare_rename as server_prepare_rename,
    )
    from sapphire.lsp.server import (
      rename as server_rename,
    )

    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      files = {
        "lib_mod.sp": (
          "export { LIMIT, Base, Paintable, Point }\n"
          "let LIMIT: int = 2;\n"
          "trait Paintable {\n"
          "  func paint<U>(x: U): int;\n"
          "}\n"
          "struct Base { var seed: int; }\n"
          "impl Base {\n"
          "  func __init__(seed: int) { self.seed = seed; }\n"
          "}\n"
          "struct Point { var x: int; }\n"
          "impl Point {\n"
          "  func __init__(x: int) { self.x = x; }\n"
          "}\n"
        ),
        "consumer.sp": (
          "import lib_mod as lm;\n"
          "export { lm.Point as ExportedPoint }\n"
          "struct Child<T> : lm.Base {\n"
          "  var buf: [int; lm.LIMIT];\n"
          "  var pt: lm.Point;\n"
          "}\n"
          "impl<T> lm.Paintable for Child<T> {\n"
          "  func paint<U>(x: U): int { return self.seed; }\n"
          "}\n"
          "impl<T> Child<T> {\n"
          "  func __init__(val: int) : lm.Base(seed = val) {\n"
          "    self.buf = [0, 0];\n"
          "    self.pt = lm.Point(x = val);\n"
          "  }\n"
          "}\n"
          "func make<K>(k: K): K { return k; }\n"
          "func use_dyn(d: lm.Paintable): int {\n"
          "  let lm = 99;\n"
          "  let _ = lm;\n"
          "  let p = Point(x = 1);\n"
          "  let _ = p;\n"
          "  return d.paint(1);\n"
          "}\n"
          "struct Point { var x: int; }\n"
          "impl Point {\n"
          "  func __init__(x: int) { self.x = x; }\n"
          "}\n"
        ),
      }
      written = self._write_files(root, files)
      lib_uri = written["lib_mod.sp"][1]
      cons_uri = written["consumer.sp"][1]
      all_docs = {
        lib_uri: files["lib_mod.sp"],
        cons_uri: files["consumer.sp"],
      }
      ls = _make_server(
        {lib_uri: files["lib_mod.sp"], cons_uri: files["consumer.sp"]},
        root_uri=root.resolve().as_uri(),
      )

      # Exercise server.py entrypoints directly in-process.
      prep = server_prepare_rename(
        ls,
        PrepareRenameParams(
          text_document=TextDocumentIdentifier(uri=cons_uri),
          position=_pos_of(files["consumer.sp"], "lm.Base"),
        ),
      )
      self.assertIsNotNone(prep)
      assert prep is not None
      self.assertEqual(prep.placeholder, "lm")

      # Rename import alias `lm` -> `core`: updates export, parent, array size,
      # BasicTypeNode, impl trait, base initializer, constructor call, Dynamic<>,
      # while NOT renaming the shadowed local `let lm = 99; let _ = lm;`!
      edit_alias = server_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=cons_uri),
          position=_pos_of(files["consumer.sp"], "lm.LIMIT"),
          new_name="core",
        ),
      )
      upd_alias = _apply_workspace_edit(all_docs, edit_alias)[cons_uri]
      self.assertIn("import lib_mod as core;", upd_alias)
      self.assertIn("export { core.Point as ExportedPoint }", upd_alias)
      self.assertIn("struct Child<T> : core.Base {", upd_alias)
      self.assertIn("var buf: [int; core.LIMIT];", upd_alias)
      self.assertIn("var pt: core.Point;", upd_alias)
      self.assertIn("impl<T> core.Paintable for Child<T> {", upd_alias)
      self.assertIn(": core.Base(seed = val)", upd_alias)
      self.assertIn("self.pt = core.Point(x = val);", upd_alias)
      self.assertIn("d: core.Paintable", upd_alias)
      self.assertIn("let lm = 99;", upd_alias)
      self.assertIn("let _ = lm;", upd_alias)

      # Rename `Base.__init__` param `seed` from base initializer named arg!
      edit_seed = server_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=cons_uri),
          position=_pos_of(files["consumer.sp"], "seed = val"),
          new_name="init_seed",
        ),
      )
      upd_seed = _apply_workspace_edit(all_docs, edit_seed)
      self.assertIn("func __init__(init_seed: int)", upd_seed[lib_uri])
      self.assertIn("self.seed = init_seed;", upd_seed[lib_uri])
      self.assertIn("lm.Base(init_seed = val)", upd_seed[cons_uri])

      # Rename `lib_mod.Point.__init__` param `x` -> leaves local `Point(x = 1)` alone!
      edit_px = server_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=cons_uri),
          position=_pos_of(files["consumer.sp"], "lm.Point(x = val)", offset=9),
          new_name="coord_x",
        ),
      )
      upd_px = _apply_workspace_edit(all_docs, edit_px)
      self.assertIn("func __init__(coord_x: int)", upd_px[lib_uri])
      self.assertIn("lm.Point(coord_x = val);", upd_px[cons_uri])
      self.assertIn("let p = Point(x = 1);", upd_px[cons_uri])

      # Rename local `Point.__init__` param `x` -> updates `Point(x = 1)` only!
      edit_lpx = server_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=cons_uri),
          position=_pos_of(files["consumer.sp"], "Point(x = 1)", offset=6),
          new_name="local_x",
        ),
      )
      upd_lpx = _apply_workspace_edit(all_docs, edit_lpx)
      self.assertIn("Point(local_x = 1);", upd_lpx[cons_uri])
      self.assertIn("func __init__(x: int) { self.x = x; }", upd_lpx[lib_uri])

      # Resolve cursors on ExportSpecifierNode, TraitMemberNode <U>, ImplBlockNode
      # <T>/trait/struct, FuncDeclNode <K>, Dynamic<lm.Paintable>.paint(), and
      # qualified type/array-size leaf segments.
      probe_cases = [
        (cons_uri, "lm.Point as ExportedPoint", 3, "Point"),
        (cons_uri, "lm.Point as ExportedPoint", 12, "ExportedPoint"),
        (cons_uri, "lm.Base {", 3, "Base"),
        (cons_uri, "lm.LIMIT]", 3, "LIMIT"),
        (cons_uri, "lm.Point;", 3, "Point"),
        (cons_uri, "impl<T> lm.Paintable", 5, "T"),
        (cons_uri, "lm.Paintable for Child", 3, "Paintable"),
        (cons_uri, "for Child<T>", 4, "Child"),
        (cons_uri, "func make<K>", 10, "K"),
        (cons_uri, "d.paint(1)", 2, "paint"),
        (lib_uri, "func paint<U>", 11, "U"),
      ]
      for target_uri, needle, off, expected in probe_cases:
        with self.subTest(needle=needle, expected=expected):
          p = server_prepare_rename(
            ls,
            PrepareRenameParams(
              text_document=TextDocumentIdentifier(uri=target_uri),
              position=_pos_of(all_docs[target_uri], needle, offset=off),
            ),
          )
          self.assertIsNotNone(p)
          assert p is not None
          self.assertEqual(p.placeholder, expected)

  def test_single_var_for_loop_extra_collisions_and_readonly_boundaries(self):
    from sapphire.lsp.rename_provider import (
      _build_verified_edits,
      span_to_utf16_range,
    )
    from sapphire.lsp.symbol_target import is_readonly_uri
    from sapphire.parser.ast import SourceSpan

    src = "\n".join(
      [
        "struct Calc { var n: int; }",
        "impl Calc {",
        "  func alpha(): int { return self.n; }",
        "  func beta(): int { return self.n; }",
        "}",
        "func two(): int, int { return 1, 2; }",
        "func demo(arr: [int], m: [String: int]): int {",
        "  var sum = 0;",
        "  for item in arr {",
        "    sum += item;",
        "  }",
        "  for k, v in m {",
        "    let _ = k;",
        "    sum += v;",
        "  }",
        "  if let a, b = two(); a > 0 {",
        "    sum += a + b;",
        "  }",
        "  return sum;",
        "}",
      ]
    )
    uri = "untitled:scratch.sp"
    ls = _make_server({uri: src})

    # Untitled buffer is writable and renames single-var `for item in arr`.
    self.assertFalse(is_readonly_uri(ls, uri))
    edit = RenameProvider.provide_rename(
      ls,
      RenameParams(
        text_document=TextDocumentIdentifier(uri=uri),
        position=_pos_of(src, "for item", offset=4),
        new_name="elem",
      ),
    )
    upd = _apply_workspace_edit({uri: src}, edit)[uri]
    self.assertIn("for elem in arr {", upd)
    self.assertIn("sum += elem;", upd)

    # Extra collision checks: for-loop k->v, header multi-binding a->b, method alpha->beta.
    for needle, off, target_name in (
      ("for k, v", 4, "v"),
      ("if let a, b", 7, "b"),
      ("func alpha", 5, "beta"),
    ):
      with self.subTest(needle=needle, target_name=target_name):
        with self.assertRaises(JsonRpcInvalidParams):
          RenameProvider.provide_rename(
            ls,
            RenameParams(
              text_document=TextDocumentIdentifier(uri=uri),
              position=_pos_of(src, needle, offset=off),
              new_name=target_name,
            ),
          )

    # Non-renameable cursor returns None from provide_rename directly.
    self.assertIsNone(
      RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=uri),
          position=_pos_of(src, "func demo"),
          new_name="other",
        ),
      )
    )

    # Multi-root workspace folders & external read-only boundary check.
    with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
      root1 = Path(tmp1).resolve()
      outside = (Path(tmp2) / "external.sp").resolve()
      outside.write_text("func ext() {}\n", encoding="utf-8")
      inside = (root1 / "inside.sp").resolve()
      inside.write_text("func ok() {}\n", encoding="utf-8")
      ls_multi = _make_server({inside.as_uri(): "func ok() {}\n"})
      ls_multi.workspace.folders = {root1.as_uri(): object()}
      self.assertFalse(is_readonly_uri(ls_multi, inside.as_uri()))
      self.assertTrue(is_readonly_uri(ls_multi, outside.as_uri()))

    # Direct edge-case coverage for span verification & UTF-16 conversion.
    self.assertIsNone(span_to_utf16_range(SourceSpan(), None))
    bad_spans = [
      SourceSpan(),
      SourceSpan(start_line=99, start_column=0, length=3),
      SourceSpan(start_line=1, start_column=0, length=3),
      SourceSpan(start_line=1, start_column=0, length=3),  # duplicate
      SourceSpan(start_line=1, start_column=1, length=3),  # overlapping
    ]
    verified = _build_verified_edits(bad_spans, ["foo bar"], "foo", "baz")
    self.assertEqual(len(verified), 1)
    self.assertEqual(verified[0].new_text, "baz")

  def test_remaining_navigation_and_workspace_edge_cases(self):
    # 1. Nested generic shadowing, trait default method param, if-let & for-key
    # rename, non-trait impl method declaration rename, and export specifiers.
    src = "\n".join(
      [
        "export { Outer, Greeter }",
        "trait Greeter<T> {",
        "  func greet(who: T): T { return who; }",
        "}",
        "struct Outer<T> {",
        "  var val: T;",
        "}",
        "impl<T> Outer<T> {",
        "  func id<T>(x: T): T { return x; }",
        "  func get_val(): T { return self.val; }",
        "}",
        "func demo(opt: int?, m: [String: int]): int {",
        "  var acc = 0;",
        "  if let v ?= opt {",
        "    acc += v;",
        "  }",
        "  for key, val in m {",
        "    let _ = key;",
        "    acc += val;",
        "  }",
        "  return acc;",
        "}",
      ]
    )
    uri = "file:///edge_cases.sp"
    ls = _make_server({uri: src})

    # ExportSpecifierNode local symbol `Outer` resolves to STRUCT `Outer`.
    prep_exp = RenameProvider.prepare_rename(
      ls,
      PrepareRenameParams(
        text_document=TextDocumentIdentifier(uri=uri),
        position=_pos_of(src, "export { Outer", offset=9),
      ),
    )
    self.assertIsNotNone(prep_exp)
    assert prep_exp is not None
    self.assertEqual(prep_exp.placeholder, "Outer")

    # Trait default method parameter `who` renames declaration + default body.
    edit_who = RenameProvider.provide_rename(
      ls,
      RenameParams(
        text_document=TextDocumentIdentifier(uri=uri),
        position=_pos_of(src, "who: T"),
        new_name="target_who",
      ),
    )
    upd_who = _apply_workspace_edit({uri: src}, edit_who)[uri]
    self.assertIn("func greet(target_who: T): T { return target_who; }", upd_who)

    # Impl<T> type param rename skips nested `func id<T>(x: T): T` that shadows T!
    edit_tp = RenameProvider.provide_rename(
      ls,
      RenameParams(
        text_document=TextDocumentIdentifier(uri=uri),
        position=_pos_of(src, "impl<T> Outer", offset=5),
        new_name="ItemT",
      ),
    )
    upd_tp = _apply_workspace_edit({uri: src}, edit_tp)[uri]
    self.assertIn("impl<ItemT> Outer<ItemT> {", upd_tp)
    self.assertIn("func get_val(): ItemT", upd_tp)
    self.assertIn("func id<T>(x: T): T { return x; }", upd_tp)

    # Non-trait impl method declaration `get_val` and `if let v` and `for key`.
    edit_m = RenameProvider.provide_rename(
      ls,
      RenameParams(
        text_document=TextDocumentIdentifier(uri=uri),
        position=_pos_of(src, "func get_val", offset=5),
        new_name="read_val",
      ),
    )
    self.assertIn("func read_val()", _apply_workspace_edit({uri: src}, edit_m)[uri])

    edit_if = RenameProvider.provide_rename(
      ls,
      RenameParams(
        text_document=TextDocumentIdentifier(uri=uri),
        position=_pos_of(src, "if let v", offset=7),
        new_name="num",
      ),
    )
    upd_if = _apply_workspace_edit({uri: src}, edit_if)[uri]
    self.assertIn("if let num ?= opt {", upd_if)
    self.assertIn("acc += num;", upd_if)

    edit_key = RenameProvider.provide_rename(
      ls,
      RenameParams(
        text_document=TextDocumentIdentifier(uri=uri),
        position=_pos_of(src, "for key, val", offset=4),
        new_name="entry_key",
      ),
    )
    upd_key = _apply_workspace_edit({uri: src}, edit_key)[uri]
    self.assertIn("for entry_key, val in m {", upd_key)
    self.assertIn("let _ = entry_key;", upd_key)

    # 2. Single-file directory fallback (root_uri=None) + broken sibling files +
    # export specifier module prefix (aliased vs unaliased).
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      files = {
        "defs.sp": "export { ping }\nfunc ping(): int { return 1; }\n",
        "reexp.sp": "import defs;\nimport defs as d;\nexport { defs.ping, d.ping as p2 }\n",
        "broken_closed.sp": "import defs;\nfunc bad( { defs.ping(); }\n",
        "broken_open.sp": "import defs;\nfunc bad2( { defs.ping(); }\n",
        "sibling.sp": "import defs;\nfunc ok(): int { return defs.ping(); }\n",
      }
      written = self._write_files(root, files)
      defs_uri = written["defs.sp"][1]
      reexp_uri = written["reexp.sp"][1]
      broken_open_uri = written["broken_open.sp"][1]
      sibling_uri = written["sibling.sp"][1]

      # No root_uri configured: falls back to defining file's parent directory!
      ls_no_root = _make_server(
        {
          defs_uri: files["defs.sp"],
          reexp_uri: files["reexp.sp"],
          broken_open_uri: files["broken_open.sp"],
        },
        root_uri=None,
      )

      # Cursor on `d` (explicit alias) in `export { defs.ping, d.ping as p2 }`
      # is renameable, while unaliased `defs` in `defs.ping` is rejected.
      self.assertIsNone(
        RenameProvider.prepare_rename(
          ls_no_root,
          PrepareRenameParams(
            text_document=TextDocumentIdentifier(uri=reexp_uri),
            position=_pos_of(files["reexp.sp"], "defs.ping"),
          ),
        )
      )
      prep_d = RenameProvider.prepare_rename(
        ls_no_root,
        PrepareRenameParams(
          text_document=TextDocumentIdentifier(uri=reexp_uri),
          position=_pos_of(files["reexp.sp"], "d.ping"),
        ),
      )
      self.assertIsNotNone(prep_d)
      assert prep_d is not None
      self.assertEqual(prep_d.placeholder, "d")

      # Rename `ping` -> `pong` skips broken open/closed files and updates sibling.sp!
      edit_ping = RenameProvider.provide_rename(
        ls_no_root,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=defs_uri),
          position=_pos_of(files["defs.sp"], "func ping", offset=5),
          new_name="pong",
        ),
      )
      all_docs = {
        defs_uri: files["defs.sp"],
        reexp_uri: files["reexp.sp"],
        sibling_uri: files["sibling.sp"],
        broken_open_uri: files["broken_open.sp"],
      }
      upd_ping = _apply_workspace_edit(all_docs, edit_ping)
      self.assertIn("func pong(): int", upd_ping[defs_uri])
      self.assertIn("export { defs.pong, d.pong as p2 }", upd_ping[reexp_uri])
      self.assertIn("return defs.pong();", upd_ping[sibling_uri])
      self.assertEqual(upd_ping[broken_open_uri], files["broken_open.sp"])

  def test_struct_init_type_param_use_base_init_trait_rename_and_method_locals(
    self,
  ):
    from sapphire.lsp.symbol_target import is_readonly_uri

    with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
      root = Path(tmp1).resolve()
      other_root = Path(tmp2).resolve()
      files = {
        "traits_mod.sp": (
          "export { Shape, Base }\n"
          "trait Shape {\n"
          "  func label(tag: String): String {\n"
          "    let prefix = tag;\n"
          "    return prefix;\n"
          "  }\n"
          "}\n"
          "struct Base { var n: int; }\n"
          "impl Base {\n"
          "  func __init__(n: int) { self.n = n; }\n"
          "}\n"
        ),
        "box_mod.sp": (
          "import traits_mod as tm;\n"
          "struct Box<T> : tm.Base {\n"
          "  var item: T;\n"
          "}\n"
          "impl<T> tm.Shape for Box<T> {\n"
          "  func label(tag: String): String {\n"
          "    let local_t = tag;\n"
          "    return local_t;\n"
          "  }\n"
          "}\n"
          "impl<T> Box<T> {\n"
          "  func __init__(val: int, item: T) : tm.Base(n = val) {\n"
          "    self.item = item;\n"
          "  }\n"
          "}\n"
          "func build(): int {\n"
          "  let b = Box<int> { n = 1, item = 2 };\n"
          "  return b.n;\n"
          "}\n"
        ),
      }
      written = self._write_files(root, files)
      t_uri = written["traits_mod.sp"][1]
      b_uri = written["box_mod.sp"][1]
      all_docs = {t_uri: files["traits_mod.sp"], b_uri: files["box_mod.sp"]}
      ls = _make_server(
        {t_uri: files["traits_mod.sp"], b_uri: files["box_mod.sp"]},
        root_uri=root.as_uri(),
      )

      # 1. Cursor on StructInitializerNode name `Box` -> renames struct across file.
      edit_box = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=b_uri),
          position=_pos_of(files["box_mod.sp"], "Box<int> {"),
          new_name="Crate",
        ),
      )
      upd_box = _apply_workspace_edit(all_docs, edit_box)[b_uri]
      self.assertIn("struct Crate<T> : tm.Base {", upd_box)
      self.assertIn("let b = Crate<int> { n = 1, item = 2 };", upd_box)

      # 2. Cursor on BasicTypeNode generic `T` usage (`var item: T;`) -> renames `<T>`.
      edit_t = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=b_uri),
          position=_pos_of(files["box_mod.sp"], "var item: T;", offset=10),
          new_name="Elem",
        ),
      )
      upd_t = _apply_workspace_edit(all_docs, edit_t)[b_uri]
      self.assertIn("struct Box<Elem> : tm.Base {", upd_t)
      self.assertIn("var item: Elem;", upd_t)

      # 3. Cursor on base initializer `tm.Base(n = val)`:
      #    - `Base` renames `struct Base` across both files
      #    - `val` renames `__init__` param including inside base initializer!
      edit_base = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=b_uri),
          position=_pos_of(files["box_mod.sp"], "tm.Base(n = val)", offset=3),
          new_name="Root",
        ),
      )
      upd_base = _apply_workspace_edit(all_docs, edit_base)
      self.assertIn("struct Root { var n: int; }", upd_base[t_uri])
      self.assertIn("struct Box<T> : tm.Root {", upd_base[b_uri])
      self.assertIn(": tm.Root(n = val)", upd_base[b_uri])

      edit_val = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=b_uri),
          position=_pos_of(files["box_mod.sp"], "n = val)", offset=4),
          new_name="seed_val",
        ),
      )
      upd_val = _apply_workspace_edit(all_docs, edit_val)[b_uri]
      self.assertIn("func __init__(seed_val: int, item: T) : tm.Base(n = seed_val)", upd_val)

      # 4. Cross-file trait rename `Shape` -> `Drawable` updates `impl<T> tm.Drawable`.
      edit_shape = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=t_uri),
          position=_pos_of(files["traits_mod.sp"], "trait Shape", offset=6),
          new_name="Drawable",
        ),
      )
      upd_shape = _apply_workspace_edit(all_docs, edit_shape)
      self.assertIn("trait Drawable {", upd_shape[t_uri])
      self.assertIn("impl<T> tm.Drawable for Box<T> {", upd_shape[b_uri])

      # 5. Local variable inside trait default method (`prefix`), parameter use
      #    inside trait default method (`tag`), and impl method local & param.
      edit_prefix = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=t_uri),
          position=_pos_of(files["traits_mod.sp"], "return prefix;", offset=7),
          new_name="out_s",
        ),
      )
      self.assertIn("return out_s;", _apply_workspace_edit(all_docs, edit_prefix)[t_uri])

      edit_tag = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=t_uri),
          position=_pos_of(files["traits_mod.sp"], "let prefix = tag;", offset=13),
          new_name="name_tag",
        ),
      )
      self.assertIn("func label(name_tag: String)", _apply_workspace_edit(all_docs, edit_tag)[t_uri])

      edit_impl_loc = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=b_uri),
          position=_pos_of(files["box_mod.sp"], "return local_t;", offset=7),
          new_name="res_t",
        ),
      )
      self.assertIn("return res_t;", _apply_workspace_edit(all_docs, edit_impl_loc)[b_uri])

      edit_impl_param = RenameProvider.provide_rename(
        ls,
        RenameParams(
          text_document=TextDocumentIdentifier(uri=b_uri),
          position=_pos_of(files["box_mod.sp"], "func label(tag:", offset=11),
          new_name="lbl",
        ),
      )
      self.assertIn("let local_t = lbl;", _apply_workspace_edit(all_docs, edit_impl_param)[b_uri])

      # 6. `is_readonly_uri` sibling-of-request-uri check (ad-hoc directory outside root_uri).
      ls_other = _make_server({b_uri: files["box_mod.sp"]}, root_uri=other_root.as_uri())
      self.assertFalse(is_readonly_uri(ls_other, t_uri, request_uri=b_uri))
      self.assertTrue(is_readonly_uri(ls_other, t_uri))

      # 7. Undefined symbols, whitespace on declarations, extern named args,
      #    unaliased module prefix in types, and guard binding collisions.
      bad_uri = "file:///undef.sp"
      bad_src = "\n".join(
        [
          "import std.math;",
          "@extern func ext_fn(p: int): int { return p; }",
          "enum E { A }",
          "trait Tr { func m(); }",
          "struct S { var f: int; }",
          "impl S { func k() {} }",
          "func helper(a: int): int { return a; }",
          "func f(opt: int?): int {",
          "  let a = unknown_sym;",
          "  let b = a.missing;",
          "  let c: UnknownT = 0;",
          "  let d: unknown_mod.T = 0;",
          "  let e: math.T = 0;",
          "  let _ = ext_fn(p = 1);",
          "  let _ = helper(bogus = 1);",
          "  let existing = 1;",
          "  guard let g ?= opt else { return 0; }",
          "  let _ = b + c + d + e + existing + g;",
          "  return unknown_call(x = 1);",
          "}",
        ]
      )
      ls_bad = _make_server({bad_uri: bad_src})
      for needle in (
        "unknown_sym",
        "missing",
        "UnknownT",
        "unknown_mod.T",
        "math.T",
        "p = 1",
        "bogus = 1",
        "x = 1",
        "enum E",
        "trait Tr",
        "struct S",
        "impl S",
        "func k",
        "var f",
        "let existing",
      ):
        self.assertIsNone(
          RenameProvider.prepare_rename(
            ls_bad,
            PrepareRenameParams(
              text_document=TextDocumentIdentifier(uri=bad_uri),
              position=_pos_of(bad_src, needle),
            ),
          )
        )

      # Guard binding colliding with sibling local in same block raises error.
      with self.assertRaises(JsonRpcInvalidParams):
        RenameProvider.provide_rename(
          ls_bad,
          RenameParams(
            text_document=TextDocumentIdentifier(uri=bad_uri),
            position=_pos_of(bad_src, "guard let g", offset=10),
            new_name="existing",
          ),
        )

      # Open file outside workspace root is still writable (is_readonly_uri == False).
      ls_ext_open = _make_server(
        {t_uri: files["traits_mod.sp"]}, root_uri=other_root.as_uri()
      )
      self.assertFalse(is_readonly_uri(ls_ext_open, t_uri))
      # Uncached URI returns None cleanly.
      self.assertIsNone(
        RenameProvider.prepare_rename(
          ls_ext_open,
          PrepareRenameParams(
            text_document=TextDocumentIdentifier(uri="file:///not_cached.sp"),
            position=Position(line=0, character=0),
          ),
        )
      )


if __name__ == "__main__":
  unittest.main()
