# SPDX-License-Identifier: BSD-3-Clause
"""Qt views and supporting dialogs for the PyMOL+ Plugin Manager."""

from __future__ import annotations

import pathlib
from collections.abc import Sequence

import pymol.Qt
from pymol3 import _icons
from pymol3 import _theme
from pymol3._plugins import registry
from pymol3._plugins import service

QtCore = pymol.Qt.QtCore
"""QtCore module from PyMOL's active Qt binding."""

QtGui = pymol.Qt.QtGui
"""QtGui module from PyMOL's active Qt binding."""

QtWidgets = pymol.Qt.QtWidgets
"""QtWidgets module from PyMOL's active Qt binding."""

_DROP_SUFFIXES = (".py", ".zip", ".tar.gz", ".tgz")
"""File suffixes accepted when dragged onto the Plugin Manager."""

_STATUS_LABELS = {
    "loaded": ("Loaded", "accent"),
    "off_at_start": ("Off at start", "muted"),
    "not_loaded": ("Not loaded", "muted"),
    "failed": ("Failed", "danger"),
    "restart_pending": ("Removed, restart to finish", "danger"),
}
"""Display text and badge variant per plugin runtime status."""

_SOURCE_LABELS = {
    "catalog": "Catalog",
    "github": "GitHub",
    "pymolwiki": "PyMOLWiki",
    "url": "URL",
    "local": "File",
}
"""Human-readable badge labels per provenance source kind."""


def _extract_dropped_paths(mime_data: QtCore.QMimeData | None) -> list[str]:
  """Extracts local plugin file or folder paths from drop MIME data.

  Args:
    mime_data: Qt MIME payload from a drag or drop event.

  Returns:
    List of accepted local file or directory path strings.
  """
  if mime_data is None or not mime_data.hasUrls():
    return []
  tmp_paths: list[str] = []
  for tmp_url in mime_data.urls():
    if not tmp_url.isLocalFile():
      continue
    tmp_local = tmp_url.toLocalFile()
    if not tmp_local:
      continue
    tmp_path = pathlib.Path(tmp_local)
    if tmp_path.is_dir() or tmp_path.name.lower().endswith(_DROP_SUFFIXES):
      tmp_paths.append(str(tmp_path))
  return tmp_paths


def _make_location_row(
    parent: QtWidgets.QWidget,
    scheme: str,
) -> tuple[QtWidgets.QHBoxLayout, QtWidgets.QLineEdit, QtWidgets.QToolButton]:
  """Builds a read-only path field paired with a ``Change location`` button.

  Args:
    parent: Parent widget owning the controls.
    scheme: Initial theme scheme (``_theme.DARK`` or ``_theme.LIGHT``).

  Returns:
    ``(layout, path_edit, folder_button)``.
  """
  tmp_layout = QtWidgets.QHBoxLayout()
  tmp_layout.setContentsMargins(0, 0, 0, 0)
  tmp_layout.setSpacing(6)
  tmp_edit = QtWidgets.QLineEdit(parent)
  tmp_edit.setReadOnly(True)
  tmp_button = QtWidgets.QToolButton(parent)
  tmp_button.setToolTip("Change location")
  tmp_button.setAccessibleName("Change location")
  tmp_button.setFixedSize(28, 28)
  tmp_palette = _theme.palette_for(scheme)
  tmp_button.setIcon(
      _icons.make_icon(_icons.draw_folder, 16, tmp_palette.text_primary)
  )
  tmp_button.setIconSize(QtCore.QSize(16, 16))
  tmp_layout.addWidget(tmp_edit, 1)
  tmp_layout.addWidget(tmp_button)
  return tmp_layout, tmp_edit, tmp_button


class _DropZoneFrame(QtWidgets.QFrame):
  """Styled drop target frame forwarding dropped plugin paths."""

  dropped = QtCore.Signal(list)
  """Emits accepted local file/folder paths when dropped."""

  def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
    """Initializes the drop zone frame.

    Args:
      parent: Optional parent widget.
    """
    super().__init__(parent)
    self.setObjectName("plugin_drop_zone")
    self.setAcceptDrops(True)

  def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
    """Accepts drag events carrying local plugin files or folders.

    Args:
      event: Qt drag-enter event.
    """
    if _extract_dropped_paths(event.mimeData()):
      event.acceptProposedAction()
      return
    event.ignore()

  def dropEvent(self, event: QtGui.QDropEvent) -> None:
    """Emits dropped local plugin paths and accepts the drop.

    Args:
      event: Qt drop event.
    """
    tmp_paths = _extract_dropped_paths(event.mimeData())
    if tmp_paths:
      self.dropped.emit(tmp_paths)
      event.acceptProposedAction()
      return
    event.ignore()


