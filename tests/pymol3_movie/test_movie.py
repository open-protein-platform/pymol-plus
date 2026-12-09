# SPDX-License-Identifier: BSD-3-Clause
"""Unit tests for pymol3.movie encoder selection, args, and OpenH264 cache."""

from __future__ import annotations

import bz2
import hashlib
import io
import os
import pathlib
import subprocess
import sys
import types

import pytest

from pymol3 import movie


def _fake_response(payload: bytes):
  """Builds a minimal context-managed HTTP response returning payload.

  Args:
    payload: Raw response bytes.

  Returns:
    File-like response supporting ``read`` and ``headers``.
  """
  tmp_stream = io.BytesIO(payload)
  tmp_stream.headers = {"Content-Length": str(len(payload))}
  return tmp_stream


def test_import_without_qt() -> None:
  """Importing pymol3.movie loads neither PySide6 nor pymol.Qt."""
  tmp_result = subprocess.run(
    [
      sys.executable,
      "-c",
      "import sys, pymol3.movie; "
      "assert 'PySide6' not in sys.modules; "
      "assert 'pymol.Qt' not in sys.modules",
    ],
    env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)},
    capture_output=True,
    text=True,
    check=False,
    timeout=30,
  )
  assert tmp_result.returncode == 0, tmp_result.stderr


def test_openh264_preference_roundtrip() -> None:
  """Preference starts unset, stores True on set, and False on disable."""
  assert movie.openh264_preference() is None
  movie.set_openh264_preference(True)
  assert movie.openh264_preference() is True
  movie.disable_openh264()
  assert movie.openh264_preference() is False


def test_destination_dir_preference_roundtrip(tmp_path: pathlib.Path) -> None:
  """Destination folder preference stores normalized paths and clears cleanly.

  Args:
    tmp_path: Per-test temporary directory.
  """
  assert movie.destination_dir_preference() is None
  tmp_target = tmp_path / "exports"
  tmp_target.mkdir()
  movie.set_destination_dir_preference(f"{tmp_target}/.")
  assert movie.destination_dir_preference() == str(tmp_target)
  movie.set_destination_dir_preference("")
  assert movie.destination_dir_preference() is None


def test_select_h264_encoder_prefers_user_libx264(
  monkeypatch: pytest.MonkeyPatch,
) -> None:
  """A user ffmpeg with libx264 wins over the bundled ffmpeg.

  Args:
    monkeypatch: Pytest fixture for patching.
  """
  tmp_encoders = {
    "/usr/bin/ffmpeg": {"libx264", "libvpx-vp9"},
    "/app/ffmpeg/ffmpeg": {"libopenh264", "libvpx-vp9"},
  }
  monkeypatch.setattr(
    movie, "list_ffmpeg_encoders", lambda path: tmp_encoders[path]
  )

  tmp_sel = movie.select_h264_encoder(
    "/usr/bin/ffmpeg", "/app/ffmpeg/ffmpeg", platform="linux"
  )
  assert tmp_sel == movie.H264Selection("/usr/bin/ffmpeg", "libx264", {})


def test_select_h264_encoder_falls_back_to_bundled_on_missing_user_h264(
  monkeypatch: pytest.MonkeyPatch,
  tmp_path: pathlib.Path,
) -> None:
  """User ffmpeg without H.264 falls back to bundled ffmpeg.

  Args:
    monkeypatch: Pytest fixture for patching.
    tmp_path: Per-test temporary directory.
  """
  tmp_lib = tmp_path / "openh264_cache" / "libopenh264-2.6.0-linux64.8.so"
  tmp_lib.parent.mkdir(parents=True, exist_ok=True)
  tmp_data = b"valid-openh264-binary"
  tmp_lib.write_bytes(tmp_data)
  tmp_sha = hashlib.sha256(tmp_data).hexdigest()
  monkeypatch.setitem(
    movie.OPENH264_ASSETS,
    "linux",
    movie.OpenH264Asset("https://example.invalid/x.bz2", tmp_lib.name, tmp_sha),
  )

  tmp_encoders = {
    "/usr/bin/ffmpeg": {"mpeg4", "libvpx-vp9"},
    "/app/ffmpeg/ffmpeg": {"libopenh264", "libvpx-vp9"},
  }
  monkeypatch.setattr(
    movie, "list_ffmpeg_encoders", lambda path: tmp_encoders[path]
  )

  tmp_sel = movie.select_h264_encoder(
    "/usr/bin/ffmpeg", "/app/ffmpeg/ffmpeg", platform="linux"
  )
  assert tmp_sel == movie.H264Selection(
    "/app/ffmpeg/ffmpeg",
    "libopenh264",
    {movie.OPENH264_ENV_VAR: str(tmp_lib)},
  )


