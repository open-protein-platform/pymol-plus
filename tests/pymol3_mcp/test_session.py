# SPDX-License-Identifier: BSD-3-Clause
"""Tests of how pymol-mcp chooses and keeps the PyMOL it works in."""

import os
import socket
import subprocess
import sys
import time

import pytest

from pymol import cmd
from pymol3 import _bridge_discovery
from pymol3 import _bridge_headless
from pymol3 import _mcp_session
from pymol3 import bridge


@pytest.fixture
def live_bridges():
  """Makes bridges on the test's PyMOL that look like live PyMOL+ apps.

  Each is discoverable under the id of a running process of its own.

  Yields:
    A function taking the start time to advertise and giving the bridge
    and the process id it is listed under.
  """
  tmp_made = []

  def tmp_make(started: float):
    """Starts one bridge and lists it as a live PyMOL+.

    Args:
      started: The start time its discovery file names.

    Returns:
      The bridge and its process id.
    """
    tmp_process = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"]
    )
    tmp_server = bridge.BridgeServer(
        cmd, mode="headless", confirm=None, feedback="fd"
    )
    tmp_instance = dict(tmp_server.start())
    tmp_instance.update(pid=tmp_process.pid, started=started, mode="live")
    _bridge_discovery.write_instance(tmp_instance)
    tmp_made.append((tmp_server, tmp_process))
    return tmp_server, tmp_process.pid

  cmd.reinitialize()
  yield tmp_make
  for tmp_server, tmp_process in tmp_made:
    tmp_server.stop()
    tmp_process.kill()
    tmp_process.wait()


@pytest.fixture
def fast_headless(monkeypatch):
  """Gives sessions an in-process headless bridge instead of a child.

  For tests about which PyMOL a session chooses, not about the child
  itself; starting a child PyMOL takes a second or two each time.

  Args:
    monkeypatch: Replaces the session's child start.

  Yields:
    None; the bridges stop after the test.
  """
  tmp_made = []

  def tmp_start_child(_session) -> dict:
    """Starts a headless bridge on the test's PyMOL.

    Args:
      _session: The session asking.

    Returns:
      The bridge's instance information.
    """
    tmp_server = bridge.BridgeServer(
        cmd, mode="headless", confirm=None, feedback="fd"
    )
    tmp_made.append(tmp_server)
    return tmp_server.start()

  monkeypatch.setattr(_mcp_session.Session, "_start_child", tmp_start_child)
  yield
  for tmp_server in tmp_made:
    tmp_server.stop()


@pytest.fixture
def session():
  """Gives a session; it is closed after the test.

  Yields:
    The session.
  """
  tmp_session = _mcp_session.Session()
  yield tmp_session
  tmp_session.close()


def _process_gone(pid: int, timeout: float) -> bool:
  """Waits for a process to end.

  Args:
    pid: The process id.
    timeout: The longest wait, in seconds.

  Returns:
    Whether it ended in time.
  """
  tmp_end = time.monotonic() + timeout
  while time.monotonic() < tmp_end:
    if not _bridge_discovery._process_alive(pid):
      return True
    time.sleep(0.1)
  return False


def test_session_prefers_newest_live_instance(live_bridges, session):
  """With two live PyMOL+ apps the newest one answers.

  Args:
    live_bridges: Makes live-looking bridges.
    session: The session.
  """
  live_bridges(1.0)
  _, tmp_newest_pid = live_bridges(2.0)
  tmp_outcome, tmp_label = session.call("list_objects", {}, 30.0)
  assert tmp_outcome.ok
  assert tmp_label == f"live PyMOL+ (pid {tmp_newest_pid})"


def test_session_falls_back_to_headless(session):
  """Without a live PyMOL+ a headless one answers.

  Args:
    session: The session.
  """
  tmp_outcome, tmp_label = session.call(
      "run_pymol", {"lines": "fragment ala\ncount_atoms"}, 60.0
  )
  assert tmp_outcome.ok, tmp_outcome.error
  assert tmp_label == "headless PyMOL"
  assert "count_atoms: 10 atoms" in tmp_outcome.output


def test_session_keeps_its_choice(live_bridges, fast_headless, session):
  """A live PyMOL+ that opens later does not take over the session.

  Args:
    live_bridges: Makes live-looking bridges.
    fast_headless: Starts the headless PyMOL in-process.
    session: The session.
  """
  session.call("list_objects", {}, 60.0)
  live_bridges(5.0)
  assert session.call("list_objects", {}, 30.0)[1] == "headless PyMOL"


def test_session_reports_lost_live_without_fallback(live_bridges, session):
  """When the live PyMOL+ goes away the session says so, starting nothing.

  Args:
    live_bridges: Makes live-looking bridges.
    session: The session.
  """
  tmp_server, _ = live_bridges(1.0)
  session.call("list_objects", {}, 30.0)
  tmp_server.stop()
  for _ in range(2):
    with pytest.raises(_mcp_session.BridgeUnavailable, match="connect"):
      session.call("list_objects", {}, 30.0)
  assert session.child_pid() is None


def test_live_mode_asked_without_live_instance(session):
  """Asking for live mode without a live PyMOL+ explains how to get one.

  Args:
    session: The session.
  """
  with pytest.raises(
      _mcp_session.BridgeUnavailable, match="Allow Claude to control"
  ):
    session.connect("live")


