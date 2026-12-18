# SPDX-License-Identifier: BSD-3-Clause
"""How the bridge runs one request in PyMOL: lock, output and timeout.

A request runs on its own worker thread while that thread holds PyMOL's
API lock, as PyMOL's own threads and plugins do, so the thread that waits
for it (and in the app, the GUI) stays free. Its output is collected in
one of two ways:

- ``"queue"``: in the app, PyMOL queues all its output, Python's
  included (``sys.stdout`` is PyMOL's ``pcatch`` there), for the GUI's
  output panel. The worker takes the queue's lines itself while it holds
  the lock: those queued before the request belong to the user and are
  kept for the panel; those queued during it are the request's. The lock
  keeps the user's typed commands out in between.
- ``"fd"``: in a headless PyMOL nothing is queued and PyMOL's C layer
  prints to file descriptor 1. The worker points descriptors 1 and 2, and
  ``sys.stdout`` and ``sys.stderr``, at one temporary file for the
  request, so all output keeps its order. Only the worker may print then,
  which holds in the headless child.

A request that outlives its timeout is stopped in steps: PyMOL's C
interrupt flag ends ray tracing and other C work, then an exception raised
in the worker thread ends Python code. A blocking call that neither
reaches, such as a shell command or a single long ``time.sleep``, keeps
running; it is reported as still running and holds the lock until it ends.
"""

from __future__ import annotations

import base64
import ctypes
import dataclasses
import functools
import io
import os
import sys
import tempfile
import threading
import traceback
from collections.abc import Callable
from collections.abc import Mapping
from typing import Literal

FeedbackMode = Literal["queue", "fd"]
"""How a PyMOL hands out its output; see the module's description."""

ToolResult = tuple[object, "bytes | None"]
"""What an operation returns: a value for JSON, and a PNG image or None."""

INTERRUPT_GRACE = 2.0
"""Seconds a timed-out request gets to end after PyMOL's interrupt."""

EXCEPTION_GRACE = 5.0
"""Seconds it then gets to end after the exception raised in its thread."""


@dataclasses.dataclass
class Outcome:
  """What one request gave.

  Attributes:
    ok: Whether it ran to the end without an error.
    output: Everything it printed, PyMOL's output included.
    value: The operation's value, or None.
    image_png: The operation's PNG image, or None.
    error: The error's type and message, or None.
    timed_out: Whether it outlived its timeout.
    still_running: Whether it still runs after being stopped.
  """

  ok: bool
  output: str = ""
  value: object = None
  image_png: bytes | None = None
  error: str | None = None
  timed_out: bool = False
  still_running: bool = False

  def to_message(self, request_id: object) -> dict[str, object]:
    """Makes the result message that carries this outcome to the client.

    Args:
      request_id: The id of the request it answers.

    Returns:
      The message; the image travels as base64 text.
    """
    tmp_message = dataclasses.asdict(self)
    tmp_image = tmp_message.pop("image_png")
    tmp_message["image_png_base64"] = (
        base64.b64encode(tmp_image).decode("ascii") if tmp_image else None
    )
    return {"type": "result", "id": request_id, **tmp_message}

  @classmethod
  def from_message(cls, message: Mapping[str, object]) -> Outcome:
    """Reads an outcome from its result message.

    Args:
      message: The result message.

    Returns:
      The outcome.
    """
    tmp_image = message.get("image_png_base64")
    return cls(
        ok=bool(message.get("ok")),
        output=str(message.get("output") or ""),
        value=message.get("value"),
        image_png=base64.b64decode(tmp_image) if tmp_image else None,
        error=message.get("error"),
        timed_out=bool(message.get("timed_out")),
        still_running=bool(message.get("still_running")),
    )


