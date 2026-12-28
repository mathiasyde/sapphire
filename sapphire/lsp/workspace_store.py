"""Centralized document cache and invalidation store for the Sapphire LSP."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any, override
from urllib.parse import unquote

from pygls.uris import from_fs_path, to_fs_path

from sapphire.parser.ast import ProgramNode
from sapphire.semantics.module_resolver import find_sapphire_lib_dir

_IGNORED_WORKSPACE_DIRS: frozenset[str] = frozenset(
  {
    ".git",
    ".hg",
    ".jj",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "target",
    "venv",
  }
)


def iter_workspace_sp_paths(
  roots: Iterable[Path], *, max_files: int = 2000, max_dirs: int = 5000
) -> list[Path]:
  """Discovers `.sp` files under *roots*, pruning build/VCS and stdlib dirs."""
  lib_dir = find_sapphire_lib_dir()
  lib_root = Path(lib_dir).resolve() if lib_dir else None

  discovered: list[Path] = []
  seen_dirs: set[Path] = set()
  seen_files: set[Path] = set()

  for root in roots:
    resolved_root = root.resolve()
    # Never crawl an entire filesystem root (e.g. `/` or `C:\`).
    if not resolved_root.is_dir() or resolved_root == resolved_root.parent:
      continue
    stack: list[Path] = [resolved_root]
    while stack and len(discovered) < max_files and len(seen_dirs) < max_dirs:
      current = stack.pop()
      if current in seen_dirs:
        continue
      if lib_root is not None and current.is_relative_to(lib_root):
        continue
      seen_dirs.add(current)
      try:
        entries = sorted(current.iterdir(), key=lambda p: p.name)
      except OSError:
        continue
      subdirs: list[Path] = []
      for entry in entries:
        if entry.is_symlink():
          continue
        if entry.is_dir():
          name = entry.name
          if name in _IGNORED_WORKSPACE_DIRS or name.startswith("bazel-"):
            continue
          subdirs.append(entry)
        elif entry.suffix == ".sp" and entry.is_file():
          resolved_file = entry.resolve()
          if resolved_file not in seen_files:
            seen_files.add(resolved_file)
            discovered.append(resolved_file)
            if len(discovered) >= max_files:
              break
      # Push reversed so sorted traversal pops alphabetically.
      stack.extend(reversed(subdirs))

  return discovered


def normalize_uri(uri: str) -> str:
  """Normalizes file:// URIs so percent-encoded and unquoted forms match."""
  if not isinstance(uri, str) or not uri:
    return uri
  if uri.startswith("file://"):
    fs_path = to_fs_path(uri)
    if fs_path:
      # Normalize Windows drive letters (e.g. c:\ -> C:\) and path separators.
      if len(fs_path) >= 2 and fs_path[1] == ":" and fs_path[0].isalpha():
        fs_path = fs_path[0].upper() + fs_path[1:]
      canonical = from_fs_path(fs_path)
      if canonical:
        return canonical
    return unquote(uri)
  return uri


class NormalizedUriDict[V](dict[str, V]):
  """Dictionary keyed by canonicalized document URIs."""

  @override
  def __getitem__(self, key: str) -> V:
    return super().__getitem__(normalize_uri(key))

  @override
  def __setitem__(self, key: str, value: V) -> None:
    super().__setitem__(normalize_uri(key), value)

  @override
  def __delitem__(self, key: str) -> None:
    super().__delitem__(normalize_uri(key))

  @override
  def __contains__(self, key: object) -> bool:
    if isinstance(key, str):
      return super().__contains__(normalize_uri(key))
    return False

  @override
  def get(self, key: str, default: Any = None) -> Any:
    return super().get(normalize_uri(key), default)

  @override
  def pop(self, key: str, *args: Any) -> Any:
    return super().pop(normalize_uri(key), *args)

  @override
  def setdefault(self, key: str, default: Any = None) -> Any:
    return super().setdefault(normalize_uri(key), default)

  @override
  def update(self, other: Any = (), /, **kwargs: V) -> None:
    if hasattr(other, "keys"):
      for k in other:
        self[k] = other[k]
    else:
      for k, v in other:
        self[k] = v
    for k, v in kwargs.items():
      self[k] = v


