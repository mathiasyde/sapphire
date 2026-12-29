"""CLI diagnostic presentation facade for Sapphire compiler and test runner.

Re-exports the core `Diagnostic` model and formatting helpers from
`src.common.diagnostics` for CLI entry points.
"""

import json
import sys

from sapphire.common.diagnostics import (
  Diagnostic,
  RelatedSpan,
  format_diagnostic,
  get_source_line,
)


def emit_check_report(
  *,
  json_output: bool,
  deny_warnings: bool,
  files_checked: list[str],
  error_diags: list[Diagnostic],
  warning_diags: list[Diagnostic],
  formatted_errors: list[str],
  formatted_warnings: list[str],
) -> None:
  """Emits JSON or text output for `sapphire check` and exits on failure."""
  failed = bool(error_diags) or (deny_warnings and bool(warning_diags))
  if json_output:
    payload = {
      "ok": not failed,
      "files_checked": files_checked,
      "errors": [d.to_dict() for d in error_diags],
      "warnings": [d.to_dict() for d in warning_diags],
    }
    print(json.dumps(payload, indent=2))
    if failed:
      sys.exit(1)
    return

  if formatted_warnings:
    print("\nWarnings:\n" + "\n".join(formatted_warnings), file=sys.stderr)

  if error_diags:
    if formatted_errors:
      all_syntax = all(d.code == "E_SYNTAX" for d in error_diags)
      header = (
        "\nSyntax Analysis failed with errors:\n"
        if all_syntax
        else "\nSemantic Analysis failed with errors:\n"
      )
      print(header + "\n".join(formatted_errors), file=sys.stderr)
    sys.exit(1)

  if deny_warnings and warning_diags:
    print(
      "\nSemantic Analysis failed with warnings (--deny-warnings).",
      file=sys.stderr,
    )
    sys.exit(1)

  print("\nSemantic Analysis completed successfully with 0 errors!")


__all__ = [
  "Diagnostic",
  "RelatedSpan",
  "emit_check_report",
  "format_diagnostic",
  "get_source_line",
]
