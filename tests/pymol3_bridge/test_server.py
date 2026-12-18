# SPDX-License-Identifier: BSD-3-Clause
"""Tests of the bridge server: who may connect, and what a request does."""

import socket
import threading
import time

import pytest

from pymol import cmd
from pymol3 import _bridge_discovery
from pymol3 import _bridge_protocol
from pymol3 import bridge


@pytest.fixture(autouse=True)
def private_discovery(monkeypatch, tmp_path):
  """Keeps discovery files in the test's temporary folder.

  Args:
    monkeypatch: Sets the override variable.
    tmp_path: The test's temporary folder.
  """
  monkeypatch.setenv(
      _bridge_discovery.ENVIRONMENT_VARIABLE, str(tmp_path / "discovery")
  )


def _wait_until_closed(server: bridge.BridgeServer) -> bool:
  """Waits until a stopping bridge has closed its listener.

  Args:
    server: The bridge.

  Returns:
    Whether it closed within 10 seconds.
  """
  tmp_end = time.monotonic() + 10
  while time.monotonic() < tmp_end:
    try:
      server.address
    except RuntimeError:
      return True
    time.sleep(0.005)
  return False


@pytest.fixture
def make_server():
  """Makes started bridge servers on the test's PyMOL; stops them after.

  Yields:
    A function taking the server's differing keyword arguments as a
    mapping and giving the server and its instance information.
  """
  tmp_servers = []

  def tmp_make(options=None):
    """Starts one server.

    Args:
      options: Keyword arguments for ``BridgeServer`` that differ from a
        headless bridge without a question, or None.

    Returns:
      The server and its instance information.
    """
    tmp_options = {"mode": "headless", "confirm": None, "feedback": "fd"}
    tmp_options.update(options or {})
    tmp_server = bridge.BridgeServer(cmd, **tmp_options)
    tmp_servers.append(tmp_server)
    return tmp_server, tmp_server.start()

  cmd.reinitialize()
  yield tmp_make
  for tmp_server in tmp_servers:
    tmp_server.stop()


def _connect(info: dict, token: str | None = None) -> socket.socket:
  """Connects to a bridge and sends the hello.

  Args:
    info: The bridge's instance information.
    token: The token to send; the bridge's own when None.

  Returns:
    The connected socket, the hello sent.
  """
  tmp_socket = socket.create_connection(("127.0.0.1", info["port"]), 10)
  tmp_hello = _bridge_protocol.hello(
      info["token"] if token is None else token, "test-client"
  )
  if token == "":
    del tmp_hello["token"]
  _bridge_protocol.send_frame(tmp_socket, tmp_hello)
  return tmp_socket


def _request(sock: socket.socket, tool: str, args: dict) -> dict:
  """Sends one request and reads its result.

  Args:
    sock: The connected socket after a welcome.
    tool: The tool's name.
    args: Its arguments.

  Returns:
    The result message.
  """
  _bridge_protocol.send_frame(
      sock, _bridge_protocol.request(1, tool, args, 30)
  )
  return _bridge_protocol.recv_frame(sock)


def _assert_refused(sock: socket.socket, code: str) -> None:
  """Checks an error frame with the code, then the closed connection.

  Args:
    sock: The connected socket.
    code: The expected error code.
  """
  tmp_reply = _bridge_protocol.recv_frame(sock)
  assert tmp_reply["type"] == "error"
  assert tmp_reply["code"] == code
  with pytest.raises((_bridge_protocol.ProtocolError, OSError)):
    _request(sock, "list_objects", {})


def test_bridge_rejects_missing_token(make_server):
  """A hello without a token is refused, and nothing runs.

  Args:
    make_server: Makes started servers.
  """
  _, tmp_instance = make_server()
  with _connect(tmp_instance, token="") as tmp_socket:
    _assert_refused(tmp_socket, "bad_token")


def test_bridge_rejects_wrong_token(make_server):
  """A hello with another token is refused, and nothing runs.

  Args:
    make_server: Makes started servers.
  """
  _, tmp_instance = make_server()
  with _connect(tmp_instance, token="guess") as tmp_socket:
    _assert_refused(tmp_socket, "bad_token")


def test_bridge_binds_loopback_only(make_server):
  """The bridge listens on the loopback address alone.

  Args:
    make_server: Makes started servers.
  """
  tmp_server, _ = make_server()
  assert tmp_server.address[0] == "127.0.0.1"


