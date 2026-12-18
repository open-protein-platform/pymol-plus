# SPDX-License-Identifier: BSD-3-Clause
"""Fixtures: a fresh switch and store, PyMOL's window parts, a fake bridge.

The stored choices go to an INI file in the test's temporary folder, and
the bridge is replaced by a fake one, so no test opens a socket or reads
the app's real settings. Qt runs on its ``offscreen`` platform.
"""

import os
import threading
import time

import pytest

from pymol3 import _live_manager
from pymol3 import app
from tests.pymol3_ui import qt_binding

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_APPLICATION = []
"""The QApplication the fixtures made, kept alive for the whole session."""


def wait_for(condition, timeout: float = 5.0) -> bool:
  """Runs Qt's events until the condition holds.

  Args:
    condition: Tells whether the wait is over.
    timeout: The longest wait, in seconds.

  Returns:
    Whether the condition held in time.
  """
  tmp_qt = qt_binding.import_qt()
  tmp_end = time.monotonic() + timeout
  while time.monotonic() < tmp_end:
    tmp_qt.QtWidgets.QApplication.processEvents()
    if condition():
      return True
    time.sleep(0.01)
  return False


def run_events(milliseconds: int) -> None:
  """Runs Qt's events for a while, timers included.

  Args:
    milliseconds: How long to run them.
  """
  tmp_qt = qt_binding.import_qt()
  tmp_loop = tmp_qt.QtCore.QEventLoop()
  tmp_qt.QtCore.QTimer.singleShot(milliseconds, tmp_loop.quit)
  tmp_loop.exec()


def press_key(widget, key) -> None:
  """Sends one key press event to ``widget``.

  Args:
    widget: Target Qt widget.
    key: Qt key enum value.
  """
  tmp_qt = qt_binding.import_qt()
  tmp_event = tmp_qt.QtGui.QKeyEvent(
      tmp_qt.QtCore.QEvent.Type.KeyPress,
      key,
      tmp_qt.QtCore.Qt.KeyboardModifier.NoModifier,
  )
  tmp_qt.QtWidgets.QApplication.sendEvent(widget, tmp_event)


def open_dialog(kind):
  """Finds an open live mode dialog of one kind.

  Args:
    kind: The dialog's class.

  Returns:
    The dialog, or None.
  """
  tmp_qt = qt_binding.import_qt()
  for tmp_widget in tmp_qt.QtWidgets.QApplication.topLevelWidgets():
    if isinstance(tmp_widget, kind) and tmp_widget.isVisible():
      return tmp_widget
  return None


class FakeExecutor:
  """Hands out scripted lines as the bridge's executor does."""

  def __init__(self) -> None:
    """Starts with no lines."""
    self.panel = []
    """The lines that belong to the user."""

    self.requests = []
    """The requests' own lines."""

  def take_lines(self) -> tuple:
    """Takes the user's lines and the requests' lines.

    Returns:
      Both lists.
    """
    tmp_lines = (self.panel, self.requests)
    self.panel, self.requests = [], []
    return tmp_lines


class FakeBridge:
  """Stands in for ``bridge.BridgeServer``; records what it is asked."""

  made = []
  """Every fake bridge made in the test, oldest first."""

  def __init__(
      self, cmd_module, *, mode, confirm, on_change=None, feedback
  ) -> None:
    """Keeps the arguments live mode passes, as ``BridgeServer`` takes them.

    Args:
      cmd_module: PyMOL's cmd module.
      mode: The bridge's mode.
      confirm: Asks the user about a client.
      on_change: Hears state changes.
      feedback: How PyMOL hands out its output.
    """
    self.cmd = cmd_module
    """PyMOL's cmd module."""

    self.options = {
        "mode": mode,
        "confirm": confirm,
        "on_change": on_change,
        "feedback": feedback,
    }
    """The keyword arguments given."""

    self.executor = FakeExecutor()
    """The fake executor."""

    self.running = False
    """Whether it is started and not stopped."""

    self.disconnects = 0
    """How often Disconnect was asked for."""

    FakeBridge.made.append(self)

  def start(self) -> dict:
    """Starts, reporting the listening state.

    Returns:
      Instance information.
    """
    self.running = True
    self.report("listening")
    return {"pid": os.getpid(), "port": 1, "mode": "live"}

  def stop(self) -> None:
    """Stops, reporting the stopped state."""
    self.running = False
    self.report("stopped")

  def disconnect(self) -> None:
    """Counts a Disconnect."""
    self.disconnects += 1

  def report(self, state: str) -> None:
    """Reports a state change as the bridge's threads do.

    Args:
      state: The new state.
    """
    tmp_on_change = self.options.get("on_change")
    if tmp_on_change is not None:
      tmp_on_change(state)

  def report_from_thread(self, state: str) -> None:
    """Reports a state change from another thread, as the real bridge does.

    Args:
      state: The new state.
    """
    tmp_thread = threading.Thread(target=self.report, args=(state,))
    tmp_thread.start()
    tmp_thread.join()


@pytest.fixture(autouse=True)
def fresh_live(monkeypatch, tmp_path):
  """Gives the test a fresh switch, store and the fake bridge, new style.

  Args:
    monkeypatch: Replaces the switch's state, store and the bridge.
    tmp_path: The test's temporary folder, which holds the store.
  """
  tmp_qt = qt_binding.import_qt()
  if tmp_qt.QtWidgets.QApplication.instance() is None:
    _APPLICATION.append(tmp_qt.QtWidgets.QApplication(["pymol3-tests"]))
  tmp_path_to_store = str(tmp_path / "settings.ini")
  monkeypatch.setattr(app, "_state", app._State())
  monkeypatch.setattr(app, "FEATURE_MODULES", ())
  monkeypatch.setattr(
      app,
      "_open_settings",
      lambda: tmp_qt.QtCore.QSettings(
          tmp_path_to_store, tmp_qt.QtCore.QSettings.Format.IniFormat
      ),
  )
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, app.NEW)
  monkeypatch.setattr(_live_manager, "BRIDGE_FACTORY", FakeBridge)
  FakeBridge.made = []


@pytest.fixture
def window():
  """A main window with the parts of PyMOL's that live mode uses.

  Yields:
    The window, with ``menudict`` (Plugin and Display menus), ``browser``
    and ``history``; it is closed and deleted after the test.
  """
  tmp_qt = qt_binding.import_qt()
  tmp_window = tmp_qt.QtWidgets.QMainWindow()
  tmp_window.browser = tmp_qt.QtWidgets.QPlainTextEdit()
  tmp_window.setCentralWidget(tmp_window.browser)
  tmp_window.history = [""]
  tmp_bar = tmp_window.menuBar()
  tmp_window.menudict = {
      "": tmp_bar,
      "Display": tmp_bar.addMenu("Display"),
      "PluginQt": tmp_bar.addMenu("Plugin"),
  }
  tmp_window.show()
  yield tmp_window
  tmp_manager = _live_manager.manager_for(tmp_window)
  if tmp_manager is not None:
    tmp_manager.stop()
  tmp_window.close()
  tmp_window.deleteLater()
