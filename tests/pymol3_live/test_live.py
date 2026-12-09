# SPDX-License-Identifier: BSD-3-Clause
"""Tests of live mode in PyMOL+'s new GUI."""

import threading
import time
from typing import NoReturn

from pymol3 import _live
from pymol3 import _live_dialogs
from pymol3 import _live_manager
from pymol3 import _theme
from pymol3 import app
from pymol3 import bridge
from tests.pymol3_live import conftest
from tests.pymol3_ui import qt_binding

qt = qt_binding.import_qt()
"""The Qt binding PyMOL found."""


def _start_app(window) -> None:
  """Registers the live feature and runs the app's start and ready.

  Args:
    window: The main window.
  """
  app.register(_live.FEATURE)
  app.start(window)
  app.ready(window)


def _live_actions(window) -> list:
  """Finds live mode's toggle in the Plugin menu.

  Args:
    window: The main window.

  Returns:
    Every action with the toggle's object name.
  """
  return [
      tmp_action
      for tmp_action in window.menudict["PluginQt"].actions()
      if tmp_action.objectName() == _live_manager.LIVE_ACTION_NAME
  ]


def _status(window):
  """Finds live mode's status panel in the status bar.

  Args:
    window: The main window.

  Returns:
    The panel, or None.
  """
  return window.statusBar().findChild(
      qt.QtWidgets.QWidget, _live_manager.STATUS_NAME
  )


def _wait_for(condition, timeout: float = 5.0) -> bool:
  """Runs Qt's events until the condition holds.

  Args:
    condition: Tells whether the wait is over.
    timeout: The longest wait, in seconds.

  Returns:
    Whether the condition held in time.
  """
  tmp_end = time.monotonic() + timeout
  while time.monotonic() < tmp_end:
    qt.QtWidgets.QApplication.processEvents()
    if condition():
      return True
    time.sleep(0.01)
  return False


def _confirm_in_thread(window, client: str) -> list:
  """Asks the bridge's question from another thread, as the bridge does.

  Args:
    window: The main window.
    client: The client's name.

  Returns:
    A list that receives the answer once the question ends.
  """
  tmp_answers = []
  tmp_confirm = conftest.FakeBridge.made[-1].options["confirm"]
  threading.Thread(
      target=lambda: tmp_answers.append(tmp_confirm(client)), daemon=True
  ).start()
  return tmp_answers


def _question_box():
  """Finds the open Allow / Deny question.

  Returns:
    The question, or None.
  """
  for tmp_widget in qt.QtWidgets.QApplication.topLevelWidgets():
    if (
        isinstance(tmp_widget, _live_dialogs.LiveQuestionDialog)
        and tmp_widget.objectName() == _live_manager.QUESTION_NAME
        and tmp_widget.isVisible()
    ):
      return tmp_widget
  return None


def test_menu_entries_added_in_new_style(window):
  """The Plugin menu gets the unchecked live mode toggle.

  Args:
    window: The main window.
  """
  _start_app(window)
  tmp_actions = _live_actions(window)
  assert len(tmp_actions) == 1
  assert tmp_actions[0].text() == "Allow Claude to control PyMOL+"
  assert tmp_actions[0].isCheckable()
  assert not tmp_actions[0].isChecked()
  assert conftest.FakeBridge.made == []


def test_menus_rerun_adds_no_duplicates(window):
  """A new plugin initialization leaves one toggle.

  Args:
    window: The main window.
  """
  _start_app(window)
  app.plugins_initialized(window)
  window.menudict["PluginQt"].clear()
  app.plugins_initialized(window)
  assert len(_live_actions(window)) == 1


def test_toggle_starts_and_stops_bridge_and_is_remembered(window):
  """Switching live mode on starts a live bridge and stores the choice.

  Args:
    window: The main window.
  """
  _start_app(window)
  _live_actions(window)[0].trigger()
  tmp_bridge = conftest.FakeBridge.made[-1]
  assert tmp_bridge.running
  assert tmp_bridge.options["mode"] == "live"
  assert tmp_bridge.options["feedback"] == "queue"
  assert _live_manager.stored_enabled()
  _live_actions(window)[0].trigger()
  assert not tmp_bridge.running
  assert not _live_manager.stored_enabled()