def test_request_round_trip_run_python(make_server):
  """A welcomed client runs a tool and reads its result.

  Args:
    make_server: Makes started servers.
  """
  _, tmp_instance = make_server()
  with _connect(tmp_instance) as tmp_socket:
    tmp_welcome = _bridge_protocol.recv_frame(tmp_socket)
    assert tmp_welcome["type"] == "welcome"
    assert tmp_welcome["instance"]["mode"] == "headless"
    tmp_result = _request(
        tmp_socket, "run_python", {"code": "print('x'); 6 * 7"}
    )
  assert tmp_result["ok"]
  assert tmp_result["value"] == "42"
  assert tmp_result["output"] == "PyMOL>/print('x'); 6 * 7\nx\n"


def test_render_image_result_carries_png(make_server):
  """An image travels as base64 PNG in the result.

  Args:
    make_server: Makes started servers.
  """
  _, tmp_instance = make_server()
  cmd.fragment("ala")
  with _connect(tmp_instance) as tmp_socket:
    _bridge_protocol.recv_frame(tmp_socket)
    tmp_result = _request(
        tmp_socket, "render_image", {"width": 80, "height": 60}
    )
  assert tmp_result["image_png_base64"].startswith("iVBORw0KGgo")


def test_unknown_tool_is_an_error(make_server):
  """An unknown tool gives an error result, and the connection stays.

  Args:
    make_server: Makes started servers.
  """
  _, tmp_instance = make_server()
  with _connect(tmp_instance) as tmp_socket:
    _bridge_protocol.recv_frame(tmp_socket)
    tmp_result = _request(tmp_socket, "rm_rf", {})
    assert not tmp_result["ok"]
    assert "unknown tool rm_rf" in tmp_result["error"]
    assert _request(tmp_socket, "list_objects", {})["ok"]


def test_second_client_busy(make_server):
  """A second client is told another session is connected.

  Args:
    make_server: Makes started servers.
  """
  _, tmp_instance = make_server()
  with _connect(tmp_instance) as tmp_first:
    assert _bridge_protocol.recv_frame(tmp_first)["type"] == "welcome"
    with _connect(tmp_instance) as tmp_second:
      _assert_refused(tmp_second, "busy")


def test_disconnect_frees_slot(make_server):
  """After Disconnect the next client is welcome.

  Args:
    make_server: Makes started servers.
  """
  tmp_server, tmp_instance = make_server()
  with _connect(tmp_instance) as tmp_first:
    _bridge_protocol.recv_frame(tmp_first)
    tmp_server.disconnect()
    with pytest.raises((_bridge_protocol.ProtocolError, OSError)):
      _request(tmp_first, "list_objects", {})
  tmp_server.wait_until("listening", 10)
  with _connect(tmp_instance) as tmp_second:
    assert _bridge_protocol.recv_frame(tmp_second)["type"] == "welcome"


def test_confirm_denied(make_server):
  """A connection the user denies is refused with ``denied``.

  Args:
    make_server: Makes started servers.
  """
  tmp_asked = []

  def tmp_confirm(client):
    """Denies, noting who asked.

    Args:
      client: The client's name.

    Returns:
      False, for Deny.
    """
    tmp_asked.append(client)
    return False

  _, tmp_instance = make_server({"confirm": tmp_confirm})
  with _connect(tmp_instance) as tmp_socket:
    _assert_refused(tmp_socket, "denied")
  assert tmp_asked == ["test-client"]


def test_confirm_no_answer(make_server):
  """Without an answer the connection is refused with ``no_answer``.

  Args:
    make_server: Makes started servers.
  """
  _, tmp_instance = make_server({"confirm": lambda client: None})
  with _connect(tmp_instance) as tmp_socket:
    tmp_reply = _bridge_protocol.recv_frame(tmp_socket)
  assert tmp_reply["code"] == "no_answer"
  assert "60 seconds" in tmp_reply["message"]


def test_confirm_allow_holds_for_the_run(make_server):
  """An allowed client is not asked again while the app runs.

  Args:
    make_server: Makes started servers.
  """
  tmp_asked = []

  def tmp_confirm(client):
    """Allows, noting who asked.

    Args:
      client: The client's name.

    Returns:
      True, for Allow.
    """
    tmp_asked.append(client)
    return True

  tmp_server, tmp_instance = make_server({"confirm": tmp_confirm})
  for _ in range(2):
    with _connect(tmp_instance) as tmp_socket:
      assert _bridge_protocol.recv_frame(tmp_socket)["type"] == "welcome"
    tmp_server.wait_until("listening", 10)
  assert tmp_asked == ["test-client"]


