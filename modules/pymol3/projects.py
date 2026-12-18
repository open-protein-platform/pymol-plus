# SPDX-License-Identifier: BSD-3-Clause
"""PyMOL+ project library feature registration and GUI hook bridge.

Importing this module loads no Qt binding, so headless PyMOL and Python API
callers remain unaffected.
"""

from __future__ import annotations

import importlib
from collections.abc import Sequence
from typing import TYPE_CHECKING

from pymol3 import app
from pymol3._projects import core
from pymol3._projects import locks
from pymol3._projects import manifest
from pymol3._projects import naming
from pymol3._projects import seam

if TYPE_CHECKING:
  import pymol.Qt

FEATURE_NAME = "projects"
"""Unique feature name registered with ``pymol3.app``."""

PANEL_ID = "projects"
"""Dock panel identifier used with ``pymol3.ui``."""

PANEL_TITLE = "Projects"
"""Dock panel title shown in the UI."""

_CONTROLLER_ATTRIBUTE = "_pymol3_projects_controller"
"""Main window attribute storing the active ``ProjectsController``."""

_ACTIVE_CONTROLLER = None
"""Module-level fallback reference used by ``quit`` shutdown hooks."""

ProjectLibrary = core.ProjectLibrary
"""Re-exported Qt-free ``ProjectLibrary`` class."""

ProjectLibraryError = core.ProjectLibraryError
"""Re-exported base exception for project library failures."""

SaveFailedError = core.SaveFailedError
"""Re-exported exception raised when saving a session fails."""

ChatLockError = locks.ChatLockError
"""Re-exported exception raised when a chat is locked by another window."""

ChatRecord = manifest.ChatRecord
"""Re-exported dataclass representing a chat session manifest entry."""

ProjectRecord = manifest.ProjectRecord
"""Re-exported dataclass representing a project manifest entry."""

PlatformSeam = seam.PlatformSeam
"""Re-exported platform seam class."""


def _controller(window: pymol.Qt.QtWidgets.QMainWindow | None):
  """Returns the ``ProjectsController`` attached to ``window``, if any.

  Args:
    window: PyMOL's main window, or None to look up the active controller.

  Returns:
    Active ``ProjectsController``, or None when not installed.
  """
  if window is not None:
    return getattr(window, _CONTROLLER_ATTRIBUTE, None)
  return _ACTIVE_CONTROLLER


def _new_gui_controller(
    window: pymol.Qt.QtWidgets.QMainWindow | None = None,
):
  """Returns the active ``ProjectsController`` only in the new GUI style.

  Args:
    window: PyMOL's main window, or None to look up the active controller.

  Returns:
    Active ``ProjectsController``, or None in classic mode or when absent.
  """
  if app.style() != app.NEW:
    return None
  return _controller(window)


def start(window: pymol.Qt.QtWidgets.QMainWindow) -> None:
  """Creates and docks the Projects sidebar before the window is shown.

  Args:
    window: PyMOL's main window.
  """
  global _ACTIVE_CONTROLLER
  tmp_sidebar = importlib.import_module("pymol3._projects.sidebar")
  tmp_controller = tmp_sidebar.install(window)
  setattr(window, _CONTROLLER_ATTRIBUTE, tmp_controller)
  _ACTIVE_CONTROLLER = tmp_controller


def ready(window: pymol.Qt.QtWidgets.QMainWindow) -> None:
  """Notifies the Projects controller once plugins have loaded.

  Args:
    window: PyMOL's main window.
  """
  tmp_controller = _controller(window)
  if tmp_controller is not None:
    tmp_controller.on_ready()


def _on_deferred_complete() -> None:
  """Marks PyMOL's startup ``exec_deferred`` pass as finished."""
  tmp_controller = _ACTIVE_CONTROLLER
  if tmp_controller is not None:
    tmp_controller.mark_deferred_complete()


def tick(
    window: pymol.Qt.QtWidgets.QMainWindow,
    feedback: Sequence[str] = (),
) -> None:
  """Forwards PyMOL's periodic tick and feedback batch to the controller.

  Args:
    window: PyMOL's main window.
    feedback: Console feedback lines collected on this tick.
  """
  tmp_controller = _controller(window)
  if tmp_controller is not None:
    tmp_controller.on_tick(feedback)


