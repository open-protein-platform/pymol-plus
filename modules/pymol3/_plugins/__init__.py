# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""PyMOL+ Plugin Manager feature registration.

Importing this module registers the feature with pymol3.app without
importing any Qt binding, so headless PyMOL and CLI tools stay unaffected.
"""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

from pymol3 import app

if TYPE_CHECKING:
  import pymol.Qt

FEATURE_NAME = "plugin_manager"
"""Unique feature name registered with pymol3.app."""

_ACTION_TEXT = "Plugin Manager"
"""Menu entry text replaced in place on PyMOL's Plugin menu."""


def start(_window: pymol.Qt.QtWidgets.QMainWindow) -> None:
  """Installs runtime plugin tracking and private startup-path hooks.

  Args:
    _window: PyMOL's main window (unused).
  """
  tmp_tracker_mod = importlib.import_module("pymol3._plugins.tracker")
  tmp_tracker_mod.get_default_tracker().install_hooks()


def menus(window: pymol.Qt.QtWidgets.QMainWindow) -> None:
  """Replaces PyMOL's Plugin → Plugin Manager action with the PyMOL+ dialog.

  Runs at ready and again after every later plugin initialization, which
  adds PyMOL's own action back.

  Args:
    window: PyMOL's main window after initializePlugins has run.
  """
  tmp_menus = getattr(window, "menudict", None)
  if not isinstance(tmp_menus, dict):
    return
  tmp_menu = tmp_menus.get("PluginQt") or tmp_menus.get("Plugin")
  if tmp_menu is None:
    return

  tmp_qt_gui = importlib.import_module("pymol.Qt").QtGui
  tmp_old_action = None
  for tmp_action in tmp_menu.actions():
    if tmp_action.text().replace("&", "") == _ACTION_TEXT:
      tmp_old_action = tmp_action
      break
  if tmp_old_action is None:
    return

  tmp_new_action = tmp_qt_gui.QAction(_ACTION_TEXT, tmp_menu)
  tmp_new_action.setObjectName("pymol3_plugin_manager_action")
  tmp_new_action.triggered.connect(
      lambda _checked=False: open_manager(window)
  )
  tmp_menu.insertAction(tmp_old_action, tmp_new_action)
  tmp_menu.removeAction(tmp_old_action)


def open_manager(window: pymol.Qt.QtWidgets.QMainWindow | None = None) -> None:
  """Opens the PyMOL+ Plugin Manager dialog for window.

  Args:
    window: PyMOL's main window, or None when opened standalone.
  """
  tmp_manager_mod = importlib.import_module("pymol3._plugins.manager")
  tmp_manager_mod.open_dialog(window)


FEATURE = app.Feature(
    name=FEATURE_NAME,
    start=start,
    menus=menus,
)
"""Feature definition registered with pymol3.app."""

app.register(FEATURE)
