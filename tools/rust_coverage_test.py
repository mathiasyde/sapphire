"""Unit tests for `tools/rust_coverage.py`."""

from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.rust_coverage import (
  compute_crate_line_coverage,
  main,
  parse_show_env_output,
  run_rust_coverage,
  summarize_lcov_by_crate,
)


class ParseShowEnvOutputTest(unittest.TestCase):
  def test_parses_single_double_and_unquoted_exports(self) -> None:
    sample = "\n".join(
      [
        "info: cargo-llvm-cov setting cfg(coverage)",
        "",
        "export LLVM_PROFILE_FILE='/tmp/cov/compiler-%p-%4m.profraw'",
        'export RUSTFLAGS="-C instrument-coverage --cfg=coverage"',
        "export CARGO_LLVM_COV=1",
        "export EMPTY_VAL=''",
        "export INVALID_NO_EQUALS",
        "export =missing_key",
      ]
    )
    parsed = parse_show_env_output(sample)
    self.assertEqual(
      parsed,
      {
        "LLVM_PROFILE_FILE": "/tmp/cov/compiler-%p-%4m.profraw",
        "RUSTFLAGS": "-C instrument-coverage --cfg=coverage",
        "CARGO_LLVM_COV": "1",
        "EMPTY_VAL": "",
      },
    )


class ComputeCrateLineCoverageTest(unittest.TestCase):
  def test_filters_to_runtime_crate_and_summarizes_by_crate(self) -> None:
    lcov_hits = {
      "compiler/sapphire-runtime/array.rs": {10: 3, 11: 0, 12: 1, 13: 2},
      "compiler/sapphire-runtime/array_test.rs": {1: 0, 2: 0},
      "compiler/sapphire-llvm/emitter.rs": {1: 1, 2: 1, 3: 0},
    }
    cov, total, pct = compute_crate_line_coverage(
      lcov_hits, "compiler/sapphire-runtime"
    )
    self.assertEqual((cov, total), (3, 4))
    self.assertAlmostEqual(pct, 75.0)

    by_crate, tot_cov, tot_lines, tot_pct = summarize_lcov_by_crate(lcov_hits)
    self.assertEqual(
      by_crate,
      {"sapphire-llvm": (2, 3), "sapphire-runtime": (3, 4)},
    )
    self.assertEqual((tot_cov, tot_lines), (5, 7))
    self.assertAlmostEqual(tot_pct, 500.0 / 7.0)

  def test_zero_matching_lines_returns_zero(self) -> None:
    self.assertEqual(
      compute_crate_line_coverage({}, "compiler/sapphire-runtime/"),
      (0, 0, 0.0),
    )
    self.assertEqual(summarize_lcov_by_crate({}), ({}, 0, 0, 0.0))


