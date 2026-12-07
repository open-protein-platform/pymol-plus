# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Dialog-free batch install, uninstall, and plugin-list service."""

from __future__ import annotations

import dataclasses
import json
import os
import pathlib
import shutil
import tempfile
from collections.abc import Callable
from collections.abc import Sequence

import pymol.plugins
from pmg_tk import startup
from pymol.plugins import installation
from pymol3._plugins import catalog
from pymol3._plugins import dependencies
from pymol3._plugins import paths
from pymol3._plugins import registry
from pymol3._plugins import sources
from pymol3._plugins import tracker

PLUGIN_LIST_FORMAT_VERSION = 1
"""Schema version written into exported plugin list JSON files."""

SHARED_FOLDER_PIP_NOTE = (
    "Pip packages installed for plugins are available only in PyMOL+."
)
"""Notice shown when installing into a directory shared with other PyMOLs."""


@dataclasses.dataclass(frozen=True)
class PluginStatusEntry:
  """Snapshot row describing one installed or restart-pending plugin.

  Attributes:
    name: Plugin module name.
    version: Version string reported by metadata or provenance.
    source_kind: Origin kind (catalog, url, github, pymolwiki,
      local, or builtin).
    source_ref: Canonical URL, catalog name, or local source path.
    folder: Parent folder containing the plugin on disk.
    is_default_folder: True when installed in the configured PyMOL+ folder.
    status: One of loaded, off_at_start, not_loaded, failed,
      or restart_pending.
    autoload: Whether the plugin is enabled to load on PyMOL startup.
    loaded: True when currently loaded in this PyMOL session.
    load_error: Failure message when status == "failed".
    restart_reasons: Pending cleanup reasons when status is
      "restart_pending".
    catalog_name: Catalog entry identifier if installed from the catalog.
    update_available_version: Newer catalog version string if available.
  """

  name: str
  version: str
  source_kind: str
  source_ref: str
  folder: str
  is_default_folder: bool
  status: str
  autoload: bool
  loaded: bool
  load_error: str | None = None
  restart_reasons: tuple[str, ...] = ()
  catalog_name: str = ""
  update_available_version: str = ""


@dataclasses.dataclass(frozen=True)
class PlannedPlugin:
  """One resolved plugin item inside a batch InstallPlan.

  Attributes:
    source: Original source string supplied by the caller.
    name: Resolved module name, or None when resolution failed.
    resolved: Resolved payload metadata, or None when resolution failed.
    version: Resolved plugin version string.
    installed_version: Existing installed version if already present, else None.
    requirements: Pip requirements declared by the plugin.
    warnings: Human-readable warnings shown in the confirmation sheet.
    error: Resolution error message, or None when ready to install.
  """

  source: str
  name: str | None
  resolved: sources.ResolvedPlugin | None
  version: str
  installed_version: str | None
  requirements: tuple[str, ...]
  warnings: tuple[str, ...]
  error: str | None = None


@dataclasses.dataclass(frozen=True)
class InstallPlan:
  """Prepared batch install awaiting user confirmation.

  Attributes:
    install_dir: Target folder where plugins will be copied.
    items: Resolved items (including any resolution failures).
    staging_dir: Temporary root holding staged payloads.
    shared_folder_note: Optional warning when install_dir is shared.
  """

  install_dir: pathlib.Path
  items: tuple[PlannedPlugin, ...]
  staging_dir: pathlib.Path
  shared_folder_note: str | None = None

  def cleanup(self) -> None:
    """Deletes temporary staged files created during planning."""
    shutil.rmtree(self.staging_dir, ignore_errors=True)


@dataclasses.dataclass(frozen=True)
class InstallItemResult:
  """Outcome for one item in an executed batch install.

  Attributes:
    source: Original source string.
    name: Plugin name (or fallback label when resolution failed).
    ok: True when copied and loaded without error.
    message: Human-readable result or error message.
    citation_required: True when plugin metadata requests citation.
    warnings: Any warnings carried from planning.
  """

  source: str
  name: str
  ok: bool
  message: str
  citation_required: bool = False
  warnings: tuple[str, ...] = ()


@dataclasses.dataclass(frozen=True)
class BatchInstallResult:
  """Aggregate result of executing an InstallPlan.

  Attributes:
    results: Per-plugin installation outcomes.
    cancelled: True if execution stopped early due to user cancellation.
  """

  results: tuple[InstallItemResult, ...]
  cancelled: bool = False


@dataclasses.dataclass(frozen=True)
class BatchUninstallResult:
  """Aggregate result of uninstalling one or more plugins.

  Attributes:
    results: Per-plugin UninstallResult entries.
  """

  results: tuple[tracker.UninstallResult, ...]


