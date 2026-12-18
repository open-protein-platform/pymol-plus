# SPDX-License-Identifier: BSD-3-Clause
"""Live mode in PyMOL+'s window: the bridge Claude controls PyMOL+ through.

**Plugin → Allow Claude to control PyMOL+** switches live mode on and off;
the choice is remembered. **Plugin → Install the pymol-mcp command** puts
Claude's MCP server on the user's PATH (``pymol3._mcp_install``) and offers
Claude Desktop's configuration. While it is on, a bridge (``pymol3.bridge``)
runs in the app and is discoverable by Claude's MCP server. Each new
client is asked about once, in a question that gives up after
``bridge.CONFIRM_TIMEOUT`` seconds; the status bar shows "Claude
connected" with a Disconnect button while a client is in. The question,
the install's report, the failures and the status panel are drawn in
PyMOL+'s modern style (``pymol3._live_dialogs``) and follow the system's
dark or light scheme while they are open. On every feedback tick the
output of Claude's requests goes to the output panel, and Claude's
commands into the command history, as typed ones do.

The bridge calls back on its own threads; this module hands those calls to
the GUI thread through queued signals, and only the GUI thread touches a
widget.
"""

from __future__ import annotations

import functools
import importlib
import pathlib
import threading

import pymol.Qt
from pymol import colorprinting
from pymol3 import _bridge_tools
from pymol3 import _live_dialogs
from pymol3 import _live_status_panel
from pymol3 import _mcp_install
from pymol3 import _theme
from pymol3 import app
from pymol3 import bridge

QtCore = pymol.Qt.QtCore
"""QtCore module from PyMOL's active Qt binding."""

QtGui = pymol.Qt.QtGui
"""QtGui module from PyMOL's active Qt binding."""

QtWidgets = pymol.Qt.QtWidgets
"""QtWidgets module from PyMOL's active Qt binding."""

SETTINGS_KEY = "mcp/live"
"""The key that holds whether live mode is on, in the app's settings."""

LIVE_ACTION_TEXT = "Allow Claude to control PyMOL+"
"""The Plugin menu's toggle."""

LIVE_ACTION_NAME = "pymol3_mcp_live_action"
"""The toggle's object name, which finds it again."""

INSTALL_ACTION_TEXT = "Install the pymol-mcp command..."
"""The Plugin menu's entry that installs Claude's MCP server."""

INSTALL_ACTION_NAME = "pymol3_mcp_install_action"
"""The install entry's object name."""

BRIDGE_FACTORY = bridge.BridgeServer
"""Makes the bridge; the tests put a fake one here."""

_ATTRIBUTE = "_pymol3_live_manager"
"""The window attribute that holds the window's manager."""

_HISTORY_LIMIT = 255
"""The command history's length, as PyMOL's command line keeps it."""


def stored_enabled() -> bool:
  """Reads whether live mode was left on.

  Returns:
    The stored choice; False when none is stored.
  """
  tmp_value = app.open_settings().value(SETTINGS_KEY)
  return tmp_value in (True, 1, "true", "1")


def store_enabled(enabled: bool) -> None:
  """Stores whether live mode is on, for the next starts.

  Args:
    enabled: Whether it is on.
  """
  tmp_settings = app.open_settings()
  tmp_settings.setValue(SETTINGS_KEY, bool(enabled))
  tmp_settings.sync()


def manager_for(window: QtWidgets.QMainWindow) -> LiveModeManager | None:
  """Gives the window's live mode manager.

  Args:
    window: PyMOL's main window.

  Returns:
    The manager, or None before ``install``.
  """
  return getattr(window, _ATTRIBUTE, None)


def install(window: QtWidgets.QMainWindow) -> LiveModeManager:
  """Makes the window's manager once and resumes a stored live mode.

  Args:
    window: PyMOL's main window, shown and with its plugins loaded.

  Returns:
    The manager.
  """
  tmp_manager = manager_for(window)
  if tmp_manager is None:
    tmp_manager = LiveModeManager(window)
    setattr(window, _ATTRIBUTE, tmp_manager)
    if stored_enabled():
      tmp_manager.set_enabled(True)
  return tmp_manager


