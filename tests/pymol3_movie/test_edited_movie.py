# SPDX-License-Identifier: BSD-3-Clause
"""Integration tests for distribution/edited movie export and About dialog."""

from __future__ import annotations

import importlib
import importlib.util
import pathlib
import struct
import subprocess
import sys
import types

import pytest

import pymol
import pymol.movie
from pymol3 import movie as pymol3_movie
from tests.pymol3_ui import qt_binding

_EDITED_ROOT = (
  pathlib.Path(__file__).resolve().parents[2] / "distribution" / "edited"
)
"""Root directory holding the edited PyMOL overlay files."""


def _qt():
  """Imports the Qt binding lazily for GUI tests only.

  Returns:
    The pymol.Qt module.
  """
  return qt_binding.import_qt()


def _load_edited(module_name: str, relative_path: str):
  """Loads one overlay module from distribution/edited/ by file path.

  Args:
    module_name: Target Python module name (supports package relative imports).
    relative_path: Path relative to distribution/edited/.

  Returns:
    Loaded module object.
  """
  tmp_path = _EDITED_ROOT / relative_path
  if not tmp_path.is_file():
    raise FileNotFoundError(tmp_path)
  tmp_spec = importlib.util.spec_from_file_location(module_name, tmp_path)
  assert tmp_spec is not None and tmp_spec.loader is not None
  tmp_module = importlib.util.module_from_spec(tmp_spec)
  tmp_previous = sys.modules.get(module_name)
  sys.modules[module_name] = tmp_module
  try:
    tmp_spec.loader.exec_module(tmp_module)
  finally:
    if tmp_previous is not None:
      sys.modules[module_name] = tmp_previous
    else:
      sys.modules.pop(module_name, None)
  return tmp_module


def test_edited_file_dialogs_delegates_to_movie_export_dialog(
  monkeypatch: pytest.MonkeyPatch,
) -> None:
  """file_save_mpeg delegates directly to pymol3._movie_dialog.

  Args:
    monkeypatch: Pytest fixture for patching.
  """
  tmp_movie_dialog = importlib.import_module("pymol3._movie_dialog")

  tmp_dialogs = _load_edited(
    "pmg_qt._test_file_dialogs", "pmg_qt/file_dialogs.py"
  )
  tmp_calls: list[tuple[object, str | None]] = []
  monkeypatch.setattr(
    tmp_movie_dialog,
    "show_movie_export_dialog",
    lambda parent, preselect=None: (
      tmp_calls.append((parent, preselect)) or "dialog"
    ),
  )
  tmp_parent = object()
  assert tmp_dialogs.file_save_mpeg(tmp_parent) == "dialog"
  assert tmp_dialogs.file_save_mpeg(tmp_parent, "mov") == "dialog"
  assert tmp_dialogs.file_save_mpeg(tmp_parent, "png") == "dialog"
  assert tmp_calls == [
      (tmp_parent, None),
      (tmp_parent, "mov"),
      (tmp_parent, "png"),
  ]


def test_edited_movie_produce_headless_errors_without_asking(
  monkeypatch: pytest.MonkeyPatch,
  tmp_path: pathlib.Path,
) -> None:
  """Headless movie.produce raises CmdException without touching Qt.

  Args:
    monkeypatch: Pytest fixture for patching.
    tmp_path: Per-test temporary directory.
  """
  tmp_edited_movie = _load_edited("pymol.movie", "pymol/movie.py")
  monkeypatch.setattr(
    tmp_edited_movie, "find_exe", lambda exe: "/app/ffmpeg/ffmpeg"
  )
  monkeypatch.setattr(
    pymol3_movie, "bundled_ffmpeg_path", lambda: "/app/ffmpeg/ffmpeg"
  )
  monkeypatch.setattr(
    pymol3_movie, "list_ffmpeg_encoders", lambda path: {"libopenh264"}
  )
  monkeypatch.setattr(pymol3_movie.sys, "platform", "linux")

  tmp_fake_cmd = types.SimpleNamespace(
    get_setting_int=lambda name: 90,
    get_viewport=lambda: (640, 480),
  )
  with pytest.raises(pymol.CmdException, match="enable_openh264"):
    tmp_edited_movie.produce(
      str(tmp_path / "out.mp4"), encoder="ffmpeg", _self=tmp_fake_cmd
    )


