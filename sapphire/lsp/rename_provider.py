"""LSP Rename Symbol (`prepareRename` and `rename`) provider for Sapphire."""

from __future__ import annotations

import re
from typing import Any

from lsprotocol.types import (
  Position,
  PrepareRenameParams,
  PrepareRenamePlaceholder,
  Range,
)
from pygls.exceptions import JsonRpcInvalidParams

from sapphire.lsp.semantic_tokens import codepoint_span_to_utf16, get_doc_line
from sapphire.lsp.symbol_resolver import (
  BUILTIN_TYPE_NAMES,
  RESERVED_SPECIAL_NAMES,
  SAPPHIRE_KEYWORDS,
  resolve_symbol_at_position,
)
from sapphire.parser.ast import SourceSpan

_IDENTIFIER_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def validate_new_name(new_name: str) -> None:
  """Validates a requested rename target identifier.

  Raises `JsonRpcInvalidParams` with a human-readable message if *new_name* is
  not a legal, non-reserved Sapphire identifier.
  """
  if not new_name or not _IDENTIFIER_RE.match(new_name):
    raise JsonRpcInvalidParams(
      f"Cannot rename to '{new_name}': not a valid Sapphire identifier."
    )
  if new_name in SAPPHIRE_KEYWORDS:
    raise JsonRpcInvalidParams(
      f"Cannot rename to '{new_name}': reserved Sapphire keyword."
    )
  if new_name in RESERVED_SPECIAL_NAMES:
    raise JsonRpcInvalidParams(
      f"Cannot rename to '{new_name}': reserved special identifier."
    )
  if new_name in BUILTIN_TYPE_NAMES:
    raise JsonRpcInvalidParams(
      f"Cannot rename to '{new_name}': reserved built-in type name."
    )


def span_to_utf16_range(
  span: SourceSpan, line_text: str | None
) -> Range | None:
  """Converts a single-line code-point `SourceSpan` to an LSP UTF-16 `Range`."""
  if (
    span.start_line is None
    or span.start_column is None
    or span.length is None
    or span.start_line <= 0
    or span.length <= 0
  ):
    return None
  lsp_line = span.start_line - 1
  if line_text is not None:
    start_u16, len_u16 = codepoint_span_to_utf16(
      line_text, span.start_column, span.length
    )
  else:
    start_u16, len_u16 = span.start_column, span.length
  return Range(
    start=Position(line=lsp_line, character=start_u16),
    end=Position(line=lsp_line, character=start_u16 + len_u16),
  )


class RenameProvider:
  """Provides `textDocument/prepareRename` and `textDocument/rename`."""

  @classmethod
  def prepare_rename(
    cls, ls: Any, params: PrepareRenameParams
  ) -> PrepareRenamePlaceholder | None:
    """Validates whether the symbol at *params.position* can be renamed."""
    uri = params.text_document.uri
    target = resolve_symbol_at_position(ls, uri, params.position)
    if target is None:
      return None
    line_num = target.cursor_span.start_line
    line_text = (
      get_doc_line(ls, uri, line_num) if line_num is not None else None
    )
    utf16_range = span_to_utf16_range(target.cursor_span, line_text)
    if utf16_range is None:
      return None
    return PrepareRenamePlaceholder(range=utf16_range, placeholder=target.name)
