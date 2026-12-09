# SPDX-License-Identifier: BSD-3-Clause
"""PyMOL+ movie export helpers: encoder selection, args, and OpenH264 cache.

This module intentionally imports no Qt binding at import time so headless
PyMOL (``pymol -c``) and unit tests can import it without a display or GUI.
"""

from __future__ import annotations

import bz2
import dataclasses
import hashlib
import importlib
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import urllib.request
from collections.abc import Callable

CISCO_CREDIT = "OpenH264 Video Codec provided by Cisco Systems, Inc."
"""Required Cisco attribution shown in the About dialog and licence notices."""

OPENH264_ENV_VAR = "PYMOL_OPENH264_PATH"
"""Environment variable read by FFmpeg's OpenH264 dynamic loader stub."""

BUNDLED_FFMPEG_ENV_VAR = "PYMOL_BUNDLED_FFMPEG"
"""Optional override pointing to the app's bundled ffmpeg executable."""

OPENH264_VERSION = "2.6.0"
"""Pinned Cisco OpenH264 release matching the loader stub headers."""

OPENH264_PROMPT_TEXT = (
  "MP4 export needs Cisco's OpenH264 encoder. Download it from Cisco "
  "(about 1 MB)? Cisco provides it free of charge and pays the H.264 "
  "patent licence."
)
"""One-time prompt shown in the Movie Export dialog on Linux and Windows N."""

SETTINGS_ORGANIZATION = "PyMOL-Open-Source"
"""Organization name of the app's ``QSettings`` store."""

SETTINGS_APPLICATION = "PyMOL-Open-Source"
"""Application name of the app's ``QSettings`` store."""

SETTINGS_KEY_OPENH264 = "movie/use_openh264"
"""``QSettings`` key storing whether Cisco's OpenH264 download is enabled."""

SETTINGS_KEY_DESTINATION_DIR = "movie/destination_dir"
"""QSettings key storing the last chosen movie export destination folder."""

_ENCODER_LINE_RE = re.compile(r"^\s*[VAS][A-Z.]{5}\s+([^\s=][^\s]*)\s+")
"""Matches an encoder entry in ``ffmpeg -encoders`` output."""


@dataclasses.dataclass(frozen=True)
class OpenH264Asset:
  """Pinned Cisco OpenH264 binary release artifact for one platform.

  Attributes:
    url: HTTPS download URL of the ``.bz2`` archive from ``ciscobinary``.
    filename: Decompressed shared library filename stored in the user cache.
    sha256: Expected hexadecimal SHA-256 of the decompressed library bytes.
  """

  url: str
  filename: str
  sha256: str


@dataclasses.dataclass(frozen=True)
class H264Selection:
  """Resolved H.264 FFmpeg executable, encoder name, and extra environment.

  Attributes:
    ffmpeg_path: Path or command name of the FFmpeg executable to run.
    encoder: Video encoder name passed to ``-c:v``.
    env: Extra environment variables required by this encoder.
  """

  ffmpeg_path: str
  encoder: str
  env: dict[str, str]


OPENH264_ASSETS: dict[str, OpenH264Asset] = {
  "linux": OpenH264Asset(
    url=(
      "https://ciscobinary.openh264.org/libopenh264-2.6.0-linux64.8.so.bz2"
    ),
    filename="libopenh264-2.6.0-linux64.8.so",
    sha256=(
      "2f0cde7c6a6abcf5cae76942894ea42897fa677bce4ed6c91a24dd1b041d5f04"
    ),
  ),
  "win32": OpenH264Asset(
    url="https://ciscobinary.openh264.org/openh264-2.6.0-win64.dll.bz2",
    filename="openh264-2.6.0-win64.dll",
    sha256=(
      "2076cb5675ec6c1a4c70e7a2a322552f547b6eeed649d6dfcd9e02a543b24691"
    ),
  ),
}
"""Pinned Cisco OpenH264 downloads keyed by ``sys.platform``."""

_ENCODERS_CACHE: dict[tuple[str, int], set[str]] = {}
"""Memoized ``ffmpeg -encoders`` sets keyed by ``(path, mtime_ns)``."""

_PROBE_CACHE: dict[tuple[str, str], bool] = {}
"""Memoized 1-frame runtime probe results keyed by ``(path, encoder)``."""

