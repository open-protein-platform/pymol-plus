# SPDX-License-Identifier: BSD-3-Clause
"""Persistent provenance, settings, and deferred cleanup store for plugins."""

from __future__ import annotations

import dataclasses
import json
import os
import pathlib
import shutil
import tempfile

from pymol3._plugins import paths

DEFAULT_CATALOG_URL = (
    "https://raw.githubusercontent.com/open-protein-platform/pymol-plus/"
    "production/distribution/plugin_catalog/catalog.json"
)
"""Default HTTPS URL of the curated PyMOL+ plugin catalog JSON."""

VALID_SOURCE_KINDS = frozenset(
    {"catalog", "url", "github", "pymolwiki", "local"}
)
"""Supported provenance kinds recorded for installed plugins."""


@dataclasses.dataclass(frozen=True)
class PluginRecord:
  """Provenance metadata recorded when PyMOL+ installs a plugin.

  Attributes:
    name: Plugin module name under ``pmg_tk.startup``.
    source_kind: Origin kind (``catalog``, ``url``, ``github``, ``pymolwiki``,
      or ``local``).
    source_ref: Canonical source identifier (URL, catalog name, or local path).
    version: Installed version string at install time.
    sha256: Hexadecimal SHA-256 of the downloaded archive/file, if applicable.
    install_dir: Directory where the plugin was installed.
    catalog_name: Matching catalog entry ``name`` when installed from catalog.
  """

  name: str
  source_kind: str
  source_ref: str
  version: str = ""
  sha256: str = ""
  install_dir: str = ""
  catalog_name: str = ""


@dataclasses.dataclass(frozen=True)
class RegistryData:
  """Complete persistent state stored in ``plugins_registry.json``.

  Attributes:
    install_dir: User-chosen plugin install directory, or None for default.
    load_new_at_start: Whether newly installed plugins load at PyMOL startup.
    catalog_url: Active catalog JSON URL.
    network_access_allowed: Remembered network permission, or None if unasked.
    plugins: Mapping from plugin name to its ``PluginRecord``.
    autoload_overrides: Autoload flags for PyMOL+-isolated plugins.
    deferred_deletions: File or folder paths pending removal on next startup.
  """

  install_dir: str | None = None
  load_new_at_start: bool = True
  catalog_url: str = DEFAULT_CATALOG_URL
  network_access_allowed: bool | None = None
  plugins: dict[str, PluginRecord] = dataclasses.field(default_factory=dict)
  autoload_overrides: dict[str, bool] = dataclasses.field(default_factory=dict)
  deferred_deletions: list[str] = dataclasses.field(default_factory=list)


def _record_from_dict(name: str, raw: object) -> PluginRecord | None:
  """Parses a serialized ``PluginRecord`` mapping, returning None if invalid.

  Args:
    name: Fallback plugin name key.
    raw: Deserialized JSON value.

  Returns:
    Constructed ``PluginRecord`` or None when malformed.
  """
  if not isinstance(raw, dict):
    return None
  tmp_kind = str(raw.get("source_kind", "local"))
  if tmp_kind not in VALID_SOURCE_KINDS:
    tmp_kind = "local"
  return PluginRecord(
      name=str(raw.get("name", name) or name),
      source_kind=tmp_kind,
      source_ref=str(raw.get("source_ref", "")),
      version=str(raw.get("version", "")),
      sha256=str(raw.get("sha256", "")),
      install_dir=str(raw.get("install_dir", "")),
      catalog_name=str(raw.get("catalog_name", "")),
  )


def _delete_path(target: pathlib.Path) -> bool:
  """Removes a file or directory tree, returning True if gone afterwards.

  Args:
    target: Path scheduled for removal.

  Returns:
    True when ``target`` no longer exists on disk, False on ``OSError``.
  """
  if not target.exists() and not target.is_symlink():
    return True
  try:
    if target.is_dir() and not target.is_symlink():
      shutil.rmtree(target)
    else:
      target.unlink()
  except OSError:
    return False
  return not target.exists() and not target.is_symlink()


