# SPDX-License-Identifier: BSD-3-Clause
"""Tests of how the bridge runs one request: lock, output and timeout."""

import os
import threading
import time

import pytest

from pymol import cmd
from pymol3 import _bridge_exec
from pymol3 import _bridge_tools


class _QueueCmd:
  """Stands in for PyMOL's cmd in the app, where feedback is queued.

  Each call of ``_get_feedback`` hands out the next scripted batch.
  """

  def __init__(self, batches: list) -> None:
    """Keeps the batches of feedback lines to hand out.

    Args:
      batches: The lists of lines, one per call; then empty lists.
    """
    self.lock_api = threading.RLock()
    """The API lock, as PyMOL's."""

    self.batches = list(batches)
    """The batches still to hand out."""

    self.interrupted = []
    """Receives each interrupt call."""

  def _get_feedback(self) -> list:
    """Hands out the next batch of feedback lines.

    Returns:
      The lines.
    """
    return self.batches.pop(0) if self.batches else []

  def interrupt(self) -> None:
    """Notes an interrupt."""
    self.interrupted.append(True)


def _queue_executor(batches: list) -> _bridge_exec.Executor:
  """Makes an executor over scripted feedback batches.

  Args:
    batches: The batches of feedback lines.

  Returns:
    The executor.
  """
  return _bridge_exec.Executor(_QueueCmd(batches), "queue")


@pytest.fixture
def executor():
  """Gives an executor on the test's headless PyMOL, empty and reset.

  Returns:
    The executor.
  """
  cmd.reinitialize()
  return _bridge_exec.Executor(cmd, "fd")


def test_run_returns_value_and_python_output(executor):
  """A request's printed text and its value come back.

  Args:
    executor: The executor on headless PyMOL.
  """

  def tmp_operation():
    """Prints and returns as a tool does.

    Returns:
      The value and no image.
    """
    print("hi")
    return 42, None

  tmp_outcome = executor.run(tmp_operation, 10.0)
  assert tmp_outcome.ok
  assert tmp_outcome.output == "hi\n"
  assert tmp_outcome.value == 42
  assert tmp_outcome.image_png is None


def test_run_gives_output_with_plain_line_ends(executor):
  """Windows' CRLF line ends, from C or Python, come back as plain LF.

  Args:
    executor: The executor on headless PyMOL.
  """

  def tmp_operation():
    """Writes CRLF lines below Python, as the Windows C runtime does.

    Returns:
      No value and no image.
    """
    os.write(1, b"from C\r\n")
    return None, None

  tmp_outcome = executor.run(tmp_operation, 10.0)
  assert tmp_outcome.output == "from C\n"


def test_run_reports_exception_text(executor):
  """An exception becomes an error with its type and message.

  Args:
    executor: The executor on headless PyMOL.
  """

  def tmp_operation():
    """Fails as a broken tool call does.

    Raises:
      ValueError: Always.
    """
    raise ValueError("no such object 'x'")

  tmp_outcome = executor.run(tmp_operation, 10.0)
  assert not tmp_outcome.ok
  assert "ValueError" in tmp_outcome.error
  assert "no such object 'x'" in tmp_outcome.error


def test_fd_mode_captures_c_output(executor):
  """PyMOL's own C output of a headless request is captured.

  Args:
    executor: The executor on headless PyMOL.
  """

  def tmp_operation():
    """Makes PyMOL's C layer print.

    Returns:
      No value and no image.
    """
    cmd.fragment("ala")
    cmd.count_atoms("all", quiet=0)
    return None, None

  tmp_outcome = executor.run(tmp_operation, 10.0)
  assert "count_atoms: 10 atoms" in tmp_outcome.output


def test_capture_excludes_lines_queued_before_request():
  """Lines queued before the request go to the panel, not the result."""
  tmp_executor = _queue_executor([["user line"], ["request line"]])
  tmp_outcome = tmp_executor.run(lambda: (None, None), 10.0)
  assert tmp_outcome.output == "request line\n"
  assert tmp_executor.take_lines() == (["user line"], ["request line"])
  assert tmp_executor.take_lines() == ([], [])