class PluginRowWidget(QtWidgets.QFrame):
  """Row card representing one installed or restart-pending plugin."""

  selection_changed = QtCore.Signal()
  """Emitted when the row's selection checkbox changes."""

  autoload_toggled = QtCore.Signal(str, bool)
  """Emitted with ``(plugin_name, enabled)`` when Load at start toggles."""

  info_clicked = QtCore.Signal(str)
  """Emitted with ``plugin_name`` when the Info button is clicked."""

  def __init__(
      self,
      entry: service.PluginStatusEntry,
      parent: QtWidgets.QWidget | None = None,
  ) -> None:
    """Builds the row UI from ``entry``.

    Args:
      entry: Current status snapshot for the plugin.
      parent: Optional parent widget.
    """
    super().__init__(parent)
    self.setObjectName("plugin_row_card")
    self.entry = entry
    """Snapshot displayed by this row."""

    tmp_layout = QtWidgets.QHBoxLayout(self)
    tmp_layout.setContentsMargins(10, 8, 10, 8)
    tmp_layout.setSpacing(8)

    self.select_checkbox = QtWidgets.QCheckBox(self)
    """Selection checkbox for batch actions."""
    self.select_checkbox.setEnabled(entry.status != "restart_pending")
    self.select_checkbox.toggled.connect(
        lambda _checked: self.selection_changed.emit()
    )
    tmp_layout.addWidget(self.select_checkbox)

    tmp_info_col = QtWidgets.QVBoxLayout()
    tmp_info_col.setSpacing(2)

    tmp_top_line = QtWidgets.QHBoxLayout()
    tmp_top_line.setSpacing(6)
    self.name_label = QtWidgets.QLabel(entry.name, self)
    """Plugin module name label."""
    tmp_font = self.name_label.font()
    tmp_font.setBold(True)
    self.name_label.setFont(tmp_font)
    tmp_top_line.addWidget(self.name_label)

    tmp_ver_text = f"v{entry.version}" if entry.version else ""
    self.version_label = QtWidgets.QLabel(tmp_ver_text, self)
    """Version caption label."""
    self.version_label.setProperty("role", "muted")
    tmp_top_line.addWidget(self.version_label)

    tmp_source_text = _SOURCE_LABELS.get(entry.source_kind, "File")
    self.source_badge = QtWidgets.QLabel(tmp_source_text, self)
    """Source provenance badge."""
    self.source_badge.setProperty("badge", "muted")
    tmp_top_line.addWidget(self.source_badge)

    if not entry.is_default_folder and entry.folder:
      tmp_folder_badge = QtWidgets.QLabel(entry.folder, self)
      tmp_folder_badge.setProperty("badge", "muted")
      tmp_top_line.addWidget(tmp_folder_badge)

    tmp_status_text, tmp_badge_kind = _STATUS_LABELS.get(
        entry.status, ("Not loaded", "muted")
    )
    self.status_label = QtWidgets.QLabel(tmp_status_text, self)
    """Status badge label."""
    self.status_label.setProperty("badge", tmp_badge_kind)
    tmp_top_line.addWidget(self.status_label)
    tmp_top_line.addStretch(1)
    tmp_info_col.addLayout(tmp_top_line)

    if entry.load_error:
      tmp_err_label = QtWidgets.QLabel(entry.load_error, self)
      tmp_err_label.setProperty("role", "muted")
      tmp_err_label.setWordWrap(True)
      tmp_info_col.addWidget(tmp_err_label)
    elif entry.restart_reasons:
      tmp_reason_label = QtWidgets.QLabel(
          "; ".join(entry.restart_reasons), self
      )
      tmp_reason_label.setProperty("role", "muted")
      tmp_reason_label.setWordWrap(True)
      tmp_info_col.addWidget(tmp_reason_label)

    tmp_layout.addLayout(tmp_info_col, 1)

    self.autoload_checkbox = QtWidgets.QCheckBox("Load at start", self)
    """Per-plugin startup autoload switch."""
    self.autoload_checkbox.setChecked(entry.autoload)
    self.autoload_checkbox.setEnabled(entry.status != "restart_pending")
    self.autoload_checkbox.toggled.connect(
        lambda checked: self.autoload_toggled.emit(entry.name, checked)
    )
    tmp_layout.addWidget(self.autoload_checkbox)

    self.info_button = QtWidgets.QPushButton("Info", self)
    """Button opening plugin metadata and docstring."""
    self.info_button.setEnabled(entry.status != "restart_pending")
    self.info_button.clicked.connect(
        lambda _checked=False: self.info_clicked.emit(entry.name)
    )
    tmp_layout.addWidget(self.info_button)


