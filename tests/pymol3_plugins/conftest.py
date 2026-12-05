# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Opt-in Qt and isolated plugin-system fixtures for Plugin Manager tests."""

from __future__ import annotations

import os
import pathlib
import sys

import pytest

import pymol.cmd
import pymol.gui
import pymol.plugins
from pmg_qt import mimic_pmg_tk
from pmg_tk import startup
from pymol3._plugins import registry
from pymol3._plugins import service
from pymol3._plugins import tracker
from tests.pymol3_ui import qt_binding

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_APPLICATION: list[object] = []
"""Session-lifetime QApplication instance."""


@pytest.fixture
def isolated_plugin_gui(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
):
  """Provides a shown QMainWindow with PyMOL's Plugin menus and service.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.

  Yields:
    Mapping with window, service, registry, tracker,
    plugins_dir, and settings_path.
  """
  tmp_qt = qt_binding.import_qt()
  if tmp_qt.QtWidgets.QApplication.instance() is None:
    _APPLICATION.append(tmp_qt.QtWidgets.QApplication(["pymol3-plugin-gui"]))

  tmp_window = tmp_qt.QtWidgets.QMainWindow()
  tmp_window.setCentralWidget(tmp_qt.QtWidgets.QWidget())
  tmp_bar = tmp_window.menuBar()
  tmp_plugin_qt = tmp_bar.addMenu("Plugin")
  tmp_legacy = tmp_plugin_qt.addMenu("Legacy Plugins")
  tmp_window.menudict = {
      "": tmp_bar,
      "Display": tmp_bar.addMenu("Display"),
      "PluginQt": tmp_plugin_qt,
      "Plugin": tmp_legacy,
  }
  tmp_pmgapp = mimic_pmg_tk.PMGApp()
  tmp_pmgapp.menuBar = mimic_pmg_tk.PmwMenuBar(tmp_window.menudict)

  tmp_home = tmp_path / "home"
  tmp_home.mkdir(parents=True, exist_ok=True)
  monkeypatch.setenv("HOME", str(tmp_home))
  monkeypatch.setenv("USERPROFILE", str(tmp_home))
  monkeypatch.setenv("LOCALAPPDATA", str(tmp_home / "AppData" / "Local"))
  monkeypatch.setenv("APPDATA", str(tmp_home / "AppData" / "Roaming"))
  monkeypatch.setenv("XDG_DATA_HOME", str(tmp_home / ".local" / "share"))
  monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_home / ".cache"))

  tmp_plugins_dir = tmp_path / "pymol_plus_plugins"
  tmp_rc = tmp_path / "pymolpluginsrc.py"
  tmp_settings_ini = tmp_path / "settings.ini"

  monkeypatch.setattr(pymol.gui, "get_qtwindow", lambda: tmp_window)
  monkeypatch.setattr(
      pymol.plugins.legacysupport, "get_pmgapp", lambda: tmp_pmgapp
  )
  monkeypatch.setattr(pymol.plugins, "get_pmgapp", lambda: tmp_pmgapp)
  monkeypatch.setattr(pymol.plugins, "HAVE_QT", True)
  monkeypatch.setattr(pymol.plugins, "PYMOLPLUGINSRC", str(tmp_rc))
  monkeypatch.setattr(pymol.plugins, "plugins", {})
  monkeypatch.setattr(pymol.plugins, "autoload", {})
  monkeypatch.setattr(
      startup,
      "__path__",
      list(startup.__path__[-pymol.plugins.N_NON_USER_PATHS :]),
  )

  tmp_reg = registry.PluginRegistry(
      tmp_path / "plugins_registry.json",
      default_plugins_dir=tmp_plugins_dir,
  )
  tmp_tracker = tracker.PluginTracker()
  tmp_tracker.install_hooks(tmp_reg)
  tmp_svc = service.PluginService(
      plugin_registry=tmp_reg, plugin_tracker=tmp_tracker
  )

  yield {
      "window": tmp_window,
      "service": tmp_svc,
      "registry": tmp_reg,
      "tracker": tmp_tracker,
      "plugins_dir": tmp_plugins_dir,
      "settings_path": tmp_settings_ini,
  }

  tmp_tracker.uninstall_hooks()
  for tmp_mod_name in list(sys.modules):
    if tmp_mod_name.startswith("pmg_tk.startup."):
      sys.modules.pop(tmp_mod_name, None)
  tmp_window.close()
  tmp_window.deleteLater()
