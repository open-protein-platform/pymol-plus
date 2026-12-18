# SPDX-License-Identifier: BSD-3-Clause
"""The bridge through which Claude's MCP server works in a PyMOL.

A ``BridgeServer`` listens on the loopback address only, on a free port,
and lets in one client at a time: a client must first send the bridge's
random token (see ``pymol3._bridge_protocol``), and in the app the user
must allow it once. Each request then runs on a worker thread under
PyMOL's API lock (see ``pymol3._bridge_exec``) and calls one of the tools
of ``pymol3._bridge_tools``.

In the app, live mode starts a bridge and writes its discovery file, so
the MCP server finds it; a headless child started by the MCP server runs
one too and reports it to its parent instead. The module uses only the
standard library and loads no Qt binding.
"""

from __future__ import annotations

import contextlib
import logging
import math
import os
import select
import socket
import threading
import time
from collections.abc import Callable
from collections.abc import Mapping
from typing import Literal

from pymol3 import _bridge_discovery
from pymol3 import _bridge_exec
from pymol3 import _bridge_protocol
from pymol3 import _bridge_tools

_LOGGER = logging.getLogger(__name__)
"""This module's log; ``pymol-mcp --debug`` shows it."""

Mode = Literal["live", "headless"]
"""Whether the bridge runs in the app on screen or in a headless child."""

ConnectionState = Literal["listening", "connected", "stopped"]
"""What the bridge is doing, as the app's status bar shows it."""

CONFIRM_TIMEOUT = 60.0
"""Seconds the user has to allow a new connection before it is refused."""

HELLO_TIMEOUT = 10.0
"""Seconds a new connection has to send its hello."""

BUSY_MESSAGE = "Another Claude session is already connected to this PyMOL+."
"""The refusal a second client gets."""

Confirm = Callable[[str], "bool | None"]
"""Asks the user about a client by name: True, False, or None without an
answer within ``CONFIRM_TIMEOUT``."""

OnChange = Callable[[ConnectionState], None]
"""Hears every change of the connection state, on a bridge thread."""


