# SPDX-License-Identifier: BSD-3-Clause
"""ZIP export and safe ZIP import for PyMOL+ projects."""

from __future__ import annotations

import dataclasses
import json
import os
import pathlib
import posixpath
import shutil
import stat
import tempfile
import uuid
import zipfile
from collections.abc import Iterable

from pymol3._projects import locks
from pymol3._projects import manifest
from pymol3._projects import naming

_ALLOWED_SUBDIRS = (manifest.ASSETS_DIR_NAME, manifest.SESSIONS_DIR_NAME)
"""Project subdirectories exported into and imported from project ZIPs."""


class ArchiveError(RuntimeError):
  """Raised when exporting or importing a project ZIP fails or is unsafe."""


def export_project_zip(
    project_dir: pathlib.Path,
    destination_zip: pathlib.Path,
) -> pathlib.Path:
  """Exports ``project_dir`` as a ZIP archive containing assets and sessions.

  Lock files under ``.locks/`` and hidden temporary files are excluded.

  Args:
    project_dir: Source project directory on disk.
    destination_zip: Destination ``.zip`` file path.

  Returns:
    Path to the written ZIP archive.

  Raises:
    ArchiveError: The project folder is missing or writing the ZIP fails.
  """
  if not project_dir.is_dir():
    raise ArchiveError(f"project folder does not exist: {project_dir}")
  destination_zip.parent.mkdir(parents=True, exist_ok=True)
  tmp_descriptor, tmp_temp_name = tempfile.mkstemp(
      dir=str(destination_zip.parent),
      prefix=f".{destination_zip.stem}.",
      suffix=".tmp",
  )
  os.close(tmp_descriptor)
  tmp_temp_path = pathlib.Path(tmp_temp_name)
  try:
    with zipfile.ZipFile(
        tmp_temp_path,
        "w",
        compression=zipfile.ZIP_DEFLATED,
    ) as tmp_archive:
      tmp_manifest_file = project_dir / manifest.MANIFEST_FILENAME
      if tmp_manifest_file.is_file():
        tmp_archive.write(tmp_manifest_file, arcname=manifest.MANIFEST_FILENAME)
      for tmp_subdir in _ALLOWED_SUBDIRS:
        tmp_root = project_dir / tmp_subdir
        if not tmp_root.is_dir():
          continue
        for tmp_path in sorted(tmp_root.rglob("*")):
          if not tmp_path.is_file():
            continue
          tmp_relative = tmp_path.relative_to(project_dir)
          if any(
              tmp_part == locks.LOCKS_DIR_NAME or tmp_part.startswith(".")
              for tmp_part in tmp_relative.parts
          ):
            continue
          tmp_archive.write(tmp_path, arcname=tmp_relative.as_posix())
    os.replace(str(tmp_temp_path), str(destination_zip))
  except Exception as exception:
    tmp_temp_path.unlink(missing_ok=True)
    if isinstance(exception, ArchiveError):
      raise
    raise ArchiveError(
        f"failed to export project ZIP: {exception}"
    ) from exception
  return destination_zip


def _validate_zip_member(member: zipfile.ZipInfo) -> tuple[str, ...]:
  """Validates one ZIP entry against traversal, absolute paths, and symlinks.

  Args:
    member: ZIP entry metadata.

  Returns:
    Normalized relative path segments.

  Raises:
    ArchiveError: The member path is unsafe or represents a symbolic link.
  """
  tmp_mode = (member.external_attr >> 16) & 0o170000
  if stat.S_ISLNK(tmp_mode):
    raise ArchiveError(
        f"symbolic links are not allowed in project ZIPs: {member.filename}"
    )
  tmp_raw = member.filename.replace("\\", "/")
  if not tmp_raw or tmp_raw.startswith("/"):
    raise ArchiveError(f"unsafe absolute path in ZIP: {member.filename}")
  if len(tmp_raw) >= 2 and tmp_raw[1] == ":":
    raise ArchiveError(f"unsafe drive path in ZIP: {member.filename}")
  tmp_normalized = posixpath.normpath(tmp_raw)
  tmp_parts = tuple(
      tmp_part
      for tmp_part in tmp_normalized.split("/")
      if tmp_part not in ("", ".")
  )
  if any(tmp_part == ".." for tmp_part in tmp_parts):
    raise ArchiveError(f"unsafe path traversal in ZIP: {member.filename}")
  return tmp_parts


def _is_ignored_os_metadata(parts: tuple[str, ...]) -> bool:
  """Tells whether a validated ZIP path is macOS Finder metadata noise.

  Args:
    parts: Normalized relative path segments from ``_validate_zip_member``.

  Returns:
    True for empty paths, ``__MACOSX`` forks, ``.DS_Store``, or ``._*`` files.
  """
  if not parts:
    return True
  if parts[0] == "__MACOSX":
    return True
  return any(
      tmp_part == ".DS_Store" or tmp_part.startswith("._")
      for tmp_part in parts
  )


def _detect_wrapper_prefix(
    entries: list[tuple[zipfile.ZipInfo, tuple[str, ...]]],
) -> str | None:
  """Detects an optional single top-level wrapper folder inside a project ZIP.

  Args:
    entries: Validated ``(ZipInfo, parts)`` pairs.

  Returns:
    Wrapper folder name when all entries share one wrapper root, else None.
  """
  tmp_non_empty = [tmp_parts for _, tmp_parts in entries if tmp_parts]
  if not tmp_non_empty:
    return None
  tmp_roots = {tmp_parts[0] for tmp_parts in tmp_non_empty}
  if len(tmp_roots) != 1:
    return None
  tmp_root = next(iter(tmp_roots))
  if tmp_root in (*_ALLOWED_SUBDIRS, manifest.MANIFEST_FILENAME):
    return None
  if all(
      len(tmp_parts) >= 2
      for tmp_parts in tmp_non_empty
      if tmp_parts != (tmp_root,)
  ):
    return tmp_root
  return None


