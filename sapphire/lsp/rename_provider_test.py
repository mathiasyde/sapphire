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
  TextDocumentIdentifier,
)
from pygls.exceptions import JsonRpcInvalidParams

from sapphire.lsp.rename_provider import RenameProvider, validate_new_name
from sapphire.lsp.semantic_tokens import codepoint_to_utf16
from sapphire.lsp.server import create_server, validate_source
from sapphire.lsp.symbol_resolver import SymbolKind, resolve_symbol_at_position
from testing.test_utils import FakeWorkspace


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


if __name__ == "__main__":
  unittest.main()
