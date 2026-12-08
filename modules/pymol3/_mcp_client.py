# SPDX-License-Identifier: BSD-3-Clause
"""The MCP server's side of a bridge connection.

``BridgeClient`` connects to one bridge, live or headless, sends the
token, and then runs one request at a time. Every way the bridge can turn
the client away, or the connection can end, becomes a ``BridgeUnavailable``
whose message Claude reads.
"""

from __future__ import annotations

import base64
import contextlib
import itertools
import socket
from collections.abc import Mapping

from pymol3 import _bridge_exec
from pymol3 import _bridge_protocol

CLIENT_NAME = "Claude (pymol-mcp)"
"""The name PyMOL+'s question shows for this client."""

CONNECT_TIMEOUT = 10.0
"""Seconds to reach a bridge's port."""

WELCOME_TIMEOUT = 90.0
"""Seconds to wait for the welcome; covers the user's 60-second question."""

RESULT_MARGIN = 30.0
"""Seconds beyond a request's timeout to wait for its result.

The bridge needs time to stop a timed-out request before it answers.
"""


class BridgeUnavailable(Exception):
  """The bridge cannot be used; the message says why and what to do."""


class BridgeUnreachable(BridgeUnavailable):
  """Nothing answers at the bridge's address: its PyMOL is gone."""


class BridgeClient:
  """One connection to one bridge.

  Attributes:
    instance: The bridge's instance information, without its token.
  """

  def __init__(self, info: Mapping[str, object]) -> None:
    """Keeps where the bridge is; ``connect`` reaches it.

    Args:
      info: The bridge's instance information, its port and token
        included.
    """
    self._info = dict(info)
    """The bridge's instance information."""

    self.instance = {
        tmp_key: tmp_value
        for tmp_key, tmp_value in self._info.items()
        if tmp_key != "token"
    }
    self._socket: socket.socket | None = None
    """The connection, once made."""

    self._ids = itertools.count(1)
    """The request ids."""

  def connect(self) -> None:
    """Reaches the bridge and passes its handshake.

    Raises:
      BridgeUnreachable: Nothing answers at the bridge's address.
      BridgeUnavailable: The bridge turned the client away; the message
        is the bridge's own when it gave one.
    """
    try:
      tmp_socket = socket.create_connection(
          ("127.0.0.1", int(self._info["port"])), CONNECT_TIMEOUT
      )
    except (OSError, KeyError, TypeError, ValueError) as exception:
      raise BridgeUnreachable(
          f"Cannot reach the PyMOL bridge: {exception}"
      ) from exception
    try:
      tmp_socket.settimeout(WELCOME_TIMEOUT)
      _bridge_protocol.send_frame(
          tmp_socket,
          _bridge_protocol.hello(str(self._info.get("token")), CLIENT_NAME),
      )
      tmp_reply = _bridge_protocol.recv_frame(tmp_socket)
    except (OSError, _bridge_protocol.ProtocolError) as exception:
      tmp_socket.close()
      raise BridgeUnavailable(
          f"The PyMOL bridge closed the connection: {exception}"
      ) from exception
    if tmp_reply.get("type") != "welcome":
      tmp_socket.close()
      raise BridgeUnavailable(
          str(tmp_reply.get("message") or "The PyMOL bridge refused.")
      )
    self._socket = tmp_socket

  def call(
      self, tool: str, args: Mapping[str, object], timeout: float
  ) -> _bridge_exec.Outcome:
    """Runs one tool in the bridge's PyMOL.

    Args:
      tool: The tool's name.
      args: Its arguments.
      timeout: Seconds the request may run.

    Returns:
      What the request gave.

    Raises:
      BridgeUnavailable: The connection is not open or ended.
    """
    if self._socket is None:
      raise BridgeUnavailable("Not connected to a PyMOL bridge.")
    try:
      self._socket.settimeout(timeout + RESULT_MARGIN)
      _bridge_protocol.send_frame(
          self._socket,
          {
              "type": "request",
              "id": next(self._ids),
              "tool": tool,
              "args": dict(args),
              "timeout": timeout,
          },
      )
      tmp_result = _bridge_protocol.recv_frame(self._socket)
    except (OSError, _bridge_protocol.ProtocolError) as exception:
      self.close()
      raise BridgeUnavailable(
          f"The connection to PyMOL ended: {exception}"
      ) from exception
    tmp_image = tmp_result.get("image_png_base64")
    return _bridge_exec.Outcome(
        ok=bool(tmp_result.get("ok")),
        output=str(tmp_result.get("output") or ""),
        value=tmp_result.get("value"),
        image_png=base64.b64decode(tmp_image) if tmp_image else None,
        error=tmp_result.get("error"),
        timed_out=bool(tmp_result.get("timed_out")),
        still_running=bool(tmp_result.get("still_running")),
    )

  def close(self) -> None:
    """Closes the connection, if it is open."""
    tmp_socket, self._socket = self._socket, None
    if tmp_socket is not None:
      with contextlib.suppress(OSError):
        tmp_socket.close()
