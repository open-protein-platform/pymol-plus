# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Qt views and supporting dialogs for the PyMOL+ Plugin Manager."""

from __future__ import annotations

import html
from collections.abc import Callable
from collections.abc import Sequence

import pymol.Qt
from pymol3 import _icons
from pymol3 import _theme
from pymol3._plugins import _dialogs
from pymol3._plugins import _widgets
from pymol3._plugins import catalog
from pymol3._plugins import registry
from pymol3._plugins import service
from pymol3._plugins._widgets import CONTROL_HEIGHT as CONTROL_HEIGHT
from pymol3._plugins._widgets import ModernCheckBox as ModernCheckBox
from pymol3._plugins._widgets import ToggleSwitch as ToggleSwitch
from pymol3._plugins._widgets import _DropZoneFrame as _DropZoneFrame
from pymol3._plugins._widgets import _IconToolButton as _IconToolButton
from pymol3._plugins._widgets import _make_icon_button as _make_icon_button
from pymol3._plugins._widgets import _make_location_row as _make_location_row
from pymol3._plugins._widgets import _ModernScrollBar as _ModernScrollBar
from pymol3._plugins._widgets import _ModernToolTip as _ModernToolTip

QtCore = pymol.Qt.QtCore
"""QtCore module from PyMOL's active Qt binding."""

QtGui = pymol.Qt.QtGui
"""QtGui module from PyMOL's active Qt binding."""

QtWidgets = pymol.Qt.QtWidgets
"""QtWidgets module from PyMOL's active Qt binding."""

BatchConfirmDialog = _dialogs.BatchConfirmDialog
"""Re-exported batch install confirmation and progress dialog."""

ConfirmRemoveDialog = _dialogs.ConfirmRemoveDialog
"""Re-exported destructive removal confirmation dialog."""

PluginInfoDialog = _dialogs.PluginInfoDialog
"""Re-exported plugin metadata and docstring dialog."""

_ModernToolTipFilter = _widgets._ModernToolTipFilter
"""Re-exported translucent tooltip event filter."""

_StartupPathItemDelegate = _widgets._StartupPathItemDelegate
"""Re-exported solid-focus startup folder list item delegate."""

_ICON_SIZE = _widgets._ICON_SIZE
"""Default logical icon size in pixels inside toolbar and row buttons."""

_extract_dropped_paths = _widgets._extract_dropped_paths
"""Re-exported MIME drop path extractor helper."""

_install_modern_scrollbars = _widgets._install_modern_scrollbars
"""Re-exported helper attaching capsule scrollbars to scroll areas."""

_configure_line_edit = _widgets._configure_line_edit
"""Re-exported line edit height helper."""

_refresh_icon_buttons = _widgets._refresh_icon_buttons
"""Re-exported helper repainting icon buttons after theme updates."""

CATALOG_REFRESH_LINGER_MS = 3000
"""Milliseconds to keep finished catalog progress bar visible after refresh."""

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


class PluginRowWidget(QtWidgets.QFrame):
  """Row card representing one installed or restart-pending plugin."""

  selection_changed = QtCore.Signal()
  """Emitted when the row's selection checkbox changes."""

  autoload_toggled = QtCore.Signal(str, bool)
  """Emitted with (plugin_name, enabled) when Load at start toggles."""

  info_clicked = QtCore.Signal(str)
  """Emitted with plugin_name when the Info icon button is clicked."""

  update_clicked = QtCore.Signal(str)
  """Emitted with plugin_name when the Update icon button is clicked."""

  def __init__(
      self,
      entry: service.PluginStatusEntry,
      parent: QtWidgets.QWidget | None = None,
      palette: _theme.ThemePalette | None = None,
  ) -> None:
    """Builds the row UI from entry.

    Args:
      entry: Current status snapshot for the plugin.
      parent: Optional parent widget.
      palette: Optional active ThemePalette.
    """
    super().__init__(parent)
    self.setObjectName("plugin_row_card")
    self.entry = entry
    """Snapshot displayed by this row."""
    tmp_palette = (
        _theme.palette_for(_theme.detect_color_scheme())
        if palette is None
        else palette
    )
    self._icon_buttons: list[
        tuple[_IconToolButton, _icons.IconDrawer, str]
    ] = []
    """Themed icon buttons inside this row."""

    tmp_layout = QtWidgets.QHBoxLayout(self)
    tmp_layout.setContentsMargins(12, 9, 12, 9)
    tmp_layout.setSpacing(10)

    self.select_checkbox = ModernCheckBox("", self, palette=tmp_palette)
    """Modern selection checkbox for batch actions."""
    self.select_checkbox.setToolTip("Select plugin")
    self.select_checkbox.setAccessibleName("Select plugin")
    self.select_checkbox.setEnabled(entry.status != "restart_pending")
    self.select_checkbox.toggled.connect(
        lambda _checked: self.selection_changed.emit()
    )
    tmp_layout.addWidget(self.select_checkbox)

    tmp_info_col = QtWidgets.QVBoxLayout()
    tmp_info_col.setSpacing(4)

    tmp_top_line = QtWidgets.QHBoxLayout()
    tmp_top_line.setSpacing(6)
    self.name_label = QtWidgets.QLabel(entry.name, self)
    """Plugin module name label."""
    tmp_font = self.name_label.font()
    tmp_font.setBold(True)
    self.name_label.setFont(tmp_font)
    self.name_label.setWordWrap(False)
    tmp_top_line.addWidget(
        self.name_label, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )

    tmp_ver_text = f"v{entry.version}" if entry.version else ""
    self.version_label = QtWidgets.QLabel(tmp_ver_text, self)
    """Version caption label."""
    self.version_label.setProperty("role", "muted")
    tmp_top_line.addWidget(
        self.version_label, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )

    tmp_source_text = _SOURCE_LABELS.get(entry.source_kind, "File")
    self.source_badge = QtWidgets.QLabel(tmp_source_text, self)
    """Source provenance badge."""
    self.source_badge.setProperty("badge", "muted")
    self.source_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    self.source_badge.setSizePolicy(
        QtWidgets.QSizePolicy.Policy.Fixed,
        QtWidgets.QSizePolicy.Policy.Fixed,
    )
    tmp_top_line.addWidget(
        self.source_badge, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )

    tmp_status_text, tmp_badge_kind = _STATUS_LABELS.get(
        entry.status, ("Not loaded", "muted")
    )
    self.status_label = QtWidgets.QLabel(tmp_status_text, self)
    """Status badge label."""
    self.status_label.setProperty("badge", tmp_badge_kind)
    self.status_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    self.status_label.setSizePolicy(
        QtWidgets.QSizePolicy.Policy.Fixed,
        QtWidgets.QSizePolicy.Policy.Fixed,
    )
    tmp_top_line.addWidget(
        self.status_label, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )
    if entry.update_available_version:
      tmp_update_badge = QtWidgets.QLabel(
          f"Update v{entry.update_available_version}", self
      )
      tmp_update_badge.setProperty("badge", "info")
      tmp_update_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
      tmp_update_badge.setSizePolicy(
          QtWidgets.QSizePolicy.Policy.Fixed,
          QtWidgets.QSizePolicy.Policy.Fixed,
      )
      tmp_top_line.addWidget(
          tmp_update_badge, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
      )
    tmp_top_line.addStretch(1)
    tmp_info_col.addLayout(tmp_top_line)

    tmp_details: list[str] = []
    if not entry.is_default_folder and entry.folder:
      tmp_details.append(f"Folder: {entry.folder}")
    if entry.load_error:
      tmp_details.append(entry.load_error)
    if entry.restart_reasons:
      tmp_details.append("; ".join(entry.restart_reasons))

    self.details_label: QtWidgets.QLabel | None = None
    """Optional wrapped secondary line showing folder path, errors, or notes."""
    if tmp_details:
      tmp_detail_text = " | ".join(tmp_details)
      self.details_label = QtWidgets.QLabel(tmp_detail_text, self)
      self.details_label.setProperty("role", "muted")
      self.details_label.setWordWrap(True)
      self.details_label.setTextInteractionFlags(
          QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
      )
      self.details_label.setToolTip(tmp_detail_text)
      tmp_detail_font = self.details_label.font()
      tmp_detail_font.setPointSize(9)
      self.details_label.setFont(tmp_detail_font)
      tmp_info_col.addWidget(self.details_label)

    tmp_layout.addLayout(tmp_info_col, 1)

    self.autoload_checkbox = ToggleSwitch("", self, palette=tmp_palette)
    """Modern pill toggle controlling startup autoload."""
    self.autoload_checkbox.setToolTip("Load at start")
    self.autoload_checkbox.setAccessibleName("Load at start")
    self.autoload_checkbox.setChecked(entry.autoload)
    self.autoload_checkbox.setEnabled(entry.status != "restart_pending")
    self.autoload_checkbox.toggled.connect(
        lambda checked: self.autoload_toggled.emit(entry.name, checked)
    )
    tmp_layout.addWidget(self.autoload_checkbox)

    self.update_button: _IconToolButton | None = None
    """Icon button updating this plugin when a newer catalog version exists."""
    if entry.update_available_version:
      self.update_button = _make_icon_button(
          self,
          _icons.draw_update,
          f"Update to v{entry.update_available_version}",
          tmp_palette,
          self._icon_buttons,
          variant="info",
          icon_size=18,
      )
      self.update_button.setEnabled(entry.status != "restart_pending")
      self.update_button.clicked.connect(
          lambda _checked=False: self.update_clicked.emit(entry.name)
      )
      tmp_layout.addWidget(self.update_button)

    self.info_button = _make_icon_button(
        self,
        _icons.draw_info,
        "Plugin info",
        tmp_palette,
        self._icon_buttons,
        variant="info",
    )
    """Icon button opening plugin metadata and docstring."""
    self.info_button.setEnabled(entry.status != "restart_pending")
    self.info_button.clicked.connect(
        lambda _checked=False: self.info_clicked.emit(entry.name)
    )
    tmp_layout.addWidget(self.info_button)

  def apply_palette(self, palette: _theme.ThemePalette) -> None:
    """Applies palette colors to custom-painted controls and icons.

    Args:
      palette: Active dark or light ThemePalette.
    """
    self.select_checkbox.apply_palette(palette)
    self.autoload_checkbox.apply_palette(palette)
    _refresh_icon_buttons(self._icon_buttons, palette)


