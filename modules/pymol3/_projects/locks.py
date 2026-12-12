# SPDX-License-Identifier: BSD-3-Clause
"""Per-chat lock files preventing concurrent edits across PyMOL+ windows."""

from __future__ import annotations

import ctypes
import dataclasses
import json
import os
import pathlib
import socket
import sys
import tempfile
import time

LOCKS_DIR_NAME = ".locks"
"""Hidden directory inside a project folder holding per-chat lock files."""

LOCK_STALE_SECONDS = 120.0
"""Heartbeat age in seconds after which a lock file is considered stale."""

_KERNEL32_CACHE = None
"""Cached ``kernel32`` WinDLL loaded with ``use_last_error=True``."""


def _win32_kernel32():
  """Loads ``kernel32`` with ``use_last_error=True`` for Win32 PID checks.

  Returns:
    Cached ``ctypes.WinDLL`` handle for ``kernel32``.
  """
  global _KERNEL32_CACHE
  if _KERNEL32_CACHE is None:
    _KERNEL32_CACHE = ctypes.WinDLL("kernel32", use_last_error=True)
  return _KERNEL32_CACHE


class ChatLockError(RuntimeError):
  """Raised when a chat is already locked by another live PyMOL+ window.

  Attributes:
    owner_pid: Operating system process id recorded in the lock, if known.
    owner_host: Hostname recorded in the lock, if known.
  """

  def __init__(
      self,
      message: str,
      owner_pid: int | None = None,
      owner_host: str | None = None,
  ) -> None:
    """Initializes the lock conflict error with optional owner metadata.

    Args:
      message: Human-readable conflict explanation.
      owner_pid: Process id holding the lock, or None.
      owner_host: Hostname holding the lock, or None.
    """
    super().__init__(message)
    self.owner_pid = owner_pid
    """Operating system process id recorded in the lock, if known."""
    self.owner_host = owner_host
    """Hostname recorded in the lock, if known."""


@dataclasses.dataclass(frozen=True)
class LockInfo:
  """Metadata stored in a chat lock file.

  Attributes:
    pid: Operating system process id of the owning window.
    hostname: Machine hostname of the owning window.
    owner_id: Unique identifier of the owning ``ProjectLibrary`` instance.
    started_at: Epoch timestamp when the lock was acquired.
    heartbeat: Epoch timestamp of the latest heartbeat refresh.
  """

  pid: int
  hostname: str
  owner_id: str
  started_at: float
  heartbeat: float

  def to_dict(self) -> dict[str, object]:
    """Serializes the lock metadata into a JSON-compatible dictionary.

    Returns:
      Dictionary representation of this lock record.
    """
    return {
        "pid": self.pid,
        "hostname": self.hostname,
        "owner_id": self.owner_id,
        "started_at": self.started_at,
        "heartbeat": self.heartbeat,
    }

  @classmethod
  def from_dict(cls, payload: dict[str, object]) -> LockInfo:
    """Parses lock metadata from a decoded JSON dictionary.

    Args:
      payload: Decoded JSON mapping.

    Returns:
      Parsed ``LockInfo`` instance.

    Raises:
      ValueError: Required fields are missing or malformed.
    """
    try:
      return cls(
          pid=int(payload["pid"]),
          hostname=str(payload["hostname"]),
          owner_id=str(payload["owner_id"]),
          started_at=float(payload["started_at"]),
          heartbeat=float(payload["heartbeat"]),
      )
    except (KeyError, TypeError, ValueError) as exception:
      raise ValueError("malformed lock payload") from exception


def lock_file_path(project_dir: pathlib.Path, chat_id: str) -> pathlib.Path:
  """Returns the lock file path for ``chat_id`` inside ``project_dir``.

  Args:
    project_dir: Project folder path.
    chat_id: Unique chat identifier.

  Returns:
    Path to ``<project_dir>/.locks/<chat_id>.lock``.
  """
  return project_dir / LOCKS_DIR_NAME / f"{chat_id}.lock"


def is_pid_alive(pid: int) -> bool:
  """Tells whether a local OS process with ``pid`` is currently running.

  Args:
    pid: Process identifier to probe.

  Returns:
    True when the process appears alive, False when gone or invalid.
  """
  if pid <= 0:
    return False
  if sys.platform == "win32":
    tmp_kernel32 = _win32_kernel32()
    # SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION
    tmp_access = 0x101000
    tmp_handle = tmp_kernel32.OpenProcess(tmp_access, False, pid)
    if not tmp_handle:
      tmp_error = ctypes.get_last_error()
      # ERROR_ACCESS_DENIED means the process exists
      return tmp_error == 5
    try:
      tmp_exit_code = ctypes.c_ulong()
      if tmp_kernel32.GetExitCodeProcess(
          tmp_handle, ctypes.byref(tmp_exit_code)
      ):
        # STILL_ACTIVE
        return tmp_exit_code.value == 259
      return True
    finally:
      tmp_kernel32.CloseHandle(tmp_handle)
  try:
    os.kill(pid, 0)
  except ProcessLookupError:
    return False
  except PermissionError:
    return True
  except OSError:
    return False
  return True


