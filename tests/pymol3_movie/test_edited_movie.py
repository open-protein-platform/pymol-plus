# SPDX-License-Identifier: BSD-3-Clause
"""Integration tests for distribution/edited movie export and About dialog."""

from __future__ import annotations

import bz2
import hashlib
import importlib
import importlib.util
import io
import pathlib
import struct
import subprocess
import sys
import types
import urllib.error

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
    The ``pymol.Qt`` module.
  """
  return qt_binding.import_qt()


def _load_edited(module_name: str, relative_path: str):
  """Loads one overlay module from ``distribution/edited/`` by file path.

  Args:
    module_name: Target Python module name (supports package relative imports).
    relative_path: Path relative to ``distribution/edited/``.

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


def _load_edited_movieexport_form(parent=None):
  """Loads ``distribution/edited/pmg_qt/forms/movieexport.ui`` via Qt.

  Args:
    parent: Optional parent widget for the created dialog.

  Returns:
    The loaded ``QDialog`` form instance.
  """
  tmp_ui = _EDITED_ROOT / "pmg_qt" / "forms" / "movieexport.ui"
  if not tmp_ui.is_file():
    raise FileNotFoundError(tmp_ui)
  tmp_qt = _qt()
  tmp_dialog = tmp_qt.QtWidgets.QDialog(parent)
  tmp_qt_utils = importlib.import_module("pymol.Qt.utils")
  tmp_form = tmp_qt_utils.loadUi(str(tmp_ui), tmp_dialog)
  tmp_form._dialog = tmp_dialog
  return tmp_form


def test_edited_movieexport_ui_has_webm_and_openh264_checkbox(
  qt_app,
) -> None:
  """The edited movieexport.ui loads WebM radio and OpenH264 checkbox.

  Args:
    qt_app: Session QApplication fixture.
  """
  del qt_app
  tmp_qt = _qt()
  tmp_form = _load_edited_movieexport_form()
  assert isinstance(tmp_form.format_webm, tmp_qt.QtWidgets.QRadioButton)
  assert tmp_form.format_webm.text() == "Web&M (VP9)"
  assert tmp_form.format_webm in tmp_form.input_format.buttons()
  assert isinstance(tmp_form.input_openh264, tmp_qt.QtWidgets.QCheckBox)
  assert (
    tmp_form.input_openh264.text() == "Use Cisco's OpenH264 (downloaded)"
  )
  tmp_form._dialog.close()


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
        A ``(None, stderr_bytes)`` tuple matching ``Popen.communicate``.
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