class CatalogRowWidget(QtWidgets.QFrame):
  """Row card representing one entry in the curated PyMOL+ Catalog."""

  selection_changed = QtCore.Signal()
  """Emitted when the catalog row selection checkbox toggles."""

  def __init__(
      self,
      entry: catalog.CatalogEntry,
      installed_version: str | None = None,
      update_available: bool = False,
      older_tested: bool = False,
      parent: QtWidgets.QWidget | None = None,
      palette: _theme.ThemePalette | None = None,
  ) -> None:
    """Builds a curated catalog row card from entry and install status.

    Args:
      entry: Curated CatalogEntry metadata.
      installed_version: Currently installed version string, or None.
      update_available: True when catalog version exceeds installed_version.
      older_tested: True when tested_with is older than running PyMOL+.
      parent: Optional parent widget.
      palette: Optional active ThemePalette.
    """
    super().__init__(parent)
    self.setObjectName("plugin_row_card")
    self.entry = entry
    """Curated catalog entry metadata."""
    self.is_installed = installed_version is not None
    """True when this catalog plugin is currently installed."""
    self.update_available = bool(update_available)
    """True when a newer catalog version is available."""
    tmp_palette = (
        _theme.palette_for(_theme.detect_color_scheme())
        if palette is None
        else palette
    )

    tmp_layout = QtWidgets.QHBoxLayout(self)
    tmp_layout.setContentsMargins(12, 9, 12, 9)
    tmp_layout.setSpacing(10)

    self.select_checkbox = ModernCheckBox("", self, palette=tmp_palette)
    """Modern checkbox selecting this catalog plugin for install."""
    self.select_checkbox.setToolTip(f"Select {entry.title}")
    self.select_checkbox.setAccessibleName(f"Select {entry.title}")
    self.select_checkbox.toggled.connect(
        lambda _checked: self.selection_changed.emit()
    )
    tmp_layout.addWidget(self.select_checkbox)

    tmp_info_col = QtWidgets.QVBoxLayout()
    tmp_info_col.setSpacing(4)

    tmp_top = QtWidgets.QHBoxLayout()
    tmp_top.setSpacing(6)
    self.title_label = QtWidgets.QLabel(entry.title, self)
    """Catalog display title label."""
    tmp_font = self.title_label.font()
    tmp_font.setBold(True)
    self.title_label.setFont(tmp_font)
    self.title_label.setWordWrap(False)
    tmp_top.addWidget(
        self.title_label, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )

    self.version_label = QtWidgets.QLabel(f"v{entry.version}", self)
    """Catalog version label."""
    self.version_label.setProperty("role", "muted")
    tmp_top.addWidget(
        self.version_label, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )

    self.licence_badge = QtWidgets.QLabel(entry.licence, self)
    """Plugin SPDX or open-source licence badge."""
    self.licence_badge.setProperty("badge", "licence")
    self.licence_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    self.licence_badge.setSizePolicy(
        QtWidgets.QSizePolicy.Policy.Fixed,
        QtWidgets.QSizePolicy.Policy.Fixed,
    )
    tmp_top.addWidget(
        self.licence_badge, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )

    self.status_badge: QtWidgets.QLabel | None = None
    """Badge indicating Installed or Update available status."""
    if update_available:
      self.status_badge = QtWidgets.QLabel(
          f"Update available (v{entry.version})", self
      )
      self.status_badge.setProperty("badge", "info")
      self.status_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
      self.status_badge.setSizePolicy(
          QtWidgets.QSizePolicy.Policy.Fixed,
          QtWidgets.QSizePolicy.Policy.Fixed,
      )
      tmp_top.addWidget(
          self.status_badge, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
      )
    elif installed_version is not None:
      self.status_badge = QtWidgets.QLabel("Installed", self)
      self.status_badge.setProperty("badge", "accent")
      self.status_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
      self.status_badge.setSizePolicy(
          QtWidgets.QSizePolicy.Policy.Fixed,
          QtWidgets.QSizePolicy.Policy.Fixed,
      )
      tmp_top.addWidget(
          self.status_badge, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
      )

    self.tested_badge: QtWidgets.QLabel | None = None
    """Optional badge shown when tested_with predates this PyMOL+ build."""
    if older_tested:
      self.tested_badge = QtWidgets.QLabel(
          "Not tested with this version", self
      )
      self.tested_badge.setProperty("badge", "muted")
      self.tested_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
      self.tested_badge.setSizePolicy(
          QtWidgets.QSizePolicy.Policy.Fixed,
          QtWidgets.QSizePolicy.Policy.Fixed,
      )
      tmp_top.addWidget(
          self.tested_badge, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
      )

    tmp_top.addStretch(1)
    tmp_info_col.addLayout(tmp_top)

    self.description_label = QtWidgets.QLabel(entry.description, self)
    """Wrapped plugin description."""
    self.description_label.setProperty("role", "muted")
    self.description_label.setWordWrap(True)
    self.description_label.setTextInteractionFlags(
        QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
    )
    tmp_info_col.addWidget(self.description_label)

    tmp_meta = QtWidgets.QHBoxLayout()
    tmp_meta.setSpacing(10)
    tmp_safe_url = html.escape(entry.homepage, quote=True)
    self.homepage_label = QtWidgets.QLabel(
        f"<a href='{tmp_safe_url}'>{tmp_safe_url}</a>", self
    )
    """Clickable HTTPS homepage link."""
    self.homepage_label.setProperty("role", "muted")
    self.homepage_label.setOpenExternalLinks(True)
    self.homepage_label.setToolTip(entry.homepage)
    tmp_meta.addWidget(self.homepage_label)
    if entry.requirements:
      tmp_reqs_text = "Requires: " + ", ".join(entry.requirements)
      tmp_reqs_label = QtWidgets.QLabel(tmp_reqs_text, self)
      tmp_reqs_label.setProperty("role", "muted")
      tmp_reqs_label.setWordWrap(True)
      tmp_meta.addWidget(tmp_reqs_label, 1)
    else:
      tmp_meta.addStretch(1)
    tmp_info_col.addLayout(tmp_meta)

    tmp_layout.addLayout(tmp_info_col, 1)

  def apply_palette(self, palette: _theme.ThemePalette) -> None:
    """Applies dark or light palette colors to checkbox painting.

    Args:
      palette: Active ThemePalette.
    """
    self.select_checkbox.apply_palette(palette)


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

  batch_update_requested = QtCore.Signal(list)
  """Emits selected installed catalog plugin names to update."""

  batch_autoload_requested = QtCore.Signal(list, bool)
  """Emits (plugin_names, enabled) for batch autoload changes."""

  autoload_toggled = QtCore.Signal(str, bool)
  """Emits (plugin_name, enabled) when one row's switch toggles."""

  info_requested = QtCore.Signal(str)
  """Emits plugin name when Info is clicked."""

  catalog_refresh_requested = QtCore.Signal()
  """Emits when the user clicks Refresh catalog."""

  catalog_install_requested = QtCore.Signal(list)
  """Emits selected catalog plugin names to install."""

  catalog_update_all_requested = QtCore.Signal()
  """Emits when the user clicks Update all on the Catalog tab."""

  export_list_requested = QtCore.Signal()
  """Emits when Export plugin list is clicked."""

  import_list_requested = QtCore.Signal()
  """Emits when Install from list is clicked."""

  change_location_requested = QtCore.Signal()
  """Emits when the Settings Change location button is clicked."""

  open_location_requested = QtCore.Signal()
  """Emits when Open install folder is clicked on Settings."""

  reset_location_requested = QtCore.Signal()
  """Emits when Reset install location is clicked on Settings."""

  startup_paths_changed = QtCore.Signal(list)
  """Emits updated startup plugin directories from Settings."""

  catalog_url_changed = QtCore.Signal(str)
  """Emits updated catalog URL from Settings."""

  load_new_at_start_changed = QtCore.Signal(bool)
  """Emits updated Load new plugins at start setting."""

  network_access_changed = QtCore.Signal(bool)
  """Emits updated Allow online catalog and downloads preference."""

  def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
    """Initializes the three-tab Plugin Manager dialog.

    Args:
      parent: Optional parent widget.
    """
    super().__init__(parent)
    self.setObjectName("pymol3_plugin_manager")
    self.setWindowTitle("Plugin Manager")
    self.setAcceptDrops(True)
    self.setMinimumSize(760, 560)
    self.resize(820, 640)

    self._scheme = _theme.detect_color_scheme()
    """Active theme scheme (dark or light)."""
    self._icon_buttons: list[
        tuple[_IconToolButton, _icons.IconDrawer, str]
    ] = []
    """Registered icon buttons refreshed when the theme changes."""
    self._scrollbars: list[_ModernScrollBar] = []
    """Registered modern pill scrollbars refreshed on theme change."""
    self._catalog_has_updates = False
    """Tracks whether the currently loaded catalog has available updates."""
    self._catalog_progress_hide_timer = QtCore.QTimer(self)
    """Single-shot timer hiding finished catalog progress after lingering."""
    self._catalog_progress_hide_timer.setSingleShot(True)
    self._catalog_progress_hide_timer.timeout.connect(
        self._hide_catalog_progress
    )
    self.row_widgets: dict[str, PluginRowWidget] = {}
    """Rendered installed plugin rows keyed by plugin name."""
    self.catalog_row_widgets: dict[str, CatalogRowWidget] = {}
    """Rendered curated catalog rows keyed by catalog plugin name."""
    self._default_location_path = ""
    """Fallback location shown when install dir is reset."""
    self._remove_folder_confirm: Callable[
        [QtWidgets.QWidget, str], bool
    ] = self._default_remove_folder_confirm
    """Confirmation callback invoked before removing a startup folder."""

    tmp_palette = _theme.palette_for(self._scheme)
    self._tooltip_popup = _ModernToolTip(self, palette=tmp_palette)
    """Translucent rounded floating tooltip popup for PluginManagerView."""
    self._tooltip_filter = _ModernToolTipFilter(self._tooltip_popup, self)
    """Event filter routing child tooltips to _tooltip_popup."""
    tmp_root = QtWidgets.QVBoxLayout(self)
    tmp_root.setContentsMargins(14, 14, 14, 14)
    tmp_root.setSpacing(10)

    self.notice_banner = QtWidgets.QFrame(self)
    """Inline warning/error banner."""
    self.notice_banner.setObjectName("plugin_notice_banner")
    tmp_banner_layout = QtWidgets.QHBoxLayout(self.notice_banner)
    tmp_banner_layout.setContentsMargins(10, 6, 10, 6)
    tmp_banner_layout.setSpacing(8)
    tmp_notice_scroll = QtWidgets.QScrollArea(self.notice_banner)
    tmp_notice_scroll.setWidgetResizable(True)
    tmp_notice_scroll.setMaximumHeight(68)
    _install_modern_scrollbars(tmp_notice_scroll, tmp_palette, self._scrollbars)
    tmp_notice_scroll.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_notice_scroll.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.notice_label = QtWidgets.QLabel("", tmp_notice_scroll)
    """Message shown inside notice_banner."""
    self.notice_label.setObjectName("plugin_notice_label")
    self.notice_label.setWordWrap(True)
    self.notice_label.setTextInteractionFlags(
        QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
    )
    tmp_notice_scroll.setWidget(self.notice_label)
    self.dismiss_notice_button = _make_icon_button(
        self.notice_banner,
        _icons.draw_close,
        "Dismiss",
        tmp_palette,
        self._icon_buttons,
    )
    """Icon button dismissing the inline notice banner."""
    self.dismiss_notice_button.clicked.connect(self.clear_notice)
    tmp_banner_layout.addWidget(tmp_notice_scroll, 1)
    tmp_banner_layout.addWidget(self.dismiss_notice_button)
    self.notice_banner.hide()
    tmp_root.addWidget(self.notice_banner)

    self.resolve_progress_frame = QtWidgets.QFrame(self)
    """Slim progress bar shown while downloading and staging plugin sources."""
    tmp_resolve_layout = QtWidgets.QHBoxLayout(self.resolve_progress_frame)
    tmp_resolve_layout.setContentsMargins(2, 0, 2, 0)
    tmp_resolve_layout.setSpacing(10)
    self.resolve_progress_label = QtWidgets.QLabel(
        "Preparing plugins", self.resolve_progress_frame
    )
    """Status caption shown beside resolve_progress_bar."""
    self.resolve_progress_label.setProperty("role", "muted")
    self.resolve_progress_bar = QtWidgets.QProgressBar(
        self.resolve_progress_frame
    )
    """Indeterminate progress bar active while resolving install sources."""
    self.resolve_progress_bar.setObjectName("resolve_install_progress")
    self.resolve_progress_bar.setRange(0, 0)
    self.resolve_progress_bar.setTextVisible(False)
    self.resolve_progress_bar.setFixedHeight(6)
    tmp_resolve_layout.addWidget(self.resolve_progress_label)
    tmp_resolve_layout.addWidget(self.resolve_progress_bar, 1)
    self.resolve_progress_frame.hide()
    tmp_root.addWidget(self.resolve_progress_frame)

    self.tabs = QtWidgets.QTabWidget(self)
    """Primary tab widget holding Installed, Catalog, and Settings."""
    self.tabs.setDocumentMode(True)
    self.tabs.tabBar().setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    tmp_root.addWidget(self.tabs, 1)

    self._build_installed_tab(tmp_palette)
    self._build_catalog_tab(tmp_palette)
    self._build_settings_tab(tmp_palette)
    self._setup_shortcuts()
    self._tooltip_filter.install_on(self)
    self.apply_theme(self._scheme)

  def _build_installed_tab(self, palette: _theme.ThemePalette) -> None:
    """Constructs the Installed tab with drop zone, URL box, and list.

    Args:
      palette: Active ThemePalette.
    """
    tmp_tab = QtWidgets.QWidget(self.tabs)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_tab)
    tmp_layout.setSpacing(10)

    tmp_top_bar = QtWidgets.QHBoxLayout()
    tmp_top_bar.setSpacing(6)
    self.drop_zone = _DropZoneFrame(tmp_tab)
    """Drag-and-drop install bar."""
    self.drop_zone.setFixedHeight(46)
    self.drop_zone.dropped.connect(self.files_dropped.emit)
    tmp_dz_layout = QtWidgets.QHBoxLayout(self.drop_zone)
    tmp_dz_layout.setContentsMargins(12, 4, 12, 4)
    tmp_dz_label = QtWidgets.QLabel(
        "Drop .py, .zip, or plugin folders here", self.drop_zone
    )
    tmp_dz_label.setProperty("role", "muted")
    tmp_dz_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    tmp_dz_layout.addWidget(tmp_dz_label, 1)

    self.install_files_button = _make_icon_button(
        tmp_tab,
        _icons.draw_file_plus,
        "Install from files",
        palette,
        self._icon_buttons,
    )
    """Icon button opening multi-file plugin picker."""
    self.install_files_button.clicked.connect(
        lambda _checked=False: self.install_files_requested.emit()
    )
    self.export_list_button = _make_icon_button(
        tmp_tab,
        _icons.draw_upload,
        "Export plugin list",
        palette,
        self._icon_buttons,
    )
    """Icon button exporting installed plugins to JSON."""
    self.export_list_button.clicked.connect(
        lambda _checked=False: self.export_list_requested.emit()
    )
    self.import_list_button = _make_icon_button(
        tmp_tab,
        _icons.draw_list_import,
        "Install from list",
        palette,
        self._icon_buttons,
    )
    """Icon button importing and installing plugins from JSON."""
    self.import_list_button.clicked.connect(
        lambda _checked=False: self.import_list_requested.emit()
    )
    tmp_top_bar.addWidget(self.drop_zone, 1)
    tmp_top_bar.addWidget(
        self.install_files_button, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )
    tmp_top_bar.addWidget(
        self.export_list_button, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )
    tmp_top_bar.addWidget(
        self.import_list_button, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )
    tmp_layout.addLayout(tmp_top_bar)

    tmp_url_row = QtWidgets.QHBoxLayout()
    tmp_url_row.setSpacing(6)
    self.url_input = QtWidgets.QPlainTextEdit(tmp_tab)
    """Multi-line URL input for PyMOLWiki, GitHub, ZIP, or .py URLs."""
    self.url_input.setPlaceholderText(
        "Paste one or more URLs (PyMOLWiki, GitHub, ZIP, or .py)…"
    )
    self.url_input.setMinimumHeight(62)
    self.url_input.setMaximumHeight(92)
    _install_modern_scrollbars(self.url_input, palette, self._scrollbars)
    self.url_input.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.url_input.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.install_urls_button = _make_icon_button(
        tmp_tab,
        _icons.draw_download,
        "Install",
        palette,
        self._icon_buttons,
        variant="primary",
    )
    """Primary icon button launching batch install for pasted URLs."""
    self.install_urls_button.setEnabled(False)
    self.url_input.textChanged.connect(self._update_url_install_button)
    self.install_urls_button.clicked.connect(self._emit_install_urls)
    tmp_url_row.addWidget(self.url_input, 1)
    tmp_url_row.addWidget(
        self.install_urls_button, 0, QtCore.Qt.AlignmentFlag.AlignTop
    )
    tmp_layout.addLayout(tmp_url_row)

    tmp_filter_row = QtWidgets.QHBoxLayout()
    tmp_filter_row.setSpacing(6)
    self.installed_select_all_checkbox = ModernCheckBox(
        "Select all", tmp_tab, palette=palette
    )
    """Checkbox selecting or clearing all visible installed plugins."""
    self.installed_select_all_checkbox.setToolTip("Select all visible plugins")
    self.installed_select_all_checkbox.setAccessibleName(
        "Select all visible plugins"
    )
    self.installed_select_all_checkbox.setEnabled(False)
    self.installed_select_all_checkbox.clicked.connect(
        self._on_installed_select_all_clicked
    )
    tmp_filter_row.addWidget(self.installed_select_all_checkbox)

    self.filter_edit = _configure_line_edit(QtWidgets.QLineEdit(tmp_tab))
    """Filter box narrowing visible installed plugin rows."""
    self.filter_edit.setPlaceholderText("Filter installed plugins…")
    self.filter_edit.textChanged.connect(self._apply_filter)
    tmp_filter_row.addWidget(self.filter_edit, 1)

    self.selection_label = QtWidgets.QLabel("0 selected", tmp_tab)
    """Selection count caption."""
    self.selection_label.setProperty("role", "muted")
    tmp_filter_row.addWidget(self.selection_label)

    self.batch_autoload_chip = QtWidgets.QFrame(tmp_tab)
    """Pill-framed container grouping the batch Load at start toggle."""
    self.batch_autoload_chip.setObjectName("batch_autoload_chip")
    self.batch_autoload_chip.setFixedHeight(CONTROL_HEIGHT)
    self.batch_autoload_chip.setProperty("disabled_state", True)
    tmp_chip_layout = QtWidgets.QHBoxLayout(self.batch_autoload_chip)
    tmp_chip_layout.setContentsMargins(8, 0, 10, 0)
    tmp_chip_layout.setSpacing(0)
    self.batch_autoload_switch = ToggleSwitch(
        "Load at start", self.batch_autoload_chip, palette=palette
    )
    """Batch toggle switch enabling or disabling Load at start cleanly."""
    self.batch_autoload_switch.setAccessibleName("Load at start")
    self.batch_autoload_switch.setEnabled(False)
    self.batch_autoload_switch.clicked.connect(
        self._on_batch_autoload_clicked
    )
    tmp_chip_layout.addWidget(self.batch_autoload_switch)

    self.batch_update_button = _make_icon_button(
        tmp_tab,
        _icons.draw_update,
        "Update",
        palette,
        self._icon_buttons,
        icon_size=18,
    )
    """Icon button updating selected catalog plugins."""
    self.batch_update_button.setEnabled(False)
    self.batch_update_button.clicked.connect(
        lambda _checked=False: self.batch_update_requested.emit(
            self.selected_updatable_plugin_names()
        )
    )
    self.batch_uninstall_button = _make_icon_button(
        tmp_tab,
        _icons.draw_trash,
        "Uninstall",
        palette,
        self._icon_buttons,
        variant="danger",
    )
    """Danger icon button uninstalling all ticked plugins without restart."""
    self.batch_uninstall_button.clicked.connect(
        lambda _checked=False: self.batch_uninstall_requested.emit(
            self.selected_plugin_names()
        )
    )
    tmp_filter_row.addWidget(self.batch_autoload_chip)
    tmp_filter_row.addWidget(self.batch_update_button)
    tmp_filter_row.addWidget(self.batch_uninstall_button)
    tmp_layout.addLayout(tmp_filter_row)

    self.installed_list_frame = QtWidgets.QFrame(tmp_tab)
    """Rounded container frame framing the installed plugins list view."""
    self.installed_list_frame.setObjectName("plugin_list_surface")
    tmp_inst_frame_layout = QtWidgets.QVBoxLayout(self.installed_list_frame)
    tmp_inst_frame_layout.setContentsMargins(6, 6, 6, 6)
    tmp_inst_frame_layout.setSpacing(0)

    self.installed_scroll = QtWidgets.QScrollArea(self.installed_list_frame)
    """Scroll container holding installed plugin rows."""
    self.installed_scroll.setObjectName("plugin_list_scroll")
    self.installed_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
    self.installed_scroll.viewport().setAutoFillBackground(False)
    self.installed_scroll.setWidgetResizable(True)
    _install_modern_scrollbars(
        self.installed_scroll, palette, self._scrollbars
    )
    self.installed_scroll.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.installed_scroll.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self._installed_container = QtWidgets.QWidget(self.installed_scroll)
    """Inner container widget inside installed_scroll."""
    self._installed_container.setObjectName("plugin_list_container")
    self._installed_list_layout = QtWidgets.QVBoxLayout(
        self._installed_container
    )
    """Vertical layout holding PluginRowWidget cards."""
    self._installed_list_layout.setContentsMargins(2, 2, 4, 2)
    self._installed_list_layout.setSpacing(6)
    self._installed_list_layout.addStretch(1)
    self.installed_scroll.setWidget(self._installed_container)
    self.installed_empty_label = QtWidgets.QLabel(
        "No plugins installed yet. Drop files above or browse the Catalog.",
        self.installed_list_frame,
    )
    """Centered empty or no-match message inside installed_list_frame."""
    self.installed_empty_label.setProperty("role", "muted")
    self.installed_empty_label.setWordWrap(True)
    self.installed_empty_label.setAlignment(
        QtCore.Qt.AlignmentFlag.AlignCenter
    )
    self.installed_empty_label.setSizePolicy(
        QtWidgets.QSizePolicy.Policy.Expanding,
        QtWidgets.QSizePolicy.Policy.Expanding,
    )
    tmp_inst_frame_layout.addWidget(self.installed_scroll)
    tmp_inst_frame_layout.addWidget(self.installed_empty_label)
    tmp_layout.addWidget(self.installed_list_frame, 1)

    self._apply_filter("")
    self._update_batch_buttons()
    self.tabs.addTab(tmp_tab, "Installed")

  def _build_catalog_tab(self, palette: _theme.ThemePalette) -> None:
    """Constructs the Catalog tab scaffold before catalog fetching loads it.

    Args:
      palette: Active ThemePalette.
    """
    tmp_tab = QtWidgets.QWidget(self.tabs)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_tab)
    tmp_layout.setSpacing(10)

    tmp_top = QtWidgets.QHBoxLayout()
    tmp_top.setSpacing(6)
    self.catalog_select_all_checkbox = ModernCheckBox(
        "Select all", tmp_tab, palette=palette
    )
    """Checkbox selecting or clearing all visible catalog entries."""
    self.catalog_select_all_checkbox.setToolTip(
        "Select all visible catalog plugins"
    )
    self.catalog_select_all_checkbox.setAccessibleName(
        "Select all visible catalog plugins"
    )
    self.catalog_select_all_checkbox.setEnabled(False)
    self.catalog_select_all_checkbox.clicked.connect(
        self._on_catalog_select_all_clicked
    )
    tmp_top.addWidget(self.catalog_select_all_checkbox)

    self.catalog_search_edit = _configure_line_edit(
        QtWidgets.QLineEdit(tmp_tab)
    )
    """Search box for the curated plugin catalog."""
    self.catalog_search_edit.setPlaceholderText("Search catalog…")
    self.catalog_search_edit.textChanged.connect(self._apply_catalog_filter)
    self.catalog_refresh_button = _make_icon_button(
        tmp_tab,
        _icons.draw_refresh,
        "Refresh catalog",
        palette,
        self._icon_buttons,
    )
    """Icon button refreshing the catalog list."""
    self.catalog_refresh_button.clicked.connect(
        self.catalog_refresh_requested.emit
    )
    self.catalog_update_all_button = _make_icon_button(
        tmp_tab,
        _icons.draw_update_all,
        "Update all",
        palette,
        self._icon_buttons,
        icon_size=18,
    )
    """Icon button updating all installed catalog plugins."""
    self.catalog_update_all_button.setEnabled(False)
    self.catalog_update_all_button.clicked.connect(
        self.catalog_update_all_requested.emit
    )
    self.catalog_install_button = _make_icon_button(
        tmp_tab,
        _icons.draw_download,
        "Install selected",
        palette,
        self._icon_buttons,
        variant="primary",
    )
    """Primary icon button installing ticked catalog entries."""
    self.catalog_install_button.setEnabled(False)
    self.catalog_install_button.clicked.connect(
        lambda _checked=False: self.catalog_install_requested.emit(
            self.selected_catalog_names()
        )
    )
    self.catalog_selection_label = QtWidgets.QLabel("0 selected", tmp_tab)
    """Catalog selection count caption."""
    self.catalog_selection_label.setProperty("role", "muted")
    tmp_top.addWidget(self.catalog_search_edit, 1)
    tmp_top.addWidget(self.catalog_selection_label)
    tmp_top.addWidget(self.catalog_refresh_button)
    tmp_top.addWidget(self.catalog_update_all_button)
    tmp_top.addWidget(self.catalog_install_button)
    tmp_layout.addLayout(tmp_top)

    self._catalog_filter_mode = "all"
    """Active quick-filter mode on Catalog (all, installed, or updates)."""
    tmp_chips_row = QtWidgets.QHBoxLayout()
    tmp_chips_row.setContentsMargins(0, 0, 0, 0)
    tmp_chips_row.setSpacing(6)
    self._catalog_filter_group = QtWidgets.QButtonGroup(tmp_tab)
    """Exclusive button group managing Catalog quick-filter chips."""
    self._catalog_filter_group.setExclusive(True)
    self.catalog_filter_all_button = QtWidgets.QPushButton("All", tmp_tab)
    """Quick filter chip showing all Catalog entries."""
    self.catalog_filter_installed_button = QtWidgets.QPushButton(
        "Installed", tmp_tab
    )
    """Quick filter chip showing only already-installed Catalog entries."""
    self.catalog_filter_updates_button = QtWidgets.QPushButton(
        "Updates", tmp_tab
    )
    """Quick filter chip showing only Catalog entries with updates."""
    for tmp_chip, tmp_mode, tmp_tip in (
        (self.catalog_filter_all_button, "all", "Show all catalog plugins"),
        (
            self.catalog_filter_installed_button,
            "installed",
            "Show installed catalog plugins",
        ),
        (
            self.catalog_filter_updates_button,
            "updates",
            "Show catalog plugins with updates",
        ),
    ):
      tmp_chip.setProperty("role", "filter_chip")
      tmp_chip.setCheckable(True)
      tmp_chip.setToolTip(tmp_tip)
      tmp_chip.setAccessibleName(tmp_tip)
      tmp_chip.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
      tmp_chip.clicked.connect(
          lambda _checked=False, mode=tmp_mode: self._set_catalog_filter_mode(
              mode
          )
      )
      self._catalog_filter_group.addButton(tmp_chip)
      tmp_chips_row.addWidget(tmp_chip)
    self.catalog_filter_all_button.setChecked(True)
    tmp_chips_row.addStretch(1)
    tmp_layout.addLayout(tmp_chips_row)

    self.catalog_progress_frame = QtWidgets.QFrame(tmp_tab)
    """Live progress bar banner displayed while refreshing the catalog."""
    tmp_prog_layout = QtWidgets.QHBoxLayout(self.catalog_progress_frame)
    tmp_prog_layout.setContentsMargins(2, 0, 2, 0)
    tmp_prog_layout.setSpacing(10)
    self.catalog_progress_label = QtWidgets.QLabel(
        "Refreshing catalog", self.catalog_progress_frame
    )
    """Status caption shown alongside catalog_progress_bar."""
    self.catalog_progress_label.setProperty("role", "muted")
    self.catalog_progress_bar = QtWidgets.QProgressBar(
        self.catalog_progress_frame
    )
    """Indeterminate progress bar active during catalog refresh."""
    self.catalog_progress_bar.setObjectName("catalog_refresh_progress")
    self.catalog_progress_bar.setRange(0, 0)
    self.catalog_progress_bar.setTextVisible(False)
    self.catalog_progress_bar.setFixedHeight(6)
    tmp_prog_layout.addWidget(self.catalog_progress_label)
    tmp_prog_layout.addWidget(self.catalog_progress_bar, 1)
    self.catalog_progress_frame.hide()
    tmp_layout.addWidget(self.catalog_progress_frame)

    self.catalog_offline_label = QtWidgets.QLabel("", tmp_tab)
    """Banner shown when displaying the bundled offline catalog copy."""
    self.catalog_offline_label.setProperty("role", "muted")
    self.catalog_offline_label.setWordWrap(True)
    self.catalog_offline_label.hide()
    tmp_layout.addWidget(self.catalog_offline_label)

    self.catalog_list_frame = QtWidgets.QFrame(tmp_tab)
    """Rounded container frame framing the curated catalog list view."""
    self.catalog_list_frame.setObjectName("plugin_list_surface")
    tmp_cat_frame_layout = QtWidgets.QVBoxLayout(self.catalog_list_frame)
    tmp_cat_frame_layout.setContentsMargins(6, 6, 6, 6)
    tmp_cat_frame_layout.setSpacing(0)

    self.catalog_scroll = QtWidgets.QScrollArea(self.catalog_list_frame)
    """Scroll container holding curated CatalogRowWidget cards."""
    self.catalog_scroll.setObjectName("plugin_list_scroll")
    self.catalog_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
    self.catalog_scroll.viewport().setAutoFillBackground(False)
    self.catalog_scroll.setWidgetResizable(True)
    _install_modern_scrollbars(self.catalog_scroll, palette, self._scrollbars)
    self.catalog_scroll.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.catalog_scroll.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self._catalog_container = QtWidgets.QWidget(self.catalog_scroll)
    """Inner container holding curated catalog cards."""
    self._catalog_container.setObjectName("plugin_list_container")
    self._catalog_list_layout = QtWidgets.QVBoxLayout(self._catalog_container)
    """Vertical layout holding CatalogRowWidget cards."""
    self._catalog_list_layout.setContentsMargins(2, 2, 4, 2)
    self._catalog_list_layout.setSpacing(6)
    self._catalog_list_layout.addStretch(1)
    self.catalog_scroll.setWidget(self._catalog_container)
    tmp_cat_frame_layout.addWidget(self.catalog_scroll)
    tmp_layout.addWidget(self.catalog_list_frame, 1)

    self.catalog_placeholder = QtWidgets.QLabel(
        "No catalog entries available.", tmp_tab
    )
    """Fallback label shown when catalog contains zero entries."""
    self.catalog_placeholder.setProperty("role", "muted")
    self.catalog_placeholder.setWordWrap(True)
    self.catalog_placeholder.setAlignment(
        QtCore.Qt.AlignmentFlag.AlignCenter
    )
    self.catalog_placeholder.hide()
    tmp_layout.addWidget(self.catalog_placeholder, 1)
    self.tabs.addTab(tmp_tab, "Catalog")

  def _build_settings_tab(self, palette: _theme.ThemePalette) -> None:
    """Constructs the Settings tab for install location, path, and catalog.

    Args:
      palette: Active ThemePalette.
    """
    tmp_tab = QtWidgets.QWidget(self.tabs)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_tab)
    tmp_layout.setSpacing(12)

    tmp_layout.addWidget(QtWidgets.QLabel("Install location", tmp_tab))
    tmp_loc_row, self.location_edit, self.location_button = _make_location_row(
        tmp_tab, palette, self._icon_buttons
    )
    """Read-only install location field and Change location folder button."""
    self.location_button.clicked.connect(
        lambda _checked=False: self.change_location_requested.emit()
    )
    self.open_location_button = _make_icon_button(
        tmp_tab,
        _icons.draw_external_link,
        "Open install folder",
        palette,
        self._icon_buttons,
    )
    """Icon button opening the active plugin folder in the file manager."""
    self.open_location_button.clicked.connect(
        lambda _checked=False: self.open_location_requested.emit()
    )
    self.reset_location_button = _make_icon_button(
        tmp_tab,
        _icons.draw_refresh,
        "Reset install location",
        palette,
        self._icon_buttons,
    )
    """Icon button restoring the default PyMOL+ install location."""
    self.reset_location_button.setEnabled(False)
    self.reset_location_button.clicked.connect(
        lambda _checked=False: self.reset_location_requested.emit()
    )
    tmp_loc_row.addWidget(self.open_location_button)
    tmp_loc_row.addWidget(self.reset_location_button)
    tmp_layout.addLayout(tmp_loc_row)

    tmp_layout.addWidget(
        QtWidgets.QLabel("Plugin folders (startup path)", tmp_tab)
    )
    tmp_path_row = QtWidgets.QHBoxLayout()
    tmp_path_row.setSpacing(6)
    self.startup_paths_list = QtWidgets.QListWidget(tmp_tab)
    """List of PyMOL startup plugin search directories."""
    self.startup_paths_list.setObjectName("startup_paths_list")
    self.startup_paths_list.setSpacing(2)
    self.startup_paths_list.setIconSize(QtCore.QSize(14, 14))
    self.startup_paths_list.setMouseTracking(True)
    self._startup_path_delegate = _StartupPathItemDelegate(
        self.startup_paths_list, palette=palette
    )
    """Custom delegate drawing solid focus/hover states without dotted lines."""
    self.startup_paths_list.setItemDelegate(self._startup_path_delegate)
    _install_modern_scrollbars(
        self.startup_paths_list, palette, self._scrollbars
    )
    self.startup_paths_list.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.startup_paths_list.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_path_row.addWidget(self.startup_paths_list, 1)

    tmp_path_btns = QtWidgets.QVBoxLayout()
    tmp_path_btns.setSpacing(6)
    self.path_add_button = _make_icon_button(
        tmp_tab,
        _icons.draw_plus,
        "Add plugin folder",
        palette,
        self._icon_buttons,
    )
    """Icon button adding a folder to the startup path."""
    self.path_up_button = _make_icon_button(
        tmp_tab,
        _icons.draw_arrow_up,
        "Move up",
        palette,
        self._icon_buttons,
    )
    """Icon button moving the selected startup path higher."""
    self.path_down_button = _make_icon_button(
        tmp_tab,
        _icons.draw_arrow_down,
        "Move down",
        palette,
        self._icon_buttons,
    )
    """Icon button moving the selected startup path lower."""
    self.path_remove_button = _make_icon_button(
        tmp_tab,
        _icons.draw_trash,
        "Remove plugin folder",
        palette,
        self._icon_buttons,
        variant="danger",
    )
    """Danger icon button removing the selected startup path."""
    self.path_add_button.clicked.connect(self._add_startup_path)
    self.path_up_button.clicked.connect(lambda: self._move_startup_path(-1))
    self.path_down_button.clicked.connect(lambda: self._move_startup_path(1))
    self.path_remove_button.clicked.connect(self._remove_startup_path)
    self.startup_paths_list.currentRowChanged.connect(
        lambda _row: self._update_startup_path_buttons()
    )
    self._update_startup_path_buttons()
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
    tmp_cat_row.setSpacing(6)
    self.catalog_url_edit = _configure_line_edit(QtWidgets.QLineEdit(tmp_tab))
    """Editable URL of the remote catalog JSON."""
    self.catalog_url_edit.editingFinished.connect(self._emit_catalog_url)
    self.reset_catalog_url_button = _make_icon_button(
        tmp_tab,
        _icons.draw_refresh,
        "Reset catalog address",
        palette,
        self._icon_buttons,
    )
    """Icon button resetting catalog URL to default."""
    self.reset_catalog_url_button.clicked.connect(self._reset_catalog_url)
    tmp_cat_row.addWidget(self.catalog_url_edit, 1)
    tmp_cat_row.addWidget(self.reset_catalog_url_button)
    tmp_layout.addLayout(tmp_cat_row)

    self.load_new_checkbox = ToggleSwitch(
        "Load new plugins at start", tmp_tab, palette=palette
    )
    """Modern toggle controlling whether newly installed plugins autoload."""
    self.load_new_checkbox.setToolTip(
        "Automatically enable Load at start when installing new plugins"
    )
    self.load_new_checkbox.setAccessibleName("Load new plugins at start")
    self.load_new_checkbox.toggled.connect(
        lambda checked: self.load_new_at_start_changed.emit(checked)
    )
    tmp_layout.addWidget(self.load_new_checkbox)

    self.network_access_checkbox = ToggleSwitch(
        "Allow online catalog and downloads", tmp_tab, palette=palette
    )
    """Modern toggle controlling online catalog fetches and URL installs."""
    self.network_access_checkbox.setToolTip(
        "Allow fetching the online plugin catalog and installing from URLs"
    )
    self.network_access_checkbox.setAccessibleName(
        "Allow online catalog and downloads"
    )
    self.network_access_checkbox.clicked.connect(
        lambda checked: self.network_access_changed.emit(bool(checked))
    )
    tmp_layout.addWidget(self.network_access_checkbox)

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
    """Forwards dropped plugin file/folder paths to files_dropped.

    Args:
      event: Qt drop event.
    """
    tmp_paths = _extract_dropped_paths(event.mimeData())
    if tmp_paths:
      self.files_dropped.emit(tmp_paths)
      event.acceptProposedAction()
      return
    event.ignore()

  def _update_url_install_button(self) -> None:
    """Enables the URL install button only when url_input has text."""
    tmp_has_text = bool(self.url_input.toPlainText().strip())
    self.install_urls_button.setEnabled(tmp_has_text)

  def _emit_install_urls(self) -> None:
    """Splits non-empty lines from url_input and emits them."""
    tmp_lines = [
        tmp_line.strip()
        for tmp_line in self.url_input.toPlainText().splitlines()
        if tmp_line.strip()
    ]
    if tmp_lines:
      self.install_urls_requested.emit(tmp_lines)

  def _emit_catalog_url(self) -> None:
    """Updates catalog URL tooltip and emits catalog_url_changed."""
    tmp_url = self.catalog_url_edit.text()
    self.catalog_url_edit.setToolTip(tmp_url)
    self.catalog_url_changed.emit(tmp_url)

  def set_installed_entries(
      self, entries: Sequence[service.PluginStatusEntry]
  ) -> None:
    """Rebuilds the Installed plugin row cards from entries.

    Args:
      entries: Ordered PluginStatusEntry sequence.
    """
    tmp_selected = set(self.selected_plugin_names())
    tmp_palette = _theme.palette_for(self._scheme)
    self.row_widgets.clear()
    while self._installed_list_layout.count() > 1:
      tmp_item = self._installed_list_layout.takeAt(0)
      tmp_widget = tmp_item.widget()
      if tmp_widget is not None:
        tmp_widget.deleteLater()

    for tmp_entry in entries:
      tmp_row = PluginRowWidget(
          tmp_entry, self._installed_container, palette=tmp_palette
      )
      if (
          tmp_entry.name in tmp_selected
          and tmp_entry.status != "restart_pending"
      ):
        tmp_row.select_checkbox.setChecked(True)
      tmp_row.selection_changed.connect(self._update_batch_buttons)
      tmp_row.autoload_toggled.connect(self.autoload_toggled.emit)
      tmp_row.autoload_toggled.connect(
          lambda _name, _enabled: self._update_batch_buttons()
      )
      tmp_row.info_clicked.connect(self.info_requested.emit)
      tmp_row.update_clicked.connect(
          lambda plugin_name: self.batch_update_requested.emit([plugin_name])
      )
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
    """Checks rows matching names and unchecks others.

    Args:
      names: Plugin names to select.
    """
    tmp_target = set(names)
    for tmp_name, tmp_row in self.row_widgets.items():
      if tmp_row.select_checkbox.isEnabled():
        tmp_row.select_checkbox.setChecked(tmp_name in tmp_target)
    self._update_batch_buttons()

  def _on_installed_select_all_clicked(self, checked: bool) -> None:
    """Checks or unchecks all currently visible selectable installed rows.

    Args:
      checked: Target checked state from installed_select_all_checkbox.
    """
    for tmp_row in self.row_widgets.values():
      if tmp_row.isHidden() or not tmp_row.select_checkbox.isEnabled():
        continue
      tmp_row.select_checkbox.blockSignals(True)
      tmp_row.select_checkbox.setChecked(bool(checked))
      tmp_row.select_checkbox.blockSignals(False)
    self._update_batch_buttons()

  def _sync_installed_select_all(self) -> None:
    """Synchronizes installed_select_all_checkbox with visible rows."""
    tmp_selectable = [
        tmp_row
        for tmp_row in self.row_widgets.values()
        if not tmp_row.isHidden() and tmp_row.select_checkbox.isEnabled()
    ]
    tmp_has_selectable = bool(tmp_selectable)
    self.installed_select_all_checkbox.setEnabled(tmp_has_selectable)
    tmp_all_checked = tmp_has_selectable and all(
        tmp_row.select_checkbox.isChecked() for tmp_row in tmp_selectable
    )
    self.installed_select_all_checkbox.blockSignals(True)
    self.installed_select_all_checkbox.setChecked(tmp_all_checked)
    self.installed_select_all_checkbox.blockSignals(False)

  def _apply_filter(self, text: str) -> None:
    """Shows only installed plugin rows matching text and updates empty state.

    Args:
      text: Case-insensitive filter string.
    """
    tmp_query = text.strip().lower()
    tmp_visible_count = 0
    for tmp_name, tmp_row in self.row_widgets.items():
      tmp_match = not tmp_query or tmp_query in tmp_name.lower()
      tmp_row.setVisible(tmp_match)
      if tmp_match:
        tmp_visible_count += 1
    if not self.row_widgets:
      self.installed_empty_label.setText(
          "No plugins installed yet. Drop files above or browse the Catalog."
      )
      self.installed_scroll.hide()
      self.installed_empty_label.show()
    elif tmp_visible_count == 0:
      self.installed_empty_label.setText("No matching plugins.")
      self.installed_scroll.hide()
      self.installed_empty_label.show()
    else:
      self.installed_empty_label.hide()
      self.installed_scroll.show()
    self._sync_installed_select_all()

  def selected_updatable_plugin_names(self) -> list[str]:
    """Returns selected installed plugin names that have catalog updates.

    Returns:
      List of selected plugin names with a newer catalog version available.
    """
    return [
        tmp_name
        for tmp_name, tmp_row in self.row_widgets.items()
        if tmp_row.select_checkbox.isChecked()
        and bool(tmp_row.entry.update_available_version)
    ]

  def _on_batch_autoload_clicked(self, checked: bool) -> None:
    """Applies checked Load at start state to all selected plugins.

    Args:
      checked: Target autoload boolean emitted by batch_autoload_switch.
    """
    tmp_names = self.selected_plugin_names()
    if not tmp_names:
      return
    self.batch_autoload_switch.set_mixed(False)
    self.batch_autoload_requested.emit(tmp_names, bool(checked))

  def _update_batch_buttons(self) -> None:
    """Updates selection label and batch action control states cleanly."""
    tmp_selected_rows = [
        tmp_row
        for tmp_row in self.row_widgets.values()
        if tmp_row.select_checkbox.isChecked()
    ]
    tmp_count = len(tmp_selected_rows)
    self.selection_label.setText(f"{tmp_count} selected")
    tmp_any = tmp_count > 0
    self.batch_uninstall_button.setEnabled(tmp_any)
    self.batch_autoload_switch.setEnabled(tmp_any)
    self.batch_autoload_chip.setProperty("disabled_state", not tmp_any)
    tmp_style = self.batch_autoload_chip.style()
    if tmp_style is not None:
      tmp_style.unpolish(self.batch_autoload_chip)
      tmp_style.polish(self.batch_autoload_chip)

    self.batch_autoload_switch.blockSignals(True)
    if not tmp_any:
      self.batch_autoload_switch.set_mixed(False)
      self.batch_autoload_switch.setChecked(False)
      tmp_tip = "Select plugins to change Load at start"
    else:
      tmp_states = {
          tmp_row.autoload_checkbox.isChecked()
          for tmp_row in tmp_selected_rows
      }
      if tmp_states == {True}:
        self.batch_autoload_switch.set_mixed(False)
        self.batch_autoload_switch.setChecked(True)
        tmp_tip = "Turn off Load at start for selected plugins"
      elif tmp_states == {False}:
        self.batch_autoload_switch.set_mixed(False)
        self.batch_autoload_switch.setChecked(False)
        tmp_tip = "Turn on Load at start for selected plugins"
      else:
        self.batch_autoload_switch.set_mixed(True)
        self.batch_autoload_switch.setChecked(False)
        tmp_tip = "Mixed Load at start state (click to turn all on)"
    self.batch_autoload_switch.blockSignals(False)
    self.batch_autoload_switch.setToolTip(tmp_tip)
    self.batch_autoload_chip.setToolTip(tmp_tip)

    self.batch_update_button.setEnabled(
        bool(self.selected_updatable_plugin_names())
    )
    self._sync_installed_select_all()

  def set_catalog_entries(
      self,
      entries: Sequence[catalog.CatalogEntry],
      installed_entries: Sequence[service.PluginStatusEntry] = (),
      is_offline: bool = False,
      running_version: str = "",
  ) -> None:
    """Populates the Catalog tab rows, offline banner, and update buttons.

    Args:
      entries: Curated CatalogEntry sequence.
      installed_entries: Active installed rows for status/update badges.
      is_offline: True when showing the shipped offline catalog copy.
      running_version: Running PyMOL+ version for tested_with warnings.
    """
    tmp_selected = set(self.selected_catalog_names())
    tmp_palette = _theme.palette_for(self._scheme)
    tmp_installed_map = {
        (tmp_row.catalog_name or tmp_row.name): tmp_row
        for tmp_row in installed_entries
        if tmp_row.status != "restart_pending"
    }
    self.catalog_row_widgets.clear()
    while self._catalog_list_layout.count() > 1:
      tmp_item = self._catalog_list_layout.takeAt(0)
      tmp_widget = tmp_item.widget()
      if tmp_widget is not None:
        tmp_widget.deleteLater()

    tmp_has_updates = False
    for tmp_entry in entries:
      tmp_inst = tmp_installed_map.get(tmp_entry.name)
      tmp_inst_ver = tmp_inst.version if tmp_inst is not None else None
      tmp_update_avail = False
      if tmp_inst is not None:
        tmp_update_avail = bool(
            tmp_inst.update_available_version
            or catalog.is_update_available(
                tmp_inst.version, tmp_entry.version
            )
        )
      if tmp_update_avail:
        tmp_has_updates = True
      tmp_older = (
          catalog.is_older_tested_version(
              tmp_entry.tested_with, running_version
          )
          if running_version
          else False
      )
      tmp_row = CatalogRowWidget(
          tmp_entry,
          installed_version=tmp_inst_ver,
          update_available=tmp_update_avail,
          older_tested=tmp_older,
          parent=self._catalog_container,
          palette=tmp_palette,
      )
      if tmp_entry.name in tmp_selected:
        tmp_row.select_checkbox.setChecked(True)
      tmp_row.selection_changed.connect(self._update_catalog_buttons)
      self.catalog_row_widgets[tmp_entry.name] = tmp_row
      tmp_insert_at = max(0, self._catalog_list_layout.count() - 1)
      self._catalog_list_layout.insertWidget(tmp_insert_at, tmp_row)

    if is_offline:
      self.catalog_offline_label.setText(
          "Showing offline catalog copy (may be out of date)."
      )
      self.catalog_offline_label.show()
    else:
      self.catalog_offline_label.clear()
      self.catalog_offline_label.hide()

    self._catalog_has_updates = tmp_has_updates
    self.catalog_list_frame.setVisible(bool(entries))
    self.catalog_scroll.setVisible(bool(entries))
    self.catalog_placeholder.setVisible(not bool(entries))
    self.catalog_update_all_button.setEnabled(
        tmp_has_updates and self.catalog_progress_frame.isHidden()
    )
    self._apply_catalog_filter(self.catalog_search_edit.text())
    self._update_catalog_buttons()

  def _hide_catalog_progress(self) -> None:
    """Hides the catalog refresh status banner and resets its range."""
    self.catalog_progress_frame.hide()
    self.catalog_progress_bar.setRange(0, 0)

  def set_catalog_refreshing(
      self,
      refreshing: bool,
      message: str = "Refreshing catalog",
      linger_ms: int = 0,
  ) -> None:
    """Shows, lingers at 100%, or hides the Catalog refresh progress bar.

    Args:
      refreshing: True while catalog refresh work is in flight.
      message: Status label displayed beside the progress bar.
      linger_ms: Optional milliseconds to keep a completed bar visible.
    """
    self._catalog_progress_hide_timer.stop()
    if refreshing:
      self.catalog_progress_bar.setRange(0, 0)
      self.catalog_progress_label.setText(message)
      self.catalog_progress_frame.show()
      self.catalog_refresh_button.setEnabled(False)
      self.catalog_update_all_button.setEnabled(False)
      return

    self.catalog_refresh_button.setEnabled(True)
    self.catalog_update_all_button.setEnabled(self._catalog_has_updates)
    if linger_ms > 0:
      tmp_done_message = (
          "Catalog refreshed" if message == "Refreshing catalog" else message
      )
      self.catalog_progress_bar.setRange(0, 100)
      self.catalog_progress_bar.setValue(100)
      self.catalog_progress_label.setText(tmp_done_message)
      self.catalog_progress_frame.show()
      self._catalog_progress_hide_timer.start(linger_ms)
      return

    self._hide_catalog_progress()

  def selected_catalog_names(self) -> list[str]:
    """Returns names of currently ticked curated catalog entries.

    Returns:
      List of selected catalog entry names.
    """
    return [
        tmp_name
        for tmp_name, tmp_row in self.catalog_row_widgets.items()
        if tmp_row.select_checkbox.isChecked()
    ]

  def set_selected_catalog(self, names: Sequence[str]) -> None:
    """Checks catalog rows matching names and unchecks others.

    Args:
      names: Catalog entry names to select.
    """
    tmp_target = set(names)
    for tmp_name, tmp_row in self.catalog_row_widgets.items():
      tmp_row.select_checkbox.setChecked(tmp_name in tmp_target)
    self._update_catalog_buttons()

  def _on_catalog_select_all_clicked(self, checked: bool) -> None:
    """Checks or unchecks all currently visible catalog rows.

    Args:
      checked: Target checked state from catalog_select_all_checkbox.
    """
    for tmp_row in self.catalog_row_widgets.values():
      if tmp_row.isHidden() or not tmp_row.select_checkbox.isEnabled():
        continue
      tmp_row.select_checkbox.blockSignals(True)
      tmp_row.select_checkbox.setChecked(bool(checked))
      tmp_row.select_checkbox.blockSignals(False)
    self._update_catalog_buttons()

  def _sync_catalog_select_all(self) -> None:
    """Synchronizes catalog_select_all_checkbox with visible catalog rows."""
    tmp_selectable = [
        tmp_row
        for tmp_row in self.catalog_row_widgets.values()
        if not tmp_row.isHidden() and tmp_row.select_checkbox.isEnabled()
    ]
    tmp_has_selectable = bool(tmp_selectable)
    self.catalog_select_all_checkbox.setEnabled(tmp_has_selectable)
    tmp_all_checked = tmp_has_selectable and all(
        tmp_row.select_checkbox.isChecked() for tmp_row in tmp_selectable
    )
    self.catalog_select_all_checkbox.blockSignals(True)
    self.catalog_select_all_checkbox.setChecked(tmp_all_checked)
    self.catalog_select_all_checkbox.blockSignals(False)

  def _set_catalog_filter_mode(self, mode: str) -> None:
    """Switches the Catalog quick-filter mode and reapplies filtering.

    Args:
      mode: Target mode string (all, installed, or updates).
    """
    self._catalog_filter_mode = mode
    self._apply_catalog_filter(self.catalog_search_edit.text())

  def _apply_catalog_filter(self, text: str) -> None:
    """Filters visible Catalog rows and updates empty or no-match state.

    Args:
      text: Case-insensitive search query string.
    """
    tmp_query = text.strip().lower()
    tmp_mode = self._catalog_filter_mode
    tmp_visible_count = 0
    for tmp_row in self.catalog_row_widgets.values():
      tmp_haystack = (
          f"{tmp_row.entry.name} {tmp_row.entry.title} "
          f"{tmp_row.entry.description}"
      ).lower()
      tmp_text_ok = not tmp_query or tmp_query in tmp_haystack
      if tmp_mode == "installed":
        tmp_mode_ok = tmp_row.is_installed
      elif tmp_mode == "updates":
        tmp_mode_ok = tmp_row.update_available
      else:
        tmp_mode_ok = True
      tmp_match = tmp_text_ok and tmp_mode_ok
      tmp_row.setVisible(tmp_match)
      if tmp_match:
        tmp_visible_count += 1
    if not self.catalog_row_widgets:
      self.catalog_placeholder.setText("No catalog entries available.")
      self.catalog_list_frame.hide()
      self.catalog_scroll.hide()
      self.catalog_placeholder.show()
    elif tmp_visible_count == 0:
      self.catalog_placeholder.setText("No matching catalog plugins.")
      self.catalog_list_frame.hide()
      self.catalog_scroll.hide()
      self.catalog_placeholder.show()
    else:
      self.catalog_placeholder.hide()
      self.catalog_list_frame.show()
      self.catalog_scroll.show()
    self._sync_catalog_select_all()

  def _update_catalog_buttons(self) -> None:
    """Enables Catalog Install selected and updates selection count caption."""
    tmp_count = len(self.selected_catalog_names())
    self.catalog_selection_label.setText(f"{tmp_count} selected")
    self.catalog_install_button.setEnabled(tmp_count > 0)
    self._sync_catalog_select_all()

  def set_settings(
      self,
      install_dir: str,
      startup_paths: Sequence[str],
      catalog_url: str,
      load_new_at_start: bool,
      network_access_allowed: bool | None = None,
      has_custom_install_dir: bool = False,
  ) -> None:
    """Populates Settings tab controls from persistent configuration.

    Args:
      install_dir: Current plugin installation folder path.
      startup_paths: User startup search paths.
      catalog_url: Active catalog JSON URL.
      load_new_at_start: Default autoload flag for newly installed plugins.
      network_access_allowed: Saved network permission, or None if unasked.
      has_custom_install_dir: True when a custom install folder is stored.
    """
    self._default_location_path = install_dir
    self.location_edit.setText(install_dir)
    self.location_edit.setToolTip(install_dir)
    self.location_edit.setCursorPosition(0)
    self.reset_location_button.setEnabled(bool(has_custom_install_dir))
    self.startup_paths_list.clear()
    for tmp_path in startup_paths:
      tmp_item = QtWidgets.QListWidgetItem(tmp_path)
      tmp_item.setToolTip(tmp_path)
      self.startup_paths_list.addItem(tmp_item)
    self._refresh_startup_path_icons(_theme.palette_for(self._scheme))
    self._update_startup_path_buttons()
    self.catalog_url_edit.setText(catalog_url)
    self.catalog_url_edit.setToolTip(catalog_url)
    self.catalog_url_edit.setCursorPosition(0)
    self.load_new_checkbox.blockSignals(True)
    self.load_new_checkbox.setChecked(load_new_at_start)
    self.load_new_checkbox.blockSignals(False)
    self.network_access_checkbox.blockSignals(True)
    self.network_access_checkbox.setChecked(network_access_allowed is True)
    self.network_access_checkbox.blockSignals(False)

  def _emit_startup_paths(self) -> None:
    """Emits the current startup_paths_list items."""
    tmp_paths = [
        self.startup_paths_list.item(tmp_index).text()
        for tmp_index in range(self.startup_paths_list.count())
    ]
    self.startup_paths_changed.emit(tmp_paths)

  def _update_startup_path_buttons(self) -> None:
    """Updates Up, Down, and Remove buttons for the selected startup path."""
    tmp_row = self.startup_paths_list.currentRow()
    tmp_count = self.startup_paths_list.count()
    self.path_up_button.setEnabled(tmp_row > 0)
    self.path_down_button.setEnabled(0 <= tmp_row < tmp_count - 1)
    self.path_remove_button.setEnabled(0 <= tmp_row < tmp_count)

  def _refresh_startup_path_icons(
      self, palette: _theme.ThemePalette
  ) -> None:
    """Repaints folder icons on startup path entries using palette.

    Args:
      palette: Active dark or light ThemePalette.
    """
    tmp_folder_icon = _icons.make_icon(
        _icons.draw_folder, 14, palette.text_secondary
    )
    for tmp_index in range(self.startup_paths_list.count()):
      self.startup_paths_list.item(tmp_index).setIcon(tmp_folder_icon)

  def _add_startup_path(self) -> None:
    """Prompts for an additional startup plugin directory and adds it."""
    tmp_chosen = QtWidgets.QFileDialog.getExistingDirectory(
        self, "Add plugin folder", self.location_edit.text()
    )
    if tmp_chosen:
      tmp_palette = _theme.palette_for(self._scheme)
      tmp_item = QtWidgets.QListWidgetItem(tmp_chosen)
      tmp_item.setToolTip(tmp_chosen)
      tmp_item.setIcon(
          _icons.make_icon(_icons.draw_folder, 14, tmp_palette.text_secondary)
      )
      self.startup_paths_list.addItem(tmp_item)
      self._update_startup_path_buttons()
      self._emit_startup_paths()

  def _move_startup_path(self, delta: int) -> None:
    """Moves the selected startup folder up or down by delta.

    Args:
      delta: -1 to move up, 1 to move down.
    """
    tmp_row = self.startup_paths_list.currentRow()
    tmp_next = tmp_row + delta
    if tmp_row < 0 or not (0 <= tmp_next < self.startup_paths_list.count()):
      return
    tmp_item = self.startup_paths_list.takeItem(tmp_row)
    self.startup_paths_list.insertItem(tmp_next, tmp_item)
    self.startup_paths_list.setCurrentRow(tmp_next)
    self._update_startup_path_buttons()
    self._emit_startup_paths()

  def set_remove_folder_confirm(
      self, callback: Callable[[QtWidgets.QWidget, str], bool]
  ) -> None:
    """Overrides the confirmation callback used before folder removal.

    Args:
      callback: Callable taking (parent, folder_path) and returning bool.
    """
    self._remove_folder_confirm = callback

  def _default_remove_folder_confirm(
      self, parent: QtWidgets.QWidget, folder_path: str
  ) -> bool:
    """Asks the user before removing a startup plugin folder.

    Args:
      parent: Parent dialog widget.
      folder_path: Startup directory path selected for removal.

    Returns:
      True when the user confirms removal.
    """
    tmp_dialog = ConfirmRemoveDialog(
        [folder_path],
        parent=parent,
        scheme=self._scheme,
        title="Remove Plugin Folder",
        heading="Remove plugin folder?",
        message=(
            "Do you really want to remove this folder from the startup "
            "search path? Files on disk will not be deleted."
        ),
        confirm_label="Remove",
    )
    return tmp_dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted

  def _remove_startup_path(self) -> None:
    """Confirms and removes the selected startup folder from the list."""
    tmp_row = self.startup_paths_list.currentRow()
    if tmp_row < 0:
      return
    tmp_item = self.startup_paths_list.item(tmp_row)
    if tmp_item is None:
      return
    if not self._remove_folder_confirm(self, tmp_item.text()):
      return
    self.startup_paths_list.takeItem(tmp_row)
    self._update_startup_path_buttons()
    self._emit_startup_paths()

  def _reset_catalog_url(self) -> None:
    """Resets the catalog URL field to registry.DEFAULT_CATALOG_URL."""
    self.catalog_url_edit.setText(registry.DEFAULT_CATALOG_URL)
    self.catalog_url_edit.setToolTip(registry.DEFAULT_CATALOG_URL)
    self.catalog_url_edit.setCursorPosition(0)
    self.catalog_url_changed.emit(registry.DEFAULT_CATALOG_URL)

  def _setup_shortcuts(self) -> None:
    """Registers dialog keyboard shortcuts for search, refresh, and removal."""
    self.find_shortcut = QtGui.QShortcut(
        QtGui.QKeySequence.StandardKey.Find, self
    )
    """Shortcut focusing the active tab's filter or search input."""
    self.find_shortcut.activated.connect(self._focus_active_search)

    self.refresh_catalog_shortcut = QtGui.QShortcut(
        QtGui.QKeySequence.StandardKey.Refresh, self
    )
    """Platform refresh shortcut reloading the Catalog tab when visible."""
    self.refresh_catalog_shortcut.activated.connect(
        self._trigger_catalog_refresh_shortcut
    )

    self.refresh_catalog_f5_shortcut = QtGui.QShortcut(
        QtGui.QKeySequence(QtCore.Qt.Key.Key_F5), self
    )
    """F5 shortcut reloading the Catalog tab when visible."""
    self.refresh_catalog_f5_shortcut.activated.connect(
        self._trigger_catalog_refresh_shortcut
    )

    self.uninstall_shortcut = QtGui.QShortcut(
        QtGui.QKeySequence(QtCore.Qt.Key.Key_Delete), self
    )
    """Delete shortcut uninstalling ticked Installed plugins safely."""
    self.uninstall_shortcut.activated.connect(self._trigger_uninstall_shortcut)

  def _focus_active_search(self) -> None:
    """Focuses and selects the filter or search field of the current tab."""
    tmp_index = self.tabs.currentIndex()
    if tmp_index == 0:
      self.filter_edit.setFocus()
      self.filter_edit.selectAll()
    elif tmp_index == 1:
      self.catalog_search_edit.setFocus()
      self.catalog_search_edit.selectAll()

  def _trigger_catalog_refresh_shortcut(self) -> None:
    """Emits catalog_refresh_requested if Catalog is active and idle."""
    if (
        self.tabs.currentIndex() == 1
        and self.catalog_refresh_button.isEnabled()
    ):
      self.catalog_refresh_requested.emit()

  def _trigger_uninstall_shortcut(self) -> None:
    """Triggers batch uninstall unless focus sits inside a text editor."""
    if self.tabs.currentIndex() != 0:
      return
    tmp_focused = QtWidgets.QApplication.focusWidget()
    if isinstance(
        tmp_focused,
        (QtWidgets.QLineEdit, QtWidgets.QPlainTextEdit, QtWidgets.QTextEdit),
    ):
      return
    tmp_selected = self.selected_plugin_names()
    if tmp_selected:
      self.batch_uninstall_requested.emit(tmp_selected)

  def set_resolving(
      self, resolving: bool, message: str = "Preparing plugins"
  ) -> None:
    """Shows or hides the source resolution progress indicator banner.

    Args:
      resolving: True while staging and validating batch install sources.
      message: Status label displayed beside resolve_progress_bar.
    """
    if resolving:
      self.resolve_progress_label.setText(message)
      self.resolve_progress_frame.show()
      return
    self.resolve_progress_frame.hide()

  def show_notice(self, message: str) -> None:
    """Displays message in the top inline notice banner.

    Args:
      message: Warning or status summary text.
    """
    self.notice_label.setText(message)
    self.notice_label.setToolTip(message)
    self.notice_banner.show()

  def clear_notice(self) -> None:
    """Hides the inline notice banner."""
    self.notice_label.clear()
    self.notice_label.setToolTip("")
    self.notice_banner.hide()

  def apply_theme(self, scheme: str) -> None:
    """Applies the dark or light PyMOL+ stylesheet and refreshes controls.

    Args:
      scheme: _theme.DARK or _theme.LIGHT.
    """
    self._scheme = scheme
    tmp_palette = _theme.palette_for(scheme)
    self.setStyleSheet(_theme.build_plugin_manager_stylesheet(tmp_palette))
    self._tooltip_popup.apply_palette(tmp_palette)
    _refresh_icon_buttons(self._icon_buttons, tmp_palette)
    for tmp_scrollbar in self._scrollbars:
      tmp_scrollbar.apply_palette(tmp_palette)
    self.installed_select_all_checkbox.apply_palette(tmp_palette)
    self.catalog_select_all_checkbox.apply_palette(tmp_palette)
    self.batch_autoload_switch.apply_palette(tmp_palette)
    self.load_new_checkbox.apply_palette(tmp_palette)
    self.network_access_checkbox.apply_palette(tmp_palette)
    self._startup_path_delegate.apply_palette(tmp_palette)
    self.startup_paths_list.viewport().update()
    self._refresh_startup_path_icons(tmp_palette)
    for tmp_row in self.row_widgets.values():
      tmp_row.apply_palette(tmp_palette)
    for tmp_cat_row in self.catalog_row_widgets.values():
      tmp_cat_row.apply_palette(tmp_palette)