class BridgeServer:
  """A bridge on one PyMOL, for one client at a time.

  Attributes:
    mode: Whether it runs in the app or in a headless child.
    executor: Runs the requests in PyMOL.
  """

  def __init__(
      self,
      cmd_module: object,
      *,
      mode: Mode,
      confirm: Confirm | None,
      on_change: OnChange | None = None,
      feedback: _bridge_exec.FeedbackMode,
  ) -> None:
    """Prepares the bridge; ``start`` opens it.

    Args:
      cmd_module: PyMOL's ``cmd`` module.
      mode: ``"live"`` writes a discovery file; ``"headless"`` does not.
      confirm: Asks the user about each new client, or None to let in
        every client with the token.
      on_change: Hears every change of the connection state, or None.
      feedback: How this PyMOL hands out its output.
    """
    self._cmd = cmd_module
    """The PyMOL the requests run in."""

    self.mode = mode
    self.executor = _bridge_exec.Executor(cmd_module, feedback)

    self._confirm = confirm
    """Asks the user about new clients, or None."""

    self._on_change = on_change
    """Hears connection changes, or None."""

    self._token = _bridge_discovery.new_token()
    """The secret a client must send."""

    self._listener: socket.socket | None = None
    """The listening socket, while started."""

    self._wake: tuple[socket.socket, socket.socket] | None = None
    """A connected socket pair; a byte on its second socket wakes the
    accept loop when the bridge stops, since closing a listening socket
    does not wake a thread waiting on it on every system."""

    self._info: dict[str, object] = {}
    """The instance information, once started."""

    self._lock = threading.Lock()
    """Guards the client slot and the state."""

    self._changed = threading.Condition(self._lock)
    """Signals every state change, for ``wait_until``."""

    self._client: socket.socket | None = None
    """The client's socket, or None while the slot is free."""

    self._slot_taken = False
    """Whether a client holds or is being let into the slot."""

    self._state: ConnectionState = "stopped"
    """The current connection state."""

    self._allowed: set[str] = set()
    """The clients the user allowed in this run."""

    self._threads: list[threading.Thread] = []
    """The bridge's threads, joined when it stops."""

  @property
  def address(self) -> tuple[str, int]:
    """The address the bridge listens on, while started."""
    if self._listener is None:
      raise RuntimeError("the bridge is not started")
    return self._listener.getsockname()[:2]

  @property
  def state(self) -> ConnectionState:
    """The current connection state."""
    with self._lock:
      return self._state

  def start(self) -> dict[str, object]:
    """Opens the bridge on the loopback address and a free port.

    Returns:
      The instance information a client needs: process id, port, token,
      start time, protocol, mode and PyMOL version.

    Raises:
      OSError: The socket or the discovery file cannot be made.
    """
    tmp_listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    tmp_listener.bind(("127.0.0.1", 0))
    tmp_listener.listen(4)
    tmp_listener.setblocking(False)
    self._wake = socket.socketpair()
    self._listener = tmp_listener
    self._info = {
        "pid": os.getpid(),
        "port": tmp_listener.getsockname()[1],
        "token": self._token,
        "started": time.time(),
        "protocol": _bridge_protocol.PROTOCOL_VERSION,
        "mode": self.mode,
        "version": self._pymol_version(),
    }
    try:
      if self.mode == "live":
        _bridge_discovery.write_instance(self._info)
      self._spawn(self._accept_loop, "pymol3-bridge-accept")
    except Exception:
      self._listener = None
      tmp_wake, self._wake = self._wake, None
      with contextlib.suppress(OSError):
        tmp_listener.close()
      if tmp_wake is not None:
        for tmp_socket in tmp_wake:
          with contextlib.suppress(OSError):
            tmp_socket.close()
      raise
    self._set_state("listening")
    return dict(self._info)

  def stop(self) -> None:
    """Closes the bridge: the client, the listener and the discovery file.

    A request still running in PyMOL is left to end on its own.
    """
    tmp_listener, self._listener = self._listener, None
    if tmp_listener is None:
      return
    if self.mode == "live":
      _bridge_discovery.remove_instance(os.getpid())
    tmp_wake, self._wake = self._wake, None
    with contextlib.suppress(OSError):
      tmp_wake[1].send(b"\0")
    with contextlib.suppress(OSError):
      tmp_listener.close()
    self.disconnect()
    for tmp_thread in self._threads:
      if tmp_thread is not threading.current_thread():
        tmp_thread.join(5.0)
    self._threads.clear()
    for tmp_socket in tmp_wake:
      tmp_socket.close()
    self._set_state("stopped")

  def disconnect(self) -> None:
    """Drops the current client, if there is one; the bridge stays open."""
    with self._lock:
      tmp_client = self._client
    if tmp_client is not None:
      with contextlib.suppress(OSError):
        tmp_client.shutdown(socket.SHUT_RDWR)

  def wait_until(self, state: ConnectionState, timeout: float) -> bool:
    """Waits until the connection state is ``state``.

    Args:
      state: The state to wait for.
      timeout: The longest wait, in seconds.

    Returns:
      Whether the state was reached.
    """
    with self._changed:
      return self._changed.wait_for(
          lambda: self._state == state, timeout=timeout
      )

  def _pymol_version(self) -> str:
    """Reads PyMOL's version for the instance information.

    Returns:
      The version, or ``"unknown"``.
    """
    try:
      return str(self._cmd.get_version()[0])
    except (AttributeError, IndexError, TypeError):
      return "unknown"

  def _spawn(self, target: Callable[..., None], name: str, *args) -> None:
    """Starts one of the bridge's daemon threads.

    Args:
      target: What the thread runs.
      name: The thread's name.
      *args: Passed on to ``target``.
    """
    tmp_thread = threading.Thread(
        target=target, args=args, name=name, daemon=True
    )
    self._threads = [
        tmp_known for tmp_known in self._threads if tmp_known.is_alive()
    ]
    self._threads.append(tmp_thread)
    tmp_thread.start()

  def _set_state(self, state: ConnectionState) -> None:
    """Changes the connection state and reports it.

    Args:
      state: The new state.
    """
    with self._changed:
      if self._state == state:
        return
      self._state = state
      self._changed.notify_all()
    if self._on_change is not None:
      self._on_change(state)

  def _accept_loop(self) -> None:
    """Accepts connections until the bridge stops; it waits, never polls."""
    tmp_listener, tmp_wake = self._listener, self._wake
    if tmp_listener is None or tmp_wake is None:
      return
    while True:
      try:
        tmp_ready, _, _ = select.select([tmp_listener, tmp_wake[0]], [], [])
      except (OSError, ValueError):
        return
      if tmp_wake[0] in tmp_ready or self._listener is None:
        return
      try:
        tmp_connection, _ = tmp_listener.accept()
      except BlockingIOError:
        continue
      except OSError:
        return
      tmp_connection.settimeout(None)
      self._spawn(self._admit, "pymol3-bridge-client", tmp_connection)

  def _admit(self, connection: socket.socket) -> None:
    """Checks a new connection and, if it may stay, serves it.

    Args:
      connection: The accepted connection.
    """
    with connection:
      if not self._handshake(connection):
        return
      try:
        self._serve(connection)
      finally:
        self._release_slot()
        if self._listener is not None:
          self._set_state("listening")

  def _release_slot(self) -> None:
    """Frees the client slot for the next client."""
    with self._lock:
      self._client = None
      self._slot_taken = False

  def _handshake(self, connection: socket.socket) -> bool:
    """Runs the hello, the slot check and the user's question.

    Args:
      connection: The accepted connection.

    Returns:
      True once the client is welcomed and holds the slot; False after
      the refusal was sent.
    """
    connection.settimeout(HELLO_TIMEOUT)
    try:
      tmp_hello = _bridge_protocol.recv_frame(connection)
      _bridge_protocol.check_hello(tmp_hello, self._token)
    except _bridge_protocol.ProtocolError as exception:
      self._refuse(connection, exception.code, str(exception))
      return False
    except OSError:
      return False
    tmp_client = str(tmp_hello.get("client") or "an MCP client")
    with self._lock:
      if self._listener is None:
        return False
      tmp_busy = self._slot_taken
      if not tmp_busy:
        self._slot_taken = True
    if tmp_busy:
      self._refuse(connection, "busy", BUSY_MESSAGE)
      return False
    tmp_refusal = self._ask(tmp_client)
    if tmp_refusal is not None:
      self._release_slot()
      self._refuse(connection, *tmp_refusal)
      return False
    connection.settimeout(None)
    with self._lock:
      # A bridge stopped while the user was asked lets nobody in; checked
      # under the lock that stop's disconnect takes, so either this sees
      # the stop or the stop sees the client.
      tmp_stopped = self._listener is None
      if tmp_stopped:
        self._slot_taken = False
      else:
        self._client = connection
    if tmp_stopped:
      self._refuse(
          connection, "denied", "PyMOL+ switched live mode off."
      )
      return False
    try:
      _bridge_protocol.send_frame(
          connection,
          {
              "type": "welcome",
              "protocol": _bridge_protocol.PROTOCOL_VERSION,
              "instance": _bridge_protocol.without_token(self._info),
          },
      )
    except OSError:
      self._release_slot()
      return False
    self._set_state("connected")
    _LOGGER.debug("admitted %s", tmp_client)
    return True

  def _ask(self, client: str) -> tuple[str, str] | None:
    """Asks the user to allow a client, once per client and run.

    Args:
      client: The client's name.

    Returns:
      None when the client may connect, else the refusal's code and
      message.
    """
    if self._confirm is None or client in self._allowed:
      return None
    tmp_answer = self._confirm(client)
    if tmp_answer is True:
      self._allowed.add(client)
      return None
    if tmp_answer is None:
      return (
          "no_answer",
          f"Nobody allowed {client} in PyMOL+ within"
          f" {CONFIRM_TIMEOUT:g} seconds.",
      )
    return ("denied", f"The user denied {client} control of PyMOL+.")

  @staticmethod
  def _refuse(connection: socket.socket, code: str, message: str) -> None:
    """Sends a refusal; the caller closes the connection.

    Args:
      connection: The connection.
      code: The machine-readable reason.
      message: The explanation for a person.
    """
    _LOGGER.debug("refused a client: %s", code)
    with contextlib.suppress(OSError, _bridge_protocol.ProtocolError):
      _bridge_protocol.send_frame(
          connection, _bridge_protocol.error(code, message)
      )

  def _serve(self, connection: socket.socket) -> None:
    """Answers the client's requests until it leaves or is dropped.

    Args:
      connection: The welcomed client's connection.
    """
    while True:
      try:
        tmp_message = _bridge_protocol.recv_frame(connection)
      except (_bridge_protocol.ProtocolError, OSError):
        return
      if tmp_message.get("type") != "request":
        continue
      tmp_result = self._run(tmp_message)
      try:
        _bridge_protocol.send_frame(connection, tmp_result)
      except (_bridge_protocol.ProtocolError, OSError):
        return

  def _run(self, message: Mapping[str, object]) -> dict[str, object]:
    """Runs one request and builds its result.

    Args:
      message: The request.

    Returns:
      The result message.
    """
    tmp_tool_name = str(message.get("tool"))
    tmp_arguments = message.get("args") or {}
    tmp_tool = _bridge_tools.TOOLS.get(tmp_tool_name)
    if tmp_tool is None or not isinstance(tmp_arguments, Mapping):
      tmp_outcome = _bridge_exec.Outcome(
          ok=False,
          error=(
              f"unknown tool {tmp_tool_name}"
              if tmp_tool is None
              else "args must be an object"
          ),
      )
    else:
      tmp_raw_timeout = message.get("timeout")
      try:
        tmp_timeout = (
            _bridge_protocol.DEFAULT_TIMEOUT
            if tmp_raw_timeout is None
            else float(tmp_raw_timeout)
        )
      except (TypeError, ValueError):
        tmp_timeout = _bridge_protocol.DEFAULT_TIMEOUT
      if not math.isfinite(tmp_timeout) or tmp_timeout <= 0:
        tmp_outcome = _bridge_exec.Outcome(
            ok=False, error="timeout must be a positive finite number"
        )
      else:
        _LOGGER.debug("running %s", tmp_tool_name)
        tmp_outcome = self.executor.run(
            lambda: tmp_tool(self._cmd, tmp_arguments), tmp_timeout
        )
        _LOGGER.debug("%s ended: ok=%s", tmp_tool_name, tmp_outcome.ok)
    return tmp_outcome.to_message(message.get("id"))
