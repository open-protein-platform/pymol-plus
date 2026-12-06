# SPDX-License-Identifier: BSD-3-Clause
"""Verifies LGPL FFmpeg builds for license, encoders, deps, and encoding."""

import argparse
import os
import pathlib
import re
import struct
import subprocess
import sys
import tempfile
import zlib
from collections.abc import Sequence


REQUIRED_ENCODERS: dict[str, tuple[str, ...]] = {
  "linux-x86_64": ("libopenh264", "libvpx-vp9", "gif", "mpeg1video", "png"),
  "macos-arm64": (
    "h264_videotoolbox",
    "libvpx-vp9",
    "gif",
    "mpeg1video",
    "png",
  ),
  "macos-x86_64": (
    "h264_videotoolbox",
    "libvpx-vp9",
    "gif",
    "mpeg1video",
    "png",
  ),
  "windows-x86_64": (
    "h264_mf",
    "libopenh264",
    "libvpx-vp9",
    "gif",
    "mpeg1video",
    "png",
  ),
}
"""Encoders expected in `ffmpeg -encoders` for each target platform."""

FORBIDDEN_ENCODERS: tuple[str, ...] = ("libx264", "libx265", "libxvid")
"""GPL encoders that must never appear in the LGPL build."""

REQUIRED_MUXERS: tuple[str, ...] = (
  "mp4",
  "mov",
  "webm",
  "gif",
  "mpeg",
  "image2",
  "null",
)
"""Muxers expected in `ffmpeg -muxers` across all platforms."""

_FORBIDDEN_WINDOWS_DLL_PREFIXES: tuple[str, ...] = (
  "libgcc",
  "libstdc++",
  "libwinpthread",
  "mfplat",
  "openh264",
  "zlib",
)
"""DLL name prefixes forbidden in ffmpeg.exe static PE imports."""

_ENCODER_LINE_RE = re.compile(r"^\s*[VAS][A-Z.]{5}\s+([^\s]+)\s+")
"""Matches one encoder line in `ffmpeg -encoders` output."""

_MUXER_LINE_RE = re.compile(r"^\s*[D ][E ]\s+([^\s]+)\s+")
"""Matches one format line in `ffmpeg -muxers` output."""


def check_lgpl_build(license_output: str, buildconf_output: str) -> list[str]:
  """Verifies that FFmpeg was built as LGPL without GPL or nonfree flags.

  Args:
    license_output: Stdout from `ffmpeg -L`.
    buildconf_output: Stdout from `ffmpeg -buildconf`.

  Returns:
    Error descriptions, empty when the build is clean LGPL.
  """
  tmp_errors: list[str] = []
  tmp_license = " ".join(license_output.split())
  if "--enable-gpl" in buildconf_output:
    tmp_errors.append("FFmpeg buildconf contains --enable-gpl")
  if "--enable-nonfree" in buildconf_output:
    tmp_errors.append("FFmpeg buildconf contains --enable-nonfree")
  if "Lesser General Public License" not in tmp_license:
    tmp_errors.append("ffmpeg -L does not state Lesser General Public License")
  tmp_without_lesser = tmp_license.replace(
    "Lesser General Public License", ""
  )
  if "GNU General Public License" in tmp_without_lesser:
    tmp_errors.append("ffmpeg -L states GNU General Public License (GPL)")
  return tmp_errors


def parse_encoders(encoders_output: str) -> set[str]:
  """Extracts encoder names from `ffmpeg -encoders` output.

  Args:
    encoders_output: Stdout from `ffmpeg -encoders`.

  Returns:
    Set of listed encoder names.
  """
  tmp_encoders: set[str] = set()
  for tmp_line in encoders_output.splitlines():
    tmp_match = _ENCODER_LINE_RE.match(tmp_line)
    if tmp_match is not None:
      tmp_encoders.add(tmp_match.group(1))
  return tmp_encoders


