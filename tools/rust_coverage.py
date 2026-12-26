"""Unified Rust compiler coverage driver (`cargo-llvm-cov`).

Executes `cargo test --workspace` and (in `--mode merged`) runs Python-driven
E2E compiler suites against the instrumented `sapphire-native` binary so
`sapphire-llvm` and `sapphire-mir` codegen/printer paths contribute to the
LCOV report while `sapphire-runtime` stays strictly measured via pure-Rust
unit tests (matching Miri's scope).

`sapphire-runtime` is measured in its own isolated `cargo llvm-cov -p
sapphire-runtime` pass and merged at the LCOV level because `sapphire-llvm`
links `sapphire-runtime` as a dev-dependency (for `abi_layout_test.rs`);
measuring both in a single `llvm-cov` invocation duplicates unmangled
`#[no_mangle]` `sp_*` symbols across object files and under-reports runtime
hit counts.
"""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:  # pragma: no cover
  sys.path.insert(0, str(_REPO_ROOT))

from tools.rust_diff_coverage import (  # noqa: E402
  is_tracked_rust_file,
  parse_lcov,
)

_DEFAULT_LCOV_PATH = "compiler/target/lcov.info"
_IGNORE_TEST_REGEX = r"_test\.rs$"
_IGNORE_COMPILER_REGEX = r"(_test\.rs$|/sapphire-runtime/)"
_RUNTIME_PREFIX = "compiler/sapphire-runtime/"


def parse_show_env_output(stdout: str) -> dict[str, str]:
  """Parses `cargo llvm-cov show-env --sh` output into `{KEY: VALUE}`."""
  env_updates: dict[str, str] = {}
  for raw_line in stdout.splitlines():
    line = raw_line.strip()
    if not line or not line.startswith("export "):
      continue
    assignment = line[len("export ") :].strip()
    if "=" not in assignment:
      continue
    key, raw_val = assignment.split("=", 1)
    key = key.strip()
    if not key:
      continue
    tokens = shlex.split(raw_val, posix=True)
    env_updates[key] = tokens[0] if tokens else ""
  return env_updates


def compute_crate_line_coverage(
  lcov_hits: dict[str, dict[int, int]],
  crate_prefix: str = _RUNTIME_PREFIX,
) -> tuple[int, int, float]:
  """Returns `(covered_lines, total_lines, percentage)` for *crate_prefix*."""
  norm_prefix = crate_prefix.replace("\\", "/")
  if not norm_prefix.endswith("/"):
    norm_prefix += "/"
  covered = 0
  total = 0
  for rel_path, line_hits in lcov_hits.items():
    norm_path = rel_path.replace("\\", "/")
    if not norm_path.startswith(norm_prefix):
      continue
    if not is_tracked_rust_file(norm_path):
      continue
    total += len(line_hits)
    covered += sum(1 for hits in line_hits.values() if hits > 0)
  pct = (100.0 * covered / total) if total > 0 else 0.0
  return covered, total, pct


def summarize_lcov_by_crate(
  lcov_hits: dict[str, dict[int, int]],
) -> tuple[dict[str, tuple[int, int]], int, int, float]:
  """Returns `(by_crate_counts, total_covered, total_lines, total_pct)`."""
  by_crate: dict[str, list[int]] = defaultdict(lambda: [0, 0])
  for rel_path, line_hits in lcov_hits.items():
    norm_path = rel_path.replace("\\", "/")
    if not is_tracked_rust_file(norm_path):
      continue
    parts = norm_path.split("/")
    crate_name = parts[1] if len(parts) > 1 else parts[0]
    by_crate[crate_name][0] += sum(1 for hits in line_hits.values() if hits > 0)
    by_crate[crate_name][1] += len(line_hits)

  summary = {k: (v[0], v[1]) for k, v in sorted(by_crate.items())}
  total_cov = sum(cov for cov, _ in summary.values())
  total_lines = sum(tot for _, tot in summary.values())
  total_pct = (100.0 * total_cov / total_lines) if total_lines > 0 else 0.0
  return summary, total_cov, total_lines, total_pct


def _run_step(
  cmd: list[str],
  *,
  cwd: Path,
  env: dict[str, str],
  capture_output: bool = False,
) -> subprocess.CompletedProcess[str]:
  """Runs a subprocess step and raises `RuntimeError` on non-zero exit."""
  proc = subprocess.run(
    cmd,
    cwd=str(cwd),
    env=env,
    capture_output=capture_output,
    text=True,
    check=False,
  )
  if proc.returncode != 0:
    detail = ""
    if capture_output:
      detail = f"\n{proc.stdout}\n{proc.stderr}".strip()
    raise RuntimeError(
      f"Command failed (exit {proc.returncode}): {' '.join(cmd)}"
      + (f"\n{detail}" if detail else "")
    )
  return proc