def test_select_h264_encoder_windows_n_falls_back_to_openh264(
  monkeypatch: pytest.MonkeyPatch,
  tmp_path: pathlib.Path,
) -> None:
  """On Windows N where h264_mf fails runtime probe, OpenH264 is selected.

  Args:
    monkeypatch: Pytest fixture for patching.
    tmp_path: Per-test temporary directory.
  """
  tmp_lib = tmp_path / "openh264_cache" / "openh264-2.6.0-win64.dll"
  tmp_lib.parent.mkdir(parents=True, exist_ok=True)
  tmp_data = b"valid-win64-dll"
  tmp_lib.write_bytes(tmp_data)
  monkeypatch.setitem(
    movie.OPENH264_ASSETS,
    "win32",
    movie.OpenH264Asset(
      "https://example.invalid/w.bz2",
      tmp_lib.name,
      hashlib.sha256(tmp_data).hexdigest(),
    ),
  )
  monkeypatch.setattr(
    movie,
    "list_ffmpeg_encoders",
    lambda path: {"h264_mf", "libopenh264", "libvpx-vp9"},
  )
  monkeypatch.setattr(movie, "probe_h264_mf", lambda path: False)

  tmp_sel = movie.select_h264_encoder(
    "C:/app/ffmpeg/ffmpeg.exe", "C:/app/ffmpeg/ffmpeg.exe", platform="win32"
  )
  assert tmp_sel == movie.H264Selection(
    "C:/app/ffmpeg/ffmpeg.exe",
    "libopenh264",
    {movie.OPENH264_ENV_VAR: str(tmp_lib)},
  )


def test_select_h264_encoder_user_stub_openh264_falls_back_to_bundled(
  monkeypatch: pytest.MonkeyPatch,
) -> None:
  """User ffmpeg with non-working libopenh264 falls back to bundled.

  Args:
    monkeypatch: Pytest fixture for patching.
  """
  monkeypatch.setattr(
    movie,
    "list_ffmpeg_encoders",
    lambda path: (
      {"libopenh264"}
      if path == "/usr/bin/ffmpeg"
      else {"h264_videotoolbox"}
    ),
  )
  monkeypatch.setattr(movie, "probe_user_openh264", lambda path: False)

  tmp_sel = movie.select_h264_encoder(
    "/usr/bin/ffmpeg", "/app/ffmpeg/ffmpeg", platform="darwin"
  )
  assert tmp_sel == movie.H264Selection(
    "/app/ffmpeg/ffmpeg", "h264_videotoolbox", {}
  )


def test_select_h264_encoder_respects_opt_out(
  monkeypatch: pytest.MonkeyPatch,
  tmp_path: pathlib.Path,
) -> None:
  """Declining OpenH264 returns None even if a binary exists in cache.

  Args:
    monkeypatch: Pytest fixture for patching.
    tmp_path: Per-test temporary directory.
  """
  tmp_lib = tmp_path / "openh264_cache" / "libopenh264-2.6.0-linux64.8.so"
  tmp_lib.parent.mkdir(parents=True, exist_ok=True)
  tmp_data = b"cached-openh264"
  tmp_lib.write_bytes(tmp_data)
  monkeypatch.setitem(
    movie.OPENH264_ASSETS,
    "linux",
    movie.OpenH264Asset(
      "https://example.invalid/x.bz2",
      tmp_lib.name,
      hashlib.sha256(tmp_data).hexdigest(),
    ),
  )
  monkeypatch.setattr(
    movie, "list_ffmpeg_encoders", lambda path: {"libopenh264"}
  )
  movie.disable_openh264()

  assert (
    movie.select_h264_encoder("/app/ffmpeg/ffmpeg", platform="linux") is None
  )
  assert movie.needs_openh264_option("/app/ffmpeg/ffmpeg", platform="linux")


def test_needs_openh264_option_false_on_macos_or_working_mf(
  monkeypatch: pytest.MonkeyPatch,
) -> None:
  """Native OS encoders never offer the OpenH264 download option.

  Args:
    monkeypatch: Pytest fixture for patching.
  """
  monkeypatch.setattr(
    movie, "list_ffmpeg_encoders", lambda path: {"h264_videotoolbox"}
  )
  assert not movie.needs_openh264_option(
    "/app/ffmpeg/ffmpeg", platform="darwin"
  )
  monkeypatch.setattr(
    movie, "list_ffmpeg_encoders", lambda path: {"h264_mf", "libopenh264"}
  )
  monkeypatch.setattr(movie, "probe_h264_mf", lambda path: True)
  assert not movie.needs_openh264_option("ffmpeg.exe", platform="win32")


