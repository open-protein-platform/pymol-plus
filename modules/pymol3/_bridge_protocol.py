# SPDX-License-Identifier: BSD-3-Clause
"""The wire protocol between PyMOL+'s bridge and Claude's MCP server.

Every message is a frame: a 4-byte big-endian unsigned length, then that
many bytes of UTF-8 JSON holding one object. A connection starts with the
client's ``hello``, which carries the bridge's token and the protocol
version; the bridge answers ``welcome`` or an ``error`` frame and closes.
Then the client sends ``request`` frames and reads one ``result`` frame for
each.

The module uses only the standard library, so it imports in a headless
PyMOL and in the MCP server alike.
"""

from __future__ import annotations

import hmac
import json
import socket
import struct
from collections.abc import Mapping

PROTOCOL_VERSION = 1
"""The version this side speaks; both sides must speak the same one."""

DEFAULT_TIMEOUT = 120.0
"""Seconds a request may run when it names no timeout."""

MAX_FRAME = 64 * 1024 * 1024
"""The longest frame accepted, in bytes; a longer one ends the connection."""

_HEADER = struct.Struct(">I")
"""The frame header: the payload's length."""


class ProtocolError(Exception):
  """A frame or handshake that breaks the protocol.

  Attributes:
    code: A short machine-readable reason, such as ``closed``,
      ``too_large``, ``bad_frame``, ``bad_token`` or ``protocol_mismatch``.
  """

  def __init__(self, code: str, message: str) -> None:
    """Keeps the reason and its message.

    Args:
      code: The machine-readable reason.
      message: The explanation for a person.
    """
    super().__init__(message)
    self.code = code


def send_frame(sock: socket.socket, message: Mapping[str, object]) -> None:
  """Sends one message as a frame.

  Args:
    sock: The connected socket.
    message: The message; it must be serializable as JSON.

  Raises:
    ProtocolError: The message is longer than ``MAX_FRAME``.
    OSError: The connection failed.
  """
  tmp_payload = json.dumps(message, ensure_ascii=False).encode("utf-8")
  if len(tmp_payload) > MAX_FRAME:
    raise ProtocolError(
        "too_large", f"message of {len(tmp_payload)} bytes is too large"
    )
  sock.sendall(_HEADER.pack(len(tmp_payload)) + tmp_payload)


def _recv_exactly(sock: socket.socket, size: int) -> bytearray:
  """Reads exactly ``size`` bytes, however the network splits them.

  Args:
    sock: The connected socket.
    size: The number of bytes to read.

  Returns:
    The bytes.

  Raises:
    ProtocolError: The connection closed first (code ``closed``).
  """
  tmp_buffer = bytearray(size)
  tmp_view = memoryview(tmp_buffer)
  tmp_offset = 0
  while tmp_offset < size:
    tmp_count = sock.recv_into(tmp_view[tmp_offset:])
    if not tmp_count:
      raise ProtocolError("closed", "the connection was closed")
    tmp_offset += tmp_count
  return tmp_buffer


def recv_frame(sock: socket.socket) -> dict[str, object]:
  """Reads one frame's message.

  Args:
    sock: The connected socket.

  Returns:
    The message.

  Raises:
    ProtocolError: The connection closed (``closed``), the frame is longer
      than ``MAX_FRAME`` (``too_large``) or holds no JSON object
      (``bad_frame``).
    OSError: The connection failed.
  """
  (tmp_length,) = _HEADER.unpack(_recv_exactly(sock, _HEADER.size))
  if tmp_length > MAX_FRAME:
    raise ProtocolError(
        "too_large", f"frame of {tmp_length} bytes is too large"
    )
  try:
    tmp_message = json.loads(_recv_exactly(sock, tmp_length).decode("utf-8"))
  except (UnicodeDecodeError, json.JSONDecodeError) as exception:
    raise ProtocolError("bad_frame", "the frame holds no JSON") from exception
  if not isinstance(tmp_message, dict):
    raise ProtocolError("bad_frame", "the frame holds no JSON object")
  return tmp_message


def hello(token: str, client: str) -> dict[str, object]:
  """Makes the client's first message.

  Args:
    token: The bridge's token, from its discovery file or the headless
      child's first line.
    client: The client's name, shown in PyMOL+'s question.

  Returns:
    The message.
  """
  return {
      "type": "hello",
      "token": token,
      "protocol": PROTOCOL_VERSION,
      "client": client,
  }


def check_hello(message: Mapping[str, object], token: str) -> None:
  """Checks a client's first message against the bridge's token.

  Args:
    message: The message received.
    token: The bridge's token.

  Raises:
    ProtocolError: The message is no hello or has another token
      (``bad_token``), or speaks another protocol version
      (``protocol_mismatch``).
  """
  tmp_given = message.get("token")
  if (
      message.get("type") != "hello"
      or not isinstance(tmp_given, str)
      or not hmac.compare_digest(
          tmp_given.encode("utf-8"), token.encode("utf-8")
      )
  ):
    raise ProtocolError("bad_token", "wrong or missing token")
  tmp_version = message.get("protocol")
  if (
      isinstance(tmp_version, bool)
      or not isinstance(tmp_version, int)
      or tmp_version != PROTOCOL_VERSION
  ):
    raise ProtocolError(
        "protocol_mismatch",
        f"PyMOL+ speaks bridge protocol {PROTOCOL_VERSION}, pymol-mcp"
        f" speaks {tmp_version}; update the older one",
    )


def request(
    request_id: int, tool: str, args: Mapping[str, object], timeout: float
) -> dict[str, object]:
  """Makes a request for one tool.

  Args:
    request_id: The id its result repeats.
    tool: The tool's name.
    args: Its arguments.
    timeout: Seconds it may run.

  Returns:
    The message.
  """
  return {
      "type": "request",
      "id": request_id,
      "tool": tool,
      "args": dict(args),
      "timeout": timeout,
  }


def without_token(info: Mapping[str, object]) -> dict[str, object]:
  """Gives a bridge's instance information without its secret token.

  Args:
    info: The information, as a discovery file holds it.

  Returns:
    A copy without the token, safe to show.
  """
  return {
      tmp_key: tmp_value
      for tmp_key, tmp_value in info.items()
      if tmp_key != "token"
  }


def error(code: str, message: str) -> dict[str, object]:
  """Makes an error message.

  Args:
    code: The machine-readable reason.
    message: The explanation for a person.

  Returns:
    The message.
  """
  return {"type": "error", "code": code, "message": message}