_HASH_CACHE: dict[tuple[str, int, int], str] = {}
"""Memoized file SHA-256 digests keyed by ``(path, mtime_ns, size)``."""


def _clear_caches() -> None:
  """Clears internal memoization caches (used by tests)."""
  _ENCODERS_CACHE.clear()
  _PROBE_CACHE.clear()
  _HASH_CACHE.clear()


def _normalize_platform(platform: str | None) -> str:
  """Normalizes a platform string to ``linux``, ``win32``, or ``darwin``.

  Args:
    platform: Explicit platform string, or None to read ``sys.platform``.

  Returns:
    Normalized platform identifier.
  """
  tmp_value = (sys.platform if platform is None else platform).lower()
  if tmp_value.startswith("linux"):
    return "linux"
  if tmp_value.startswith("win"):
    return "win32"
  return tmp_value


def _open_settings():
  """Opens the app's ``QSettings`` store lazily without top-level Qt imports.

  Returns:
    A ``QtCore.QSettings`` instance.
  """
  tmp_qt_core = importlib.import_module("pymol.Qt").QtCore
  return tmp_qt_core.QSettings(SETTINGS_ORGANIZATION, SETTINGS_APPLICATION)


def _parse_bool_setting(value: object) -> bool | None:
  """Parses a ``QSettings`` boolean value across INI, plist, and registry.

  Args:
    value: Raw value returned by ``QSettings.value``.

  Returns:
    ``True``, ``False``, or ``None`` if unset or unrecognized.
  """
  if value is None or value == "":
    return None
  if isinstance(value, bool):
    return value
  tmp_text = str(value).strip().lower()
  if tmp_text in ("true", "1", "yes"):
    return True
  if tmp_text in ("false", "0", "no"):
    return False
  return None


def openh264_preference() -> bool | None:
  """Reads the user's stored Cisco OpenH264 preference.

  Returns:
    ``True`` if enabled, ``False`` if declined, or ``None`` if not yet asked
    or when Qt is unavailable.
  """
  try:
    tmp_settings = _open_settings()
  except ImportError:
    return None
  return _parse_bool_setting(tmp_settings.value(SETTINGS_KEY_OPENH264))


def set_openh264_preference(enabled: bool) -> None:
  """Stores the user's Cisco OpenH264 choice in ``QSettings``.

  Args:
    enabled: Whether Cisco OpenH264 downloads/use are enabled.
  """
  tmp_settings = _open_settings()
  tmp_settings.setValue(SETTINGS_KEY_OPENH264, bool(enabled))
  tmp_settings.sync()


def destination_dir_preference() -> str | None:
  """Reads the user's last saved movie export destination folder.

  Returns:
    Saved folder path string, or None when unset or when Qt is unavailable.
  """
  try:
    tmp_settings = _open_settings()
  except ImportError:
    return None
  tmp_value = tmp_settings.value(SETTINGS_KEY_DESTINATION_DIR)
  if tmp_value is None:
    return None
  tmp_text = str(tmp_value).strip()
  return tmp_text or None


def set_destination_dir_preference(folder_path: str) -> None:
  """Stores or clears the movie export destination folder in QSettings.

  Args:
    folder_path: Directory path to remember, or empty string to clear.
  """
  tmp_settings = _open_settings()
  tmp_text = folder_path.strip()
  if tmp_text:
    tmp_settings.setValue(
        SETTINGS_KEY_DESTINATION_DIR, os.path.normpath(tmp_text)
    )
  else:
    tmp_settings.remove(SETTINGS_KEY_DESTINATION_DIR)
  tmp_settings.sync()


def openh264_cache_dir(platform: str | None = None) -> pathlib.Path:
  """Returns the per-user cache folder where Cisco's binary is stored.

  Args:
    platform: Optional ``sys.platform`` override.

  Returns:
    Path to the OpenH264 cache directory.
  """
  tmp_platform = _normalize_platform(platform)
  if tmp_platform == "win32":
    tmp_base = pathlib.Path(
      os.environ.get("LOCALAPPDATA")
      or (pathlib.Path.home() / "AppData" / "Local")
    )
    return tmp_base / "PyMOL-Open-Source" / "Cache" / "openh264"
  if tmp_platform == "darwin":
    return (
      pathlib.Path.home()
      / "Library"
      / "Caches"
      / "PyMOL-Open-Source"
      / "openh264"
    )
  tmp_xdg = os.environ.get("XDG_CACHE_HOME")
  tmp_base = (
    pathlib.Path(tmp_xdg) if tmp_xdg else (pathlib.Path.home() / ".cache")
  )
  return tmp_base / "PyMOL-Open-Source" / "openh264"


