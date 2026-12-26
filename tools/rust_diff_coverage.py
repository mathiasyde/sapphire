"""PR diff-coverage checker for Sapphire Rust compiler crates (`compiler/`).

Measures line coverage on added or modified executable Rust lines relative to
a git base ref using an LCOV report produced by `cargo llvm-cov --lcov`.
Mirrors `tools/diff_coverage.py` so Rust compiler PRs maintain strict diff
coverage without forcing contrived tests for legacy defensive error paths.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:  # pragma: no cover
  sys.path.insert(0, str(_REPO_ROOT))

from tools.diff_coverage import (  # noqa: E402
  FileDiffCoverage,
  _format_line_ranges,
  get_git_diff,
  parse_changed_lines,
)

_DEFAULT_LCOV_PATH = "compiler/target/lcov.info"


def is_tracked_rust_file(rel_path: str) -> bool:
  """Returns True if *rel_path* is a non-test `.rs` file under `compiler/`."""
  norm = rel_path.replace("\\", "/")
  if not norm.endswith(".rs"):
    return False
  if not norm.startswith("compiler/sapphire-"):
    return False
  return not Path(norm).name.endswith("_test.rs")


def _normalize_lcov_path(raw_path: str, repo_root: Path) -> str:
  """Maps an absolute or relative LCOV `SF:` path to a repo-relative path."""
  norm = raw_path.strip().replace("\\", "/")
  root_str = repo_root.resolve().as_posix().rstrip("/") + "/"
  if norm.startswith(root_str):
    return norm[len(root_str) :]
  # Handle paths from symlinked or container roots by anchoring on `compiler/`.
  marker = "/compiler/"
  if marker in norm:
    return norm[norm.index(marker) + 1 :]
  return norm.lstrip("./")


def parse_lcov(
  lcov_text: str, repo_root: Path = _REPO_ROOT
) -> dict[str, dict[int, int]]:
  """Parses LCOV text into `{rel_path: {1-based line: total_hits}}`.

  Workspace `cargo llvm-cov` runs can emit multiple records for the same source
  file across crate and binary targets; hit counts are merged per line so a
  line executed by any test binary counts as covered.
  """
  hits_by_file: dict[str, dict[int, int]] = {}
  current_file: str | None = None

  for raw_line in lcov_text.splitlines():
    line = raw_line.strip()
    if line.startswith("SF:"):
      current_file = _normalize_lcov_path(line[3:], repo_root)
      continue
    if line == "end_of_record":
      current_file = None
      continue
    if current_file is None or not line.startswith("DA:"):
      continue
    parts = line[3:].split(",")
    if len(parts) < 2:
      continue
    try:
      line_no = int(parts[0])
      hits = int(parts[1])
    except ValueError:
      continue
    file_hits = hits_by_file.setdefault(current_file, {})
    file_hits[line_no] = file_hits.get(line_no, 0) + hits

  return hits_by_file


def compute_rust_diff_coverage(
  changed_by_file: dict[str, set[int]],
  lcov_hits: dict[str, dict[int, int]],
) -> list[FileDiffCoverage]:
  """Intersects changed Rust lines with LCOV-instrumented executable lines."""
  results: list[FileDiffCoverage] = []
  for rel_path in sorted(changed_by_file):
    if not is_tracked_rust_file(rel_path):
      continue
    file_hits = lcov_hits.get(rel_path)
    if not file_hits:
      continue
    changed_exec = sorted(changed_by_file[rel_path] & set(file_hits))
    if not changed_exec:
      continue
    missed_exec = [num for num in changed_exec if file_hits[num] == 0]
    results.append(FileDiffCoverage(rel_path, changed_exec, missed_exec))
  return results


def run_rust_diff_coverage(
  *,
  lcov_file: str | None = None,
  base_ref: str = "origin/main",
  fail_under: float = 90.0,
  diff_text: str | None = None,
  repo_root: Path = _REPO_ROOT,
) -> int:
  """Evaluates Rust diff coverage and returns 0 when meeting *fail_under*."""
  lcov_path = (
    Path(lcov_file)
    if lcov_file is not None
    else repo_root / _DEFAULT_LCOV_PATH
  )
  if not lcov_path.is_file():
    print(
      f"FAIL: Rust LCOV report not found at '{lcov_path}'. "
      "Run `pipenv run coverage-rust` first.",
      file=sys.stderr,
    )
    return 2

  raw_diff = (
    diff_text if diff_text is not None else get_git_diff(base_ref, repo_root)
  )
  changed_by_file = parse_changed_lines(raw_diff)
  lcov_hits = parse_lcov(
    lcov_path.read_text(encoding="utf-8"), repo_root=repo_root
  )
  file_results = compute_rust_diff_coverage(changed_by_file, lcov_hits)

  total_lines = sum(item.total for item in file_results)
  covered_lines = sum(item.covered for item in file_results)

  if total_lines == 0:
    print("Rust diff coverage: no executable Rust lines changed (skipped).")
    return 0

  print(f"{'File':<55} {'Lines':>6} {'Miss':>6} {'Cover':>8}  Missing")
  print("-" * 88)
  for item in file_results:
    pct = 100.0 * item.covered / item.total
    miss_str = _format_line_ranges(item.missed_exec_lines)
    print(
      f"{item.rel_path:<55} {item.total:>6} "
      f"{len(item.missed_exec_lines):>6} {pct:>7.2f}%  {miss_str}"
    )
  print("-" * 88)
  total_pct = 100.0 * covered_lines / total_lines
  total_missed = total_lines - covered_lines
  print(
    f"{'TOTAL':<55} {total_lines:>6} {total_missed:>6} {total_pct:>7.2f}%"
  )

  if fail_under > 0 and total_pct < fail_under:
    print(
      f"FAIL: Rust diff coverage {total_pct:.2f}% < required {fail_under:.1f}%",
      file=sys.stderr,
    )
    return 1
  return 0


def main(argv: list[str] | None = None) -> int:
  parser = argparse.ArgumentParser(
    description="Verify line coverage on added/modified Rust lines in a diff."
  )
  parser.add_argument(
    "--lcov",
    default=None,
    help=(
      f"Path to LCOV report from `cargo llvm-cov` "
      f"(default: <repo>/{_DEFAULT_LCOV_PATH})."
    ),
  )
  parser.add_argument(
    "--base",
    default="origin/main",
    help="Git base ref to diff against (default: origin/main).",
  )
  parser.add_argument(
    "--fail-under",
    type=float,
    default=90.0,
    help="Minimum required Rust diff coverage percentage (default: 90.0).",
  )
  args = parser.parse_args(argv)
  try:
    return run_rust_diff_coverage(
      lcov_file=args.lcov,
      base_ref=args.base,
      fail_under=args.fail_under,
    )
  except RuntimeError as err:
    print(f"FAIL: {err}", file=sys.stderr)
    return 2


if __name__ == "__main__":  # pragma: no cover
  sys.exit(main())