def test_edited_movie_encode_uses_h264_args_and_formats_error(
  monkeypatch: pytest.MonkeyPatch,
  tmp_path: pathlib.Path,
  capsys: pytest.CaptureFixture[str],
) -> None:
  """_encode passes H.264 args + env and formats non-zero failures clearly.

  Args:
    monkeypatch: Pytest fixture for patching.
    tmp_path: Per-test temporary directory.
    capsys: Pytest stdout/stderr capture fixture.
  """
  tmp_edited_movie = _load_edited("pymol.movie", "pymol/movie.py")
  tmp_work = tmp_path / "frames"
  tmp_work.mkdir()
  (tmp_work / "mov0001.png").write_bytes(b"png")
  tmp_out = tmp_path / "out.mp4"

  monkeypatch.setattr(
    tmp_edited_movie, "find_exe", lambda exe: "/app/ffmpeg/ffmpeg"
  )
  monkeypatch.setattr(
    pymol3_movie, "bundled_ffmpeg_path", lambda: "/app/ffmpeg/ffmpeg"
  )
  monkeypatch.setattr(
    pymol3_movie,
    "select_h264_encoder",
    lambda first, bundled=None, platform=None: pymol3_movie.H264Selection(
      "/app/ffmpeg/ffmpeg",
      "libopenh264",
      {pymol3_movie.OPENH264_ENV_VAR: "/cache/libopenh264.so"},
    ),
  )

  tmp_calls: list[tuple[list[str], dict[str, str] | None]] = []

  class _FakeProcess:
    """Stub Popen recording argv and env while returning failure."""

    def __init__(
      self,
      args,
      stderr=None,
      env=None,
      creationflags: int = 0,
    ):
      """Records the spawned command and sets a non-zero exit code.

      Args:
        args: Argument vector passed to ffmpeg.
        stderr: Ignored stderr stream configuration.
        env: Process environment mapping passed to Popen.
        creationflags: Optional Windows subprocess creation flags.
      """
      del stderr, creationflags
      tmp_calls.append((list(args), env))
      self.returncode = 1
      """Dummy exit status returned to _encode."""

    def communicate(self):
      """Returns canned libopenh264 failure stderr without blocking.

      Returns:
        A (None, stderr_bytes) tuple matching Popen.communicate.
      """
      return (None, b"[libopenh264] encoder init failed\n")

  monkeypatch.setattr(subprocess, "Popen", _FakeProcess)
  tmp_fake_cmd = types.SimpleNamespace(
    sync=lambda: None,
    count_frames=lambda: 1,
    get_modal_draw=lambda: False,
    DEFAULT_SUCCESS=0,
    DEFAULT_ERROR=-1,
    get_setting_float=lambda name: 30.0,
    unset=lambda name: None,
  )
  tmp_edited_movie._encode(
    str(tmp_out),
    1,
    1,
    1,
    "ffmpeg",
    str(tmp_work),
    "mov",
    ".png",
    90,
    1,
    _self=tmp_fake_cmd,
  )
  assert len(tmp_calls) == 1
  tmp_argv, tmp_env = tmp_calls[0]
  assert "-c:v" in tmp_argv and "libopenh264" in tmp_argv
  assert "-pix_fmt" in tmp_argv and "yuv420p" in tmp_argv
  assert "+faststart" in tmp_argv
  assert tmp_env is not None
  assert tmp_env[pymol3_movie.OPENH264_ENV_VAR] == "/cache/libopenh264.so"
  tmp_captured = capsys.readouterr().out
  assert "libopenh264" in tmp_captured
  assert "encoder init failed" in tmp_captured


