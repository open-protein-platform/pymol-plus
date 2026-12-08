# SPDX-License-Identifier: BSD-3-Clause
"""Which PyMOL one MCP session works in, and keeping it.

The first tool call chooses: the newest PyMOL+ whose live mode is on, else
a headless PyMOL started as this process's child. ``PYMOL_MCP_MODE`` set
to ``headless`` or ``live`` decides instead, and the ``connect`` tool
switches explicitly. The choice holds for the session: when a live PyMOL+
closes or turns live mode off, the session reports it rather than quietly
carrying on in a fresh headless PyMOL that lacks the user's work.
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import threading
from collections.abc import Mapping
from typing import Literal

from pymol3 import _bridge_discovery
from pymol3 import _bridge_exec
from pymol3 import _bridge_headless
from pymol3 import _mcp_client

Mode = Literal["auto", "live", "headless"]
"""How the PyMOL is chosen."""

MODE_VARIABLE = "PYMOL_MCP_MODE"
"""The environment variable that fixes the mode for every session."""

CHILD_START_TIMEOUT = 120.0
"""Seconds a headless child has to report its bridge."""

CHILD_STOP_TIMEOUT = 5.0
"""Seconds a headless child has to end before it is killed."""

HEADLESS_LABEL = "headless PyMOL"
"""How results name a headless PyMOL."""

NO_LIVE_MESSAGE = (
    "No PyMOL+ with live mode on was found. In PyMOL+ with the new GUI"
    " (Display → New GUI), switch on Plugin → Allow Claude to control"
    " PyMOL+, or call connect with mode 'headless'."
)
"""The explanation when live mode is asked for and none is found."""

BridgeUnavailable = _mcp_client.BridgeUnavailable
"""The PyMOL cannot be used; the message says why and what to do."""


def _live_label(pid: object) -> str:
  """Names a live PyMOL+ in results.

  Args:
    pid: Its process id.

  Returns:
    The name.
  """
  return f"live PyMOL+ (pid {pid})"


class Session:
  """The PyMOL one MCP session works in."""

  def __init__(self) -> None:
    """Starts without a PyMOL; the first call chooses one."""
    self._lock = threading.Lock()
    """Serializes calls: the MCP server runs tools on worker threads."""

    self._mode: Mode = self._mode_from_environment()
    """How the next PyMOL is chosen."""

    self._client: _mcp_client.BridgeClient | None = None
    """The connection in use, or None."""

    self._label = ""
    """How results name the PyMOL in use."""

    self._lost: str | None = None
    """Why the chosen PyMOL went away, until ``connect`` chooses again."""

    self._child: subprocess.Popen | None = None
    """The headless child, while it runs."""

  def call(
      self, tool: str, args: Mapping[str, object], timeout: float
  ) -> tuple[_bridge_exec.Outcome, str]:
    """Runs one tool in the session's PyMOL, choosing it on first use.

    Args:
      tool: The tool's name.
      args: Its arguments.
      timeout: Seconds the request may run.

    Returns:
      What the request gave, and the name of the PyMOL that answered.

    Raises:
      BridgeUnavailable: No PyMOL can be used; the message says why.
    """
    with self._lock:
      tmp_client = self._ensure()
      try:
        return tmp_client.call(tool, args, timeout), self._label
      except BridgeUnavailable as exception:
        self._lose(str(exception))
        raise BridgeUnavailable(self._lost) from exception

  def connect(self, mode: Mode = "auto", instance: int | None = None) -> str:
    """Chooses the session's PyMOL now.

    Args:
      mode: ``live`` for a live PyMOL+, ``headless`` for a headless one,
        ``auto`` for live if one is found, else headless.
      instance: The process id of the live PyMOL+ to use, or None for the
        newest.

    Returns:
      Which PyMOL the session now uses.

    Raises:
      BridgeUnavailable: The PyMOL asked for cannot be used.
    """
    with self._lock:
      self._drop_client()
      self._lost = None
      self._mode = mode
      self._open(instance)
      return f"Connected to {self._label}."

  def instances(self) -> list[dict[str, object]]:
    """Lists the live PyMOL+ apps, newest first, without their tokens.

    Returns:
      Each one's instance information.
    """
    return [
        {
            tmp_key: tmp_value
            for tmp_key, tmp_value in tmp_instance.items()
            if tmp_key != "token"
        }
        for tmp_instance in _bridge_discovery.list_instances()
    ]

  def child_pid(self) -> int | None:
    """Tells the headless child's process id.

    Returns:
      The id while the child runs, else None.
    """
    tmp_child = self._child
    if tmp_child is None or tmp_child.poll() is not None:
      return None
    return tmp_child.pid

  def close(self) -> None:
    """Ends the session: closes the connection and ends the child."""
    with self._lock:
      self._drop_client()

  def _mode_from_environment(self) -> Mode:
    """Reads the mode from ``PYMOL_MCP_MODE``.

    Returns:
      The mode; ``auto`` when the variable is unset or unknown.
    """
    tmp_value = os.environ.get(MODE_VARIABLE, "").strip().lower()
    if tmp_value in ("live", "headless"):
      return tmp_value
    return "auto"

  def _ensure(self) -> _mcp_client.BridgeClient:
    """Gives the connection in use, choosing a PyMOL on first use.

    Returns:
      The connection.

    Raises:
      BridgeUnavailable: The chosen PyMOL went away, or none can be used.
    """
    if self._lost is not None:
      raise BridgeUnavailable(self._lost)
    if self._client is None:
      self._open(None)
    return self._client

  def _open(self, instance: int | None) -> None:
    """Connects to a PyMOL as the mode says.

    Live PyMOL+ apps are tried newest first; one whose bridge nothing
    answers for is skipped, and auto mode falls back to a headless PyMOL.

    Args:
      instance: The live PyMOL+'s process id, or None for the newest.

    Raises:
      BridgeUnavailable: The PyMOL cannot be used.
    """
    if self._mode != "headless":
      tmp_live = _bridge_discovery.list_instances()
      if instance is not None:
        tmp_live = [
            tmp_entry
            for tmp_entry in tmp_live
            if tmp_entry.get("pid") == instance
        ]
        if not tmp_live:
          raise BridgeUnavailable(
              f"No live PyMOL+ with process id {instance}; call"
              " list_instances to see the running ones."
          )
      tmp_unreachable = None
      for tmp_entry in tmp_live:
        tmp_client = _mcp_client.BridgeClient(tmp_entry)
        try:
          tmp_client.connect()
        except _mcp_client.BridgeUnreachable as exception:
          # A crashed PyMOL+ leaves its file behind, and its process id
          # may run another program by now: try the next one.
          tmp_unreachable = exception
          continue
        self._client = tmp_client
        self._label = _live_label(tmp_entry.get("pid"))
        return
      if tmp_unreachable is not None and (
          self._mode == "live" or instance is not None
      ):
        raise tmp_unreachable
      if self._mode == "live":
        raise BridgeUnavailable(NO_LIVE_MESSAGE)
    tmp_client = _mcp_client.BridgeClient(self._start_child())
    tmp_client.connect()
    self._client = tmp_client
    self._label = HEADLESS_LABEL

  def _start_child(self) -> dict[str, object]:
    """Starts a fresh headless child, ending an earlier one first.

    Returns:
      The child's instance information.

    Raises:
      BridgeUnavailable: The child did not start or report its bridge.
    """
    self._stop_child()
    try:
      tmp_child = subprocess.Popen(
          _bridge_headless.command(),
          stdin=subprocess.PIPE,
          stdout=subprocess.PIPE,
      )
    except OSError as exception:
      raise BridgeUnavailable(
          f"Cannot start a headless PyMOL: {exception}"
      ) from exception
    self._child = tmp_child
    tmp_lines: list[bytes] = []
    tmp_reader = threading.Thread(
        target=lambda: tmp_lines.append(tmp_child.stdout.readline()),
        daemon=True,
    )
    tmp_reader.start()
    tmp_reader.join(CHILD_START_TIMEOUT)
    try:
      return json.loads(tmp_lines[0])
    except (IndexError, ValueError) as exception:
      self._stop_child()
      raise BridgeUnavailable(
          "The headless PyMOL did not start; its error output says why."
      ) from exception

  def _lose(self, reason: str) -> None:
    """Marks the session's PyMOL as gone until ``connect`` is called.

    Args:
      reason: What happened to the connection.
    """
    tmp_was_live = self._label != HEADLESS_LABEL
    self._drop_client()
    if tmp_was_live:
      self._lost = (
          "The live PyMOL+ closed or live mode was switched off"
          f" ({reason}). Call connect to choose again."
      )
    else:
      self._lost = (
          f"The headless PyMOL ended ({reason}). Call connect with mode"
          " 'headless' to start a fresh one."
      )

  def _drop_client(self) -> None:
    """Closes the connection and ends the child."""
    if self._client is not None:
      self._client.close()
      self._client = None
    self._stop_child()

  def _stop_child(self) -> None:
    """Ends the headless child: closes its input, then kills it if needed."""
    tmp_child, self._child = self._child, None
    if tmp_child is None:
      return
    for tmp_stream in (tmp_child.stdin, tmp_child.stdout):
      with contextlib.suppress(OSError):
        tmp_stream.close()
    try:
      tmp_child.wait(CHILD_STOP_TIMEOUT)
    except subprocess.TimeoutExpired:
      tmp_child.kill()
      tmp_child.wait()