def _file_sha256(path: pathlib.Path) -> str:
  """Computes a file's SHA-256 digest, cached by stat metadata.

  Args:
    path: Existing file to hash.

  Returns:
    Lowercase hexadecimal SHA-256 digest.
  """
  tmp_stat = path.stat()
  tmp_key = (str(path), tmp_stat.st_mtime_ns, tmp_stat.st_size)
  tmp_cached = _HASH_CACHE.get(tmp_key)
  if tmp_cached is not None:
    return tmp_cached
  tmp_hasher = hashlib.sha256()
  with open(path, "rb") as tmp_handle:
    while tmp_chunk := tmp_handle.read(65536):
      tmp_hasher.update(tmp_chunk)
  tmp_digest = tmp_hasher.hexdigest()
  _HASH_CACHE[tmp_key] = tmp_digest
  return tmp_digest


def cached_openh264_path(platform: str | None = None) -> pathlib.Path | None:
  """Returns the cached Cisco OpenH264 binary path if present and verified.

  Args:
    platform: Optional ``sys.platform`` override.

  Returns:
    Verified binary path, or ``None`` if absent, unsupported, or tampered.
  """
  tmp_platform = _normalize_platform(platform)
  tmp_asset = OPENH264_ASSETS.get(tmp_platform)
  if tmp_asset is None:
    return None
  tmp_path = openh264_cache_dir(tmp_platform) / tmp_asset.filename
  if not tmp_path.is_file():
    return None
  if _file_sha256(tmp_path) != tmp_asset.sha256:
    return None
  return tmp_path


def download_openh264(
  platform: str | None = None,
  progress_callback: Callable[[int, int], None] | None = None,
  timeout: float = 60.0,
) -> pathlib.Path:
  """Downloads, decompresses, and SHA-256-verifies Cisco's OpenH264 binary.

  Args:
    platform: Optional ``sys.platform`` override.
    progress_callback: Optional ``(bytes_downloaded, total_bytes)`` hook.
    timeout: Network timeout in seconds.

  Returns:
    Path to the verified binary inside the user's cache folder.

  Raises:
    RuntimeError: The platform has no pinned OpenH264 release.
    ValueError: The decompressed binary failed SHA-256 verification.
    OSError: Network or filesystem I/O failed.
  """
  tmp_platform = _normalize_platform(platform)
  tmp_asset = OPENH264_ASSETS.get(tmp_platform)
  if tmp_asset is None:
    raise RuntimeError(
      f"OpenH264 download is not configured for platform {tmp_platform!r}"
    )
  tmp_dir = openh264_cache_dir(tmp_platform)
  tmp_dir.mkdir(parents=True, exist_ok=True)
  tmp_dest = tmp_dir / tmp_asset.filename
  tmp_handle = tempfile.NamedTemporaryFile(
    dir=tmp_dir, prefix=f".{tmp_asset.filename}.tmp.", delete=False
  )
  tmp_temp = pathlib.Path(tmp_handle.name)
  tmp_handle.close()
  tmp_request = urllib.request.Request(
    tmp_asset.url, headers={"User-Agent": "PyMOL-Open-Source"}
  )
  tmp_decompressor = bz2.BZ2Decompressor()
  tmp_hasher = hashlib.sha256()
  tmp_downloaded = 0
  try:
    with (
      urllib.request.urlopen(tmp_request, timeout=timeout) as tmp_response,
      open(tmp_temp, "wb") as tmp_out,
    ):
      tmp_total = int(tmp_response.headers.get("Content-Length") or 0)
      while tmp_chunk := tmp_response.read(65536):
        tmp_downloaded += len(tmp_chunk)
        tmp_raw = tmp_decompressor.decompress(tmp_chunk)
        if tmp_raw:
          tmp_hasher.update(tmp_raw)
          tmp_out.write(tmp_raw)
        if progress_callback is not None:
          progress_callback(tmp_downloaded, tmp_total)
    if not tmp_decompressor.eof:
      raise ValueError("Truncated bzip2 stream from Cisco OpenH264 download")
    tmp_digest = tmp_hasher.hexdigest()
    if tmp_digest != tmp_asset.sha256:
      raise ValueError(
        f"OpenH264 SHA-256 mismatch: expected {tmp_asset.sha256}, "
        f"got {tmp_digest}"
      )
    if tmp_platform != "win32":
      tmp_temp.chmod(0o755)
    os.replace(tmp_temp, tmp_dest)
  finally:
    if tmp_temp.exists():
      tmp_temp.unlink()
  _HASH_CACHE.clear()
  return tmp_dest


