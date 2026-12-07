# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Controller wiring PluginManagerView, background resolution, and service."""

from __future__ import annotations

import importlib.metadata
import pathlib
from collections.abc import Callable
from collections.abc import Sequence

import pymol.Qt
from pymol3 import _theme
from pymol3 import app
from pymol3._plugins import catalog
from pymol3._plugins import service
from pymol3._plugins import view

QtCore = pymol.Qt.QtCore
"""QtCore module from PyMOL's active Qt binding."""

QtGui = pymol.Qt.QtGui
"""QtGui module from PyMOL's active Qt binding."""

QtWidgets = pymol.Qt.QtWidgets
"""QtWidgets module from PyMOL's active Qt binding."""

_CONTROLLER_ATTRIBUTE = "_pymol3_plugin_manager_controller"
"""Main-window attribute caching the active controller instance."""

_SETTINGS_INSTALL_DIR_KEY = "plugins/install_dir"
"""QSettings key storing the configured plugin install directory."""

_SETTINGS_NETWORK_KEY = "plugins/network_access_allowed"
"""QSettings key remembering first-run network download permission."""


class _ResolveWorker(QtCore.QObject):
  """Background worker resolving a batch of plugin sources."""

  resolved = QtCore.Signal(object)
  """Emits the resulting InstallPlan when resolution completes."""

  failed = QtCore.Signal(str)
  """Emits an error string if resolution raises unexpectedly."""

  def __init__(
      self,
      plugin_service: service.PluginService,
      sources_input: Sequence[str],
      install_dir: pathlib.Path,
      source_hints: dict[str, dict[str, object]] | None = None,
  ) -> None:
    """Stores inputs for background plan_install execution.

    Args:
      plugin_service: Service resolving sources.
      sources_input: Local paths or URLs to resolve.
      install_dir: Target install folder.
      source_hints: Optional per-source checksum and metadata hints.
    """
    super().__init__()
    self._service = plugin_service
    """Service executing plan_install."""
    self._sources = list(sources_input)
    """Sources to resolve."""
    self._install_dir = install_dir
    """Target directory."""
    self._source_hints = source_hints
    """Optional per-source checksum and metadata hints."""

  @QtCore.Slot()
  def run(self) -> None:
    """Resolves sources on the worker thread and emits the result signal."""
    try:
      tmp_plan = self._service.plan_install(
          self._sources,
          install_dir=self._install_dir,
          source_hints=self._source_hints,
      )
      self.resolved.emit(tmp_plan)
    except Exception as exception:
      self.failed.emit(str(exception) or type(exception).__name__)


class _CatalogRefreshWorker(QtCore.QObject):
  """Background worker fetching and validating the curated plugin catalog."""

  finished = QtCore.Signal(object)
  """Emits the resulting CatalogSnapshot when loading completes."""

  failed = QtCore.Signal(str)
  """Emits an error string if catalog refresh raises unexpectedly."""

  def __init__(
      self,
      plugin_service: service.PluginService,
      force_refresh: bool,
      allow_network: bool,
  ) -> None:
    """Stores catalog refresh parameters for background execution.

    Args:
      plugin_service: Service loading the catalog snapshot.
      force_refresh: Bypass TTL cache when True.
      allow_network: Permit remote HTTPS fetch when True.
    """
    super().__init__()
    self._service = plugin_service
    """Service executing load_catalog."""
    self._force_refresh = force_refresh
    """Whether cached catalog entries are bypassed."""
    self._allow_network = allow_network
    """Whether network fetches are permitted."""

  @QtCore.Slot()
  def run(self) -> None:
    """Loads the catalog snapshot off the GUI thread and emits finished."""
    try:
      tmp_snapshot = self._service.load_catalog(
          force_refresh=self._force_refresh,
          allow_network=self._allow_network,
      )
      self.finished.emit(tmp_snapshot)
    except Exception as exception:
      self.failed.emit(str(exception) or type(exception).__name__)