def test_request_lines_handed_to_panel_once():
  """The request's own lines are handed to the output panel once."""
  tmp_executor = _queue_executor([[], ["PyMOL>color red", "done"]])
  tmp_executor.run(lambda: (None, None), 10.0)
  assert tmp_executor.take_lines() == ([], ["PyMOL>color red", "done"])
  assert tmp_executor.take_lines() == ([], [])


def test_run_holds_api_lock():
  """The operation runs while its thread holds PyMOL's API lock."""
  tmp_cmd = _QueueCmd([])
  tmp_executor = _bridge_exec.Executor(tmp_cmd, "queue")
  tmp_held = []

  def tmp_operation():
    """Notes whether another thread could take the lock now.

    Returns:
      No value and no image.
    """
    tmp_result = []
    tmp_thread = threading.Thread(
        target=lambda: tmp_result.append(tmp_cmd.lock_api.acquire(False))
    )
    tmp_thread.start()
    tmp_thread.join()
    tmp_held.append(not tmp_result[0])
    return None, None

  tmp_executor.run(tmp_operation, 10.0)
  assert tmp_held == [True]
  assert tmp_cmd.lock_api.acquire(False)
  tmp_cmd.lock_api.release()


def _busy_loop():
  """Loops forever in Python, as an endless script does.

  Returns:
    Never.
  """
  while True:
    pass


def test_timeout_python_loop(executor, monkeypatch):
  """An endless Python loop ends at the timeout; the next request runs.

  Args:
    executor: The executor on headless PyMOL.
    monkeypatch: Shortens the wait after PyMOL's interrupt, which a
      Python loop ignores.
  """
  monkeypatch.setattr(_bridge_exec, "INTERRUPT_GRACE", 0.1)
  tmp_outcome = executor.run(_busy_loop, 0.5)
  assert tmp_outcome.timed_out
  assert not tmp_outcome.still_running
  assert not tmp_outcome.ok
  assert executor.run(lambda: (1, None), 10.0).value == 1


def test_timeout_sleep_loop(executor, monkeypatch):
  """A script that sleeps in steps ends at the timeout.

  Args:
    executor: The executor on headless PyMOL.
    monkeypatch: Shortens the wait after PyMOL's interrupt, which a
      Python loop ignores.
  """
  monkeypatch.setattr(_bridge_exec, "INTERRUPT_GRACE", 0.1)

  def tmp_operation():
    """Waits in short sleeps, as polling scripts do.

    Returns:
      Never in time.
    """
    for _ in range(6000):
      time.sleep(0.1)
    return None, None

  tmp_start = time.monotonic()
  tmp_outcome = executor.run(tmp_operation, 0.5)
  assert tmp_outcome.timed_out
  assert not tmp_outcome.still_running
  assert time.monotonic() - tmp_start < 10


def test_timeout_blocking_call_reported_still_running(executor, monkeypatch):
  """One long blocking call cannot be stopped and is reported running.

  Args:
    executor: The executor on headless PyMOL.
    monkeypatch: Shortens the grace periods.
  """
  monkeypatch.setattr(_bridge_exec, "INTERRUPT_GRACE", 0.1)
  monkeypatch.setattr(_bridge_exec, "EXCEPTION_GRACE", 0.1)
  # One wait in C, which neither the interrupt nor the exception ends.
  tmp_release = threading.Event()
  tmp_outcome = executor.run(lambda: (tmp_release.wait(30), None), 0.2)
  assert tmp_outcome.timed_out
  assert tmp_outcome.still_running
  assert "still running" in tmp_outcome.error
  # The wait holds PyMOL's lock until it ends; end it and wait for that.
  tmp_release.set()
  assert cmd.lock_api.acquire(timeout=15)
  cmd.lock_api.release()


def test_timeout_ray_interrupts(executor):
  """A long ray trace is interrupted, and the next one is not.

  Args:
    executor: The executor on headless PyMOL.
  """
  cmd.fragment("trp")
  cmd.show_as("surface")
  cmd.set("antialias", 2)
  tmp_start = time.monotonic()
  tmp_outcome = executor.run(lambda: (cmd.ray(8000, 8000), None), 0.5)
  assert tmp_outcome.timed_out
  assert time.monotonic() - tmp_start < 10

  def tmp_small_ray():
    """Ray-traces a small image and times it.

    Returns:
      The seconds the ray trace took, and no image.
    """
    tmp_ray_start = time.monotonic()
    cmd.ray(600, 600)
    return time.monotonic() - tmp_ray_start, None

  assert executor.run(tmp_small_ray, 60.0).value > 0.05


