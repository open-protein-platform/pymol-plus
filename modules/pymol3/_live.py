# SPDX-License-Identifier: BSD-3-Clause
"""Live mode's registration as a PyMOL+ GUI feature.

Live mode lets Claude control the open PyMOL+ through ``pymol3.bridge``;
``pymol3._live_manager`` runs it. Importing this module registers the
feature with ``pymol3.app`` and loads no Qt binding, so headless PyMOL is
unaffected; the feature runs in the new GUI only.
"""

from __future__ import annotations

import importlib
import sys
from collections.abc import Sequence
from typing import TYPE_CHECKING

from pymol3 import app

if TYPE_CHECKING:
  import pymol.Qt

FEATURE_NAME = "mcp_live"
"""The feature's name in ``pymol3.app``."""

_MANAGER_MODULE = "pymol3._live_manager"
"""The module that runs live mode, imported only when the feature runs."""


def ready(window: pymol.Qt.QtWidgets.QMainWindow) -> None:
  """Prepares live mode and resumes it if it was left on.

  Args:
    window: PyMOL's main window, shown and with its plugins loaded.
  """
  importlib.import_module(_MANAGER_MODULE).install(window)


def menus(window: pymol.Qt.QtWidgets.QMainWindow) -> None:
  """Adds live mode's entries to the Plugin menu.

  Args:
    window: PyMOL's main window.
  """
  tmp_manager = importlib.import_module(_MANAGER_MODULE).install(window)
  tmp_manager.add_menu_entries()


def tick(
    window: pymol.Qt.QtWidgets.QMainWindow, feedback: Sequence[str]
) -> None:
  """Shows the output of Claude's requests in the output panel.

  Args:
    window: PyMOL's main window.
    feedback: PyMOL's own feedback lines of this tick; the GUI shows them.
  """
  del feedback
  tmp_module = sys.modules.get(_MANAGER_MODULE)
  if tmp_module is None:
    return
  tmp_manager = tmp_module.manager_for(window)
  if tmp_manager is not None:
    tmp_manager.flush_to_panel()


FEATURE = app.Feature(name=FEATURE_NAME, ready=ready, menus=menus, tick=tick)
"""Live mode's feature."""

app.register(FEATURE)