class PluginManagerViewController(QtCore.QObject):
  """Coordinates PluginManagerView interactions with PluginService."""

  def __init__(
      self,
      plugin_service: service.PluginService | None = None,
      parent: QtWidgets.QWidget | None = None,
      settings_factory: Callable[[], QtCore.QSettings] | None = None,
      directory_picker: Callable[[QtWidgets.QWidget, str, str], str]
      | None = None,
      files_picker: Callable[[QtWidgets.QWidget], list[str]] | None = None,
      open_file_picker: Callable[[QtWidgets.QWidget, str, str], str]
      | None = None,
      save_file_picker: Callable[[QtWidgets.QWidget, str, str], str]
      | None = None,
      network_prompt: Callable[[QtWidgets.QWidget], bool] | None = None,
      uninstall_confirm: Callable[[QtWidgets.QWidget, Sequence[str]], bool]
      | None = None,
      folder_opener: Callable[[pathlib.Path], bool] | None = None,
      use_worker_thread: bool = True,
  ) -> None:
    """Initializes the controller, view, theme binding, and dialog hooks.

    Args:
      plugin_service: Optional PluginService; defaults to a new instance.
      parent: Optional parent window for the dialog.
      settings_factory: Optional callable returning a QSettings store.
      directory_picker: Optional (parent, title, initial) -> path picker.
      files_picker: Optional (parent) -> list[str] multi-file picker.
      open_file_picker: Optional (parent, title, filter) -> path picker.
      save_file_picker: Optional (parent, title, filter) -> path picker.
      network_prompt: Optional (parent) -> bool confirmation callback.
      uninstall_confirm: Optional (parent, names) -> bool confirmation callback.
      folder_opener: Optional callable opening the install folder in OS.
      use_worker_thread: When True, resolve sources on a QThread.
    """
    super().__init__(parent)
    self._service = (
        service.PluginService()
        if plugin_service is None
        else plugin_service
    )
    """Underlying batch install/uninstall service."""
    self._view = view.PluginManagerView(parent)
    """Managed Plugin Manager dialog view."""
    self._settings_factory = (
        settings_factory
        if settings_factory is not None
        else lambda: QtCore.QSettings(
            app.SETTINGS_ORGANIZATION, app.SETTINGS_APPLICATION
        )
    )
    """Callable opening the app's QSettings store."""
    self._directory_picker = directory_picker or self._default_dir_picker
    """Directory picker callback."""
    self._files_picker = files_picker or self._default_files_picker
    """Multi-file picker callback."""
    self._open_file_picker = (
        open_file_picker or self._default_open_file_picker
    )
    """Single-file open picker callback."""
    self._save_file_picker = (
        save_file_picker or self._default_save_file_picker
    )
    """Save-file picker callback."""
    self._network_prompt = network_prompt or self._default_network_prompt
    """First-time network confirmation callback."""
    self._uninstall_confirm = (
        uninstall_confirm or self._default_uninstall_confirm
    )
    """Confirmation callback invoked before deleting selected plugins."""
    self._folder_opener = folder_opener or self._default_folder_opener
    """Callback opening the plugin install directory in the OS file manager."""
    self._use_worker_thread = use_worker_thread
    """Whether source resolution runs off the GUI thread."""

    self._active_confirm_dialog: view.BatchConfirmDialog | None = None
    """Active confirmation/progress dialog, if open."""
    self._active_info_dialog: view.PluginInfoDialog | None = None
    """Active plugin info dialog, if open."""
    self._active_remove_dialog: view.ConfirmRemoveDialog | None = None
    """Active removal confirmation dialog, if open."""
    self._active_plan: service.InstallPlan | None = None
    """Plan currently shown in _active_confirm_dialog."""
    self._install_in_progress: bool = False
    """True while execute_install is running synchronously on GUI thread."""
    self._install_cancel_callback: Callable[[], None] | None = None
    """Callback requesting cancellation of the active batch install."""
    self._worker_thread: QtCore.QThread | None = None
    """Background resolution thread, if active."""
    self._worker: _ResolveWorker | None = None
    """Background worker object kept alive while thread runs."""
    self._catalog_thread: QtCore.QThread | None = None
    """Background catalog refresh thread, if active."""
    self._catalog_worker: _CatalogRefreshWorker | None = None
    """Background catalog worker kept alive while thread runs."""
    self._catalog_entries: tuple[catalog.CatalogEntry, ...] = ()
    """Most recently loaded curated catalog entries."""
    self._catalog_snapshot: catalog.CatalogSnapshot | None = None
    """Most recently loaded catalog snapshot."""

    self._sync_from_qsettings()
    self._connect_signals()
    _theme.connect_scheme_changed(self._apply_theme, owner=self._view)
    self._view.finished.connect(lambda _res: self.cleanup())
    self.refresh()

  @property
  def view(self) -> view.PluginManagerView:
    """Managed PluginManagerView instance."""
    return self._view

  @property
  def service(self) -> service.PluginService:
    """Managed PluginService instance."""
    return self._service

  @property
  def active_confirm_dialog(self) -> view.BatchConfirmDialog | None:
    """Currently open BatchConfirmDialog, or None."""
    return self._active_confirm_dialog

  @property
  def active_info_dialog(self) -> view.PluginInfoDialog | None:
    """Currently open PluginInfoDialog, or None."""
    return self._active_info_dialog

  @property
  def active_remove_dialog(self) -> view.ConfirmRemoveDialog | None:
    """Currently open ConfirmRemoveDialog, or None."""
    return self._active_remove_dialog

  def _default_dir_picker(
      self, parent: QtWidgets.QWidget, title: str, initial: str
  ) -> str:
    """Opens Qt's folder picker dialog.

    Args:
      parent: Parent widget.
      title: Dialog title.
      initial: Starting folder path.

    Returns:
      Selected directory path or empty string.
    """
    return QtWidgets.QFileDialog.getExistingDirectory(parent, title, initial)

  def _default_files_picker(self, parent: QtWidgets.QWidget) -> list[str]:
    """Opens Qt's multi-file plugin picker dialog.

    Args:
      parent: Parent widget.

    Returns:
      Selected local plugin file paths.
    """
    tmp_files, _ = QtWidgets.QFileDialog.getOpenFileNames(
        parent,
        "Install Plugins from Files",
        str(self._service.get_install_dir()),
        "Plugin Files (*.py *.zip *.tar.gz *.tgz);;All Files (*)",
    )
    return list(tmp_files)

  def _default_open_file_picker(
      self, parent: QtWidgets.QWidget, title: str, file_filter: str
  ) -> str:
    """Opens Qt's open-file picker dialog.

    Args:
      parent: Parent widget.
      title: Dialog title.
      file_filter: Qt filename filter string.

    Returns:
      Selected file path or empty string.
    """
    tmp_path, _ = QtWidgets.QFileDialog.getOpenFileName(
        parent, title, "", file_filter
    )
    return tmp_path

  def _default_save_file_picker(
      self, parent: QtWidgets.QWidget, title: str, file_filter: str
  ) -> str:
    """Opens Qt's save-file picker dialog.

    Args:
      parent: Parent widget.
      title: Dialog title.
      file_filter: Qt filename filter string.

    Returns:
      Chosen file path or empty string.
    """
    tmp_path, _ = QtWidgets.QFileDialog.getSaveFileName(
        parent, title, "pymol-plugins.json", file_filter
    )
    return tmp_path

  def _default_network_prompt(self, parent: QtWidgets.QWidget) -> bool:
    """Asks once before downloading plugins from the internet.

    Args:
      parent: Parent widget.

    Returns:
      True when the user allows network downloads.
    """
    tmp_answer = QtWidgets.QMessageBox.question(
        parent,
        "Network Access",
        "PyMOL+ will download executable plugin code from the internet. "
        "Proceed?",
    )
    return tmp_answer == QtWidgets.QMessageBox.StandardButton.Yes

  def _default_uninstall_confirm(
      self, parent: QtWidgets.QWidget, names: Sequence[str]
  ) -> bool:
    """Opens a modal confirmation dialog before removing selected plugins.

    Args:
      parent: Parent dialog widget.
      names: Plugin names selected for removal.

    Returns:
      True when the user confirms removal.
    """
    tmp_dialog = view.ConfirmRemoveDialog(
        names, parent=parent, scheme=self._view._scheme
    )
    self._active_remove_dialog = tmp_dialog
    try:
      return tmp_dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted
    finally:
      self._active_remove_dialog = None

  def _default_folder_opener(self, folder_path: pathlib.Path) -> bool:
    """Ensures folder_path exists and opens it via QDesktopServices.

    Args:
      folder_path: Target plugin directory path.

    Returns:
      True when the desktop shell accepted the URL.
    """
    folder_path.mkdir(parents=True, exist_ok=True)
    return QtGui.QDesktopServices.openUrl(
        QtCore.QUrl.fromLocalFile(str(folder_path))
    )

  def _sync_from_qsettings(self) -> None:
    """Synchronizes install location and network flag with QSettings."""
    tmp_settings = self._settings_factory()
    tmp_reg_data = self._service.registry.load()

    tmp_stored_dir = tmp_settings.value(_SETTINGS_INSTALL_DIR_KEY)
    if (
        isinstance(tmp_stored_dir, str)
        and tmp_stored_dir.strip()
        and tmp_reg_data.install_dir is None
    ):
      self._service.set_install_dir(pathlib.Path(tmp_stored_dir))
    elif tmp_reg_data.install_dir:
      tmp_settings.setValue(
          _SETTINGS_INSTALL_DIR_KEY, tmp_reg_data.install_dir
      )

    tmp_stored_net = tmp_settings.value(_SETTINGS_NETWORK_KEY)
    if (
        tmp_stored_net is not None
        and tmp_reg_data.network_access_allowed is None
    ):
      tmp_flag = str(tmp_stored_net).strip().lower() in ("true", "1", "yes")
      self._service.registry.set_network_access_allowed(tmp_flag)
    elif tmp_reg_data.network_access_allowed is not None:
      tmp_settings.setValue(
          _SETTINGS_NETWORK_KEY, tmp_reg_data.network_access_allowed
      )

  def _connect_signals(self) -> None:
    """Connects all PluginManagerView user-action signals."""
    self._view.files_dropped.connect(self.start_install_batch)
    self._view.install_files_requested.connect(self._on_install_files)
    self._view.install_urls_requested.connect(self.start_install_batch)
    self._view.batch_uninstall_requested.connect(self._on_batch_uninstall)
    self._view.batch_update_requested.connect(self._on_batch_update)
    self._view.batch_autoload_requested.connect(self._on_batch_autoload)
    self._view.autoload_toggled.connect(self._on_single_autoload)
    self._view.info_requested.connect(self._on_show_info)
    self._view.catalog_refresh_requested.connect(self._on_catalog_refresh)
    self._view.catalog_install_requested.connect(self._on_catalog_install)
    self._view.catalog_update_all_requested.connect(
        self._on_catalog_update_all
    )
    self._view.export_list_requested.connect(self._on_export_list)
    self._view.import_list_requested.connect(self._on_import_list)
    self._view.change_location_requested.connect(self._on_change_location)
    self._view.open_location_requested.connect(self._on_open_location)
    self._view.reset_location_requested.connect(self._on_reset_location)
    self._view.startup_paths_changed.connect(self._on_startup_paths_changed)
    self._view.catalog_url_changed.connect(self._on_catalog_url_changed)
    self._view.load_new_at_start_changed.connect(
        self._on_load_new_at_start_changed
    )
    self._view.network_access_changed.connect(self._on_network_access_changed)

  def _apply_theme(self, scheme: str) -> None:
    """Propagates theme updates to the view and any open child dialog.

    Args:
      scheme: _theme.DARK or _theme.LIGHT.
    """
    self._view.apply_theme(scheme)
    if self._active_confirm_dialog is not None:
      self._active_confirm_dialog.apply_theme(scheme)
    if self._active_info_dialog is not None:
      self._active_info_dialog.apply_theme(scheme)
    if self._active_remove_dialog is not None:
      self._active_remove_dialog.apply_theme(scheme)

  def show(self) -> None:
    """Refreshes rows/settings and shows/raises the Plugin Manager dialog."""
    self.refresh()
    self._view.show()
    self._view.raise_()
    self._view.activateWindow()

  def _running_app_version(self) -> str:
    """Returns the installed PyMOL-Open-Source app version string if known.

    Returns:
      Version string or empty string when unavailable.
    """
    try:
      return importlib.metadata.version("PyMOL-Open-Source")
    except Exception:
      return ""

  def refresh(self) -> None:
    """Reloads Installed rows, Catalog entries, and Settings controls."""
    tmp_reg_data = self._service.registry.load()
    tmp_allow_net = tmp_reg_data.network_access_allowed is True
    tmp_snapshot = self._service.load_catalog(allow_network=tmp_allow_net)
    self._catalog_snapshot = tmp_snapshot
    self._catalog_entries = tmp_snapshot.entries
    tmp_installed = self._service.list_installed(
        catalog_entries=self._catalog_entries
    )
    self._view.set_installed_entries(tmp_installed)
    self._view.set_catalog_entries(
        self._catalog_entries,
        installed_entries=tmp_installed,
        is_offline=tmp_snapshot.is_offline_fallback,
        running_version=self._running_app_version(),
    )
    self._view.set_settings(
        str(self._service.get_install_dir()),
        self._service.get_startup_paths(),
        tmp_reg_data.catalog_url,
        tmp_reg_data.load_new_at_start,
        network_access_allowed=tmp_reg_data.network_access_allowed,
        has_custom_install_dir=bool(tmp_reg_data.install_dir),
    )

  def cleanup(self) -> None:
    """Stops any active background threads and cleans up temporary plans."""
    self._view._catalog_progress_hide_timer.stop()
    self._view.set_resolving(False)
    if self._worker_thread is not None:
      self._worker_thread.quit()
      self._worker_thread.wait(3000)
      self._worker_thread = None
      self._worker = None
    if self._catalog_thread is not None:
      self._catalog_thread.quit()
      self._catalog_thread.wait(3000)
      self._catalog_thread = None
      self._catalog_worker = None
    if self._install_in_progress:
      if self._install_cancel_callback is not None:
        self._install_cancel_callback()
      return
    if self._active_plan is not None:
      self._active_plan.cleanup()
      self._active_plan = None

  def _confirm_network_if_needed(self, sources_input: Sequence[str]) -> bool:
    """Prompts once before the first remote download and saves the answer.

    Args:
      sources_input: Batch sources being installed.

    Returns:
      True if all sources are local or network access is allowed.
    """
    tmp_has_remote = any(
        str(tmp_source).strip().lower().startswith(("http://", "https://"))
        for tmp_source in sources_input
    )
    if not tmp_has_remote:
      return True
    tmp_allowed = self._service.registry.load().network_access_allowed
    if tmp_allowed is True:
      return True
    if tmp_allowed is False:
      self._view.show_notice(
          "Network download has been disabled in Settings/preferences."
      )
      return False
    tmp_granted = bool(self._network_prompt(self._view))
    self._service.registry.set_network_access_allowed(tmp_granted)
    tmp_settings = self._settings_factory()
    tmp_settings.setValue(_SETTINGS_NETWORK_KEY, tmp_granted)
    tmp_settings.sync()
    if not tmp_granted:
      self._view.show_notice("Network download cancelled by user.")
    return tmp_granted

  def start_install_batch(
      self,
      sources_input: Sequence[str],
      source_hints: dict[str, dict[str, object]] | None = None,
  ) -> None:
    """Resolves sources_input and opens one batch confirmation sheet.

    Args:
      sources_input: Local file/folder paths or remote plugin URLs.
      source_hints: Optional per-source checksum and metadata hints.
    """
    tmp_sources = [
        str(tmp_source).strip()
        for tmp_source in sources_input
        if str(tmp_source).strip()
    ]
    if not tmp_sources:
      return
    if not self._confirm_network_if_needed(tmp_sources):
      return
    self._view.clear_notice()
    tmp_install_dir = self._service.get_install_dir()
    tmp_message = (
        "Preparing plugin"
        if len(tmp_sources) == 1
        else f"Preparing {len(tmp_sources)} plugins"
    )
    self._view.set_resolving(True, message=tmp_message)

    if not self._use_worker_thread:
      try:
        tmp_plan = self._service.plan_install(
            tmp_sources,
            install_dir=tmp_install_dir,
            source_hints=source_hints,
        )
      finally:
        self._view.set_resolving(False)
      self._open_confirmation_sheet(tmp_plan)
      return

    if self._worker_thread is not None:
      self._worker_thread.quit()
      self._worker_thread.wait(3000)

    tmp_thread = QtCore.QThread(self)
    tmp_worker = _ResolveWorker(
        self._service,
        tmp_sources,
        tmp_install_dir,
        source_hints=source_hints,
    )
    tmp_worker.moveToThread(tmp_thread)
    tmp_thread.started.connect(tmp_worker.run)
    tmp_worker.resolved.connect(self._on_resolve_finished)
    tmp_worker.failed.connect(self._on_resolve_failed)
    tmp_worker.resolved.connect(tmp_thread.quit)
    tmp_worker.failed.connect(tmp_thread.quit)
    tmp_thread.finished.connect(tmp_worker.deleteLater)
    tmp_thread.finished.connect(tmp_thread.deleteLater)
    self._worker_thread = tmp_thread
    self._worker = tmp_worker
    tmp_thread.start()

  def start_catalog_install(
      self, entries: Sequence[catalog.CatalogEntry]
  ) -> None:
    """Resolves and verifies selected curated catalog entries for install.

    Args:
      entries: Selected CatalogEntry items.
    """
    if not entries:
      return
    tmp_sources = [tmp_entry.url for tmp_entry in entries]
    tmp_hints: dict[str, dict[str, object]] = {
        tmp_entry.url: {
            "expected_sha256": tmp_entry.sha256,
            "source_kind": "catalog",
            "catalog_name": tmp_entry.name,
            "version": tmp_entry.version,
            "requirements": tmp_entry.requirements,
        }
        for tmp_entry in entries
    }
    self.start_install_batch(tmp_sources, source_hints=tmp_hints)

  def _on_resolve_finished(self, plan: object) -> None:
    """Handles background resolution completion on the GUI thread.

    Args:
      plan: Resolved InstallPlan.
    """
    tmp_sender = self.sender()
    if (
        isinstance(tmp_sender, _ResolveWorker)
        and tmp_sender is not self._worker
    ):
      return
    self._worker_thread = None
    self._worker = None
    self._view.set_resolving(False)
    if isinstance(plan, service.InstallPlan):
      self._open_confirmation_sheet(plan)

  def _on_resolve_failed(self, error_text: str) -> None:
    """Reports an unexpected background resolution failure.

    Args:
      error_text: Error string emitted by _ResolveWorker.
    """
    tmp_sender = self.sender()
    if (
        isinstance(tmp_sender, _ResolveWorker)
        and tmp_sender is not self._worker
    ):
      return
    self._worker_thread = None
    self._worker = None
    self._view.set_resolving(False)
    self._view.show_notice(f"Could not prepare plugin install: {error_text}")

  def _open_confirmation_sheet(self, plan: service.InstallPlan) -> None:
    """Displays the single-sheet BatchConfirmDialog for plan.

    Args:
      plan: Prepared InstallPlan.
    """
    if self._active_plan is not None:
      self._active_plan.cleanup()
    self._active_plan = plan
    tmp_dialog = view.BatchConfirmDialog(
        plan, parent=self._view, scheme=self._view._scheme
    )
    self._active_confirm_dialog = tmp_dialog
    tmp_dialog.change_location_requested.connect(
        self._on_confirm_change_location
    )
    tmp_dialog.install_confirmed.connect(self._on_confirm_install)
    tmp_dialog.rejected.connect(self._on_confirm_rejected)
    tmp_dialog.setWindowModality(QtCore.Qt.WindowModality.WindowModal)
    tmp_dialog.open()

  def _on_confirm_rejected(self) -> None:
    """Cleans up staged files when the confirmation sheet is cancelled."""
    if self._install_in_progress:
      if self._install_cancel_callback is not None:
        self._install_cancel_callback()
      return
    if self._active_plan is not None:
      self._active_plan.cleanup()
      self._active_plan = None
    self._active_confirm_dialog = None

  def _on_confirm_change_location(self) -> None:
    """Picks a new install folder right from the confirmation sheet."""
    if self._active_confirm_dialog is None or self._active_plan is None:
      return
    tmp_chosen = self._directory_picker(
        self._active_confirm_dialog,
        "Choose plugin install location",
        str(self._active_plan.install_dir),
    )
    if not tmp_chosen:
      return
    tmp_path = pathlib.Path(tmp_chosen)
    self._store_install_dir(tmp_path)
    self._active_plan = self._service.update_plan_install_dir(
        self._active_plan, tmp_path
    )
    self._active_confirm_dialog.set_plan(self._active_plan)
    self.refresh()

  def _on_confirm_install(self) -> None:
    """Executes the confirmed batch plan on the GUI thread with live updates."""
    tmp_dialog = self._active_confirm_dialog
    tmp_plan = self._active_plan
    if tmp_dialog is None or tmp_plan is None:
      return

    tmp_cancelled = [False]
    self._install_in_progress = True
    self._install_cancel_callback = lambda: tmp_cancelled.__setitem__(0, True)
    tmp_dialog.cancel_requested.connect(self._install_cancel_callback)
    tmp_dialog.switch_to_progress(len(tmp_plan.items))

    def _on_progress(
        _idx: int, _total: int, name: str, status: str
    ) -> None:
      """Updates live status caption and pumps Qt events during install.

      Args:
        _idx: Current item index (unused).
        _total: Total batch size (unused).
        name: Plugin name or source label.
        status: Progress stage label (installing, dependencies, done, failed).
      """
      if status == "dependencies":
        tmp_dialog.set_progress_status(
            f"Installing dependencies for {name}…"
        )
      elif status == "installing":
        tmp_dialog.set_progress_status(f"Installing {name}…")
      QtCore.QCoreApplication.processEvents()

    def _on_item_done(item_result: service.InstallItemResult) -> None:
      """Appends each completed plugin outcome incrementally to the dialog.

      Args:
        item_result: Outcome for one plugin item.
      """
      tmp_dialog.append_progress(item_result)
      QtCore.QCoreApplication.processEvents()

    try:
      tmp_result = self._service.execute_install(
          tmp_plan,
          on_progress=_on_progress,
          on_wait=QtCore.QCoreApplication.processEvents,
          on_item_done=_on_item_done,
          cancel_check=lambda: tmp_cancelled[0],
      )
    finally:
      self._install_in_progress = False
      self._install_cancel_callback = None
    self._active_plan = None
    if tmp_dialog.progress_list.count() == 0:
      for tmp_item_res in tmp_result.results:
        tmp_dialog.append_progress(tmp_item_res)
    tmp_dialog.finish_progress(tmp_result)
    self._view.url_input.clear()
    self.refresh()

    tmp_failed = [
        f"{tmp_item.name}: {tmp_item.message}"
        for tmp_item in tmp_result.results
        if not tmp_item.ok
    ]
    if tmp_failed:
      self._view.show_notice(
          "Some plugins failed to install: " + "; ".join(tmp_failed)
      )

  def _on_install_files(self) -> None:
    """Opens the multi-file picker and launches a batch install."""
    tmp_files = self._files_picker(self._view)
    if tmp_files:
      self.start_install_batch(tmp_files)

  def _on_batch_uninstall(self, names: list[str]) -> None:
    """Uninstalls selected plugins and reports any restart-pending items.

    Args:
      names: Selected plugin names.
    """
    if not names:
      return
    if not self._uninstall_confirm(self._view, names):
      return
    tmp_batch = self._service.uninstall_batch(names)
    self.refresh()
    tmp_pending = [
        tmp_item for tmp_item in tmp_batch.results if tmp_item.restart_required
    ]
    if tmp_pending:
      tmp_desc = ", ".join(
          f"{tmp_item.name} ({'; '.join(tmp_item.restart_reasons)})"
          for tmp_item in tmp_pending
      )
      self._view.show_notice(
          f"Removed, restart to finish: {tmp_desc}"
      )
    else:
      self._view.clear_notice()

  def _on_batch_autoload(self, names: list[str], enabled: bool) -> None:
    """Updates autoload for multiple selected plugins.

    Args:
      names: Selected plugin names.
      enabled: Target autoload flag.
    """
    if not names:
      return
    self._service.set_autoload_batch(names, enabled)
    self.refresh()

  def _on_single_autoload(self, name: str, enabled: bool) -> None:
    """Updates autoload for one plugin row.

    Args:
      name: Plugin name.
      enabled: Target autoload flag.
    """
    self._service.set_autoload_batch([name], enabled)
    self.refresh()

  def _on_info_finished(self) -> None:
    """Clears active_info_dialog reference once PluginInfoDialog closes."""
    if (
        self._active_info_dialog is not None
        and self.sender() is self._active_info_dialog
    ):
      self._active_info_dialog = None

  def _on_show_info(self, name: str) -> None:
    """Opens PluginInfoDialog for name.

    Args:
      name: Plugin name.
    """
    tmp_plugin = self._service.get_plugin_info(name)
    if tmp_plugin is None:
      return
    tmp_dialog = view.PluginInfoDialog(
        tmp_plugin, parent=self._view, scheme=self._view._scheme
    )
    self._active_info_dialog = tmp_dialog
    tmp_dialog.finished.connect(self._on_info_finished)
    tmp_dialog.setWindowModality(QtCore.Qt.WindowModality.WindowModal)
    tmp_dialog.open()

  def _on_export_list(self) -> None:
    """Exports the installed plugin list to a user-chosen JSON file."""
    tmp_dest = self._save_file_picker(
        self._view, "Export plugin list", "JSON Files (*.json);;All Files (*)"
    )
    if not tmp_dest:
      return
    try:
      tmp_exported = self._service.export_plugin_list(pathlib.Path(tmp_dest))
      self._view.show_notice(
          f"Exported {len(tmp_exported.plugins)} plugin(s) to {tmp_dest}."
      )
    except OSError as exception:
      self._view.show_notice(f"Could not export plugin list: {exception}")

  def _on_import_list(self) -> None:
    """Loads an exported plugin list JSON and starts a batch install."""
    tmp_source_path = self._open_file_picker(
        self._view,
        "Install from plugin list",
        "JSON Files (*.json);;All Files (*)",
    )
    if not tmp_source_path:
      return
    try:
      tmp_parsed = self._service.parse_plugin_list(
          pathlib.Path(tmp_source_path),
          catalog_entries=self._catalog_entries,
      )
    except Exception as exception:
      self._view.show_notice(f"Could not read plugin list: {exception}")
      return
    if tmp_parsed.skipped_local:
      self._view.show_notice(
          "Skipped local-only plugins: "
          + ", ".join(tmp_parsed.skipped_local)
      )
    if tmp_parsed.installable_sources:
      self.start_install_batch(
          tmp_parsed.installable_sources,
          source_hints=tmp_parsed.source_hints or None,
      )

  def _on_catalog_refresh(self) -> None:
    """Refreshes the curated catalog with live progress until finished."""
    if self._catalog_thread is not None:
      return
    tmp_url = self._service.registry.load().catalog_url
    tmp_allowed = self._confirm_network_if_needed([tmp_url])
    self._view.set_catalog_refreshing(True)
    if not self._use_worker_thread:
      try:
        tmp_snapshot = self._service.load_catalog(
            force_refresh=tmp_allowed, allow_network=tmp_allowed
        )
      except Exception as exception:
        self._on_catalog_refresh_failed(
            str(exception) or type(exception).__name__
        )
        return
      self._on_catalog_refresh_done(tmp_snapshot)
      return

    tmp_thread = QtCore.QThread(self)
    tmp_worker = _CatalogRefreshWorker(
        self._service, force_refresh=tmp_allowed, allow_network=tmp_allowed
    )
    tmp_worker.moveToThread(tmp_thread)
    tmp_thread.started.connect(tmp_worker.run)
    tmp_worker.finished.connect(self._on_catalog_refresh_done)
    tmp_worker.failed.connect(self._on_catalog_refresh_failed)
    tmp_worker.finished.connect(tmp_thread.quit)
    tmp_worker.failed.connect(tmp_thread.quit)
    tmp_thread.finished.connect(tmp_worker.deleteLater)
    tmp_thread.finished.connect(tmp_thread.deleteLater)
    self._catalog_thread = tmp_thread
    self._catalog_worker = tmp_worker
    tmp_thread.start()

  def _on_catalog_refresh_done(
      self, snapshot: catalog.CatalogSnapshot
  ) -> None:
    """Applies refreshed catalog entries and clears the progress indicator.

    Args:
      snapshot: Loaded CatalogSnapshot from catalog client.
    """
    tmp_sender = self.sender()
    if (
        isinstance(tmp_sender, _CatalogRefreshWorker)
        and tmp_sender is not self._catalog_worker
    ):
      return
    self._catalog_thread = None
    self._catalog_worker = None
    self._catalog_snapshot = snapshot
    self._catalog_entries = snapshot.entries
    tmp_installed = self._service.list_installed(
        catalog_entries=self._catalog_entries
    )
    self._view.set_installed_entries(tmp_installed)
    self._view.set_catalog_entries(
        self._catalog_entries,
        installed_entries=tmp_installed,
        is_offline=snapshot.is_offline_fallback,
        running_version=self._running_app_version(),
    )
    self._view.set_catalog_refreshing(
        False,
        message="Catalog refreshed",
        linger_ms=view.CATALOG_REFRESH_LINGER_MS,
    )

  def _on_catalog_refresh_failed(self, message: str) -> None:
    """Clears catalog progress indicator and surfaces refresh failures.

    Args:
      message: Human-readable catalog refresh error description.
    """
    tmp_sender = self.sender()
    if (
        isinstance(tmp_sender, _CatalogRefreshWorker)
        and tmp_sender is not self._catalog_worker
    ):
      return
    self._catalog_thread = None
    self._catalog_worker = None
    self._view.set_catalog_refreshing(False, linger_ms=0)
    self._view.show_notice(f"Could not refresh catalog: {message}")

  def _on_catalog_install(self, names: list[str]) -> None:
    """Installs ticked entries from the Catalog tab in one batch.

    Args:
      names: Selected catalog entry names.
    """
    tmp_map = {tmp_entry.name: tmp_entry for tmp_entry in self._catalog_entries}
    tmp_selected = [
        tmp_map[tmp_name] for tmp_name in names if tmp_name in tmp_map
    ]
    self.start_catalog_install(tmp_selected)

  def _on_catalog_update_all(self) -> None:
    """Updates all installed catalog plugins with newer versions."""
    tmp_updates = self._service.find_updates(self._catalog_entries)
    self.start_catalog_install(tmp_updates)

  def _on_batch_update(self, names: list[str]) -> None:
    """Updates ticked Installed rows that have catalog updates.

    Args:
      names: Selected installed plugin names with available updates.
    """
    tmp_wanted = set(names)
    tmp_updates = [
        tmp_entry
        for tmp_entry in self._service.find_updates(self._catalog_entries)
        if tmp_entry.name in tmp_wanted
    ]
    self.start_catalog_install(tmp_updates)

  def _store_install_dir(self, path: pathlib.Path) -> None:
    """Persists path into both the registry and QSettings.

    Args:
      path: Chosen plugin install folder.
    """
    self._service.set_install_dir(path)
    tmp_settings = self._settings_factory()
    tmp_settings.setValue(_SETTINGS_INSTALL_DIR_KEY, str(path))
    tmp_settings.sync()

  def _on_change_location(self) -> None:
    """Opens the folder picker from Settings and updates install location."""
    tmp_chosen = self._directory_picker(
        self._view,
        "Choose plugin install location",
        str(self._service.get_install_dir()),
    )
    if not tmp_chosen:
      return
    self._store_install_dir(pathlib.Path(tmp_chosen))
    self.refresh()

  def _on_open_location(self) -> None:
    """Opens the active plugin installation directory in the OS file manager."""
    tmp_dir = self._service.get_install_dir()
    try:
      tmp_opened = bool(self._folder_opener(tmp_dir))
    except OSError as exception:
      self._view.show_notice(
          f"Could not open install folder {tmp_dir}: {exception}"
      )
      return
    if not tmp_opened:
      self._view.show_notice(f"Could not open install folder: {tmp_dir}")

  def _on_reset_location(self) -> None:
    """Restores the default PyMOL+ install folder and refreshes Settings."""
    self._service.set_install_dir(None)
    tmp_settings = self._settings_factory()
    tmp_settings.remove(_SETTINGS_INSTALL_DIR_KEY)
    tmp_settings.sync()
    self.refresh()

  def _on_startup_paths_changed(self, plugin_paths: list[str]) -> None:
    """Updates PyMOL startup plugin paths from Settings.

    Args:
      plugin_paths: Ordered startup folders.
    """
    self._service.set_startup_paths(plugin_paths)
    self.refresh()

  def _on_catalog_url_changed(self, url: str) -> None:
    """Stores a new catalog URL from Settings.

    Args:
      url: Catalog JSON URL.
    """
    self._service.registry.set_catalog_url(url)

  def _on_load_new_at_start_changed(self, enabled: bool) -> None:
    """Stores the Load new plugins at start setting.

    Args:
      enabled: Default autoload flag for new installs.
    """
    self._service.set_load_new_at_start(enabled)

  def _on_network_access_changed(self, allowed: bool) -> None:
    """Persists online catalog and download permission from Settings.

    Args:
      allowed: True to allow remote catalog fetches and plugin downloads.
    """
    self._service.registry.set_network_access_allowed(bool(allowed))
    tmp_settings = self._settings_factory()
    tmp_settings.setValue(_SETTINGS_NETWORK_KEY, bool(allowed))
    tmp_settings.sync()
    if allowed:
      self._view.clear_notice()
    self.refresh()


def open_dialog(window: object | None = None) -> PluginManagerViewController:
  """Creates (once per window) and shows the PyMOL+ Plugin Manager dialog.

  Args:
    window: PyMOL's main window, or None when opened standalone.

  Returns:
    Active PluginManagerViewController.
  """
  tmp_controller = (
      getattr(window, _CONTROLLER_ATTRIBUTE, None)
      if window is not None
      else None
  )
  if tmp_controller is None:
    tmp_parent = window if isinstance(window, QtWidgets.QWidget) else None
    tmp_controller = PluginManagerViewController(parent=tmp_parent)
    if window is not None:
      setattr(window, _CONTROLLER_ATTRIBUTE, tmp_controller)
  tmp_controller.show()
  return tmp_controller
