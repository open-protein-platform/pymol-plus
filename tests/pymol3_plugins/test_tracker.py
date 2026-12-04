# SPDX-License-Identifier: BSD-3-Clause
"""Tests for plugin load tracking, startup-path hooks, and live uninstall."""

from __future__ import annotations

import collections
import os
import pathlib
import sys
import types

import pytest

import pymol.cmd
import pymol.gui
import pymol.plugins
from pmg_qt import mimic_pmg_tk
from pmg_tk import startup
from pymol3 import ui
from pymol3._plugins import registry
from pymol3._plugins import tracker
from tests.pymol3_ui import qt_binding

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

qt = qt_binding.import_qt()
"""The active Qt binding."""

_APPLICATION: list[object] = []
"""Session-lifetime QApplication instance."""


def _ensure_qt_app() -> object:
  """Returns or creates the offscreen QApplication instance.

  Returns:
    Active ``QApplication`` instance.
  """
  tmp_app = qt.QtWidgets.QApplication.instance()
  if tmp_app is None:
    tmp_app = qt.QtWidgets.QApplication(["pymol3-plugin-tests"])
    _APPLICATION.append(tmp_app)
  return tmp_app


class _FakeWindow(qt.QtWidgets.QMainWindow):
  """Minimal QMainWindow with PyMOL's ``menudict`` and dock support."""

  def __init__(self) -> None:
    """Initializes menus matching ``PyMOLQtGUI.initializePlugins``."""
    super().__init__()
    self.setCentralWidget(qt.QtWidgets.QWidget())
    tmp_bar = self.menuBar()
    tmp_plugin_qt = tmp_bar.addMenu("Plugin")
    tmp_legacy = tmp_plugin_qt.addMenu("Legacy Plugins")
    self.menudict = {
        "": tmp_bar,
        "Display": tmp_bar.addMenu("Display"),
        "File": tmp_bar.addMenu("File"),
        "PluginQt": tmp_plugin_qt,
        "Plugin": tmp_legacy,
    }
    """Menu map matching ``PyMOLQtGUI.menudict``."""


@pytest.fixture
def plugin_env(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path):
  """Provides an isolated PyMOL plugin environment with hooks installed.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.

  Yields:
    Dictionary with ``window``, ``pmgapp``, ``plugins_dir``, ``rc_file``,
    ``registry``, and ``tracker``.
  """
  _ensure_qt_app()
  tmp_window = _FakeWindow()
  tmp_pmgapp = mimic_pmg_tk.PMGApp()
  tmp_pmgapp.menuBar = mimic_pmg_tk.PmwMenuBar(tmp_window.menudict)

  tmp_plugins_dir = tmp_path / "pymol_plus_plugins"
  tmp_plugins_dir.mkdir(parents=True)
  tmp_rc = tmp_path / "pymolpluginsrc.py"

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

  yield {
      "window": tmp_window,
      "pmgapp": tmp_pmgapp,
      "plugins_dir": tmp_plugins_dir,
      "rc_file": tmp_rc,
      "registry": tmp_reg,
      "tracker": tmp_tracker,
  }

  tmp_tracker.uninstall_hooks()
  for tmp_mod_name in list(sys.modules):
    if tmp_mod_name.startswith("pmg_tk.startup."):
      sys.modules.pop(tmp_mod_name, None)
  tmp_window.close()
  tmp_window.deleteLater()


