# SPDX-License-Identifier: BSD-3-Clause
"""Pytest fixtures isolating QSettings, OpenH264 cache, and ffmpeg probes."""

from __future__ import annotations

import os
import pathlib

import pytest

from pymol3 import movie
from tests.pymol3_ui import qt_binding

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_APPLICATION: list[object] = []
"""Session-lifetime QApplication reference."""


@pytest.fixture(scope="session")
def qt_app():
  """Provides the session-wide offscreen QApplication.

  Returns:
    The active ``QApplication`` instance.
  """
  tmp_qt = qt_binding.import_qt()
  tmp_app = tmp_qt.QtWidgets.QApplication.instance()
  if tmp_app is None:
    tmp_app = tmp_qt.QtWidgets.QApplication(["pymol3-tests"])
    _APPLICATION.append(tmp_app)
  return tmp_app


@pytest.fixture(autouse=True)
def isolated_movie_env(
  monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> pathlib.Path:
  """Isolates QSettings, cache directory, and probe caches per test.

  Args:
    monkeypatch: Pytest fixture for patching environment and module globals.
    tmp_path: Per-test temporary directory.

  Returns:
    The isolated OpenH264 cache directory path.
  """
  tmp_cache = tmp_path / "openh264_cache"
  tmp_settings_path = str(tmp_path / "settings.ini")
  tmp_qt = qt_binding.import_qt()
  monkeypatch.setattr(
    movie,
    "_open_settings",
    lambda: tmp_qt.QtCore.QSettings(
      tmp_settings_path, tmp_qt.QtCore.QSettings.Format.IniFormat
    ),
  )
  monkeypatch.setattr(
    movie,
    "openh264_cache_dir",
    lambda platform=None: tmp_cache,
  )
  monkeypatch.delenv(movie.OPENH264_ENV_VAR, raising=False)
  monkeypatch.delenv(movie.BUNDLED_FFMPEG_ENV_VAR, raising=False)
  monkeypatch.delenv("PYMOL_APP_ROOT", raising=False)
  movie._clear_caches()
  return tmp_cache
