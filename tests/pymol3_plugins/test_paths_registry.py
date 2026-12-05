# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Tests for PyMOL+ plugin paths and provenance registry."""

from __future__ import annotations

import pathlib

import pytest

from pymol3._plugins import paths
from pymol3._plugins import registry


def test_user_data_dir_windows_uses_local_appdata(
    tmp_path: pathlib.Path,
) -> None:
  """Windows data dir uses LOCALAPPDATA to avoid Inno Setup's APPDATA dir.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_local = tmp_path / "Local"
  tmp_roaming = tmp_path / "Roaming"
  tmp_result = paths.user_data_dir(
      platform="win32",
      env={"LOCALAPPDATA": str(tmp_local), "APPDATA": str(tmp_roaming)},
      home=tmp_path,
  )
  assert tmp_result == tmp_local / paths.APP_DIR_NAME


def test_user_data_dir_windows_falls_back_to_home(
    tmp_path: pathlib.Path,
) -> None:
  """Windows data dir falls back to home/AppData/Local when LOCALAPPDATA unset.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_result = paths.user_data_dir(platform="win32", env={}, home=tmp_path)
  assert tmp_result == tmp_path / "AppData" / "Local" / paths.APP_DIR_NAME


def test_user_data_dir_macos_uses_application_support(
    tmp_path: pathlib.Path,
) -> None:
  """macOS data dir lives under ~/Library/Application Support/PyMOL-Open-Source.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_result = paths.user_data_dir(platform="darwin", env={}, home=tmp_path)
  assert tmp_result == (
      tmp_path / "Library" / "Application Support" / paths.APP_DIR_NAME
  )


def test_user_data_dir_linux_xdg_and_default(tmp_path: pathlib.Path) -> None:
  """Linux data dir honors XDG_DATA_HOME and falls back to ~/.local/share.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_xdg = tmp_path / "xdg_data"
  assert (
      paths.user_data_dir(
          platform="linux",
          env={"XDG_DATA_HOME": str(tmp_xdg)},
          home=tmp_path,
      )
      == tmp_xdg / paths.APP_DIR_NAME
  )
  assert (
      paths.user_data_dir(platform="linux", env={}, home=tmp_path)
      == tmp_path / ".local" / "share" / paths.APP_DIR_NAME
  )


def test_user_cache_dir_all_platforms(tmp_path: pathlib.Path) -> None:
  """Cache dirs resolve per platform without touching APPDATA install dir.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_local = tmp_path / "Local"
  assert (
      paths.user_cache_dir(
          platform="win32", env={"LOCALAPPDATA": str(tmp_local)}, home=tmp_path
      )
      == tmp_local / paths.APP_DIR_NAME / "Cache"
  )
  assert (
      paths.user_cache_dir(platform="darwin", env={}, home=tmp_path)
      == tmp_path / "Library" / "Caches" / paths.APP_DIR_NAME
  )
  tmp_xdg_cache = tmp_path / "xdg_cache"
  assert (
      paths.user_cache_dir(
          platform="linux",
          env={"XDG_CACHE_HOME": str(tmp_xdg_cache)},
          home=tmp_path,
      )
      == tmp_xdg_cache / paths.APP_DIR_NAME
  )
  assert (
      paths.user_cache_dir(platform="linux", env={}, home=tmp_path)
      == tmp_path / ".cache" / paths.APP_DIR_NAME
  )


def test_default_plugins_and_packages_dirs(tmp_path: pathlib.Path) -> None:
  """Plugins, packages, and registry paths derive from user_data_dir.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_env = {"XDG_DATA_HOME": str(tmp_path)}
  tmp_base = tmp_path / paths.APP_DIR_NAME
  assert (
      paths.default_plugins_dir(platform="linux", env=tmp_env, home=tmp_path)
      == tmp_base / "plugins"
  )
  assert (
      paths.plugin_packages_dir(
          python_version="3.13", platform="linux", env=tmp_env, home=tmp_path
      )
      == tmp_base / "plugin-packages" / "py3.13"
  )
  assert (
      paths.registry_file(platform="linux", env=tmp_env, home=tmp_path)
      == tmp_base / "plugins_registry.json"
  )