def _is_permitted_project_path(parts: tuple[str, ...]) -> bool:
  """Tells whether parts belong to project metadata, assets, or sessions.

  Args:
    parts: Normalized relative path segments inside the project.

  Returns:
    True when permitted inside an imported project folder.
  """
  if not parts:
    return False
  if parts == (manifest.MANIFEST_FILENAME,):
    return True
  if parts[0] in _ALLOWED_SUBDIRS and len(parts) >= 2:
    return not any(tmp_part.startswith(".") for tmp_part in parts)
  return False


def _read_title_from_manifest(manifest_path: pathlib.Path) -> str | None:
  """Reads the project title from an extracted ``project.json``, if valid.

  Args:
    manifest_path: Path to extracted ``project.json``.

  Returns:
    Title string or None when missing or unreadable.
  """
  if not manifest_path.is_file():
    return None
  try:
    tmp_data = json.loads(manifest_path.read_text(encoding="utf-8"))
  except (OSError, ValueError):
    return None
  if isinstance(tmp_data, dict):
    tmp_title = tmp_data.get("title")
    if isinstance(tmp_title, str) and tmp_title.strip():
      return tmp_title.strip()
  return None


def import_project_zip(
    source_zip: pathlib.Path,
    library_root: pathlib.Path,
    existing_folder_names: Iterable[str],
) -> manifest.ProjectRecord:
  """Imports a project ZIP into ``library_root`` under a unique project name.

  Args:
    source_zip: Path to the ``.zip`` archive to import.
    library_root: Target library root directory.
    existing_folder_names: Folder/project names already present in the library.

  Returns:
    Imported ``ProjectRecord`` with a fresh ``project_id`` and unique folder.

  Raises:
    ArchiveError: The ZIP is invalid, unsafe, or contains no project content.
  """
  if not source_zip.is_file():
    raise ArchiveError(f"archive does not exist: {source_zip}")
  library_root.mkdir(parents=True, exist_ok=True)
  tmp_staging = pathlib.Path(
      tempfile.mkdtemp(dir=str(library_root), prefix=".import-")
  )
  try:
    with zipfile.ZipFile(source_zip, "r") as tmp_archive:
      tmp_validated = [
          (tmp_entry, _validate_zip_member(tmp_entry))
          for tmp_entry in tmp_archive.infolist()
      ]
      tmp_filtered = [
          (tmp_entry, tmp_parts)
          for tmp_entry, tmp_parts in tmp_validated
          if not _is_ignored_os_metadata(tmp_parts)
      ]
      tmp_wrapper = _detect_wrapper_prefix(tmp_filtered)
      tmp_extracted_count = 0
      for tmp_entry, tmp_parts in tmp_filtered:
        if tmp_entry.is_dir():
          continue
        tmp_relative_parts = (
            tmp_parts[1:] if tmp_wrapper is not None else tmp_parts
        )
        if not _is_permitted_project_path(tmp_relative_parts):
          continue
        tmp_target = tmp_staging.joinpath(*tmp_relative_parts)
        tmp_target.parent.mkdir(parents=True, exist_ok=True)
        with (
            tmp_archive.open(tmp_entry, "r") as tmp_source,
            open(tmp_target, "wb") as tmp_destination,
        ):
          shutil.copyfileobj(tmp_source, tmp_destination)
        tmp_extracted_count += 1
  except zipfile.BadZipFile as exception:
    shutil.rmtree(tmp_staging, ignore_errors=True)
    raise ArchiveError(f"invalid ZIP archive: {source_zip}") from exception
  except Exception:
    shutil.rmtree(tmp_staging, ignore_errors=True)
    raise

  if tmp_extracted_count == 0:
    shutil.rmtree(tmp_staging, ignore_errors=True)
    raise ArchiveError(
        "ZIP archive contains no project manifest, assets, or sessions"
    )

  tmp_raw_title = (
      _read_title_from_manifest(tmp_staging / manifest.MANIFEST_FILENAME)
      or tmp_wrapper
      or source_zip.stem
  )
  tmp_safe_title = naming.sanitize_name(
      tmp_raw_title, fallback="Imported project"
  )
  tmp_existing = list(existing_folder_names)
  tmp_unique_title = naming.unique_name(tmp_safe_title, tmp_existing)
  tmp_folder_name = naming.sanitize_name(
      tmp_unique_title, fallback="Imported project"
  )
  tmp_destination_dir = library_root / tmp_folder_name
  if tmp_destination_dir.exists():
    tmp_folder_name = naming.unique_name(tmp_folder_name, tmp_existing)
    tmp_destination_dir = library_root / tmp_folder_name

  try:
    os.replace(str(tmp_staging), str(tmp_destination_dir))
    tmp_record = manifest.read_project_manifest(tmp_destination_dir)
    tmp_updated = dataclasses.replace(
        tmp_record,
        project_id=uuid.uuid4().hex,
        title=tmp_unique_title,
        folder=tmp_folder_name,
        modified=manifest.utc_now_iso(),
    )
    return manifest.write_project_manifest(tmp_destination_dir, tmp_updated)
  except Exception as exception:
    shutil.rmtree(tmp_staging, ignore_errors=True)
    raise ArchiveError(
        f"failed to finalize imported project: {exception}"
    ) from exception
