# SPDX-License-Identifier: BSD-3-Clause
"""Tests for installing the pymol-mcp command and its menu action."""

import json
import os
import pathlib
import sys
import types

import pytest

from pymol3 import _live_dialogs
from pymol3 import _live_manager
from pymol3 import _mcp_install
from tests.pymol3_ui import qt_binding

_POSIX_ONLY = pytest.mark.skipif(
    sys.platform == "win32", reason="a symbolic link in ~/.local/bin"
)
"""Marks the tests of the macOS and Linux install."""


def _make_app(root: pathlib.Path, name: str = "pymol-mcp") -> pathlib.Path:
  """Lays out an app folder with a pymol-mcp launcher in its bin/ folder.

  Args:
    root: The app folder to make.
    name: The launcher's file name.

  Returns:
    The launcher.
  """
  tmp_launcher = root / "bin" / name
  tmp_launcher.parent.mkdir(parents=True)
  tmp_launcher.write_text("launcher")
  tmp_launcher.chmod(0o755)
  return tmp_launcher


class _FakeRegistry(types.ModuleType):
  """Stands in for ``winreg``: one user environment with a Path value."""

  HKEY_CURRENT_USER = "HKCU"
  """The user's hive."""

  KEY_READ = 1
  """Read access."""

  KEY_WRITE = 2
  """Write access."""

  REG_SZ = 1
  """A plain string value."""

  REG_EXPAND_SZ = 2
  """A string value with %VARIABLES%."""

  def __init__(self, path: str | None) -> None:
    """Starts with the given Path value.

    Args:
      path: The user's Path, or None when it has none.
    """
    super().__init__("winreg")
    self.values = {} if path is None else {"Path": (path, self.REG_EXPAND_SZ)}
    """The Environment key's values, as value and type."""

    self.writes = 0
    """How often a value was written."""

  def OpenKey(self, hive, name, reserved=0, access=1):
    """Opens the Environment key.

    Args:
      hive: The hive.
      name: The key's name.
      reserved: Unused.
      access: The access asked for.

    Returns:
      A handle that is its own context manager.
    """
    assert (hive, name) == (self.HKEY_CURRENT_USER, "Environment")
    return self

  def __enter__(self):
    """Enters the key's context.

    Returns:
      The handle.
    """
    return self

  def __exit__(self, *exception_info) -> None:
    """Closes the key.

    Args:
      *exception_info: The exception that ended the context, if any.
    """

  def QueryValueEx(self, key, name):
    """Reads a value.

    Args:
      key: The open key.
      name: The value's name.

    Returns:
      The value and its type.

    Raises:
      FileNotFoundError: The value does not exist.
    """
    if name not in self.values:
      raise FileNotFoundError(name)
    return self.values[name]

  def SetValueEx(self, key, name, reserved, kind, value) -> None:
    """Writes a value.

    Args:
      key: The open key.
      name: The value's name.
      reserved: Unused.
      kind: The value's type.
      value: The value.
    """
    self.values[name] = (value, kind)
    self.writes += 1


@_POSIX_ONLY
def test_install_links_into_local_bin(tmp_path, monkeypatch):
  """The command becomes a link in ~/.local/bin to the app's launcher.

  Args:
    tmp_path: Holds the app and the home folder.
    monkeypatch: Points PYMOL_APP_ROOT and PATH at them.
  """
  tmp_launcher = _make_app(tmp_path / "app")
  tmp_home = tmp_path / "home"
  monkeypatch.setenv("PYMOL_APP_ROOT", str(tmp_path / "app"))
  monkeypatch.setenv("PATH", str(tmp_home / ".local" / "bin"))

  tmp_result = _mcp_install.install(tmp_home)

  tmp_link = tmp_home / ".local" / "bin" / "pymol-mcp"
  assert tmp_link.is_symlink()
  assert tmp_link.resolve() == tmp_launcher.resolve()
  assert tmp_result.command == tmp_link
  assert tmp_result.on_path
  assert str(tmp_link) in tmp_result.message