def test_uninstall_removes_menus_commands_docks_and_reinstall_loads_new_code(
    plugin_env: dict[str, object],
) -> None:
  """Uninstalls cleanly without restart and reloads updated code on reinstall.

  Args:
    plugin_env: Isolated plugin environment fixture.
  """
  tmp_plugins_dir = plugin_env["plugins_dir"]
  tmp_window = plugin_env["window"]
  tmp_reg = plugin_env["registry"]
  tmp_tracker = plugin_env["tracker"]
  assert isinstance(tmp_plugins_dir, pathlib.Path)
  assert isinstance(tmp_window, _FakeWindow)
  assert isinstance(tmp_reg, registry.PluginRegistry)
  assert isinstance(tmp_tracker, tracker.PluginTracker)

  tmp_plug_dir = tmp_plugins_dir / "sample_tool"
  tmp_plug_dir.mkdir()
  tmp_init = tmp_plug_dir / "__init__.py"
  tmp_init.write_text(
      "from pymol import cmd\n"
      "from pymol import plugins\n"
      "from pymol.Qt import QtWidgets\n"
      "from pymol3 import ui\n"
      "UNINSTALLED = []\n"
      "def __init_plugin__(app=None):\n"
      "  plugins.addmenuitemqt('Sample|Run V1', lambda: None)\n"
      "  plugins.addmenuitem('Legacy Sample', lambda: None)\n"
      "  cmd.extend('sample_cmd_v1', lambda: 'v1')\n"
      "  ui.add_dock_panel(QtWidgets.QLabel('v1'), 'Sample', "
      "panel_id='sample_dock')\n"
      "def __uninstall_plugin__(app=None):\n"
      "  UNINSTALLED.append('v1')\n",
      encoding="utf-8",
  )

  tmp_mod_name = "pmg_tk.startup.sample_tool"
  pymol.plugins.startup.__path__.insert(0, str(tmp_plugins_dir))
  tmp_plugin = pymol.plugins.PluginInfo(
      "sample_tool", str(tmp_init), tmp_mod_name
  )
  assert tmp_plugin.load() is True
  assert "sample_cmd_v1" in pymol.cmd.keyword
  assert "sample_cmd_v1" in pymol.cmd.kwhash
  assert "sample_cmd_v1" in pymol.cmd.help_sc
  assert "zoom" in pymol.cmd.kwhash
  assert ui.get_dock_panel("sample_dock") is not None
  assert "PluginQt|Sample" in tmp_window.menudict

  tmp_module_ref = sys.modules[tmp_mod_name]
  tmp_result = tmp_tracker.remove_plugin_runtime(
      tmp_plugin, plugin_registry=tmp_reg
  )
  assert tmp_result.removed is True
  assert tmp_result.restart_required is False
  assert tmp_module_ref.UNINSTALLED == ["v1"]
  assert not tmp_plug_dir.exists()
  assert "sample_cmd_v1" not in pymol.cmd.keyword
  assert "sample_cmd_v1" not in pymol.cmd.kwhash
  assert "sample_cmd_v1" not in pymol.cmd.help_sc
  assert "zoom" in pymol.cmd.kwhash
  assert "zoom" in pymol.cmd.help_sc
  assert ui.get_dock_panel("sample_dock") is None
  assert "PluginQt|Sample" not in tmp_window.menudict
  assert tmp_mod_name not in sys.modules
  assert all(
      tmp_act.text() != "Sample"
      for tmp_act in tmp_window.menudict["PluginQt"].actions()
  )
  assert all(
      tmp_act.text() != "Legacy Sample"
      for tmp_act in tmp_window.menudict["Plugin"].actions()
  )

  tmp_plug_dir.mkdir()
  tmp_init.write_text(
      "from pymol import cmd\n"
      "from pymol import plugins\n"
      "def __init_plugin__(app=None):\n"
      "  plugins.addmenuitemqt('Sample|Run V2', lambda: None)\n"
      "  cmd.extend('sample_cmd_v2', lambda: 'v2')\n",
      encoding="utf-8",
  )
  tmp_plugin2 = pymol.plugins.PluginInfo(
      "sample_tool", str(tmp_init), tmp_mod_name
  )
  assert tmp_plugin2.load(force=1) is True
  assert "sample_cmd_v2" in pymol.cmd.keyword
  assert "sample_cmd_v1" not in pymol.cmd.keyword
  assert pymol.cmd.keyword["sample_cmd_v2"][0]() == "v2"
  tmp_sample_menu = tmp_window.menudict["PluginQt|Sample"]
  assert [
      tmp_action.text() for tmp_action in tmp_sample_menu.actions()
  ] == ["Run V2"]

  tmp_tracker.remove_plugin_runtime(tmp_plugin2, plugin_registry=tmp_reg)


