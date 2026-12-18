# SPDX-License-Identifier: BSD-3-Clause
"""Fixtures for testing the PyMOL+ project library against a real PyMOL."""

from __future__ import annotations

import collections
import contextlib
import importlib
import os
import pathlib
from collections.abc import Iterator
from collections.abc import Sequence

import pytest

import pymol.cmd
from pymol3._projects import seam

_QT_APPLICATION: list[object] = []
"""QApplication kept alive for offscreen project-library Qt tests."""


@contextlib.contextmanager
def qt_project_window_env(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
    pymol_cmd,
    *,
    feature_modules: Sequence[str] = (),
    new_gui: bool = True,
) -> Iterator[tuple[object, object, pathlib.Path, seam.PlatformSeam]]:
  """Sets up an isolated Qt main window, QSettings store, and PlatformSeam.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
    feature_modules: Value patched onto ``app.FEATURE_MODULES``.
    new_gui: Whether to set ``app.ENVIRONMENT_VARIABLE`` to ``app.NEW``.

  Yields:
    Tuple ``(qt, window, library_root, platform_seam)``.
  """
  tmp_qt_binding = importlib.import_module("tests.pymol3_ui.qt_binding")
  tmp_qt = tmp_qt_binding.import_qt()
  tmp_gui = importlib.import_module("pymol.gui")
  tmp_app = importlib.import_module("pymol3.app")

  if tmp_qt.QtWidgets.QApplication.instance() is None:
    _QT_APPLICATION.append(
        tmp_qt.QtWidgets.QApplication(["pymol3-projects-tests"])
    )
  tmp_ini = str(tmp_path / "settings.ini")
  tmp_xdg_data = tmp_path / "xdg_data"
  tmp_xdg_data.mkdir(exist_ok=True)
  monkeypatch.setenv("XDG_DATA_HOME", str(tmp_xdg_data))
  tmp_library_root = tmp_path / "PyMOL Projects"
  monkeypatch.setattr(tmp_app, "_state", tmp_app._State())
  monkeypatch.setattr(tmp_app, "FEATURE_MODULES", tuple(feature_modules))
  if new_gui:
    monkeypatch.setenv(tmp_app.ENVIRONMENT_VARIABLE, tmp_app.NEW)

  def _open_ini_settings():
    """Opens the isolated test ``QSettings`` INI store.

    Returns:
      Configured ``QSettings`` instance.
    """
    return tmp_qt.QtCore.QSettings(
        tmp_ini, tmp_qt.QtCore.QSettings.Format.IniFormat
    )

  monkeypatch.setattr(tmp_app, "_open_settings", _open_ini_settings)
  monkeypatch.setattr(seam, "_open_qsettings", _open_ini_settings)

  tmp_seam = seam.PlatformSeam(use_qt=True, settings_opener=_open_ini_settings)
  tmp_seam.store_library_dir(tmp_library_root)
  tmp_trash_seam = seam.PlatformSeam(use_qt=False)
  monkeypatch.setattr(tmp_seam, "move_to_trash", tmp_trash_seam.move_to_trash)

  tmp_window = tmp_qt.QtWidgets.QMainWindow()
  tmp_window.setCentralWidget(tmp_qt.QtWidgets.QWidget())
  tmp_menubar = tmp_window.menuBar()
  tmp_window.menudict = {
      "": tmp_menubar,
      "File": tmp_menubar.addMenu("File"),
      "Display": tmp_menubar.addMenu("Display"),
  }
  tmp_window.cmd = pymol_cmd
  tmp_window.initialdir = str(tmp_path)
  tmp_window.setting_callbacks = collections.defaultdict(list)
  monkeypatch.setattr(tmp_gui, "get_qtwindow", lambda: tmp_window)

  yield tmp_qt, tmp_window, tmp_library_root, tmp_seam


@pytest.fixture(autouse=True)
def _clear_library_dir_env(monkeypatch: pytest.MonkeyPatch) -> None:
  """Clears ``PYMOL_PLUS_LIBRARY_DIR`` so tests stay isolated in tmp_path.

  Args:
    monkeypatch: Pytest monkeypatch helper.
  """
  monkeypatch.delenv(seam.LIBRARY_DIR_ENV_VAR, raising=False)


@pytest.fixture
def pymol_cmd():
  """Provides PyMOL's singleton ``cmd`` module cleanly reinitialized per test.

  Yields:
    Active ``pymol.cmd`` module.
  """
  os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
  if pymol.cmd.get_wizard() is not None:
    pymol.cmd.set_wizard()
  pymol.cmd.reinitialize()
  yield pymol.cmd
  if pymol.cmd.get_wizard() is not None:
    pymol.cmd.set_wizard()
  pymol.cmd.reinitialize()
