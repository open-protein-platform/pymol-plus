# SPDX-License-Identifier: BSD-3-Clause
"""Tests of the bridge's discovery files and tokens."""

import json
import os
import stat
import subprocess
import sys

import pytest

from pymol3 import _bridge_discovery


@pytest.fixture
def folder(monkeypatch, tmp_path):
  """Points the discovery folder at the test's temporary folder.

  Args:
    monkeypatch: Sets the override variable.
    tmp_path: The test's temporary folder.

  Returns:
    The discovery folder.
  """
  tmp_folder = tmp_path / "discovery"
  monkeypatch.setenv(_bridge_discovery.ENVIRONMENT_VARIABLE, str(tmp_folder))
  return tmp_folder


def _info(pid: int, started: float) -> dict:
  """Makes an instance's discovery information.

  Args:
    pid: The process id.
    started: When it started, in seconds since the epoch.

  Returns:
    The information.
  """
  return {
      "pid": pid,
      "port": 4242,
      "token": "secret",
      "started": started,
      "protocol": 1,
      "mode": "live",
      "version": "test",
  }


def _dead_pid() -> int:
  """Gives the id of a process that has ended.

  Returns:
    The process id.
  """
  tmp_process = subprocess.Popen([sys.executable, "-c", ""])
  tmp_process.wait()
  return tmp_process.pid


def _pids() -> list:
  """Lists the process ids of the listed instances.

  Returns:
    The ids, newest instance first.
  """
  return [tmp_entry["pid"] for tmp_entry in _bridge_discovery.list_instances()]


def test_override_folder_from_environment(folder):
  """The override variable names the folder, which is created.

  Args:
    folder: The overridden discovery folder.
  """
  assert _bridge_discovery.discovery_folder() == folder
  assert folder.is_dir()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX modes only")
def test_folder_and_file_are_private(folder):
  """Only the user can open the folder and read the file.

  Args:
    folder: The overridden discovery folder.
  """
  tmp_path_to_file = _bridge_discovery.write_instance(
      _info(os.getpid(), 1.0)
  )
  assert stat.S_IMODE(folder.stat().st_mode) == 0o700
  assert stat.S_IMODE(tmp_path_to_file.stat().st_mode) == 0o600


def test_write_and_remove_instance(folder):
  """A written instance is listed until it is removed.

  Args:
    folder: The overridden discovery folder.
  """
  _bridge_discovery.write_instance(_info(os.getpid(), 1.0))
  assert _pids() == [os.getpid()]
  _bridge_discovery.remove_instance(os.getpid())
  assert _bridge_discovery.list_instances() == []


def test_list_instances_newest_first(folder):
  """Live instances are listed newest first.

  Args:
    folder: The overridden discovery folder.
  """
  tmp_child = subprocess.Popen(
      [sys.executable, "-c", "import time; time.sleep(30)"]
  )
  try:
    _bridge_discovery.write_instance(_info(os.getpid(), 1.0))
    _bridge_discovery.write_instance(_info(tmp_child.pid, 2.0))
    assert _pids() == [tmp_child.pid, os.getpid()]
  finally:
    tmp_child.kill()
    tmp_child.wait()


def test_list_instances_prunes_dead_pid(folder):
  """The file of an ended process is deleted and not listed.

  Args:
    folder: The overridden discovery folder.
  """
  tmp_pid = _dead_pid()
  tmp_path_to_file = _bridge_discovery.write_instance(_info(tmp_pid, 1.0))
  assert _bridge_discovery.list_instances() == []
  assert not tmp_path_to_file.exists()


def test_list_instances_skips_corrupt_file(folder):
  """A file that holds no instance is skipped.

  Args:
    folder: The overridden discovery folder.
  """
  _bridge_discovery.write_instance(_info(os.getpid(), 1.0))
  (folder / "999.json").write_text("{not json")
  (folder / "998.json").write_text(json.dumps(["a list"]))
  assert _pids() == [os.getpid()]


def test_new_token_is_long_and_fresh():
  """Each token is new and long enough not to be guessed."""
  tmp_first = _bridge_discovery.new_token()
  assert len(tmp_first) >= 40
  assert tmp_first != _bridge_discovery.new_token()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux")
def test_linux_folder_uses_runtime_dir(monkeypatch, tmp_path):
  """On Linux the folder lies in the user's runtime folder.

  Args:
    monkeypatch: Sets the environment.
    tmp_path: The test's temporary folder.
  """
  monkeypatch.delenv(_bridge_discovery.ENVIRONMENT_VARIABLE, raising=False)
  monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
  assert _bridge_discovery.discovery_folder() == tmp_path / "pymol-plus"
