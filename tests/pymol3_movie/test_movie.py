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
  tmp_root = str(pathlib.Path(__file__).resolve().parents[2] / "modules")
  tmp_result = subprocess.run(
    [
      sys.executable,
      "-c",
      "import sys, pymol3.movie; "
      "assert 'PySide6' not in sys.modules; "
      "assert 'pymol.Qt' not in sys.modules",
    ],
    env={**os.environ, "PYTHONPATH": tmp_root},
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
  tmp_vt_args, _ = movie.build_ffmpeg_args(
    "/app/ffmpeg", "mov%04d.png", "out.mp4", 30.0, 85, h264=tmp_vt
  )
  assert "-allow_sw" in tmp_vt_args
  assert tmp_vt_args[tmp_vt_args.index("-q:v") + 1] == "85"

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
  tmp_mpg, _ = movie.build_ffmpeg_args(
    "/app/ffmpeg", "mov%04d.png", "out.mpg", 30.0, 90
  )
  assert "mpeg1video" in tmp_mpg

  with pytest.raises(RuntimeError, match="enable_openh264"):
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