def test_timeout_interrupts_queue_mode_cmd(monkeypatch):
  """A timed-out request interrupts PyMOL's C work first.

  Args:
    monkeypatch: Shortens the wait after the interrupt.
  """
  monkeypatch.setattr(_bridge_exec, "INTERRUPT_GRACE", 0.1)
  tmp_cmd = _QueueCmd([])
  tmp_executor = _bridge_exec.Executor(tmp_cmd, "queue")
  tmp_outcome = tmp_executor.run(_busy_loop, 0.3)
  assert tmp_outcome.timed_out
  assert tmp_cmd.interrupted


class _FakeGuiThread:
  """Runs handed-over functions on its own thread, as Qt's GUI thread does.

  It stands in for ``MainThreadCaller``, which PyMOL's Qt GUI puts at
  ``cmd._call_in_gui_thread``: the caller waits until the function ran.
  """

  def __init__(self) -> None:
    """Starts the thread, which waits for functions."""
    self._tasks = []
    """The functions handed over, with the event that reports each done."""

    self._ready = threading.Condition()
    """Wakes the thread for a new function."""

    self._thread = threading.Thread(
        target=self._loop, name="fake-gui", daemon=True
    )
    """The thread that runs the functions."""
    self._thread.start()

  def call(self, function):
    """Runs a function on the fake GUI thread and waits for it.

    Args:
      function: What to run there.

    Returns:
      Its value.
    """
    tmp_done = threading.Event()
    tmp_result = []
    with self._ready:
      self._tasks.append((function, tmp_result, tmp_done))
      self._ready.notify()
    tmp_done.wait()
    return tmp_result[0]

  def _loop(self) -> None:
    """Runs the handed-over functions, one after the other."""
    while True:
      with self._ready:
        self._ready.wait_for(lambda: self._tasks)
        tmp_function, tmp_result, tmp_done = self._tasks.pop(0)
      tmp_result.append(tmp_function())
      tmp_done.set()


def test_gui_thread_command_finishes_in_queue_mode(monkeypatch):
  """A command that hands its work to the GUI thread, as scene and png do in
  the app, finishes: the request lets go of PyMOL's API lock meanwhile.

  Args:
    monkeypatch: Wires cmd to a fake GUI thread as PyMOL's Qt GUI does.
  """
  cmd.reinitialize()
  tmp_gui = _FakeGuiThread()
  monkeypatch.setattr(cmd, "_call_in_gui_thread", tmp_gui.call)
  monkeypatch.setattr(
      cmd,
      "_call_with_opengl_context",
      lambda function: cmd._call_in_gui_thread(function),
  )
  tmp_executor = _bridge_exec.Executor(cmd, "queue")

  tmp_outcome = tmp_executor.run(
      lambda: _bridge_tools.run_pymol(cmd, {"lines": "scene first, store"}),
      10,
  )

  assert tmp_outcome.ok, tmp_outcome.error
  assert "first" in cmd.get_scene_list()


def test_stop_does_not_raise_async_exception_during_cleanup(monkeypatch):
  """_stop skips _raise_in_thread once the worker has entered cleanup.

  Args:
    monkeypatch: Records ``_raise_in_thread`` calls.
  """
  tmp_raised = []
  monkeypatch.setattr(
      _bridge_exec,
      "_raise_in_thread",
      lambda thread, error: tmp_raised.append((thread, error)),
  )
  tmp_executor = _bridge_exec.Executor(cmd, "fd")
  tmp_request = _bridge_exec._Request()
  tmp_request.in_cleanup = True
  tmp_gate = threading.Event()
  tmp_worker = threading.Thread(target=lambda: tmp_gate.wait(2.0), daemon=True)
  tmp_worker.start()
  try:
    monkeypatch.setattr(_bridge_exec, "INTERRUPT_GRACE", 0.01)
    monkeypatch.setattr(_bridge_exec, "EXCEPTION_GRACE", 0.01)
    tmp_outcome = tmp_executor._stop(tmp_worker, tmp_request, 0.1)
    assert tmp_outcome.timed_out
    assert tmp_raised == []
  finally:
    tmp_gate.set()
    tmp_worker.join(2.0)
    tmp_executor._clear_interrupt()