@_POSIX_ONLY
def test_install_replaces_stale_link(tmp_path, monkeypatch):
  """A link to another PyMOL+ is replaced; ~/.local/bin off PATH is said.

  Args:
    tmp_path: Holds the apps and the home folder.
    monkeypatch: Points PYMOL_APP_ROOT and PATH at them.
  """
  tmp_old = _make_app(tmp_path / "old")
  tmp_new = _make_app(tmp_path / "new")
  tmp_home = tmp_path / "home"
  tmp_link = tmp_home / ".local" / "bin" / "pymol-mcp"
  tmp_link.parent.mkdir(parents=True)
  tmp_link.symlink_to(tmp_old)
  monkeypatch.setenv("PYMOL_APP_ROOT", str(tmp_path / "new"))
  monkeypatch.setenv("PATH", "/usr/bin")

  tmp_result = _mcp_install.install(tmp_home)

  assert tmp_link.resolve() == tmp_new.resolve()
  assert not tmp_result.on_path
  assert "PATH" in tmp_result.message


@_POSIX_ONLY
def test_install_keeps_foreign_file(tmp_path, monkeypatch):
  """A file that is no link is left alone, and the install says why.

  Args:
    tmp_path: Holds the app and the home folder.
    monkeypatch: Points PYMOL_APP_ROOT at the app.
  """
  _make_app(tmp_path / "app")
  tmp_home = tmp_path / "home"
  tmp_file = tmp_home / ".local" / "bin" / "pymol-mcp"
  tmp_file.parent.mkdir(parents=True)
  tmp_file.write_text("someone else's")
  monkeypatch.setenv("PYMOL_APP_ROOT", str(tmp_path / "app"))

  with pytest.raises(_mcp_install.InstallError, match="not a link"):
    _mcp_install.install(tmp_home)

  assert tmp_file.read_text() == "someone else's"


def test_install_without_launcher(tmp_path, monkeypatch):
  """Without a pymol-mcp anywhere the install explains what is missing.

  Args:
    tmp_path: An empty app folder.
    monkeypatch: Points PYMOL_APP_ROOT and PATH at nothing.
  """
  monkeypatch.setenv("PYMOL_APP_ROOT", str(tmp_path))
  monkeypatch.setenv("PATH", str(tmp_path))

  assert _mcp_install.launcher_path() is None
  with pytest.raises(_mcp_install.InstallError, match="mcp"):
    _mcp_install.install(tmp_path / "home")


def test_install_windows_path_no_duplicate(tmp_path, monkeypatch):
  """On Windows the bin folder joins the user's Path once, expandable.

  Args:
    tmp_path: Holds the app.
    monkeypatch: Fakes Windows and its registry.
  """
  tmp_launcher = _make_app(tmp_path / "app", "pymol-mcp.exe")
  tmp_registry = _FakeRegistry(r"%USERPROFILE%\bin")
  monkeypatch.setitem(sys.modules, "winreg", tmp_registry)
  monkeypatch.setattr(sys, "platform", "win32")
  monkeypatch.setenv("PYMOL_APP_ROOT", str(tmp_path / "app"))
  monkeypatch.setenv("PATH", "")

  tmp_first = _mcp_install.install()
  tmp_second = _mcp_install.install()

  tmp_value, tmp_kind = tmp_registry.values["Path"]
  assert tmp_value == rf"%USERPROFILE%\bin;{tmp_launcher.parent}"
  assert tmp_kind == tmp_registry.REG_EXPAND_SZ
  assert tmp_registry.writes == 1
  assert tmp_first.command == tmp_launcher
  assert not tmp_first.on_path
  assert tmp_second.command == tmp_launcher


def test_install_windows_without_path_value(tmp_path, monkeypatch):
  """A user without a Path value of their own gets one.

  Args:
    tmp_path: Holds the app.
    monkeypatch: Fakes Windows and its registry.
  """
  tmp_launcher = _make_app(tmp_path / "app", "pymol-mcp.exe")
  tmp_registry = _FakeRegistry(None)
  monkeypatch.setitem(sys.modules, "winreg", tmp_registry)
  monkeypatch.setattr(sys, "platform", "win32")
  monkeypatch.setenv("PYMOL_APP_ROOT", str(tmp_path / "app"))
  monkeypatch.setenv("PATH", str(tmp_launcher.parent))

  tmp_result = _mcp_install.install()

  assert tmp_registry.values["Path"][0] == str(tmp_launcher.parent)
  assert tmp_result.on_path


def test_desktop_config_uses_absolute_path(tmp_path, monkeypatch):
  """Claude Desktop's configuration names the command by absolute path.

  Args:
    tmp_path: The working folder.
    monkeypatch: Changes into it.
  """
  monkeypatch.chdir(tmp_path)

  tmp_config = json.loads(
      _mcp_install.claude_desktop_config(pathlib.Path("bin", "pymol-mcp"))
  )

  tmp_command = tmp_config["mcpServers"]["pymol-plus"]["command"]
  assert os.path.isabs(tmp_command)
  assert pathlib.Path(tmp_command) == tmp_path / "bin" / "pymol-mcp"