def test_edited_movie_markers_odd_clamping_png_and_gui_error(
  qt_app,
  monkeypatch: pytest.MonkeyPatch,
  tmp_path: pathlib.Path,
) -> None:
  """Edited movie.py marks clamping edits, clamps >=2, parses PNG, pops GUI.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture for patching.
    tmp_path: Per-test temporary directory.
  """
  del qt_app
  tmp_source = (_EDITED_ROOT / "pymol" / "movie.py").read_text(encoding="utf-8")
  tmp_index = tmp_source.index(
    "splitext[1].lower() in ('.mp4', '.mov', '.webm')"
  )
  tmp_before = tmp_source[:tmp_index]
  assert tmp_before.rfind("# BEGIN EDITED CODE SEGMENT") > tmp_before.rfind(
    "# END EDITED CODE SEGMENT"
  )

  tmp_edited_movie = _load_edited("pymol.movie", "pymol/movie.py")

  # _png_dimensions parses real PNG IHDR and rejects corrupt files.
  tmp_png = tmp_path / "frame.png"
  tmp_png.write_bytes(
    b"\x89PNG\r\n\x1a\n"
    + struct.pack(">I", 13)
    + b"IHDR"
    + struct.pack(">II", 320, 240)
  )
  assert tmp_edited_movie._png_dimensions(str(tmp_png)) == (320, 240)
  assert tmp_edited_movie._png_dimensions(str(tmp_path / "missing.png")) == (
    0,
    0,
  )

  # produce() clamps odd dimensions down to even >= 2 before rendering frames.
  monkeypatch.setattr(
    tmp_edited_movie, "find_exe", lambda exe: "/usr/bin/ffmpeg"
  )
  monkeypatch.setattr(pymol3_movie, "bundled_ffmpeg_path", lambda: None)
  tmp_mpng_sizes: list[tuple[int, int]] = []
  tmp_fake_cmd = types.SimpleNamespace(
    is_string=lambda val: isinstance(val, str),
    get_setting_int=lambda name: 0 if name == "ray_trace_frames" else 90,
    get_setting_boolean=lambda name: False,
    get_viewport=lambda: (640, 480),
    set=lambda *a, **kw: None,
    unset=lambda *a, **kw: None,
    mpng=lambda prefix, first=1, last=-1, preserve=0, modal=0, mode=0,
    quiet=1, width=0, height=0: tmp_mpng_sizes.append((width, height)),
    sync=lambda: None,
    count_frames=lambda: 1,
    get_modal_draw=lambda: False,
    DEFAULT_SUCCESS=0,
    DEFAULT_ERROR=-1,
    get_setting_float=lambda name: 30.0,
  )
  monkeypatch.setattr(tmp_edited_movie, "_encode", lambda *a, **kw: True)
  tmp_edited_movie.produce(
    str(tmp_path / "odd.webm"),
    mode="draw",
    width=101,
    height=99,
    encoder="ffmpeg",
    _self=tmp_fake_cmd,
  )
  tmp_edited_movie.produce(
    str(tmp_path / "tiny.webm"),
    mode="draw",
    width=1,
    height=1,
    encoder="ffmpeg",
    _self=tmp_fake_cmd,
  )
  assert tmp_mpng_sizes == [(100, 98), (2, 2)]

  # _show_gui_encode_error invokes QMessageBox.critical when no_gui is False.
  tmp_qt = _qt()
  tmp_criticals: list[tuple[str, str]] = []
  monkeypatch.setattr(
    tmp_qt.QtWidgets.QMessageBox,
    "critical",
    staticmethod(
      lambda parent, title, text: tmp_criticals.append((title, text))
    ),
  )
  monkeypatch.setattr(pymol.invocation.options, "no_gui", False)
  tmp_gui_cmd = types.SimpleNamespace(
    _call_in_gui_thread=lambda fn: fn(),
  )
  tmp_edited_movie._show_gui_encode_error(tmp_gui_cmd, "encode boom")
  assert tmp_criticals == [("Movie Export Error", "encode boom")]


