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
    # Rename outer `x` -> `outer_x`: inner `let x = outer_x + 1; let _ = x;`
    # must update the RHS `x` (outer) while leaving the inner `x` untouched!
    out, _ = self._rename(src, "let x = 10", "outer_x", offset=4)
    _assert_valid_sapphire(out)
    self.assertIn("let outer_x = 10;", out)
    self.assertIn('f"outer={outer_x}"', out)
    self.assertIn("let x = outer_x + 1;", out)
    self.assertIn("let _ = x;", out)
    self.assertIn("Box { v = outer_x }", out)
    self.assertIn("return b2.v + outer_x;", out)

    # Rename inner `x` -> `inner_x`: leaves outer `x` untouched.
    out_inner, _ = self._rename(src, "let x = x + 1", "inner_x", offset=4)
    _assert_valid_sapphire(out_inner)
    self.assertIn("let x = 10;", out_inner)
    self.assertIn("let inner_x = x + 1;", out_inner)
    self.assertIn("let _ = inner_x;", out_inner)

    # Rename `b` (including `move b`) -> `boxed`
    out_move, _ = self._rename(src, "move b", "boxed", offset=5)
    _assert_valid_sapphire(out_move)
    self.assertIn("let boxed = Box", out_move)
    self.assertIn("move boxed;", out_move)

  def test_if_let_guard_for_and_lambda_scoping(self):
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
    _assert_valid_sapphire(out_guard)
    self.assertIn("guard let unwrapped ?= opt else {", out_guard)
    self.assertIn("return val;", out_guard)
    self.assertIn("var total = unwrapped;", out_guard)

    # Lambda param `v` must NOT rename outer `if let v ?= opt` or `fn(v)`!
    out_lam, _ = self._rename(src, "(v: int)", "arg_v", offset=1)
    _assert_valid_sapphire(out_lam)
    self.assertIn("(arg_v: int) -> arg_v + 1;", out_lam)
    self.assertIn("if let v ?= opt {", out_lam)
    self.assertIn("let _ = fn(v);", out_lam)

    # For-loop key and val vars rename cleanly.
    out_for, _ = self._rename(src, "for key, num", "entry_val", offset=9)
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


if __name__ == "__main__":
  unittest.main()