class PluginRegistry:
  """Atomic JSON store for plugin provenance, preferences, and cleanups."""

  def __init__(
      self,
      path: pathlib.Path | None = None,
      default_plugins_dir: pathlib.Path | None = None,
  ) -> None:
    """Initializes the registry backed by ``path``.

    Args:
      path: Path to ``plugins_registry.json``; defaults to
        ``paths.registry_file()``.
      default_plugins_dir: Fallback install dir; defaults to
        ``paths.default_plugins_dir()``.
    """
    self._path = paths.registry_file() if path is None else path
    """JSON storage path."""
    self._default_plugins_dir = (
        paths.default_plugins_dir()
        if default_plugins_dir is None
        else default_plugins_dir
    )
    """Default PyMOL+ plugin install directory."""

  @property
  def path(self) -> pathlib.Path:
    """Path to the underlying JSON file."""
    return self._path

  def load(self) -> RegistryData:
    """Reads and validates registry state, falling back to defaults if corrupt.

    Returns:
      Parsed ``RegistryData`` instance.
    """
    if not self._path.is_file():
      return RegistryData()
    try:
      tmp_raw = json.loads(self._path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
      return RegistryData()
    if not isinstance(tmp_raw, dict):
      return RegistryData()

    tmp_install_dir = tmp_raw.get("install_dir")
    tmp_parsed_dir = (
        str(tmp_install_dir)
        if isinstance(tmp_install_dir, str) and tmp_install_dir.strip()
        else None
    )
    tmp_catalog_url = tmp_raw.get("catalog_url")
    if not isinstance(tmp_catalog_url, str) or not tmp_catalog_url.strip():
      tmp_catalog_url = DEFAULT_CATALOG_URL
    tmp_network = tmp_raw.get("network_access_allowed")
    if not isinstance(tmp_network, bool):
      tmp_network = None

    tmp_plugins: dict[str, PluginRecord] = {}
    tmp_raw_plugins = tmp_raw.get("plugins")
    if isinstance(tmp_raw_plugins, dict):
      for tmp_name, tmp_entry in tmp_raw_plugins.items():
        tmp_record = _record_from_dict(str(tmp_name), tmp_entry)
        if tmp_record is not None:
          tmp_plugins[tmp_record.name] = tmp_record

    tmp_autoload: dict[str, bool] = {}
    tmp_raw_autoload = tmp_raw.get("autoload_overrides")
    if isinstance(tmp_raw_autoload, dict):
      for tmp_name, tmp_flag in tmp_raw_autoload.items():
        if isinstance(tmp_flag, bool):
          tmp_autoload[str(tmp_name)] = tmp_flag

    tmp_deferred: list[str] = []
    tmp_raw_deferred = tmp_raw.get("deferred_deletions")
    if isinstance(tmp_raw_deferred, list):
      tmp_deferred = [
          str(tmp_item)
          for tmp_item in tmp_raw_deferred
          if isinstance(tmp_item, str) and tmp_item.strip()
      ]

    return RegistryData(
        install_dir=tmp_parsed_dir,
        load_new_at_start=bool(tmp_raw.get("load_new_at_start", True)),
        catalog_url=tmp_catalog_url,
        network_access_allowed=tmp_network,
        plugins=tmp_plugins,
        autoload_overrides=tmp_autoload,
        deferred_deletions=tmp_deferred,
    )

  def save(self, data: RegistryData) -> None:
    """Atomically writes ``data`` to the registry JSON file.

    Args:
      data: State snapshot to persist.
    """
    self._path.parent.mkdir(parents=True, exist_ok=True)
    tmp_payload = {
        "install_dir": data.install_dir,
        "load_new_at_start": data.load_new_at_start,
        "catalog_url": data.catalog_url,
        "network_access_allowed": data.network_access_allowed,
        "plugins": {
            tmp_name: dataclasses.asdict(tmp_record)
            for tmp_name, tmp_record in sorted(data.plugins.items())
        },
        "autoload_overrides": dict(sorted(data.autoload_overrides.items())),
        "deferred_deletions": list(data.deferred_deletions),
    }
    tmp_fd, tmp_name = tempfile.mkstemp(
        dir=str(self._path.parent),
        prefix=f".{self._path.name}.",
        suffix=".tmp",
    )
    tmp_path = pathlib.Path(tmp_name)
    try:
      with os.fdopen(tmp_fd, "w", encoding="utf-8") as tmp_handle:
        json.dump(tmp_payload, tmp_handle, indent=2, sort_keys=True)
        tmp_handle.write("\n")
      os.replace(tmp_path, self._path)
    finally:
      if tmp_path.exists():
        try:
          tmp_path.unlink()
        except OSError:
          pass

  def get_install_dir(self) -> pathlib.Path:
    """Returns the configured plugin install directory or the PyMOL+ default.

    Returns:
      Target installation directory path.
    """
    tmp_data = self.load()
    if tmp_data.install_dir:
      return pathlib.Path(tmp_data.install_dir)
    return self._default_plugins_dir

  def set_install_dir(self, path: pathlib.Path | None) -> None:
    """Persists a new install directory, or None to revert to the default.

    Args:
      path: Chosen directory path, or None.
    """
    tmp_data = self.load()
    tmp_updated = dataclasses.replace(
        tmp_data, install_dir=None if path is None else str(path)
    )
    self.save(tmp_updated)

  def get_record(self, name: str) -> PluginRecord | None:
    """Returns the provenance record for ``name``, or None if absent.

    Args:
      name: Plugin module name.

    Returns:
      Matching ``PluginRecord`` or None.
    """
    return self.load().plugins.get(name)

  def set_record(self, record: PluginRecord) -> None:
    """Inserts or updates ``record`` in the registry.

    Args:
      record: Provenance record to save.
    """
    tmp_data = self.load()
    tmp_plugins = dict(tmp_data.plugins)
    tmp_plugins[record.name] = record
    self.save(dataclasses.replace(tmp_data, plugins=tmp_plugins))

  def remove_record(self, name: str) -> None:
    """Removes provenance and autoload override entries for ``name``.

    Args:
      name: Plugin module name.
    """
    tmp_data = self.load()
    tmp_plugins = dict(tmp_data.plugins)
    tmp_plugins.pop(name, None)
    tmp_autoload = dict(tmp_data.autoload_overrides)
    tmp_autoload.pop(name, None)
    self.save(
        dataclasses.replace(
            tmp_data, plugins=tmp_plugins, autoload_overrides=tmp_autoload
        )
    )

  def set_autoload_override(self, name: str, enabled: bool) -> None:
    """Stores an autoload preference for an isolated PyMOL+ plugin.

    Args:
      name: Plugin module name.
      enabled: Whether the plugin should load on startup.
    """
    tmp_data = self.load()
    tmp_autoload = dict(tmp_data.autoload_overrides)
    tmp_autoload[name] = bool(enabled)
    self.save(dataclasses.replace(tmp_data, autoload_overrides=tmp_autoload))

  def set_load_new_at_start(self, enabled: bool) -> None:
    """Stores whether newly installed plugins should load at startup.

    Args:
      enabled: New default flag.
    """
    tmp_data = self.load()
    self.save(dataclasses.replace(tmp_data, load_new_at_start=bool(enabled)))

  def set_catalog_url(self, url: str) -> None:
    """Stores the active catalog URL.

    Args:
      url: HTTPS URL, or empty string to revert to ``DEFAULT_CATALOG_URL``.
    """
    tmp_data = self.load()
    tmp_clean = url.strip() or DEFAULT_CATALOG_URL
    self.save(dataclasses.replace(tmp_data, catalog_url=tmp_clean))

  def set_network_access_allowed(self, allowed: bool | None) -> None:
    """Stores the remembered user choice for network downloads.

    Args:
      allowed: True, False, or None to ask again.
    """
    tmp_data = self.load()
    self.save(dataclasses.replace(tmp_data, network_access_allowed=allowed))

  def add_deferred_deletion(self, target_path: str) -> None:
    """Queues ``target_path`` for deletion on the next startup.

    Args:
      target_path: File or directory path that could not be deleted live.
    """
    tmp_data = self.load()
    tmp_list = list(tmp_data.deferred_deletions)
    if target_path not in tmp_list:
      tmp_list.append(target_path)
    self.save(dataclasses.replace(tmp_data, deferred_deletions=tmp_list))

  def flush_deferred_deletions(self) -> list[str]:
    """Attempts to delete all queued paths and keeps only those still locked.

    Returns:
      List of paths that still could not be removed.
    """
    tmp_data = self.load()
    if not tmp_data.deferred_deletions:
      return []
    tmp_remaining: list[str] = []
    for tmp_item in tmp_data.deferred_deletions:
      if not _delete_path(pathlib.Path(tmp_item)):
        tmp_remaining.append(tmp_item)
    if tmp_remaining != tmp_data.deferred_deletions:
      self.save(
          dataclasses.replace(tmp_data, deferred_deletions=tmp_remaining)
      )
    return tmp_remaining
