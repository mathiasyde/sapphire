"""Zero-dependency parallel unittest runner for Sapphire (`pipenv run test-fast`).

Discovers `*_test.py` modules under `sapphire/`, `testing/`, and `tools/`
(including `tools/vscode-extension/scripts/`) and executes each test module in
an isolated worker process via `concurrent.futures.ProcessPoolExecutor`.

Supports optional parallel coverage collection via `--coverage` using
`coverage run --parallel-mode`, followed by `coverage combine` and
`coverage report -m`.
"""

import argparse
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

_REPO_ROOT = str(Path(__file__).resolve().parent.parent)
_SEARCH_ROOTS = ("sapphire", "testing", "tools")

# Known long-running integration/matrix test modules scheduled first (LPT) so
# fast unit tests backfill remaining worker cores without creating a long tail.
_HEAVY_TEST_MODULES = (
  "sapphire/code_gen/samples_compilation_test.py",
  "testing/e2e/fuzz_diff_test.py",
  "sapphire/lsp/lsp_fuzz_test.py",
  "testing/e2e/native_e2e_test.py",
  "sapphire/code_gen/lua_transpiler_test.py",
  "sapphire/code_gen/python_transpiler_test.py",
  "sapphire/lsp/semantic_tokens_test.py",
  "sapphire/parser/parse_utils_test.py",
  "tools/diff_compiler_test.py",
  "sapphire/code_gen/transpiler_parity_test.py",
  "sapphire/code_gen/differential_parity_test.py",
  "sapphire/lsp/server_test.py",
  "sapphire/cli/sapphire_test.py",
  "sapphire/cli/test_runner_test.py",
  "sapphire/semantics/type_checker_ownership_test.py",
  "sapphire/semantics/soundness_matrix_test.py",
  "sapphire/semantics/stdlib_test.py",
)
_HEAVY_RANK = {path: idx for idx, path in enumerate(_HEAVY_TEST_MODULES)}
# Repo-wide integration sweeps skipped during `--changed-from` directory
# fallback unless directly modified or the only test module in that directory.
_DIFF_FALLBACK_EXCLUDE = frozenset(
  {
    "sapphire/code_gen/samples_compilation_test.py",
    "sapphire/lsp/lsp_fuzz_test.py",
    "sapphire/lsp/semantic_tokens_test.py",
    "testing/e2e/fuzz_diff_test.py",
    "testing/e2e/native_e2e_test.py",
  }
)


def _discover_test_files(
  roots: tuple[str, ...] = _SEARCH_ROOTS,
) -> list[str]:
  files: list[str] = []
  self_file = Path(__file__).resolve()
  for rel_root in roots:
    abs_root = Path(_REPO_ROOT) / rel_root
    if not abs_root.is_dir():
      continue
    for root, dirs, names in os.walk(abs_root):
      dirs[:] = [
        d for d in dirs if d not in ("__pycache__", "gen", "node_modules")
      ]
      for name in sorted(names):
        if name.endswith("_test.py"):
          full_path = (Path(root) / name).resolve()
          if full_path == self_file:
            continue
          files.append(os.path.relpath(full_path, _REPO_ROOT))
  files.sort()
  return files


def _resolve_target_files(targets: list[str]) -> list[str]:
  """Resolves explicit file or directory CLI targets to repo-relative paths."""
  resolved: set[str] = set()
  repo_root = Path(_REPO_ROOT).resolve()
  for raw in targets:
    candidate = Path(raw)
    if not candidate.is_absolute():
      candidate = repo_root / candidate
    candidate = candidate.resolve()
    if not candidate.exists():
      raise FileNotFoundError(f"Test target not found: {raw}")
    if candidate.is_dir():
      rel_dir = os.path.relpath(candidate, repo_root)
      resolved.update(_discover_test_files((rel_dir,)))
    else:
      resolved.add(os.path.relpath(candidate, repo_root))
  return sorted(resolved)


