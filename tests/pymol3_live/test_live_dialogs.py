# SPDX-License-Identifier: BSD-3-Clause
"""Tests of live mode's dialogs and status panel in PyMOL+'s modern style."""

import re

from pymol3 import _live_dialogs
from pymol3 import _live_manager
from pymol3 import _live_status_panel
from pymol3 import _theme
from tests.pymol3_ui import qt_binding

qt = qt_binding.import_qt()
"""The Qt binding PyMOL found."""

_ROOTS = (
    "#pymol3_mcp_question",
    "#pymol3_mcp_install_result",
    "#pymol3_mcp_message",
    "#pymol3_mcp_status",
)
"""The object names live mode's style sheet may style."""


def _wait(milliseconds: int) -> None:
  """Runs Qt's events for a while, timers included.

  Args:
    milliseconds: How long to run them.
  """
  tmp_loop = qt.QtCore.QEventLoop()
  qt.QtCore.QTimer.singleShot(milliseconds, tmp_loop.quit)
  tmp_loop.exec()


def test_live_stylesheet_dark_and_light():
  """Each palette's colours style only live mode's own widgets."""
  for tmp_palette in (_theme.DARK_PALETTE, _theme.LIGHT_PALETTE):
    tmp_sheet = _theme.build_live_mode_stylesheet(tmp_palette)
    assert tmp_palette.surface_panel in tmp_sheet
    assert tmp_palette.accent in tmp_sheet
    for tmp_rule in re.findall(r"([^{}]+)\{", tmp_sheet):
      for tmp_selector in tmp_rule.split(","):
        assert tmp_selector.strip().startswith(_ROOTS), tmp_selector


def test_question_dialog_buttons_and_theme():
  """Deny is the safe default, Allow the primary action, in both themes."""
  tmp_dialog = _live_dialogs.LiveQuestionDialog(
      "pymol-mcp", 60.0, scheme=_theme.DARK
  )
  assert tmp_dialog.objectName() == _live_manager.QUESTION_NAME
  assert tmp_dialog.lbl_heading.text() == "Claude wants to control PyMOL+."
  assert "pymol-mcp" in tmp_dialog.lbl_message.text()
  assert "60 seconds" in tmp_dialog.lbl_message.text()
  assert tmp_dialog.btn_deny.isDefault()
  assert not tmp_dialog.btn_allow.isDefault()
  assert tmp_dialog.btn_allow.property("variant") == "primary"
  assert _theme.DARK_PALETTE.surface_panel in tmp_dialog.styleSheet()
  tmp_dialog.apply_theme(_theme.LIGHT)
  assert _theme.LIGHT_PALETTE.surface_panel in tmp_dialog.styleSheet()
  assert _theme.DARK_PALETTE.surface_panel not in tmp_dialog.styleSheet()
  tmp_dialog.deleteLater()


def test_question_dialog_answers():
  """Allow accepts the question and Deny rejects it."""
  tmp_results = []
  for tmp_name in ("btn_allow", "btn_deny"):
    tmp_dialog = _live_dialogs.LiveQuestionDialog("pymol-mcp", 60.0)
    tmp_dialog.finished.connect(tmp_results.append)
    tmp_dialog.open()
    getattr(tmp_dialog, tmp_name).click()
    tmp_dialog.deleteLater()
  tmp_code = qt.QtWidgets.QDialog.DialogCode
  assert tmp_results == [int(tmp_code.Accepted), int(tmp_code.Rejected)]


def test_install_result_dialog_copy_and_copied():
  """Copy asks for the configuration and says so for a moment."""
  tmp_dialog = _live_dialogs.InstallResultDialog(
      "Linked /home/u/.local/bin/pymol-mcp.", scheme=_theme.LIGHT
  )
  assert tmp_dialog.objectName() == _live_manager.INSTALL_RESULT_NAME
  assert tmp_dialog.lbl_heading.text() == "The pymol-mcp command is installed."
  assert "/home/u/.local/bin/pymol-mcp" in tmp_dialog.lbl_message.text()
  assert tmp_dialog.btn_close.isDefault()
  assert tmp_dialog.btn_close.property("variant") == "primary"
  assert tmp_dialog.btn_copy.text() == _live_manager.COPY_CONFIG_TEXT
  tmp_requests = []
  tmp_dialog.copy_requested.connect(lambda: tmp_requests.append(True))
  tmp_dialog.btn_copy.click()
  assert tmp_requests == [True]
  tmp_dialog.show_copied(milliseconds=50)
  assert tmp_dialog.btn_copy.text() == "Copied"
  _wait(150)
  assert tmp_dialog.btn_copy.text() == _live_manager.COPY_CONFIG_TEXT
  assert _theme.LIGHT_PALETTE.surface_card in tmp_dialog.styleSheet()
  tmp_dialog.deleteLater()