def is_lock_stale(
    info: LockInfo,
    now: float | None = None,
    stale_seconds: float = LOCK_STALE_SECONDS,
    current_hostname: str | None = None,
) -> bool:
  """Tells whether an existing lock came from a dead or timed-out process.

  Args:
    info: Parsed lock metadata.
    now: Current epoch timestamp; defaults to ``time.time()``.
    stale_seconds: Maximum allowed heartbeat age in seconds.
    current_hostname: Current hostname; defaults to ``socket.gethostname()``.

  Returns:
    True if the lock is stale and safe to reclaim.
  """
  tmp_now = time.time() if now is None else now
  if tmp_now - info.heartbeat > stale_seconds:
    return True
  tmp_host = (
      socket.gethostname() if current_hostname is None else current_hostname
  )
  if info.hostname == tmp_host and not is_pid_alive(info.pid):
    return True
  return False


def _read_lock_info(lock_path: pathlib.Path) -> LockInfo | None:
  """Reads and parses ``lock_path``, returning None when missing or corrupt.

  Args:
    lock_path: Path to a ``.lock`` file.

  Returns:
    Parsed ``LockInfo`` or None when missing or unreadable.
  """
  try:
    tmp_raw = lock_path.read_text(encoding="utf-8")
    tmp_payload = json.loads(tmp_raw)
    if not isinstance(tmp_payload, dict):
      return None
    return LockInfo.from_dict(tmp_payload)
  except (OSError, ValueError):
    return None


def _write_lock_atomic(lock_path: pathlib.Path, info: LockInfo) -> None:
  """Atomically replaces ``lock_path`` with serialized ``info``.

  Args:
    lock_path: Target lock file path.
    info: Lock metadata to serialize.
  """
  lock_path.parent.mkdir(parents=True, exist_ok=True)
  tmp_descriptor, tmp_temp_name = tempfile.mkstemp(
      dir=str(lock_path.parent),
      prefix=f".{lock_path.stem}.",
      suffix=".tmp",
  )
  tmp_temp_path = pathlib.Path(tmp_temp_name)
  try:
    with os.fdopen(tmp_descriptor, "w", encoding="utf-8") as tmp_handle:
      json.dump(info.to_dict(), tmp_handle)
    os.replace(str(tmp_temp_path), str(lock_path))
  except Exception:
    tmp_temp_path.unlink(missing_ok=True)
    raise


def acquire_lock(
    project_dir: pathlib.Path,
    chat_id: str,
    owner_id: str,
    now: float | None = None,
    stale_seconds: float = LOCK_STALE_SECONDS,
) -> pathlib.Path:
  """Acquires an exclusive lock on ``chat_id`` for ``owner_id``.

  Clears stale or corrupted locks once before retrying.

  Args:
    project_dir: Project folder holding the chat.
    chat_id: Chat identifier to lock.
    owner_id: Owning ``ProjectLibrary`` instance identifier.
    now: Optional current epoch timestamp for testing.
    stale_seconds: Heartbeat timeout in seconds.

  Returns:
    Path to the acquired lock file.

  Raises:
    ChatLockError: Another active window holds the lock.
  """
  tmp_now = time.time() if now is None else now
  tmp_host = socket.gethostname()
  tmp_lock_path = lock_file_path(project_dir, chat_id)
  tmp_lock_path.parent.mkdir(parents=True, exist_ok=True)
  tmp_record = LockInfo(
      pid=os.getpid(),
      hostname=tmp_host,
      owner_id=owner_id,
      started_at=tmp_now,
      heartbeat=tmp_now,
  )
  for tmp_attempt in range(2):
    try:
      tmp_descriptor = os.open(
          str(tmp_lock_path),
          os.O_CREAT | os.O_EXCL | os.O_WRONLY,
      )
    except FileExistsError:
      tmp_existing = _read_lock_info(tmp_lock_path)
      if tmp_existing is not None and tmp_existing.owner_id == owner_id:
        _write_lock_atomic(
            tmp_lock_path,
            dataclasses.replace(tmp_existing, heartbeat=tmp_now),
        )
        return tmp_lock_path
      if tmp_existing is None or is_lock_stale(
          tmp_existing,
          now=tmp_now,
          stale_seconds=stale_seconds,
          current_hostname=tmp_host,
      ):
        if tmp_attempt == 0:
          tmp_lock_path.unlink(missing_ok=True)
          continue
      tmp_pid = None if tmp_existing is None else tmp_existing.pid
      tmp_owner_host = (
          None if tmp_existing is None else tmp_existing.hostname
      )
      raise ChatLockError(
          "This session is already open in another PyMOL+ window.",
          owner_pid=tmp_pid,
          owner_host=tmp_owner_host,
      )
    try:
      with os.fdopen(tmp_descriptor, "w", encoding="utf-8") as tmp_handle:
        json.dump(tmp_record.to_dict(), tmp_handle)
    except Exception:
      tmp_lock_path.unlink(missing_ok=True)
      raise
    return tmp_lock_path
  raise ChatLockError("This session is already open in another PyMOL+ window.")