def handle_load_dialog(
    window: pymol.Qt.QtWidgets.QMainWindow,
    fname: str,
    **kwargs: object,
) -> bool | None:
  """Routes ``load_dialog`` calls through the project library in the new GUI.

  Args:
    window: PyMOL's main window.
    fname: File path or URL passed to ``load_dialog``.
    **kwargs: Extra keyword arguments from ``load_dialog``.

  Returns:
    True/False when handled by the project library, or None to fall back to
    PyMOL's upstream ``file_dialogs.load_dialog``.
  """
  tmp_controller = _new_gui_controller(window)
  if tmp_controller is None:
    return None
  return tmp_controller.handle_load_dialog(fname, **kwargs)


def handle_session_save(window: pymol.Qt.QtWidgets.QMainWindow) -> bool:
  """Saves the current chat in the new GUI.

  Args:
    window: PyMOL's main window.

  Returns:
    True when handled by the project library, False to fall back to classic.
  """
  tmp_controller = _new_gui_controller(window)
  if tmp_controller is None:
    return False
  tmp_controller.handle_session_save()
  return True


def handle_session_save_as(
    window: pymol.Qt.QtWidgets.QMainWindow,
    fname: str = "",
) -> bool:
  """Exports a single ``.pse`` copy outside the library in the new GUI.

  Args:
    window: PyMOL's main window.
    fname: Optional destination file path.

  Returns:
    True when handled by the project library, False to fall back to classic.
  """
  tmp_controller = _new_gui_controller(window)
  if tmp_controller is None:
    return False
  tmp_controller.handle_session_save_as(fname)
  return True


def handle_window_close(window: pymol.Qt.QtWidgets.QMainWindow) -> bool:
  """Saves the current chat before closing the window or quitting.

  Args:
    window: PyMOL's main window.

  Returns:
    True when closing may proceed, False if saving failed and close must abort.
  """
  tmp_controller = _new_gui_controller(window)
  if tmp_controller is None:
    return True
  return tmp_controller.handle_window_close()


def handle_quit_command() -> None:
  """Performs a best-effort save and unlock on ``quit`` command shutdown."""
  tmp_controller = _new_gui_controller()
  if tmp_controller is not None:
    tmp_controller.handle_quit_command()


def handle_setting_updates(
    window: pymol.Qt.QtWidgets.QMainWindow,
    setting_indices: Sequence[int],
) -> None:
  """Records PyMOL setting updates from ``update_feedback`` for dirty tracking.

  Args:
    window: PyMOL's main window.
    setting_indices: Changed PyMOL setting indices from ``get_setting_updates``.
  """
  tmp_controller = _new_gui_controller(window)
  if tmp_controller is not None:
    tmp_controller.record_setting_updates(setting_indices)


def format_window_title(
    window: pymol.Qt.QtWidgets.QMainWindow,
    session_file: str = "",
) -> str | None:
  """Formats the title as ``PyMOL-Open-Source — <project> / <chat>``.

  Args:
    window: PyMOL's main window.
    session_file: Current ``session_file`` setting value (unused when bound).

  Returns:
    Formatted title string in the new GUI, or None to use classic formatting.
  """
  del session_file
  tmp_controller = _new_gui_controller(window)
  if tmp_controller is None:
    return None
  return tmp_controller.window_title()


FEATURE = app.Feature(
    name=FEATURE_NAME,
    start=start,
    ready=ready,
    tick=tick,
)
"""Feature definition registered with ``pymol3.app``."""

app.register(FEATURE)

__all__ = [
    "ChatLockError",
    "ChatRecord",
    "FEATURE",
    "FEATURE_NAME",
    "PANEL_ID",
    "PANEL_TITLE",
    "PlatformSeam",
    "ProjectLibrary",
    "ProjectLibraryError",
    "ProjectRecord",
    "SaveFailedError",
    "format_window_title",
    "handle_load_dialog",
    "handle_quit_command",
    "handle_session_save",
    "handle_session_save_as",
    "handle_setting_updates",
    "handle_window_close",
    "naming",
    "ready",
    "start",
    "tick",
]