def _resolve_cov_env(
  repo_root: Path, manifest_path: Path, cov_target_dir: Path
) -> dict[str, str]:
  """Queries `cargo llvm-cov show-env --sh` using an isolated target dir."""
  base_env = os.environ.copy()
  base_env["CARGO_TARGET_DIR"] = str(cov_target_dir)
  proc = _run_step(
    [
      "cargo",
      "llvm-cov",
      "show-env",
      "--sh",
      "--manifest-path",
      str(manifest_path),
    ],
    cwd=repo_root,
    env=base_env,
    capture_output=True,
  )
  merged = base_env.copy()
  merged.update(parse_show_env_output(proc.stdout))
  merged["CARGO_TARGET_DIR"] = str(cov_target_dir)
  return merged


def _collect_runtime_lcov(
  repo_root: Path,
  manifest_path: Path,
  plain_env: dict[str, str],
  out_path: Path,
) -> str:
  """Collects pure-Rust unit LCOV for `sapphire-runtime` (Miri scope).

  Uses a dedicated `CARGO_TARGET_DIR` so `llvm-cov` only scans the
  `sapphire-runtime` test binary and never collides on `#[no_mangle]` `sp_*`
  symbols with `sapphire-llvm`'s dev-dependency copy of the runtime `rlib`.
  """
  runtime_env = plain_env.copy()
  runtime_env["CARGO_TARGET_DIR"] = str(
    repo_root / "compiler" / "target" / "llvm-cov-runtime"
  )
  _run_step(
    [
      "cargo",
      "llvm-cov",
      "--manifest-path",
      str(manifest_path),
      "-p",
      "sapphire-runtime",
      "--ignore-filename-regex",
      _IGNORE_TEST_REGEX,
      "--lcov",
      "--output-path",
      str(out_path),
    ],
    cwd=repo_root,
    env=runtime_env,
  )
  return out_path.read_text(encoding="utf-8")


def _run_merged_e2e_steps(
  repo_root: Path,
  manifest_path: Path,
  cov_target_dir: Path,
  cov_env: dict[str, str],
) -> None:
  """Builds instrumented `sapphire-native` and runs `-O0` E2E suites."""
  _run_step(
    [
      "cargo",
      "build",
      "--manifest-path",
      str(manifest_path),
      "-p",
      "sapphire-native",
    ],
    cwd=repo_root,
    env=cov_env,
  )
  bin_name = "sapphire-native.exe" if os.name == "nt" else "sapphire-native"
  e2e_env = cov_env.copy()
  e2e_env["SAPPHIRE_NATIVE_BIN"] = str(cov_target_dir / "debug" / bin_name)
  e2e_env["SAPPHIRE_NATIVE_E2E_OPT"] = "0"
  _run_step(
    [sys.executable, "tools/diff_compiler.py", "--phase", "0"],
    cwd=repo_root,
    env=e2e_env,
  )
  _run_step(
    [sys.executable, "-m", "unittest", "testing/e2e/native_e2e_test.py"],
    cwd=repo_root,
    env=e2e_env,
  )


def _collect_compiler_lcov(
  repo_root: Path,
  manifest_path: Path,
  cov_target_dir: Path,
  runtime_lib: Path,
  mode: str,
  out_path: Path,
) -> str:
  """Collects unit (+ optional E2E merged) LCOV for compiler crates."""
  cov_env = _resolve_cov_env(repo_root, manifest_path, cov_target_dir)
  cov_env["SAPPHIRE_RUNTIME_LIB"] = str(runtime_lib)

  _run_step(
    [
      "cargo",
      "llvm-cov",
      "clean",
      "--workspace",
      "--manifest-path",
      str(manifest_path),
    ],
    cwd=repo_root,
    env=cov_env,
  )
  _run_step(
    [
      "cargo",
      "test",
      "--manifest-path",
      str(manifest_path),
      "--workspace",
      "--exclude",
      "sapphire-runtime",
    ],
    cwd=repo_root,
    env=cov_env,
  )
  if mode == "merged":
    _run_merged_e2e_steps(repo_root, manifest_path, cov_target_dir, cov_env)

  report_base = [
    "cargo",
    "llvm-cov",
    "report",
    "--manifest-path",
    str(manifest_path),
    "--ignore-filename-regex",
    _IGNORE_COMPILER_REGEX,
  ]
  _run_step(
    [*report_base, "--lcov", "--output-path", str(out_path)],
    cwd=repo_root,
    env=cov_env,
  )
  _run_step([*report_base, "--summary-only"], cwd=repo_root, env=cov_env)
  return out_path.read_text(encoding="utf-8")


def _print_crate_summary(
  by_crate: dict[str, tuple[int, int]],
  total_cov: int,
  total_lines: int,
  total_pct: float,
) -> None:
  """Prints the unified per-crate line coverage table."""
  print(f"\n{'Crate':<28} {'Covered':>8} {'Lines':>8} {'Cover':>9}")
  print("-" * 57)
  for crate, (cov, tot) in by_crate.items():
    pct = (100.0 * cov / tot) if tot > 0 else 0.0
    print(f"{crate:<28} {cov:>8} {tot:>8} {pct:>8.2f}%")
  print("-" * 57)
  print(f"{'TOTAL':<28} {total_cov:>8} {total_lines:>8} {total_pct:>8.2f}%")


