# SPDX-License-Identifier: BSD-3-Clause
"""Atomic JSON manifest and library state persistence for PyMOL+ projects."""

from __future__ import annotations

import dataclasses
import datetime
import json
import os
import pathlib
import tempfile
import uuid
from collections.abc import Mapping

from pymol3._projects import naming

MANIFEST_FILENAME = "project.json"
"""Manifest filename inside each project folder."""

ASSETS_DIR_NAME = "assets"
"""Subdirectory inside each project holding imported structure/map files."""

SESSIONS_DIR_NAME = "sessions"
"""Subdirectory inside each project holding chat ``.pse`` session files."""

LIBRARY_STATE_FILENAME = ".library_state.json"
"""Hidden file in the library root remembering the last opened project/chat."""

MANIFEST_VERSION = 1
"""Schema version stored in ``project.json``."""


def utc_now_iso() -> str:
  """Returns the current UTC timestamp formatted in ISO-8601.

  Returns:
    ISO-8601 UTC timestamp string.
  """
  return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _mtime_iso(path: pathlib.Path) -> str:
  """Formats a filesystem path's modification time as ISO-8601 UTC.

  Args:
    path: Existing file or directory path.

  Returns:
    ISO-8601 UTC timestamp string.
  """
  try:
    tmp_stamp = path.stat().st_mtime
  except OSError:
    return utc_now_iso()
  return datetime.datetime.fromtimestamp(
      tmp_stamp, tz=datetime.timezone.utc
  ).isoformat()


def _is_safe_manifest_token(value: str) -> bool:
  """Tells whether ``value`` is a safe single filename component.

  Args:
    value: Candidate filename or lock identifier from ``project.json``.

  Returns:
    True when ``value`` cannot escape its parent folder.
  """
  if not value or value in (".", ".."):
    return False
  if any(tmp_sep in value for tmp_sep in ("/", "\\", ":", "\x00")):
    return False
  return (
      pathlib.PurePosixPath(value).name == value
      and pathlib.PureWindowsPath(value).name == value
  )


@dataclasses.dataclass(frozen=True)
class ChatRecord:
  """Metadata for one session ("chat") inside a project manifest.

  Attributes:
    chat_id: Unique stable identifier for the chat.
    title: Display title shown in the sidebar and window title.
    file: Session filename relative to the project's ``sessions/`` directory.
    created: ISO-8601 UTC creation timestamp.
    modified: ISO-8601 UTC last-modified timestamp.
    forked_from: Source ``chat_id`` when created via Fork, or None.
  """

  chat_id: str
  title: str
  file: str
  created: str
  modified: str
  forked_from: str | None = None

  def to_dict(self) -> dict[str, object]:
    """Serializes this chat record into a JSON-compatible dictionary.

    Returns:
      Dictionary representation for ``project.json``.
    """
    return {
        "id": self.chat_id,
        "title": self.title,
        "file": self.file,
        "created": self.created,
        "modified": self.modified,
        "forked_from": self.forked_from,
    }

  @classmethod
  def from_dict(cls, payload: dict[str, object]) -> ChatRecord:
    """Constructs a ``ChatRecord`` from a decoded JSON dictionary.

    Args:
      payload: Decoded chat entry from ``project.json``.

    Returns:
      Parsed ``ChatRecord``.

    Raises:
      ValueError: Required keys are missing or invalid.
    """
    try:
      tmp_chat_id = str(payload["id"]).strip()
      tmp_title = str(payload["title"]).strip()
      tmp_file = str(payload["file"]).strip()
      tmp_created = str(payload.get("created") or utc_now_iso())
      tmp_modified = str(payload.get("modified") or tmp_created)
      tmp_forked = payload.get("forked_from")
      if not _is_safe_manifest_token(tmp_chat_id) or not tmp_title:
        raise ValueError("invalid chat manifest fields")
      if not _is_safe_manifest_token(tmp_file):
        raise ValueError("unsafe chat session filename")
      return cls(
          chat_id=tmp_chat_id,
          title=tmp_title,
          file=tmp_file,
          created=tmp_created,
          modified=tmp_modified,
          forked_from=str(tmp_forked) if tmp_forked else None,
      )
    except KeyError as exception:
      raise ValueError("missing chat manifest field") from exception


