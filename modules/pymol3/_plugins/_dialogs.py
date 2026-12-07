# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Secondary modal dialogs for batch confirmation, plugin info, and removal."""

from __future__ import annotations

import pathlib
from collections.abc import Sequence

import pymol.Qt
from pymol3 import _icons
from pymol3 import _theme
from pymol3._plugins import _widgets
from pymol3._plugins import service

QtCore = pymol.Qt.QtCore
"""QtCore module from PyMOL's active Qt binding."""

QtGui = pymol.Qt.QtGui
"""QtGui module from PyMOL's active Qt binding."""

QtWidgets = pymol.Qt.QtWidgets
"""QtWidgets module from PyMOL's active Qt binding."""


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
    """Builds the confirmation and progress dialog for plan.

    Args:
      plan: Prepared InstallPlan from PluginService.plan_install.
      parent: Optional parent widget.
      scheme: Optional initial theme scheme override.
    """
    super().__init__(parent)
    self.setObjectName("pymol3_plugin_batch_dialog")
    self.setWindowTitle("Confirm Plugin Installation")
    self.setMinimumSize(560, 440)
    self.resize(660, 520)

    self._scheme = (
        _theme.detect_color_scheme() if scheme is None else scheme
    )
    """Active theme scheme."""
    self._icon_buttons: list[
        tuple[_widgets._IconToolButton, _icons.IconDrawer, str]
    ] = []
    """Registered icon buttons inside this dialog."""
    self._scrollbars: list[_widgets._ModernScrollBar] = []
    """Registered modern pill scrollbars inside this dialog."""
    self._stack = QtWidgets.QStackedWidget(self)
    """Page switcher between confirmation sheet and progress/summary."""

    tmp_palette = _theme.palette_for(self._scheme)
    self._tooltip_popup = _widgets._ModernToolTip(self, palette=tmp_palette)
    """Translucent rounded floating tooltip popup for BatchConfirmDialog."""
    self._tooltip_filter = _widgets._ModernToolTipFilter(
        self._tooltip_popup, self
    )
    """Event filter routing child tooltips to _tooltip_popup."""

    tmp_root = QtWidgets.QVBoxLayout(self)
    tmp_root.setContentsMargins(14, 14, 14, 14)
    tmp_root.addWidget(self._stack)

    self._build_confirm_page(tmp_palette)
    self._build_progress_page()
    self._tooltip_filter.install_on(self)
    self.set_plan(plan)
    self.apply_theme(self._scheme)

  def _build_confirm_page(self, palette: _theme.ThemePalette) -> None:
    """Constructs the batch confirmation page.

    Args:
      palette: Active ThemePalette.
    """
    tmp_page = QtWidgets.QWidget(self._stack)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_page)
    tmp_layout.setSpacing(10)

    self._items_scroll = QtWidgets.QScrollArea(tmp_page)
    """Scroll area listing every plugin in the batch."""
    self._items_scroll.setWidgetResizable(True)
    _widgets._install_modern_scrollbars(
        self._items_scroll, palette, self._scrollbars
    )
    self._items_scroll.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self._items_scroll.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self._items_container = QtWidgets.QWidget(self._items_scroll)
    """Container inside _items_scroll."""
    self._items_layout = QtWidgets.QVBoxLayout(self._items_container)
    """Layout holding per-item confirmation cards."""
    self._items_layout.setContentsMargins(0, 0, 4, 0)
    self._items_layout.setSpacing(6)
    self._items_scroll.setWidget(self._items_container)
    tmp_layout.addWidget(self._items_scroll, 1)

    tmp_layout.addWidget(QtWidgets.QLabel("Install location", tmp_page))
    tmp_location_row, self.location_edit, self.location_button = (
        _widgets._make_location_row(tmp_page, palette, self._icon_buttons)
    )
    """Read-only install path field and Change location folder icon button."""
    self.location_button.clicked.connect(
        lambda _checked=False: self.change_location_requested.emit()
    )
    tmp_layout.addLayout(tmp_location_row)

    self.shared_note_label = QtWidgets.QLabel("", tmp_page)
    """Warning displayed when installing into a shared PyMOL folder."""
    self.shared_note_label.setObjectName("batch_notice_label")
    self.shared_note_label.setWordWrap(True)
    self.shared_note_label.hide()
    tmp_layout.addWidget(self.shared_note_label)

    tmp_buttons = QtWidgets.QHBoxLayout()
    tmp_buttons.setSpacing(8)
    tmp_buttons.addStretch(1)
    self.cancel_confirm_button = QtWidgets.QPushButton("Cancel", tmp_page)
    """Cancels the batch before copying begins."""
    self.cancel_confirm_button.setCursor(
        QtCore.Qt.CursorShape.PointingHandCursor
    )
    self.cancel_confirm_button.clicked.connect(self.reject)
    self.install_button = QtWidgets.QPushButton("Install", tmp_page)
    """Primary button starting batch installation."""
    self.install_button.setProperty("variant", "primary")
    self.install_button.setToolTip("Install")
    self.install_button.setAccessibleName("Install")
    self.install_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    self.install_button.setDefault(True)
    self.install_button.clicked.connect(self._on_install_clicked)
    tmp_buttons.addWidget(self.cancel_confirm_button)
    tmp_buttons.addWidget(self.install_button)
    tmp_layout.addLayout(tmp_buttons)
    self._stack.addWidget(tmp_page)

  def _build_progress_page(self) -> None:
    """Constructs the live progress and final summary page."""
    tmp_page = QtWidgets.QWidget(self._stack)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_page)
    tmp_layout.setSpacing(10)

    self.progress_bar = QtWidgets.QProgressBar(tmp_page)
    """Overall batch progress bar."""
    self.progress_bar.setObjectName("batch_install_progress")
    self.progress_bar.setTextVisible(False)
    self.progress_bar.setFixedHeight(8)
    tmp_layout.addWidget(self.progress_bar)

    self.progress_list = QtWidgets.QListWidget(tmp_page)
    """Per-plugin progress and outcome log."""
    self.progress_list.setWordWrap(True)
    _widgets._install_modern_scrollbars(
        self.progress_list, _theme.palette_for(self._scheme), self._scrollbars
    )
    self.progress_list.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.progress_list.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_layout.addWidget(self.progress_list, 1)

    self.summary_label = QtWidgets.QLabel("", tmp_page)
    """Final batch result summary."""
    self.summary_label.setWordWrap(True)
    self.summary_label.setTextInteractionFlags(
        QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
    )
    tmp_layout.addWidget(self.summary_label)

    tmp_buttons = QtWidgets.QHBoxLayout()
    tmp_buttons.addStretch(1)
    self.progress_cancel_button = QtWidgets.QPushButton("Cancel", tmp_page)
    """Requests cancellation between plugins, or closes once complete."""
    self.progress_cancel_button.clicked.connect(self._on_progress_button)
    tmp_buttons.addWidget(self.progress_cancel_button)
    tmp_layout.addLayout(tmp_buttons)
    self._progress_done = False
    """Tracks whether the progress page has completed."""
    self._stack.addWidget(tmp_page)

  def _on_install_clicked(self) -> None:
    """Emits confirmation or accepts dialog when no external handler runs."""
    tmp_signal = QtCore.QMetaMethod.fromSignal(self.install_confirmed)
    tmp_connected = self.isSignalConnected(tmp_signal)
    self.install_confirmed.emit()
    if not tmp_connected:
      self.accept()

  def is_install_in_progress(self) -> bool:
    """Returns True while the batch progress page is actively running.

    Returns:
      True when displaying progress before completion.
    """
    return self._stack.currentIndex() == 1 and not self._progress_done

  def reject(self) -> None:
    """Requests cancellation instead of dismissing while an install runs."""
    if self.is_install_in_progress():
      self._on_progress_button()
      return
    super().reject()

  def closeEvent(self, event: QtGui.QCloseEvent) -> None:
    """Ignores window close while an install runs and requests cancellation.

    Args:
      event: Qt close event.
    """
    if self.is_install_in_progress():
      self._on_progress_button()
      event.ignore()
      return
    super().closeEvent(event)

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
      plan: Current InstallPlan.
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
      tmp_version = f" v{tmp_planned.version}" if tmp_planned.version else ""
      tmp_header = QtWidgets.QLabel(f"{tmp_title}{tmp_version}", tmp_card)
      tmp_font = tmp_header.font()
      tmp_font.setBold(True)
      tmp_header.setFont(tmp_font)
      tmp_header.setWordWrap(True)
      tmp_card_layout.addWidget(tmp_header)

      tmp_source_label = QtWidgets.QLabel(
          f"Source: {tmp_planned.source}", tmp_card
      )
      tmp_source_label.setProperty("role", "muted")
      tmp_source_label.setWordWrap(True)
      tmp_source_label.setTextInteractionFlags(
          QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
      )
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
        tmp_error_label.setTextInteractionFlags(
            QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
        )
        tmp_card_layout.addWidget(tmp_error_label)
      else:
        tmp_valid_count += 1
        if tmp_planned.warnings:
          tmp_warning = QtWidgets.QLabel(
              "Warnings: " + "; ".join(tmp_planned.warnings), tmp_card
          )
          tmp_warning.setProperty("role", "muted")
          tmp_warning.setWordWrap(True)
          tmp_card_layout.addWidget(tmp_warning)

      self._items_layout.addWidget(tmp_card)

    self._items_layout.addStretch(1)
    tmp_location_text = str(plan.install_dir)
    self.location_edit.setText(tmp_location_text)
    self.location_edit.setToolTip(tmp_location_text)
    self.location_edit.setCursorPosition(0)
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

  def set_progress_status(self, message: str) -> None:
    """Updates the live status caption on the batch progress page.

    Args:
      message: Status text shown below the progress log.
    """
    self.summary_label.setText(message)

  def append_progress(self, item_result: service.InstallItemResult) -> None:
    """Records one completed plugin item in the progress list.

    Args:
      item_result: Result for one plugin.
    """
    tmp_prefix = "OK" if item_result.ok else "Failed"
    tmp_line = f"[{tmp_prefix}] {item_result.name}: {item_result.message}"
    tmp_entry = QtWidgets.QListWidgetItem(tmp_line)
    tmp_entry.setToolTip(tmp_line)
    self.progress_list.addItem(tmp_entry)
    self.progress_bar.setValue(self.progress_bar.value() + 1)

  def finish_progress(self, result: service.BatchInstallResult) -> None:
    """Displays the final install summary and turns Cancel into Close.

    Args:
      result: Aggregate BatchInstallResult.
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
      scheme: _theme.DARK or _theme.LIGHT.
    """
    self._scheme = scheme
    tmp_palette = _theme.palette_for(scheme)
    self.setStyleSheet(_theme.build_plugin_manager_stylesheet(tmp_palette))
    self._tooltip_popup.apply_palette(tmp_palette)
    _widgets._refresh_icon_buttons(self._icon_buttons, tmp_palette)
    for tmp_scrollbar in self._scrollbars:
      tmp_scrollbar.apply_palette(tmp_palette)