def test_ready_starts_bridge_when_remembered_on(window):
  """A stored choice switches live mode on at the next start.

  Args:
    window: The main window.
  """
  _live_manager.store_enabled(True)
  _start_app(window)
  assert conftest.FakeBridge.made[-1].running
  assert _live_actions(window)[0].isChecked()


def test_classic_style_adds_nothing(window, monkeypatch):
  """The classic GUI gets no live mode.

  Args:
    window: The main window.
    monkeypatch: Sets the classic style.
  """
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, app.CLASSIC)
  _live_manager.store_enabled(True)
  _start_app(window)
  assert _live_actions(window) == []
  assert conftest.FakeBridge.made == []


def test_status_visible_only_while_connected(window):
  """The status bar shows "Claude connected" only while a client is in.

  Args:
    window: The main window.
  """
  _start_app(window)
  _live_actions(window)[0].trigger()
  tmp_bridge = conftest.FakeBridge.made[-1]
  assert _status(window) is None or not _status(window).isVisible()
  tmp_bridge.report_from_thread("connected")
  assert _wait_for(
      lambda: _status(window) is not None and _status(window).isVisible()
  )
  assert "Claude connected" in _status(window).lbl_state.text()
  tmp_bridge.report_from_thread("listening")
  assert _wait_for(lambda: not _status(window).isVisible())


def test_disconnect_button_calls_disconnect(window):
  """The status bar's Disconnect drops the client.

  Args:
    window: The main window.
  """
  _start_app(window)
  _live_actions(window)[0].trigger()
  tmp_bridge = conftest.FakeBridge.made[-1]
  tmp_bridge.report("connected")
  _status(window).btn_disconnect.click()
  assert tmp_bridge.disconnects == 1


def test_confirm_allow(window):
  """Allow in the question lets the client in.

  Args:
    window: The main window.
  """
  _start_app(window)
  _live_actions(window)[0].trigger()
  tmp_answers = _confirm_in_thread(window, "pymol-mcp")
  assert _wait_for(lambda: _question_box() is not None)
  tmp_box = _question_box()
  assert "Claude wants to control PyMOL+" in tmp_box.lbl_heading.text()
  tmp_box.btn_allow.click()
  assert _wait_for(lambda: tmp_answers == [True])


def test_confirm_deny(window):
  """Deny in the question refuses the client.

  Args:
    window: The main window.
  """
  _start_app(window)
  _live_actions(window)[0].trigger()
  tmp_answers = _confirm_in_thread(window, "pymol-mcp")
  assert _wait_for(lambda: _question_box() is not None)
  _question_box().btn_deny.click()
  assert _wait_for(lambda: tmp_answers == [False])


def test_confirm_times_out_returns_none(window, monkeypatch):
  """Without an answer the question closes and gives no answer.

  Args:
    window: The main window.
    monkeypatch: Shortens the time to answer.
  """
  monkeypatch.setattr(bridge, "CONFIRM_TIMEOUT", 0.3)
  _start_app(window)
  _live_actions(window)[0].trigger()
  tmp_answers = _confirm_in_thread(window, "pymol-mcp")
  assert _wait_for(lambda: tmp_answers == [None])
  assert _wait_for(lambda: _question_box() is None)


def test_tick_writes_bridge_lines_to_panel(window):
  """Each tick shows the user's and the requests' lines in the panel.

  Args:
    window: The main window.
  """
  _start_app(window)
  _live_actions(window)[0].trigger()
  tmp_executor = conftest.FakeBridge.made[-1].executor
  tmp_executor.panel = ["user line"]
  tmp_executor.requests = ["PyMOL>color red", " Executive: done"]
  app.tick(window, ())
  tmp_text = window.browser.toPlainText()
  assert tmp_text.index("user line") < tmp_text.index("PyMOL>color red")
  assert "Executive: done" in tmp_text
  app.tick(window, ())
  assert window.browser.toPlainText().count("PyMOL>color red") == 1


def test_tick_adds_commands_to_history(window):
  """Claude's commands join the command history like typed ones.

  Args:
    window: The main window.
  """
  _start_app(window)
  _live_actions(window)[0].trigger()
  tmp_executor = conftest.FakeBridge.made[-1].executor
  tmp_executor.requests = [
      "PyMOL>color red",
      " some output",
      "PyMOL>color red",
      "PyMOL>show sticks",
  ]
  window.history[0] = "half typed"
  app.tick(window, ())
  assert window.history == ["half typed", "show sticks", "color red"]