class _Request:
  """One request's state, shared by the worker and the waiting thread."""

  def __init__(self) -> None:
    """Starts with no outcome and not stopped."""
    self.outcome: Outcome | None = None
    """The worker's outcome, once it has ended."""

    self.stopped = threading.Event()
    """Set once PyMOL's interrupt flag was raised for this request."""

    self.lock = threading.Lock()
    """Protects transition into cleanup so async TimeoutError cannot race."""

    self.in_cleanup = False
    """Set True once the worker enters cleanup and must not be interrupted."""


_CURRENT_REQUEST = threading.local()
"""Thread-local holding the active ``_Request`` on a worker thread."""


def is_timed_out() -> bool:
  """Tells whether the current worker request has timed out.

  Returns:
    True when the running request's ``stopped`` flag is set.
  """
  tmp_request = getattr(_CURRENT_REQUEST, "request", None)
  return bool(tmp_request is not None and tmp_request.stopped.is_set())


class _GuiCaller:
  """Hands work to the GUI thread with PyMOL's API lock let go.

  PyMOL's Qt GUI puts a caller at ``cmd._call_in_gui_thread`` that runs a
  function on the GUI thread and waits for it; ``png`` without ray,
  ``scene`` and ``draw`` hand their work over that way, and the work takes
  the API lock. A request worker holds that lock for its whole request,
  so it lets go of it, every level, while the GUI thread works, and takes
  it again afterwards. Other threads call through unchanged.
  """

  def __init__(self, call: Callable, lock: object) -> None:
    """Wraps the GUI's caller.

    Args:
      call: The caller PyMOL's GUI installed.
      lock: PyMOL's API lock, a ``threading.RLock``.
    """
    self.call = call
    """The caller PyMOL's GUI installed."""

    self._lock = lock
    """PyMOL's API lock."""

    self.workers: set[int] = set()
    """The idents of the request workers that are running."""

  def __call__(self, function: Callable) -> object:
    """Runs a function on the GUI thread and waits for it.

    The lock is let go and taken back through the ``RLock`` methods that
    ``threading.Condition`` uses, which keep the recursion level.

    Args:
      function: What to run there.

    Returns:
      Its value.
    """
    if (
        threading.get_ident() not in self.workers
        or not self._lock._is_owned()
    ):
      return self.call(function)
    tmp_state = self._lock._release_save()
    try:
      return self.call(function)
    finally:
      self._lock._acquire_restore(tmp_state)


def _gui_caller(cmd_module: object) -> _GuiCaller | None:
  """Puts a ``_GuiCaller`` in front of PyMOL's GUI caller, once.

  Args:
    cmd_module: PyMOL's cmd module.

  Returns:
    The caller, or None when this PyMOL has no GUI caller.
  """
  tmp_call = getattr(cmd_module, "_call_in_gui_thread", None)
  if tmp_call is None or isinstance(tmp_call, _GuiCaller):
    return tmp_call
  tmp_caller = _GuiCaller(tmp_call, cmd_module.lock_api)
  cmd_module._call_in_gui_thread = tmp_caller
  return tmp_caller