def test_live_mode_writes_and_removes_discovery_file(make_server):
  """A live bridge is discoverable until it stops.

  Args:
    make_server: Makes started servers.
  """
  tmp_server, tmp_instance = make_server({"mode": "live"})
  tmp_listed = _bridge_discovery.list_instances()
  tmp_ports = [tmp_entry["port"] for tmp_entry in tmp_listed]
  assert tmp_ports == [tmp_instance["port"]]
  tmp_server.stop()
  assert _bridge_discovery.list_instances() == []


def test_headless_mode_writes_no_discovery_file(make_server):
  """A headless bridge is reached only through its parent.

  Args:
    make_server: Makes started servers.
  """
  make_server()
  assert _bridge_discovery.list_instances() == []


def test_on_change_reports_connected_and_listening(make_server):
  """Connection changes are reported, for PyMOL+'s status bar.

  Args:
    make_server: Makes started servers.
  """
  tmp_states = []
  tmp_lock = threading.Lock()

  def tmp_record(state):
    """Notes one state.

    Args:
      state: The new state.
    """
    with tmp_lock:
      tmp_states.append(state)

  tmp_server, tmp_instance = make_server({"on_change": tmp_record})
  with _connect(tmp_instance) as tmp_socket:
    _bridge_protocol.recv_frame(tmp_socket)
  tmp_server.wait_until("listening", 10)
  tmp_server.stop()
  assert tmp_states == ["listening", "connected", "listening", "stopped"]


def test_stop_returns_quickly(make_server):
  """Stopping does not wait, since the app's GUI thread stops the bridge.

  Args:
    make_server: Makes started servers.
  """
  tmp_server, _ = make_server()
  tmp_start = time.monotonic()
  tmp_server.stop()
  assert time.monotonic() - tmp_start < 1.0


def test_allow_after_stop_is_refused(make_server):
  """An Allow that comes after the bridge was stopped lets nobody in.

  Args:
    make_server: Makes started servers.
  """
  tmp_asked = threading.Event()
  tmp_answer = threading.Event()

  def tmp_confirm(client):
    """Waits for the test's go, then allows.

    Args:
      client: The client's name.

    Returns:
      True, for Allow.
    """
    tmp_asked.set()
    tmp_answer.wait(30)
    return True

  tmp_server, tmp_instance = make_server({"confirm": tmp_confirm})
  with _connect(tmp_instance) as tmp_socket:
    assert tmp_asked.wait(10)
    tmp_stopper = threading.Thread(target=tmp_server.stop)
    tmp_stopper.start()
    assert _wait_until_closed(tmp_server)
    tmp_answer.set()
    _assert_refused(tmp_socket, "denied")
    tmp_stopper.join(10)
  assert tmp_server.state == "stopped"


def test_non_positive_timeout_returns_error(make_server):
  """Explicit zero or negative request timeouts are rejected clearly.

  Args:
    make_server: Makes started servers.
  """
  _, tmp_instance = make_server()
  with _connect(tmp_instance) as tmp_socket:
    assert _bridge_protocol.recv_frame(tmp_socket)["type"] == "welcome"
    for tmp_bad in (0, -5, "nan"):
      _bridge_protocol.send_frame(
          tmp_socket,
          _bridge_protocol.request(1, "list_objects", {}, tmp_bad),
      )
      tmp_reply = _bridge_protocol.recv_frame(tmp_socket)
      assert not tmp_reply["ok"]
      assert "positive finite" in tmp_reply["error"]


def test_start_cleans_up_sockets_when_discovery_write_fails(monkeypatch):
  """A write_instance failure during start leaves no open listener or wake.

  Args:
    monkeypatch: Forces ``write_instance`` to raise OSError.
  """
  monkeypatch.setattr(
      bridge._bridge_discovery,
      "write_instance",
      lambda info: (_ for _ in ()).throw(OSError("disk full")),
  )
  tmp_server = bridge.BridgeServer(
      cmd, mode="live", confirm=lambda _client: True, feedback="fd"
  )
  with pytest.raises(OSError, match="disk full"):
    tmp_server.start()
  assert tmp_server._listener is None
  assert tmp_server._wake is None