def _check_coverage_floors(
  lcov_hits: dict[str, dict[int, int]],
  *,
  fail_under_lines: float | None,
  fail_under_runtime: float | None,
) -> int:
  """Prints the unified crate summary and enforces overall + runtime floors."""
  by_crate, total_cov, total_lines, total_pct = summarize_lcov_by_crate(
    lcov_hits
  )
  _print_crate_summary(by_crate, total_cov, total_lines, total_pct)

  rt_cov, rt_total, rt_pct = compute_crate_line_coverage(
    lcov_hits, _RUNTIME_PREFIX
  )
  print(
    f"sapphire-runtime pure-Rust unit line coverage: "
    f"{rt_cov}/{rt_total} ({rt_pct:.2f}%)"
  )

  failed = False
  if fail_under_lines is not None and total_pct < fail_under_lines:
    print(
      f"FAIL: Rust workspace line coverage {total_pct:.2f}% "
      f"< required {fail_under_lines:.1f}%",
      file=sys.stderr,
    )
    failed = True
  if fail_under_runtime is not None and rt_pct < fail_under_runtime:
    print(
      f"FAIL: sapphire-runtime unit line coverage {rt_pct:.2f}% "
      f"< required {fail_under_runtime:.1f}%",
      file=sys.stderr,
    )
    failed = True
  return 1 if failed else 0


def run_rust_coverage(
  *,
  mode: str = "merged",
  fail_under_lines: float | None = None,
  fail_under_runtime: float | None = None,
  lcov_out: str | None = None,
  repo_root: Path = _REPO_ROOT,
) -> int:
  """Runs Rust workspace (+ optional E2E) coverage and enforces dual floors."""
  manifest_path = repo_root / "compiler" / "Cargo.toml"
  lcov_path = (
    Path(lcov_out) if lcov_out is not None else repo_root / _DEFAULT_LCOV_PATH
  )
  runtime_lib = (
    repo_root / "compiler" / "target" / "debug" / "libsapphire_runtime.a"
  )
  cov_target_dir = repo_root / "compiler" / "target" / "llvm-cov-target"
  plain_env = os.environ.copy()

  # 1. Build uninstrumented staticlib so clang-linked E2E binaries link cleanly
  #    and `sapphire-runtime` stays strictly scoped to Miri-matched unit tests.
  _run_step(
    [
      "cargo",
      "build",
      "--manifest-path",
      str(manifest_path),
      "-p",
      "sapphire-runtime",
    ],
    cwd=repo_root,
    env=plain_env,
  )

  # 2. Collect runtime LCOV and compiler LCOV in isolated passes to avoid
  #    `#[no_mangle]` symbol collisions across crates, then merge into one LCOV.
  with tempfile.TemporaryDirectory(prefix="sapphire_rust_cov_") as tmpdir:
    tmp_path = Path(tmpdir)
    runtime_lcov = _collect_runtime_lcov(
      repo_root, manifest_path, plain_env, tmp_path / "runtime.lcov"
    )
    compiler_lcov = _collect_compiler_lcov(
      repo_root,
      manifest_path,
      cov_target_dir,
      runtime_lib,
      mode,
      tmp_path / "compiler.lcov",
    )

  merged_lcov = compiler_lcov.rstrip("\n") + "\n" + runtime_lcov
  lcov_path.parent.mkdir(parents=True, exist_ok=True)
  lcov_path.write_text(merged_lcov, encoding="utf-8")

  lcov_hits = parse_lcov(merged_lcov, repo_root=repo_root)
  return _check_coverage_floors(
    lcov_hits,
    fail_under_lines=fail_under_lines,
    fail_under_runtime=fail_under_runtime,
  )


def main(argv: list[str] | None = None) -> int:
  parser = argparse.ArgumentParser(
    description=(
      "Run unified Rust compiler coverage with dual workspace/runtime floors."
    )
  )
  parser.add_argument(
    "--mode",
    choices=("unit", "merged"),
    default="merged",
    help=(
      "Coverage mode: `unit` (cargo test only) or `merged` "
      "(cargo test + E2E instrumented sapphire-native; default: merged)."
    ),
  )
  parser.add_argument(
    "--fail-under-lines",
    type=float,
    default=None,
    help="Minimum overall workspace line coverage percentage.",
  )
  parser.add_argument(
    "--fail-under-runtime",
    type=float,
    default=None,
    help="Minimum pure-Rust `sapphire-runtime/` unit line coverage percentage.",
  )
  parser.add_argument(
    "--lcov-out",
    default=None,
    help=f"Output path for LCOV report (default: <repo>/{_DEFAULT_LCOV_PATH}).",
  )
  args = parser.parse_args(argv)
  try:
    return run_rust_coverage(
      mode=args.mode,
      fail_under_lines=args.fail_under_lines,
      fail_under_runtime=args.fail_under_runtime,
      lcov_out=args.lcov_out,
    )
  except RuntimeError as err:
    print(f"FAIL: {err}", file=sys.stderr)
    return 2


if __name__ == "__main__":  # pragma: no cover
  sys.exit(main())
