"""Unit tests for sapphire.parser.parse_utils two-stage SLL -> LL parsing."""

import unittest
from pathlib import Path

from antlr4 import CommonTokenStream, InputStream, Token

from sapphire.parser.ast_builder import ASTBuilder
from sapphire.parser.error_listener import CustomErrorListener
from sapphire.parser.gen.SapphireLexer import SapphireLexer
from sapphire.parser.gen.SapphireParser import SapphireParser
from sapphire.parser.parse_utils import parse_source

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent


class ParseUtilsTest(unittest.TestCase):
  def test_valid_program_uses_sll_fast_path(self):
    src = (
      "struct Point { let x: int; let y: int; }\n"
      "func add(a: int, b: int): int { return a + b; }\n"
    )
    listener = CustomErrorListener(quiet=True)
    res = parse_source(src, error_listener=listener)
    self.assertEqual(listener.errors, 0)
    self.assertTrue(res.used_sll)
    ast = ASTBuilder().visit(res.tree)
    self.assertEqual(len(ast.declarations), 2)

  def test_sll_ambiguous_empty_struct_literal_falls_back_to_ll_cleanly(self):
    src = (
      "struct Empty {}\n"
      "func make(): Empty { let e = Empty {}; return e; }\n"
    )
    listener = CustomErrorListener(quiet=True)
    res = parse_source(src, error_listener=listener)
    self.assertFalse(res.used_sll)
    self.assertEqual(listener.errors, 0)
    ast = ASTBuilder().visit(res.tree)
    self.assertEqual(len(ast.declarations), 2)

  def test_syntax_errors_match_direct_ll_diagnostics(self):
    broken_cases = [
      "let x int = 42;",
      "func broken(a: int {\n  return a;\n",
      "let bad = @@@;\nlet ok: int = 1;\n",
    ]
    for src in broken_cases:
      two_stage_listener = CustomErrorListener(
        file_path="broken.sp", source_content=src, quiet=True
      )
      res = parse_source(src, error_listener=two_stage_listener)
      self.assertFalse(res.used_sll)

      ll_listener = CustomErrorListener(
        file_path="broken.sp", source_content=src, quiet=True
      )
      lexer = SapphireLexer(InputStream(src))
      lexer.removeErrorListeners()
      lexer.addErrorListener(ll_listener)
      parser = SapphireParser(CommonTokenStream(lexer))
      parser.removeErrorListeners()
      parser.addErrorListener(ll_listener)
      parser.program()

      self.assertEqual(
        two_stage_listener.error_messages,
        ll_listener.error_messages,
        f"Diagnostic mismatch for {src!r}",
      )

  def test_expression_rule_require_eof_handles_valid_and_trailing_tokens(self):
    listener = CustomErrorListener(quiet=True)
    res_init = parse_source(
      "Point { x = 1, y = 2 }",
      rule="expression",
      error_listener=listener,
      require_eof=True,
    )
    self.assertEqual(listener.errors, 0)
    self.assertTrue(res_init.used_sll)
    self.assertEqual(res_init.token_stream.LA(1), Token.EOF)

    res_trailing = parse_source(
      "a + b ;", rule="expression", error_listener=listener, require_eof=True
    )
    self.assertFalse(res_trailing.used_sll)
    self.assertNotEqual(res_trailing.token_stream.LA(1), Token.EOF)

  def test_all_samples_parse_cleanly_with_two_stage_helper(self):
    sample_files = sorted((_REPO_ROOT / "samples").rglob("*.sp"))
    self.assertGreater(len(sample_files), 0)
    sll_hits = 0
    for sp_file in sample_files:
      code = sp_file.read_text(encoding="utf-8")
      listener = CustomErrorListener(
        file_path=str(sp_file), source_content=code, quiet=True
      )
      res = parse_source(code, error_listener=listener)
      self.assertEqual(
        listener.errors,
        0,
        f"Unexpected syntax error in {sp_file}: {listener.error_messages}",
      )
      if res.used_sll:
        sll_hits += 1
    # Ensure SLL fast path handles the majority of real-world sample programs.
    self.assertGreater(sll_hits, len(sample_files) // 2)


if __name__ == "__main__":
  unittest.main()