def test_edited_file_dialogs_openh264_prompt_download_and_fallback(
  qt_app,
  monkeypatch: pytest.MonkeyPatch,
  tmp_path: pathlib.Path,
) -> None:
  """Movie Export dialog prompts once, downloads or falls back to WebM.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture for patching.
    tmp_path: Per-test temporary directory.
  """
  del qt_app
  tmp_qt = _qt()
  tmp_dialogs = _load_edited(
    "pmg_qt._test_file_dialogs", "pmg_qt/file_dialogs.py"
  )
  monkeypatch.setattr(
    pymol3_movie, "bundled_ffmpeg_path", lambda: "/app/ffmpeg/ffmpeg"
  )
  monkeypatch.setattr(
    pymol3_movie,
    "list_ffmpeg_encoders",
    lambda path: {"libopenh264", "libvpx-vp9"},
  )
  monkeypatch.setattr(pymol3_movie.sys, "platform", "linux")
  monkeypatch.setattr(
    pymol.movie,
    "find_exe",
    lambda exe: "/app/ffmpeg/ffmpeg" if exe == "ffmpeg" else None,
  )

  tmp_produced: list[tuple[str, str]] = []
  tmp_parent = tmp_qt.QtWidgets.QWidget()
  tmp_parent.initialdir = str(tmp_path)
  tmp_parent.load_form = lambda name: _load_edited_movieexport_form(tmp_parent)
  tmp_parent.cmd = types.SimpleNamespace(
    get_viewport=lambda: (640, 480),
    get_setting_int=lambda name: 0 if name == "ray_trace_frames" else 90,
    movie=types.SimpleNamespace(
      produce=lambda fname, **kw: tmp_produced.append((fname, kw["encoder"]))
    ),
  )

  monkeypatch.setattr(
    tmp_dialogs,
    "getSaveFileNameWithExt",
    lambda parent, title, directory, filter="": str(
      tmp_path / ("movie.webm" if "webm" in filter else "movie.mp4")
    ),
  )

  # Case 1: first MP4 export -> Not now -> choose WebM fallback.
  tmp_prompts: list[str] = []

  def _not_now_then_webm(parent, title, text, choices, icon=None):
    """Records dialog prompt text and answers Not now or WebM fallback.

    Args:
      parent: Parent widget supplied by the caller.
      title: Dialog title.
      text: Prompt message text.
      choices: Available fallback choices.
      icon: Optional QMessageBox icon.

    Returns:
      ``"not_now"`` for the OpenH264 prompt or ``"webm"`` for fallback.
    """
    del parent, title, choices, icon
    tmp_prompts.append(text)
    if pymol3_movie.OPENH264_PROMPT_TEXT in text:
      return "not_now"
    return "webm"

  monkeypatch.setattr(tmp_dialogs, "_ask_message_choice", _not_now_then_webm)
  tmp_dialogs.file_save_mpeg(tmp_parent)
  tmp_form = tmp_parent.findChild(tmp_qt.QtWidgets.QDialog)
  assert tmp_form is not None
  tmp_checkbox = tmp_form.findChild(
    tmp_qt.QtWidgets.QCheckBox, "input_openh264"
  )
  assert not tmp_checkbox.isHidden()
  tmp_form.findChild(tmp_qt.QtWidgets.QCommandLinkButton, "button_ok").click()
  assert pymol3_movie.openh264_preference() is False
  assert tmp_produced == [(str(tmp_path / "movie.webm"), "ffmpeg")]
  assert len(tmp_prompts) == 2

  # Case 2: second MP4 export while preference is False never re-asks download.
  tmp_prompts.clear()
  tmp_produced.clear()
  tmp_form.findChild(
    tmp_qt.QtWidgets.QRadioButton, "format_mp4"
  ).setChecked(True)
  tmp_form.findChild(tmp_qt.QtWidgets.QCommandLinkButton, "button_ok").click()
  assert not any(
    pymol3_movie.OPENH264_PROMPT_TEXT in tmp_message
    for tmp_message in tmp_prompts
  )
  assert tmp_produced == [(str(tmp_path / "movie.webm"), "ffmpeg")]

  # Case 3: enable checkbox, prompt Download, and export MP4.
  tmp_parent2 = tmp_qt.QtWidgets.QWidget()
  tmp_parent2.initialdir = str(tmp_path)
  tmp_parent2.load_form = lambda name: _load_edited_movieexport_form(
    tmp_parent2
  )
  tmp_parent2.cmd = tmp_parent.cmd
  pymol3_movie._open_settings().remove(pymol3_movie.SETTINGS_KEY_OPENH264)
  tmp_fake_lib = tmp_path / "openh264_cache" / "libopenh264-2.6.0-linux64.8.so"
  tmp_fake_lib.parent.mkdir(parents=True, exist_ok=True)
  tmp_fake_lib.write_bytes(b"ok")
  monkeypatch.setattr(
    pymol3_movie, "enable_openh264", lambda progress_callback=None: tmp_fake_lib
  )
  monkeypatch.setattr(
    pymol3_movie,
    "select_h264_encoder",
    lambda first, bundled=None, platform=None: (
      pymol3_movie.H264Selection("/app/ffmpeg/ffmpeg", "libopenh264", {})
      if pymol3_movie.openh264_preference() is True
      else None
    ),
  )
  monkeypatch.setattr(
    tmp_dialogs,
    "_ask_message_choice",
    lambda parent, title, text, choices, icon=None: "download",
  )
  monkeypatch.setattr(
    tmp_dialogs,
    "_download_openh264_with_progress",
    lambda parent, ok_button=None: (
      pymol3_movie.set_openh264_preference(True) or True
    ),
  )
  tmp_produced.clear()
  tmp_dialogs.file_save_mpeg(tmp_parent2)
  tmp_form2 = tmp_parent2.findChild(tmp_qt.QtWidgets.QDialog)
  tmp_form2.findChild(tmp_qt.QtWidgets.QCommandLinkButton, "button_ok").click()
  assert tmp_produced == [(str(tmp_path / "movie.mp4"), "ffmpeg")]
  tmp_form.close()
  tmp_form2.close()
  tmp_parent.close()
  tmp_parent2.close()