class RunRustCoverageOrchestrationTest(unittest.TestCase):
  def _make_fake_runner(
    self,
    runtime_lcov: str,
    compiler_lcov: str,
    *,
    fail_on_cmd: str | None = None,
  ):
    calls: list[tuple[list[str], dict[str, str]]] = []

    def fake_run(
      cmd, *, cwd=None, env=None, capture_output=False, text=False, check=False
    ):
      cmd_list = list(cmd)
      env_dict = dict(env or {})
      calls.append((cmd_list, env_dict))
      joined = " ".join(cmd_list)
      if fail_on_cmd is not None and fail_on_cmd in joined:
        return subprocess.CompletedProcess(cmd_list, 1, "out", "boom")
      if "show-env" in cmd_list:
        return subprocess.CompletedProcess(
          cmd_list,
          0,
          "export LLVM_PROFILE_FILE='/tmp/p.profraw'\nexport CARGO_LLVM_COV=1\n",
          "",
        )
      if "--lcov" in cmd_list:
        out_path = Path(cmd_list[cmd_list.index("--output-path") + 1])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        content = (
          runtime_lcov if "sapphire-runtime" in cmd_list else compiler_lcov
        )
        out_path.write_text(content, encoding="utf-8")
      return subprocess.CompletedProcess(cmd_list, 0, "", "")

    return calls, fake_run

  def test_unit_mode_runs_cargo_test_and_enforces_dual_floors(self) -> None:
    rt_lcov = (
      "SF:compiler/sapphire-runtime/array.rs\n"
      "DA:1,1\nDA:2,1\nDA:3,1\nDA:4,0\n"
      "end_of_record\n"
    )
    comp_lcov = (
      "SF:compiler/sapphire-mir/ir.rs\n"
      "DA:1,1\nDA:2,1\n"
      "end_of_record\n"
    )
    with tempfile.TemporaryDirectory() as tmpdir:
      root = Path(tmpdir)
      lcov_out = root / "out" / "lcov.info"
      calls, fake_run = self._make_fake_runner(rt_lcov, comp_lcov)
      with patch("tools.rust_coverage.subprocess.run", side_effect=fake_run):
        rc_pass = run_rust_coverage(
          mode="unit",
          fail_under_lines=80.0,
          fail_under_runtime=75.0,
          lcov_out=str(lcov_out),
          repo_root=root,
        )
        rc_fail_rt = run_rust_coverage(
          mode="unit",
          fail_under_lines=80.0,
          fail_under_runtime=80.0,
          lcov_out=str(lcov_out),
          repo_root=root,
        )
        rc_fail_ws = run_rust_coverage(
          mode="unit",
          fail_under_lines=90.0,
          fail_under_runtime=70.0,
          lcov_out=str(lcov_out),
          repo_root=root,
        )
      self.assertEqual(rc_pass, 0)
      self.assertEqual(rc_fail_rt, 1)
      self.assertEqual(rc_fail_ws, 1)
      self.assertTrue(lcov_out.is_file())
      all_cmds = [" ".join(c) for c, _ in calls]
      self.assertFalse(any("diff_compiler.py" in cmd for cmd in all_cmds))
      self.assertFalse(any("native_e2e_test.py" in cmd for cmd in all_cmds))
      rt_cov_envs = [
        env
        for cmd, env in calls
        if "llvm-cov" in cmd and "sapphire-runtime" in cmd
      ]
      self.assertTrue(rt_cov_envs)
      for env in rt_cov_envs:
        self.assertTrue(env["CARGO_TARGET_DIR"].endswith("llvm-cov-runtime"))

  def test_merged_mode_runs_e2e_with_instrumented_native_bin_and_o0(
    self,
  ) -> None:
    rt_lcov = (
      "SF:compiler/sapphire-runtime/array.rs\nDA:1,1\nDA:2,1\nend_of_record\n"
    )
    comp_lcov = (
      "SF:compiler/sapphire-llvm/emitter.rs\nDA:1,1\nDA:2,1\nend_of_record\n"
    )
    with tempfile.TemporaryDirectory() as tmpdir:
      root = Path(tmpdir)
      lcov_out = root / "lcov.info"
      calls, fake_run = self._make_fake_runner(rt_lcov, comp_lcov)
      with patch("tools.rust_coverage.subprocess.run", side_effect=fake_run):
        rc = run_rust_coverage(
          mode="merged",
          fail_under_lines=85.0,
          fail_under_runtime=85.0,
          lcov_out=str(lcov_out),
          repo_root=root,
        )
      self.assertEqual(rc, 0)
      e2e_calls = [
        (cmd, env)
        for cmd, env in calls
        if "diff_compiler.py" in " ".join(cmd)
        or "native_e2e_test.py" in " ".join(cmd)
      ]
      self.assertEqual(len(e2e_calls), 2)
      for _, env in e2e_calls:
        self.assertEqual(env["SAPPHIRE_NATIVE_E2E_OPT"], "0")
        self.assertIn("llvm-cov-target", env["SAPPHIRE_NATIVE_BIN"])
        self.assertTrue(
          env["SAPPHIRE_RUNTIME_LIB"].endswith("libsapphire_runtime.a")
        )
        self.assertEqual(env["LLVM_PROFILE_FILE"], "/tmp/p.profraw")

  def test_main_returns_exit_code_2_on_command_error(self) -> None:
    rt_lcov = "SF:compiler/sapphire-runtime/array.rs\nDA:1,1\nend_of_record\n"
    comp_lcov = "SF:compiler/sapphire-mir/ir.rs\nDA:1,1\nend_of_record\n"
    with tempfile.TemporaryDirectory() as tmpdir:
      lcov_out = Path(tmpdir) / "lcov.info"
      _, fail_build = self._make_fake_runner(
        rt_lcov, comp_lcov, fail_on_cmd="show-env"
      )
      with patch("tools.rust_coverage.subprocess.run", side_effect=fail_build):
        rc_err = main(["--mode", "unit", "--lcov-out", str(lcov_out)])
      self.assertEqual(rc_err, 2)


if __name__ == "__main__":
  unittest.main()
