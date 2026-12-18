# SPDX-License-Identifier: BSD-3-Clause
"""Puts the pymol-mcp command on the user's PATH, for Claude to start.

The app ships pymol-mcp in its ``bin`` folder; a pip install has it as a
console script. On macOS and Linux the command becomes a link in
``~/.local/bin``; on Windows the ``bin`` folder joins the user's Path in
the registry. Claude Desktop starts its servers without the shell's PATH,
so it gets the command's absolute path in its configuration instead.
"""

from __future__ import annotations

import ctypes
import dataclasses
import importlib
import json
import ntpath
import os
import pathlib
import shutil
import sys
from collections.abc import Callable

COMMAND_NAME = "pymol-mcp"
"""The command's name, without the Windows ending."""

SERVER_NAME = "pymol-plus"
"""The server's name in Claude Desktop's configuration."""

_HWND_BROADCAST = 0xFFFF
"""Sends a window message to every top-level window."""

_WM_SETTINGCHANGE = 0x001A
"""Tells windows that a setting, here the environment, changed."""

_SMTO_ABORTIFHUNG = 0x0002
"""Skips windows that do not answer."""

_BROADCAST_TIMEOUT_MS = 5000
"""How long each window may take to answer the broadcast."""


class InstallError(Exception):
  """The command cannot be installed; the message says why."""


@dataclasses.dataclass(frozen=True)
class InstallResult:
  """What an install did."""

  command: pathlib.Path
  """The command Claude can start: the link, or the launcher on Windows."""

  on_path: bool
  """Whether its folder is on the PATH this app was started with."""

  message: str
  """What the user is told."""


def launcher_path() -> pathlib.Path | None:
  """Finds pymol-mcp: the app's own, else a pip install's.

  Returns:
    The launcher, or None when there is none.
  """
  tmp_name = COMMAND_NAME + (".exe" if sys.platform == "win32" else "")
  tmp_root = os.environ.get("PYMOL_APP_ROOT", "").strip()
  if tmp_root:
    tmp_candidate = pathlib.Path(tmp_root, "bin", tmp_name)
    if tmp_candidate.is_file():
      return tmp_candidate
  tmp_found = shutil.which(COMMAND_NAME)
  return pathlib.Path(tmp_found) if tmp_found else None


def install(target_home: pathlib.Path | None = None) -> InstallResult:
  """Puts pymol-mcp on the user's PATH.

  Args:
    target_home: The home folder that holds ``.local/bin``; the user's
      own when None. Windows ignores it.

  Returns:
    What was done.

  Raises:
    InstallError: There is no pymol-mcp, or another file holds its place.
    OSError: The link or the registry cannot be written.
  """
  tmp_launcher = launcher_path()
  if tmp_launcher is None:
    raise InstallError(
        "No pymol-mcp was found: the app ships it in its bin folder, and"
        ' pip installs it with "pymol-open-source-whl[mcp]".'
    )
  if sys.platform == "win32":
    return _install_windows(tmp_launcher)
  return _install_posix(
      tmp_launcher, target_home if target_home else pathlib.Path.home()
  )


def claude_desktop_config(command: pathlib.Path) -> str:
  """Writes Claude Desktop's configuration for the server.

  Args:
    command: The pymol-mcp command; relative paths are made absolute.

  Returns:
    The JSON for ``claude_desktop_config.json``.
  """
  tmp_config = {
      "mcpServers": {SERVER_NAME: {"command": str(command.absolute())}}
  }
  return json.dumps(tmp_config, indent=2)


def _install_posix(
    launcher: pathlib.Path, home: pathlib.Path
) -> InstallResult:
  """Links ``~/.local/bin/pymol-mcp`` to the launcher.

  A link there, to another PyMOL+ or a dangling one, is replaced.

  Args:
    launcher: The launcher.
    home: The home folder.

  Returns:
    What was done.

  Raises:
    InstallError: A file that is not a link holds the command's place.
  """
  tmp_folder = home / ".local" / "bin"
  tmp_link = tmp_folder / COMMAND_NAME
  tmp_folder.mkdir(parents=True, exist_ok=True)
  tmp_target = launcher.resolve()
  tmp_already_here = False
  if tmp_link.is_symlink():
    tmp_link.unlink()
  elif tmp_link.exists():
    if tmp_link.resolve() == tmp_target:
      tmp_already_here = True
    else:
      raise InstallError(
          f"{tmp_link} exists and is not a link; remove it, then install"
          " again."
      )
  if not tmp_already_here:
    tmp_link.symlink_to(tmp_target)
  tmp_on_path = _on_path(tmp_folder, os.pathsep, os.path.realpath)
  tmp_parts = [f"pymol-mcp is installed as {tmp_link}."]
  if tmp_on_path:
    tmp_parts.append("Claude Code finds it on your PATH.")
  else:
    tmp_parts.append(
        f"{tmp_folder} is not on your PATH yet: add it in your shell's"
        " profile, then start Claude Code anew."
    )
  if sys.platform == "darwin":
    tmp_parts.append(
        "Claude Desktop does not read ~/.local/bin: copy its configuration"
        " and add it to Claude Desktop's claude_desktop_config.json."
    )
  return InstallResult(tmp_link, tmp_on_path, " ".join(tmp_parts))


