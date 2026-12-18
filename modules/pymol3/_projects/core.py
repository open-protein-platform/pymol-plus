# SPDX-License-Identifier: BSD-3-Clause
"""Qt-free project library core managing projects, chats, locks, and saves."""

from __future__ import annotations

import dataclasses
import importlib
import os
import pathlib
import shutil
import tempfile
import time
import uuid
from collections.abc import Callable
from collections.abc import Sequence

from pymol3._projects import archive
from pymol3._projects import locks
from pymol3._projects import manifest
from pymol3._projects import naming
from pymol3._projects import seam as platform_seam

UNSORTED_PROJECT_NAME = "Unsorted"
"""Default project name guaranteed to exist in every library."""

DEFAULT_CHAT_TITLE = "New chat"
"""Default title assigned to newly created empty chats."""

AUTOSAVE_INTERVAL_SECONDS = 300.0
"""Auto-save interval (five minutes) after the first unsaved change."""

LOCK_HEARTBEAT_INTERVAL_SECONDS = 30.0
"""Minimum interval in seconds between lock heartbeat writes."""

INTERNAL_SETTINGS = frozenset({440, 507, 521, 710})
"""PyMOL setting indices updated internally (session_file, fetch_path, etc.)."""

_PRESERVED_DISPLAY_SETTINGS = (
    "display_scale_factor",
    "use_shaders",
    "ati_bugs",
    "stereo_double_pump_mono",
    "max_threads",
)
"""Session-blacklisted display and hardware settings kept across switches."""

_TRACKED_REPRESENTATIONS = (
    "lines",
    "sticks",
    "spheres",
    "surface",
    "mesh",
    "dots",
    "ribbon",
    "cartoon",
    "labels",
    "nb_spheres",
)
"""PyMOL representation names checked for per-atom visual changes."""


def _rename_path_preserving_case(
    source_path: pathlib.Path,
    target_path: pathlib.Path,
) -> None:
  """Renames ``source_path`` to ``target_path``, handling case-only changes.

  On Windows and macOS case-insensitive filesystems, renaming ``overview`` to
  ``Overview`` requires a two-step rename through a sibling temporary path.

  Args:
    source_path: Existing file or directory path.
    target_path: Desired destination path in the same parent directory.
  """
  if source_path.name == target_path.name:
    return
  if source_path.name.casefold() == target_path.name.casefold():
    tmp_marker = source_path.with_name(
        f".case-rename-{uuid.uuid4().hex}-{target_path.name}"
    )
    os.replace(str(source_path), str(tmp_marker))
    os.replace(str(tmp_marker), str(target_path))
    return
  os.replace(str(source_path), str(target_path))


def _session_export_format(path: pathlib.Path) -> str:
  """Determines PyMOL save format for an exported session path.

  Args:
    path: Destination session file path.

  Returns:
    ``"psw"`` for PyMOL show files, else ``"pse"``.
  """
  if path.name.lower().endswith((".psw", ".pzw", ".psw.gz")):
    return "psw"
  return "pse"


class ProjectLibraryError(RuntimeError):
  """Raised when a project library operation is invalid or fails."""


class SaveFailedError(ProjectLibraryError):
  """Raised when saving the current PyMOL session fails."""