class PluginManagerView(QtWidgets.QDialog):
  """Main PyMOL+ Plugin Manager dialog with Installed, Catalog, Settings."""

  files_dropped = QtCore.Signal(list)
  """Emits dropped local plugin paths."""

  install_files_requested = QtCore.Signal()
  """Emits when the user clicks Install from files."""

  install_urls_requested = QtCore.Signal(list)
  """Emits non-empty URL lines submitted for batch install."""

  batch_uninstall_requested = QtCore.Signal(list)
  """Emits selected plugin names to uninstall."""

  batch_autoload_requested = QtCore.Signal(list, bool)
  """Emits ``(plugin_names, enabled)`` for batch autoload changes."""

  autoload_toggled = QtCore.Signal(str, bool)
  """Emits ``(plugin_name, enabled)`` when one row's switch toggles."""

  info_requested = QtCore.Signal(str)
  """Emits plugin name when Info is clicked."""

  export_list_requested = QtCore.Signal()
  """Emits when Export plugin list is clicked."""

  import_list_requested = QtCore.Signal()
  """Emits when Install from list is clicked."""

  change_location_requested = QtCore.Signal()
  """Emits when the Settings Change location button is clicked."""

  startup_paths_changed = QtCore.Signal(list)
  """Emits updated startup plugin directories from Settings."""

  catalog_url_changed = QtCore.Signal(str)
  """Emits updated catalog URL from Settings."""

  load_new_at_start_changed = QtCore.Signal(bool)
  """Emits updated Load new plugins at start setting."""

  def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
    """Initializes the three-tab Plugin Manager dialog.

    Args:
      parent: Optional parent widget.
    """
    super().__init__(parent)
    self.setObjectName("pymol3_plugin_manager")
    self.setWindowTitle("Plugin Manager")
    self.setAcceptDrops(True)
    self.resize(780, 620)

    self._scheme = _theme.detect_color_scheme()
    """Active theme scheme (``dark`` or ``light``)."""
    self.row_widgets: dict[str, PluginRowWidget] = {}
    """Rendered installed plugin rows keyed by plugin name."""
    self._default_location_path = ""
    """Fallback location shown when install dir is reset."""

    tmp_root = QtWidgets.QVBoxLayout(self)
    tmp_root.setContentsMargins(14, 14, 14, 14)
    tmp_root.setSpacing(10)

    self.notice_banner = QtWidgets.QFrame(self)
    """Inline warning/error banner."""
    self.notice_banner.setObjectName("plugin_notice_banner")
    tmp_banner_layout = QtWidgets.QHBoxLayout(self.notice_banner)
    tmp_banner_layout.setContentsMargins(10, 6, 10, 6)
    self.notice_label = QtWidgets.QLabel("", self.notice_banner)
    """Message shown inside ``notice_banner``."""
    self.notice_label.setObjectName("plugin_notice_label")
    self.notice_label.setWordWrap(True)
    tmp_dismiss = QtWidgets.QPushButton("Dismiss", self.notice_banner)
    tmp_dismiss.clicked.connect(self.clear_notice)
    tmp_banner_layout.addWidget(self.notice_label, 1)
    tmp_banner_layout.addWidget(tmp_dismiss)
    self.notice_banner.hide()
    tmp_root.addWidget(self.notice_banner)

    self.tabs = QtWidgets.QTabWidget(self)
    """Primary tab widget holding Installed, Catalog, and Settings."""
    tmp_root.addWidget(self.tabs, 1)

    self._build_installed_tab()
    self._build_catalog_tab()
    self._build_settings_tab()
    self.apply_theme(self._scheme)

  def _build_installed_tab(self) -> None:
    """Constructs the Installed tab with drop zone, URL box, and list."""
    tmp_tab = QtWidgets.QWidget(self.tabs)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_tab)
    tmp_layout.setSpacing(10)

    self.drop_zone = _DropZoneFrame(tmp_tab)
    """Drag-and-drop install bar."""
    self.drop_zone.dropped.connect(self.files_dropped.emit)
    tmp_dz_layout = QtWidgets.QHBoxLayout(self.drop_zone)
    tmp_dz_layout.setContentsMargins(12, 10, 12, 10)
    tmp_dz_label = QtWidgets.QLabel(
        "Drop .py, .zip, or plugin folders here", self.drop_zone
    )
    tmp_dz_label.setProperty("role", "muted")
    self.install_files_button = QtWidgets.QPushButton(
        "Install from files…", self.drop_zone
    )
    """Button opening multi-file plugin picker."""
    self.install_files_button.clicked.connect(
        lambda _checked=False: self.install_files_requested.emit()
    )
    self.export_list_button = QtWidgets.QPushButton(
        "Export plugin list…", self.drop_zone
    )
    """Button exporting installed plugins to JSON."""
    self.export_list_button.clicked.connect(
        lambda _checked=False: self.export_list_requested.emit()
    )
    self.import_list_button = QtWidgets.QPushButton(
        "Install from list…", self.drop_zone
    )
    """Button importing and installing plugins from JSON."""
    self.import_list_button.clicked.connect(
        lambda _checked=False: self.import_list_requested.emit()
    )
    tmp_dz_layout.addWidget(tmp_dz_label, 1)
    tmp_dz_layout.addWidget(self.install_files_button)
    tmp_dz_layout.addWidget(self.export_list_button)
    tmp_dz_layout.addWidget(self.import_list_button)
    tmp_layout.addWidget(self.drop_zone)

    tmp_url_row = QtWidgets.QHBoxLayout()
    self.url_input = QtWidgets.QPlainTextEdit(tmp_tab)
    """Multi-line URL input for PyMOLWiki, GitHub, ZIP, or .py URLs."""
    self.url_input.setPlaceholderText(
        "Paste one or more URLs (PyMOLWiki, GitHub, ZIP, or .py)…"
    )
    self.url_input.setFixedHeight(56)
    self.install_urls_button = QtWidgets.QPushButton("Install", tmp_tab)
    """Primary button launching batch install for pasted URLs."""
    self.install_urls_button.setProperty("variant", "primary")
    self.install_urls_button.clicked.connect(self._emit_install_urls)
    tmp_url_row.addWidget(self.url_input, 1)
    tmp_url_row.addWidget(
        self.install_urls_button, 0, QtCore.Qt.AlignmentFlag.AlignTop
    )
    tmp_layout.addLayout(tmp_url_row)

    tmp_filter_row = QtWidgets.QHBoxLayout()
    self.filter_edit = QtWidgets.QLineEdit(tmp_tab)
    """Filter box narrowing visible installed plugin rows."""
    self.filter_edit.setPlaceholderText("Filter installed plugins…")
    self.filter_edit.textChanged.connect(self._apply_filter)
    tmp_filter_row.addWidget(self.filter_edit, 1)

    self.selection_label = QtWidgets.QLabel("0 selected", tmp_tab)
    """Selection count caption."""
    self.selection_label.setProperty("role", "muted")
    tmp_filter_row.addWidget(self.selection_label)

    self.batch_autoload_on_button = QtWidgets.QPushButton(
        "Load at start on", tmp_tab
    )
    """Enables autoload on all ticked plugins."""
    self.batch_autoload_on_button.clicked.connect(
        lambda _checked=False: self.batch_autoload_requested.emit(
            self.selected_plugin_names(), True
        )
    )
    self.batch_autoload_off_button = QtWidgets.QPushButton(
        "Load at start off", tmp_tab
    )
    """Disables autoload on all ticked plugins."""
    self.batch_autoload_off_button.clicked.connect(
        lambda _checked=False: self.batch_autoload_requested.emit(
            self.selected_plugin_names(), False
        )
    )
    self.batch_update_button = QtWidgets.QPushButton("Update", tmp_tab)
    """Updates selected catalog plugins when newer versions exist."""
    self.batch_update_button.setEnabled(False)
    self.batch_uninstall_button = QtWidgets.QPushButton("Uninstall", tmp_tab)
    """Uninstalls all ticked plugins without restart."""
    self.batch_uninstall_button.setProperty("variant", "danger")
    self.batch_uninstall_button.clicked.connect(
        lambda _checked=False: self.batch_uninstall_requested.emit(
            self.selected_plugin_names()
        )
    )
    tmp_filter_row.addWidget(self.batch_autoload_on_button)
    tmp_filter_row.addWidget(self.batch_autoload_off_button)
    tmp_filter_row.addWidget(self.batch_update_button)
    tmp_filter_row.addWidget(self.batch_uninstall_button)
    tmp_layout.addLayout(tmp_filter_row)

    self.installed_scroll = QtWidgets.QScrollArea(tmp_tab)
    """Scroll container holding installed plugin rows."""
    self.installed_scroll.setWidgetResizable(True)
    self._installed_container = QtWidgets.QWidget(self.installed_scroll)
    """Inner container widget inside ``installed_scroll``."""
    self._installed_list_layout = QtWidgets.QVBoxLayout(
        self._installed_container
    )
    """Vertical layout holding ``PluginRowWidget`` cards."""
    self._installed_list_layout.setContentsMargins(0, 0, 0, 0)
    self._installed_list_layout.setSpacing(6)
    self._installed_list_layout.addStretch(1)
    self.installed_scroll.setWidget(self._installed_container)
    tmp_layout.addWidget(self.installed_scroll, 1)

    self._update_batch_buttons()
    self.tabs.addTab(tmp_tab, "Installed")

  def _build_catalog_tab(self) -> None:
    """Constructs the Catalog tab scaffold before catalog fetching loads it."""
    tmp_tab = QtWidgets.QWidget(self.tabs)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_tab)
    tmp_layout.setSpacing(10)

    tmp_top = QtWidgets.QHBoxLayout()
    self.catalog_search_edit = QtWidgets.QLineEdit(tmp_tab)
    """Search box for the curated plugin catalog."""
    self.catalog_search_edit.setPlaceholderText("Search catalog…")
    self.catalog_refresh_button = QtWidgets.QPushButton("Refresh", tmp_tab)
    """Refreshes the catalog list."""
    self.catalog_install_button = QtWidgets.QPushButton(
        "Install selected", tmp_tab
    )
    """Installs ticked catalog entries."""
    self.catalog_install_button.setProperty("variant", "primary")
    self.catalog_install_button.setEnabled(False)
    self.catalog_update_all_button = QtWidgets.QPushButton(
        "Update all", tmp_tab
    )
    """Updates all installed catalog plugins with newer releases."""
    self.catalog_update_all_button.setEnabled(False)
    tmp_top.addWidget(self.catalog_search_edit, 1)
    tmp_top.addWidget(self.catalog_refresh_button)
    tmp_top.addWidget(self.catalog_update_all_button)
    tmp_top.addWidget(self.catalog_install_button)
    tmp_layout.addLayout(tmp_top)

    self.catalog_offline_label = QtWidgets.QLabel("", tmp_tab)
    """Banner shown when displaying the bundled offline catalog copy."""
    self.catalog_offline_label.setProperty("role", "muted")
    self.catalog_offline_label.hide()
    tmp_layout.addWidget(self.catalog_offline_label)

    self.catalog_placeholder = QtWidgets.QLabel(
        "Curated PyMOL+ catalog entries will appear here.", tmp_tab
    )
    """Placeholder label before catalog loading is wired."""
    self.catalog_placeholder.setProperty("role", "muted")
    self.catalog_placeholder.setAlignment(
        QtCore.Qt.AlignmentFlag.AlignCenter
    )
    tmp_layout.addWidget(self.catalog_placeholder, 1)
    self.tabs.addTab(tmp_tab, "Catalog")

  def _build_settings_tab(self) -> None:
    """Constructs the Settings tab for install location, path, and catalog."""
    tmp_tab = QtWidgets.QWidget(self.tabs)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_tab)
    tmp_layout.setSpacing(12)

    tmp_layout.addWidget(QtWidgets.QLabel("Install location", tmp_tab))
    tmp_loc_row, self.location_edit, self.location_button = _make_location_row(
        tmp_tab, self._scheme
    )
    """Read-only install location field and Change location folder button."""
    self.location_button.clicked.connect(
        lambda _checked=False: self.change_location_requested.emit()
    )
    tmp_layout.addLayout(tmp_loc_row)

    tmp_layout.addWidget(
        QtWidgets.QLabel("Plugin folders (startup path)", tmp_tab)
    )
    tmp_path_row = QtWidgets.QHBoxLayout()
    self.startup_paths_list = QtWidgets.QListWidget(tmp_tab)
    """List of PyMOL startup plugin search directories."""
    tmp_path_row.addWidget(self.startup_paths_list, 1)

    tmp_path_btns = QtWidgets.QVBoxLayout()
    self.path_add_button = QtWidgets.QPushButton("Add…", tmp_tab)
    """Adds a folder to the startup path."""
    self.path_up_button = QtWidgets.QPushButton("Up", tmp_tab)
    """Moves selected startup path higher."""
    self.path_down_button = QtWidgets.QPushButton("Down", tmp_tab)
    """Moves selected startup path lower."""
    self.path_remove_button = QtWidgets.QPushButton("Remove", tmp_tab)
    """Removes selected startup path."""
    self.path_add_button.clicked.connect(self._add_startup_path)
    self.path_up_button.clicked.connect(lambda: self._move_startup_path(-1))
    self.path_down_button.clicked.connect(lambda: self._move_startup_path(1))
    self.path_remove_button.clicked.connect(self._remove_startup_path)
    for tmp_button in (
        self.path_add_button,
        self.path_up_button,
        self.path_down_button,
        self.path_remove_button,
    ):
      tmp_path_btns.addWidget(tmp_button)
    tmp_path_btns.addStretch(1)
    tmp_path_row.addLayout(tmp_path_btns)
    tmp_layout.addLayout(tmp_path_row, 1)

    tmp_layout.addWidget(QtWidgets.QLabel("Catalog address", tmp_tab))
    tmp_cat_row = QtWidgets.QHBoxLayout()
    self.catalog_url_edit = QtWidgets.QLineEdit(tmp_tab)
    """Editable URL of the remote catalog JSON."""
    self.catalog_url_edit.editingFinished.connect(
        lambda: self.catalog_url_changed.emit(self.catalog_url_edit.text())
    )
    tmp_reset_btn = QtWidgets.QPushButton("Reset", tmp_tab)
    tmp_reset_btn.clicked.connect(self._reset_catalog_url)
    tmp_cat_row.addWidget(self.catalog_url_edit, 1)
    tmp_cat_row.addWidget(tmp_reset_btn)
    tmp_layout.addLayout(tmp_cat_row)

    self.load_new_checkbox = QtWidgets.QCheckBox(
        "Load new plugins at start", tmp_tab
    )
    """Whether newly installed plugins enable autoload by default."""
    self.load_new_checkbox.toggled.connect(
        lambda checked: self.load_new_at_start_changed.emit(checked)
    )
    tmp_layout.addWidget(self.load_new_checkbox)

    self.tabs.addTab(tmp_tab, "Settings")

  def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
    """Accepts drag events anywhere on the dialog with valid plugin sources.

    Args:
      event: Qt drag-enter event.
    """
    if _extract_dropped_paths(event.mimeData()):
      event.acceptProposedAction()
      return
    event.ignore()

  def dropEvent(self, event: QtGui.QDropEvent) -> None:
    """Forwards dropped plugin file/folder paths to ``files_dropped``.

    Args:
      event: Qt drop event.
    """
    tmp_paths = _extract_dropped_paths(event.mimeData())
    if tmp_paths:
      self.files_dropped.emit(tmp_paths)
      event.acceptProposedAction()
      return
    event.ignore()

  def _emit_install_urls(self) -> None:
    """Splits non-empty lines from ``url_input`` and emits them."""
    tmp_lines = [
        tmp_line.strip()
        for tmp_line in self.url_input.toPlainText().splitlines()
        if tmp_line.strip()
    ]
    if tmp_lines:
      self.install_urls_requested.emit(tmp_lines)

  def set_installed_entries(
      self, entries: Sequence[service.PluginStatusEntry]
  ) -> None:
    """Rebuilds the Installed plugin row cards from ``entries``.

    Args:
      entries: Ordered ``PluginStatusEntry`` sequence.
    """
    tmp_selected = set(self.selected_plugin_names())
    self.row_widgets.clear()
    while self._installed_list_layout.count() > 1:
      tmp_item = self._installed_list_layout.takeAt(0)
      tmp_widget = tmp_item.widget()
      if tmp_widget is not None:
        tmp_widget.deleteLater()

    for tmp_entry in entries:
      tmp_row = PluginRowWidget(tmp_entry, self._installed_container)
      if (
          tmp_entry.name in tmp_selected
          and tmp_entry.status != "restart_pending"
      ):
        tmp_row.select_checkbox.setChecked(True)
      tmp_row.selection_changed.connect(self._update_batch_buttons)
      tmp_row.autoload_toggled.connect(self.autoload_toggled.emit)
      tmp_row.info_clicked.connect(self.info_requested.emit)
      self.row_widgets[tmp_entry.name] = tmp_row
      tmp_insert_at = max(0, self._installed_list_layout.count() - 1)
      self._installed_list_layout.insertWidget(tmp_insert_at, tmp_row)

    self._apply_filter(self.filter_edit.text())
    self._update_batch_buttons()

  def selected_plugin_names(self) -> list[str]:
    """Returns names of currently ticked installed plugins.

    Returns:
      List of selected plugin names.
    """
    return [
        tmp_name
        for tmp_name, tmp_row in self.row_widgets.items()
        if tmp_row.select_checkbox.isChecked()
    ]

  def set_selected_plugins(self, names: Sequence[str]) -> None:
    """Checks rows matching ``names`` and unchecks others.

    Args:
      names: Plugin names to select.
    """
    tmp_target = set(names)
    for tmp_name, tmp_row in self.row_widgets.items():
      if tmp_row.select_checkbox.isEnabled():
        tmp_row.select_checkbox.setChecked(tmp_name in tmp_target)
    self._update_batch_buttons()

  def _apply_filter(self, text: str) -> None:
    """Shows only installed plugin rows matching ``text``.

    Args:
      text: Case-insensitive filter string.
    """
    tmp_query = text.strip().lower()
    for tmp_name, tmp_row in self.row_widgets.items():
      tmp_row.setVisible(not tmp_query or tmp_query in tmp_name.lower())

  def _update_batch_buttons(self) -> None:
    """Updates selection label and batch action button enabled states."""
    tmp_count = len(self.selected_plugin_names())
    self.selection_label.setText(f"{tmp_count} selected")
    tmp_any = tmp_count > 0
    self.batch_uninstall_button.setEnabled(tmp_any)
    self.batch_autoload_on_button.setEnabled(tmp_any)
    self.batch_autoload_off_button.setEnabled(tmp_any)

  def set_settings(
      self,
      install_dir: str,
      startup_paths: Sequence[str],
      catalog_url: str,
      load_new_at_start: bool,
  ) -> None:
    """Populates Settings tab controls from persistent configuration.

    Args:
      install_dir: Current plugin installation folder path.
      startup_paths: User startup search paths.
      catalog_url: Active catalog JSON URL.
      load_new_at_start: Default autoload flag for newly installed plugins.
    """
    self._default_location_path = install_dir
    self.location_edit.setText(install_dir)
    self.startup_paths_list.clear()
    for tmp_path in startup_paths:
      self.startup_paths_list.addItem(tmp_path)
    self.catalog_url_edit.setText(catalog_url)
    self.load_new_checkbox.blockSignals(True)
    self.load_new_checkbox.setChecked(load_new_at_start)
    self.load_new_checkbox.blockSignals(False)

  def _emit_startup_paths(self) -> None:
    """Emits the current ``startup_paths_list`` items."""
    tmp_paths = [
        self.startup_paths_list.item(tmp_index).text()
        for tmp_index in range(self.startup_paths_list.count())
    ]
    self.startup_paths_changed.emit(tmp_paths)

  def _add_startup_path(self) -> None:
    """Prompts for an additional startup plugin directory and adds it."""
    tmp_chosen = QtWidgets.QFileDialog.getExistingDirectory(
        self, "Add plugin folder", self.location_edit.text()
    )
    if tmp_chosen:
      self.startup_paths_list.addItem(tmp_chosen)
      self._emit_startup_paths()

  def _move_startup_path(self, delta: int) -> None:
    """Moves the selected startup folder up or down by ``delta``.

    Args:
      delta: ``-1`` to move up, ``1`` to move down.
    """
    tmp_row = self.startup_paths_list.currentRow()
    tmp_next = tmp_row + delta
    if tmp_row < 0 or not (0 <= tmp_next < self.startup_paths_list.count()):
      return
    tmp_item = self.startup_paths_list.takeItem(tmp_row)
    self.startup_paths_list.insertItem(tmp_next, tmp_item)
    self.startup_paths_list.setCurrentRow(tmp_next)
    self._emit_startup_paths()

  def _remove_startup_path(self) -> None:
    """Removes the selected startup folder from the list."""
    tmp_row = self.startup_paths_list.currentRow()
    if tmp_row >= 0:
      self.startup_paths_list.takeItem(tmp_row)
      self._emit_startup_paths()

  def _reset_catalog_url(self) -> None:
    """Resets the catalog URL field to ``registry.DEFAULT_CATALOG_URL``."""
    self.catalog_url_edit.setText(registry.DEFAULT_CATALOG_URL)
    self.catalog_url_changed.emit(registry.DEFAULT_CATALOG_URL)

  def show_notice(self, message: str) -> None:
    """Displays ``message`` in the top inline notice banner.

    Args:
      message: Warning or status summary text.
    """
    self.notice_label.setText(message)
    self.notice_banner.show()

  def clear_notice(self) -> None:
    """Hides the inline notice banner."""
    self.notice_label.clear()
    self.notice_banner.hide()

  def apply_theme(self, scheme: str) -> None:
    """Applies the dark or light PyMOL+ stylesheet and refreshes icons.

    Args:
      scheme: ``_theme.DARK`` or ``_theme.LIGHT``.
    """
    self._scheme = scheme
    tmp_palette = _theme.palette_for(scheme)
    self.setStyleSheet(_theme.build_plugin_manager_stylesheet(tmp_palette))
    self.location_button.setIcon(
        _icons.make_icon(_icons.draw_folder, 16, tmp_palette.text_primary)
    )