def test_uninstall_marks_restart_required_on_hook_error_set_key_or_native(
    plugin_env: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
  """Flags restart_required when hook fails, set_key used, or .so loaded.

  Args:
    plugin_env: Isolated plugin environment fixture.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_plugins_dir = plugin_env["plugins_dir"]
  tmp_reg = plugin_env["registry"]
  tmp_tracker = plugin_env["tracker"]
  assert isinstance(tmp_plugins_dir, pathlib.Path)
  assert isinstance(tmp_reg, registry.PluginRegistry)
  assert isinstance(tmp_tracker, tracker.PluginTracker)

  pymol.plugins.startup.__path__.insert(0, str(tmp_plugins_dir))
  tmp_bad = tmp_plugins_dir / "bad_uninstall.py"
  tmp_bad.write_text(
      "from pymol import cmd\n"
      "def __init_plugin__(app=None):\n"
      "  cmd.set_key('F1', lambda: None)\n"
      "def __uninstall_plugin__(app=None):\n"
      "  raise RuntimeError('boom')\n",
      encoding="utf-8",
  )
  tmp_plugin = pymol.plugins.PluginInfo(
      "bad_uninstall", str(tmp_bad), "pmg_tk.startup.bad_uninstall"
  )
  assert tmp_plugin.load() is True
  tmp_fake_native = types.ModuleType("pmg_tk.startup.bad_uninstall._native")
  tmp_fake_native.__file__ = "/tmp/fake_ext.cpython-313-x86_64-linux-gnu.so"
  monkeypatch.setitem(
      sys.modules, "pmg_tk.startup.bad_uninstall._native", tmp_fake_native
  )
  tmp_state = tmp_tracker.get_state("bad_uninstall")
  assert tmp_state is not None
  tmp_state.modules.append("pmg_tk.startup.bad_uninstall._native")
  tmp_state.native_extensions.append("pmg_tk.startup.bad_uninstall._native")

  tmp_result = tmp_tracker.remove_plugin_runtime(
      tmp_plugin, plugin_registry=tmp_reg
  )
  assert tmp_result.removed is True
  assert tmp_result.restart_required is True
  assert any("boom" in tmp_reason for tmp_reason in tmp_result.restart_reasons)
  assert any(
      "key" in tmp_reason.lower() for tmp_reason in tmp_result.restart_reasons
  )
  assert any(
      "native" in tmp_reason.lower()
      for tmp_reason in tmp_result.restart_reasons
  )


def test_startup_path_hook_survives_rc_and_never_pollutes_rc(
    plugin_env: dict[str, object], tmp_path: pathlib.Path
) -> None:
  """Injects PyMOL+ dir after PYMOLPLUGINSRC without writing to rc file.

  Args:
    plugin_env: Isolated plugin environment fixture.
    tmp_path: Pytest temporary directory.
  """
  tmp_plugins_dir = plugin_env["plugins_dir"]
  tmp_rc = plugin_env["rc_file"]
  tmp_reg = plugin_env["registry"]
  assert isinstance(tmp_plugins_dir, pathlib.Path)
  assert isinstance(tmp_rc, pathlib.Path)
  assert isinstance(tmp_reg, registry.PluginRegistry)

  tmp_other_dir = tmp_path / "other_startup"
  tmp_other_dir.mkdir()
  tmp_rc.write_text(
      "import pymol.plugins\n"
      f"pymol.plugins.set_startup_path([{str(tmp_other_dir)!r}], False)\n",
      encoding="utf-8",
  )

  tmp_plug = tmp_plugins_dir / "private_plug.py"
  tmp_plug.write_text("LOADED = True\n", encoding="utf-8")
  tmp_reg.set_autoload_override("private_plug", False)

  pymol.plugins.initialize(-1)
  assert str(tmp_plugins_dir) in pymol.plugins.get_startup_path(True)
  assert "private_plug" in pymol.plugins.plugins
  assert pymol.plugins.plugins["private_plug"].loaded is False
  assert str(tmp_plugins_dir) not in tmp_rc.read_text(encoding="utf-8")