def test_stop_stops_bridge(window):
  """Stopping live mode, as the app does when it quits, stops the bridge.

  Args:
    window: The main window.
  """
  _start_app(window)
  _live_actions(window)[0].trigger()
  _live_manager.manager_for(window).stop()
  assert not conftest.FakeBridge.made[-1].running


def test_switching_off_denies_open_question(window):
  """Switching live mode off answers an open question with Deny.

  Args:
    window: The main window.
  """
  _start_app(window)
  _live_actions(window)[0].trigger()
  tmp_answers = _confirm_in_thread(window, "pymol-mcp")
  assert _wait_for(lambda: _question_box() is not None)

  _live_actions(window)[0].trigger()

  assert _wait_for(lambda: tmp_answers == [False])
  assert _wait_for(lambda: _question_box() is None)


def _live_dialog(kind):
  """Finds an open live mode dialog of one kind.

  Args:
    kind: The dialog's class.

  Returns:
    The dialog, or None.
  """
  for tmp_widget in qt.QtWidgets.QApplication.topLevelWidgets():
    if isinstance(tmp_widget, kind) and tmp_widget.isVisible():
      return tmp_widget
  return None


def test_scheme_change_restyles_status_and_question(window):
  """A new colour scheme restyles the status panel and an open question.

  Args:
    window: The main window.
  """
  _start_app(window)
  _live_actions(window)[0].trigger()
  tmp_manager = _live_manager.manager_for(window)
  tmp_manager.apply_theme(_theme.DARK)
  conftest.FakeBridge.made[-1].report("connected")
  _confirm_in_thread(window, "pymol-mcp")
  assert _wait_for(lambda: _question_box() is not None)
  tmp_dark = _theme.DARK_PALETTE.surface_panel
  assert tmp_dark in _question_box().styleSheet()

  tmp_manager.apply_theme(_theme.LIGHT)

  tmp_light = _theme.LIGHT_PALETTE.surface_panel
  assert tmp_light in _question_box().styleSheet()
  tmp_accent = _theme.LIGHT_PALETTE.accent_subtle
  assert tmp_accent in _status(window).styleSheet()
  _question_box().btn_deny.click()


def test_failed_start_shows_message(window, monkeypatch):
  """A bridge that cannot open is reported in the modern message dialog.

  Args:
    window: The main window.
    monkeypatch: Makes the fake bridge fail to start.
  """

  def _fail(_bridge) -> NoReturn:
    """Fails as a port already in use does.

    Args:
      _bridge: The fake bridge.

    Raises:
      OSError: Always.
    """
    raise OSError("Address already in use")

  monkeypatch.setattr(conftest.FakeBridge, "start", _fail)
  _start_app(window)
  _live_actions(window)[0].trigger()
  assert _wait_for(
      lambda: _live_dialog(_live_dialogs.LiveMessageDialog) is not None
  )
  tmp_dialog = _live_dialog(_live_dialogs.LiveMessageDialog)
  assert tmp_dialog.lbl_heading.text() == "Live mode could not start."
  assert "Address already in use" in tmp_dialog.lbl_message.text()
  assert not _live_actions(window)[0].isChecked()
  tmp_dialog.btn_close.click()


def _press(widget, key) -> None:
  """Sends one key press to a widget.

  Args:
    widget: The widget.
    key: The Qt key.
  """
  tmp_event = qt.QtGui.QKeyEvent(
      qt.QtCore.QEvent.Type.KeyPress,
      key,
      qt.QtCore.Qt.KeyboardModifier.NoModifier,
  )
  qt.QtWidgets.QApplication.sendEvent(widget, tmp_event)


def test_escape_close_and_enter_deny(window):
  """Escape, closing the window and Enter all refuse the client.

  Args:
    window: The main window.
  """
  _start_app(window)
  _live_actions(window)[0].trigger()
  tmp_ways = (
      lambda tmp_box: _press(tmp_box, qt.QtCore.Qt.Key.Key_Escape),
      lambda tmp_box: tmp_box.close(),
      lambda tmp_box: _press(tmp_box, qt.QtCore.Qt.Key.Key_Return),
  )
  for tmp_way in tmp_ways:
    tmp_answers = _confirm_in_thread(window, "pymol-mcp")
    assert _wait_for(lambda: _question_box() is not None)
    tmp_way(_question_box())
    assert _wait_for(lambda: tmp_answers == [False])
    assert _wait_for(lambda: _question_box() is None)
