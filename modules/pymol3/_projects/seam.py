# SPDX-License-Identifier: BSD-3-Clause
"""Platform seam for Documents, trash, plugin downloads, and settings."""

from __future__ import annotations

import importlib
import os
import pathlib
import shutil
import tempfile
import time
from collections.abc import Callable

from pymol3._plugins import paths as plugin_paths
from pymol3._projects import naming

SETTINGS_ORGANIZATION = "PyMOL-Open-Source"
"""QSettings organization matching the PyMOL+ desktop application."""

SETTINGS_APPLICATION = "PyMOL-Open-Source"
"""QSettings application matching the PyMOL+ desktop application."""

LIBRARY_LOCATION_KEY = "projects/library_dir"
"""QSettings key storing the user-selected project library root folder."""

SIDEBAR_VISIBLE_KEY = "projects/sidebar_visible"
"""QSettings key storing whether the Projects left sidebar is shown."""

LIBRARY_DIR_ENV_VAR = "PYMOL_PLUS_LIBRARY_DIR"
"""Environment variable overriding the active project library folder."""

DEFAULT_LIBRARY_DIR_NAME = "PyMOL Projects"
"""Default folder name created inside the user's Documents directory."""

TRASH_DIR_NAME = ".trash"
"""Fallback trash folder inside the library root when Qt is unavailable."""


def _load_qt_module():
  """Imports ``pymol.Qt`` lazily so headless users need no Qt binding.

  Returns:
    The ``pymol.Qt`` module.
  """
  return importlib.import_module("pymol.Qt")


def _open_qsettings():
  """Opens the PyMOL+ application ``QSettings`` store.

  Returns:
    Configured ``QSettings`` instance.
  """
  tmp_qt = _load_qt_module()
  return tmp_qt.QtCore.QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)


def _fallback_documents_dir() -> pathlib.Path:
  """Resolves the user's Documents folder without Qt.

  Returns:
    Path to the Documents directory, falling back to a temp directory when
    no home directory is available in the environment.
  """
  try:
    return pathlib.Path.home() / "Documents"
  except RuntimeError:
    return pathlib.Path(tempfile.gettempdir()) / "Documents"