def test_connect_switches_mode(live_bridges, fast_headless, session):
  """connect chooses live or headless explicitly.

  Args:
    live_bridges: Makes live-looking bridges.
    fast_headless: Starts the headless PyMOL in-process.
    session: The session.
  """
  _, tmp_pid = live_bridges(1.0)
  assert "headless PyMOL" in session.connect("headless")
  assert session.call("list_objects", {}, 60.0)[1] == "headless PyMOL"
  assert f"pid {tmp_pid}" in session.connect("live", tmp_pid)
  assert session.call("list_objects", {}, 30.0)[1] == (
      f"live PyMOL+ (pid {tmp_pid})"
  )


def test_connect_unknown_instance(live_bridges, session):
  """An instance id that is not listed is refused.

  Args:
    live_bridges: Makes live-looking bridges.
    session: The session.
  """
  live_bridges(1.0)
  with pytest.raises(_mcp_session.BridgeUnavailable, match="12345678"):
    session.connect("live", 12345678)


def test_instances_hide_tokens(live_bridges, session):
  """Listed instances never show their token.

  Args:
    live_bridges: Makes live-looking bridges.
    session: The session.
  """
  live_bridges(1.0)
  tmp_instances = session.instances()
  assert len(tmp_instances) == 1
  assert "token" not in tmp_instances[0]


def test_mode_from_environment(monkeypatch, live_bridges, fast_headless):
  """PYMOL_MCP_MODE=headless skips the live PyMOL+.

  Args:
    monkeypatch: Sets the environment.
    live_bridges: Makes live-looking bridges.
    fast_headless: Starts the headless PyMOL in-process.
  """
  live_bridges(1.0)
  monkeypatch.setenv(_mcp_session.MODE_VARIABLE, "headless")
  tmp_session = _mcp_session.Session()
  try:
    assert tmp_session.call("list_objects", {}, 60.0)[1] == "headless PyMOL"
  finally:
    tmp_session.close()


def test_session_end_stops_child(session):
  """Closing the session ends the headless child.

  Args:
    session: The session.
  """
  session.call("list_objects", {}, 60.0)
  tmp_pid = session.child_pid()
  assert tmp_pid is not None and tmp_pid != os.getpid()
  session.close()
  assert _process_gone(tmp_pid, 10)


@pytest.fixture
def stale_instance():
  """Lists a live PyMOL+ whose bridge is gone, under a running process.

  This is what a crashed PyMOL+ leaves when its process id is reused.

  Yields:
    The process id it is listed under.
  """
  tmp_process = subprocess.Popen(
      [sys.executable, "-c", "import time; time.sleep(120)"]
  )
  with socket.socket() as tmp_probe:
    tmp_probe.bind(("127.0.0.1", 0))
    tmp_port = tmp_probe.getsockname()[1]
  _bridge_discovery.write_instance({
      "pid": tmp_process.pid,
      "port": tmp_port,
      "token": "stale",
      "mode": "live",
      "started": time.time(),
  })
  yield tmp_process.pid
  tmp_process.kill()
  tmp_process.wait()


def test_session_skips_unreachable_live_instance(
    stale_instance, fast_headless, session
):
  """A listed PyMOL+ that nothing answers for leaves auto mode headless.

  Args:
    stale_instance: The unreachable PyMOL+'s process id.
    fast_headless: Starts the headless PyMOL in-process.
    session: The session.
  """
  tmp_outcome, tmp_label = session.call("run_python", {"code": "1 + 1"}, 60.0)

  assert tmp_outcome.ok, tmp_outcome.error
  assert tmp_label == "headless PyMOL"


def test_live_mode_reports_unreachable_instance(stale_instance, session):
  """Asked for live mode, an unreachable PyMOL+ is reported, not skipped.

  Args:
    stale_instance: The unreachable PyMOL+'s process id.
    session: The session.
  """
  with pytest.raises(_mcp_session.BridgeUnavailable, match="reach"):
    session.connect("live", stale_instance)


def test_failed_child_start_shows_its_error(monkeypatch, session):
  """A headless PyMOL that fails to start is reported with its error.

  Args:
    monkeypatch: Makes the child fail as a broken runtime does.
    session: The session.
  """
  monkeypatch.setattr(
      _bridge_headless,
      "command",
      lambda: [
          sys.executable,
          "-c",
          "import sys; sys.stderr.write('ImportError: no libgomp\\n');"
          " sys.exit(3)",
      ],
  )

  with pytest.raises(_mcp_session.BridgeUnavailable) as tmp_error:
    session.connect("headless")

  assert "ImportError: no libgomp" in str(tmp_error.value)


def test_connect_live_failure_keeps_active_headless_child(
    live_bridges, fast_headless, session
):
  """Failed connect('live', bad_pid) does not kill an active headless child.

  Args:
    live_bridges: Registers live bridges in discovery.
    fast_headless: Starts the headless PyMOL in-process.
    session: The session.
  """
  live_bridges(1.0)
  session.connect("headless")
  tmp_client_before = session._client
  assert tmp_client_before is not None

  with pytest.raises(_mcp_session.BridgeUnavailable, match="99999999"):
    session.connect("live", 99999999)

  assert session._client is tmp_client_before
  assert session.call("list_objects", {}, 30.0)[1] == "headless PyMOL"

  tmp_dummy_child = subprocess.Popen(
      [sys.executable, "-c", "import time; time.sleep(30)"],
      stdin=subprocess.PIPE,
      stdout=subprocess.PIPE,
      stderr=subprocess.PIPE,
  )
  session._child = tmp_dummy_child
  try:
    with pytest.raises(_mcp_session.BridgeUnavailable, match="99999999"):
      session.connect("live", 99999999)
    assert session._child is tmp_dummy_child
    assert tmp_dummy_child.poll() is None
    assert session._client is tmp_client_before
  finally:
    session._child = None
    tmp_dummy_child.kill()
    tmp_dummy_child.wait()
