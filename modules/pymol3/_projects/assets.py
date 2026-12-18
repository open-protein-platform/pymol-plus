# SPDX-License-Identifier: BSD-3-Clause
"""Asset classification, deduplicating copies, and plugin download isolation."""

from __future__ import annotations

import functools
import hashlib
import importlib
import pathlib
import shutil
from collections.abc import Callable

from pymol3._projects import naming

LARGE_FILE_THRESHOLD_BYTES = 200 * 1024 * 1024
"""Size threshold (200 MB) above which copying an asset asks confirmation."""

_SCRIPT_EXTENSIONS = frozenset(
    {".pml", ".p1m", ".pim", ".py", ".pym", ".pyc", ".pyo"}
)
"""Script suffixes executed in place rather than copied into assets/."""

_ORIGINAL_FETCHSCRIPT = None
"""Saved unhooked ``pymol.plugins.repository.fetchscript`` function."""


def classify_import_path(path: str) -> str:
  """Classifies an incoming path or URL for the PyMOL+ import pipeline.

  Args:
    path: Local filesystem path or URL passed to ``load_dialog``.

  Returns:
    One of ``"url"``, ``"session"``, ``"script"``, or ``"asset"``.
  """
  if "://" in path:
    return "url"
  tmp_importing = importlib.import_module("pymol.importing")
  _, _, tmp_format, _ = tmp_importing.filename_to_format(path)
  if tmp_format in ("pse", "psw"):
    return "session"
  tmp_suffix = pathlib.Path(path).suffix.lower()
  if tmp_format in ("pml", "py", "pym") or tmp_suffix in _SCRIPT_EXTENSIONS:
    return "script"
  return "asset"


def is_large_file(
    path: pathlib.Path,
    threshold: int | None = None,
) -> tuple[bool, int]:
  """Checks whether ``path`` exceeds ``threshold`` bytes.

  Args:
    path: Local file path to measure.
    threshold: Size threshold in bytes; defaults to
      ``LARGE_FILE_THRESHOLD_BYTES``.

  Returns:
    Tuple ``(exceeds_threshold, size_in_bytes)``.
  """
  tmp_limit = LARGE_FILE_THRESHOLD_BYTES if threshold is None else threshold
  try:
    tmp_size = path.stat().st_size if path.is_file() else 0
  except OSError:
    tmp_size = 0
  return tmp_size > tmp_limit, tmp_size


def _sha256_file(path: pathlib.Path) -> str:
  """Computes the SHA-256 hex digest of ``path`` in chunks.

  Args:
    path: Existing file path.

  Returns:
    Hexadecimal SHA-256 digest string.
  """
  tmp_digest = hashlib.sha256()
  with open(path, "rb") as tmp_handle:
    while True:
      tmp_chunk = tmp_handle.read(65536)
      if not tmp_chunk:
        break
      tmp_digest.update(tmp_chunk)
  return tmp_digest.hexdigest()


def _split_stem_and_suffix(path: pathlib.Path) -> tuple[str, str]:
  """Splits ``path.name`` into stem and suffix, keeping ``.gz``/``.bz2``.

  Args:
    path: Source file path.

  Returns:
    Tuple ``(stem, suffix)`` where ``suffix`` includes leading dot(s).
  """
  tmp_suffixes = path.suffixes
  if len(tmp_suffixes) >= 2 and tmp_suffixes[-1].lower() in (".gz", ".bz2"):
    tmp_compound = "".join(tmp_suffixes[-2:])
    return path.name[: -len(tmp_compound)], tmp_compound
  return path.stem, path.suffix


