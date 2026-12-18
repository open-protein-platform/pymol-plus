# SPDX-License-Identifier: BSD-3-Clause
"""Where a live PyMOL+ tells Claude's MCP server how to reach its bridge.

Each PyMOL+ whose live mode is on writes one discovery file, named after
its process id, into a folder only the user can open. The file holds the
bridge's port and token, so reading it is what lets a program connect;
the folder and file are therefore created for the user alone. Files left
behind by a process that ended are deleted when the folder is listed.

The folder is, unless ``PYMOL_MCP_DISCOVERY_DIR`` names another one:

- Linux: ``$XDG_RUNTIME_DIR/pymol-plus``, else
  ``~/.cache/PyMOL-Open-Source/mcp``;
- macOS: ``~/Library/Caches/PyMOL-Open-Source/mcp``;
- Windows: ``%LOCALAPPDATA%\\PyMOL-Open-Source\\mcp``, inside the user's
  profile, which other users cannot read.
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
import pathlib
import secrets
import sys
from collections.abc import Mapping

ENVIRONMENT_VARIABLE = "PYMOL_MCP_DISCOVERY_DIR"
"""Names another discovery folder, for tests and unusual setups."""

_APP_FOLDER = "PyMOL-Open-Source"
"""The app's folder name in the per-user locations."""


def discovery_folder() -> pathlib.Path:
  """Gives the discovery folder, creating it for the user alone.

  Returns:
    The folder.

  Raises:
    OSError: The folder cannot be created.
  """
  tmp_override = os.environ.get(ENVIRONMENT_VARIABLE)
  if tmp_override:
    tmp_folder = pathlib.Path(tmp_override)
  elif sys.platform == "win32":
    tmp_base = os.environ.get("LOCALAPPDATA") or str(
        pathlib.Path.home() / "AppData" / "Local"
    )
    tmp_folder = pathlib.Path(tmp_base) / _APP_FOLDER / "mcp"
  elif sys.platform == "darwin":
    tmp_folder = (
        pathlib.Path.home() / "Library" / "Caches" / _APP_FOLDER / "mcp"
    )
  else:
    tmp_runtime = os.environ.get("XDG_RUNTIME_DIR")
    if tmp_runtime and os.path.isabs(tmp_runtime):
      tmp_folder = pathlib.Path(tmp_runtime) / "pymol-plus"
    else:
      tmp_folder = pathlib.Path.home() / ".cache" / _APP_FOLDER / "mcp"
  tmp_folder.mkdir(mode=0o700, parents=True, exist_ok=True)
  if sys.platform != "win32":
    # mkdir leaves an existing folder's mode as it is.
    os.chmod(tmp_folder, 0o700)
  return tmp_folder


def new_token() -> str:
  """Makes a new random token for one bridge.

  Returns:
    The token, 43 URL-safe characters.
  """
  return secrets.token_urlsafe(32)


def write_instance(info: Mapping[str, object]) -> pathlib.Path:
  """Writes a bridge's discovery file, readable by the user alone.

  The file is written under a temporary name and renamed into place, so a
  reader never sees half of it.

  Args:
    info: The instance's information; its ``pid`` names the file.

  Returns:
    The file.

  Raises:
    OSError: The file cannot be written.
  """
  tmp_folder = discovery_folder()
  tmp_target = tmp_folder / f"{int(info['pid'])}.json"
  tmp_partial = tmp_folder / f".{tmp_target.name}.{secrets.token_hex(4)}"
  tmp_descriptor = os.open(
      tmp_partial, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600
  )
  with os.fdopen(tmp_descriptor, "w", encoding="utf-8") as tmp_file:
    json.dump(dict(info), tmp_file)
  os.replace(tmp_partial, tmp_target)
  return tmp_target


def remove_instance(pid: int) -> None:
  """Deletes a bridge's discovery file, if it is there.

  Args:
    pid: The process id that names the file.
  """
  with contextlib.suppress(OSError):
    (discovery_folder() / f"{pid}.json").unlink()


def list_instances() -> list[dict[str, object]]:
  """Lists the bridges of running processes, newest first.

  Files of processes that ended are deleted; files that hold no instance
  are skipped.

  Returns:
    Each instance's information.
  """
  tmp_instances = []
  try:
    tmp_paths = sorted(discovery_folder().glob("*.json"))
  except OSError:
    return []
  for tmp_path in tmp_paths:
    try:
      tmp_instance = json.loads(tmp_path.read_text(encoding="utf-8"))
      tmp_pid = int(tmp_instance["pid"])
      float(tmp_instance["started"])
    except (OSError, ValueError, TypeError, KeyError):
      continue
    if not _process_alive(tmp_pid):
      with contextlib.suppress(OSError):
        tmp_path.unlink()
      continue
    tmp_instances.append(tmp_instance)
  tmp_instances.sort(key=lambda tmp_instance: float(tmp_instance["started"]))
  tmp_instances.reverse()
  return tmp_instances


def _process_alive(pid: int) -> bool:
  """Tells whether a process with this id is running.

  Args:
    pid: The process id.

  Returns:
    True while it runs, or when this cannot be told.
  """
  if pid <= 0:
    return False
  if sys.platform == "win32":
    return _windows_process_alive(pid)
  try:
    os.kill(pid, 0)
  except ProcessLookupError:
    return False
  except PermissionError:
    # Another user's process: running, though not ours to reach.
    return True
  return True


def _windows_process_alive(pid: int) -> bool:
  """Tells whether a Windows process with this id is still running.

  Args:
    pid: The process id.

  Returns:
    True while it runs.
  """
  tmp_query_limited_information = 0x1000
  tmp_still_active = 259
  tmp_kernel = ctypes.windll.kernel32
  if hasattr(tmp_kernel.OpenProcess, "argtypes"):
    tmp_kernel.OpenProcess.argtypes = [
        ctypes.c_uint32,
        ctypes.c_int,
        ctypes.c_uint32,
    ]
    tmp_kernel.OpenProcess.restype = ctypes.c_void_p
    tmp_kernel.GetExitCodeProcess.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint32),
    ]
    tmp_kernel.GetExitCodeProcess.restype = ctypes.c_int
    tmp_kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    tmp_kernel.CloseHandle.restype = ctypes.c_int
  tmp_handle = tmp_kernel.OpenProcess(
      tmp_query_limited_information, False, pid
  )
  if not tmp_handle:
    return False
  try:
    tmp_code = ctypes.c_uint32()
    if not tmp_kernel.GetExitCodeProcess(tmp_handle, ctypes.byref(tmp_code)):
      return True
    return tmp_code.value == tmp_still_active
  finally:
    tmp_kernel.CloseHandle(tmp_handle)