class Executor:
  """Runs requests in one PyMOL, one at a time.

  Attributes:
    feedback: How this PyMOL hands out its output.
  """

  def __init__(self, cmd_module: object, feedback: FeedbackMode) -> None:
    """Keeps the PyMOL to run requests in.

    Args:
      cmd_module: PyMOL's ``cmd`` module or an object with its
        ``lock_api``, ``_get_feedback`` and ``interrupt``.
      feedback: How this PyMOL hands out its output.
    """
    self._cmd = cmd_module
    """The PyMOL requests run in."""

    self.feedback = feedback

    self._lines_lock = threading.Lock()
    """Guards the two lists of lines below."""

    self._panel_lines: list[str] = []
    """Lines queued before a request, which belong to the user."""

    self._request_lines: list[str] = []
    """The requests' own lines, not yet shown in the output panel."""

  def run(
      self, operation: Callable[[], ToolResult], timeout: float
  ) -> Outcome:
    """Runs one operation on a worker thread under PyMOL's API lock.

    Args:
      operation: The tool's work; it returns a value and an image.
      timeout: Seconds before the request is stopped.

    Returns:
      What the request gave.
    """
    tmp_request = _Request()
    tmp_thread = threading.Thread(
        target=self._work,
        args=(operation, tmp_request),
        name="pymol3-bridge-request",
        daemon=True,
    )
    tmp_thread.start()
    tmp_thread.join(timeout)
    if not tmp_thread.is_alive() and tmp_request.outcome is not None:
      return tmp_request.outcome
    return self._stop(tmp_thread, tmp_request, timeout)

  def take_lines(self) -> tuple[list[str], list[str]]:
    """Takes the lines for the output panel; each is handed out once.

    Returns:
      The lines that belong to the user, then the requests' own lines,
      each oldest first.
    """
    with self._lines_lock:
      tmp_lines = (self._panel_lines, self._request_lines)
      self._panel_lines = []
      self._request_lines = []
    return tmp_lines

  def _work(
      self, operation: Callable[[], ToolResult], request: _Request
  ) -> None:
    """Runs on the worker thread: lock, capture, operation, outcome.

    In the app (queue mode) the worker lets go of the API lock while the
    GUI thread works for it (``_GuiCaller``).

    Args:
      operation: The tool's work.
      request: Receives the outcome.
    """
    tmp_caller = _gui_caller(self._cmd) if self.feedback == "queue" else None
    if tmp_caller is not None:
      tmp_caller.workers.add(threading.get_ident())
    try:
      self._work_locked(operation, request)
    finally:
      if tmp_caller is not None:
        tmp_caller.workers.discard(threading.get_ident())

  def _work_locked(
      self, operation: Callable[[], ToolResult], request: _Request
  ) -> None:
    """Runs the operation under the API lock and keeps its outcome.

    Args:
      operation: The tool's work.
      request: Receives the outcome.
    """
    tmp_outcome = Outcome(ok=False)
    tmp_output = ""
    _CURRENT_REQUEST.request = request
    try:
      with self._cmd.lock_api:
        tmp_capture = None
        try:
          try:
            if self.feedback == "queue":
              tmp_earlier = self._drain()
              with self._lines_lock:
                self._panel_lines.extend(tmp_earlier)
            else:
              tmp_capture = _FdCapture()
            tmp_value, tmp_image = operation()
            tmp_outcome = Outcome(
                ok=True, value=tmp_value, image_png=tmp_image
            )
          # A tool may fail in any way, and a timeout ends it with the
          # exception raised in this thread; each becomes the request's error.
          except (Exception, SystemExit) as exception:
            tmp_outcome = Outcome(
                ok=False,
                error="".join(
                    traceback.format_exception_only(type(exception), exception)
                ).strip(),
            )
          finally:
            with request.lock:
              request.in_cleanup = True
        except TimeoutError as exception:
          tmp_outcome = Outcome(
              ok=False,
              error=f"TimeoutError: {exception}".rstrip(": "),
          )
        finally:
          if tmp_capture is not None:
            tmp_output = tmp_capture.stop()
          if self.feedback == "queue":
            tmp_lines = self._drain()
            with self._lines_lock:
              self._request_lines.extend(tmp_lines)
            tmp_output = "".join(f"{tmp_line}\n" for tmp_line in tmp_lines)
          if request.stopped.is_set():
            self._clear_interrupt()
    finally:
      _CURRENT_REQUEST.request = None
    tmp_outcome.output = tmp_output
    request.outcome = tmp_outcome

  def _drain(self) -> list[str]:
    """Takes every line PyMOL has queued; the caller holds the lock.

    Returns:
      The lines, oldest first.
    """
    tmp_lines = []
    for tmp_text in self._cmd._get_feedback() or ():
      tmp_lines.extend(str(tmp_text).splitlines())
    return tmp_lines

  def _stop(
      self, thread: threading.Thread, request: _Request, timeout: float
  ) -> Outcome:
    """Stops a request that outlived its timeout, in steps.

    Args:
      thread: The request's worker thread.
      request: The request.
      timeout: The timeout it outlived, for the message.

    Returns:
      The timed-out outcome, with the output collected if it ended.
    """
    request.stopped.set()
    self._cmd.interrupt()
    thread.join(INTERRUPT_GRACE)
    if thread.is_alive():
      with request.lock:
        tmp_should_raise = not request.in_cleanup
      if tmp_should_raise:
        _raise_in_thread(thread, TimeoutError)
      thread.join(EXCEPTION_GRACE)
    tmp_alive = thread.is_alive()
    tmp_message = f"timed out after {timeout:g} s"
    if tmp_alive:
      tmp_message += (
          "; it is still running (a blocking call such as a shell command"
          " cannot be stopped) and holds PyMOL until it ends"
      )
    tmp_output = request.outcome.output if request.outcome else ""
    return Outcome(
        ok=False,
        output=tmp_output,
        error=tmp_message,
        timed_out=True,
        still_running=tmp_alive,
    )

  def _clear_interrupt(self) -> None:
    """Lowers PyMOL's C interrupt flag, which stays up once raised."""
    tmp_extension = getattr(self._cmd, "_cmd", None)
    if tmp_extension is not None:
      tmp_extension.interrupt(self._cmd._COb, 0)