def test_build_ffmpeg_args_formats_and_quality_monotonicity() -> None:
  """All formats emit valid flags and quality scales output settings."""
  tmp_low_h264 = movie.H264Selection("/app/ffmpeg", "libx264", {})
  tmp_args_low, tmp_env = movie.build_ffmpeg_args(
    "/usr/bin/ffmpeg", "mov%04d.png", "out.MP4", 30.0, 20, h264=tmp_low_h264
  )
  tmp_args_high, _ = movie.build_ffmpeg_args(
    "/usr/bin/ffmpeg", "mov%04d.png", "out.mov", 30.0, 95, h264=tmp_low_h264
  )
  assert tmp_env == {}
  assert "yuv420p" in tmp_args_low
  assert "+faststart" in tmp_args_low
  assert "yuv420p" in tmp_args_high
  assert "+faststart" in tmp_args_high
  tmp_crf_low = int(tmp_args_low[tmp_args_low.index("-crf") + 1])
  tmp_crf_high = int(tmp_args_high[tmp_args_high.index("-crf") + 1])
  assert tmp_crf_high < tmp_crf_low

  tmp_vt = movie.H264Selection("/app/ffmpeg", "h264_videotoolbox", {})
  tmp_vt_low, _ = movie.build_ffmpeg_args(
    "/app/ffmpeg", "mov%04d.png", "out.mp4", 30.0, 20, 1280, 720, h264=tmp_vt
  )
  tmp_vt_high, _ = movie.build_ffmpeg_args(
    "/app/ffmpeg", "mov%04d.png", "out.mp4", 30.0, 95, 1280, 720, h264=tmp_vt
  )
  assert "-allow_sw" in tmp_vt_low and "-q:v" not in tmp_vt_low
  assert "-q:v" not in tmp_vt_high
  tmp_vt_rate_low = int(tmp_vt_low[tmp_vt_low.index("-b:v") + 1].rstrip("k"))
  tmp_vt_rate_high = int(
    tmp_vt_high[tmp_vt_high.index("-b:v") + 1].rstrip("k")
  )
  assert tmp_vt_rate_high > tmp_vt_rate_low

  tmp_mf = movie.H264Selection("ffmpeg.exe", "h264_mf", {})
  tmp_mf_args, _ = movie.build_ffmpeg_args(
    "ffmpeg.exe", "mov%04d.png", "out.mp4", 30.0, 80, h264=tmp_mf
  )
  assert "-rate_control" in tmp_mf_args
  assert tmp_mf_args[tmp_mf_args.index("-quality") + 1] == "80"

  tmp_oh = movie.H264Selection(
    "/app/ffmpeg", "libopenh264", {movie.OPENH264_ENV_VAR: "/cache/lib.so"}
  )
  tmp_oh_low, tmp_oh_env = movie.build_ffmpeg_args(
    "/app/ffmpeg", "mov%04d.png", "out.mp4", 30.0, 20, 1280, 720, h264=tmp_oh
  )
  tmp_oh_high, _ = movie.build_ffmpeg_args(
    "/app/ffmpeg", "mov%04d.png", "out.mp4", 30.0, 95, 1280, 720, h264=tmp_oh
  )
  assert tmp_oh_env == {movie.OPENH264_ENV_VAR: "/cache/lib.so"}
  tmp_br_low = int(tmp_oh_low[tmp_oh_low.index("-b:v") + 1].rstrip("k"))
  tmp_br_high = int(tmp_oh_high[tmp_oh_high.index("-b:v") + 1].rstrip("k"))
  assert tmp_br_high > tmp_br_low

  tmp_webm, _ = movie.build_ffmpeg_args(
    "/app/ffmpeg", "mov%04d.png", "out.webm", 30.0, 90
  )
  assert "libvpx-vp9" in tmp_webm
  assert "-pix_fmt" in tmp_webm and "yuv420p" in tmp_webm
  tmp_mpg, _ = movie.build_ffmpeg_args(
    "/app/ffmpeg", "mov%04d.png", "out.mpg", 30.0, 90
  )
  assert "mpeg1video" in tmp_mpg

  with pytest.raises(RuntimeError, match="No H.264 encoder"):
    movie.build_ffmpeg_args("/app/ffmpeg", "mov%04d.png", "out.mp4", 30.0, 90)