class WorkspaceStore:
  """Owns per-URI AST, type, symbol, token, and mtime caches for the LSP."""

  def __init__(self, workspace_getter: Callable[[], Any]) -> None:
    self._get_workspace = workspace_getter
    self.tokens_cache: dict[str, list[int]] = NormalizedUriDict()
    self.ast_cache: dict[str, ProgramNode] = NormalizedUriDict()
    self.node_types_cache: dict[str, dict[Any, Any]] = NormalizedUriDict()
    self.symbol_table_cache: dict[str, Any] = NormalizedUriDict()
    self.mtime_cache: dict[str, tuple[int, int]] = NormalizedUriDict()
    self.syntax_error_uris: set[str] = set()
    # Reverse-import graph used to scope open-dependent revalidation on edits
    # instead of re-checking every unrelated open tab in the workspace.
    self.imports_by_uri: dict[str, set[str]] = NormalizedUriDict()
    self.dependents_by_uri: dict[str, set[str]] = NormalizedUriDict()
    self.unresolved_import_uris: set[str] = set()

  def is_open(self, uri: str) -> bool:
    """Returns True when *uri* is currently open in the editor workspace."""
    workspace = self._get_workspace()
    if workspace is None:
      return False
    open_docs = getattr(workspace, "text_documents", None)
    if not isinstance(open_docs, dict):
      return False
    if uri in open_docs:
      return True
    target = normalize_uri(uri)
    return any(
      normalize_uri(doc_key) == target
      or normalize_uri(getattr(doc, "uri", "")) == target
      for doc_key, doc in open_docs.items()
    )

  def invalidate_mtime(self, uri: str) -> None:
    """Clears the on-disk stat cache entry for *uri*."""
    self.mtime_cache.pop(uri, None)

  def set_syntax_errors(self, uri: str, *, has_syntax_errors: bool) -> None:
    """Records whether *uri*'s latest parsed buffer has active syntax errors."""
    norm = normalize_uri(uri)
    if has_syntax_errors:
      self.syntax_error_uris.add(norm)
    else:
      self.syntax_error_uris.discard(norm)

  def has_syntax_errors(self, uri: str) -> bool:
    """Returns True when *uri* currently has active syntax errors."""
    return normalize_uri(uri) in self.syntax_error_uris

  def update_dependencies(
    self,
    uri: str,
    imported_uris: Iterable[str],
    *,
    has_unresolved: bool = False,
  ) -> None:
    """Updates outgoing/incoming import edges for *uri*."""
    src = normalize_uri(uri)
    new_deps = {
      normalize_uri(dep) for dep in imported_uris if dep and dep != uri
    }
    new_deps.discard(src)
    old_deps = self.imports_by_uri.get(src, set())
    for removed in old_deps - new_deps:
      dependents = self.dependents_by_uri.get(removed)
      if dependents is not None:
        dependents.discard(src)
        if not dependents:
          self.dependents_by_uri.pop(removed, None)
    for added in new_deps - old_deps:
      self.dependents_by_uri.setdefault(added, set()).add(src)
    self.imports_by_uri[src] = new_deps
    if has_unresolved:
      self.unresolved_import_uris.add(src)
    else:
      self.unresolved_import_uris.discard(src)

  def has_indexed_dependencies(self, uri: str) -> bool:
    """Returns True when *uri* has recorded import metadata."""
    return uri in self.imports_by_uri

  def has_unresolved_imports(self, uri: str) -> bool:
    """Returns True when *uri* had at least one unresolved import."""
    return normalize_uri(uri) in self.unresolved_import_uris

  def get_transitive_dependents(self, changed_uris: Iterable[str]) -> set[str]:
    """Returns normalized URIs that directly or transitively import any seed."""
    seeds = {normalize_uri(u) for u in changed_uris if u}
    visited: set[str] = set()
    stack = list(seeds)
    while stack:
      cur = stack.pop()
      for dep in self.dependents_by_uri.get(cur, ()):
        if dep not in visited and dep not in seeds:
          visited.add(dep)
          stack.append(dep)
    return visited

  def evict(self, uri: str) -> None:
    """Removes all cached metadata for *uri* (e.g. on `did_close`)."""
    norm = normalize_uri(uri)
    old_deps = self.imports_by_uri.pop(norm, set())
    for dep in old_deps:
      dependents = self.dependents_by_uri.get(dep)
      if dependents is not None:
        dependents.discard(norm)
        if not dependents:
          self.dependents_by_uri.pop(dep, None)
    self.unresolved_import_uris.discard(norm)
    self.tokens_cache.pop(uri, None)
    self.ast_cache.pop(uri, None)
    self.node_types_cache.pop(uri, None)
    self.symbol_table_cache.pop(uri, None)
    self.mtime_cache.pop(uri, None)
    self.syntax_error_uris.discard(norm)

  def invalidate_watched_files(self, uris: Iterable[str]) -> None:
    """Invalidates on-disk dependency caches without clobbering open buffers."""
    for uri in uris:
      if not uri:
        continue
      self.mtime_cache.pop(uri, None)
      if not self.is_open(uri):
        self.evict(uri)

  def update_tokens(
    self,
    uri: str,
    encoded: list[int],
    *,
    has_syntax_errors: bool,
  ) -> None:
    """Updates semantic tokens while preserving valid tokens across syntax
    errors during typing.
    """
    if not has_syntax_errors or uri not in self.tokens_cache:
      self.tokens_cache[uri] = encoded

  def update_analysis(
    self,
    uri: str,
    ast: ProgramNode,
    node_types: dict[Any, Any],
    symbol_table: Any,
    *,
    mtime_key: tuple[int, int] | None = None,
  ) -> None:
    """Stores parsed AST, inferred node types, and symbol table for *uri*."""
    self.ast_cache[uri] = ast
    self.node_types_cache[uri] = node_types
    self.symbol_table_cache[uri] = symbol_table
    if mtime_key is not None:
      self.mtime_cache[uri] = mtime_key