@dataclasses.dataclass(frozen=True)
class ProjectRecord:
  """Metadata for one project folder and its chats.

  Attributes:
    project_id: Unique stable identifier for the project.
    title: Display title of the project.
    folder: Project directory name inside the library root.
    created: ISO-8601 UTC creation timestamp.
    modified: ISO-8601 UTC last-modified timestamp.
    last_opened_chat_id: Last chat opened within this project, or None.
    chats: Chats in this project ordered newest ``modified`` first.
  """

  project_id: str
  title: str
  folder: str
  created: str
  modified: str
  last_opened_chat_id: str | None
  chats: list[ChatRecord]

  def to_dict(self) -> dict[str, object]:
    """Serializes this project record into a JSON-compatible dictionary.

    Returns:
      Dictionary representation for ``project.json``.
    """
    return {
        "version": MANIFEST_VERSION,
        "id": self.project_id,
        "title": self.title,
        "created": self.created,
        "modified": self.modified,
        "last_opened": self.last_opened_chat_id,
        "chats": [tmp_chat.to_dict() for tmp_chat in self.chats],
    }


def atomic_write_json(
    target_path: pathlib.Path,
    payload: Mapping[str, object],
    *,
    indent: int | None = 2,
) -> None:
  """Writes JSON atomically to ``target_path`` via a sibling temp file.

  Args:
    target_path: Destination JSON file path.
    payload: JSON-serializable mapping.
    indent: Indentation width, or None for compact single-line JSON.
  """
  target_path.parent.mkdir(parents=True, exist_ok=True)
  tmp_descriptor, tmp_temp_name = tempfile.mkstemp(
      dir=str(target_path.parent),
      prefix=f".{target_path.stem}.",
      suffix=".tmp",
  )
  tmp_temp_path = pathlib.Path(tmp_temp_name)
  try:
    with os.fdopen(tmp_descriptor, "w", encoding="utf-8") as tmp_handle:
      json.dump(payload, tmp_handle, indent=indent)
      if indent is not None:
        tmp_handle.write("\n")
    os.replace(str(tmp_temp_path), str(target_path))
  except Exception:
    tmp_temp_path.unlink(missing_ok=True)
    raise


def _sort_chats(chats: list[ChatRecord]) -> list[ChatRecord]:
  """Sorts chats with the most recently modified first.

  Args:
    chats: List of chat records.

  Returns:
    Sorted list newest ``modified`` first.
  """
  return sorted(
      chats,
      key=lambda tmp_chat: (
          tmp_chat.modified,
          tmp_chat.created,
          tmp_chat.title,
      ),
      reverse=True,
  )


def _discover_untracked_sessions(
    project_dir: pathlib.Path,
    known_files: set[str],
    existing_titles: list[str],
) -> list[ChatRecord]:
  """Adopts ``sessions/*.pse`` files not yet listed in ``project.json``.

  Args:
    project_dir: Project folder on disk.
    known_files: Case-folded session filenames already recorded.
    existing_titles: Titles already recorded in the manifest.

  Returns:
    Newly synthesized ``ChatRecord`` entries for untracked ``.pse`` files.
  """
  tmp_sessions_dir = project_dir / SESSIONS_DIR_NAME
  if not tmp_sessions_dir.is_dir():
    return []
  tmp_adopted: list[ChatRecord] = []
  tmp_titles = list(existing_titles)
  for tmp_entry in sorted(tmp_sessions_dir.iterdir()):
    if not tmp_entry.is_file() or tmp_entry.suffix.lower() != ".pse":
      continue
    if tmp_entry.name.casefold() in known_files:
      continue
    tmp_title = naming.unique_name(
        naming.sanitize_name(tmp_entry.stem, fallback="Session"),
        tmp_titles,
    )
    tmp_titles.append(tmp_title)
    tmp_stamp = _mtime_iso(tmp_entry)
    tmp_adopted.append(
        ChatRecord(
            chat_id=uuid.uuid4().hex,
            title=tmp_title,
            file=tmp_entry.name,
            created=tmp_stamp,
            modified=tmp_stamp,
            forked_from=None,
        )
    )
    known_files.add(tmp_entry.name.casefold())
  return tmp_adopted


