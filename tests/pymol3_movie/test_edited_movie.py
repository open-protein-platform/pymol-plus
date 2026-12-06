# SPDX-License-Identifier: BSD-3-Clause
"""Integration tests for distribution/edited movie export and About dialog."""

from __future__ import annotations

import importlib
import importlib.util
import pathlib
import subprocess
import sys
import types

import pytest

import pymol
import pymol.movie
from pymol3 import movie as pymol3_movie
from tests.pymol3_ui import qt_binding

qt = qt_binding.import_qt()
"""The Qt binding PyMOL found."""

_EDITED_ROOT = (
  pathlib.Path(__file__).resolve().parents[2] / "distribution" / "edited"
)
"""Root directory holding the edited PyMOL overlay files."""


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
  tmp_dialog = qt.QtWidgets.QDialog(parent)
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
  tmp_form = _load_edited_movieexport_form()
  assert isinstance(tmp_form.format_webm, qt.QtWidgets.QRadioButton)
  assert tmp_form.format_webm.text() == "Web&M (VP9)"
  assert tmp_form.format_webm in tmp_form.input_format.buttons()
  assert isinstance(tmp_form.input_openh264, qt.QtWidgets.QCheckBox)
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
  tmp_parent = qt.QtWidgets.QWidget()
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

  def _not_now_then_webm(parent, title, text, choices):
    """Records dialog prompt text and answers Not now or WebM fallback.

    Args:
      parent: Parent widget supplied by the caller.
      title: Dialog title.
      text: Prompt message text.
      choices: Available fallback choices.

    Returns:
      ``"not_now"`` for the OpenH264 prompt or ``"webm"`` for fallback.
    """
    del parent, title, choices
    tmp_prompts.append(text)
    if pymol3_movie.OPENH264_PROMPT_TEXT in text:
      return "not_now"
    return "webm"

  monkeypatch.setattr(tmp_dialogs, "_ask_openh264_choice", _not_now_then_webm)
  monkeypatch.setattr(
    tmp_dialogs, "_offer_fallback_format", _not_now_then_webm
  )
  tmp_dialogs.file_save_mpeg(tmp_parent)
  tmp_form = tmp_parent.findChild(qt.QtWidgets.QDialog)
  assert tmp_form is not None
  tmp_checkbox = tmp_form.findChild(qt.QtWidgets.QCheckBox, "input_openh264")
  assert not tmp_checkbox.isHidden()
  tmp_form.findChild(qt.QtWidgets.QCommandLinkButton, "button_ok").click()
  assert pymol3_movie.openh264_preference() is False
  assert tmp_produced == [(str(tmp_path / "movie.webm"), "ffmpeg")]
  assert len(tmp_prompts) == 2

  # Case 2: second MP4 export while preference is False never re-asks download.
  tmp_prompts.clear()
  tmp_produced.clear()
  tmp_form.findChild(qt.QtWidgets.QRadioButton, "format_mp4").setChecked(True)
  tmp_form.findChild(qt.QtWidgets.QCommandLinkButton, "button_ok").click()
  assert not any(
    pymol3_movie.OPENH264_PROMPT_TEXT in tmp_message
    for tmp_message in tmp_prompts
  )
  assert tmp_produced == [(str(tmp_path / "movie.webm"), "ffmpeg")]

  # Case 3: enable checkbox, prompt Download, and export MP4.
  tmp_parent2 = qt.QtWidgets.QWidget()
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
    "_ask_openh264_choice",
    lambda parent, title, text, choices: "download",
  )
  monkeypatch.setattr(
    tmp_dialogs,
    "_download_openh264_with_progress",
    lambda parent: pymol3_movie.set_openh264_preference(True) or True,
  )
  tmp_produced.clear()
  tmp_dialogs.file_save_mpeg(tmp_parent2)
  tmp_form2 = tmp_parent2.findChild(qt.QtWidgets.QDialog)
  tmp_form2.findChild(qt.QtWidgets.QCommandLinkButton, "button_ok").click()
  assert tmp_produced == [(str(tmp_path / "movie.mp4"), "ffmpeg")]
  tmp_form.close()
  tmp_form2.close()
  tmp_parent.close()
  tmp_parent2.close()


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
