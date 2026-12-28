"""Two-stage ANTLR4 parsing helpers (SLL fast path with LL fallback).

ANTLR4's Python runtime runs pure-Python ATN simulation. In the default
``PredictionMode.LL`` mode, full-context prediction on expression and statement
decisions can be 5x-15x slower than ``PredictionMode.SLL``.

All Sapphire entry points should parse through ``parse_source`` so valid inputs
take the fast ``SLL`` path with ``BailErrorStrategy`` and automatically fall
back to full ``LL`` prediction with ``DefaultErrorStrategy`` and the caller's
error listener on SLL ambiguities or genuine syntax errors.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from antlr4 import CommonTokenStream, InputStream, Token
from antlr4.atn.PredictionMode import PredictionMode
from antlr4.error.Errors import ParseCancellationException
from antlr4.error.ErrorStrategy import BailErrorStrategy, DefaultErrorStrategy

from sapphire.parser.gen.SapphireLexer import SapphireLexer
from sapphire.parser.gen.SapphireParser import SapphireParser


@dataclass(slots=True)
class ParseResult:
  """Concrete parse tree and ANTLR state produced by ``parse_source``."""

  tree: Any
  parser: SapphireParser
  token_stream: CommonTokenStream
  used_sll: bool


def parse_source(
  source: str | InputStream,
  *,
  rule: str = "program",
  error_listener: Any | None = None,
  require_eof: bool = False,
) -> ParseResult:
  """Lexes once and parses *source* using ANTLR4 two-stage ``SLL -> LL``.

  The lexer runs once into a buffered ``CommonTokenStream`` so falling back to
  ``LL`` never re-lexes or duplicates lexer diagnostics.
  """
  input_stream = InputStream(source) if isinstance(source, str) else source
  lexer = SapphireLexer(input_stream)
  lexer.removeErrorListeners()
  if error_listener is not None:
    lexer.addErrorListener(error_listener)

  token_stream = CommonTokenStream(lexer)
  parser = SapphireParser(token_stream)
  parser.removeErrorListeners()

  # Stage 1: fast SLL prediction without error reporting; bail on first
  # ambiguity or syntax error so Stage 2 can produce full LL diagnostics.
  parser._errHandler = BailErrorStrategy()
  parser._interp.predictionMode = PredictionMode.SLL
  try:
    tree = getattr(parser, rule)()
    if not require_eof or token_stream.LA(1) == Token.EOF:
      return ParseResult(
        tree=tree, parser=parser, token_stream=token_stream, used_sll=True
      )
  except ParseCancellationException:
    pass

  # Stage 2: reset token stream & parser state and re-parse with full LL.
  token_stream.reset()
  parser.reset()
  parser._errHandler = DefaultErrorStrategy()
  parser._interp.predictionMode = PredictionMode.LL
  if error_listener is not None:
    parser.addErrorListener(error_listener)
  tree = getattr(parser, rule)()
  return ParseResult(
    tree=tree, parser=parser, token_stream=token_stream, used_sll=False
  )