def _git_changed_paths(base_ref: str) -> list[str]:
  """Returns repo-relative paths modified vs *base_ref* plus untracked files."""
  diff_proc = subprocess.run(
    ["git", "diff", "--name-only", base_ref],
    cwd=_REPO_ROOT,
    capture_output=True,
    text=True,
  )
  if diff_proc.returncode != 0:
    msg = diff_proc.stderr.strip() or f"git diff against '{base_ref}' failed"
    raise RuntimeError(msg)
  untracked_proc = subprocess.run(
    ["git", "ls-files", "--others", "--exclude-standard"],
    cwd=_REPO_ROOT,
    capture_output=True,
    text=True,
  )
  paths: set[str] = set()
  for line in diff_proc.stdout.splitlines():
    if line.strip():
      paths.add(line.strip().replace("\\", "/"))
  if untracked_proc.returncode == 0:
    for line in untracked_proc.stdout.splitlines():
      if line.strip():
        paths.add(line.strip().replace("\\", "/"))
  return sorted(paths)


def _discover_changed_test_files(
  base_ref: str, all_test_files: list[str]
) -> list[str]:
  """Maps Python files changed vs *base_ref* to matching unit test modules."""
  all_norm = {p.replace(os.sep, "/"): p for p in all_test_files}
  by_dir: dict[str, list[str]] = {}
  for norm, orig in all_norm.items():
    by_dir.setdefault(Path(norm).parent.as_posix(), []).append(orig)

  selected: set[str] = set()
  for rel in _git_changed_paths(base_ref):
    if not rel.endswith(".py") or rel.startswith("sapphire/parser/gen/"):
      continue
    if rel in all_norm:
      selected.add(all_norm[rel])
      continue
    p = Path(rel)
    sibling = (p.parent / f"{p.stem}_test.py").as_posix()
    if sibling in all_norm:
      selected.add(all_norm[sibling])
      continue
    # Mixins and shared helpers without an exact `<stem>_test.py` fall back to
    # tests in the same package directory (skipping heavy repo-wide sweeps).
    dir_tests = by_dir.get(p.parent.as_posix(), [])
    filtered = [
      t for t in dir_tests if t.replace(os.sep, "/") not in _DIFF_FALLBACK_EXCLUDE
    ]
    selected.update(filtered or dir_tests)
  return sorted(selected)


def _order_test_files(files: list[str]) -> list[str]:
  """Orders test files with known heavy modules first for better core packing."""
  fallback_rank = len(_HEAVY_RANK)
  return sorted(
    files,
    key=lambda path: (
      _HEAVY_RANK.get(path.replace(os.sep, "/"), fallback_rank),
      path,
    ),
  )


def _run_test_file(
  rel_path: str, cov_data_file: str | None = None
) -> tuple[str, int, str, float]:
  t0 = time.monotonic()
  env = os.environ.copy()
  env["PYTHONPATH"] = _REPO_ROOT + (
    os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
  )
  if cov_data_file is not None:
    env["COVERAGE_FILE"] = cov_data_file
    cmd = [
      sys.executable,
      "-m",
      "coverage",
      "run",
      "--parallel-mode",
      "-m",
      "unittest",
      rel_path,
    ]
  else:
    cmd = [sys.executable, "-m", "unittest", rel_path]
  proc = subprocess.run(
    cmd,
    cwd=_REPO_ROOT,
    env=env,
    capture_output=True,
    text=True,
  )
  elapsed = time.monotonic() - t0
  output = (proc.stdout + proc.stderr).strip()
  return rel_path, proc.returncode, output, elapsed


def _finalize_coverage(
  cov_dir: str,
  fail_under: float = 0.0,
  generate_html: bool = False,
) -> int:
  """Combines parallel coverage shards and emits the summary report."""
  root_cov = Path(_REPO_ROOT) / ".coverage"
  if root_cov.exists():
    root_cov.unlink()

  combine = subprocess.run(
    [sys.executable, "-m", "coverage", "combine", cov_dir],
    cwd=_REPO_ROOT,
  )
  if combine.returncode != 0:
    return combine.returncode

  report_cmd = [sys.executable, "-m", "coverage", "report", "-m"]
  if fail_under > 0:
    report_cmd.append(f"--fail-under={fail_under:g}")
  report = subprocess.run(report_cmd, cwd=_REPO_ROOT)
  if report.returncode != 0:
    return report.returncode

  if generate_html:
    html_proc = subprocess.run(
      [sys.executable, "-m", "coverage", "html"],
      cwd=_REPO_ROOT,
    )
    if html_proc.returncode != 0:
      return html_proc.returncode

  return 0