class _Answer:
  """The user's answer to one question, handed between threads."""

  def __init__(self) -> None:
    """Starts unanswered."""
    self.value: bool | None = None
    """True for Allow, False for Deny, None without an answer."""

    self.done = threading.Event()
    """Set once the question has ended, answered or not."""


class LiveModeManager(QtCore.QObject):
  """Runs live mode for one window: bridge, menu, question and status."""

  # <editor-fold desc="Class attributes">
  _state_reported = QtCore.Signal(str)
  """The bridge reported a connection state, from any thread."""

  _question_requested = QtCore.Signal(str, object)
  """The bridge asks about a client, from its thread, with an answer."""
  # </editor-fold>

  def __init__(self, window: QtWidgets.QMainWindow) -> None:
    """Prepares live mode, switched off.

    Args:
      window: PyMOL's main window.
    """
    super().__init__(window)
    # <editor-fold desc="Instance attributes">
    self._window = window
    """PyMOL's main window."""

    self._bridge: bridge.BridgeServer | None = None
    """The running bridge, while live mode is on."""

    self._status_panel: _live_status_panel.LiveStatusPanel | None = None
    """The status bar's panel, once made."""

    self._dialogs: list[_live_dialogs.LiveDialog] = []
    """The open dialogs, kept from deletion and restyled while shown."""

    self._answers_lock = threading.Lock()
    """Protects ``_pending_answers`` across bridge and GUI threads."""

    self._pending_answers: list[_Answer] = []
    """Unresolved confirmation answers cancelled if live mode stops."""

    self._scheme = _theme.detect_color_scheme()
    """The colour scheme the panel and the dialogs are drawn in."""
    # </editor-fold>
    self._connect_all_signals()

  # <editor-fold desc="Public methods">
  def is_enabled(self) -> bool:
    """Tells whether live mode is on.

    Returns:
      Whether a bridge runs.
    """
    return self._bridge is not None

  def set_enabled(self, enabled: bool) -> None:
    """Switches live mode on or off and remembers the choice.

    A bridge that cannot open is reported and leaves live mode off.

    Args:
      enabled: Whether live mode is to be on.
    """
    if enabled and self._bridge is None:
      tmp_bridge = BRIDGE_FACTORY(
          importlib.import_module("pymol.cmd"),
          mode="live",
          confirm=self.confirm,
          on_change=self._report_state,
          feedback="queue",
      )
      try:
        tmp_bridge.start()
      except OSError as exception:
        self._show_message("Live mode could not start.", str(exception))
        enabled = False
      else:
        self._bridge = tmp_bridge
    elif not enabled:
      self.stop()
    store_enabled(enabled)
    self._update_action()

  def add_menu_entries(self) -> None:
    """Adds the live mode toggle and the install entry to the Plugin menu.

    Entries an earlier call added are replaced, so each is there once.
    """
    tmp_menus = getattr(self._window, "menudict", None)
    if not isinstance(tmp_menus, dict):
      return
    tmp_menu = tmp_menus.get("PluginQt") or tmp_menus.get("Plugin")
    if tmp_menu is None:
      return
    for tmp_action in tmp_menu.actions():
      if tmp_action.objectName() in (LIVE_ACTION_NAME, INSTALL_ACTION_NAME):
        tmp_menu.removeAction(tmp_action)
    tmp_action = QtGui.QAction(LIVE_ACTION_TEXT, tmp_menu)
    tmp_action.setObjectName(LIVE_ACTION_NAME)
    tmp_action.setCheckable(True)
    tmp_action.setChecked(self.is_enabled())
    tmp_action.setToolTip(
        "Let Claude's MCP server (pymol-mcp) run commands in this PyMOL+;"
        " each new connection asks first"
    )
    tmp_menu.addAction(tmp_action)
    self._connect_action_signals(tmp_action)
    tmp_install = QtGui.QAction(INSTALL_ACTION_TEXT, tmp_menu)
    tmp_install.setObjectName(INSTALL_ACTION_NAME)
    tmp_install.setToolTip(
        "Put pymol-mcp, Claude's MCP server for PyMOL+, on your PATH"
    )
    tmp_menu.addAction(tmp_install)
    self._connect_install_signals(tmp_install)

  def flush_to_panel(self) -> None:
    """Shows the bridge's lines in the output panel and the history."""
    if self._bridge is None:
      return
    tmp_executor = self._bridge.executor
    tmp_user_lines, tmp_request_lines = tmp_executor.take_lines()
    tmp_lines = tmp_user_lines + tmp_request_lines
    tmp_browser = getattr(self._window, "browser", None)
    if tmp_lines and tmp_browser is not None:
      tmp_browser.appendHtml(colorprinting.text2html("\n".join(tmp_lines)))
      tmp_scrollbar = tmp_browser.verticalScrollBar()
      tmp_scrollbar.setValue(tmp_scrollbar.maximum())
    self._add_to_history(tmp_request_lines)

  def stop(self) -> None:
    """Stops the bridge, if it runs; the stored choice stays.

    Open questions and any queued questions not yet shown are resolved
    with Deny first, so no client gets in after live mode was switched
    off and ``stop`` never blocks waiting for a queued confirmation.
    """
    self.flush_to_panel()
    tmp_bridge, self._bridge = self._bridge, None
    with self._answers_lock:
      tmp_pending = list(self._pending_answers)
    for tmp_answer in tmp_pending:
      if not tmp_answer.done.is_set():
        tmp_answer.value = False
        tmp_answer.done.set()
    for tmp_dialog in list(self._dialogs):
      if isinstance(tmp_dialog, _live_dialogs.LiveQuestionDialog):
        tmp_dialog.reject()
    if tmp_bridge is not None:
      tmp_bridge.stop()
    self._show_connected(False)
    self._update_action()

  def confirm(self, client: str) -> bool | None:
    """Asks the user about a client; called on a bridge thread.

    Args:
      client: The client's name.

    Returns:
      True for Allow, False for Deny, None without an answer in time.
    """
    tmp_answer = _Answer()
    with self._answers_lock:
      if self._bridge is None:
        return False
      self._pending_answers.append(tmp_answer)
    try:
      self._question_requested.emit(client, tmp_answer)
      # The question gives up after the timeout itself; the extra second
      # only covers the hand-over to the GUI thread.
      tmp_answer.done.wait(bridge.CONFIRM_TIMEOUT + 1.0)
      return tmp_answer.value
    finally:
      with self._answers_lock:
        if tmp_answer in self._pending_answers:
          self._pending_answers.remove(tmp_answer)

  def apply_theme(self, scheme: str) -> None:
    """Draws the status panel and the open dialogs in a colour scheme.

    Args:
      scheme: _theme.DARK or _theme.LIGHT.
    """
    self._scheme = scheme
    if self._status_panel is not None:
      self._status_panel.apply_theme(scheme)
    for tmp_dialog in self._dialogs:
      tmp_dialog.apply_theme(scheme)

  # </editor-fold>

  # <editor-fold desc="Private methods">
  def _connect_all_signals(self) -> None:
    """Connects the bridge's hand-overs, the colour scheme and the quit."""
    # <editor-fold desc="Bridge">
    self._state_reported.connect(self.__slot_show_state)
    self._question_requested.connect(self.__slot_ask_user)
    # </editor-fold>
    # <editor-fold desc="Application">
    tmp_application = QtWidgets.QApplication.instance()
    if tmp_application is not None:
      tmp_application.aboutToQuit.connect(self.__slot_stop_live_mode)
    _theme.connect_scheme_changed(self.apply_theme, owner=self)
    # </editor-fold>

  def _connect_action_signals(self, action: QtGui.QAction) -> None:
    """Connects a newly made toggle.

    Args:
      action: The Plugin menu's toggle.
    """
    action.triggered.connect(self.__slot_toggle_live_mode)

  def _connect_install_signals(self, action: QtGui.QAction) -> None:
    """Connects a newly made install entry.

    Args:
      action: The Plugin menu's install entry.
    """
    action.triggered.connect(self.__slot_install_command)

  def _connect_dialog_signals(self, dialog: _live_dialogs.LiveDialog) -> None:
    """Connects a newly made dialog, so it is forgotten once it closes.

    Args:
      dialog: The dialog.
    """
    dialog.finished.connect(functools.partial(self.__slot_forget, dialog))

  def _connect_result_signals(
      self, dialog: _live_dialogs.InstallResultDialog, command: pathlib.Path
  ) -> None:
    """Connects a newly made install result to its copy button.

    Args:
      dialog: The result dialog.
      command: The installed command.
    """
    dialog.copy_requested.connect(
        functools.partial(self.__slot_copy_desktop_config, dialog, command)
    )

  def _connect_panel_signals(
      self, panel: _live_status_panel.LiveStatusPanel
  ) -> None:
    """Connects the newly made status panel.

    Args:
      panel: The status bar's panel.
    """
    panel.disconnect_requested.connect(self.__slot_disconnect_client)

  def _connect_question_signals(
      self, dialog: _live_dialogs.LiveQuestionDialog, answer: _Answer
  ) -> None:
    """Connects a newly made question to its answer.

    Args:
      dialog: The question.
      answer: Receives the user's answer.
    """
    dialog.finished.connect(
        functools.partial(self.__slot_close_question, answer)
    )

  def _report_state(self, state: str) -> None:
    """Hands a state from the bridge's thread to the GUI thread.

    Args:
      state: The bridge's new connection state.
    """
    self._state_reported.emit(state)

  def _update_action(self) -> None:
    """Shows in the toggle whether live mode is on."""
    tmp_menus = getattr(self._window, "menudict", None) or {}
    for tmp_menu in tmp_menus.values():
      for tmp_action in tmp_menu.actions():
        if tmp_action.objectName() == LIVE_ACTION_NAME:
          tmp_action.setChecked(self.is_enabled())

  def _open_dialog(self, dialog: _live_dialogs.LiveDialog) -> None:
    """Keeps a dialog while it is open, deletes it once closed, opens it.

    Args:
      dialog: The dialog, made with the window as its parent.
    """
    dialog.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
    self._dialogs.append(dialog)
    self._connect_dialog_signals(dialog)
    dialog.open()

  def _show_message(self, heading: str, message: str) -> None:
    """Reports a failure in a dialog.

    Args:
      heading: What failed.
      message: Why it failed.
    """
    self._open_dialog(
        _live_dialogs.LiveMessageDialog(
            heading, message, self._window, self._scheme
        )
    )

  def _show_connected(self, connected: bool) -> None:
    """Shows or hides the status bar's panel.

    Args:
      connected: Whether a client is connected.
    """
    if self._status_panel is None:
      if not connected:
        return
      self._status_panel = _live_status_panel.LiveStatusPanel(
          scheme=self._scheme
      )
      self._window.statusBar().addPermanentWidget(self._status_panel)
      self._connect_panel_signals(self._status_panel)
    self._status_panel.setVisible(connected)

  def _add_to_history(self, lines: list[str]) -> None:
    """Adds Claude's echoed commands to the command history.

    Each command goes behind the line being typed, as PyMOL's command
    line adds typed ones, unless it repeats the newest entry.

    Args:
      lines: A request's lines, its echoed commands among them.
    """
    tmp_history = getattr(self._window, "history", None)
    if not isinstance(tmp_history, list) or not tmp_history:
      return
    for tmp_line in lines:
      if not tmp_line.startswith(_bridge_tools.ECHO_PREFIX):
        continue
      tmp_command = tmp_line[len(_bridge_tools.ECHO_PREFIX):]
      if len(tmp_history) > 1 and tmp_history[1] == tmp_command:
        continue
      tmp_history.insert(1, tmp_command)
      del tmp_history[_HISTORY_LIMIT:]

  # </editor-fold>

  # <editor-fold desc="Slot methods">
  # <editor-fold desc="Plugin menu">
  def __slot_toggle_live_mode(self, checked: bool) -> None:
    """Switches live mode as the user checked the toggle.

    Args:
      checked: The toggle's new state.
    """
    self.set_enabled(checked)

  def __slot_install_command(self) -> None:
    """Installs pymol-mcp and shows what was done."""
    try:
      tmp_result = _mcp_install.install()
    except (_mcp_install.InstallError, OSError) as exception:
      self._show_message(
          "The pymol-mcp command could not be installed.", str(exception)
      )
      return
    tmp_dialog = _live_dialogs.InstallResultDialog(
        tmp_result.message, self._window, self._scheme
    )
    self._connect_result_signals(tmp_dialog, tmp_result.command)
    self._open_dialog(tmp_dialog)

  def __slot_copy_desktop_config(
      self,
      dialog: _live_dialogs.InstallResultDialog,
      command: pathlib.Path,
  ) -> None:
    """Copies Claude Desktop's configuration and says so on the button.

    Args:
      dialog: The result dialog.
      command: The installed command.
    """
    QtWidgets.QApplication.clipboard().setText(
        _mcp_install.claude_desktop_config(command)
    )
    dialog.show_copied()

  # </editor-fold>

  # <editor-fold desc="Status panel">
  def __slot_disconnect_client(self) -> None:
    """Drops Claude's connection; live mode stays on."""
    if self._bridge is not None:
      self._bridge.disconnect()

  # </editor-fold>

  # <editor-fold desc="Bridge">
  def __slot_show_state(self, state: str) -> None:
    """Shows the bridge's connection state in the status bar.

    Args:
      state: The bridge's new connection state.
    """
    self._show_connected(state == "connected")

  def __slot_ask_user(self, client: str, answer: _Answer) -> None:
    """Shows the Allow / Deny question for a client.

    Args:
      client: The client's name.
      answer: Receives the user's answer.
    """
    if self._bridge is None or answer.done.is_set():
      if not answer.done.is_set():
        answer.value = False
        answer.done.set()
      return
    tmp_dialog = _live_dialogs.LiveQuestionDialog(
        client, bridge.CONFIRM_TIMEOUT, self._window, self._scheme
    )
    self._connect_question_signals(tmp_dialog, answer)
    QtCore.QTimer.singleShot(
        int(bridge.CONFIRM_TIMEOUT * 1000),
        tmp_dialog,
        functools.partial(self.__slot_give_up_question, tmp_dialog, answer),
    )
    self._open_dialog(tmp_dialog)

  def __slot_close_question(self, answer: _Answer, result: int) -> None:
    """Takes how the question closed as its answer: only Allow accepts.

    Args:
      answer: Receives Allow or Deny, unless the time was already up.
      result: The dialog's result code.
    """
    if answer.done.is_set():
      return
    answer.value = result == int(QtWidgets.QDialog.DialogCode.Accepted)
    answer.done.set()

  def __slot_forget(
      self, dialog: _live_dialogs.LiveDialog, _result: int
  ) -> None:
    """Forgets a closed dialog; it deletes itself.

    Args:
      dialog: The dialog.
      _result: The dialog's result code.
    """
    if dialog in self._dialogs:
      self._dialogs.remove(dialog)

  def __slot_give_up_question(
      self, dialog: _live_dialogs.LiveQuestionDialog, answer: _Answer
  ) -> None:
    """Closes an unanswered question once its time is up.

    Args:
      dialog: The question.
      answer: Left without an answer.
    """
    if answer.done.is_set():
      return
    answer.value = None
    answer.done.set()
    dialog.reject()

  # </editor-fold>

  # <editor-fold desc="Application">
  def __slot_stop_live_mode(self) -> None:
    """Stops the bridge as the app quits."""
    self.stop()

  # </editor-fold>
  # </editor-fold>