def enable_openh264(
  progress_callback: Callable[[int, int], None] | None = None,
) -> pathlib.Path:
  """Downloads Cisco's OpenH264 if not cached and enables it in ``QSettings``.

  Args:
    progress_callback: Optional ``(bytes_downloaded, total_bytes)`` hook.

  Returns:
    Path to the verified OpenH264 binary in the user's cache.
  """
  tmp_path = cached_openh264_path()
  if tmp_path is None:
    tmp_path = download_openh264(progress_callback=progress_callback)
  try:
    set_openh264_preference(True)
  except ImportError:
    pass
  return tmp_path


def disable_openh264() -> None:
  """Records that the user opted out of using Cisco's OpenH264 encoder."""
  set_openh264_preference(False)


def bundled_ffmpeg_path() -> str | None:
  """Locates the app bundle's own ffmpeg executable, if present.

  Returns:
    Path to bundled ``ffmpeg`` / ``ffmpeg.exe``, or ``None``.
  """
  tmp_override = os.environ.get(BUNDLED_FFMPEG_ENV_VAR)
  if tmp_override and os.path.isfile(tmp_override):
    return tmp_override
  tmp_app_root = os.environ.get("PYMOL_APP_ROOT")
  if not tmp_app_root:
    return None
  tmp_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
  tmp_candidate = pathlib.Path(tmp_app_root) / "ffmpeg" / tmp_name
  if tmp_candidate.is_file():
    return str(tmp_candidate)
  return None


def _subprocess_kwargs() -> dict[str, object]:
  """Returns platform-appropriate subprocess flags (hides console on Win32).

  Returns:
    Keyword arguments for ``subprocess.run``.
  """
  if sys.platform == "win32":
    return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
  return {}


def list_ffmpeg_encoders(ffmpeg_path: str) -> set[str]:
  """Queries an ffmpeg binary for its supported encoders via ``-encoders``.

  Args:
    ffmpeg_path: Path or command name of the ffmpeg executable.

  Returns:
    Set of supported encoder names, or empty set on error.
  """
  try:
    tmp_mtime = os.stat(ffmpeg_path).st_mtime_ns
  except OSError:
    tmp_mtime = 0
  tmp_key = (ffmpeg_path, tmp_mtime)
  tmp_cached = _ENCODERS_CACHE.get(tmp_key)
  if tmp_cached is not None:
    return tmp_cached
  try:
    tmp_result = subprocess.run(
      [ffmpeg_path, "-hide_banner", "-encoders"],
      capture_output=True,
      encoding="utf-8",
      errors="replace",
      check=False,
      timeout=15,
      **_subprocess_kwargs(),
    )
  except (OSError, subprocess.SubprocessError):
    return set()
  if tmp_result.returncode != 0:
    return set()
  tmp_encoders: set[str] = set()
  for tmp_line in tmp_result.stdout.splitlines():
    tmp_match = _ENCODER_LINE_RE.match(tmp_line)
    if tmp_match is not None:
      tmp_encoders.add(tmp_match.group(1))
  _ENCODERS_CACHE[tmp_key] = tmp_encoders
  return tmp_encoders