@_POSIX_ONLY
def test_install_action_shows_result(window, tmp_path, monkeypatch):
  """The Plugin menu installs the command and offers the configuration.

  Args:
    window: PyMOL's main window.
    tmp_path: Holds the app and the home folder.
    monkeypatch: Points PYMOL_APP_ROOT, HOME and PATH at them.
  """
  _make_app(tmp_path / "app")
  monkeypatch.setenv("PYMOL_APP_ROOT", str(tmp_path / "app"))
  monkeypatch.setenv("HOME", str(tmp_path / "home"))
  monkeypatch.setenv("PATH", "/usr/bin")
  tmp_manager = _live_manager.install(window)
  tmp_manager.add_menu_entries()
  tmp_qt = qt_binding.import_qt()
  tmp_action = window.findChild(
      tmp_qt.QtGui.QAction, _live_manager.INSTALL_ACTION_NAME
  )

  tmp_action.trigger()

  tmp_dialog = window.findChild(
      _live_dialogs.InstallResultDialog, _live_dialogs.INSTALL_RESULT_NAME
  )
  tmp_link = tmp_path / "home" / ".local" / "bin" / "pymol-mcp"
  assert tmp_link.is_symlink()
  assert str(tmp_link) in tmp_dialog.lbl_message.text()
  tmp_dialog.btn_copy.click()
  tmp_clipboard = tmp_qt.QtWidgets.QApplication.clipboard().text()
  assert json.loads(tmp_clipboard)["mcpServers"]["pymol-plus"]["command"] == (
      str(tmp_link)
  )
  assert tmp_dialog.btn_copy.text() == "Copied"
  tmp_dialog.btn_close.click()


def test_install_failure_shows_message(window, monkeypatch):
  """A failed install is reported in the modern message dialog.

  Args:
    window: PyMOL's main window.
    monkeypatch: Makes the install fail.
  """

  def _fail():
    """Fails as an app without its launcher does.

    Raises:
      InstallError: Always.
    """
    raise _mcp_install.InstallError("no pymol-mcp launcher")

  monkeypatch.setattr(_mcp_install, "install", _fail)
  tmp_manager = _live_manager.install(window)
  tmp_manager.add_menu_entries()
  tmp_qt = qt_binding.import_qt()
  tmp_action = window.findChild(
      tmp_qt.QtGui.QAction, _live_manager.INSTALL_ACTION_NAME
  )

  tmp_action.trigger()

  tmp_dialog = window.findChild(
      _live_dialogs.LiveMessageDialog, _live_dialogs.MESSAGE_NAME
  )
  assert tmp_dialog.lbl_heading.text() == (
      "The pymol-mcp command could not be installed."
  )
  assert "no pymol-mcp launcher" in tmp_dialog.lbl_message.text()
  tmp_dialog.btn_close.click()


@_POSIX_ONLY
def test_posix_install_relink_self_and_existing_regular_target(
    monkeypatch, tmp_path
):
  """Re-running install when pymol-mcp resolves to ~/.local/bin works cleanly.

  Args:
    monkeypatch: Sets HOME and PATH.
    tmp_path: Holds the fake home and app directories.
  """
  tmp_home = tmp_path / "home"
  tmp_bin = tmp_home / ".local" / "bin"
  tmp_bin.mkdir(parents=True)
  monkeypatch.setenv("HOME", str(tmp_home))
  monkeypatch.setenv("PATH", str(tmp_bin))
  monkeypatch.delenv("PYMOL_APP_ROOT", raising=False)
  monkeypatch.setattr(_mcp_install.sys, "platform", "linux")

  tmp_real_launcher = _make_app(tmp_path / "app")
  tmp_link = tmp_bin / _mcp_install.COMMAND_NAME
  tmp_link.symlink_to(tmp_real_launcher)
  tmp_result = _mcp_install.install()
  assert tmp_result.command == tmp_link
  assert tmp_link.resolve() == tmp_real_launcher.resolve()

  tmp_link.unlink()
  tmp_link.write_text("#!/bin/sh\n", encoding="utf-8")
  tmp_link.chmod(0o755)
  tmp_regular_result = _mcp_install.install()
  assert tmp_regular_result.command == tmp_link
  assert tmp_link.is_file() and not tmp_link.is_symlink()