def test_download_and_enable_openh264_valid_and_corrupt(
  monkeypatch: pytest.MonkeyPatch,
  tmp_path: pathlib.Path,
) -> None:
  """Valid downloads cache and pass SHA-256; corrupt ones leave no file.

  Args:
    monkeypatch: Pytest fixture for patching.
    tmp_path: Per-test temporary directory.
  """
  tmp_raw = b"authentic-cisco-binary"
  tmp_sha = hashlib.sha256(tmp_raw).hexdigest()
  tmp_bz2 = bz2.compress(tmp_raw)
  monkeypatch.setitem(
    movie.OPENH264_ASSETS,
    "linux",
    movie.OpenH264Asset(
      "https://example.invalid/libopenh264.so.bz2",
      "libopenh264-2.6.0-linux64.8.so",
      tmp_sha,
    ),
  )
  monkeypatch.setattr(movie.sys, "platform", "linux")

  monkeypatch.setattr(
    movie.urllib.request,
    "urlopen",
    lambda req, timeout=60.0: _fake_response(tmp_bz2),
  )
  tmp_progress: list[tuple[int, int]] = []
  tmp_saved = movie.enable_openh264(
    progress_callback=lambda done, total: tmp_progress.append((done, total))
  )
  assert tmp_saved.read_bytes() == tmp_raw
  assert movie.cached_openh264_path("linux") == tmp_saved
  assert movie.openh264_preference() is True
  assert tmp_progress

  tmp_saved.write_bytes(b"tampered")
  assert movie.cached_openh264_path("linux") is None
  tmp_saved.unlink()

  monkeypatch.setattr(
    movie.urllib.request,
    "urlopen",
    lambda req, timeout=60.0: _fake_response(bz2.compress(b"corrupt")),
  )
  with pytest.raises(ValueError, match="SHA-256"):
    movie.download_openh264(platform="linux")
  assert list((tmp_path / "openh264_cache").glob("*")) == []


def test_error_and_missing_messages() -> None:
  """Error formatter and missing encoder message give clear details."""
  tmp_error = movie.format_encode_error(
    "libopenh264", 1, "frame=0\n[libopenh264] Unknown error"
  )
  assert "libopenh264" in tmp_error
  assert "Unknown error" in tmp_error
  assert "enable_openh264()" in movie.missing_h264_message("linux")


def test_list_ffmpeg_encoders_parses_caches_and_handles_timeout(
  monkeypatch: pytest.MonkeyPatch,
  tmp_path: pathlib.Path,
) -> None:
  """Encoder listing parses stdout, caches by mtime, and handles timeouts.

  Args:
    monkeypatch: Pytest fixture for patching.
    tmp_path: Per-test temporary directory.
  """
  tmp_exe = tmp_path / "ffmpeg"
  tmp_exe.write_text("#!/bin/sh\n", encoding="utf-8")
  tmp_calls = 0

  def _fake_run(
    command,
    capture_output=False,
    encoding=None,
    errors=None,
    check=False,
    timeout=None,
    creationflags=0,
  ):
    """Simulates ffmpeg -encoders output on successive calls.

    Args:
      command: Command vector passed to subprocess.run.
      capture_output: Ignored subprocess option.
      encoding: Ignored encoding option.
      errors: Ignored error handling mode.
      check: Ignored check flag.
      timeout: Ignored timeout value.
      creationflags: Optional Windows creation flags.

    Returns:
      Simulated ``CompletedProcess`` namespace on the first invocation.
    """
    del command, capture_output, encoding, errors, check, timeout, creationflags
    nonlocal tmp_calls
    tmp_calls += 1
    if tmp_calls == 1:
      return types.SimpleNamespace(
        returncode=0,
        stdout=(
          "Encoders:\n"
          " V..... = Video\n"
          " V....D libx264              H.264\n"
          " V..... libvpx-vp9           VP9\n"
          " A..... aac                  AAC\n"
        ),
      )
    raise subprocess.TimeoutExpired(cmd="ffmpeg", timeout=15)

  monkeypatch.setattr(movie.subprocess, "run", _fake_run)
  tmp_encoders = movie.list_ffmpeg_encoders(str(tmp_exe))
  assert tmp_encoders == {"aac", "libx264", "libvpx-vp9"}
  assert movie.list_ffmpeg_encoders(str(tmp_exe)) == {
    "aac",
    "libx264",
    "libvpx-vp9",
  }
  assert tmp_calls == 1

  movie._clear_caches()
  assert movie.list_ffmpeg_encoders(str(tmp_exe)) == set()
  assert tmp_calls == 2


