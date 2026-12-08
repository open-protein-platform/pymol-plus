# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Integration tests for pymol3._plugins feature registration and GUI switch."""

from __future__ import annotations

import os
import pathlib
import subprocess
import sys

import pytest

import pymol.gui
from pymol3 import _plugins
from pymol3 import app
from tests.pymol3_ui import qt_binding

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

qt = qt_binding.import_qt()
"""Active Qt binding."""

_APPLICATION: list[object] = []
"""Session-lifetime QApplication instance."""


def test_import_pymol3_plugins_loads_no_qt_binding() -> None:
  """Importing pymol3._plugins imports zero Qt modules."""
  tmp_env = dict(os.environ)
  tmp_env["PYTHONPATH"] = os.pathsep.join(sys.path)
  tmp_result = subprocess.run(
      [
          sys.executable,
          "-c",
          "import sys, pymol3._plugins; "
          "sys.exit(any(name == 'pymol.Qt' or name.split('.')[0] in "
          "('PySide6', 'PyQt5', 'PyQt6', 'shiboken6') "
          "for name in sys.modules))",
      ],
      env=tmp_env,
      capture_output=True,
      text=True,
      check=False,
  )
  assert tmp_result.returncode == 0, tmp_result.stderr


def test_default_feature_modules_includes_plugin_manager() -> None:
  """pymol3.app.FEATURE_MODULES registers pymol3._plugins."""
  assert "pymol3._plugins" in app.FEATURE_MODULES


@pytest.mark.parametrize(
    ("style", "expect_replaced"),
    [(app.CLASSIC, False), (app.NEW, True)],
)
def test_plugin_manager_menu_takeover_respects_gui_style(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
    style: str,
    expect_replaced: bool,
) -> None:
  """Replaces Plugin -> Plugin Manager only in new GUI; classic stays intact.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
    style: Target GUI style (app.CLASSIC or app.NEW).
    expect_replaced: Whether the PyMOL+ action must replace PyMOL's.
  """
  if qt.QtWidgets.QApplication.instance() is None:
    _APPLICATION.append(qt.QtWidgets.QApplication(["pymol3-feature-tests"]))

  tmp_home = tmp_path / "home"
  tmp_home.mkdir(parents=True, exist_ok=True)
  monkeypatch.setenv("HOME", str(tmp_home))
  monkeypatch.setenv("USERPROFILE", str(tmp_home))
  monkeypatch.setenv("LOCALAPPDATA", str(tmp_home / "AppData" / "Local"))
  monkeypatch.setenv("APPDATA", str(tmp_home / "AppData" / "Roaming"))
  monkeypatch.setenv("XDG_DATA_HOME", str(tmp_home / ".local" / "share"))
  monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_home / ".cache"))

  tmp_store = str(tmp_path / "settings.ini")
  monkeypatch.setattr(app, "_state", app._State())
  monkeypatch.setattr(app, "FEATURE_MODULES", ())
  app.register(_plugins.FEATURE)
  monkeypatch.setattr(
      app,
      "_open_settings",
      lambda: qt.QtCore.QSettings(
          tmp_store, qt.QtCore.QSettings.Format.IniFormat
      ),
  )
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, style)

  tmp_window = qt.QtWidgets.QMainWindow()
  tmp_bar = tmp_window.menuBar()
  tmp_plugin_qt = tmp_bar.addMenu("Plugin")
  tmp_classic_calls = [0]
  tmp_original_action = tmp_plugin_qt.addAction(
      "Plugin Manager", lambda: tmp_classic_calls.__setitem__(0, 1)
  )
  tmp_plugin_qt.addSeparator()
  tmp_window.menudict = {
      "": tmp_bar,
      "Display": tmp_bar.addMenu("Display"),
      "PluginQt": tmp_plugin_qt,
  }
  monkeypatch.setattr(pymol.gui, "get_qtwindow", lambda: tmp_window)

  try:
    app.start(tmp_window)
    app.ready(tmp_window)

    tmp_actions = tmp_plugin_qt.actions()
    assert tmp_actions[0].text().replace("&", "") == "Plugin Manager"
    if not expect_replaced:
      assert tmp_actions[0] is tmp_original_action
      tmp_actions[0].trigger()
      assert tmp_classic_calls[0] == 1
      assert (
          getattr(tmp_window, "_pymol3_plugin_manager_controller", None)
          is None
      )
      return

    assert tmp_actions[0] is not tmp_original_action
    assert tmp_actions[0].objectName() == "pymol3_plugin_manager_action"
    tmp_actions[0].trigger()
    tmp_ctrl = getattr(tmp_window, "_pymol3_plugin_manager_controller", None)
    assert tmp_ctrl is not None
    assert tmp_ctrl.view.isVisible() is True
    assert tmp_classic_calls[0] == 0
    tmp_ctrl.cleanup()
    tmp_ctrl.view.close()
  finally:
    tmp_window.close()
    tmp_window.deleteLater()


def test_plugin_manager_action_replaced_again_after_reinitialize(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
) -> None:
  """Plugin -> Initialize Plugin System gets the PyMOL+ dialog back.

  Initializing the plugin system clears the Plugin menu and adds PyMOL's
  own Plugin Manager action again; the new GUI replaces it once more.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  if qt.QtWidgets.QApplication.instance() is None:
    _APPLICATION.append(qt.QtWidgets.QApplication(["pymol3-feature-tests"]))
  tmp_store = str(tmp_path / "settings.ini")
  monkeypatch.setattr(app, "_state", app._State())
  monkeypatch.setattr(app, "FEATURE_MODULES", ())
  monkeypatch.setattr(
      app,
      "_open_settings",
      lambda: qt.QtCore.QSettings(
          tmp_store, qt.QtCore.QSettings.Format.IniFormat
      ),
  )
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, app.NEW)
  app.register(_plugins.FEATURE)

  tmp_window = qt.QtWidgets.QMainWindow()
  tmp_bar = tmp_window.menuBar()
  tmp_plugin_qt = tmp_bar.addMenu("Plugin")
  tmp_plugin_qt.addAction("Plugin Manager")
  tmp_window.menudict = {
      "": tmp_bar,
      "Display": tmp_bar.addMenu("Display"),
      "PluginQt": tmp_plugin_qt,
  }
  monkeypatch.setattr(
      _plugins, "start", lambda _window: None, raising=True
  )
  try:
    app.start(tmp_window)
    app.ready(tmp_window)
    tmp_plugin_qt.clear()
    tmp_original_action = tmp_plugin_qt.addAction("Plugin Manager")
    app.plugins_initialized(tmp_window)

    tmp_actions = tmp_plugin_qt.actions()
    assert tmp_actions[0] is not tmp_original_action
    assert tmp_actions[0].objectName() == "pymol3_plugin_manager_action"
  finally:
    tmp_window.close()
    tmp_window.deleteLater()