class PluginInfoDialog(QtWidgets.QDialog):
  """Metadata, registered commands, and docstring viewer for one plugin."""

  def __init__(
      self,
      plugin_info: object,
      parent: QtWidgets.QWidget | None = None,
      scheme: str | None = None,
  ) -> None:
    """Populates the metadata table and docstring browser for plugin_info.

    Args:
      plugin_info: pymol.plugins.PluginInfo instance.
      parent: Optional parent widget.
      scheme: Optional theme scheme override.
    """
    super().__init__(parent)
    self.setObjectName("pymol3_plugin_info_dialog")
    self.setWindowTitle(f"Plugin Info: {plugin_info.name}")
    self.setMinimumSize(540, 400)
    self.resize(640, 480)

    tmp_layout = QtWidgets.QVBoxLayout(self)
    tmp_layout.setContentsMargins(14, 14, 14, 14)
    tmp_layout.setSpacing(10)

    tmp_rows: list[tuple[str, str]] = [("Name", str(plugin_info.name))]
    if not getattr(plugin_info, "is_temporary", False):
      tmp_rows.append(("Python Module Name", str(plugin_info.mod_name)))
      tmp_rows.append(("Filename", str(plugin_info.filename)))
    for tmp_key, tmp_value in plugin_info.get_metadata().items():
      tmp_rows.append((str(tmp_key), str(tmp_value)))
    if getattr(plugin_info, "loaded", False) and getattr(
        plugin_info, "commands", None
    ):
      tmp_rows.append(("Commands", ", ".join(plugin_info.commands)))

    tmp_meta_scroll = QtWidgets.QScrollArea(self)
    tmp_meta_scroll.setWidgetResizable(True)
    tmp_meta_scroll.setMaximumHeight(210)
    tmp_meta_scroll.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_meta_scroll.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )

    self.meta_card = QtWidgets.QFrame(tmp_meta_scroll)
    """Styled metadata card displaying non-truncated plugin properties."""
    self.meta_card.setObjectName("plugin_info_meta_card")
    tmp_card_layout = QtWidgets.QVBoxLayout(self.meta_card)
    tmp_card_layout.setContentsMargins(14, 10, 14, 10)
    tmp_card_layout.setSpacing(6)

    for tmp_index, (tmp_label, tmp_value) in enumerate(tmp_rows):
      if tmp_index > 0:
        tmp_divider = QtWidgets.QFrame(self.meta_card)
        tmp_divider.setObjectName("plugin_info_divider")
        tmp_divider.setFixedHeight(1)
        tmp_card_layout.addWidget(tmp_divider)

      tmp_row_widget = QtWidgets.QWidget(self.meta_card)
      tmp_row_layout = QtWidgets.QHBoxLayout(tmp_row_widget)
      tmp_row_layout.setContentsMargins(0, 2, 0, 2)
      tmp_row_layout.setSpacing(12)

      tmp_key_label = QtWidgets.QLabel(tmp_label, tmp_row_widget)
      tmp_key_label.setProperty("role", "meta_key")
      tmp_key_label.setFixedWidth(148)
      tmp_key_label.setAlignment(
          QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop
      )

      tmp_value_label = QtWidgets.QLabel(tmp_value, tmp_row_widget)
      tmp_value_label.setProperty("role", "meta_value")
      tmp_value_label.setWordWrap(True)
      tmp_value_label.setTextInteractionFlags(
          QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
      )
      tmp_value_label.setToolTip(tmp_value)

      tmp_row_layout.addWidget(
          tmp_key_label, 0, QtCore.Qt.AlignmentFlag.AlignTop
      )
      tmp_row_layout.addWidget(tmp_value_label, 1)
      tmp_card_layout.addWidget(tmp_row_widget)

    tmp_meta_scroll.setWidget(self.meta_card)
    tmp_layout.addWidget(tmp_meta_scroll)

    tmp_doc = plugin_info.get_docstring() or "No documentation available."
    tmp_browser = QtWidgets.QTextBrowser(self)
    tmp_browser.setPlainText(tmp_doc)
    tmp_browser.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_browser.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_layout.addWidget(tmp_browser, 1)

    tmp_close = QtWidgets.QPushButton("Close", self)
    tmp_close.clicked.connect(self.accept)
    tmp_layout.addWidget(
        tmp_close, 0, QtCore.Qt.AlignmentFlag.AlignRight
    )

    tmp_scheme = _theme.detect_color_scheme() if scheme is None else scheme
    tmp_palette = _theme.palette_for(tmp_scheme)
    self._scrollbars: list[_widgets._ModernScrollBar] = []
    """Registered modern pill scrollbars inside PluginInfoDialog."""
    _widgets._install_modern_scrollbars(
        tmp_meta_scroll, tmp_palette, self._scrollbars
    )
    _widgets._install_modern_scrollbars(
        tmp_browser, tmp_palette, self._scrollbars
    )
    self._tooltip_popup = _widgets._ModernToolTip(self, palette=tmp_palette)
    """Translucent rounded floating tooltip popup for PluginInfoDialog."""
    self._tooltip_filter = _widgets._ModernToolTipFilter(
        self._tooltip_popup, self
    )
    """Event filter routing child tooltips to _tooltip_popup."""
    self._tooltip_filter.install_on(self)
    self.apply_theme(tmp_scheme)

  def apply_theme(self, scheme: str) -> None:
    """Applies the dark or light PyMOL+ stylesheet and refreshes scrollbars.

    Args:
      scheme: _theme.DARK or _theme.LIGHT.
    """
    tmp_palette = _theme.palette_for(scheme)
    self.setStyleSheet(_theme.build_plugin_manager_stylesheet(tmp_palette))
    self._tooltip_popup.apply_palette(tmp_palette)
    for tmp_scrollbar in self._scrollbars:
      tmp_scrollbar.apply_palette(tmp_palette)