def _select_test_files(args: argparse.Namespace) -> list[str] | None:
  """Resolves the ordered list of test modules for CLI arguments.

  Returns ``None`` when ``--changed-from`` matches zero test modules.
  """
  if args.targets:
    discovered = _resolve_target_files(args.targets)
  elif args.changed_from:
    all_files = _discover_test_files()
    discovered = _discover_changed_test_files(args.changed_from, all_files)
    if not discovered:
      print(
        f"No matching Python test modules for diff vs '{args.changed_from}'."
      )
      return None
    print(
      f"Selected {len(discovered)} test module(s) for diff vs "
      f"'{args.changed_from}': {', '.join(discovered)}",
      flush=True,
    )
  else:
    discovered = _discover_test_files()
  return _order_test_files(discovered)


def main(argv: list[str] | None = None) -> int:
  parser = argparse.ArgumentParser(
    description="Run Sapphire Python unit test modules in parallel."
  )
  parser.add_argument(
    "targets",
    nargs="*",
    help="Optional test file(s) or directories to run instead of full discovery.",
  )
  parser.add_argument(
    "-j",
    "--jobs",
    type=int,
    default=max(1, min(os.cpu_count() or 2, 8)),
    help="Maximum number of parallel worker processes.",
  )
  parser.add_argument(
    "--coverage",
    action="store_true",
    help="Collect combined statement + branch coverage across worker processes.",
  )
  parser.add_argument(
    "--fail-under",
    type=float,
    default=0.0,
    help="Fail if combined coverage percentage is below this threshold.",
  )
  parser.add_argument(
    "--html",
    action="store_true",
    help="Generate HTML coverage report in htmlcov/ (requires --coverage).",
  )
  parser.add_argument(
    "--changed-from",
    default=None,
    help=(
      "Run only test modules corresponding to Python files changed relative "
      "to this git ref (e.g. origin/main)."
    ),
  )
  args = parser.parse_args(argv)

  try:
    test_files = _select_test_files(args)
  except (FileNotFoundError, RuntimeError) as exc:
    print(f"ERROR: {exc}", file=sys.stderr)
    return 2
  if test_files is None:
    return 0
  t_start = time.monotonic()
  failures: list[tuple[str, str]] = []
  passed_modules = 0

  cov_tmp: tempfile.TemporaryDirectory[str] | None = None
  cov_data_file: str | None = None
  if args.coverage:
    cov_tmp = tempfile.TemporaryDirectory(prefix="sapphire_cov_")
    cov_data_file = str(Path(cov_tmp.name) / ".coverage")

  workers = (os.cpu_count() or 1) if args.jobs <= 0 else args.jobs

  try:
    with ProcessPoolExecutor(max_workers=workers) as pool:
      futures = {
        pool.submit(_run_test_file, tf, cov_data_file): tf for tf in test_files
      }
      for fut in as_completed(futures):
        rel_path, rc, output, elapsed = fut.result()
        if rc == 0:
          passed_modules += 1
          print(f"[ PASS ] {rel_path} ({elapsed:.2f}s)", flush=True)
        else:
          failures.append((rel_path, output))
          print(f"[ FAIL ] {rel_path} ({elapsed:.2f}s)", flush=True)

    total_elapsed = time.monotonic() - t_start
    if failures:
      print("\n" + "=" * 70)
      for rel_path, output in sorted(failures):
        print(f"\n--- FAILURE: {rel_path} ---\n{output}")
      print("=" * 70)
      print(
        f"\nParallel test result: {passed_modules} passed, {len(failures)} "
        f"failed ({len(test_files)} modules in {total_elapsed:.2f}s)"
      )
      return 1

    print(
      f"\nParallel test result: {passed_modules} passed, 0 failed"
      f" ({len(test_files)} modules in {total_elapsed:.2f}s)"
    )

    if args.coverage and cov_tmp is not None:
      return _finalize_coverage(
        cov_tmp.name,
        fail_under=args.fail_under,
        generate_html=args.html,
      )
    return 0
  finally:
    if cov_tmp is not None:
      cov_tmp.cleanup()


if __name__ == "__main__":
  sys.exit(main())