def read_project_manifest(project_dir: pathlib.Path) -> ProjectRecord:
  """Reads ``project.json`` from ``project_dir``, reconciling external files.

  When ``project.json`` is missing or corrupt, a valid ``ProjectRecord`` is
  synthesized from the directory name and any ``sessions/*.pse`` files.

  Args:
    project_dir: Project folder path.

  Returns:
    Parsed and sorted ``ProjectRecord``.
  """
  tmp_manifest_path = project_dir / MANIFEST_FILENAME
  tmp_now = utc_now_iso()
  tmp_project_id = uuid.uuid4().hex
  tmp_title = project_dir.name
  tmp_created = _mtime_iso(project_dir) if project_dir.exists() else tmp_now
  tmp_modified = tmp_created
  tmp_last_opened: str | None = None
  tmp_chats: list[ChatRecord] = []

  if tmp_manifest_path.is_file():
    try:
      tmp_raw = json.loads(tmp_manifest_path.read_text(encoding="utf-8"))
      if isinstance(tmp_raw, dict):
        tmp_project_id = str(tmp_raw.get("id") or tmp_project_id)
        tmp_title = str(tmp_raw.get("title") or tmp_title)
        tmp_created = str(tmp_raw.get("created") or tmp_created)
        tmp_modified = str(tmp_raw.get("modified") or tmp_created)
        tmp_raw_last = tmp_raw.get("last_opened")
        tmp_last_opened = str(tmp_raw_last) if tmp_raw_last else None
        for tmp_item in tmp_raw.get("chats") or ():
          if isinstance(tmp_item, dict):
            try:
              tmp_chats.append(ChatRecord.from_dict(tmp_item))
            except ValueError:
              continue
    except (OSError, ValueError):
      tmp_chats = []

  tmp_known_files = {tmp_chat.file.casefold() for tmp_chat in tmp_chats}
  tmp_titles = [tmp_chat.title for tmp_chat in tmp_chats]
  tmp_chats.extend(
      _discover_untracked_sessions(project_dir, tmp_known_files, tmp_titles)
  )
  tmp_sorted = _sort_chats(tmp_chats)
  return ProjectRecord(
      project_id=tmp_project_id,
      title=tmp_title,
      folder=project_dir.name,
      created=tmp_created,
      modified=tmp_modified,
      last_opened_chat_id=tmp_last_opened,
      chats=tmp_sorted,
  )


def write_project_manifest(
    project_dir: pathlib.Path,
    record: ProjectRecord,
) -> ProjectRecord:
  """Writes ``record`` atomically to ``<project_dir>/project.json``.

  Args:
    project_dir: Project folder path.
    record: Project metadata to write.

  Returns:
    Normalized ``ProjectRecord`` with chats sorted newest first.
  """
  (project_dir / ASSETS_DIR_NAME).mkdir(parents=True, exist_ok=True)
  (project_dir / SESSIONS_DIR_NAME).mkdir(parents=True, exist_ok=True)
  tmp_normalized = dataclasses.replace(
      record,
      folder=project_dir.name,
      chats=_sort_chats(list(record.chats)),
  )
  atomic_write_json(project_dir / MANIFEST_FILENAME, tmp_normalized.to_dict())
  return tmp_normalized


def read_library_state(
    library_root: pathlib.Path,
) -> tuple[str | None, str | None]:
  """Reads the last opened project and chat identifiers for ``library_root``.

  Args:
    library_root: Root directory of the project library.

  Returns:
    Tuple ``(last_project_id, last_chat_id)``, each None when unavailable.
  """
  tmp_state_path = library_root / LIBRARY_STATE_FILENAME
  if not tmp_state_path.is_file():
    return None, None
  try:
    tmp_payload = json.loads(tmp_state_path.read_text(encoding="utf-8"))
  except (OSError, ValueError):
    return None, None
  if not isinstance(tmp_payload, dict):
    return None, None
  tmp_project_id = tmp_payload.get("last_project_id")
  tmp_chat_id = tmp_payload.get("last_chat_id")
  return (
      str(tmp_project_id) if tmp_project_id else None,
      str(tmp_chat_id) if tmp_chat_id else None,
  )


def write_library_state(
    library_root: pathlib.Path,
    last_project_id: str | None,
    last_chat_id: str | None,
) -> None:
  """Persists the last opened project and chat identifiers atomically.

  Args:
    library_root: Root directory of the project library.
    last_project_id: Last opened project id, or None.
    last_chat_id: Last opened chat id, or None.
  """
  atomic_write_json(
      library_root / LIBRARY_STATE_FILENAME,
      {
          "last_project_id": last_project_id,
          "last_chat_id": last_chat_id,
      },
  )
