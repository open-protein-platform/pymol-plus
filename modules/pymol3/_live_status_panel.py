# SPDX-License-Identifier: BSD-3-Clause
"""The status bar panel that shows while Claude is connected to PyMOL+.

It is an accent badge, a dot and "Claude connected", beside a compact
Disconnect button, in the modern style of PyMOL+'s panels; its colours
come from ``pymol3._theme`` and ``apply_theme`` switches them.
"""

from __future__ import annotations

import pymol.Qt
from pymol3 import _theme
from pymol3._plugins import _widgets

QtCore = pymol.Qt.QtCore
"""QtCore module from PyMOL's active Qt binding."""

QtWidgets = pymol.Qt.QtWidgets
"""QtWidgets module from PyMOL's active Qt binding."""

STATUS_NAME = "pymol3_mcp_status"
"""The panel's object name, which its style sheet uses."""

DOT_SIZE = 6
"""The badge's dot's diameter, in pixels."""


class LiveStatusPanel(QtWidgets.QWidget):
  """Says that Claude is connected and offers to disconnect it."""

  # <editor-fold desc="Class attributes">
  disconnect_requested = QtCore.Signal()
  """The user asked to drop Claude's connection."""
  # </editor-fold>

  def __init__(
      self,
      parent: QtWidgets.QWidget | None = None,
      scheme: str | None = None,
  ) -> None:
    """Creates the badge and the Disconnect button.

    Args:
      parent: The owning widget, if any.
      scheme: The colour scheme; the system's when None.
    """
    super().__init__(parent)
    # <editor-fold desc="Instance attributes">
    self.frame_badge = QtWidgets.QFrame(self)
    """The accent pill around the dot and the label."""

    self.lbl_dot = QtWidgets.QLabel(self.frame_badge)
    """The dot that marks the live connection."""

    self.lbl_state = QtWidgets.QLabel("Claude connected", self.frame_badge)
    """Says that Claude controls PyMOL+ now."""

    self.btn_disconnect = QtWidgets.QPushButton("Disconnect", self)
    """Drops Claude's connection; live mode stays on."""

    tmp_scheme = _theme.detect_color_scheme() if scheme is None else scheme
    self._tooltip_popup = _widgets._ModernToolTip(
        self, palette=_theme.palette_for(tmp_scheme)
    )
    """The rounded tooltip of the Disconnect button."""

    self._tooltip_filter = _widgets._ModernToolTipFilter(
        self._tooltip_popup, self
    )
    """Shows the button's tooltip in the rounded tooltip."""
    # </editor-fold>
    self._initialize_ui()
    self._connect_all_signals()
    self.apply_theme(tmp_scheme)

  # <editor-fold desc="Public methods">
  def apply_theme(self, scheme: str) -> None:
    """Shows the panel in the dark or the light scheme.

    Args:
      scheme: _theme.DARK or _theme.LIGHT.
    """
    tmp_palette = _theme.palette_for(scheme)
    self.setStyleSheet(
        _theme.build_live_status_stylesheet(tmp_palette, STATUS_NAME)
    )
    self._tooltip_popup.apply_palette(tmp_palette)

  # </editor-fold>

  # <editor-fold desc="Private methods">
  def _initialize_ui(self) -> None:
    """Lays out the badge and the button in one row."""
    self.setObjectName(STATUS_NAME)
    self.frame_badge.setObjectName("live_status_badge")
    self.lbl_dot.setObjectName("live_status_dot")
    self.lbl_dot.setFixedSize(DOT_SIZE, DOT_SIZE)
    self.lbl_state.setObjectName("live_status_label")
    tmp_badge_layout = QtWidgets.QHBoxLayout(self.frame_badge)
    tmp_badge_layout.setContentsMargins(8, 2, 10, 2)
    tmp_badge_layout.setSpacing(6)
    tmp_badge_layout.addWidget(self.lbl_dot)
    tmp_badge_layout.addWidget(self.lbl_state)
    self.btn_disconnect.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    self.btn_disconnect.setToolTip(
        "Drop Claude's connection; live mode stays on."
    )
    tmp_layout = QtWidgets.QHBoxLayout(self)
    tmp_layout.setContentsMargins(0, 0, 4, 0)
    tmp_layout.setSpacing(6)
    tmp_layout.addWidget(self.frame_badge)
    tmp_layout.addWidget(self.btn_disconnect)
    self._tooltip_filter.install_on(self)

  def _connect_all_signals(self) -> None:
    """Turns the button's click into the panel's intent."""
    self.btn_disconnect.clicked.connect(self.__slot_request_disconnect)

  # </editor-fold>

  # <editor-fold desc="Slot methods">
  def __slot_request_disconnect(self) -> None:
    """Reports that the user wants Claude disconnected."""
    self.disconnect_requested.emit()

  # </editor-fold>