def check_encoders(encoders_output: str, platform: str) -> list[str]:
  """Checks required and forbidden encoders for a platform.

  Args:
    encoders_output: Stdout from `ffmpeg -encoders`.
    platform: Target platform identifier.

  Returns:
    Error descriptions, empty when all encoder expectations pass.
  """
  if platform not in REQUIRED_ENCODERS:
    return [f"unknown platform {platform!r}"]
  tmp_present = parse_encoders(encoders_output)
  tmp_errors: list[str] = []
  for tmp_name in REQUIRED_ENCODERS[platform]:
    if tmp_name not in tmp_present:
      tmp_errors.append(
        f"missing required encoder {tmp_name!r} for {platform}"
      )
  for tmp_name in FORBIDDEN_ENCODERS:
    if tmp_name in tmp_present:
      tmp_errors.append(f"forbidden GPL encoder {tmp_name!r} present")
  return tmp_errors


def parse_muxers(muxers_output: str) -> set[str]:
  """Extracts muxer names from `ffmpeg -muxers` output.

  Args:
    muxers_output: Stdout from `ffmpeg -muxers`.

  Returns:
    Set of listed muxer names (comma-separated aliases split).
  """
  tmp_muxers: set[str] = set()
  for tmp_line in muxers_output.splitlines():
    if "E" not in tmp_line[:4]:
      continue
    tmp_match = _MUXER_LINE_RE.match(tmp_line)
    if tmp_match is not None and tmp_match.group(1) != "=":
      tmp_muxers.update(tmp_match.group(1).split(","))
  return tmp_muxers


def check_muxers(muxers_output: str) -> list[str]:
  """Checks that every required muxer is present in `ffmpeg -muxers`.

  Args:
    muxers_output: Stdout from `ffmpeg -muxers`.

  Returns:
    Error descriptions, empty when all required muxers exist.
  """
  tmp_present = parse_muxers(muxers_output)
  return [
    f"missing required muxer {tmp_name!r}"
    for tmp_name in REQUIRED_MUXERS
    if tmp_name not in tmp_present
  ]


def _env_without_openh264(env: dict[str, str] | None = None) -> dict[str, str]:
  """Returns an environment copy without PYMOL_OPENH264_PATH.

  Args:
    env: Source environment mapping, or None to read ``os.environ``.

  Returns:
    Copy of the mapping without ``PYMOL_OPENH264_PATH``.
  """
  tmp_source = os.environ if env is None else env
  return {
    tmp_key: tmp_value
    for tmp_key, tmp_value in tmp_source.items()
    if tmp_key != "PYMOL_OPENH264_PATH"
  }


def check_windows_imports(imported_dlls: Sequence[str]) -> list[str]:
  """Checks that Windows ffmpeg.exe has no forbidden static DLL imports.

  Args:
    imported_dlls: DLL names from ffmpeg.exe's PE import table.

  Returns:
    Error descriptions, empty when all imports are allowed.
  """
  tmp_errors: list[str] = []
  for tmp_dll in imported_dlls:
    tmp_lower = tmp_dll.lower()
    if any(
      tmp_lower.startswith(tmp_prefix)
      for tmp_prefix in _FORBIDDEN_WINDOWS_DLL_PREFIXES
    ):
      tmp_errors.append(f"forbidden static Windows DLL import: {tmp_dll}")
  return tmp_errors


def check_macos_dylibs(otool_output: str) -> list[str]:
  """Checks that macOS ffmpeg only links Apple system dylibs.

  Args:
    otool_output: Stdout from `otool -L <ffmpeg>`.

  Returns:
    Error descriptions, empty when all dylibs are system or bundle paths.
  """
  tmp_errors: list[str] = []
  for tmp_line in otool_output.splitlines()[1:]:
    tmp_stripped = tmp_line.strip()
    if not tmp_stripped:
      continue
    tmp_path = tmp_stripped.split(" (", 1)[0]
    if not tmp_path.startswith(
      ("/System/Library/", "/usr/lib/", "@executable_path/", "@loader_path/")
    ):
      tmp_errors.append(f"non-system macOS dylib dependency: {tmp_path}")
  return tmp_errors


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
  """Serializes one PNG chunk with length and CRC32.

  Args:
    tag: Four-byte chunk type.
    payload: Chunk data bytes.

  Returns:
    Encoded PNG chunk bytes.
  """
  tmp_crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
  return (
    struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", tmp_crc)
  )


