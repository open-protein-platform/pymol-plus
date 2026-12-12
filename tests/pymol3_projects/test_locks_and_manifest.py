# SPDX-License-Identifier: BSD-3-Clause
"""Tests for per-chat lock files and atomic project manifests."""

import ctypes
import json
import os
import pathlib
import socket
import sys

import pytest

from pymol3._projects import locks
from pymol3._projects import manifest


def test_acquire_refresh_and_release_lock(tmp_path: pathlib.Path):
  """Lock can be acquired, refreshed by owner, and blocks another owner.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_project = tmp_path / "Kinase"
  tmp_project.mkdir()
  tmp_lock_path = locks.acquire_lock(
      tmp_project, "chat-1", "owner-a", now=100.0
  )
  assert tmp_lock_path.is_file()
  assert locks.is_locked_by_other(tmp_project, "chat-1", "owner-b", now=110.0)
  assert not locks.is_locked_by_other(
      tmp_project, "chat-1", "owner-a", now=110.0
  )
  with pytest.raises(locks.ChatLockError):
    locks.acquire_lock(tmp_project, "chat-1", "owner-b", now=110.0)

  locks.refresh_lock(tmp_project, "chat-1", "owner-a", now=180.0)
  assert locks.is_locked_by_other(tmp_project, "chat-1", "owner-b", now=220.0)

  locks.release_lock(tmp_project, "chat-1", "owner-b")
  assert tmp_lock_path.is_file()
  locks.release_lock(tmp_project, "chat-1", "owner-a")
  assert not tmp_lock_path.exists()


def test_stale_lock_from_expired_heartbeat_is_cleared(tmp_path: pathlib.Path):
  """Expired heartbeat locks are cleared so another window can open the chat.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_project = tmp_path / "Kinase"
  tmp_project.mkdir()
  locks.acquire_lock(tmp_project, "chat-1", "owner-a", now=100.0)
  tmp_now = 100.0 + locks.LOCK_STALE_SECONDS + 1.0
  assert not locks.is_locked_by_other(
      tmp_project, "chat-1", "owner-b", now=tmp_now
  )
  locks.acquire_lock(tmp_project, "chat-1", "owner-b", now=tmp_now)
  assert locks.is_locked_by_other(tmp_project, "chat-1", "owner-a", now=tmp_now)


def test_stale_lock_from_dead_pid_and_corrupt_json_is_cleared(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
):
  """Dead-PID locks on the same host and corrupt JSON files are cleared.

  Args:
    tmp_path: Pytest temporary directory.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_project = tmp_path / "Kinase"
  tmp_locks_dir = tmp_project / locks.LOCKS_DIR_NAME
  tmp_locks_dir.mkdir(parents=True)
  tmp_lock_file = tmp_locks_dir / "chat-dead.lock"
  tmp_lock_file.write_text(
      json.dumps(
          {
              "pid": 999999,
              "hostname": socket.gethostname(),
              "owner_id": "dead-owner",
              "started_at": 100.0,
              "heartbeat": 100.0,
          }
      ),
      encoding="utf-8",
  )
  monkeypatch.setattr(locks, "is_pid_alive", lambda pid: pid != 999999)
  assert not locks.is_locked_by_other(
      tmp_project, "chat-dead", "live-owner", now=105.0
  )
  locks.acquire_lock(tmp_project, "chat-dead", "live-owner", now=105.0)
  assert locks.is_locked_by_other(
      tmp_project, "chat-dead", "dead-owner", now=105.0
  )

  tmp_corrupt_file = tmp_locks_dir / "chat-corrupt.lock"
  tmp_corrupt_file.write_text("{not valid json", encoding="utf-8")
  locks.acquire_lock(tmp_project, "chat-corrupt", "live-owner", now=105.0)
  assert locks.is_locked_by_other(
      tmp_project, "chat-corrupt", "other", now=105.0
  )


def test_any_locked_by_other_scans_library_projects(tmp_path: pathlib.Path):
  """Scanning the library detects whether another process holds any chat lock.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_project = tmp_path / "Unsorted"
  tmp_project.mkdir()
  assert not locks.any_locked_by_other(tmp_path, "owner-b", now=100.0)
  locks.acquire_lock(tmp_project, "chat-1", "owner-a", now=100.0)
  assert locks.any_locked_by_other(tmp_path, "owner-b", now=110.0)
  assert not locks.any_locked_by_other(tmp_path, "owner-a", now=110.0)