def test_edited_movie_encode_webm_falls_back_to_bundled_ffmpeg(
  monkeypatch: pytest.MonkeyPatch,
  tmp_path: pathlib.Path,
) -> None:
  """User ffmpeg lacking libvpx-vp9 falls back to bundled ffmpeg for WebM.

  Args:
    monkeypatch: Pytest fixture for patching.
    tmp_path: Per-test temporary directory.
  """
  tmp_edited_movie = _load_edited("pymol.movie", "pymol/movie.py")
  tmp_work = tmp_path / "frames_webm"
  tmp_work.mkdir()
  (tmp_work / "mov0001.png").write_bytes(b"png")
  monkeypatch.setattr(
    tmp_edited_movie, "find_exe", lambda exe: "/usr/bin/ffmpeg"
  )
  monkeypatch.setattr(
    pymol3_movie, "bundled_ffmpeg_path", lambda: "/app/ffmpeg/ffmpeg"
  )
  monkeypatch.setattr(
    pymol3_movie,
    "list_ffmpeg_encoders",
    lambda path: (
      {"mpeg1video"} if path == "/usr/bin/ffmpeg" else {"libvpx-vp9"}
    ),
  )
  tmp_calls: list[list[str]] = []

  class _OkProcess:
    """Stub Popen recording argv and returning success."""

    def __init__(self, args, stderr=None, env=None, creationflags: int = 0):
      """Records spawned command and sets zero exit code.

      Args:
        args: Command argument list.
        stderr: Ignored stderr stream configuration.
        env: Ignored env mapping.
        creationflags: Optional Windows creation flags.
      """
      del stderr, env, creationflags
      tmp_calls.append(list(args))
      self.returncode = 0
      """Zero exit code for fake ffmpeg process."""

    def communicate(self):
      """Returns empty stderr matching Popen.communicate.

      Returns:
        (None, b"") tuple.
      """
      return (None, b"")

  monkeypatch.setattr(subprocess, "Popen", _OkProcess)
  tmp_fake_cmd = types.SimpleNamespace(
    sync=lambda: None,
    count_frames=lambda: 1,
    get_modal_draw=lambda: False,
    DEFAULT_SUCCESS=0,
    DEFAULT_ERROR=-1,
    get_setting_float=lambda name: 30.0,
    unset=lambda name: None,
  )
  tmp_edited_movie._encode(
    str(tmp_path / "out.webm"),
    1,
    1,
    1,
    "ffmpeg",
    str(tmp_work),
    "mov",
    ".png",
    90,
    1,
    _self=tmp_fake_cmd,
  )
  assert tmp_calls and tmp_calls[0][0] == "/app/ffmpeg/ffmpeg"


def test_edited_pymol_qt_gui_about_contains_cisco_credit(
  qt_app,
  monkeypatch: pytest.MonkeyPatch,
) -> None:
  """show_about() in edited pymol_qt_gui.py includes Cisco's credit.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture for patching.
  """
  del qt_app
  tmp_gui = _load_edited("pmg_qt._test_pymol_qt_gui", "pmg_qt/pymol_qt_gui.py")
  tmp_about_calls: list[tuple[str, str]] = []
  monkeypatch.setattr(
    tmp_gui.QtWidgets.QMessageBox,
    "about",
    staticmethod(
      lambda parent, title, text: tmp_about_calls.append((title, text))
    ),
  )
  tmp_self = types.SimpleNamespace(
    cmd=types.SimpleNamespace(get_version=lambda: ("3.2.0",))
  )
  tmp_gui.PyMOLQtGUI.show_about(tmp_self)
  assert len(tmp_about_calls) == 1
  assert pymol3_movie.CISCO_CREDIT in tmp_about_calls[0][1]