class PlatformSeam:
  """Isolates OS services (Documents, trash, settings) behind a Qt/non-Qt seam.

  Attributes:
    use_qt: Whether Qt services should be attempted when available.
  """

  def __init__(
      self,
      use_qt: bool | None = None,
      qt_loader: Callable[[], object] | None = None,
      settings_opener: Callable[[], object] | None = None,
  ) -> None:
    """Initializes the platform seam.

    Args:
      use_qt: True to require Qt, False to force non-Qt fallbacks, or None to
        use Qt when importable.
      qt_loader: Optional override returning the ``pymol.Qt`` module.
      settings_opener: Optional override returning a ``QSettings`` object.
    """
    self.use_qt = use_qt
    """Whether Qt services should be attempted when available."""
    self._qt_loader = qt_loader or _load_qt_module
    """Callable loading ``pymol.Qt`` lazily."""
    self._settings_opener = settings_opener or _open_qsettings
    """Callable opening ``QSettings`` lazily."""

  def _try_qt(self) -> object | None:
    """Loads ``pymol.Qt`` when permitted and available.

    Returns:
      The ``pymol.Qt`` module, or None when disabled or unavailable.
    """
    if self.use_qt is False:
      return None
    try:
      return self._qt_loader()
    except ImportError:
      if self.use_qt is True:
        raise
      return None

  def documents_dir(self) -> pathlib.Path:
    """Returns the user's Documents directory.

    Returns:
      Resolved Documents directory path.
    """
    tmp_qt = self._try_qt()
    if tmp_qt is not None:
      tmp_qt_core = tmp_qt.QtCore
      tmp_location = tmp_qt_core.QStandardPaths.writableLocation(
          tmp_qt_core.QStandardPaths.StandardLocation.DocumentsLocation
      )
      if tmp_location:
        return pathlib.Path(tmp_location)
    return _fallback_documents_dir()

  def default_library_dir(self) -> pathlib.Path:
    """Returns the default ``PyMOL Projects`` folder inside Documents.

    Returns:
      Default project library root path.
    """
    return self.documents_dir() / DEFAULT_LIBRARY_DIR_NAME

  def env_library_dir(self) -> pathlib.Path | None:
    """Returns the library root from ``PYMOL_PLUS_LIBRARY_DIR``, if set.

    Returns:
      Expanded environment path, or None when the variable is unset or blank.
    """
    tmp_raw = os.environ.get(LIBRARY_DIR_ENV_VAR, "").strip()
    if not tmp_raw:
      return None
    return pathlib.Path(os.path.abspath(os.path.expanduser(tmp_raw)))

  def resolve_library_dir(self) -> pathlib.Path:
    """Resolves the active project library root using env, settings, default.

    Returns:
      Configured or default project library root path.
    """
    return (
        self.env_library_dir()
        or self.stored_library_dir()
        or self.default_library_dir()
    )

  def move_to_trash(
      self,
      path: pathlib.Path,
      library_root: pathlib.Path,
  ) -> pathlib.Path | None:
    """Moves a file or folder to the OS trash, or ``<library>/.trash`` fallback.

    Args:
      path: File or directory to move to trash.
      library_root: Active library root used for the non-Qt ``.trash`` folder.

    Returns:
      Destination path inside trash when reported, or None.

    Raises:
      FileNotFoundError: ``path`` does not exist.
      OSError: Moving ``path`` to trash failed.
    """
    if not path.exists():
      raise FileNotFoundError(f"cannot trash missing path: {path}")
    tmp_qt = self._try_qt()
    if tmp_qt is not None:
      tmp_result = tmp_qt.QtCore.QFile.moveToTrash(str(path))
      if isinstance(tmp_result, tuple):
        tmp_ok, tmp_trashed = tmp_result
        if not tmp_ok:
          raise OSError(f"failed to move {path} to trash")
        return pathlib.Path(tmp_trashed) if tmp_trashed else None
      if not tmp_result:
        raise OSError(f"failed to move {path} to trash")
      return None

    tmp_trash_dir = library_root / TRASH_DIR_NAME
    tmp_trash_dir.mkdir(parents=True, exist_ok=True)
    tmp_stamp = int(time.time())
    tmp_existing = [tmp_entry.name for tmp_entry in tmp_trash_dir.iterdir()]
    tmp_stem = (
        f"{tmp_stamp}_{path.stem}"
        if path.is_file()
        else f"{tmp_stamp}_{path.name}"
    )
    tmp_suffix = path.suffix if path.is_file() else ""
    tmp_target_name = naming.unique_filename(tmp_stem, tmp_suffix, tmp_existing)
    tmp_destination = tmp_trash_dir / tmp_target_name
    shutil.move(str(path), str(tmp_destination))
    return tmp_destination

  def plugin_downloads_dir(self) -> pathlib.Path:
    """Returns PyMOL+'s private folder for legacy plugin script downloads.

    Returns:
      Directory path under ``user_data_dir()``.
    """
    return plugin_paths.user_data_dir() / "plugin_downloads"

  def _try_settings(self) -> object | None:
    """Opens ``QSettings`` when Qt usage is enabled and available.

    Returns:
      ``QSettings`` instance, or None when disabled or unavailable.
    """
    if self.use_qt is False:
      return None
    try:
      return self._settings_opener()
    except ImportError:
      return None

  def stored_library_dir(self) -> pathlib.Path | None:
    """Reads the configured library folder from ``QSettings``, if any.

    Returns:
      Stored library path, or None when unset or Qt is unavailable.
    """
    tmp_settings = self._try_settings()
    if tmp_settings is None:
      return None
    tmp_value = tmp_settings.value(LIBRARY_LOCATION_KEY)
    if not tmp_value:
      return None
    tmp_text = str(tmp_value).strip()
    if not tmp_text:
      return None
    return pathlib.Path(os.path.expanduser(tmp_text))

  def store_library_dir(self, path: pathlib.Path) -> None:
    """Persists the configured library folder in ``QSettings``.

    Args:
      path: Library root folder to remember.
    """
    tmp_settings = self._try_settings()
    if tmp_settings is None:
      return
    tmp_settings.setValue(LIBRARY_LOCATION_KEY, str(path))
    tmp_settings.sync()

  def stored_sidebar_visible(self) -> bool:
    """Reads whether the left Projects sidebar should start visible.

    Returns:
      Stored boolean preference, defaulting to True.
    """
    tmp_settings = self._try_settings()
    if tmp_settings is None:
      return True
    tmp_value = tmp_settings.value(SIDEBAR_VISIBLE_KEY, True)
    if isinstance(tmp_value, bool):
      return tmp_value
    return str(tmp_value).strip().lower() not in ("false", "0", "no")

  def store_sidebar_visible(self, visible: bool) -> None:
    """Persists whether the left Projects sidebar is visible.

    Args:
      visible: New sidebar visibility flag.
    """
    tmp_settings = self._try_settings()
    if tmp_settings is None:
      return
    tmp_settings.setValue(SIDEBAR_VISIBLE_KEY, bool(visible))
    tmp_settings.sync()


def default_platform_seam(use_qt: bool | None = None) -> PlatformSeam:
  """Constructs a ``PlatformSeam`` using PyMOL+'s standard Qt/OS providers.

  Args:
    use_qt: Optional override controlling Qt usage.

  Returns:
    Configured ``PlatformSeam``.
  """
  return PlatformSeam(use_qt=use_qt)
