# SPDX-License-Identifier: BSD-3-Clause
"""Pytest fixtures isolating QSettings, OpenH264 cache, and ffmpeg probes."""

from __future__ import annotations

import importlib
import os
import pathlib

import pytest

from pymol3 import movie
from tests.pymol3_ui import qt_binding

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_APPLICATION: list[object] = []
"""Session-lifetime QApplication reference."""


class _MemorySettings:
  """In-memory QSettings substitute used when Qt is absent in wheel CI."""

  def __init__(self) -> None:
    """Initializes an empty per-test settings dictionary."""
    self._store: dict[str, object] = {}
    """In-memory settings key/value storage."""

  def value(self, key: str) -> object | None:
    """Returns stored value for key, or None.

    Args:
      key: Settings key name.

    Returns:
      Stored settings value or ``None``.
    """
    return self._store.get(key)

  def setValue(self, key: str, value: object) -> None:
    """Stores a value under key.

    Args:
      key: Settings key name.
      value: Value to store.
    """
    self._store[key] = value

  def remove(self, key: str) -> None:
    """Deletes key from the settings map if present.

    Args:
      key: Settings key name.
    """
    self._store.pop(key, None)

  def sync(self) -> None:
    """No-op QSettings sync compatibility stub."""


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
  if qt_binding.qt_required():
    tmp_qt = qt_binding.import_qt()
    tmp_settings = tmp_qt.QtCore.QSettings(
      tmp_settings_path, tmp_qt.QtCore.QSettings.Format.IniFormat
    )
  else:
    try:
      tmp_qt = importlib.import_module("pymol.Qt")
      tmp_settings = tmp_qt.QtCore.QSettings(
        tmp_settings_path, tmp_qt.QtCore.QSettings.Format.IniFormat
      )
    except ImportError:
      tmp_settings = _MemorySettings()
  monkeypatch.setattr(movie, "_open_settings", lambda: tmp_settings)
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