def _probe_encoder(
  ffmpeg_path: str, encoder: str, extra_args: list[str]
) -> bool:
  """Tests whether an encoder actually opens by encoding one raw frame to null.

  Args:
    ffmpeg_path: Path to the ffmpeg executable.
    encoder: Video encoder name (``-c:v``).
    extra_args: Additional encoder flags needed for the probe.

  Returns:
    ``True`` if ffmpeg exits 0, else ``False``.
  """
  tmp_key = (ffmpeg_path, encoder, tuple(extra_args))
  tmp_cached = _PROBE_CACHE.get(tmp_key)
  if tmp_cached is not None:
    return tmp_cached
  tmp_frame = b"\x80" * (64 * 64 * 3 // 2)
  tmp_command = [
    ffmpeg_path,
    "-v",
    "error",
    "-f",
    "rawvideo",
    "-pix_fmt",
    "yuv420p",
    "-s",
    "64x64",
    "-r",
    "1",
    "-i",
    "pipe:0",
    "-frames:v",
    "1",
    "-c:v",
    encoder,
    *extra_args,
    "-f",
    "null",
    "-",
  ]
  try:
    tmp_result = subprocess.run(
      tmp_command,
      input=tmp_frame,
      capture_output=True,
      check=False,
      timeout=15,
      **_subprocess_kwargs(),
    )
    tmp_ok = tmp_result.returncode == 0
  except (OSError, subprocess.SubprocessError):
    tmp_ok = False
  _PROBE_CACHE[tmp_key] = tmp_ok
  return tmp_ok


def probe_h264_mf(ffmpeg_path: str) -> bool:
  """Checks whether Media Foundation H.264 works (False on Windows N).

  Args:
    ffmpeg_path: Path to the ffmpeg executable.

  Returns:
    ``True`` if ``h264_mf`` can initialize and encode, else ``False``.
  """
  return _probe_encoder(
    ffmpeg_path, "h264_mf", ["-rate_control", "quality", "-quality", "80"]
  )


def probe_user_openh264(ffmpeg_path: str) -> bool:
  """Checks whether a user-installed ffmpeg has a working ``libopenh264``.

  Args:
    ffmpeg_path: Path to the user's ffmpeg executable.

  Returns:
    ``True`` if ``libopenh264`` works without PyMOL's cache env var.
  """
  return _probe_encoder(ffmpeg_path, "libopenh264", [])


def _candidate_executables(
  first_ffmpeg: str | None, bundled_ffmpeg: str | None
) -> list[tuple[str, bool]]:
  """Builds ordered ``(ffmpeg_path, is_bundled)`` candidates without dupes.

  Args:
    first_ffmpeg: First ffmpeg found on ``PATH``, or ``None``.
    bundled_ffmpeg: Path to the app's bundled ffmpeg, or ``None``.

  Returns:
    Deduplicated list of ``(executable, is_bundled)`` tuples.
  """
  tmp_candidates: list[tuple[str, bool]] = []
  tmp_bundled_real = (
    os.path.realpath(bundled_ffmpeg) if bundled_ffmpeg else None
  )
  if first_ffmpeg:
    tmp_is_bundled = (
      tmp_bundled_real is not None
      and os.path.realpath(first_ffmpeg) == tmp_bundled_real
    )
    tmp_candidates.append((first_ffmpeg, tmp_is_bundled))
  if bundled_ffmpeg and (
    not first_ffmpeg or os.path.realpath(first_ffmpeg) != tmp_bundled_real
  ):
    tmp_candidates.append((bundled_ffmpeg, True))
  return tmp_candidates


def _select_non_openh264(
  candidates: list[tuple[str, bool]], platform: str
) -> H264Selection | None:
  """Selects ``libx264``, ``h264_mf``, ``h264_videotoolbox``, or user OpenH264.

  Args:
    candidates: Ordered ``(executable, is_bundled)`` pairs.
    platform: Normalized platform string.

  Returns:
    An ``H264Selection`` if a native/system encoder works, else ``None``.
  """
  for tmp_exe, tmp_is_bundled in candidates:
    tmp_encoders = list_ffmpeg_encoders(tmp_exe)
    if "libx264" in tmp_encoders:
      return H264Selection(tmp_exe, "libx264", {})
    if (
      platform == "win32"
      and "h264_mf" in tmp_encoders
      and probe_h264_mf(tmp_exe)
    ):
      return H264Selection(tmp_exe, "h264_mf", {})
    if platform == "darwin" and "h264_videotoolbox" in tmp_encoders:
      return H264Selection(tmp_exe, "h264_videotoolbox", {})
    if (
      not tmp_is_bundled
      and "libopenh264" in tmp_encoders
      and probe_user_openh264(tmp_exe)
    ):
      return H264Selection(tmp_exe, "libopenh264", {})
  return None


def select_h264_encoder(
  first_ffmpeg: str | None,
  bundled_ffmpeg: str | None = None,
  platform: str | None = None,
) -> H264Selection | None:
  """Selects the best usable H.264 encoder across user and bundled ffmpeg.

  Args:
    first_ffmpeg: First ffmpeg found on ``PATH``, or ``None``.
    bundled_ffmpeg: Path to the bundled ffmpeg, or ``None``.
    platform: Optional ``sys.platform`` override.

  Returns:
    Resolved ``H264Selection``, or ``None`` if no H.264 encoder is usable.
  """
  tmp_platform = _normalize_platform(platform)
  tmp_candidates = _candidate_executables(first_ffmpeg, bundled_ffmpeg)
  tmp_direct = _select_non_openh264(tmp_candidates, tmp_platform)
  if tmp_direct is not None:
    return tmp_direct

  if openh264_preference() is False:
    return None
  tmp_cached = cached_openh264_path(tmp_platform)
  if tmp_cached is None:
    return None
  for tmp_exe, tmp_is_bundled in tmp_candidates:
    if tmp_is_bundled and "libopenh264" in list_ffmpeg_encoders(tmp_exe):
      return H264Selection(
        tmp_exe, "libopenh264", {OPENH264_ENV_VAR: str(tmp_cached)}
      )
  return None


def needs_openh264_option(
  first_ffmpeg: str | None,
  bundled_ffmpeg: str | None = None,
  platform: str | None = None,
) -> bool:
  """Reports whether the Movie Export dialog should offer Cisco OpenH264.

  Args:
    first_ffmpeg: First ffmpeg found on ``PATH``, or ``None``.
    bundled_ffmpeg: Path to the bundled ffmpeg, or ``None``.
    platform: Optional ``sys.platform`` override.

  Returns:
    ``True`` on Linux or Windows N when no native H.264 encoder works and
    ``libopenh264`` is compiled in.
  """
  tmp_platform = _normalize_platform(platform)
  if tmp_platform not in OPENH264_ASSETS:
    return False
  tmp_candidates = _candidate_executables(first_ffmpeg, bundled_ffmpeg)
  if _select_non_openh264(tmp_candidates, tmp_platform) is not None:
    return False
  return any(
    "libopenh264" in list_ffmpeg_encoders(tmp_exe)
    for tmp_exe, _ in tmp_candidates
  )


def _target_bitrate_kbps(
  width: int, height: int, fps: float, quality: int
) -> int:
  """Computes a monotonic target bitrate (kbps) for bitrate-controlled H.264.

  Args:
    width: Video width in pixels (defaults to 1280 if unknown).
    height: Video height in pixels (defaults to 720 if unknown).
    fps: Frames per second.
    quality: Quality setting clamped to ``0..100``.

  Returns:
    Target bitrate in kilobits per second.
  """
  tmp_width = width if width > 0 else 1280
  tmp_height = height if height > 0 else 720
  tmp_fps = fps if fps > 0 else 30.0
  tmp_bpp = 0.04 + ((quality / 100.0) ** 2) * 0.46
  return max(
    200, int(round(tmp_width * tmp_height * tmp_fps * tmp_bpp / 1000.0))
  )


def build_ffmpeg_args(
  ffmpeg_path: str,
  input_pattern: str,
  output_path: str,
  fps: float,
  quality: int,
  width: int = 0,
  height: int = 0,
  h264: H264Selection | None = None,
) -> tuple[list[str], dict[str, str]]:
  """Builds the ffmpeg command list and extra environment for one movie export.

  Args:
    ffmpeg_path: Fallback ffmpeg path for non-H.264 formats.
    input_pattern: Frame sequence input pattern (e.g. ``mov%04d.png``).
    output_path: Output movie file path.
    fps: Movie frame rate in frames per second.
    quality: PyMOL ``movie_quality`` value (0..100).
    width: Video width in pixels (used for OpenH264 bitrate scaling).
    height: Video height in pixels (used for OpenH264 bitrate scaling).
    h264: Resolved ``H264Selection`` required for ``.mp4`` and ``.mov``.

  Returns:
    Tuple of ``(argv, extra_env)``.

  Raises:
    RuntimeError: Output is ``.mp4`` or ``.mov`` and ``h264`` is ``None``.
  """
  tmp_quality = max(0, min(100, int(quality)))
  tmp_ext = pathlib.Path(output_path).suffix.lower()
  tmp_fps = f"{fps:.3f}"
  tmp_exe = (
    h264.ffmpeg_path if (tmp_ext in (".mp4", ".mov") and h264) else ffmpeg_path
  )
  tmp_base = [
    tmp_exe,
    "-y",
    "-f",
    "image2",
    "-framerate",
    tmp_fps,
    "-i",
    input_pattern,
  ]

  if tmp_ext == ".webm":
    tmp_crf = max(15, min(63, round(63 - tmp_quality * 0.48)))
    return [
      *tmp_base,
      "-c:v",
      "libvpx-vp9",
      "-pix_fmt",
      "yuv420p",
      "-b:v",
      "0",
      "-crf",
      str(tmp_crf),
      output_path,
    ], {}

  if tmp_ext in (".mpg", ".mpeg"):
    tmp_qscale = max(1, min(31, round(31 - tmp_quality * 0.29)))
    return [
      *tmp_base,
      "-c:v",
      "mpeg1video",
      "-q:v",
      str(tmp_qscale),
      output_path,
    ], {}

  if tmp_ext in (".mp4", ".mov"):
    if h264 is None:
      raise RuntimeError(missing_h264_message())
    tmp_codec = h264.encoder
    tmp_codec_args: list[str]
    if tmp_codec == "libx264":
      tmp_crf = max(14, min(45, round(45 - tmp_quality * 0.31)))
      tmp_codec_args = ["-c:v", "libx264", "-crf", str(tmp_crf)]
    elif tmp_codec == "h264_videotoolbox":
      tmp_kbps = _target_bitrate_kbps(width, height, fps, tmp_quality)
      tmp_codec_args = [
        "-c:v",
        "h264_videotoolbox",
        "-allow_sw",
        "1",
        "-b:v",
        f"{tmp_kbps}k",
      ]
    elif tmp_codec == "h264_mf":
      tmp_quality_value = max(1, min(100, tmp_quality))
      tmp_codec_args = [
        "-c:v",
        "h264_mf",
        "-rate_control",
        "quality",
        "-quality",
        str(tmp_quality_value),
      ]
    else:
      tmp_kbps = _target_bitrate_kbps(width, height, fps, tmp_quality)
      tmp_max_kbps = round(tmp_kbps * 1.5)
      tmp_codec_args = [
        "-c:v",
        tmp_codec,
        "-b:v",
        f"{tmp_kbps}k",
        "-maxrate",
        f"{tmp_max_kbps}k",
      ]
    return [
      *tmp_base,
      *tmp_codec_args,
      "-pix_fmt",
      "yuv420p",
      "-movflags",
      "+faststart",
      output_path,
    ], dict(h264.env)

  tmp_crf = 10 if tmp_quality > 90 else 15 if tmp_quality > 80 else 20
  return [
    *tmp_base,
    "-crf",
    str(tmp_crf),
    "-pix_fmt",
    "yuv420p",
    output_path,
  ], {}


def format_encode_error(encoder_name: str, returncode: int, stderr: str) -> str:
  """Formats a clear user-facing error message from an ffmpeg failure.

  Args:
    encoder_name: Name of the encoder or tool that failed.
    returncode: Non-zero process exit status.
    stderr: Captured standard error output.

  Returns:
    Concise error message naming the encoder, exit code, and last detail.
  """
  tmp_lines = [
    tmp_line.strip() for tmp_line in stderr.splitlines() if tmp_line.strip()
  ]
  tmp_detail = tmp_lines[-1] if tmp_lines else "unknown error"
  return (
    f"Movie export failed using '{encoder_name}' (exit status {returncode}): "
    f"{tmp_detail}"
  )


def missing_h264_message(platform: str | None = None) -> str:
  """Returns the headless/CLI error message when no H.264 encoder is usable.

  Args:
    platform: Optional ``sys.platform`` override.

  Returns:
    Actionable error message naming the missing encoder and how to enable it.
  """
  tmp_platform = _normalize_platform(platform)
  if tmp_platform in OPENH264_ASSETS:
    return (
      "No H.264 encoder is available for MP4/MOV export. "
      "Run pymol3.movie.enable_openh264() to download Cisco's OpenH264 "
      "encoder, or export to .webm or .gif instead."
    )
  return (
    "No H.264 encoder is available for MP4/MOV export. "
    "Install ffmpeg with H.264 support or export to .webm or .gif instead."
  )