@dataclasses.dataclass(frozen=True)
class ExportedPluginList:
  """Serialized representation of installed plugins for machine setup.

  Attributes:
    format_version: Format version integer (currently 1).
    plugins: Tuple of exported plugin dictionaries.
  """

  format_version: int
  plugins: tuple[dict[str, str], ...]


@dataclasses.dataclass(frozen=True)
class ParsedPluginList:
  """Result of reading an exported plugin list JSON file.

  Attributes:
    installable_sources: Remote/catalog sources ready for batch install.
    skipped_local: Names of local-only plugins that cannot be reinstalled.
    source_hints: Optional resolution hints keyed by installable source URL.
    catalog_entries: Matched CatalogEntry objects referenced in the list.
  """

  installable_sources: tuple[str, ...]
  skipped_local: tuple[str, ...]
  source_hints: dict[str, dict[str, object]] = dataclasses.field(
      default_factory=dict
  )
  catalog_entries: tuple[catalog.CatalogEntry, ...] = ()


def _shared_folder_note(install_dir: pathlib.Path) -> str | None:
  """Returns the shared-folder pip warning if install_dir is shared.

  Args:
    install_dir: Target plugin directory.

  Returns:
    SHARED_FOLDER_PIP_NOTE or None.
  """
  if paths.is_shared_pymol_dir(install_dir):
    return SHARED_FOLDER_PIP_NOTE
  return None


def _build_warnings(
    resolved: sources.ResolvedPlugin,
    seen_names: set[str],
) -> tuple[str | None, tuple[str, ...]]:
  """Builds confirmation warnings and existing-version lookup for a plugin.

  Args:
    resolved: Successfully staged plugin payload.
    seen_names: Plugin names already encountered earlier in this batch.

  Returns:
    (installed_version, warnings_tuple).
  """
  tmp_warnings: list[str] = []
  tmp_installed_version: str | None = None
  if resolved.name in seen_names:
    tmp_warnings.append("Duplicate plugin name in this batch")
  tmp_existing = pymol.plugins.plugins.get(resolved.name)
  if tmp_existing is not None:
    tmp_installed_version = tmp_existing.get_version()
    tmp_cmp = installation.cmp_version(
        resolved.version, tmp_installed_version
    )
    if tmp_cmp < 0 and tmp_installed_version:
      tmp_warnings.append(
          f"Older than installed version {tmp_installed_version}"
      )
    else:
      tmp_label = tmp_installed_version or "unknown version"
      tmp_warnings.append(f"Already installed ({tmp_label})")
  if resolved.source_kind in ("url", "github", "pymolwiki"):
    tmp_warnings.append("From an unknown URL")
  return tmp_installed_version, tuple(tmp_warnings)


def _atomic_copy_payload(
    resolved: sources.ResolvedPlugin, install_dir: pathlib.Path
) -> pathlib.Path:
  """Copies a staged plugin into install_dir without leaving partial files.

  Args:
    resolved: Staged plugin payload.
    install_dir: Destination plugin folder.

  Returns:
    Path to the installed .py or __init__.py entry file.
  """
  install_dir.mkdir(parents=True, exist_ok=True)
  tmp_suffix = ".py" if not resolved.is_package else ""
  tmp_target = install_dir / f"{resolved.name}{tmp_suffix}"
  tmp_stage_copy = install_dir / f".tmp_{resolved.name}_{os.getpid()}"
  if tmp_stage_copy.exists():
    if tmp_stage_copy.is_dir():
      shutil.rmtree(tmp_stage_copy)
    else:
      tmp_stage_copy.unlink()

  try:
    if resolved.is_package:
      tmp_old_file = install_dir / f"{resolved.name}.py"
      if tmp_old_file.exists() or tmp_old_file.is_symlink():
        tracker._delete_plugin_files(str(tmp_old_file))
      shutil.copytree(
          resolved.staged_path,
          tmp_stage_copy,
          ignore=shutil.ignore_patterns(".git", "__pycache__"),
      )
      if tmp_target.exists():
        shutil.rmtree(tmp_target)
      os.replace(tmp_stage_copy, tmp_target)
      tracker._clear_plugin_bytecode(str(tmp_target / "__init__.py"))
      return tmp_target / "__init__.py"

    tmp_old_dir = install_dir / resolved.name
    if tmp_old_dir.is_dir():
      tracker._delete_plugin_files(str(tmp_old_dir / "__init__.py"))
      if tmp_old_dir.exists():
        shutil.rmtree(tmp_old_dir, ignore_errors=True)
    shutil.copy2(resolved.staged_path, tmp_stage_copy)
    if tmp_target.exists():
      tmp_target.unlink()
    os.replace(tmp_stage_copy, tmp_target)
    tracker._clear_plugin_bytecode(str(tmp_target))
    return tmp_target
  finally:
    if tmp_stage_copy.exists():
      if tmp_stage_copy.is_dir():
        shutil.rmtree(tmp_stage_copy, ignore_errors=True)
      else:
        tmp_stage_copy.unlink(missing_ok=True)