def _write_test_png(
  path: pathlib.Path, width: int = 64, height: int = 64
) -> None:
  """Writes a small valid RGB PNG image without external dependencies.

  Args:
    path: Output file path.
    width: Image width in pixels.
    height: Image height in pixels.
  """
  tmp_ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
  tmp_row = b"\x00" + (b"\x20\x60\xc0" * width)
  tmp_idat = zlib.compress(tmp_row * height)
  tmp_bytes = (
    b"\x89PNG\r\n\x1a\n"
    + _png_chunk(b"IHDR", tmp_ihdr)
    + _png_chunk(b"IDAT", tmp_idat)
    + _png_chunk(b"IEND", b"")
  )
  path.write_bytes(tmp_bytes)


def _run_ffmpeg(
  ffmpeg_path: pathlib.Path,
  args: Sequence[str],
  env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
  """Runs ffmpeg and returns its captured output.

  Args:
    ffmpeg_path: Path to the ffmpeg executable.
    args: Command-line arguments after the executable.
    env: Optional environment override.

  Returns:
    Completed process with decoded stdout and stderr.
  """
  return subprocess.run(
    [str(ffmpeg_path), *args],
    capture_output=True,
    encoding="utf-8",
    errors="replace",
    env=env,
    check=False,
    timeout=120,
  )


def _smoke_jobs(
  input_pattern: str, out_dir: pathlib.Path, platform: str
) -> list[tuple[str, list[str]]]:
  """Builds smoke-encode commands for a target platform.

  Args:
    input_pattern: Input PNG frame printf pattern.
    out_dir: Temporary output directory.
    platform: Target platform identifier.

  Returns:
    List of (label, ffmpeg arguments) pairs.
  """
  tmp_common = ["-y", "-f", "image2", "-framerate", "10", "-i", input_pattern]
  tmp_jobs: list[tuple[str, list[str]]] = [
    (
      "webm",
      [
        *tmp_common,
        "-c:v",
        "libvpx-vp9",
        "-b:v",
        "0",
        "-crf",
        "30",
        str(out_dir / "out.webm"),
      ],
    ),
    (
      "gif-palette",
      [*tmp_common, "-vf", "palettegen", str(out_dir / "palette.png")],
    ),
    (
      "gif",
      [
        *tmp_common,
        "-i",
        str(out_dir / "palette.png"),
        "-lavfi",
        "fps=10 [x]; [x][1:v] paletteuse",
        str(out_dir / "out.gif"),
      ],
    ),
    (
      "mpg",
      [
        *tmp_common,
        "-c:v",
        "mpeg1video",
        "-q:v",
        "4",
        str(out_dir / "out.mpg"),
      ],
    ),
  ]
  if platform.startswith("macos-"):
    tmp_jobs.append((
      "mp4-videotoolbox",
      [
        *tmp_common,
        "-c:v",
        "h264_videotoolbox",
        "-allow_sw",
        "1",
        "-pix_fmt",
        "yuv420p",
        str(out_dir / "out.mp4"),
      ],
    ))
  elif platform == "windows-x86_64":
    tmp_jobs.append((
      "mp4-mf",
      [
        *tmp_common,
        "-c:v",
        "h264_mf",
        "-pix_fmt",
        "yuv420p",
        str(out_dir / "out.mp4"),
      ],
    ))
  return tmp_jobs


def verify_binary(ffmpeg_path: pathlib.Path, platform: str) -> list[str]:
  """Runs static, license, encoder, and smoke-encode checks on ffmpeg.

  Args:
    ffmpeg_path: Path to the built ffmpeg binary.
    platform: Target platform identifier.

  Returns:
    List of error strings, empty when every check passes.
  """
  tmp_errors: list[str] = []
  tmp_license = _run_ffmpeg(ffmpeg_path, ["-L"])
  tmp_buildconf = _run_ffmpeg(ffmpeg_path, ["-buildconf"])
  tmp_encoders = _run_ffmpeg(ffmpeg_path, ["-encoders"])
  tmp_muxers = _run_ffmpeg(ffmpeg_path, ["-muxers"])
  for tmp_name, tmp_result in (
    ("-L", tmp_license),
    ("-buildconf", tmp_buildconf),
    ("-encoders", tmp_encoders),
    ("-muxers", tmp_muxers),
  ):
    if tmp_result.returncode != 0:
      tmp_errors.append(
        f"ffmpeg {tmp_name} failed: {tmp_result.stderr.strip()}"
      )
  tmp_errors.extend(check_lgpl_build(tmp_license.stdout, tmp_buildconf.stdout))
  tmp_errors.extend(check_encoders(tmp_encoders.stdout, platform))
  tmp_errors.extend(check_muxers(tmp_muxers.stdout))

  if platform.startswith("macos-"):
    tmp_otool = subprocess.run(
      ["otool", "-L", str(ffmpeg_path)],
      capture_output=True,
      encoding="utf-8",
      errors="replace",
      check=False,
      timeout=30,
    )
    if tmp_otool.returncode != 0:
      tmp_errors.append(f"otool -L failed: {tmp_otool.stderr.strip()}")
    else:
      tmp_errors.extend(check_macos_dylibs(tmp_otool.stdout))

  tmp_clean_env = _env_without_openh264()
  with tempfile.TemporaryDirectory() as tmp_dir_str:
    tmp_dir = pathlib.Path(tmp_dir_str)
    for tmp_index in (1, 2):
      _write_test_png(tmp_dir / f"mov{tmp_index:04d}.png")
    tmp_in = str(tmp_dir / "mov%04d.png")
    for tmp_label, tmp_command_args in _smoke_jobs(tmp_in, tmp_dir, platform):
      tmp_result = _run_ffmpeg(ffmpeg_path, tmp_command_args, env=tmp_clean_env)
      tmp_out = pathlib.Path(tmp_command_args[-1])
      if (
        tmp_result.returncode != 0
        or not tmp_out.is_file()
        or tmp_out.stat().st_size == 0
      ):
        tmp_errors.append(
          f"{tmp_label} smoke encode failed (rc={tmp_result.returncode}): "
          f"{tmp_result.stderr.strip()}"
        )

    if platform in ("linux-x86_64", "windows-x86_64"):
      tmp_stub_res = _run_ffmpeg(
        ffmpeg_path,
        [
          "-y",
          "-f",
          "image2",
          "-framerate",
          "10",
          "-i",
          tmp_in,
          "-c:v",
          "libopenh264",
          "-f",
          "null",
          "-",
        ],
        env=tmp_clean_env,
      )
      if tmp_stub_res.returncode == 0:
        tmp_errors.append(
          "libopenh264 encode succeeded without PYMOL_OPENH264_PATH"
        )
      elif "PYMOL_OPENH264_PATH" not in tmp_stub_res.stderr:
        tmp_errors.append(
          "libopenh264 stub error did not mention PYMOL_OPENH264_PATH: "
          f"{tmp_stub_res.stderr.strip()}"
        )

  return tmp_errors


def main(argv: Sequence[str]) -> int:
  """CLI entrypoint to verify a built ffmpeg binary.

  Args:
    argv: Arguments after the program name.

  Returns:
    0 if all checks pass, 1 otherwise.
  """
  tmp_parser = argparse.ArgumentParser(description=__doc__)
  tmp_parser.add_argument("--ffmpeg", required=True, type=pathlib.Path)
  tmp_parser.add_argument(
    "--platform", required=True, choices=tuple(REQUIRED_ENCODERS.keys())
  )
  tmp_parsed = tmp_parser.parse_args(argv)
  tmp_errors = verify_binary(tmp_parsed.ffmpeg, tmp_parsed.platform)
  if tmp_errors:
    for tmp_error in tmp_errors:
      print(f"verify_ffmpeg: {tmp_error}", file=sys.stderr)
    return 1
  print(f"verify_ffmpeg: {tmp_parsed.ffmpeg} ({tmp_parsed.platform}) OK")
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
