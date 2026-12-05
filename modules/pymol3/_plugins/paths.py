# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Per-OS user-data, cache, plugin, and package paths for PyMOL+.

All paths derive purely from the Python standard library so both the app's
pre-Qt startup_wrapper.py and headless PyMOL share one source of truth.
"""

from __future__ import annotations

import os
import pathlib
import sys
import tempfile
from collections.abc import Mapping

APP_DIR_NAME = "PyMOL-Open-Source"
"""Folder name used under each OS's local user-data and cache directories."""


def _resolve_platform(platform: str | None) -> str:
  """Returns platform or sys.platform when omitted.

  Args:
    platform: Optional platform override for testing.

  Returns:
    Normalized platform string.
  """
  return sys.platform if platform is None else platform


def _resolve_env(env: Mapping[str, str] | None) -> Mapping[str, str]:
  """Returns env or os.environ when omitted.

  Args:
    env: Optional environment mapping override for testing.

  Returns:
    Environment mapping.
  """
  return os.environ if env is None else env


def _resolve_home(
    home: pathlib.Path | None,
    env: Mapping[str, str] | None = None,
) -> pathlib.Path:
  """Returns home or resolves the user home directory with sandbox fallbacks.

  Args:
    home: Optional home directory override for testing.
    env: Optional environment variable mapping for fallback lookup.

  Returns:
    Resolved home directory path.
  """
  if home is not None:
    return home
  try:
    return pathlib.Path.home()
  except RuntimeError:
    tmp_env = _resolve_env(env)
    for tmp_key in ("HOME", "USERPROFILE", "TEST_TMPDIR", "LOCALAPPDATA"):
      tmp_value = tmp_env.get(tmp_key, "").strip()
      if tmp_value:
        return pathlib.Path(tmp_value)
    return pathlib.Path(tempfile.gettempdir())


def user_data_dir(
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    home: pathlib.Path | None = None,
) -> pathlib.Path:
  """Returns PyMOL+'s per-user data directory without colliding with Inno Setup.

  On Windows this intentionally uses LOCALAPPDATA rather than APPDATA
  because the per-user Inno Setup installer installs the application itself into
  %APPDATA%\\PyMOL-Open-Source and removes that tree on uninstall.

  Args:
    platform: Optional sys.platform override.
    env: Optional environment variable mapping override.
    home: Optional user home directory override.

  Returns:
    Path to the per-user PyMOL-Open-Source data folder.
  """
  tmp_platform = _resolve_platform(platform)
  tmp_env = _resolve_env(env)
  if tmp_platform == "win32":
    tmp_local = tmp_env.get("LOCALAPPDATA", "").strip()
    tmp_base = (
        pathlib.Path(tmp_local)
        if tmp_local
        else _resolve_home(home, tmp_env) / "AppData" / "Local"
    )
    return tmp_base / APP_DIR_NAME
  if tmp_platform == "darwin":
    return (
        _resolve_home(home, tmp_env)
        / "Library"
        / "Application Support"
        / APP_DIR_NAME
    )
  tmp_xdg = tmp_env.get("XDG_DATA_HOME", "").strip()
  tmp_base = (
      pathlib.Path(tmp_xdg)
      if tmp_xdg
      else _resolve_home(home, tmp_env) / ".local" / "share"
  )
  return tmp_base / APP_DIR_NAME


def user_cache_dir(
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    home: pathlib.Path | None = None,
) -> pathlib.Path:
  """Returns PyMOL+'s per-user cache directory.

  Args:
    platform: Optional sys.platform override.
    env: Optional environment variable mapping override.
    home: Optional user home directory override.

  Returns:
    Path to the per-user PyMOL-Open-Source cache folder.
  """
  tmp_platform = _resolve_platform(platform)
  tmp_env = _resolve_env(env)
  if tmp_platform == "win32":
    tmp_local = tmp_env.get("LOCALAPPDATA", "").strip()
    tmp_base = (
        pathlib.Path(tmp_local)
        if tmp_local
        else _resolve_home(home, tmp_env) / "AppData" / "Local"
    )
    return tmp_base / APP_DIR_NAME / "Cache"
  if tmp_platform == "darwin":
    return _resolve_home(home, tmp_env) / "Library" / "Caches" / APP_DIR_NAME
  tmp_xdg = tmp_env.get("XDG_CACHE_HOME", "").strip()
  tmp_base = (
      pathlib.Path(tmp_xdg)
      if tmp_xdg
      else _resolve_home(home, tmp_env) / ".cache"
  )
  return tmp_base / APP_DIR_NAME