class PluginService:
  """Dialog-free coordinator for discovery, batch install, and removal."""

  def __init__(
      self,
      plugin_registry: registry.PluginRegistry | None = None,
      plugin_tracker: tracker.PluginTracker | None = None,
      opener: Callable[..., object] | None = None,
      catalog_client: catalog.CatalogClient | None = None,
      dependency_installer: dependencies.DependencyInstaller | None = None,
  ) -> None:
    """Initializes the service with registry, tracker, opener, and catalog.

    Args:
      plugin_registry: Optional provenance/settings registry.
      plugin_tracker: Optional load tracker / uninstaller.
      opener: Optional mockable urlopen callable for network requests.
      catalog_client: Optional curated CatalogClient.
      dependency_installer: Optional pip wheel DependencyInstaller.
    """
    self._registry = (
        registry.PluginRegistry()
        if plugin_registry is None
        else plugin_registry
    )
    """Provenance and settings registry."""
    self._tracker = (
        tracker.get_default_tracker()
        if plugin_tracker is None
        else plugin_tracker
    )
    """Runtime load tracker and live uninstaller."""
    self._opener = opener
    """Optional custom URL opener for tests."""
    self._catalog_client = (
        catalog.CatalogClient(opener=opener)
        if catalog_client is None
        else catalog_client
    )
    """Curated catalog client with caching and offline fallback."""
    self._dependencies = (
        dependencies.DependencyInstaller()
        if dependency_installer is None
        else dependency_installer
    )
    """Isolated wheel-only pip dependency installer."""
    self._restart_pending: dict[str, PluginStatusEntry] = {}
    """Plugins removed this session that still await an app restart."""

  @property
  def registry(self) -> registry.PluginRegistry:
    """Underlying PluginRegistry instance."""
    return self._registry

  @property
  def tracker(self) -> tracker.PluginTracker:
    """Underlying PluginTracker instance."""
    return self._tracker

  @property
  def catalog_client(self) -> catalog.CatalogClient:
    """Underlying curated CatalogClient instance."""
    return self._catalog_client

  def load_catalog(
      self, force_refresh: bool = False, allow_network: bool = True
  ) -> catalog.CatalogSnapshot:
    """Loads the curated catalog from cache, HTTPS remote, or offline copy.

    Args:
      force_refresh: Bypass TTL cache when True.
      allow_network: Permit remote HTTPS fetch when True.

    Returns:
      CatalogSnapshot describing entries and offline/cache provenance.
    """
    tmp_url = self._registry.load().catalog_url
    return self._catalog_client.load(
        tmp_url, force_refresh=force_refresh, allow_network=allow_network
    )

  def get_install_dir(self) -> pathlib.Path:
    """Returns the currently configured target directory for new plugins.

    Returns:
      Configured directory path.
    """
    return self._registry.get_install_dir()

  def set_install_dir(self, path: pathlib.Path | None) -> None:
    """Updates the configured target directory for new plugins.

    Args:
      path: Chosen directory path, or None to revert to the PyMOL+ default.
    """
    self._registry.set_install_dir(path)

  def get_startup_paths(self) -> list[str]:
    """Returns user-configured startup plugin folders.

    Returns:
      List of startup directory strings.
    """
    return list(pymol.plugins.get_startup_path(True))

  def set_startup_paths(self, plugin_paths: list[str]) -> None:
    """Updates user startup plugin paths, keeping PyMOL+'s private dir safe.

    Args:
      plugin_paths: Ordered list of startup directory strings.
    """
    tmp_private = str(self.get_install_dir())
    tmp_keep_private = not paths.is_shared_pymol_dir(
        pathlib.Path(tmp_private)
    )
    tmp_public = (
        [tmp_path for tmp_path in plugin_paths if tmp_path != tmp_private]
        if tmp_keep_private
        else list(plugin_paths)
    )
    pymol.plugins.set_startup_path(tmp_public, autosave=True)
    if tmp_keep_private and tmp_private in plugin_paths:
      self._tracker.ensure_private_startup_path()

  def get_load_new_at_start(self) -> bool:
    """Returns whether newly installed plugins default to autoload enabled.

    Returns:
      True when new plugins load automatically at startup.
    """
    return self._registry.load().load_new_at_start

  def set_load_new_at_start(self, enabled: bool) -> None:
    """Sets whether newly installed plugins default to autoload enabled.

    Args:
      enabled: New default autoload flag.
    """
    self._registry.set_load_new_at_start(enabled)

  def get_plugin_info(self, name: str) -> pymol.plugins.PluginInfo | None:
    """Looks up PluginInfo by plugin name.

    Args:
      name: Plugin name.

    Returns:
      PluginInfo or None when absent.
    """
    return pymol.plugins.plugins.get(name)

  def list_installed(
      self,
      catalog_entries: Sequence[catalog.CatalogEntry] = (),
  ) -> list[PluginStatusEntry]:
    """Returns sorted status rows for active and restart-pending plugins.

    Args:
      catalog_entries: Optional catalog entries to detect available updates.

    Returns:
      List of PluginStatusEntry rows sorted case-insensitively by name.
    """
    tmp_reg_data = self._registry.load()
    tmp_default_dir = self.get_install_dir()
    try:
      tmp_default_resolved = tmp_default_dir.resolve()
    except OSError:
      tmp_default_resolved = tmp_default_dir
    tmp_catalog_map = {
        tmp_entry.name: tmp_entry for tmp_entry in catalog_entries
    }

    tmp_entries: dict[str, PluginStatusEntry] = dict(self._restart_pending)
    for tmp_name, tmp_plugin in pymol.plugins.plugins.items():
      tmp_record = tmp_reg_data.plugins.get(tmp_name)
      tmp_state = self._tracker.get_state(tmp_name)
      tmp_folder = self._plugin_folder(tmp_plugin.filename)
      try:
        tmp_is_default = tmp_folder.resolve() == tmp_default_resolved
      except OSError:
        tmp_is_default = tmp_folder == tmp_default_dir

      if tmp_state is not None and tmp_state.load_error:
        tmp_status = "failed"
        tmp_error = tmp_state.load_error
      elif tmp_plugin.loaded:
        tmp_status = "loaded"
        tmp_error = None
      elif not tmp_plugin.autoload:
        tmp_status = "off_at_start"
        tmp_error = None
      else:
        tmp_status = "not_loaded"
        tmp_error = None

      tmp_version = tmp_plugin.get_version()
      if not tmp_version and tmp_record is not None:
        tmp_version = tmp_record.version
      tmp_source_kind = (
          tmp_record.source_kind if tmp_record is not None else "local"
      )
      tmp_source_ref = (
          tmp_record.source_ref
          if tmp_record is not None
          else tmp_plugin.filename
      )
      tmp_catalog_name = (
          tmp_record.catalog_name if tmp_record is not None else ""
      )
      tmp_update_version = ""
      tmp_cat_key = tmp_catalog_name or (
          tmp_name if tmp_source_kind == "catalog" else ""
      )
      tmp_cat_entry = tmp_catalog_map.get(tmp_cat_key)
      if tmp_cat_entry is not None and catalog.is_update_available(
          tmp_version, tmp_cat_entry.version
      ):
        tmp_update_version = tmp_cat_entry.version
      tmp_entries[tmp_name] = PluginStatusEntry(
          name=tmp_name,
          version=tmp_version,
          source_kind=tmp_source_kind,
          source_ref=tmp_source_ref,
          folder=str(tmp_folder),
          is_default_folder=tmp_is_default,
          status=tmp_status,
          autoload=bool(tmp_plugin.autoload),
          loaded=bool(tmp_plugin.loaded),
          load_error=tmp_error,
          catalog_name=tmp_catalog_name,
          update_available_version=tmp_update_version,
      )

    return sorted(tmp_entries.values(), key=lambda tmp_e: tmp_e.name.lower())

  def find_updates(
      self, catalog_entries: Sequence[catalog.CatalogEntry]
  ) -> list[catalog.CatalogEntry]:
    """Returns catalog entries offering updates for installed plugins.

    Args:
      catalog_entries: Available curated catalog entries.

    Returns:
      List of CatalogEntry objects whose version exceeds installed versions.
    """
    tmp_catalog_map = {
        tmp_entry.name: tmp_entry for tmp_entry in catalog_entries
    }
    tmp_updates: list[catalog.CatalogEntry] = []
    for tmp_row in self.list_installed(catalog_entries=catalog_entries):
      if (
          tmp_row.status == "restart_pending"
          or not tmp_row.update_available_version
      ):
        continue
      tmp_key = tmp_row.catalog_name or tmp_row.name
      tmp_entry = tmp_catalog_map.get(tmp_key)
      if tmp_entry is not None:
        tmp_updates.append(tmp_entry)
    return tmp_updates

  def plan_catalog_install(
      self,
      entries: Sequence[catalog.CatalogEntry],
      install_dir: pathlib.Path | None = None,
  ) -> InstallPlan:
    """Stages and verifies curated catalog entries for batch confirmation.

    Args:
      entries: Selected CatalogEntry objects.
      install_dir: Optional target folder override.

    Returns:
      Prepared InstallPlan with SHA-256 verification and requirements.
    """
    tmp_hints: dict[str, dict[str, object]] = {}
    tmp_sources: list[str] = []
    for tmp_entry in entries:
      tmp_sources.append(tmp_entry.url)
      tmp_hints[tmp_entry.url] = {
          "expected_sha256": tmp_entry.sha256,
          "source_kind": "catalog",
          "catalog_name": tmp_entry.name,
          "version": tmp_entry.version,
          "requirements": tmp_entry.requirements,
      }
    return self.plan_install(
        tmp_sources, install_dir=install_dir, source_hints=tmp_hints
    )

  def _plugin_folder(self, filename: str) -> pathlib.Path:
    """Computes the startup directory owning filename.

    Args:
      filename: Entry .py or __init__.py path.

    Returns:
      Startup parent folder containing the plugin.
    """
    tmp_path = pathlib.Path(filename)
    if tmp_path.name == "__init__.py":
      return tmp_path.parent.parent
    return tmp_path.parent

  def plan_install(
      self,
      sources_input: Sequence[str | pathlib.Path],
      install_dir: pathlib.Path | None = None,
      source_hints: dict[str, dict[str, object]] | None = None,
  ) -> InstallPlan:
    """Resolves every source in a batch and prepares one confirmation plan.

    Args:
      sources_input: Local paths, folders, archives, or remote URLs.
      install_dir: Target folder override, or None for configured install dir.
      source_hints: Optional per-source metadata (expected_sha256,
        source_kind, catalog_name, version, requirements).

    Returns:
      InstallPlan holding resolved items, warnings, errors, and staging dir.
    """
    tmp_target_dir = (
        self.get_install_dir() if install_dir is None else install_dir
    )
    tmp_staging = pathlib.Path(
        tempfile.mkdtemp(prefix="pymol3_plugin_stage_")
    )
    tmp_hints = source_hints or {}
    tmp_planned: list[PlannedPlugin] = []
    tmp_seen_names: set[str] = set()

    for tmp_raw_source in sources_input:
      tmp_source_str = str(tmp_raw_source).strip()
      tmp_hint = tmp_hints.get(tmp_source_str, {})
      try:
        tmp_resolved = sources.resolve_source(
            tmp_source_str,
            tmp_staging,
            expected_sha256=str(tmp_hint.get("expected_sha256", "")),
            source_kind_hint=str(tmp_hint.get("source_kind", "")),
            catalog_name=str(tmp_hint.get("catalog_name", "")),
            opener=self._opener,
        )
        tmp_hint_version = str(tmp_hint.get("version", "")).strip()
        tmp_hint_reqs_raw = tmp_hint.get("requirements", ())
        tmp_hint_reqs = (
            tuple(str(tmp_requirement) for tmp_requirement in tmp_hint_reqs_raw)
            if isinstance(tmp_hint_reqs_raw, (list, tuple))
            else ()
        )
        tmp_merged_reqs = tuple(
            dict.fromkeys((*tmp_hint_reqs, *tmp_resolved.requirements))
        )
        tmp_effective_version = tmp_resolved.version or tmp_hint_version
        if (
            tmp_effective_version != tmp_resolved.version
            or tmp_merged_reqs != tmp_resolved.requirements
        ):
          tmp_resolved = dataclasses.replace(
              tmp_resolved,
              version=tmp_effective_version,
              requirements=tmp_merged_reqs,
          )
        tmp_installed_ver, tmp_warnings = _build_warnings(
            tmp_resolved, tmp_seen_names
        )
        tmp_seen_names.add(tmp_resolved.name)
        tmp_planned.append(
            PlannedPlugin(
                source=tmp_source_str,
                name=tmp_resolved.name,
                resolved=tmp_resolved,
                version=tmp_resolved.version,
                installed_version=tmp_installed_ver,
                requirements=tmp_resolved.requirements,
                warnings=tmp_warnings,
                error=None,
            )
        )
      except Exception as exception:
        tmp_planned.append(
            PlannedPlugin(
                source=tmp_source_str,
                name=None,
                resolved=None,
                version="",
                installed_version=None,
                requirements=(),
                warnings=(),
                error=str(exception) or type(exception).__name__,
            )
        )

    return InstallPlan(
        install_dir=tmp_target_dir,
        items=tuple(tmp_planned),
        staging_dir=tmp_staging,
        shared_folder_note=_shared_folder_note(tmp_target_dir),
    )

  def update_plan_install_dir(
      self, plan: InstallPlan, new_dir: pathlib.Path
  ) -> InstallPlan:
    """Returns a copy of plan targeting new_dir with updated notice.

    Args:
      plan: Existing InstallPlan.
      new_dir: Newly selected install folder.

    Returns:
      Updated InstallPlan.
    """
    return dataclasses.replace(
        plan,
        install_dir=new_dir,
        shared_folder_note=_shared_folder_note(new_dir),
    )

  def execute_install(
      self,
      plan: InstallPlan,
      on_progress: Callable[[int, int, str, str], None] | None = None,
      cancel_check: Callable[[], bool] | None = None,
      on_wait: Callable[[], None] | None = None,
      on_item_done: Callable[[InstallItemResult], None] | None = None,
  ) -> BatchInstallResult:
    """Installs and loads all valid items in plan, continuing past errors.

    Args:
      plan: Prepared InstallPlan from plan_install.
      on_progress: Optional callback (index, total, name_or_source, status).
      cancel_check: Optional callable checked between plugins; True aborts.
      on_wait: Optional periodic callback while pip installs wheels.
      on_item_done: Optional callback notified after each completed item.

    Returns:
      BatchInstallResult summarizing each plugin outcome.
    """
    tmp_results: list[InstallItemResult] = []
    tmp_cancelled = False
    tmp_total = len(plan.items)
    tmp_load_new = self.get_load_new_at_start()

    try:
      self._ensure_startup_path_for_install(plan.install_dir)
      for tmp_index, tmp_item in enumerate(plan.items):
        if cancel_check is not None and cancel_check():
          tmp_cancelled = True
          break
        tmp_label = tmp_item.name or pathlib.Path(tmp_item.source).name
        if on_progress is not None:
          on_progress(tmp_index, tmp_total, tmp_label, "installing")
        if tmp_item.error is not None or tmp_item.resolved is None:
          tmp_outcome = InstallItemResult(
              source=tmp_item.source,
              name=tmp_label,
              ok=False,
              message=tmp_item.error or "Resolution failed",
              warnings=tmp_item.warnings,
          )
          tmp_results.append(tmp_outcome)
          if on_item_done is not None:
            on_item_done(tmp_outcome)
          continue
        try:
          tmp_outcome = self._install_one(
              tmp_item,
              plan.install_dir,
              tmp_load_new,
              on_wait=on_wait,
              cancel_check=cancel_check,
              on_progress=on_progress,
              item_index=tmp_index,
              total_items=tmp_total,
          )
        except dependencies.DependencyCancelledError:
          tmp_cancelled = True
          break
        tmp_results.append(tmp_outcome)
        if on_item_done is not None:
          on_item_done(tmp_outcome)
        if on_progress is not None:
          on_progress(
              tmp_index + 1,
              tmp_total,
              tmp_outcome.name,
              "done" if tmp_outcome.ok else "failed",
          )
    finally:
      plan.cleanup()

    return BatchInstallResult(
        results=tuple(tmp_results), cancelled=tmp_cancelled
    )

  def _ensure_startup_path_for_install(
      self, install_dir: pathlib.Path
  ) -> None:
    """Creates install_dir and puts it on startup.__path__.

    Args:
      install_dir: Target plugin installation directory.
    """
    install_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir_str = str(install_dir)
    if tmp_dir_str in startup.__path__:
      return
    if not paths.is_shared_pymol_dir(install_dir):
      tmp_insert_index = max(
          0, len(startup.__path__) - pymol.plugins.N_NON_USER_PATHS
      )
      startup.__path__.insert(tmp_insert_index, tmp_dir_str)
      return
    pymol.plugins.set_startup_path(
        [tmp_dir_str] + list(pymol.plugins.get_startup_path(True)),
        autosave=True,
    )

  def _install_one(
      self,
      item: PlannedPlugin,
      install_dir: pathlib.Path,
      load_new_at_start: bool,
      on_wait: Callable[[], None] | None = None,
      cancel_check: Callable[[], bool] | None = None,
      on_progress: Callable[[int, int, str, str], None] | None = None,
      item_index: int = 0,
      total_items: int = 1,
  ) -> InstallItemResult:
    """Copies, registers, and loads one resolved plugin.

    Args:
      item: Planned item with valid resolved payload.
      install_dir: Target directory.
      load_new_at_start: Default autoload value for new plugins.
      on_wait: Optional periodic callback while pip installs wheels.
      cancel_check: Optional cancellation predicate checked during pip.
      on_progress: Optional progress callback notified before pip stage.
      item_index: Zero-based batch index for progress reporting.
      total_items: Total item count in batch.

    Returns:
      InstallItemResult for this plugin.

    Raises:
      dependencies.DependencyCancelledError: Rolled back and aborted.
    """
    assert item.resolved is not None
    tmp_resolved = item.resolved
    try:
      tmp_existing = pymol.plugins.plugins.get(tmp_resolved.name)
      if tmp_existing is not None:
        self._tracker.remove_plugin_runtime(
            tmp_existing,
            plugin_registry=self._registry,
            delete_files=False,
        )
      tmp_mod_file = _atomic_copy_payload(tmp_resolved, install_dir)
    except OSError as exception:
      return InstallItemResult(
          source=item.source,
          name=tmp_resolved.name,
          ok=False,
          message=f"Could not copy plugin files: {exception}",
          warnings=item.warnings,
      )

    try:
      if tmp_resolved.requirements:
        if on_progress is not None:
          on_progress(
              item_index, total_items, tmp_resolved.name, "dependencies"
          )
        self._dependencies.install_for_plugin(
            tmp_resolved.name,
            tmp_resolved.requirements,
            on_wait=on_wait,
            cancel_check=cancel_check,
        )
    except dependencies.DependencyCancelledError:
      if tmp_mod_file.name == "__init__.py":
        shutil.rmtree(tmp_mod_file.parent, ignore_errors=True)
      else:
        tmp_mod_file.unlink(missing_ok=True)
      raise
    except dependencies.DependencyError as exception:
      if tmp_mod_file.name == "__init__.py":
        shutil.rmtree(tmp_mod_file.parent, ignore_errors=True)
      else:
        tmp_mod_file.unlink(missing_ok=True)
      return InstallItemResult(
          source=item.source,
          name=tmp_resolved.name,
          ok=False,
          message=f"Dependency error: {exception}",
          citation_required=tmp_resolved.citation_required,
          warnings=item.warnings,
      )

    tmp_mod_name = f"{startup.__name__}.{tmp_resolved.name}"
    tmp_plugin = pymol.plugins.PluginInfo(
        tmp_resolved.name, str(tmp_mod_file), tmp_mod_name
    )
    self._set_plugin_autoload(
        tmp_resolved.name, load_new_at_start, install_dir
    )
    self._restart_pending.pop(tmp_resolved.name, None)

    self._registry.set_record(
        registry.PluginRecord(
            name=tmp_resolved.name,
            source_kind=tmp_resolved.source_kind,
            source_ref=tmp_resolved.source_ref,
            version=tmp_resolved.version,
            sha256=tmp_resolved.sha256,
            install_dir=str(install_dir),
            catalog_name=tmp_resolved.catalog_name,
        )
    )

    tmp_loaded = bool(tmp_plugin.load(force=1))
    if not tmp_loaded:
      tmp_state = self._tracker.get_state(tmp_resolved.name)
      tmp_error = (
          tmp_state.load_error
          if tmp_state is not None and tmp_state.load_error
          else "Plugin initialization failed."
      )
      return InstallItemResult(
          source=item.source,
          name=tmp_resolved.name,
          ok=False,
          message=tmp_error,
          citation_required=tmp_resolved.citation_required,
          warnings=item.warnings,
      )

    return InstallItemResult(
        source=item.source,
        name=tmp_resolved.name,
        ok=True,
        message="Installed and loaded",
        citation_required=tmp_resolved.citation_required,
        warnings=item.warnings,
    )

  def _set_plugin_autoload(
      self, name: str, enabled: bool, plugin_dir: pathlib.Path
  ) -> None:
    """Sets autoload flag while keeping isolated dirs out of rc files.

    Args:
      name: Plugin name.
      enabled: Autoload flag.
      plugin_dir: Folder containing the plugin.
    """
    pymol.plugins.autoload[name] = bool(enabled)
    if paths.is_shared_pymol_dir(plugin_dir):
      pymol.plugins.set_pref_changed()
    else:
      self._registry.set_autoload_override(name, bool(enabled))

  def set_autoload_batch(
      self, names: Sequence[str], enabled: bool
  ) -> None:
    """Sets the startup autoload flag for one or more installed plugins.

    Args:
      names: Plugin names to update.
      enabled: Target autoload boolean.
    """
    for tmp_name in names:
      tmp_plugin = pymol.plugins.plugins.get(tmp_name)
      if tmp_plugin is None:
        continue
      tmp_folder = self._plugin_folder(tmp_plugin.filename)
      self._set_plugin_autoload(tmp_name, enabled, tmp_folder)

  def uninstall_batch(self, names: Sequence[str]) -> BatchUninstallResult:
    """Uninstalls one or more plugins live, recording any restart-pending ones.

    Args:
      names: Plugin names selected for removal.

    Returns:
      BatchUninstallResult with per-plugin outcomes.
    """
    tmp_existing_rows = {
        tmp_row.name: tmp_row for tmp_row in self.list_installed()
    }
    tmp_results: list[tracker.UninstallResult] = []
    for tmp_name in names:
      tmp_plugin = pymol.plugins.plugins.get(tmp_name)
      if tmp_plugin is None:
        tmp_results.append(
            tracker.UninstallResult(
                name=tmp_name,
                removed=False,
                restart_required=False,
                error=f"Plugin {tmp_name!r} is not installed.",
            )
        )
        continue
      tmp_result = self._tracker.remove_plugin_runtime(
          tmp_plugin, plugin_registry=self._registry, delete_files=True
      )
      tmp_results.append(tmp_result)
      if tmp_result.restart_required:
        tmp_prev = tmp_existing_rows.get(tmp_name)
        self._restart_pending[tmp_name] = PluginStatusEntry(
            name=tmp_name,
            version=tmp_prev.version if tmp_prev is not None else "",
            source_kind=(
                tmp_prev.source_kind if tmp_prev is not None else "local"
            ),
            source_ref=tmp_prev.source_ref if tmp_prev is not None else "",
            folder=tmp_prev.folder if tmp_prev is not None else "",
            is_default_folder=(
                tmp_prev.is_default_folder if tmp_prev is not None else True
            ),
            status="restart_pending",
            autoload=False,
            loaded=False,
            restart_reasons=tmp_result.restart_reasons,
            catalog_name=(
                tmp_prev.catalog_name if tmp_prev is not None else ""
            ),
        )
      else:
        self._restart_pending.pop(tmp_name, None)
      self._dependencies.cleanup_for_plugin(tmp_name)
    return BatchUninstallResult(results=tuple(tmp_results))

  def export_plugin_list(
      self, dest_path: pathlib.Path
  ) -> ExportedPluginList:
    """Exports currently installed plugins and their sources to JSON.

    Args:
      dest_path: Destination .json path.

    Returns:
      ExportedPluginList payload written to dest_path.
    """
    tmp_items: list[dict[str, str]] = []
    for tmp_entry in self.list_installed():
      if tmp_entry.status == "restart_pending":
        continue
      tmp_items.append(
          {
              "name": tmp_entry.name,
              "version": tmp_entry.version,
              "source_kind": tmp_entry.source_kind,
              "source_ref": tmp_entry.source_ref,
              "catalog_name": tmp_entry.catalog_name,
          }
      )
    tmp_exported = ExportedPluginList(
        format_version=PLUGIN_LIST_FORMAT_VERSION,
        plugins=tuple(tmp_items),
    )
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_text(
        json.dumps(
            {
                "format_version": tmp_exported.format_version,
                "plugins": list(tmp_exported.plugins),
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return tmp_exported

  def parse_plugin_list(
      self,
      src_path: pathlib.Path,
      catalog_entries: Sequence[catalog.CatalogEntry] = (),
  ) -> ParsedPluginList:
    """Parses an exported plugin list JSON file into sources and local skips.

    Args:
      src_path: Path to an exported .json plugin list.
      catalog_entries: Optional catalog entries to resolve exported catalog
        names against latest verified URLs and SHA-256 digests.

    Returns:
      ParsedPluginList separating reinstallable sources and local skips.

    Raises:
      ValueError: JSON is invalid or has an unsupported format_version.
    """
    tmp_raw = json.loads(src_path.read_text(encoding="utf-8"))
    if (
        not isinstance(tmp_raw, dict)
        or tmp_raw.get("format_version") != PLUGIN_LIST_FORMAT_VERSION
    ):
      raise ValueError("Unsupported or invalid plugin list file.")
    tmp_plugins = tmp_raw.get("plugins")
    if not isinstance(tmp_plugins, list):
      raise ValueError("Plugin list JSON missing 'plugins' array.")

    tmp_catalog_map = {
        tmp_entry.name: tmp_entry for tmp_entry in catalog_entries
    }
    tmp_sources: list[str] = []
    tmp_skipped: list[str] = []
    tmp_hints: dict[str, dict[str, object]] = {}
    tmp_matched_catalog: list[catalog.CatalogEntry] = []
    for tmp_entry in tmp_plugins:
      if not isinstance(tmp_entry, dict):
        continue
      tmp_kind = str(tmp_entry.get("source_kind", "local"))
      tmp_ref = str(tmp_entry.get("source_ref", "")).strip()
      tmp_name = str(tmp_entry.get("name", "")).strip()
      tmp_cat_name = str(tmp_entry.get("catalog_name", "")).strip()
      if tmp_kind == "catalog":
        tmp_cat_entry = tmp_catalog_map.get(tmp_cat_name or tmp_name)
        if tmp_cat_entry is not None:
          tmp_sources.append(tmp_cat_entry.url)
          tmp_matched_catalog.append(tmp_cat_entry)
          tmp_hints[tmp_cat_entry.url] = {
              "expected_sha256": tmp_cat_entry.sha256,
              "source_kind": "catalog",
              "catalog_name": tmp_cat_entry.name,
              "version": tmp_cat_entry.version,
              "requirements": tmp_cat_entry.requirements,
          }
          continue
      if tmp_kind == "local" or not tmp_ref:
        tmp_skipped.append(tmp_name or tmp_ref or "unknown")
        continue
      tmp_sources.append(tmp_ref)
    return ParsedPluginList(
        installable_sources=tuple(tmp_sources),
        skipped_local=tuple(tmp_skipped),
        source_hints=tmp_hints,
        catalog_entries=tuple(tmp_matched_catalog),
    )