def test_manifest_round_trip_and_newest_first_order(tmp_path: pathlib.Path):
  """Writing and reading project.json preserves fields and sorts newest first.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_project = tmp_path / "Kinase study"
  tmp_project.mkdir()
  tmp_old = manifest.ChatRecord(
      chat_id="c1",
      title="Initial",
      file="Initial.pse",
      created="2026-11-01T10:00:00+00:00",
      modified="2026-11-01T10:00:00+00:00",
  )
  tmp_new = manifest.ChatRecord(
      chat_id="c2",
      title="Docked",
      file="Docked.pse",
      created="2026-11-02T10:00:00+00:00",
      modified="2026-11-03T10:00:00+00:00",
      forked_from="c1",
  )
  tmp_record = manifest.ProjectRecord(
      project_id="p1",
      title="Kinase study",
      folder="Kinase study",
      created="2026-11-01T09:00:00+00:00",
      modified="2026-11-03T10:00:00+00:00",
      last_opened_chat_id="c2",
      chats=[tmp_old, tmp_new],
  )
  manifest.write_project_manifest(tmp_project, tmp_record)
  tmp_loaded = manifest.read_project_manifest(tmp_project)
  assert tmp_loaded.project_id == "p1"
  assert tmp_loaded.last_opened_chat_id == "c2"
  assert [tmp_chat.chat_id for tmp_chat in tmp_loaded.chats] == ["c2", "c1"]
  assert tmp_loaded.chats[0].forked_from == "c1"


def test_manifest_reconciles_external_pse_files(tmp_path: pathlib.Path):
  """Session files present in sessions/ without manifest entries are adopted.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_project = tmp_path / "Imported"
  tmp_sessions = tmp_project / manifest.SESSIONS_DIR_NAME
  tmp_sessions.mkdir(parents=True)
  (tmp_sessions / "Ligand.pse").write_bytes(b"pse-bytes")
  tmp_loaded = manifest.read_project_manifest(tmp_project)
  assert tmp_loaded.title == "Imported"
  assert len(tmp_loaded.chats) == 1
  assert tmp_loaded.chats[0].file == "Ligand.pse"
  assert tmp_loaded.chats[0].title == "Ligand"


def test_library_state_round_trip(tmp_path: pathlib.Path):
  """Last-opened project and chat ids round-trip cleanly via library state.

  Args:
    tmp_path: Pytest temporary directory.
  """
  assert manifest.read_library_state(tmp_path) == (None, None)
  manifest.write_library_state(tmp_path, "proj-1", "chat-9")
  assert manifest.read_library_state(tmp_path) == ("proj-1", "chat-9")
  assert os.path.isfile(tmp_path / manifest.LIBRARY_STATE_FILENAME)


def test_win32_is_pid_alive_uses_use_last_error_windll(
    monkeypatch: pytest.MonkeyPatch,
):
  """Windows PID check uses WinDLL(..., use_last_error=True) for error code.

  Args:
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_calls: list[tuple[str, bool]] = []
  tmp_last_error = [5]

  class _FakeKernel32:
    """Stub kernel32 WinDLL recording OpenProcess calls."""

    @staticmethod
    def OpenProcess(access: int, inherit: bool, pid: int) -> int:
      """Simulates access denied or invalid parameter on OpenProcess.

      Args:
        access: Requested access mask.
        inherit: Handle inheritance flag.
        pid: Process id.

      Returns:
        Zero handle to trigger last-error check.
      """
      return 0

  def _fake_windll(name: str, use_last_error: bool = False):
    """Records WinDLL options and returns fake kernel32.

    Args:
      name: DLL name.
      use_last_error: Whether ctypes captures Win32 GetLastError.

    Returns:
      Stub kernel32 object.
    """
    tmp_calls.append((name, use_last_error))
    return _FakeKernel32

  monkeypatch.setattr(sys, "platform", "win32")
  monkeypatch.setattr(locks, "_KERNEL32_CACHE", None)
  monkeypatch.setattr(ctypes, "WinDLL", _fake_windll, raising=False)
  monkeypatch.setattr(
      ctypes, "get_last_error", lambda: tmp_last_error[0], raising=False
  )
  assert locks.is_pid_alive(1234) is True
  tmp_last_error[0] = 87
  assert locks.is_pid_alive(1234) is False
  assert tmp_calls == [("kernel32", True)]