class BatchConfirmDialog(QtWidgets.QDialog):
  """Single-sheet batch confirmation, progress, and result summary dialog."""

  change_location_requested = QtCore.Signal()
  """Emitted when the user clicks the Change location folder button."""

  install_confirmed = QtCore.Signal()
  """Emitted when the user confirms installing the batch."""

  cancel_requested = QtCore.Signal()
  """Emitted when the user cancels during an active batch install."""

  def __init__(
      self,
      plan: service.InstallPlan,
      parent: QtWidgets.QWidget | None = None,
      scheme: str | None = None,
  ) -> None:
    """Builds the confirmation and progress dialog for ``plan``.

    Args:
      plan: Prepared ``InstallPlan`` from ``PluginService.plan_install``.
      parent: Optional parent widget.
      scheme: Optional initial theme scheme override.
    """
    super().__init__(parent)
    self.setObjectName("pymol3_plugin_batch_dialog")
    self.setWindowTitle("Confirm Plugin Installation")
    self.resize(620, 480)

    self._scheme = (
        _theme.detect_color_scheme() if scheme is None else scheme
    )
    """Active theme scheme."""
    self._stack = QtWidgets.QStackedWidget(self)
    """Page switcher between confirmation sheet and progress/summary."""

    tmp_root = QtWidgets.QVBoxLayout(self)
    tmp_root.setContentsMargins(14, 14, 14, 14)
    tmp_root.addWidget(self._stack)

    self._build_confirm_page()
    self._build_progress_page()
    self.set_plan(plan)
    self.apply_theme(self._scheme)

  def _build_confirm_page(self) -> None:
    """Constructs the batch confirmation page."""
    tmp_page = QtWidgets.QWidget(self._stack)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_page)
    tmp_layout.setSpacing(10)

    self._items_scroll = QtWidgets.QScrollArea(tmp_page)
    """Scroll area listing every plugin in the batch."""
    self._items_scroll.setWidgetResizable(True)
    self._items_container = QtWidgets.QWidget(self._items_scroll)
    """Container inside ``_items_scroll``."""
    self._items_layout = QtWidgets.QVBoxLayout(self._items_container)
    """Layout holding per-item confirmation cards."""
    self._items_layout.setContentsMargins(0, 0, 0, 0)
    self._items_layout.setSpacing(6)
    self._items_scroll.setWidget(self._items_container)
    tmp_layout.addWidget(self._items_scroll, 1)

    tmp_layout.addWidget(QtWidgets.QLabel("Install location", tmp_page))
    tmp_loc_row, self.location_edit, self.location_button = _make_location_row(
        tmp_page, self._scheme
    )
    """Read-only install path field and Change location folder icon button."""
    self.location_button.clicked.connect(
        lambda _checked=False: self.change_location_requested.emit()
    )
    tmp_layout.addLayout(tmp_loc_row)

    self.shared_note_label = QtWidgets.QLabel("", tmp_page)
    """Warning displayed when installing into a shared PyMOL folder."""
    self.shared_note_label.setObjectName("batch_notice_label")
    self.shared_note_label.setWordWrap(True)
    self.shared_note_label.hide()
    tmp_layout.addWidget(self.shared_note_label)

    tmp_btns = QtWidgets.QHBoxLayout()
    tmp_btns.addStretch(1)
    self.cancel_confirm_button = QtWidgets.QPushButton("Cancel", tmp_page)
    """Cancels the batch before copying begins."""
    self.cancel_confirm_button.clicked.connect(self.reject)
    self.install_button = QtWidgets.QPushButton("Install", tmp_page)
    """Starts batch installation."""
    self.install_button.setProperty("variant", "primary")
    self.install_button.clicked.connect(self._on_install_clicked)
    tmp_btns.addWidget(self.cancel_confirm_button)
    tmp_btns.addWidget(self.install_button)
    tmp_layout.addLayout(tmp_btns)
    self._stack.addWidget(tmp_page)

  def _build_progress_page(self) -> None:
    """Constructs the live progress and final summary page."""
    tmp_page = QtWidgets.QWidget(self._stack)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_page)
    tmp_layout.setSpacing(10)

    self.progress_bar = QtWidgets.QProgressBar(tmp_page)
    """Overall batch progress bar."""
    tmp_layout.addWidget(self.progress_bar)

    self.progress_list = QtWidgets.QListWidget(tmp_page)
    """Per-plugin progress and outcome log."""
    tmp_layout.addWidget(self.progress_list, 1)

    self.summary_label = QtWidgets.QLabel("", tmp_page)
    """Final batch result summary."""
    self.summary_label.setWordWrap(True)
    tmp_layout.addWidget(self.summary_label)

    tmp_btns = QtWidgets.QHBoxLayout()
    tmp_btns.addStretch(1)
    self.progress_cancel_button = QtWidgets.QPushButton("Cancel", tmp_page)
    """Requests cancellation between plugins, or closes once complete."""
    self.progress_cancel_button.clicked.connect(self._on_progress_button)
    tmp_btns.addWidget(self.progress_cancel_button)
    tmp_layout.addLayout(tmp_btns)
    self._progress_done = False
    """Tracks whether the progress page has completed."""
    self._stack.addWidget(tmp_page)

  def _on_install_clicked(self) -> None:
    """Emits confirmation or accepts dialog when no external handler runs."""
    self.install_confirmed.emit()
    if self.receivers(self.install_confirmed) == 0:
      self.accept()

  def _on_progress_button(self) -> None:
    """Requests cancellation while running, or closes after completion."""
    if self._progress_done:
      self.accept()
      return
    self.progress_cancel_button.setEnabled(False)
    self.cancel_requested.emit()

  def set_plan(self, plan: service.InstallPlan) -> None:
    """Populates confirmation rows, location field, and shared notice.

    Args:
      plan: Current ``InstallPlan``.
    """
    while self._items_layout.count():
      tmp_item = self._items_layout.takeAt(0)
      tmp_widget = tmp_item.widget()
      if tmp_widget is not None:
        tmp_widget.deleteLater()

    tmp_valid_count = 0
    for tmp_planned in plan.items:
      tmp_card = QtWidgets.QFrame(self._items_container)
      tmp_card.setObjectName("batch_item_card")
      tmp_card_layout = QtWidgets.QVBoxLayout(tmp_card)
      tmp_card_layout.setContentsMargins(10, 8, 10, 8)
      tmp_card_layout.setSpacing(3)

      tmp_title = tmp_planned.name or pathlib.Path(tmp_planned.source).name
      tmp_ver = f" v{tmp_planned.version}" if tmp_planned.version else ""
      tmp_header = QtWidgets.QLabel(f"{tmp_title}{tmp_ver}", tmp_card)
      tmp_font = tmp_header.font()
      tmp_font.setBold(True)
      tmp_header.setFont(tmp_font)
      tmp_card_layout.addWidget(tmp_header)

      tmp_source_label = QtWidgets.QLabel(
          f"Source: {tmp_planned.source}", tmp_card
      )
      tmp_source_label.setProperty("role", "muted")
      tmp_source_label.setWordWrap(True)
      tmp_card_layout.addWidget(tmp_source_label)

      if tmp_planned.requirements:
        tmp_reqs = QtWidgets.QLabel(
            "Python packages: " + ", ".join(tmp_planned.requirements),
            tmp_card,
        )
        tmp_reqs.setWordWrap(True)
        tmp_card_layout.addWidget(tmp_reqs)

      if tmp_planned.error:
        tmp_error_label = QtWidgets.QLabel(
            f"Error: {tmp_planned.error}", tmp_card
        )
        tmp_error_label.setObjectName("batch_notice_label")
        tmp_error_label.setWordWrap(True)
        tmp_card_layout.addWidget(tmp_error_label)
      else:
        tmp_valid_count += 1
        if tmp_planned.warnings:
          tmp_warn = QtWidgets.QLabel(
              "Warnings: " + "; ".join(tmp_planned.warnings), tmp_card
          )
          tmp_warn.setProperty("role", "muted")
          tmp_warn.setWordWrap(True)
          tmp_card_layout.addWidget(tmp_warn)

      self._items_layout.addWidget(tmp_card)

    self._items_layout.addStretch(1)
    self.location_edit.setText(str(plan.install_dir))
    if plan.shared_folder_note:
      self.shared_note_label.setText(plan.shared_folder_note)
      self.shared_note_label.show()
    else:
      self.shared_note_label.hide()
    self.install_button.setEnabled(tmp_valid_count > 0)

  def switch_to_progress(self, total: int) -> None:
    """Switches the dialog to live batch progress tracking.

    Args:
      total: Number of items in the batch.
    """
    self._progress_done = False
    self.progress_bar.setRange(0, max(1, total))
    self.progress_bar.setValue(0)
    self.progress_list.clear()
    self.summary_label.setText("Installing plugins…")
    self.progress_cancel_button.setText("Cancel")
    self.progress_cancel_button.setEnabled(True)
    self.setWindowTitle("Installing Plugins")
    self._stack.setCurrentIndex(1)

  def append_progress(self, item_result: service.InstallItemResult) -> None:
    """Records one completed plugin item in the progress list.

    Args:
      item_result: Result for one plugin.
    """
    tmp_prefix = "OK" if item_result.ok else "Failed"
    self.progress_list.addItem(
        f"[{tmp_prefix}] {item_result.name}: {item_result.message}"
    )
    self.progress_bar.setValue(self.progress_bar.value() + 1)

  def finish_progress(self, result: service.BatchInstallResult) -> None:
    """Displays the final install summary and turns Cancel into Close.

    Args:
      result: Aggregate ``BatchInstallResult``.
    """
    self._progress_done = True
    tmp_ok = sum(1 for tmp_item in result.results if tmp_item.ok)
    tmp_fail = sum(1 for tmp_item in result.results if not tmp_item.ok)
    tmp_summary = f"{tmp_ok} installed, {tmp_fail} failed"
    if result.cancelled:
      tmp_summary += " (cancelled)"
    self.summary_label.setText(tmp_summary)
    self.progress_cancel_button.setText("Close")
    self.progress_cancel_button.setEnabled(True)

  def apply_theme(self, scheme: str) -> None:
    """Applies the dark or light PyMOL+ stylesheet and refreshes folder icon.

    Args:
      scheme: ``_theme.DARK`` or ``_theme.LIGHT``.
    """
    self._scheme = scheme
    tmp_palette = _theme.palette_for(scheme)
    self.setStyleSheet(_theme.build_plugin_manager_stylesheet(tmp_palette))
    self.location_button.setIcon(
        _icons.make_icon(_icons.draw_folder, 16, tmp_palette.text_primary)
    )