def test_is_shared_pymol_dir(tmp_path: pathlib.Path) -> None:
  """Detects ~/.pymol/startup and subdirs as shared with other PyMOLs.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_home = tmp_path / "home"
  tmp_shared = tmp_home / ".pymol" / "startup"
  tmp_private = tmp_home / ".local" / "share" / "PyMOL-Open-Source" / "plugins"
  assert paths.is_shared_pymol_dir(tmp_shared, home=tmp_home) is True
  assert paths.is_shared_pymol_dir(tmp_private, home=tmp_home) is False


def test_registry_defaults_roundtrip_and_corrupt_recovery(
    tmp_path: pathlib.Path,
) -> None:
  """Registry handles missing/corrupt files, atomic saves, and round-trips.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_file = tmp_path / "plugins_registry.json"
  tmp_reg = registry.PluginRegistry(
      tmp_file, default_plugins_dir=tmp_path / "plugins"
  )
  tmp_initial = tmp_reg.load()
  assert tmp_initial.install_dir is None
  assert tmp_initial.load_new_at_start is True
  assert tmp_initial.catalog_url == registry.DEFAULT_CATALOG_URL
  assert tmp_initial.network_access_allowed is None
  assert tmp_initial.plugins == {}

  tmp_record = registry.PluginRecord(
      name="demo_plugin",
      source_kind="catalog",
      source_ref="https://example.com/demo.zip",
      version="1.2.3",
      sha256="abc123",
      install_dir=str(tmp_path / "plugins"),
      catalog_name="demo_plugin",
  )
  tmp_reg.set_record(tmp_record)
  tmp_reg.set_install_dir(tmp_path / "custom_plugins")
  tmp_reg.set_autoload_override("demo_plugin", False)

  tmp_reloaded = registry.PluginRegistry(
      tmp_file, default_plugins_dir=tmp_path / "plugins"
  )
  tmp_data = tmp_reloaded.load()
  assert tmp_data.plugins["demo_plugin"] == tmp_record
  assert tmp_reloaded.get_install_dir() == tmp_path / "custom_plugins"
  assert tmp_data.autoload_overrides["demo_plugin"] is False

  tmp_reg.remove_record("demo_plugin")
  assert "demo_plugin" not in tmp_reloaded.load().plugins

  tmp_file.write_text("{broken json", encoding="utf-8")
  tmp_recovered = tmp_reloaded.load()
  assert tmp_recovered.plugins == {}
  assert tmp_recovered.catalog_url == registry.DEFAULT_CATALOG_URL


def test_registry_deferred_deletions_flush(tmp_path: pathlib.Path) -> None:
  """Deferred deletions remove files and directories when flushed.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_file = tmp_path / "plugins_registry.json"
  tmp_reg = registry.PluginRegistry(
      tmp_file, default_plugins_dir=tmp_path / "plugins"
  )
  tmp_target_file = tmp_path / "stale.pyd"
  tmp_target_file.write_bytes(b"binary")
  tmp_target_dir = tmp_path / "stale_pkg"
  tmp_target_dir.mkdir()
  (tmp_target_dir / "__init__.py").write_text("", encoding="utf-8")
  tmp_missing = tmp_path / "already_gone.py"

  tmp_reg.add_deferred_deletion(str(tmp_target_file))
  tmp_reg.add_deferred_deletion(str(tmp_target_dir))
  tmp_reg.add_deferred_deletion(str(tmp_missing))

  tmp_remaining = tmp_reg.flush_deferred_deletions()
  assert tmp_remaining == []
  assert not tmp_target_file.exists()
  assert not tmp_target_dir.exists()
  assert tmp_reg.load().deferred_deletions == []


def test_paths_survive_missing_home_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Falls back cleanly when pathlib.Path.home() fails on sandboxed Windows.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """

  def _broken_home() -> pathlib.Path:
    """Simulates Windows sandboxed Python with unset user profile vars.

    Returns:
      Never returns because RuntimeError is always raised.

    Raises:
      RuntimeError: Always raised to mimic Path.home() without USERPROFILE.
    """
    raise RuntimeError("Could not determine home directory.")

  monkeypatch.setattr(pathlib.Path, "home", staticmethod(_broken_home))

  tmp_local = tmp_path / "Local"
  assert (
      paths.user_data_dir(
          platform="win32", env={"LOCALAPPDATA": str(tmp_local)}
      )
      == tmp_local / paths.APP_DIR_NAME
  )
  assert (
      paths.user_cache_dir(
          platform="win32", env={"LOCALAPPDATA": str(tmp_local)}
      )
      == tmp_local / paths.APP_DIR_NAME / "Cache"
  )
  assert (
      paths.user_data_dir(platform="win32", env={"TEST_TMPDIR": str(tmp_path)})
      == tmp_path / "AppData" / "Local" / paths.APP_DIR_NAME
  )
  assert paths.catalog_cache_file(
      platform="win32", env={"TEST_TMPDIR": str(tmp_path)}
  ) == (
      tmp_path
      / "AppData"
      / "Local"
      / paths.APP_DIR_NAME
      / "Cache"
      / "plugin_catalog.json"
  )
  assert (
      paths.is_shared_pymol_dir(
          tmp_path / "other", env={"TEST_TMPDIR": str(tmp_path)}
      )
      is False
  )
