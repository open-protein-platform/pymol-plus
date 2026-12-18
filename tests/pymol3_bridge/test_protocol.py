# SPDX-License-Identifier: BSD-3-Clause
"""Tests of the bridge's frames and handshake."""

import socket
import struct

import pytest

from pymol3 import _bridge_protocol


@pytest.fixture
def socket_pair():
  """Gives two connected sockets, closed after the test.

  Yields:
    The two ends of the connection.
  """
  tmp_left, tmp_right = socket.socketpair()
  yield tmp_left, tmp_right
  tmp_left.close()
  tmp_right.close()


def test_frame_round_trip(socket_pair):
  """A message arrives as it was sent, non-ASCII text included.

  Args:
    socket_pair: The connected sockets.
  """
  tmp_left, tmp_right = socket_pair
  tmp_message = {"type": "request", "id": 7, "args": {"name": "Å-helix"}}
  _bridge_protocol.send_frame(tmp_left, tmp_message)
  assert _bridge_protocol.recv_frame(tmp_right) == tmp_message


def test_recv_frame_eof_raises_closed(socket_pair):
  """A closed connection is a protocol error with the code ``closed``.

  Args:
    socket_pair: The connected sockets.
  """
  tmp_left, tmp_right = socket_pair
  tmp_left.close()
  with pytest.raises(_bridge_protocol.ProtocolError) as tmp_raised:
    _bridge_protocol.recv_frame(tmp_right)
  assert tmp_raised.value.code == "closed"


def test_recv_frame_rejects_oversized_length(socket_pair):
  """A frame longer than the limit is refused before it is read.

  Args:
    socket_pair: The connected sockets.
  """
  tmp_left, tmp_right = socket_pair
  tmp_left.sendall(struct.pack(">I", _bridge_protocol.MAX_FRAME + 1))
  with pytest.raises(_bridge_protocol.ProtocolError) as tmp_raised:
    _bridge_protocol.recv_frame(tmp_right)
  assert tmp_raised.value.code == "too_large"


def test_check_hello_accepts_right_token():
  """A hello with the right token and protocol passes."""
  _bridge_protocol.check_hello(
      _bridge_protocol.hello("secret", "pymol-mcp"), "secret"
  )


def test_check_hello_rejects_wrong_token():
  """A hello with another token is refused with ``bad_token``."""
  with pytest.raises(_bridge_protocol.ProtocolError) as tmp_raised:
    _bridge_protocol.check_hello(
        _bridge_protocol.hello("guess", "pymol-mcp"), "secret"
    )
  assert tmp_raised.value.code == "bad_token"


def test_check_hello_rejects_missing_token():
  """A hello without a token is refused with ``bad_token``."""
  with pytest.raises(_bridge_protocol.ProtocolError) as tmp_raised:
    _bridge_protocol.check_hello({"type": "hello"}, "secret")
  assert tmp_raised.value.code == "bad_token"


def test_handshake_version_mismatch():
  """Another protocol version is refused, naming both versions."""
  tmp_hello = _bridge_protocol.hello("secret", "pymol-mcp")
  tmp_hello["protocol"] = _bridge_protocol.PROTOCOL_VERSION + 1
  with pytest.raises(_bridge_protocol.ProtocolError) as tmp_raised:
    _bridge_protocol.check_hello(tmp_hello, "secret")
  assert tmp_raised.value.code == "protocol_mismatch"
  assert str(_bridge_protocol.PROTOCOL_VERSION) in str(tmp_raised.value)
  assert str(_bridge_protocol.PROTOCOL_VERSION + 1) in str(tmp_raised.value)


def test_error_message_shape():
  """An error frame carries its type, code and message."""
  assert _bridge_protocol.error("busy", "taken") == {
      "type": "error",
      "code": "busy",
      "message": "taken",
  }


def test_check_hello_rejects_boolean_protocol():
  """Boolean True is not accepted as protocol version 1."""
  tmp_hello = _bridge_protocol.hello("secret", "pymol-mcp")
  tmp_hello["protocol"] = True
  with pytest.raises(_bridge_protocol.ProtocolError) as tmp_raised:
    _bridge_protocol.check_hello(tmp_hello, "secret")
  assert tmp_raised.value.code == "protocol_mismatch"