def default_plugins_dir(
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    home: pathlib.Path | None = None,
) -> pathlib.Path:
  """Returns the default PyMOL+-private plugin installation directory.

  Args:
    platform: Optional sys.platform override.
    env: Optional environment variable mapping override.
    home: Optional user home directory override.

  Returns:
    Path to <user_data_dir>/plugins.
  """
  return user_data_dir(platform=platform, env=env, home=home) / "plugins"


def plugin_packages_dir(
    python_version: str | None = None,
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    home: pathlib.Path | None = None,
) -> pathlib.Path:
  """Returns the per-user folder where plugin pip wheels are installed.

  Args:
    python_version: Optional "<major>.<minor>" string; defaults to the
      running Python interpreter's major.minor version.
    platform: Optional sys.platform override.
    env: Optional environment variable mapping override.
    home: Optional user home directory override.

  Returns:
    Path to <user_data_dir>/plugin-packages/py<major>.<minor>.
  """
  tmp_version = (
      python_version
      if python_version is not None
      else f"{sys.version_info.major}.{sys.version_info.minor}"
  )
  return (
      user_data_dir(platform=platform, env=env, home=home)
      / "plugin-packages"
      / f"py{tmp_version}"
  )


def registry_file(
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    home: pathlib.Path | None = None,
) -> pathlib.Path:
  """Returns the path to PyMOL+'s plugin provenance and settings JSON file.

  Args:
    platform: Optional sys.platform override.
    env: Optional environment variable mapping override.
    home: Optional user home directory override.

  Returns:
    Path to <user_data_dir>/plugins_registry.json.
  """
  return (
      user_data_dir(platform=platform, env=env, home=home)
      / "plugins_registry.json"
  )


def catalog_cache_file(
    platform: str | None = None,
    env: Mapping[str, str] | None = None,
    home: pathlib.Path | None = None,
) -> pathlib.Path:
  """Returns the cache path storing the fetched remote plugin catalog JSON.

  Args:
    platform: Optional sys.platform override.
    env: Optional environment variable mapping override.
    home: Optional user home directory override.

  Returns:
    Path to <user_cache_dir>/plugin_catalog.json.
  """
  return (
      user_cache_dir(platform=platform, env=env, home=home)
      / "plugin_catalog.json"
  )


def is_shared_pymol_dir(
    path: pathlib.Path,
    env: Mapping[str, str] | None = None,
    home: pathlib.Path | None = None,
) -> bool:
  """Tells whether path is shared with other PyMOL installations.

  Other PyMOL installations (Schrodinger, conda, pip wheel) read plugins from
  ~/.pymol (or %APPDATA%\\pymol\\startup on Windows).

  Args:
    path: Candidate plugin installation directory.
    env: Optional environment variable mapping override.
    home: Optional user home directory override.

  Returns:
    True when path lies in ~/.pymol or %APPDATA%\\pymol\\startup.
  """
  tmp_env = _resolve_env(env)
  tmp_home = _resolve_home(home, tmp_env)
  try:
    tmp_resolved = path.expanduser().resolve()
  except (OSError, RuntimeError):
    try:
      tmp_resolved = pathlib.Path(
          os.path.abspath(os.path.expanduser(str(path)))
      )
    except RuntimeError:
      tmp_resolved = pathlib.Path(os.path.abspath(str(path)))
  tmp_candidates = [tmp_home / ".pymol"]
  tmp_appdata = tmp_env.get("APPDATA", "").strip()
  if tmp_appdata:
    tmp_candidates.append(pathlib.Path(tmp_appdata) / "pymol")
  for tmp_candidate in tmp_candidates:
    try:
      tmp_shared_root = tmp_candidate.expanduser().resolve()
    except (OSError, RuntimeError):
      try:
        tmp_shared_root = pathlib.Path(
            os.path.abspath(os.path.expanduser(str(tmp_candidate)))
        )
      except RuntimeError:
        tmp_shared_root = pathlib.Path(os.path.abspath(str(tmp_candidate)))
    if tmp_resolved == tmp_shared_root or tmp_resolved.is_relative_to(
        tmp_shared_root
    ):
      return True
  return False