class PluginInfoDialog(QtWidgets.QDialog):
  """Metadata, registered commands, and docstring viewer for one plugin."""

  def __init__(
      self,
      plugin_info: object,
      parent: QtWidgets.QWidget | None = None,
      scheme: str | None = None,
  ) -> None:
    """Populates the metadata table and docstring browser for ``plugin_info``.

    Args:
      plugin_info: ``pymol.plugins.PluginInfo`` instance.
      parent: Optional parent widget.
      scheme: Optional theme scheme override.
    """
    super().__init__(parent)
    self.setObjectName("pymol3_plugin_info_dialog")
    self.setWindowTitle(f"Plugin Info: {plugin_info.name}")
    self.resize(580, 440)

    tmp_layout = QtWidgets.QVBoxLayout(self)
    tmp_layout.setContentsMargins(14, 14, 14, 14)
    tmp_layout.setSpacing(10)

    tmp_table = QtWidgets.QTableWidget(0, 2, self)
    tmp_table.verticalHeader().hide()
    tmp_table.horizontalHeader().hide()
    tmp_table.horizontalHeader().setStretchLastSection(True)

    def _add_row(label: str, value: str) -> None:
      """Appends a non-editable key/value row to the metadata table.

      Args:
        label: Field name.
        value: Field value.
      """
      tmp_row = tmp_table.rowCount()
      tmp_table.insertRow(tmp_row)
      for tmp_col, tmp_text in enumerate((label, value)):
        tmp_cell = QtWidgets.QTableWidgetItem(tmp_text)
        tmp_cell.setFlags(
            tmp_cell.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable
        )
        tmp_table.setItem(tmp_row, tmp_col, tmp_cell)

    _add_row("Name", str(plugin_info.name))
    if not getattr(plugin_info, "is_temporary", False):
      _add_row("Python Module Name", str(plugin_info.mod_name))
      _add_row("Filename", str(plugin_info.filename))
    for tmp_key, tmp_value in plugin_info.get_metadata().items():
      _add_row(str(tmp_key), str(tmp_value))
    if getattr(plugin_info, "loaded", False) and getattr(
        plugin_info, "commands", None
    ):
      _add_row("Commands", ", ".join(plugin_info.commands))
    tmp_table.resizeColumnsToContents()
    tmp_layout.addWidget(tmp_table)

    tmp_doc = plugin_info.get_docstring() or "No documentation available."
    tmp_browser = QtWidgets.QTextBrowser(self)
    tmp_browser.setPlainText(tmp_doc)
    tmp_layout.addWidget(tmp_browser, 1)

    tmp_close = QtWidgets.QPushButton("Close", self)
    tmp_close.clicked.connect(self.accept)
    tmp_layout.addWidget(
        tmp_close, 0, QtCore.Qt.AlignmentFlag.AlignRight
    )

    tmp_scheme = _theme.detect_color_scheme() if scheme is None else scheme
    self.setStyleSheet(
        _theme.build_plugin_manager_stylesheet(_theme.palette_for(tmp_scheme))
    )
