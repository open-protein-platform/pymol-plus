# SPDX-License-Identifier: BSD-3-Clause
"""Live mode's dialogs, in the modern style of PyMOL+'s Plugin Manager.

Each dialog has an icon beside a bold heading and its text below, then
its buttons on the right; its colours come from ``pymol3._theme`` in the
system's dark or light scheme, and ``apply_theme`` switches them while
it is open. ``LiveQuestionDialog`` asks whether a client may control
PyMOL+, ``InstallResultDialog`` reports the installed pymol-mcp command,
and ``LiveMessageDialog`` reports a failure.
"""

from __future__ import annotations

import pymol.Qt
from pymol3 import _icons
from pymol3 import _theme
from pymol3._plugins import _widgets

QtCore = pymol.Qt.QtCore
"""QtCore module from PyMOL's active Qt binding."""

QtGui = pymol.Qt.QtGui
"""QtGui module from PyMOL's active Qt binding."""

QtWidgets = pymol.Qt.QtWidgets
"""QtWidgets module from PyMOL's active Qt binding."""

QUESTION_NAME = "pymol3_mcp_question"
"""The Allow / Deny question's object name."""

INSTALL_RESULT_NAME = "pymol3_mcp_install_result"
"""The object name of the dialog that reports an install."""

MESSAGE_NAME = "pymol3_mcp_message"
"""The object name of the dialog that reports a failure."""

COPY_CONFIG_TEXT = "Copy Claude Desktop configuration"
"""The result dialog's button that copies Claude Desktop's configuration."""

COPIED_TEXT = "Copied"
"""What the copy button says for a moment after copying."""

COPIED_MILLISECONDS = 2000
"""How long the copy button says that it copied, in milliseconds."""

DIALOG_WIDTH = 440
"""The dialogs' narrowest width, in pixels."""

ICON_SIZE = 20
"""The heading icon's size, in pixels."""


