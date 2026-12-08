# SPDX-License-Identifier: BSD-3-Clause
"""The status bar panel that shows while Claude is connected to PyMOL+."""

from __future__ import annotations

import pymol.Qt

QtCore = pymol.Qt.QtCore
"""QtCore module from PyMOL's active Qt binding."""

QtWidgets = pymol.Qt.QtWidgets
"""QtWidgets module from PyMOL's active Qt binding."""


class LiveStatusPanel(QtWidgets.QWidget):
  """Says that Claude is connected and offers to disconnect it."""

  # <editor-fold desc="Class attributes">
  disconnect_requested = QtCore.Signal()
  """The user asked to drop Claude's connection."""
  # </editor-fold>

  def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
    """Creates the label and the Disconnect button.

    Args:
      parent: The owning widget, if any.
    """
    super().__init__(parent)
    # <editor-fold desc="Instance attributes">
    self.lbl_state = QtWidgets.QLabel("Claude connected", self)
    """Says that Claude controls PyMOL+ now."""

    self.btn_disconnect = QtWidgets.QPushButton("Disconnect", self)
    """Drops Claude's connection; live mode stays on."""
    # </editor-fold>
    self._initialize_ui()
    self._connect_all_signals()

  # <editor-fold desc="Private methods">
  def _initialize_ui(self) -> None:
    """Lays out the label and the button in one row."""
    self.btn_disconnect.setToolTip(
        "Drop Claude's connection; live mode stays on."
    )
    tmp_layout = QtWidgets.QHBoxLayout(self)
    tmp_layout.setContentsMargins(0, 0, 0, 0)
    tmp_layout.addWidget(self.lbl_state)
    tmp_layout.addWidget(self.btn_disconnect)

  def _connect_all_signals(self) -> None:
    """Turns the button's click into the panel's intent."""
    self.btn_disconnect.clicked.connect(self.__slot_request_disconnect)

  # </editor-fold>

  # <editor-fold desc="Slot methods">
  def __slot_request_disconnect(self) -> None:
    """Reports that the user wants Claude disconnected."""
    self.disconnect_requested.emit()

  # </editor-fold>