def copy_asset_into_project(
    source: pathlib.Path,
    assets_dir: pathlib.Path,
) -> pathlib.Path:
  """Copies ``source`` into ``assets_dir``, reusing identical files.

  Args:
    source: Source file or trajectory directory on disk.
    assets_dir: Active project's ``assets/`` directory.

  Returns:
    Path to the copied (or reused) asset inside ``assets_dir``.

  Raises:
    FileNotFoundError: ``source`` does not exist.
  """
  if not source.exists():
    raise FileNotFoundError(f"asset does not exist: {source}")
  assets_dir.mkdir(parents=True, exist_ok=True)
  try:
    tmp_resolved_source = source.resolve()
    tmp_resolved_assets = assets_dir.resolve()
    if tmp_resolved_source.is_relative_to(tmp_resolved_assets):
      return source
  except OSError:
    pass

  tmp_existing = [tmp_entry.name for tmp_entry in assets_dir.iterdir()]
  if source.is_dir():
    tmp_dest_name = naming.unique_filename(
        source.stem, source.suffix, tmp_existing
    )
    tmp_destination = assets_dir / tmp_dest_name
    shutil.copytree(str(source), str(tmp_destination))
    return tmp_destination

  tmp_stem, tmp_suffix = _split_stem_and_suffix(source)
  tmp_direct_name = f"{naming.sanitize_name(tmp_stem)}{tmp_suffix}"
  tmp_direct_path = assets_dir / tmp_direct_name
  if tmp_direct_path.is_file():
    try:
      if (
          tmp_direct_path.stat().st_size == source.stat().st_size
          and _sha256_file(tmp_direct_path) == _sha256_file(source)
      ):
        return tmp_direct_path
    except OSError:
      pass

  tmp_target_name = naming.unique_filename(tmp_stem, tmp_suffix, tmp_existing)
  tmp_destination = assets_dir / tmp_target_name
  shutil.copy2(str(source), str(tmp_destination))
  return tmp_destination


def install_fetchscript_hook(
    downloads_dir_provider: Callable[[], pathlib.Path],
) -> None:
  """Wraps ``pymol.plugins.repository.fetchscript`` to avoid project assets.

  When ``dest`` is omitted, downloads go into the directory returned by
  ``downloads_dir_provider()`` instead of PyMOL's ``fetch_path``.

  Args:
    downloads_dir_provider: Callable returning the plugin downloads directory.
  """
  global _ORIGINAL_FETCHSCRIPT
  tmp_repository = importlib.import_module("pymol.plugins.repository")
  if _ORIGINAL_FETCHSCRIPT is None:
    _ORIGINAL_FETCHSCRIPT = tmp_repository.fetchscript
  if getattr(tmp_repository.fetchscript, "_pymol3_projects_hook", False):
    return
  tmp_original = _ORIGINAL_FETCHSCRIPT

  @functools.wraps(tmp_original)
  def _wrapped_fetchscript(
      title: str,
      dest: str | None = None,
      run: int = 1,
      quiet: int = 1,
  ):
    """Redirects default ``dest`` away from the open project's ``assets/``.

    Args:
      title: Wiki page title or script URL.
      dest: Destination folder, or None to use PyMOL+'s plugin downloads dir.
      run: Whether to execute the script after downloading.
      quiet: Quiet output flag.

    Returns:
      Downloaded script path returned by the original ``fetchscript``.
    """
    tmp_target_dest = dest
    if tmp_target_dest is None:
      tmp_folder = downloads_dir_provider()
      tmp_folder.mkdir(parents=True, exist_ok=True)
      tmp_target_dest = str(tmp_folder)
    return tmp_original(title, dest=tmp_target_dest, run=run, quiet=quiet)

  _wrapped_fetchscript._pymol3_projects_hook = True
  tmp_repository.fetchscript = _wrapped_fetchscript


def uninstall_fetchscript_hook() -> None:
  """Restores the original ``pymol.plugins.repository.fetchscript``."""
  global _ORIGINAL_FETCHSCRIPT
  if _ORIGINAL_FETCHSCRIPT is None:
    return
  tmp_repository = importlib.import_module("pymol.plugins.repository")
  tmp_repository.fetchscript = _ORIGINAL_FETCHSCRIPT
  _ORIGINAL_FETCHSCRIPT = None