def _install_windows(launcher: pathlib.Path) -> InstallResult:
  """Adds the launcher's folder to the user's Path in the registry.

  The value stays expandable (``%USERPROFILE%`` and the like); the folder
  is added only once. Running programs hear of the change.

  Args:
    launcher: The launcher.

  Returns:
    What was done.
  """
  tmp_registry = importlib.import_module("winreg")
  tmp_folder = str(launcher.parent)
  with tmp_registry.OpenKey(
      tmp_registry.HKEY_CURRENT_USER,
      "Environment",
      0,
      tmp_registry.KEY_READ | tmp_registry.KEY_WRITE,
  ) as tmp_key:
    try:
      tmp_value, _kind = tmp_registry.QueryValueEx(tmp_key, "Path")
    except FileNotFoundError:
      tmp_value = ""
    tmp_entries = [tmp_entry for tmp_entry in tmp_value.split(";") if tmp_entry]
    tmp_known = _windows_key(tmp_folder) in map(_windows_key, tmp_entries)
    if not tmp_known:
      tmp_registry.SetValueEx(
          tmp_key,
          "Path",
          0,
          tmp_registry.REG_EXPAND_SZ,
          ";".join(tmp_entries + [tmp_folder]),
      )
  if not tmp_known:
    _broadcast_environment_change()
  tmp_on_path = _on_path(pathlib.Path(tmp_folder), ";", _windows_key)
  tmp_parts = [
      f"{tmp_folder} was already on your user Path."
      if tmp_known
      else f"{tmp_folder} is on your user Path now."
  ]
  if not tmp_on_path:
    tmp_parts.append(
        "Programs started from now on find pymol-mcp: start Claude Code or"
        " Claude Desktop anew if they are open."
    )
  return InstallResult(launcher, tmp_on_path, " ".join(tmp_parts))


def _windows_key(path: str) -> str:
  """Gives the form in which Windows compares two Path entries.

  Args:
    path: A Path entry.

  Returns:
    The entry without case, trailing separators or ``..`` parts.
  """
  return ntpath.normcase(ntpath.normpath(path.strip())).rstrip("\\")


def _on_path(
    folder: pathlib.Path, separator: str, key: Callable[[str], str]
) -> bool:
  """Tells whether a folder is on the PATH this process was started with.

  Args:
    folder: The folder.
    separator: What separates PATH's entries.
    key: Gives the form in which two entries are compared.

  Returns:
    Whether an entry names the folder.
  """
  tmp_entries = os.environ.get("PATH", "").split(separator)
  return key(str(folder)) in [
      key(tmp_entry) for tmp_entry in tmp_entries if tmp_entry
  ]


def _broadcast_environment_change() -> None:
  """Tells running Windows programs that the user's environment changed.

  Explorer then starts new programs with the new Path. Elsewhere, where
  ctypes has no ``windll``, it does nothing.
  """
  tmp_windll = getattr(ctypes, "windll", None)
  if tmp_windll is None:
    return
  tmp_result = ctypes.c_size_t()
  tmp_send = tmp_windll.user32.SendMessageTimeoutW
  if hasattr(tmp_send, "argtypes"):
    tmp_send.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_size_t,
        ctypes.c_wchar_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    tmp_send.restype = ctypes.c_ssize_t
  tmp_send(
      _HWND_BROADCAST,
      _WM_SETTINGCHANGE,
      0,
      "Environment",
      _SMTO_ABORTIFHUNG,
      _BROADCAST_TIMEOUT_MS,
      ctypes.byref(tmp_result),
  )