class LiveDialog(QtWidgets.QDialog):
  """The frame of live mode's dialogs: icon, heading, text and buttons."""

  def __init__(
      self,
      object_name: str,
      heading: str,
      message: str,
      icon: tuple[_icons.IconDrawer, str],
      parent: QtWidgets.QWidget | None = None,
      scheme: str | None = None,
      in_card: bool = False,
  ) -> None:
    """Creates and lays out the frame; subclasses add their buttons.

    Args:
      object_name: The dialog's object name, which the style sheet uses.
      heading: The bold first line.
      message: The text below the heading.
      icon: The icon's drawer and the palette token that colours it.
      parent: The owning widget, if any.
      scheme: The colour scheme; the system's when None.
      in_card: Whether the text sits in a card, for details to read.
    """
    super().__init__(parent)
    # <editor-fold desc="Instance attributes">
    self._scheme = (
        _theme.detect_color_scheme() if scheme is None else scheme
    )
    """The colour scheme in use."""

    self._icon = icon
    """The heading icon's drawer and the token that colours it."""

    self._fitted = False
    """Whether the first show has fitted the dialog to its text."""

    self.lbl_icon = QtWidgets.QLabel(self)
    """The heading's icon."""

    self.lbl_heading = QtWidgets.QLabel(heading, self)
    """The bold first line."""
    self.lbl_heading.setTextFormat(QtCore.Qt.TextFormat.PlainText)

    self.lbl_message = QtWidgets.QLabel(message, self)
    """The text below the heading."""
    self.lbl_message.setTextFormat(QtCore.Qt.TextFormat.PlainText)

    self.frame_card: QtWidgets.QFrame | None = (
        QtWidgets.QFrame(self) if in_card else None
    )
    """The card holding the text, when it is details to read."""

    self.layout_buttons = QtWidgets.QHBoxLayout()
    """The row of buttons, right-aligned."""

    tmp_palette = _theme.palette_for(self._scheme)
    self._tooltip_popup = _widgets._ModernToolTip(self, palette=tmp_palette)
    """The rounded tooltip of the dialog's buttons."""

    self._tooltip_filter = _widgets._ModernToolTipFilter(
        self._tooltip_popup, self
    )
    """Shows the buttons' tooltips in the rounded tooltip."""
    # </editor-fold>
    self.setObjectName(object_name)
    self.setWindowTitle("PyMOL+")
    self.setMinimumWidth(DIALOG_WIDTH)
    self.setFocusPolicy(QtCore.Qt.FocusPolicy.StrongFocus)
    self._lay_out_frame()
    self._tooltip_filter.install_on(self)
    self.apply_theme(self._scheme)

  # <editor-fold desc="Public methods">
  def apply_theme(self, scheme: str) -> None:
    """Shows the dialog in the dark or the light scheme.

    Args:
      scheme: _theme.DARK or _theme.LIGHT.
    """
    self._scheme = scheme
    tmp_palette = _theme.palette_for(scheme)
    self.setStyleSheet(
        _theme.build_live_dialog_stylesheet(tmp_palette, self.objectName())
    )
    self._tooltip_popup.apply_palette(tmp_palette)
    tmp_drawer, tmp_token = self._icon
    tmp_image = _icons.make_icon(
        tmp_drawer, ICON_SIZE, getattr(tmp_palette, tmp_token)
    )
    self.lbl_icon.setPixmap(
        tmp_image.pixmap(QtCore.QSize(ICON_SIZE, ICON_SIZE))
    )

  def showEvent(self, event: QtGui.QShowEvent) -> None:
    """Fits the dialog to its text, then gives it the focus.

    Qt sizes wrapped text for a narrower width than the dialog's, which
    leaves empty space below it; the dialog takes the height its layout
    needs at its own width instead. Qt would focus the first button and
    draw its focus ring; with the focus on the dialog no ring shows
    until Tab, and Enter still presses the default button. A dialog shown
    again, such as one restored from minimised, keeps its size and
    focus: only the first show fits and focuses.

    Args:
      event: The show event.
    """
    if self._fitted:
      super().showEvent(event)
      return
    self._fitted = True
    tmp_width = max(self.width(), DIALOG_WIDTH)
    tmp_height = self.layout().heightForWidth(tmp_width)
    if tmp_height > 0:
      self.resize(tmp_width, tmp_height)
    super().showEvent(event)
    QtCore.QTimer.singleShot(0, self, self.__slot_focus_dialog)

  # </editor-fold>

  # <editor-fold desc="Private methods">
  def _lay_out_frame(self) -> None:
    """Places the icon beside the heading, the text, then the buttons."""
    tmp_layout = QtWidgets.QVBoxLayout(self)
    tmp_layout.setContentsMargins(16, 16, 16, 16)
    tmp_layout.setSpacing(12)
    tmp_header = QtWidgets.QHBoxLayout()
    tmp_header.setSpacing(10)
    self.lbl_icon.setFixedSize(24, 24)
    self.lbl_icon.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    tmp_header.addWidget(self.lbl_icon, 0, QtCore.Qt.AlignmentFlag.AlignTop)
    tmp_text = QtWidgets.QVBoxLayout()
    tmp_text.setSpacing(4)
    self.lbl_heading.setProperty("role", "heading")
    self.lbl_heading.setWordWrap(True)
    tmp_text.addWidget(self.lbl_heading)
    self.lbl_message.setWordWrap(True)
    self.lbl_message.setTextInteractionFlags(
        QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
    )
    if self.frame_card is None:
      self.lbl_message.setProperty("role", "muted")
      tmp_text.addWidget(self.lbl_message)
    tmp_text.addStretch(1)
    tmp_header.addLayout(tmp_text, 1)
    tmp_layout.addLayout(tmp_header)
    if self.frame_card is not None:
      self.frame_card.setObjectName("live_message_card")
      tmp_card_layout = QtWidgets.QVBoxLayout(self.frame_card)
      tmp_card_layout.setContentsMargins(12, 10, 12, 10)
      tmp_card_layout.addWidget(self.lbl_message)
      tmp_layout.addWidget(self.frame_card)
    tmp_layout.addStretch(1)
    self.layout_buttons.setSpacing(8)
    self.layout_buttons.addStretch(1)
    tmp_layout.addLayout(self.layout_buttons)

  def _add_button(
      self, text: str, variant: str | None = None
  ) -> QtWidgets.QPushButton:
    """Adds a button to the right end of the button row.

    Args:
      text: The button's text.
      variant: "primary" for the accent button; None for a plain one.

    Returns:
      The button.
    """
    tmp_button = QtWidgets.QPushButton(text, self)
    tmp_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    tmp_button.setAutoDefault(False)
    if variant is not None:
      tmp_button.setProperty("variant", variant)
    self.layout_buttons.addWidget(tmp_button)
    self._tooltip_filter.install_on(tmp_button)
    return tmp_button

  # </editor-fold>

  # <editor-fold desc="Slot methods">
  def __slot_focus_dialog(self) -> None:
    """Moves the focus from the first button to the dialog."""
    self.setFocus(QtCore.Qt.FocusReason.OtherFocusReason)

  # </editor-fold>