def test_message_dialog_shows_heading_and_message():
  """A failure shows its heading, its reason and a Close button."""
  tmp_dialog = _live_dialogs.LiveMessageDialog(
      "Live mode could not start.", "Address already in use"
  )
  assert tmp_dialog.objectName() == _live_dialogs.MESSAGE_NAME
  assert tmp_dialog.lbl_heading.text() == "Live mode could not start."
  assert tmp_dialog.lbl_message.text() == "Address already in use"
  tmp_dialog.open()
  tmp_dialog.btn_close.click()
  assert not tmp_dialog.isVisible()
  tmp_dialog.deleteLater()


def test_status_panel_theme():
  """The status panel takes its colours from the palette."""
  tmp_panel = _live_status_panel.LiveStatusPanel(scheme=_theme.DARK)
  assert tmp_panel.objectName() == _live_manager.STATUS_NAME
  assert _theme.DARK_PALETTE.accent_text in tmp_panel.styleSheet()
  tmp_panel.apply_theme(_theme.LIGHT)
  assert _theme.LIGHT_PALETTE.accent_subtle in tmp_panel.styleSheet()
  assert tmp_panel.lbl_state.text() == "Claude connected"
  tmp_panel.deleteLater()


def test_dialog_opens_without_focus_ring_and_enter_presses_default():
  """No button shows a focus ring at first, and Enter presses the default."""
  tmp_dialog = _live_dialogs.InstallResultDialog("Linked.")
  tmp_results = []
  tmp_dialog.finished.connect(tmp_results.append)
  tmp_dialog.show()
  tmp_dialog.activateWindow()
  _wait(50)
  assert not tmp_dialog.btn_copy.hasFocus()
  assert not tmp_dialog.btn_close.hasFocus()
  tmp_event = qt.QtGui.QKeyEvent(
      qt.QtCore.QEvent.Type.KeyPress,
      qt.QtCore.Qt.Key.Key_Return,
      qt.QtCore.Qt.KeyboardModifier.NoModifier,
  )
  qt.QtWidgets.QApplication.sendEvent(tmp_dialog, tmp_event)
  assert tmp_results == [int(qt.QtWidgets.QDialog.DialogCode.Accepted)]
  tmp_dialog.deleteLater()


def test_dialog_opens_as_tall_as_its_text_needs():
  """A dialog opens no taller than its wrapped text needs at its width."""
  tmp_dialog = _live_dialogs.LiveQuestionDialog("pymol-mcp", 60.0)
  tmp_dialog.show()
  _wait(20)
  tmp_needed = tmp_dialog.layout().heightForWidth(tmp_dialog.width())
  assert tmp_dialog.height() <= tmp_needed
  tmp_dialog.close()
  tmp_dialog.deleteLater()


def test_enter_on_focused_copy_button_copies():
  """Tab to the copy button and Enter copies instead of closing."""
  tmp_dialog = _live_dialogs.InstallResultDialog("Linked.")
  tmp_requests = []
  tmp_dialog.copy_requested.connect(lambda: tmp_requests.append(True))
  tmp_dialog.show()
  tmp_dialog.activateWindow()
  _wait(50)
  tmp_dialog.btn_copy.setFocus(qt.QtCore.Qt.FocusReason.TabFocusReason)
  tmp_event = qt.QtGui.QKeyEvent(
      qt.QtCore.QEvent.Type.KeyPress,
      qt.QtCore.Qt.Key.Key_Return,
      qt.QtCore.Qt.KeyboardModifier.NoModifier,
  )
  qt.QtWidgets.QApplication.sendEvent(tmp_dialog.btn_copy, tmp_event)
  assert tmp_requests == [True]
  assert tmp_dialog.isVisible()
  tmp_dialog.close()
  tmp_dialog.deleteLater()


def test_spontaneous_show_keeps_size():
  """Restoring a minimised dialog keeps the size the user gave it."""
  tmp_dialog = _live_dialogs.InstallResultDialog("Linked.")
  tmp_dialog.show()
  _wait(20)
  tmp_dialog.resize(tmp_dialog.width(), tmp_dialog.height() + 120)
  tmp_height = tmp_dialog.height()
  tmp_dialog.showEvent(qt.QtGui.QShowEvent())
  assert tmp_dialog.height() == tmp_height
  tmp_dialog.close()
  tmp_dialog.deleteLater()