def test_edited_file_dialogs_window_close_and_checkbox_and_progress(
  qt_app,
  monkeypatch: pytest.MonkeyPatch,
  tmp_path: pathlib.Path,
) -> None:
  """Closing prompt via X keeps pref None; progress handles cancel/error.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture for patching.
    tmp_path: Per-test temporary directory.
  """
  del qt_app
  tmp_qt = _qt()
  tmp_dialogs = _load_edited(
    "pmg_qt._test_file_dialogs_extra", "pmg_qt/file_dialogs.py"
  )
  monkeypatch.setattr(
    pymol3_movie, "bundled_ffmpeg_path", lambda: "/app/ffmpeg/ffmpeg"
  )
  monkeypatch.setattr(
    pymol3_movie,
    "list_ffmpeg_encoders",
    lambda path: {"libopenh264", "libvpx-vp9"},
  )
  monkeypatch.setattr(pymol3_movie.sys, "platform", "linux")
  monkeypatch.setattr(
    pymol.movie,
    "find_exe",
    lambda exe: "/app/ffmpeg/ffmpeg" if exe == "ffmpeg" else None,
  )

  tmp_produced: list[tuple[str, str]] = []
  tmp_parent = tmp_qt.QtWidgets.QWidget()
  tmp_parent.initialdir = str(tmp_path)
  tmp_parent.load_form = lambda name: _load_edited_movieexport_form(tmp_parent)
  tmp_parent.cmd = types.SimpleNamespace(
    get_viewport=lambda: (640, 480),
    get_setting_int=lambda name: 0 if name == "ray_trace_frames" else 90,
    movie=types.SimpleNamespace(
      produce=lambda fname, **kw: tmp_produced.append((fname, kw["encoder"]))
    ),
  )

  tmp_fallbacks: list[str] = []
  monkeypatch.setattr(
    tmp_dialogs,
    "_ask_message_choice",
    lambda parent, title, text, choices, icon=None: (
      tmp_fallbacks.append(title) or "cancel"
      if title != "MP4 Export"
      else None
    ),
  )
  tmp_dialogs.file_save_mpeg(tmp_parent)
  tmp_form = tmp_parent.findChild(tmp_qt.QtWidgets.QDialog)
  tmp_form.findChild(
    tmp_qt.QtWidgets.QCommandLinkButton, "button_ok"
  ).click()
  assert tmp_fallbacks == []
  assert pymol3_movie.openh264_preference() is None
  assert tmp_produced == []

  # Toggling checkbox persists True in QSettings.
  tmp_checkbox = tmp_form.findChild(
    tmp_qt.QtWidgets.QCheckBox, "input_openh264"
  )
  tmp_checkbox.setChecked(True)
  assert pymol3_movie.openh264_preference() is True
  tmp_form.close()

  # Progress helper: network error -> critical popup, returns False.
  tmp_criticals: list[str] = []
  monkeypatch.setattr(
    tmp_dialogs.QtWidgets.QMessageBox,
    "critical",
    staticmethod(lambda p, title, text: tmp_criticals.append(text)),
  )
  monkeypatch.setattr(
    pymol3_movie.urllib.request,
    "urlopen",
    lambda req, timeout=60.0: (_ for _ in ()).throw(
      urllib.error.URLError("offline")
    ),
  )
  assert tmp_dialogs._download_openh264_with_progress(tmp_parent) is False
  assert tmp_criticals and "offline" in tmp_criticals[0]

  # Progress helper: valid download caches binary, sets True, returns True.
  tmp_raw = b"valid-openh264-progress-payload"
  monkeypatch.setitem(
    pymol3_movie.OPENH264_ASSETS,
    "linux",
    pymol3_movie.OpenH264Asset(
      "https://example.invalid/openh264.bz2",
      "libopenh264-2.6.0-linux64.8.so",
      hashlib.sha256(tmp_raw).hexdigest(),
    ),
  )
  tmp_compressed = bz2.compress(tmp_raw)

  class _ValidResponse(io.BytesIO):
    """Fake HTTP stream carrying Content-Length for valid payload."""

    def __init__(self, payload: bytes) -> None:
      """Initializes payload stream and Content-Length header.

      Args:
        payload: Raw compressed HTTP body bytes.
      """
      super().__init__(payload)
      self.headers = {"Content-Length": str(len(payload))}
      """Declared HTTP Content-Length header."""

  monkeypatch.setattr(
    pymol3_movie.urllib.request,
    "urlopen",
    lambda req, timeout=60.0: _ValidResponse(tmp_compressed),
  )
  assert tmp_dialogs._download_openh264_with_progress(tmp_parent) is True
  assert pymol3_movie.openh264_preference() is True
  assert pymol3_movie.cached_openh264_path("linux") is not None

  # Progress helper: cancelling stops worker before writing cache or QSettings.
  (tmp_dialogs_cache := pymol3_movie.cached_openh264_path("linux")).unlink()
  pymol3_movie._open_settings().remove(pymol3_movie.SETTINGS_KEY_OPENH264)

  class _SlowResponse(io.BytesIO):
    """Streaming response that triggers cancellation after first chunk."""

    def __init__(self) -> None:
      """Initializes fake HTTP headers."""
      super().__init__(b"BZh9" + b"\x00" * 100)
      self.headers = {"Content-Length": "2048"}
      """Declared HTTP Content-Length."""
      self._calls = 0
      """Read chunk counter."""

    def read(self, size: int = -1) -> bytes:
      """Delivers chunks slowly so Qt event loop sees cancellation.

      Args:
        size: Maximum bytes requested per chunk read.

      Returns:
        Chunk bytes for chunk 1, or empty bytes after short sleep.
      """
      del size
      self._calls += 1
      if self._calls == 1:
        return b"BZh9"
      if self._calls == 2:
        raise AssertionError("worker kept downloading after cancel")
      return b""

  monkeypatch.setattr(
    pymol3_movie.urllib.request,
    "urlopen",
    lambda req, timeout=60.0: _SlowResponse(),
  )
  monkeypatch.setattr(
    tmp_dialogs.QtWidgets.QProgressDialog,
    "wasCanceled",
    lambda self: True,
  )
  assert tmp_dialogs._download_openh264_with_progress(tmp_parent) is False
  assert not tmp_dialogs_cache.exists()
  assert list((tmp_path / "openh264_cache").glob("*")) == []
  assert pymol3_movie.openh264_preference() is None
  tmp_parent.close()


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
        ``(None, b"")`` tuple.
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