def _raise_in_thread(thread: threading.Thread, error: type) -> None:
  """Raises an exception in another thread at its next Python step.

  It is the only way to end Python code that runs in another thread, such
  as an endless loop; a blocking call in C notices it only once it returns.

  Args:
    thread: The thread.
    error: The exception class to raise there.
  """
  if thread.ident is None:
    return
  ctypes.pythonapi.PyThreadState_SetAsyncExc(
      ctypes.c_ulong(thread.ident), ctypes.py_object(error)
  )


@functools.cache
def _c_fflush() -> Callable[[object], object] | None:
  """Looks up the C library's ``fflush``, once.

  Returns:
    The ``fflush`` function, or None when unavailable.
  """
  try:
    tmp_library = ctypes.CDLL("ucrtbase" if sys.platform == "win32" else None)
    return tmp_library.fflush
  except (OSError, AttributeError):
    return None


def _flush_c_streams() -> None:
  """Writes out the C library's buffered output, PyMOL's included."""
  tmp_fflush = _c_fflush()
  if tmp_fflush is not None:
    tmp_fflush(None)


class _FdCapture:
  """Points file descriptors 1 and 2 and Python's streams at one file."""

  def __init__(self) -> None:
    """Starts capturing; ``stop`` ends it and gives the text."""
    sys.stdout.flush()
    sys.stderr.flush()
    _flush_c_streams()
    self._file = tempfile.TemporaryFile()
    """The file all output goes to."""

    self._saved = (os.dup(1), os.dup(2))
    """Duplicates of the descriptors 1 and 2 as they were."""

    self._streams = (sys.stdout, sys.stderr)
    """Python's streams as they were."""

    os.dup2(self._file.fileno(), 1)
    os.dup2(self._file.fileno(), 2)
    self._text = io.TextIOWrapper(
        os.fdopen(os.dup(1), "wb"),
        encoding="utf-8",
        errors="replace",
        newline="\n",
        write_through=True,
    )
    """Python's streams for the request; they share the file's offset."""

    sys.stdout = sys.stderr = self._text

  def stop(self) -> str:
    """Ends capturing and restores everything.

    Returns:
      The output, in the order it was written, with plain LF line ends:
      on Windows the C runtime writes CRLF to the descriptors.
    """
    self._text.flush()
    _flush_c_streams()
    sys.stdout, sys.stderr = self._streams
    os.dup2(self._saved[0], 1)
    os.dup2(self._saved[1], 2)
    os.close(self._saved[0])
    os.close(self._saved[1])
    self._text.close()
    self._file.seek(0)
    tmp_data = self._file.read()
    self._file.close()
    return tmp_data.decode("utf-8", errors="replace").replace("\r\n", "\n")
