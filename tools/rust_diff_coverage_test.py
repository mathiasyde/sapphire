"""Unit tests for tools/rust_diff_coverage.py."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from testing.test_utils import suppress_output
from tools import rust_diff_coverage


class RustDiffCoverageTest(unittest.TestCase):
  """Tests LCOV parsing, Rust file filtering, diff intersection, and CLI."""

  def test_is_tracked_rust_file_filters_compiler_crates(self):
    self.assertTrue(
      rust_diff_coverage.is_tracked_rust_file(
        "compiler/sapphire-llvm/emitter.rs"
      )
    )
    self.assertTrue(
      rust_diff_coverage.is_tracked_rust_file(
        "compiler/sapphire-runtime/array.rs"
      )
    )
    self.assertFalse(
      rust_diff_coverage.is_tracked_rust_file(
        "compiler/sapphire-llvm/emitter_test.rs"
      )
    )
    self.assertFalse(
      rust_diff_coverage.is_tracked_rust_file(
        "compiler/sapphire-llvm/abi_layout_test.rs"
      )
    )
    self.assertFalse(
      rust_diff_coverage.is_tracked_rust_file("compiler/target/debug/foo.rs")
    )
    self.assertFalse(
      rust_diff_coverage.is_tracked_rust_file("sapphire/mir/lowerer.py")
    )
    self.assertFalse(
      rust_diff_coverage.is_tracked_rust_file("compiler/sapphire-mir/README.md")
    )

  def test_parse_lcov_merges_records_and_normalizes_paths(self):
    repo_root = Path("/work/sapphire")
    lcov_text = "\n".join(
      [
        "TN:",
        "SF:/work/sapphire/compiler/sapphire-llvm/emitter.rs",
        "DA:10,0",
        "DA:11,2",
        "DA:bad,entry",
        "DA:onlyone",
        "end_of_record",
        "SF:/other/container/compiler/sapphire-llvm/emitter.rs",
        "DA:10,3",
        "DA:12,0,checksum",
        "end_of_record",
        "DA:99,1",
        "SF:./compiler/sapphire-runtime/string.rs",
        "DA:5,1",
        "end_of_record",
      ]
    )
    parsed = rust_diff_coverage.parse_lcov(lcov_text, repo_root=repo_root)
    self.assertEqual(
      parsed["compiler/sapphire-llvm/emitter.rs"],
      {10: 3, 11: 2, 12: 0},
    )
    self.assertEqual(
      parsed["compiler/sapphire-runtime/string.rs"],
      {5: 1},
    )

  def test_run_rust_diff_coverage_pass_fail_empty_and_missing(self):
    with tempfile.TemporaryDirectory() as tmp:
      root = Path(tmp)
      lcov_path = root / "lcov.info"

      with suppress_output() as (_, err):
        rc_missing = rust_diff_coverage.run_rust_diff_coverage(
          lcov_file=str(lcov_path),
          diff_text="",
          repo_root=root,
        )
      self.assertEqual(rc_missing, 2)
      self.assertIn("Rust LCOV report not found", err.getvalue())

      lcov_path.write_text(
        "\n".join(
          [
            f"SF:{root / 'compiler' / 'sapphire-llvm' / 'emitter.rs'}",
            "DA:1,2",
            "DA:2,1",
            "DA:3,1",
            "DA:4,0",
            "end_of_record",
          ]
        )
        + "\n",
        encoding="utf-8",
      )
      diff_all_four = (
        "+++ b/compiler/sapphire-llvm/emitter.rs\n"
        "@@ -1,0 +1,4 @@\n"
        "+++ b/compiler/sapphire-llvm/emitter_test.rs\n"
        "@@ -1,0 +1,5 @@\n"
        "+++ b/compiler/sapphire-mir/uninstrumented.rs\n"
        "@@ -1,0 +1,2 @@\n"
      )
      diff_comment_only = (
        "+++ b/compiler/sapphire-llvm/emitter.rs\n@@ -1,0 +99,1 @@\n"
      )

      with suppress_output() as (out, err):
        rc_pass = rust_diff_coverage.run_rust_diff_coverage(
          lcov_file=str(lcov_path),
          fail_under=75.0,
          diff_text=diff_all_four,
          repo_root=root,
        )
      self.assertEqual(rc_pass, 0)
      self.assertIn("75.00%", out.getvalue())
      self.assertEqual(err.getvalue(), "")

      with suppress_output() as (_, err):
        rc_fail = rust_diff_coverage.run_rust_diff_coverage(
          lcov_file=str(lcov_path),
          fail_under=90.0,
          diff_text=diff_all_four,
          repo_root=root,
        )
      self.assertEqual(rc_fail, 1)
      self.assertIn("75.00% < required 90.0%", err.getvalue())

      with suppress_output() as (out, _):
        rc_empty = rust_diff_coverage.run_rust_diff_coverage(
          lcov_file=str(lcov_path),
          fail_under=90.0,
          diff_text=diff_comment_only,
          repo_root=root,
        )
      self.assertEqual(rc_empty, 0)
      self.assertIn("no executable Rust lines changed", out.getvalue())

  def test_main_cli_success_and_error_handling(self):
    with patch.object(
      rust_diff_coverage, "run_rust_diff_coverage", return_value=0
    ) as mock_run:
      rc = rust_diff_coverage.main(
        ["--lcov", "cov.info", "--base", "origin/main", "--fail-under", "90"]
      )
    self.assertEqual(rc, 0)
    mock_run.assert_called_once_with(
      lcov_file="cov.info",
      base_ref="origin/main",
      fail_under=90.0,
    )

    with (
      patch.object(
        rust_diff_coverage,
        "run_rust_diff_coverage",
        side_effect=RuntimeError("git boom"),
      ),
      suppress_output() as (_, err),
    ):
      rc_err = rust_diff_coverage.main([])
    self.assertEqual(rc_err, 2)
    self.assertIn("git boom", err.getvalue())


if __name__ == "__main__":
  unittest.main()
