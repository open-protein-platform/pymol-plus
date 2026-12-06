# SPDX-License-Identifier: BSD-3-Clause
"""Verifies LGPL FFmpeg builds for license, encoders, deps, and encoding."""

import argparse
import ast
import importlib.util
import os
import pathlib
import platform as host_platform
import re
import struct
import subprocess
import sys
import tempfile
import zlib
from collections.abc import Sequence


_COMMON_ENCODERS: tuple[str, ...] = ("libvpx-vp9", "gif", "mpeg1video", "png")
"""Encoders present in every platform's LGPL FFmpeg build."""

REQUIRED_ENCODERS: dict[str, tuple[str, ...]] = {
  "linux-x86_64": ("libopenh264", *_COMMON_ENCODERS),
  "macos-arm64": ("h264_videotoolbox", *_COMMON_ENCODERS),
  "macos-x86_64": ("h264_videotoolbox", *_COMMON_ENCODERS),
  "windows-x86_64": ("h264_mf", "libopenh264", *_COMMON_ENCODERS),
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
  "lib",
  "msys-",
  "mfplat",
  "openh264",
  "zlib",
)
"""DLL name prefixes forbidden in ffmpeg.exe static PE imports."""

_ENCODER_LINE_RE = re.compile(r"^\s*[VAS][A-Z.]{5}\s+([^\s]+)\s+")
"""Matches one encoder line in `ffmpeg -encoders` output."""

_MUXER_LINE_RE = re.compile(r"^\s*[D ][E ]\s+([^\s]+)\s+")
"""Matches one format line in `ffmpeg -muxers` output."""

_DISTRIBUTION_DIR = pathlib.Path(__file__).resolve().parent.parent
"""Root `distribution/` folder holding platform binary inspection helpers."""


def detect_platform() -> str:
  """Detects the host platform identifier matching ``REQUIRED_ENCODERS``.

  Returns:
    One of ``linux-x86_64``, ``macos-arm64``, ``macos-x86_64``, or
    ``windows-x86_64``.

  Raises:
    ValueError: The host OS or CPU architecture is unsupported.
  """
  tmp_arch = host_platform.machine().lower()
  if sys.platform.startswith("linux") and tmp_arch in ("x86_64", "amd64"):
    return "linux-x86_64"
  if sys.platform == "darwin":
    if tmp_arch == "arm64":
      return "macos-arm64"
    if tmp_arch in ("x86_64", "amd64"):
      return "macos-x86_64"
  if sys.platform == "win32" and tmp_arch in ("amd64", "x86_64"):
    return "windows-x86_64"
  raise ValueError(f"unsupported host platform: {sys.platform} ({tmp_arch})")


def _load_module(name: str, path: pathlib.Path):
  """Loads a standalone Python helper module by path.

  Args:
    name: Module name for importlib registration.
    path: Absolute path to the Python file.

  Returns:
    The loaded module object.
  """
  tmp_spec = importlib.util.spec_from_file_location(name, path)
  assert tmp_spec is not None and tmp_spec.loader is not None, path
  tmp_module = importlib.util.module_from_spec(tmp_spec)
  tmp_spec.loader.exec_module(tmp_module)
  return tmp_module


def _read_base_system_libraries(path: pathlib.Path) -> set[str]:
  """Extracts `BASE_SYSTEM_LIBRARIES` from `dependencies.bzl` using AST.

  Args:
    path: Path to `distribution/linux/dependencies.bzl`.

  Returns:
    Set of allowed base system shared library names.
  """
  tmp_tree = ast.parse(path.read_text(encoding="utf-8"))
  for tmp_node in tmp_tree.body:
    if isinstance(tmp_node, ast.Assign):
      for tmp_target in tmp_node.targets:
        if (
          isinstance(tmp_target, ast.Name)
          and tmp_target.id == "BASE_SYSTEM_LIBRARIES"
        ):
          return set(ast.literal_eval(tmp_node.value))
  raise ValueError(f"BASE_SYSTEM_LIBRARIES not found in {path}")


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
    if tmp_match is not None and tmp_match.group(1) != "=":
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