class LiveQuestionDialog(LiveDialog):
  """Asks whether a client may control PyMOL+: Allow accepts, Deny rejects.

  Deny is the default button, so Enter and Escape both refuse.
  """

  def __init__(
      self,
      client: str,
      timeout: float,
      parent: QtWidgets.QWidget | None = None,
      scheme: str | None = None,
  ) -> None:
    """Creates the question about one client.

    Args:
      client: The client's name.
      timeout: Seconds until the connection is refused without an answer.
      parent: The owning widget, if any.
      scheme: The colour scheme; the system's when None.
    """
    super().__init__(
        QUESTION_NAME,
        "Claude wants to control PyMOL+.",
        f"{client} asks to run commands in this PyMOL+, Python and shell"
        " commands included. Your answer holds until PyMOL+ closes;"
        f" without one the connection is refused after {timeout:g}"
        " seconds.",
        (_icons.draw_warning, "accent_text"),
        parent,
        scheme,
    )
    # <editor-fold desc="Instance attributes">
    self.btn_deny = self._add_button("Deny")
    """Refuses the client; the default button."""

    self.btn_allow = self._add_button("Allow", "primary")
    """Lets the client in until PyMOL+ closes."""
    # </editor-fold>
    self._initialize_buttons()
    self._connect_all_signals()

  # <editor-fold desc="Private methods">
  def _initialize_buttons(self) -> None:
    """Makes Deny the default and explains both buttons."""
    self.btn_deny.setDefault(True)
    self.btn_deny.setAutoDefault(True)
    self.btn_deny.setToolTip("Refuse this connection")
    self.btn_allow.setToolTip(
        "Let Claude run commands in this PyMOL+ until it closes"
    )

  def _connect_all_signals(self) -> None:
    """Turns the buttons into the dialog's answer."""
    self.btn_allow.clicked.connect(self.__slot_allow)
    self.btn_deny.clicked.connect(self.__slot_deny)

  # </editor-fold>

  # <editor-fold desc="Slot methods">
  def __slot_allow(self) -> None:
    """Accepts the question."""
    self.accept()

  def __slot_deny(self) -> None:
    """Rejects the question."""
    self.reject()

  # </editor-fold>


class InstallResultDialog(LiveDialog):
  """Reports the installed pymol-mcp command and offers Desktop's setup."""

  # <editor-fold desc="Class attributes">
  copy_requested = QtCore.Signal()
  """The user asked to copy Claude Desktop's configuration."""
  # </editor-fold>

  def __init__(
      self,
      message: str,
      parent: QtWidgets.QWidget | None = None,
      scheme: str | None = None,
  ) -> None:
    """Creates the report of one install.

    Args:
      message: What the install did and what is left to do.
      parent: The owning widget, if any.
      scheme: The colour scheme; the system's when None.
    """
    super().__init__(
        INSTALL_RESULT_NAME,
        "The pymol-mcp command is installed.",
        message,
        (_icons.draw_download, "accent_text"),
        parent,
        scheme,
        in_card=True,
    )
    # <editor-fold desc="Instance attributes">
    self.btn_copy = self._add_button(COPY_CONFIG_TEXT)
    """Copies Claude Desktop's configuration for the command."""

    self.btn_close = self._add_button("Close", "primary")
    """Closes the report; the default button."""
    # </editor-fold>
    self._initialize_buttons()
    self._connect_all_signals()

  # <editor-fold desc="Public methods">
  def show_copied(self, milliseconds: int = COPIED_MILLISECONDS) -> None:
    """Says on the copy button that the configuration was copied.

    Args:
      milliseconds: How long it says so before its text comes back.
    """
    self.btn_copy.setText(COPIED_TEXT)
    QtCore.QTimer.singleShot(milliseconds, self, self.__slot_restore_copy)

  # </editor-fold>

  # <editor-fold desc="Private methods">
  def _initialize_buttons(self) -> None:
    """Makes Close the default; Enter copies while Copy has the focus."""
    self.btn_close.setDefault(True)
    self.btn_close.setAutoDefault(True)
    self.btn_copy.setAutoDefault(True)
    self.btn_copy.setToolTip(
        "Copy the mcpServers entry for claude_desktop_config.json"
    )

  def _connect_all_signals(self) -> None:
    """Turns the buttons into the dialog's intents."""
    self.btn_copy.clicked.connect(self.__slot_request_copy)
    self.btn_close.clicked.connect(self.__slot_close)

  # </editor-fold>

  # <editor-fold desc="Slot methods">
  def __slot_request_copy(self) -> None:
    """Reports that the user wants the configuration copied."""
    self.copy_requested.emit()

  def __slot_restore_copy(self) -> None:
    """Gives the copy button its text back."""
    self.btn_copy.setText(COPY_CONFIG_TEXT)

  def __slot_close(self) -> None:
    """Closes the report."""
    self.accept()

  # </editor-fold>


class LiveMessageDialog(LiveDialog):
  """Reports a failure of live mode or of the install."""

  def __init__(
      self,
      heading: str,
      message: str,
      parent: QtWidgets.QWidget | None = None,
      scheme: str | None = None,
  ) -> None:
    """Creates the report of one failure.

    Args:
      heading: What failed.
      message: Why it failed.
      parent: The owning widget, if any.
      scheme: The colour scheme; the system's when None.
    """
    super().__init__(
        MESSAGE_NAME,
        heading,
        message,
        (_icons.draw_warning, "danger"),
        parent,
        scheme,
    )
    # <editor-fold desc="Instance attributes">
    self.btn_close = self._add_button("Close", "primary")
    """Closes the report; the default button."""
    # </editor-fold>
    self.btn_close.setDefault(True)
    self.btn_close.setAutoDefault(True)
    self._connect_all_signals()

  # <editor-fold desc="Private methods">
  def _connect_all_signals(self) -> None:
    """Closes the report with its button."""
    self.btn_close.clicked.connect(self.__slot_close)

  # </editor-fold>

  # <editor-fold desc="Slot methods">
  def __slot_close(self) -> None:
    """Closes the report."""
    self.accept()

  # </editor-fold>
