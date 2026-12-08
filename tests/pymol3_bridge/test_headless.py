# SPDX-License-Identifier: BSD-3-Clause
"""Tests of the headless PyMOL child that the MCP server starts."""

import json
import os
import socket
import subprocess
import sys

import pytest

from pymol3 import _bridge_headless
from pymol3 import _bridge_protocol


@pytest.fixture
def child():
  """Starts a headless child as the MCP server does; ends it after.

  Yields:
    The child process and its instance information.
  """
  tmp_env = dict(os.environ)
  tmp_env["PYTHONPATH"] = os.pathsep.join(sys.path)
  tmp_process = subprocess.Popen(
      _bridge_headless.command(),
      stdin=subprocess.PIPE,
      stdout=subprocess.PIPE,
      env=tmp_env,
  )
  tmp_instance = json.loads(tmp_process.stdout.readline())
  yield tmp_process, tmp_instance
  if tmp_process.poll() is None:
    tmp_process.kill()
    tmp_process.wait()


def test_command_runs_module():
  """The child is this Python running the headless module."""
  tmp_command = _bridge_headless.command()
  assert tmp_command[0] == sys.executable
  assert tmp_command[-2:] == ["-m", "pymol3._bridge_headless"]


def test_command_keeps_bytecode_cache(monkeypatch):
  """The child writes bytecode where this process does, not into the app.

  Args:
    monkeypatch: Sets this process's bytecode cache.
  """
  monkeypatch.setattr(sys, "pycache_prefix", "/cache/pycache")

  tmp_command = _bridge_headless.command()

  tmp_index = tmp_command.index("-X")
  assert tmp_command[tmp_index + 1] == "pycache_prefix=/cache/pycache"
  assert tmp_command[-2:] == ["-m", _bridge_headless.MODULE]


def test_command_without_bytecode_cache(monkeypatch):
  """Without a cache folder of its own, the child gets no -X option.

  Args:
    monkeypatch: Clears this process's bytecode cache.
  """
  monkeypatch.setattr(sys, "pycache_prefix", None)

  assert "-X" not in _bridge_headless.command()


def test_headless_child_serves_requests(child):
  """The child reports its bridge and runs requests there.

  Args:
    child: The child and its instance information.
  """
  _, tmp_instance = child
  assert tmp_instance["mode"] == "headless"
  tmp_address = ("127.0.0.1", tmp_instance["port"])
  with socket.create_connection(tmp_address, 10) as tmp_socket:
    _bridge_protocol.send_frame(
        tmp_socket, _bridge_protocol.hello(tmp_instance["token"], "test")
    )
    assert _bridge_protocol.recv_frame(tmp_socket)["type"] == "welcome"
    _bridge_protocol.send_frame(
        tmp_socket,
        {
            "type": "request",
            "id": 1,
            "tool": "run_pymol",
            "args": {"lines": "fragment ala\ncount_atoms all"},
            "timeout": 30,
        },
    )
    tmp_result = _bridge_protocol.recv_frame(tmp_socket)
  assert tmp_result["ok"], tmp_result
  assert "count_atoms: 10 atoms" in tmp_result["output"]


def test_headless_child_exits_when_parent_stdin_closes(child):
  """The child ends cleanly once its parent's end of stdin closes.

  Args:
    child: The child and its instance information.
  """
  tmp_process, _ = child
  tmp_process.stdin.close()
  assert tmp_process.wait(timeout=20) == 0