class ConfirmRemoveDialog(QtWidgets.QDialog):
  """Confirmation dialog asking before removing plugins or folders."""

  def __init__(
      self,
      items: Sequence[str],
      parent: QtWidgets.QWidget | None = None,
      scheme: str | None = None,
      title: str | None = None,
      heading: str | None = None,
      message: str | None = None,
      confirm_label: str = "Remove",
  ) -> None:
    """Builds the styled removal confirmation dialog for items.

    Args:
      items: Names or paths queued for removal.
      parent: Optional parent widget.
      scheme: Optional dark or light scheme override.
      title: Optional window title override.
      heading: Optional bold heading override.
      message: Optional body prompt override.
      confirm_label: Label shown on the danger confirm button.
    """
    super().__init__(parent)
    self.setObjectName("pymol3_plugin_remove_dialog")
    tmp_count = len(items)
    tmp_default_title = "Remove Plugin" if tmp_count == 1 else "Remove Plugins"
    tmp_default_heading = (
        "Remove plugin?" if tmp_count == 1 else f"Remove {tmp_count} plugins?"
    )
    tmp_default_message = (
        "Do you really want to remove this plugin? "
        "Its files will be deleted from disk."
        if tmp_count == 1
        else f"Do you really want to remove these {tmp_count} plugins? "
        "Their files will be deleted from disk."
    )
    self.setWindowTitle(tmp_default_title if title is None else title)
    self.setMinimumWidth(420)
    self.resize(460, 260)

    self._scheme = _theme.detect_color_scheme() if scheme is None else scheme
    """Active theme scheme for icon and stylesheet updates."""
    self._tooltip_popup = _widgets._ModernToolTip(
        self, palette=_theme.palette_for(self._scheme)
    )
    """Translucent rounded floating tooltip popup for ConfirmRemoveDialog."""
    self._tooltip_filter = _widgets._ModernToolTipFilter(
        self._tooltip_popup, self
    )
    """Event filter routing child tooltips to _tooltip_popup."""

    tmp_layout = QtWidgets.QVBoxLayout(self)
    tmp_layout.setContentsMargins(16, 16, 16, 16)
    tmp_layout.setSpacing(12)

    tmp_header_row = QtWidgets.QHBoxLayout()
    tmp_header_row.setSpacing(10)
    self._icon_label = QtWidgets.QLabel(self)
    """Trash icon badge highlighting destructive removal."""
    self._icon_label.setFixedSize(24, 24)
    self._icon_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    tmp_header_row.addWidget(
        self._icon_label, 0, QtCore.Qt.AlignmentFlag.AlignTop
    )

    tmp_text_column = QtWidgets.QVBoxLayout()
    tmp_text_column.setSpacing(4)
    self.heading_label = QtWidgets.QLabel(
        tmp_default_heading if heading is None else heading, self
    )
    """Bold confirmation heading."""
    self.heading_label.setProperty("role", "remove_heading")
    self.heading_label.setWordWrap(True)
    tmp_text_column.addWidget(self.heading_label)

    self.message_label = QtWidgets.QLabel(
        tmp_default_message if message is None else message, self
    )
    """Explanatory prompt asking whether to proceed."""
    self.message_label.setProperty("role", "muted")
    self.message_label.setWordWrap(True)
    tmp_text_column.addWidget(self.message_label)
    tmp_header_row.addLayout(tmp_text_column, 1)
    tmp_layout.addLayout(tmp_header_row)

    tmp_scroll = QtWidgets.QScrollArea(self)
    tmp_scroll.setWidgetResizable(True)
    tmp_scroll.setMaximumHeight(160)
    self._scrollbars: list[_widgets._ModernScrollBar] = []
    """Registered modern pill scrollbars inside ConfirmRemoveDialog."""
    _widgets._install_modern_scrollbars(
        tmp_scroll, _theme.palette_for(self._scheme), self._scrollbars
    )
    tmp_scroll.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_scroll.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )

    self.list_card = QtWidgets.QFrame(tmp_scroll)
    """Card listing all items to be removed without truncation."""
    self.list_card.setObjectName("plugin_remove_list_card")
    tmp_list_layout = QtWidgets.QVBoxLayout(self.list_card)
    tmp_list_layout.setContentsMargins(12, 8, 12, 8)
    tmp_list_layout.setSpacing(4)
    for tmp_entry in items:
      tmp_label = QtWidgets.QLabel(str(tmp_entry), self.list_card)
      tmp_label.setWordWrap(True)
      tmp_label.setTextInteractionFlags(
          QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
      )
      tmp_label.setToolTip(str(tmp_entry))
      tmp_list_layout.addWidget(tmp_label)
    tmp_scroll.setWidget(self.list_card)
    tmp_layout.addWidget(tmp_scroll, 1)

    tmp_button_row = QtWidgets.QHBoxLayout()
    tmp_button_row.setSpacing(8)
    tmp_button_row.addStretch(1)
    self.cancel_button = QtWidgets.QPushButton("Cancel", self)
    """Safe default button cancelling removal."""
    self.cancel_button.setDefault(True)
    self.cancel_button.setAutoDefault(True)
    self.cancel_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    self.cancel_button.clicked.connect(self.reject)
    tmp_button_row.addWidget(self.cancel_button)

    self.confirm_button = QtWidgets.QPushButton(confirm_label, self)
    """Danger confirmation button proceeding with removal."""
    self.confirm_button.setProperty("variant", "danger")
    self.confirm_button.setAutoDefault(False)
    self.confirm_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    self.confirm_button.clicked.connect(self.accept)
    tmp_button_row.addWidget(self.confirm_button)
    tmp_layout.addLayout(tmp_button_row)

    self._tooltip_filter.install_on(self)
    self.apply_theme(self._scheme)

  def apply_theme(self, scheme: str) -> None:
    """Applies the dark or light stylesheet and repaints the warning icon.

    Args:
      scheme: _theme.DARK or _theme.LIGHT.
    """
    self._scheme = scheme
    tmp_palette = _theme.palette_for(scheme)
    self.setStyleSheet(_theme.build_plugin_manager_stylesheet(tmp_palette))
    self._tooltip_popup.apply_palette(tmp_palette)
    for tmp_scrollbar in self._scrollbars:
      tmp_scrollbar.apply_palette(tmp_palette)
    tmp_icon = _icons.make_icon(_icons.draw_trash, 20, tmp_palette.danger)
    self._icon_label.setPixmap(tmp_icon.pixmap(QtCore.QSize(20, 20)))