class ProjectLibrary:
  """Manages PyMOL+ projects, chat sessions, locks, and switching on disk.

  Attributes:
    root: Root folder of the project library.
    owner_id: Unique identifier of this window/process for chat locking.
  """

  def __init__(
      self,
      root: pathlib.Path,
      cmd_module: object | None = None,
      seam: platform_seam.PlatformSeam | None = None,
      owner_id: str | None = None,
      clock: Callable[[], float] | None = None,
  ) -> None:
    """Initializes a project library bound to ``root`` and ``cmd_module``.

    Args:
      root: Library root folder path.
      cmd_module: PyMOL ``cmd`` instance; imported lazily if omitted.
      seam: Optional ``PlatformSeam`` instance.
      owner_id: Unique owner identifier for chat locks.
      clock: Optional epoch-seconds clock callable for testing.
    """
    self.root = pathlib.Path(root)
    """Root folder of the project library."""
    self._cmd = cmd_module
    """Bound PyMOL ``cmd`` API object, or None until lazily resolved."""
    self._seam = seam or platform_seam.default_platform_seam()
    """Platform seam providing OS trash and settings services."""
    self.owner_id = owner_id or uuid.uuid4().hex
    """Unique identifier of this window/process for chat locking."""
    self._clock = clock or time.time
    """Callable returning current epoch seconds."""
    self._current_project: manifest.ProjectRecord | None = None
    """Currently active project record, or None before startup."""
    self._current_chat: manifest.ChatRecord | None = None
    """Currently active chat record, or None before startup."""
    self._dirty = False
    """Whether the active session has unsaved changes."""
    self._dirty_since: float | None = None
    """Epoch timestamp when the active session first became dirty."""
    self._baseline_fingerprint: tuple[object, ...] | None = None
    """Last clean or observed PyMOL session fingerprint."""
    self._last_heartbeat: float = 0.0
    """Epoch timestamp of the last lock heartbeat refresh."""
    self._last_session_file: str = ""
    """Expected PyMOL ``session_file`` value for the active chat."""
    self._internal_indices: frozenset[int] | None = None
    """Cached internal setting indices resolved against ``cmd``."""
    self._ignore_next_setting_updates = False
    """Suppresses dirtying on the initial setting batch from ``open_chat``."""

  def _resolve_cmd(self) -> object:
    """Returns the bound PyMOL ``cmd``, importing ``pymol.cmd`` if needed.

    Returns:
      PyMOL ``cmd`` module or ``pymol2`` ``Cmd`` instance.
    """
    if self._cmd is None:
      self._cmd = importlib.import_module("pymol.cmd")
    return self._cmd

  @property
  def current_project(self) -> manifest.ProjectRecord | None:
    """Currently active project record, or None."""
    return self._current_project

  @property
  def current_chat(self) -> manifest.ChatRecord | None:
    """Currently active chat record, or None."""
    return self._current_chat

  @property
  def current_assets_dir(self) -> pathlib.Path | None:
    """Assets directory of the active project, or None."""
    if self._current_project is None:
      return None
    return (
        self.root / self._current_project.folder / manifest.ASSETS_DIR_NAME
    )

  @property
  def current_session_path(self) -> pathlib.Path | None:
    """Path to the active chat's ``.pse`` file, or None."""
    if self._current_project is None or self._current_chat is None:
      return None
    return (
        self.root
        / self._current_project.folder
        / manifest.SESSIONS_DIR_NAME
        / self._current_chat.file
    )

  @property
  def is_dirty(self) -> bool:
    """Whether the active chat has unsaved modifications."""
    return self._dirty

  def project_dir(self, project: manifest.ProjectRecord) -> pathlib.Path:
    """Returns the filesystem directory for ``project``.

    Args:
      project: Project metadata record.

    Returns:
      Path to the project directory.
    """
    return self.root / project.folder

  def chat_session_path(
      self,
      project: manifest.ProjectRecord,
      chat: manifest.ChatRecord,
  ) -> pathlib.Path:
    """Returns the ``.pse`` file path for ``chat`` in ``project``.

    Args:
      project: Owning project record.
      chat: Chat metadata record.

    Returns:
      Path to the chat's ``.pse`` file.
    """
    return (
        self.project_dir(project)
        / manifest.SESSIONS_DIR_NAME
        / chat.file
    )

  def _internal_setting_indices(self) -> frozenset[int]:
    """Computes setting indices excluded from dirty-state detection.

    Returns:
      Frozenset of internal PyMOL setting indices.
    """
    if self._internal_indices is not None:
      return self._internal_indices
    tmp_indices = set(INTERNAL_SETTINGS)
    tmp_cmd = self._resolve_cmd()
    for tmp_name in (
        "session_file",
        "fetch_path",
        "session_changed",
        "display_scale_factor",
    ):
      try:
        tmp_indices.add(int(tmp_cmd.setting._get_index(tmp_name)))
      except Exception:
        continue
    self._internal_indices = frozenset(tmp_indices)
    return self._internal_indices

  def _read_session_file(self) -> str:
    """Reads PyMOL's ``session_file`` setting normalized with forward slashes.

    Returns:
      Normalized ``session_file`` string, or empty string when unset.
    """
    tmp_cmd = self._resolve_cmd()
    try:
      tmp_value = tmp_cmd.get("session_file")
      tmp_text = tmp_cmd.as_pathstr(tmp_value) if tmp_value else ""
      return str(tmp_text).replace("\\", "/")
    except Exception:
      return ""

  def _bind_pymol_paths(
      self,
      project: manifest.ProjectRecord,
      chat: manifest.ChatRecord,
  ) -> None:
    """Sets PyMOL's ``fetch_path`` and ``session_file`` for the active chat.

    Args:
      project: Active project record.
      chat: Active chat record.
    """
    tmp_cmd = self._resolve_cmd()
    tmp_assets = self.project_dir(project) / manifest.ASSETS_DIR_NAME
    tmp_assets.mkdir(parents=True, exist_ok=True)
    tmp_session = self.chat_session_path(project, chat)
    tmp_session.parent.mkdir(parents=True, exist_ok=True)
    tmp_session_str = str(tmp_session).replace("\\", "/")
    tmp_cmd.set("fetch_path", str(tmp_assets), quiet=1)
    tmp_cmd.set("session_file", tmp_session_str, quiet=1)
    self._last_session_file = tmp_session_str

  def list_projects(self) -> list[manifest.ProjectRecord]:
    """Lists all projects in ``self.root``, keeping ``Unsorted`` first.

    Returns:
      List of ``ProjectRecord`` entries with chats sorted newest first.
    """
    if not self.root.is_dir():
      return []
    tmp_projects: list[manifest.ProjectRecord] = []
    for tmp_entry in sorted(
        self.root.iterdir(),
        key=lambda tmp_path: tmp_path.name.casefold(),
    ):
      if not tmp_entry.is_dir() or tmp_entry.name.startswith("."):
        continue
      tmp_projects.append(manifest.read_project_manifest(tmp_entry))
    tmp_projects.sort(
        key=lambda tmp_proj: (
            0 if tmp_proj.title.casefold() == UNSORTED_PROJECT_NAME.casefold()
            else 1,
            tmp_proj.title.casefold(),
        )
    )
    return tmp_projects

  def is_active_chat(self, project_id: str, chat_id: str) -> bool:
    """Tells whether ``(project_id, chat_id)`` is the currently open chat.

    Args:
      project_id: Project identifier to check.
      chat_id: Chat identifier to check.

    Returns:
      True when ``(project_id, chat_id)`` is active.
    """
    return (
        self._current_project is not None
        and self._current_project.project_id == project_id
        and self._current_chat is not None
        and self._current_chat.chat_id == chat_id
    )

  def _is_active_project(self, project_id: str) -> bool:
    """Tells whether ``project_id`` holds the currently open chat.

    Args:
      project_id: Project identifier to check.

    Returns:
      True when ``project_id`` is the active project.
    """
    return (
        self._current_project is not None
        and self._current_project.project_id == project_id
    )

  def _ensure_chat_unlocked(
      self,
      project_dir: pathlib.Path,
      chat_id: str,
      action: str,
  ) -> None:
    """Raises ``ChatLockError`` if another window holds ``chat_id``.

    Args:
      project_dir: Project folder holding the chat.
      chat_id: Chat identifier to inspect.
      action: Action verb inserted into the conflict error message.

    Raises:
      ChatLockError: Another window currently holds this chat's lock.
    """
    if locks.is_locked_by_other(
        project_dir, chat_id, self.owner_id, now=self._clock()
    ):
      raise locks.ChatLockError(
          f"Cannot {action} a session that is open in another PyMOL+ window."
      )

  def _resolve_target_project(
      self, project_id: str | None
  ) -> manifest.ProjectRecord:
    """Resolves ``project_id``, defaulting to current project or ``Unsorted``.

    Args:
      project_id: Explicit target project id, or None.

    Returns:
      Resolved ``ProjectRecord``.
    """
    if project_id is None:
      if self._current_project is not None:
        return self._find_project(self._current_project.project_id)
      return self.ensure_unsorted()
    return self._find_project(project_id)

  def _append_chat(
      self,
      project: manifest.ProjectRecord,
      raw_title: str,
      *,
      forked_from: str | None = None,
      copy_from: pathlib.Path | None = None,
      require_source: bool = False,
  ) -> manifest.ChatRecord:
    """Creates a new chat entry in ``project`` and writes its manifest.

    Args:
      project: Destination project record.
      raw_title: Unsanitized desired chat title.
      forked_from: Source chat id when forking, or None.
      copy_from: Optional existing ``.pse`` file to copy as the new session.
      require_source: If True, copy ``copy_from`` unconditionally.

    Returns:
      Newly appended ``ChatRecord``.
    """
    tmp_base = naming.sanitize_name(raw_title, fallback=DEFAULT_CHAT_TITLE)
    tmp_unique_title = naming.unique_name(
        tmp_base, [tmp_item.title for tmp_item in project.chats]
    )
    tmp_filename = naming.unique_filename(
        tmp_unique_title, ".pse", [tmp_item.file for tmp_item in project.chats]
    )
    tmp_project_dir = self.project_dir(project)
    if copy_from is not None and (require_source or copy_from.is_file()):
      tmp_dest = tmp_project_dir / manifest.SESSIONS_DIR_NAME / tmp_filename
      tmp_dest.parent.mkdir(parents=True, exist_ok=True)
      shutil.copy2(str(copy_from), str(tmp_dest))
    tmp_now = manifest.utc_now_iso()
    tmp_chat = manifest.ChatRecord(
        chat_id=uuid.uuid4().hex,
        title=tmp_unique_title,
        file=tmp_filename,
        created=tmp_now,
        modified=tmp_now,
        forked_from=forked_from,
    )
    manifest.write_project_manifest(
        tmp_project_dir,
        dataclasses.replace(
            project,
            modified=tmp_now,
            chats=[tmp_chat, *project.chats],
        ),
    )
    return tmp_chat

  def _open_fallback_or_new_chat(
      self,
      fallback: tuple[manifest.ProjectRecord, manifest.ChatRecord] | None,
  ) -> manifest.ChatRecord:
    """Opens ``fallback`` if available, otherwise creates a new Unsorted chat.

    Args:
      fallback: ``(project, chat)`` pair from ``_pick_fallback_chat``, or None.

    Returns:
      Opened ``ChatRecord``.
    """
    if fallback is not None:
      return self.open_chat(
          fallback[0].project_id,
          fallback[1].chat_id,
          save_current=False,
      )
    tmp_unsorted = self.ensure_unsorted()
    return self.create_chat(tmp_unsorted.project_id, open_chat=True)

  def _find_project(
      self,
      project_id: str,
      projects: Sequence[manifest.ProjectRecord] | None = None,
  ) -> manifest.ProjectRecord:
    """Finds a project by ``project_id`` or raises ``ProjectLibraryError``.

    Args:
      project_id: Target project identifier.
      projects: Optional pre-fetched project list to search.

    Returns:
      Matching ``ProjectRecord``.

    Raises:
      ProjectLibraryError: No project with ``project_id`` exists.
    """
    tmp_projects = self.list_projects() if projects is None else projects
    for tmp_project in tmp_projects:
      if tmp_project.project_id == project_id:
        return tmp_project
    raise ProjectLibraryError(f"project not found: {project_id}")

  def _find_chat(
      self,
      project: manifest.ProjectRecord,
      chat_id: str,
  ) -> manifest.ChatRecord:
    """Finds a chat inside ``project`` or raises ``ProjectLibraryError``.

    Args:
      project: Project record to search.
      chat_id: Target chat identifier.

    Returns:
      Matching ``ChatRecord``.

    Raises:
      ProjectLibraryError: No chat with ``chat_id`` exists in ``project``.
    """
    for tmp_chat in project.chats:
      if tmp_chat.chat_id == chat_id:
        return tmp_chat
    raise ProjectLibraryError(f"chat not found: {chat_id}")

  def ensure_unsorted(self) -> manifest.ProjectRecord:
    """Ensures the ``Unsorted`` project exists in ``self.root`` and returns it.

    Returns:
      The ``Unsorted`` ``ProjectRecord``.
    """
    self.root.mkdir(parents=True, exist_ok=True)
    for tmp_project in self.list_projects():
      if tmp_project.title.casefold() == UNSORTED_PROJECT_NAME.casefold():
        return tmp_project
    tmp_dir = self.root / UNSORTED_PROJECT_NAME
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_now = manifest.utc_now_iso()
    tmp_record = manifest.ProjectRecord(
        project_id=uuid.uuid4().hex,
        title=UNSORTED_PROJECT_NAME,
        folder=UNSORTED_PROJECT_NAME,
        created=tmp_now,
        modified=tmp_now,
        last_opened_chat_id=None,
        chats=[],
    )
    return manifest.write_project_manifest(tmp_dir, tmp_record)

  def create_project(self, title: str) -> manifest.ProjectRecord:
    """Creates a new project folder and manifest in ``self.root``.

    Args:
      title: Desired project title.

    Returns:
      Created ``ProjectRecord``.
    """
    self.root.mkdir(parents=True, exist_ok=True)
    tmp_existing_titles = [tmp_proj.title for tmp_proj in self.list_projects()]
    tmp_existing_folders = [
        tmp_entry.name
        for tmp_entry in self.root.iterdir()
        if tmp_entry.is_dir() and not tmp_entry.name.startswith(".")
    ]
    tmp_safe = naming.sanitize_name(title, fallback="Untitled project")
    tmp_unique_title = naming.unique_name(tmp_safe, tmp_existing_titles)
    tmp_folder = naming.unique_name(
        naming.sanitize_name(tmp_unique_title, fallback="Untitled project"),
        tmp_existing_folders,
    )
    tmp_dir = self.root / tmp_folder
    tmp_dir.mkdir(parents=True, exist_ok=True)
    tmp_now = manifest.utc_now_iso()
    tmp_record = manifest.ProjectRecord(
        project_id=uuid.uuid4().hex,
        title=tmp_unique_title,
        folder=tmp_folder,
        created=tmp_now,
        modified=tmp_now,
        last_opened_chat_id=None,
        chats=[],
    )
    return manifest.write_project_manifest(tmp_dir, tmp_record)

  def _is_unsorted(self, project: manifest.ProjectRecord) -> bool:
    """Tells whether ``project`` is the protected ``Unsorted`` project.

    Args:
      project: Project metadata record.

    Returns:
      True when ``project`` is ``Unsorted``.
    """
    return project.title.casefold() == UNSORTED_PROJECT_NAME.casefold()

  def _ensure_project_unlocked(
      self, project: manifest.ProjectRecord
  ) -> None:
    """Raises ``ChatLockError`` if another window holds any lock here.

    Args:
      project: Project to inspect.

    Raises:
      ChatLockError: Another live PyMOL+ window has a chat open in ``project``.
    """
    tmp_dir = self.project_dir(project)
    tmp_now = self._clock()
    for tmp_chat in project.chats:
      if locks.is_locked_by_other(
          tmp_dir,
          tmp_chat.chat_id,
          self.owner_id,
          now=tmp_now,
      ):
        raise locks.ChatLockError(
            f"Cannot modify {project.title!r} while a session is open in "
            "another PyMOL+ window."
        )

  def rename_project(
      self,
      project_id: str,
      new_title: str,
  ) -> manifest.ProjectRecord:
    """Renames a project and its folder on disk.

    Args:
      project_id: Identifier of the project to rename.
      new_title: Requested new project title.

    Returns:
      Updated ``ProjectRecord``.

    Raises:
      ProjectLibraryError: ``project_id`` is ``Unsorted`` or missing.
      ChatLockError: Another window holds a lock inside this project.
    """
    tmp_projects = self.list_projects()
    tmp_project = self._find_project(project_id, tmp_projects)
    if self._is_unsorted(tmp_project):
      raise ProjectLibraryError("Unsorted cannot be renamed.")
    self._ensure_project_unlocked(tmp_project)
    tmp_others = [
        tmp_item for tmp_item in tmp_projects
        if tmp_item.project_id != project_id
    ]
    tmp_safe = naming.sanitize_name(new_title, fallback="Untitled project")
    tmp_unique_title = naming.unique_name(
        tmp_safe, [tmp_item.title for tmp_item in tmp_others]
    )
    tmp_new_folder = naming.unique_name(
        naming.sanitize_name(tmp_unique_title, fallback="Untitled project"),
        [tmp_item.folder for tmp_item in tmp_others],
    )
    tmp_old_dir = self.project_dir(tmp_project)
    tmp_new_dir = self.root / tmp_new_folder
    if tmp_old_dir.name != tmp_new_dir.name:
      _rename_path_preserving_case(tmp_old_dir, tmp_new_dir)
    tmp_updated = dataclasses.replace(
        tmp_project,
        title=tmp_unique_title,
        folder=tmp_new_folder,
        modified=manifest.utc_now_iso(),
    )
    tmp_written = manifest.write_project_manifest(tmp_new_dir, tmp_updated)
    if self._is_active_project(project_id):
      self._current_project = tmp_written
      if self._current_chat is not None:
        self._bind_pymol_paths(tmp_written, self._current_chat)
    return tmp_written

  def _pick_fallback_chat(
      self,
      excluded_project_id: str | None = None,
      excluded_chat_id: str | None = None,
      preferred_project_id: str | None = None,
  ) -> tuple[manifest.ProjectRecord, manifest.ChatRecord] | None:
    """Finds the most recent unlocked chat to switch to after deletion.

    Args:
      excluded_project_id: Project id to skip entirely, if any.
      excluded_chat_id: Chat id to skip, if any.
      preferred_project_id: Project id checked before other projects.

    Returns:
      ``(project, chat)`` pair or None when no unlocked chat remains.
    """
    tmp_projects = self.list_projects()
    tmp_ordered: list[manifest.ProjectRecord] = []
    if preferred_project_id is not None:
      tmp_ordered.extend(
          tmp_item
          for tmp_item in tmp_projects
          if tmp_item.project_id == preferred_project_id
      )
    tmp_ordered.extend(
        tmp_item
        for tmp_item in tmp_projects
        if tmp_item.project_id != preferred_project_id
    )
    tmp_now = self._clock()
    for tmp_project in tmp_ordered:
      if tmp_project.project_id == excluded_project_id:
        continue
      tmp_dir = self.project_dir(tmp_project)
      for tmp_chat in tmp_project.chats:
        if tmp_chat.chat_id == excluded_chat_id:
          continue
        if not locks.is_locked_by_other(
            tmp_dir, tmp_chat.chat_id, self.owner_id, now=tmp_now
        ):
          return tmp_project, tmp_chat
    return None

  def delete_project(self, project_id: str) -> None:
    """Moves a project folder to the operating system trash.

    Args:
      project_id: Identifier of the project to delete.

    Raises:
      ProjectLibraryError: ``project_id`` is ``Unsorted`` or missing.
      ChatLockError: Another window holds a lock inside this project.
    """
    tmp_project = self._find_project(project_id)
    if self._is_unsorted(tmp_project):
      raise ProjectLibraryError("Unsorted cannot be deleted.")
    self._ensure_project_unlocked(tmp_project)
    tmp_was_active = self._is_active_project(project_id)
    tmp_active_chat = self._current_chat
    tmp_project_dir = self.project_dir(tmp_project)
    if tmp_was_active:
      tmp_fallback = self._pick_fallback_chat(excluded_project_id=project_id)
      if tmp_active_chat is not None:
        locks.release_lock(
            tmp_project_dir, tmp_active_chat.chat_id, self.owner_id
        )
      try:
        self._seam.move_to_trash(tmp_project_dir, self.root)
      except Exception:
        if tmp_active_chat is not None:
          locks.acquire_lock(
              tmp_project_dir,
              tmp_active_chat.chat_id,
              self.owner_id,
              now=self._clock(),
          )
        raise
      self._current_project = None
      self._current_chat = None
      self._open_fallback_or_new_chat(tmp_fallback)
      return
    self._seam.move_to_trash(tmp_project_dir, self.root)

  def create_chat(
      self,
      project_id: str | None = None,
      title: str | None = None,
      open_chat: bool = True,
  ) -> manifest.ChatRecord:
    """Creates a new empty chat in ``project_id`` (or current/Unsorted).

    Args:
      project_id: Target project id, or None for current project / Unsorted.
      title: Optional desired title; defaults to ``New chat`` uniquified.
      open_chat: Whether to switch PyMOL to the new chat immediately.

    Returns:
      Created ``ChatRecord``.
    """
    if open_chat and self._current_chat is not None:
      self.save_current_chat()
    tmp_project = self._resolve_target_project(project_id)
    tmp_chat = self._append_chat(tmp_project, title or DEFAULT_CHAT_TITLE)
    if open_chat:
      return self.open_chat(
          tmp_project.project_id,
          tmp_chat.chat_id,
          save_current=False,
      )
    return tmp_chat

  def rename_chat(
      self,
      project_id: str,
      chat_id: str,
      new_title: str,
  ) -> manifest.ChatRecord:
    """Renames a chat and its ``.pse`` file on disk.

    Args:
      project_id: Owning project identifier.
      chat_id: Chat identifier to rename.
      new_title: Requested new chat title.

    Returns:
      Updated ``ChatRecord``.

    Raises:
      ChatLockError: Another window currently holds this chat's lock.
    """
    tmp_project = self._find_project(project_id)
    tmp_chat = self._find_chat(tmp_project, chat_id)
    tmp_project_dir = self.project_dir(tmp_project)
    self._ensure_chat_unlocked(tmp_project_dir, chat_id, "rename")
    tmp_others = [
        tmp_item
        for tmp_item in tmp_project.chats
        if tmp_item.chat_id != chat_id
    ]
    tmp_safe = naming.sanitize_name(new_title, fallback=DEFAULT_CHAT_TITLE)
    tmp_unique_title = naming.unique_name(
        tmp_safe, [tmp_item.title for tmp_item in tmp_others]
    )
    tmp_new_file = naming.unique_filename(
        tmp_unique_title, ".pse", [tmp_item.file for tmp_item in tmp_others]
    )
    tmp_sessions_dir = tmp_project_dir / manifest.SESSIONS_DIR_NAME
    tmp_old_path = tmp_sessions_dir / tmp_chat.file
    tmp_new_path = tmp_sessions_dir / tmp_new_file
    if tmp_old_path.is_file() and tmp_old_path.name != tmp_new_path.name:
      _rename_path_preserving_case(tmp_old_path, tmp_new_path)
    tmp_now = manifest.utc_now_iso()
    tmp_renamed = dataclasses.replace(
        tmp_chat,
        title=tmp_unique_title,
        file=tmp_new_file,
        modified=tmp_now,
    )
    tmp_updated = dataclasses.replace(
        tmp_project,
        modified=tmp_now,
        chats=[tmp_renamed, *tmp_others],
    )
    tmp_written = manifest.write_project_manifest(tmp_project_dir, tmp_updated)
    if self.is_active_chat(project_id, chat_id):
      self._current_project = tmp_written
      self._current_chat = tmp_renamed
      self._bind_pymol_paths(tmp_written, tmp_renamed)
    return tmp_renamed

  def move_chat(
      self,
      source_project_id: str,
      chat_id: str,
      target_project_id: str,
  ) -> manifest.ChatRecord:
    """Moves a chat's session file and manifest entry to another project.

    Args:
      source_project_id: Current project identifier.
      chat_id: Chat identifier to move.
      target_project_id: Destination project identifier.

    Returns:
      Moved ``ChatRecord`` in the destination project.

    Raises:
      ChatLockError: Another window currently holds this chat's lock.
    """
    tmp_source = self._find_project(source_project_id)
    tmp_chat = self._find_chat(tmp_source, chat_id)
    if source_project_id == target_project_id:
      return tmp_chat
    tmp_source_dir = self.project_dir(tmp_source)
    self._ensure_chat_unlocked(tmp_source_dir, chat_id, "move")
    tmp_is_active = self.is_active_chat(source_project_id, chat_id)
    if tmp_is_active:
      self.save_current_chat()
      tmp_source = self._find_project(source_project_id)
      tmp_chat = self._find_chat(tmp_source, chat_id)
    tmp_target = self._find_project(target_project_id)
    tmp_target_dir = self.project_dir(tmp_target)
    if tmp_is_active:
      locks.acquire_lock(
          tmp_target_dir, chat_id, self.owner_id, now=self._clock()
      )

    tmp_unique_title = naming.unique_name(
        tmp_chat.title, [tmp_item.title for tmp_item in tmp_target.chats]
    )
    tmp_new_file = naming.unique_filename(
        tmp_unique_title,
        ".pse",
        [tmp_item.file for tmp_item in tmp_target.chats],
    )
    tmp_old_pse = self.chat_session_path(tmp_source, tmp_chat)
    tmp_new_pse = tmp_target_dir / manifest.SESSIONS_DIR_NAME / tmp_new_file
    tmp_new_pse.parent.mkdir(parents=True, exist_ok=True)
    if tmp_old_pse.is_file():
      os.replace(str(tmp_old_pse), str(tmp_new_pse))

    tmp_now = manifest.utc_now_iso()
    tmp_moved_chat = dataclasses.replace(
        tmp_chat,
        title=tmp_unique_title,
        file=tmp_new_file,
        modified=tmp_now,
    )
    tmp_remaining_source = [
        tmp_item
        for tmp_item in tmp_source.chats
        if tmp_item.chat_id != chat_id
    ]
    tmp_source_last = (
        None
        if tmp_source.last_opened_chat_id == chat_id
        else tmp_source.last_opened_chat_id
    )
    manifest.write_project_manifest(
        tmp_source_dir,
        dataclasses.replace(
            tmp_source,
            modified=tmp_now,
            last_opened_chat_id=tmp_source_last,
            chats=tmp_remaining_source,
        ),
    )
    tmp_target_written = manifest.write_project_manifest(
        tmp_target_dir,
        dataclasses.replace(
            tmp_target,
            modified=tmp_now,
            last_opened_chat_id=(
                chat_id if tmp_is_active else tmp_target.last_opened_chat_id
            ),
            chats=[tmp_moved_chat, *tmp_target.chats],
        ),
    )
    if tmp_is_active:
      locks.release_lock(tmp_source_dir, chat_id, self.owner_id)
      self._current_project = tmp_target_written
      self._current_chat = tmp_moved_chat
      self._bind_pymol_paths(tmp_target_written, tmp_moved_chat)
      manifest.write_library_state(
          self.root, tmp_target_written.project_id, tmp_moved_chat.chat_id
      )
    return tmp_moved_chat

  def fork_chat(
      self,
      project_id: str,
      chat_id: str,
  ) -> manifest.ChatRecord:
    """Forks ``chat_id`` as ``"<title> (fork)"`` in the same project.

    Args:
      project_id: Owning project identifier.
      chat_id: Source chat identifier to fork.

    Returns:
      Newly created forked ``ChatRecord``.
    """
    tmp_project = self._find_project(project_id)
    tmp_source_chat = self._find_chat(tmp_project, chat_id)
    tmp_was_active = self.is_active_chat(project_id, chat_id)
    if not tmp_was_active:
      self._ensure_chat_unlocked(
          self.project_dir(tmp_project), chat_id, "fork"
      )
    if self._current_chat is not None:
      self.save_current_chat()
      if self._is_active_project(project_id):
        tmp_project = self._find_project(project_id)
        tmp_source_chat = self._find_chat(tmp_project, chat_id)

    tmp_fork_record = self._append_chat(
        tmp_project,
        f"{tmp_source_chat.title} (fork)",
        forked_from=chat_id,
        copy_from=self.chat_session_path(tmp_project, tmp_source_chat),
        require_source=False,
    )
    return self.open_chat(
        project_id, tmp_fork_record.chat_id, save_current=False
    )

  def delete_chat(self, project_id: str, chat_id: str) -> None:
    """Moves a chat's session file to trash and removes it from the manifest.

    Args:
      project_id: Owning project identifier.
      chat_id: Chat identifier to delete.

    Raises:
      ChatLockError: Another window currently holds this chat's lock.
    """
    tmp_project = self._find_project(project_id)
    tmp_chat = self._find_chat(tmp_project, chat_id)
    tmp_project_dir = self.project_dir(tmp_project)
    self._ensure_chat_unlocked(tmp_project_dir, chat_id, "delete")
    tmp_was_active = self.is_active_chat(project_id, chat_id)
    tmp_pse_path = self.chat_session_path(tmp_project, tmp_chat)
    if tmp_pse_path.exists():
      self._seam.move_to_trash(tmp_pse_path, self.root)

    if tmp_was_active:
      locks.release_lock(tmp_project_dir, chat_id, self.owner_id)
      self._current_chat = None
      self._dirty = False
      self._dirty_since = None

    tmp_remaining = [
        tmp_item
        for tmp_item in tmp_project.chats
        if tmp_item.chat_id != chat_id
    ]
    tmp_last = (
        None
        if tmp_project.last_opened_chat_id == chat_id
        else tmp_project.last_opened_chat_id
    )
    manifest.write_project_manifest(
        tmp_project_dir,
        dataclasses.replace(
            tmp_project,
            modified=manifest.utc_now_iso(),
            last_opened_chat_id=tmp_last,
            chats=tmp_remaining,
        ),
    )
    if tmp_was_active:
      tmp_fallback = self._pick_fallback_chat(
          excluded_chat_id=chat_id,
          preferred_project_id=project_id,
      )
      self._open_fallback_or_new_chat(tmp_fallback)

  def open_chat(
      self,
      project_id: str,
      chat_id: str,
      save_current: bool = True,
  ) -> manifest.ChatRecord:
    """Saves the current chat, switches PyMOL state, and opens ``chat_id``.

    Args:
      project_id: Destination project identifier.
      chat_id: Destination chat identifier.
      save_current: Whether to save the active chat before switching.

    Returns:
      Opened ``ChatRecord``.

    Raises:
      SaveFailedError: Saving the current chat failed; switch is aborted.
      ChatLockError: Target chat is locked by another live window.
      ProjectLibraryError: Loading the target session failed.
    """
    if self.is_active_chat(project_id, chat_id):
      assert self._current_chat is not None
      return self._current_chat

    tmp_target_project = self._find_project(project_id)
    tmp_target_chat = self._find_chat(tmp_target_project, chat_id)
    tmp_prev_project = self._current_project
    tmp_prev_chat = self._current_chat

    if save_current and tmp_prev_chat is not None:
      self.save_current_chat()

    tmp_target_dir = self.project_dir(tmp_target_project)
    tmp_now = self._clock()
    locks.acquire_lock(tmp_target_dir, chat_id, self.owner_id, now=tmp_now)

    tmp_cmd = self._resolve_cmd()
    tmp_preserved_settings = self._snapshot_display_settings(tmp_cmd)
    tmp_reinitialized = False
    try:
      try:
        if tmp_cmd.get_wizard() is not None:
          tmp_cmd.set_wizard()
      except Exception:
        pass
      tmp_cmd.reinitialize()
      tmp_reinitialized = True
      tmp_target_pse = self._load_session_into_pymol(
          tmp_cmd,
          tmp_target_project,
          tmp_target_chat,
          tmp_preserved_settings,
      )
    except Exception as exception:
      if (
          tmp_reinitialized
          and tmp_prev_project is not None
          and tmp_prev_chat is not None
      ):
        self._restore_previous_session_on_error(
            tmp_cmd, tmp_prev_project, tmp_prev_chat, tmp_preserved_settings
        )
      locks.release_lock(tmp_target_dir, chat_id, self.owner_id)
      raise ProjectLibraryError(
          f"failed to open session {tmp_target_chat.title!r}: {exception}"
      ) from exception

    if tmp_prev_project is not None and tmp_prev_chat is not None:
      if (
          tmp_prev_project.project_id != project_id
          or tmp_prev_chat.chat_id != chat_id
      ):
        locks.release_lock(
            self.project_dir(tmp_prev_project),
            tmp_prev_chat.chat_id,
            self.owner_id,
        )

    tmp_written = manifest.write_project_manifest(
        tmp_target_dir,
        dataclasses.replace(
            tmp_target_project,
            last_opened_chat_id=chat_id,
        ),
    )
    manifest.write_library_state(self.root, project_id, chat_id)
    self._current_project = tmp_written
    self._current_chat = self._find_chat(tmp_written, chat_id)
    self._dirty = False
    self._dirty_since = None
    self._last_heartbeat = tmp_now
    self._ignore_next_setting_updates = True
    self._baseline_fingerprint = self.take_fingerprint()
    if not tmp_target_pse.is_file():
      self.save_current_chat()
    return self._current_chat

  def _snapshot_display_settings(
      self,
      cmd_obj: object,
  ) -> dict[str, tuple[int, object]]:
    """Captures session-blacklisted display/hardware settings before reset.

    Args:
      cmd_obj: Bound PyMOL ``cmd`` instance.

    Returns:
      Mapping from setting name to ``(setting_type, setting_value)``.
    """
    tmp_saved: dict[str, tuple[int, object]] = {}
    for tmp_name in _PRESERVED_DISPLAY_SETTINGS:
      try:
        tmp_tuple = cmd_obj.get_setting_tuple(tmp_name)
        tmp_saved[tmp_name] = (int(tmp_tuple[0]), tmp_tuple[1][0])
      except Exception:
        continue
    return tmp_saved

  def _restore_display_settings(
      self,
      cmd_obj: object,
      preserved: dict[str, tuple[int, object]],
  ) -> None:
    """Restores snapshotted display/hardware settings after ``reinitialize()``.

    Args:
      cmd_obj: Bound PyMOL ``cmd`` instance.
      preserved: Mapping returned by ``_snapshot_display_settings``.
    """
    for tmp_name, tmp_entry in preserved.items():
      try:
        cmd_obj.set(tmp_name, tmp_entry[1], quiet=1)
      except Exception:
        continue

  def _load_session_into_pymol(
      self,
      cmd_obj: object,
      project: manifest.ProjectRecord,
      chat: manifest.ChatRecord,
      preserved_settings: dict[str, tuple[int, object]],
  ) -> pathlib.Path:
    """Loads ``chat`` after ``reinitialize()`` and restores display settings.

    Args:
      cmd_obj: Bound PyMOL ``cmd`` instance.
      project: Target project record.
      chat: Target chat record.
      preserved_settings: Display/hardware settings snapshotted pre-reset.

    Returns:
      Path to the chat's ``.pse`` file.
    """
    tmp_pse_path = self.chat_session_path(project, chat)
    if tmp_pse_path.is_file() and tmp_pse_path.stat().st_size > 0:
      cmd_obj.load(str(tmp_pse_path), quiet=1)
    self._restore_display_settings(cmd_obj, preserved_settings)
    self._drain_object_setting_updates(cmd_obj)
    self._bind_pymol_paths(project, chat)
    return tmp_pse_path

  def _drain_object_setting_updates(self, cmd_obj: object) -> bool:
    """Drains per-object setting update queues and reports real changes.

    Args:
      cmd_obj: Bound PyMOL ``cmd`` instance.

    Returns:
      True if any object recorded non-internal setting changes.
    """
    try:
      tmp_objects = cmd_obj.get_object_list("all")
    except Exception:
      return False
    tmp_internal = self._internal_setting_indices()
    tmp_changed = False
    for tmp_name in tmp_objects:
      try:
        tmp_updates = cmd_obj.get_setting_updates(tmp_name) or ()
      except Exception:
        continue
      if any(int(tmp_index) not in tmp_internal for tmp_index in tmp_updates):
        tmp_changed = True
    return tmp_changed

  def _restore_previous_session_on_error(
      self,
      cmd_obj: object,
      previous_project: manifest.ProjectRecord,
      previous_chat: manifest.ChatRecord,
      preserved_settings: dict[str, tuple[int, object]],
  ) -> None:
    """Restores the previous chat into PyMOL memory when opening another fails.

    Args:
      cmd_obj: Bound PyMOL ``cmd`` instance.
      previous_project: Project that was open before the failed switch.
      previous_chat: Chat that was open before the failed switch.
      preserved_settings: Display/hardware settings snapshotted pre-reset.
    """
    try:
      cmd_obj.reinitialize()
      self._load_session_into_pymol(
          cmd_obj, previous_project, previous_chat, preserved_settings
      )
      self._dirty = False
      self._dirty_since = None
      self._ignore_next_setting_updates = True
      self._baseline_fingerprint = self.take_fingerprint()
    except Exception:
      pass

  def save_current_chat(self) -> pathlib.Path:
    """Atomically saves the active PyMOL session into the current chat's file.

    Returns:
      Path to the saved ``.pse`` file.

    Raises:
      ProjectLibraryError: No chat is currently open.
      SaveFailedError: Writing or replacing the session file failed.
    """
    if self._current_project is None or self._current_chat is None:
      raise ProjectLibraryError("no active chat is open")
    tmp_cmd = self._resolve_cmd()
    tmp_target_pse = self.current_session_path
    assert tmp_target_pse is not None
    tmp_target_pse.parent.mkdir(parents=True, exist_ok=True)
    tmp_descriptor, tmp_temp_name = tempfile.mkstemp(
        dir=str(tmp_target_pse.parent),
        prefix=f".{tmp_target_pse.stem}.",
        suffix=".pse",
    )
    os.close(tmp_descriptor)
    tmp_temp_path = pathlib.Path(tmp_temp_name)
    try:
      tmp_cmd.save(str(tmp_temp_path), format="pse", quiet=1)
      if not tmp_temp_path.is_file() or tmp_temp_path.stat().st_size == 0:
        raise OSError("PyMOL produced an empty session file")
      os.replace(str(tmp_temp_path), str(tmp_target_pse))
    except Exception as exception:
      tmp_temp_path.unlink(missing_ok=True)
      raise SaveFailedError(
          f"Could not save session {self._current_chat.title!r}: {exception}"
      ) from exception

    self._bind_pymol_paths(self._current_project, self._current_chat)
    tmp_project = self._find_project(self._current_project.project_id)
    tmp_chat = self._find_chat(tmp_project, self._current_chat.chat_id)
    tmp_now_iso = manifest.utc_now_iso()
    tmp_updated_chat = dataclasses.replace(tmp_chat, modified=tmp_now_iso)
    tmp_others = [
        tmp_item
        for tmp_item in tmp_project.chats
        if tmp_item.chat_id != tmp_chat.chat_id
    ]
    tmp_written = manifest.write_project_manifest(
        self.project_dir(tmp_project),
        dataclasses.replace(
            tmp_project,
            modified=tmp_now_iso,
            last_opened_chat_id=tmp_updated_chat.chat_id,
            chats=[tmp_updated_chat, *tmp_others],
        ),
    )
    self._current_project = tmp_written
    self._current_chat = tmp_updated_chat
    self._dirty = False
    self._dirty_since = None
    self._baseline_fingerprint = self.take_fingerprint()
    return tmp_target_pse

  def export_session(self, destination: pathlib.Path) -> pathlib.Path:
    """Exports the current PyMOL session to ``destination`` without rebinding.

    Args:
      destination: Target ``.pse`` or ``.psw`` file path outside the library.

    Returns:
      Path to the written session file.

    Raises:
      SaveFailedError: Writing the exported session failed.
    """
    tmp_cmd = self._resolve_cmd()
    tmp_target = pathlib.Path(destination)
    tmp_target.parent.mkdir(parents=True, exist_ok=True)
    tmp_format = _session_export_format(tmp_target)
    try:
      tmp_cmd.save(str(tmp_target), format=tmp_format, quiet=1)
    except Exception as exception:
      raise SaveFailedError(
          f"Could not export session to {tmp_target}: {exception}"
      ) from exception
    finally:
      if self._current_project is not None and self._current_chat is not None:
        self._bind_pymol_paths(self._current_project, self._current_chat)
    return tmp_target

  def export_project(
      self,
      project_id: str,
      destination_zip: pathlib.Path,
  ) -> pathlib.Path:
    """Exports ``project_id`` as a standalone ZIP archive.

    Args:
      project_id: Project identifier to export.
      destination_zip: Destination ``.zip`` path.

    Returns:
      Path to the written ZIP archive.
    """
    if self._is_active_project(project_id) and self._current_chat is not None:
      self.save_current_chat()
    tmp_project = self._find_project(project_id)
    return archive.export_project_zip(
        self.project_dir(tmp_project), destination_zip
    )

  def import_project(self, source_zip: pathlib.Path) -> manifest.ProjectRecord:
    """Imports a project ZIP archive into ``self.root`` as a new project.

    Args:
      source_zip: Path to the source ``.zip`` archive.

    Returns:
      Newly imported ``ProjectRecord``.
    """
    tmp_projects = self.list_projects()
    tmp_existing = [tmp_proj.folder for tmp_proj in tmp_projects]
    tmp_existing.extend(tmp_proj.title for tmp_proj in tmp_projects)
    return archive.import_project_zip(source_zip, self.root, tmp_existing)

  def import_pse_as_chat(
      self,
      pse_path: pathlib.Path,
      project_id: str | None = None,
  ) -> manifest.ChatRecord:
    """Copies an external ``.pse`` file into a project as a new chat.

    Args:
      pse_path: Source ``.pse`` or ``.psw`` file path.
      project_id: Target project id, or None for current project / Unsorted.

    Returns:
      Newly created ``ChatRecord``.
    """
    if self._current_chat is not None:
      self.save_current_chat()
    tmp_project = self._resolve_target_project(project_id)
    tmp_chat = self._append_chat(
        tmp_project,
        pse_path.stem,
        copy_from=pse_path,
        require_source=True,
    )
    try:
      return self.open_chat(
          tmp_project.project_id, tmp_chat.chat_id, save_current=False
      )
    except Exception:
      self.chat_session_path(tmp_project, tmp_chat).unlink(missing_ok=True)
      manifest.write_project_manifest(
          self.project_dir(tmp_project), tmp_project
      )
      raise

  def open_startup_chat(
      self, has_launch_files: bool = False
  ) -> manifest.ChatRecord:
    """Opens the initial chat according to first-start and second-window rules.

    Args:
      has_launch_files: True when PyMOL+ was launched with file arguments.

    Returns:
      Opened ``ChatRecord``.
    """
    tmp_unsorted = self.ensure_unsorted()
    tmp_now = self._clock()
    if has_launch_files or locks.any_locked_by_other(
        self.root, self.owner_id, now=tmp_now
    ):
      return self.create_chat(tmp_unsorted.project_id, open_chat=True)

    tmp_last_project_id, tmp_last_chat_id = manifest.read_library_state(
        self.root
    )
    if tmp_last_project_id and tmp_last_chat_id:
      try:
        return self.open_chat(
            tmp_last_project_id, tmp_last_chat_id, save_current=False
        )
      except (ProjectLibraryError, locks.ChatLockError):
        pass

    tmp_fallback = self._pick_fallback_chat(
        preferred_project_id=tmp_unsorted.project_id
    )
    return self._open_fallback_or_new_chat(tmp_fallback)

  def is_current_session_empty(self) -> bool:
    """Tells whether the active PyMOL session holds no objects or scenes.

    Returns:
      True when PyMOL has no named objects/selections and no scenes.
    """
    tmp_cmd = self._resolve_cmd()
    try:
      return not tmp_cmd.get_names("all") and not tmp_cmd.get_scene_list()
    except Exception:
      return False

  def take_fingerprint(self) -> tuple[object, ...]:
    """Captures a lightweight structural and visual snapshot for dirty checks.

    Returns:
      Hashable tuple summarizing names, states, atoms, visibility, reps,
      colors, view, and scenes.
    """
    tmp_cmd = self._resolve_cmd()
    try:
      tmp_names = tuple(sorted(tmp_cmd.get_names("all")))
    except Exception:
      tmp_names = ()
    try:
      tmp_states = tuple(
          tmp_cmd.count_states(tmp_name) for tmp_name in tmp_names
      )
    except Exception:
      tmp_states = ()
    try:
      tmp_atoms = int(tmp_cmd.count_atoms("all"))
    except Exception:
      tmp_atoms = 0
    try:
      tmp_vis_map = tmp_cmd.get_vis()
      tmp_vis = tuple(
          sorted(
              (str(tmp_key), repr(tmp_value))
              for tmp_key, tmp_value in tmp_vis_map.items()
          )
      )
    except Exception:
      tmp_vis = ()
    try:
      tmp_reps = tuple(
          int(tmp_cmd.count_atoms(f"rep {tmp_rep}"))
          for tmp_rep in _TRACKED_REPRESENTATIONS
      )
    except Exception:
      tmp_reps = ()
    try:
      tmp_view = tuple(
          round(float(tmp_number), 5) for tmp_number in tmp_cmd.get_view()
      )
    except Exception:
      tmp_view = ()
    try:
      tmp_scenes = tuple(tmp_cmd.get_scene_list())
    except Exception:
      tmp_scenes = ()
    return (
        tmp_names,
        tmp_states,
        tmp_atoms,
        tmp_vis,
        tmp_reps,
        tmp_view,
        tmp_scenes,
    )

  def mark_dirty(self) -> None:
    """Marks the active chat as having unsaved modifications."""
    if not self._dirty:
      self._dirty = True
      self._dirty_since = self._clock()

  def observe_tick(
      self,
      setting_updates: Sequence[int] = (),
      feedback: Sequence[str] = (),
  ) -> bool:
    """Checks for changes since the last tick and refreshes the active lock.

    Args:
      setting_updates: PyMOL setting indices modified since the last tick.
      feedback: Console feedback lines emitted since the last tick.

    Returns:
      True if the active chat currently has unsaved changes.
    """
    if self._current_project is None or self._current_chat is None:
      return False
    tmp_now = self._clock()
    if tmp_now - self._last_heartbeat >= LOCK_HEARTBEAT_INTERVAL_SECONDS:
      locks.refresh_lock(
          self.project_dir(self._current_project),
          self._current_chat.chat_id,
          self.owner_id,
          now=tmp_now,
      )
      self._last_heartbeat = tmp_now

    tmp_cmd = self._resolve_cmd()
    tmp_changed = False
    tmp_session_file = self._read_session_file()
    if self._last_session_file and tmp_session_file != self._last_session_file:
      self._bind_pymol_paths(self._current_project, self._current_chat)
      tmp_changed = True

    if self._ignore_next_setting_updates:
      self._ignore_next_setting_updates = False
    else:
      tmp_internal = self._internal_setting_indices()
      if any(
          int(tmp_index) not in tmp_internal for tmp_index in setting_updates
      ):
        tmp_changed = True

    if self._drain_object_setting_updates(tmp_cmd):
      tmp_changed = True

    if any(str(tmp_line).strip() for tmp_line in feedback):
      tmp_changed = True

    if not self._dirty and not tmp_changed:
      tmp_fingerprint = self.take_fingerprint()
      if tmp_fingerprint != self._baseline_fingerprint:
        self._baseline_fingerprint = tmp_fingerprint
        tmp_changed = True

    if tmp_changed:
      self.mark_dirty()
    return self._dirty

  def maybe_autosave(self) -> bool:
    """Saves the active chat when dirty for at least five minutes.

    Returns:
      True if an auto-save ran and succeeded, False otherwise.
    """
    if not self._dirty or self._dirty_since is None:
      return False
    if self._clock() - self._dirty_since < AUTOSAVE_INTERVAL_SECONDS:
      return False
    self.save_current_chat()
    return True

  def locked_chat_keys(
      self,
      projects: Sequence[manifest.ProjectRecord],
  ) -> frozenset[tuple[str, str]]:
    """Returns ``(project_id, chat_id)`` pairs locked by other live windows.

    Args:
      projects: Pre-loaded project records to inspect.

    Returns:
      Frozenset of ``(project_id, chat_id)`` pairs held by other windows.
    """
    tmp_now = self._clock()
    tmp_locked: set[tuple[str, str]] = set()
    for tmp_project in projects:
      tmp_dir = self.project_dir(tmp_project)
      for tmp_chat in tmp_project.chats:
        if locks.is_locked_by_other(
            tmp_dir,
            tmp_chat.chat_id,
            self.owner_id,
            now=tmp_now,
        ):
          tmp_locked.add((tmp_project.project_id, tmp_chat.chat_id))
    return frozenset(tmp_locked)

  def is_chat_locked(self, project_id: str, chat_id: str) -> bool:
    """Tells whether ``chat_id`` is currently locked by another live window.

    Args:
      project_id: Owning project identifier.
      chat_id: Chat identifier to inspect.

    Returns:
      True when another process holds an active lock on ``chat_id``.
    """
    try:
      tmp_project = self._find_project(project_id)
    except ProjectLibraryError:
      return False
    return locks.is_locked_by_other(
        self.project_dir(tmp_project),
        chat_id,
        self.owner_id,
        now=self._clock(),
    )

  def close(self) -> None:
    """Saves the active chat and releases its lock.

    Raises:
      SaveFailedError: Saving failed; lock remains held so caller can abort.
    """
    if self._current_project is not None and self._current_chat is not None:
      self.save_current_chat()
      locks.release_lock(
          self.project_dir(self._current_project),
          self._current_chat.chat_id,
          self.owner_id,
      )
      self._current_project = None
      self._current_chat = None

  def best_effort_shutdown_save(self) -> None:
    """Attempts to save and unlock the active chat without raising."""
    try:
      self.close()
    except Exception:
      if self._current_project is not None and self._current_chat is not None:
        try:
          locks.release_lock(
              self.project_dir(self._current_project),
              self._current_chat.chat_id,
              self.owner_id,
          )
        except Exception:
          pass