def _check_platform_binary(
  ffmpeg_path: pathlib.Path, platform: str
) -> list[str]:
  """Checks binary format, dynamic dependencies, and OS floor per platform.

  Args:
    ffmpeg_path: Path to the built ffmpeg binary.
    platform: Target platform identifier.

  Returns:
    List of error descriptions, empty when clean.
  """
  tmp_errors: list[str] = []
  if platform == "linux-x86_64":
    tmp_elf = _load_module("elf", _DISTRIBUTION_DIR / "linux" / "elf.py")
    tmp_allowed = _read_base_system_libraries(
      _DISTRIBUTION_DIR / "linux" / "dependencies.bzl"
    )
    tmp_extra = sorted(set(tmp_elf.needed_libraries(ffmpeg_path)) - tmp_allowed)
    if tmp_extra:
      tmp_errors.append(f"unexpected Linux FFmpeg dependencies: {tmp_extra}")
    tmp_glibc = tmp_elf.glibc_versions(ffmpeg_path)
    if tmp_glibc and max(tmp_glibc) > (2, 28):
      tmp_errors.append(f"FFmpeg glibc > 2.28: {sorted(tmp_glibc)}")
  elif platform.startswith("macos-"):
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
    tmp_macho = _load_module("macho", _DISTRIBUTION_DIR / "macos" / "macho.py")
    tmp_expected_arch = platform.removeprefix("macos-")
    tmp_archs = tmp_macho.architectures(ffmpeg_path)
    if tmp_archs != [tmp_expected_arch]:
      tmp_errors.append(
        f"unexpected Mach-O arch {tmp_archs}; expected [{tmp_expected_arch}]"
      )
    tmp_min_os = tmp_macho.minimum_macos(ffmpeg_path)
    if tmp_min_os is None or tmp_min_os > (12, 0):
      tmp_errors.append(f"macOS deployment target too high: {tmp_min_os}")
  elif platform == "windows-x86_64":
    tmp_pe = _load_module(
      "pe_imports", _DISTRIBUTION_DIR / "windows" / "pe_imports.py"
    )
    tmp_errors.extend(
      check_windows_imports(tmp_pe.imported_dlls(ffmpeg_path))
    )
  return tmp_errors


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


def _write_test_png(
  path: pathlib.Path, width: int = 64, height: int = 64
) -> None:
  """Writes a small valid RGB PNG image without external dependencies.

  Args:
    path: Output file path.
    width: Image width in pixels.
    height: Image height in pixels.
  """
  def _chunk(tag: bytes, payload: bytes) -> bytes:
    """Encodes one PNG chunk with length and CRC32.

    Args:
      tag: Four-byte chunk type.
      payload: Chunk payload bytes.

    Returns:
      Serialized PNG chunk bytes.
    """
    tmp_crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
    return (
      struct.pack(">I", len(payload))
      + tag
      + payload
      + struct.pack(">I", tmp_crc)
    )

  tmp_ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
  tmp_idat = zlib.compress((b"\x00" + b"\x20\x60\xc0" * width) * height)
  path.write_bytes(
    b"\x89PNG\r\n\x1a\n"
    + _chunk(b"IHDR", tmp_ihdr)
    + _chunk(b"IDAT", tmp_idat)
    + _chunk(b"IEND", b"")
  )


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
  tmp_in = ["-y", "-f", "image2", "-framerate", "10", "-i", input_pattern]
  tmp_jobs: list[tuple[str, list[str]]] = [
    (
      "webm",
      [*tmp_in, "-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "30",
       str(out_dir / "out.webm")],
    ),
    (
      "gif-palette",
      [*tmp_in, "-vf", "palettegen", str(out_dir / "palette.png")],
    ),
    (
      "gif",
      [*tmp_in, "-i", str(out_dir / "palette.png"), "-lavfi",
       "fps=10 [x]; [x][1:v] paletteuse", str(out_dir / "out.gif")],
    ),
    (
      "mpg",
      [*tmp_in, "-c:v", "mpeg1video", "-q:v", "4", str(out_dir / "out.mpg")],
    ),
  ]
  if platform.startswith("macos-"):
    tmp_jobs.append((
      "mp4-videotoolbox",
      [*tmp_in, "-c:v", "h264_videotoolbox", "-allow_sw", "1",
       "-pix_fmt", "yuv420p", str(out_dir / "out.mp4")],
    ))
  elif platform == "windows-x86_64":
    tmp_jobs.append((
      "mp4-mf",
      [*tmp_in, "-c:v", "h264_mf", "-pix_fmt", "yuv420p",
       str(out_dir / "out.mp4")],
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
  tmp_outputs: dict[str, str] = {}
  for tmp_flag in ("-L", "-buildconf", "-encoders", "-muxers"):
    tmp_result = _run_ffmpeg(ffmpeg_path, [tmp_flag])
    if tmp_result.returncode != 0:
      tmp_errors.append(
        f"ffmpeg {tmp_flag} failed: {tmp_result.stderr.strip()}"
      )
    tmp_outputs[tmp_flag] = tmp_result.stdout

  tmp_errors.extend(
    check_lgpl_build(tmp_outputs["-L"], tmp_outputs["-buildconf"])
  )
  tmp_errors.extend(check_encoders(tmp_outputs["-encoders"], platform))
  tmp_errors.extend(check_muxers(tmp_outputs["-muxers"]))
  tmp_errors.extend(_check_platform_binary(ffmpeg_path, platform))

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
          "-y", "-f", "image2", "-framerate", "10", "-i", tmp_in,
          "-c:v", "libopenh264", "-f", "null", "-",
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
    "--platform",
    default=None,
    choices=tuple(REQUIRED_ENCODERS.keys()),
    help="Target platform (defaults to host platform)",
  )
  tmp_parsed = tmp_parser.parse_args(argv)
  tmp_target = tmp_parsed.platform or detect_platform()
  tmp_errors = verify_binary(tmp_parsed.ffmpeg, tmp_target)
  if tmp_errors:
    for tmp_error in tmp_errors:
      print(f"verify_ffmpeg: {tmp_error}", file=sys.stderr)
    return 1
  print(f"verify_ffmpeg: {tmp_parsed.ffmpeg} ({tmp_target}) OK")
  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv[1:]))