def refresh_lock(
    project_dir: pathlib.Path,
    chat_id: str,
    owner_id: str,
    now: float | None = None,
) -> None:
  """Refreshes the heartbeat timestamp on a lock owned by ``owner_id``.

  Args:
    project_dir: Project folder holding the chat.
    chat_id: Locked chat identifier.
    owner_id: Owning ``ProjectLibrary`` instance identifier.
    now: Optional current epoch timestamp for testing.
  """
  tmp_now = time.time() if now is None else now
  tmp_lock_path = lock_file_path(project_dir, chat_id)
  tmp_existing = _read_lock_info(tmp_lock_path)
  if tmp_existing is None or tmp_existing.owner_id != owner_id:
    return
  _write_lock_atomic(
      tmp_lock_path,
      dataclasses.replace(tmp_existing, heartbeat=tmp_now),
  )


def release_lock(
    project_dir: pathlib.Path,
    chat_id: str,
    owner_id: str,
) -> None:
  """Removes the lock file for ``chat_id`` if it is owned by ``owner_id``.

  Args:
    project_dir: Project folder holding the chat.
    chat_id: Chat identifier to unlock.
    owner_id: Owning ``ProjectLibrary`` instance identifier.
  """
  tmp_lock_path = lock_file_path(project_dir, chat_id)
  tmp_existing = _read_lock_info(tmp_lock_path)
  if tmp_existing is not None and tmp_existing.owner_id != owner_id:
    return
  tmp_lock_path.unlink(missing_ok=True)


def is_locked_by_other(
    project_dir: pathlib.Path,
    chat_id: str,
    owner_id: str,
    now: float | None = None,
    stale_seconds: float = LOCK_STALE_SECONDS,
) -> bool:
  """Tells whether ``chat_id`` holds a live lock owned by another instance.

  Args:
    project_dir: Project folder holding the chat.
    chat_id: Chat identifier to check.
    owner_id: Current ``ProjectLibrary`` instance identifier.
    now: Optional current epoch timestamp for testing.
    stale_seconds: Heartbeat timeout in seconds.

  Returns:
    True when another active window holds the lock.
  """
  tmp_lock_path = lock_file_path(project_dir, chat_id)
  if not tmp_lock_path.exists():
    return False
  tmp_existing = _read_lock_info(tmp_lock_path)
  if tmp_existing is None:
    return False
  if tmp_existing.owner_id == owner_id:
    return False
  return not is_lock_stale(
      tmp_existing,
      now=now,
      stale_seconds=stale_seconds,
  )


def any_locked_by_other(
    library_root: pathlib.Path,
    owner_id: str,
    now: float | None = None,
    stale_seconds: float = LOCK_STALE_SECONDS,
) -> bool:
  """Tells whether any project in ``library_root`` has a live external lock.

  Args:
    library_root: Library root folder containing project folders.
    owner_id: Current ``ProjectLibrary`` instance identifier.
    now: Optional current epoch timestamp for testing.
    stale_seconds: Heartbeat timeout in seconds.

  Returns:
    True if at least one chat in any project is locked by another instance.
  """
  if not library_root.is_dir():
    return False
  for tmp_entry in library_root.iterdir():
    if not tmp_entry.is_dir() or tmp_entry.name.startswith("."):
      continue
    tmp_locks_dir = tmp_entry / LOCKS_DIR_NAME
    if not tmp_locks_dir.is_dir():
      continue
    for tmp_lock_file in tmp_locks_dir.glob("*.lock"):
      if is_locked_by_other(
          tmp_entry,
          tmp_lock_file.stem,
          owner_id,
          now=now,
          stale_seconds=stale_seconds,
      ):
        return True
  return False