def test_probe_encoders_timeout_and_rate_control_args(
  monkeypatch: pytest.MonkeyPatch,
) -> None:
  """Probes pass rate-control flags for h264_mf and handle timeouts cleanly.

  Args:
    monkeypatch: Pytest fixture for patching.
  """
  tmp_commands: list[list[str]] = []

  def _fake_probe_run(
    command,
    input=None,
    capture_output=False,
    check=False,
    timeout=None,
    creationflags=0,
  ):
    """Captures probe commands and raises TimeoutExpired for stalled path.

    Args:
      command: Probe command vector passed to subprocess.run.
      input: Ignored raw frame payload.
      capture_output: Ignored subprocess option.
      check: Ignored check flag.
      timeout: Ignored timeout value.
      creationflags: Optional Windows creation flags.

    Returns:
      Namespace with zero returncode for non-stalled executables.
    """
    del input, capture_output, check, timeout, creationflags
    tmp_commands.append(list(command))
    if command[0] == "stalled":
      raise subprocess.TimeoutExpired(cmd=command, timeout=15)
    return types.SimpleNamespace(returncode=0)

  monkeypatch.setattr(movie.subprocess, "run", _fake_probe_run)
  assert movie.probe_h264_mf("ok-mf") is True
  assert "-rate_control" in tmp_commands[0]
  assert "quality" in tmp_commands[0]
  assert movie.probe_user_openh264("ok-mf") is True
  assert "-rate_control" not in tmp_commands[1]
  assert movie.probe_h264_mf("stalled") is False
  assert movie.probe_user_openh264("stalled") is False


def test_bundled_ffmpeg_path_resolution(
  monkeypatch: pytest.MonkeyPatch,
  tmp_path: pathlib.Path,
) -> None:
  """bundled_ffmpeg_path checks explicit override env var then PYMOL_APP_ROOT.

  Args:
    monkeypatch: Pytest fixture for patching.
    tmp_path: Per-test temporary directory.
  """
  tmp_override = tmp_path / "custom-ffmpeg"
  tmp_override.write_text("", encoding="utf-8")
  monkeypatch.setenv(movie.BUNDLED_FFMPEG_ENV_VAR, str(tmp_override))
  assert movie.bundled_ffmpeg_path() == str(tmp_override)

  monkeypatch.delenv(movie.BUNDLED_FFMPEG_ENV_VAR)
  tmp_app_exe = (
    tmp_path
    / "app"
    / "ffmpeg"
    / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
  )
  tmp_app_exe.parent.mkdir(parents=True)
  tmp_app_exe.write_text("", encoding="utf-8")
  monkeypatch.setenv("PYMOL_APP_ROOT", str(tmp_path / "app"))
  assert movie.bundled_ffmpeg_path() == str(tmp_app_exe)


def test_download_openh264_errors_and_cancellation(
  monkeypatch: pytest.MonkeyPatch,
  tmp_path: pathlib.Path,
) -> None:
  """Truncated streams, errors, unsupported OS, and cancel leave cache empty.

  Args:
    monkeypatch: Pytest fixture for patching.
    tmp_path: Per-test temporary directory.
  """
  tmp_cache = tmp_path / "openh264_cache"
  monkeypatch.setattr(movie.sys, "platform", "linux")
  with pytest.raises(RuntimeError, match="not configured"):
    movie.download_openh264(platform="freebsd14")

  monkeypatch.setattr(
    movie.urllib.request,
    "urlopen",
    lambda req, timeout=60.0: _fake_response(b"BZh9not-complete"),
  )
  with pytest.raises(Exception):
    movie.download_openh264(platform="linux")
  assert list(tmp_cache.glob("*")) == []

  class _CancelledError(Exception):
    """Sentinel exception simulating user download cancellation."""

  tmp_bz2 = bz2.compress(b"cancelled-payload")
  monkeypatch.setattr(
    movie.urllib.request,
    "urlopen",
    lambda req, timeout=60.0: _fake_response(tmp_bz2),
  )

  def _abort_progress(done: int, total: int) -> None:
    """Raises cancellation sentinel during progress reporting.

    Args:
      done: Downloaded byte count reported so far.
      total: Total content length reported by HTTP headers.
    """
    del done, total
    raise _CancelledError("cancelled")

  with pytest.raises(_CancelledError):
    movie.enable_openh264(progress_callback=_abort_progress)
  assert list(tmp_cache.glob("*")) == []
  assert movie.openh264_preference() is None
