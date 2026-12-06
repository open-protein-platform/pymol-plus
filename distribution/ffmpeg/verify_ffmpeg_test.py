# SPDX-License-Identifier: BSD-3-Clause
"""Tests for build_ffmpeg.sh configure flags and verify_ffmpeg.py checks."""

import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

import verify_ffmpeg


_BUILD_SCRIPT = pathlib.Path(sys.argv[1]).resolve()
"""Path to distribution/ffmpeg/build_ffmpeg.sh."""

_PLATFORMS = (
  "linux-x86_64",
  "macos-arm64",
  "macos-x86_64",
  "windows-x86_64",
)
"""Supported FFmpeg build platforms."""

_LGPL_LICENSE_OUTPUT = (
  "ffmpeg version 7.1.3\n"
  "FFmpeg is free software; you can redistribute it and/or\n"
  "modify it under the terms of the GNU Lesser General Public\n"
  "License as published by the Free Software Foundation.\n"
)
"""Sample output of `ffmpeg -L` for a clean LGPL build."""

_CLEAN_BUILDCONF = (
  "  configuration:\n"
  "    --disable-gpl\n"
  "    --disable-nonfree\n"
  "    --disable-autodetect\n"
)
"""Sample output of `ffmpeg -buildconf` for a clean LGPL build."""


def _find_bash() -> str | None:
  """Finds a usable bash executable on POSIX or Windows hosts.

  On Windows, skips ``System32\\bash.exe`` (WSL launcher) and checks
  ``BAZEL_SH``, PATH, and standard Git Bash install locations.

  Returns:
    Path or command name for bash, or None if unavailable on Windows.
  """
  if sys.platform != "win32":
    return "bash"
  tmp_bazel_sh = os.environ.get("BAZEL_SH")
  if tmp_bazel_sh and pathlib.Path(tmp_bazel_sh).is_file():
    return tmp_bazel_sh
  tmp_path = os.pathsep.join(
    tmp_entry
    for tmp_entry in os.environ.get("PATH", "").split(os.pathsep)
    if r"\windows\system32" not in tmp_entry.lower()
  )
  tmp_found = shutil.which("bash", path=tmp_path)
  if tmp_found:
    return tmp_found
  for tmp_candidate in (
    r"C:\Program Files\Git\bin\bash.exe",
    r"C:\Program Files\Git\usr\bin\bash.exe",
  ):
    if pathlib.Path(tmp_candidate).is_file():
      return tmp_candidate
  return None


def _encoders_listing(h264_encoders: tuple[str, ...]) -> str:
  """Builds a realistic `ffmpeg -encoders` listing for tests.

  Args:
    h264_encoders: H.264 encoder names to include.

  Returns:
    Simulated `ffmpeg -encoders` stdout.
  """
  tmp_lines = [
    "Encoders:",
    " V..... = Video",
    " ------",
    " V....D gif                  GIF (Graphics Interchange Format)",
    " V....D libvpx-vp9           libvpx VP9 (codec vp9)",
    " V....D mpeg1video           MPEG-1 video",
    " V....D png                  PNG (Portable Network Graphics) image",
  ]
  for tmp_name in h264_encoders:
    tmp_lines.append(f" V....D {tmp_name:<20} H.264 encoder")
  return "\n".join(tmp_lines) + "\n"


class VerifyFfmpegTest(unittest.TestCase):
  """Tests FFmpeg license, encoder, dependency, and configure checks."""

  def test_lgpl_build_accepts_clean_output(self) -> None:
    """Clean LGPL output and buildconf report no errors."""
    self.assertEqual(
      verify_ffmpeg.check_lgpl_build(_LGPL_LICENSE_OUTPUT, _CLEAN_BUILDCONF),
      [],
    )

  def test_lgpl_build_rejects_gpl_and_nonfree(self) -> None:
    """GPL or nonfree configure flags or license text are flagged."""
    tmp_gpl_conf = _CLEAN_BUILDCONF + "    --enable-gpl\n"
    self.assertTrue(
      verify_ffmpeg.check_lgpl_build(_LGPL_LICENSE_OUTPUT, tmp_gpl_conf)
    )
    tmp_nonfree_conf = _CLEAN_BUILDCONF + "    --enable-nonfree\n"
    self.assertTrue(
      verify_ffmpeg.check_lgpl_build(_LGPL_LICENSE_OUTPUT, tmp_nonfree_conf)
    )
    tmp_gpl_license = (
      "This build is licensed under the GNU General Public License (GPL v3)."
    )
    self.assertTrue(
      verify_ffmpeg.check_lgpl_build(tmp_gpl_license, _CLEAN_BUILDCONF)
    )

  def test_encoders_valid_for_every_platform(self) -> None:
    """Each platform passes when its required encoders are present."""
    tmp_platform_h264 = {
      "linux-x86_64": ("libopenh264",),
      "macos-arm64": ("h264_videotoolbox",),
      "macos-x86_64": ("h264_videotoolbox",),
      "windows-x86_64": ("h264_mf", "libopenh264"),
    }
    for tmp_platform, tmp_h264 in tmp_platform_h264.items():
      with self.subTest(platform=tmp_platform):
        tmp_errors = verify_ffmpeg.check_encoders(
          _encoders_listing(tmp_h264), tmp_platform
        )
        self.assertEqual(tmp_errors, [])

  def test_encoders_rejects_missing_or_gpl_encoders(self) -> None:
    """Missing required encoders or GPL encoders fail validation."""
    tmp_missing_vp9 = _encoders_listing(("libopenh264",)).replace(
      "libvpx-vp9", "rawvideo"
    )
    self.assertTrue(
      verify_ffmpeg.check_encoders(tmp_missing_vp9, "linux-x86_64")
    )
    tmp_with_x264 = _encoders_listing(("libopenh264", "libx264"))
    self.assertTrue(verify_ffmpeg.check_encoders(tmp_with_x264, "linux-x86_64"))

  def test_windows_imports_rejects_forbidden_dlls(self) -> None:
    """System DLLs pass; mfplat, openh264, and MinGW DLLs fail."""
    self.assertEqual(
      verify_ffmpeg.check_windows_imports(
        ["KERNEL32.dll", "msvcrt.dll", "ole32.dll", "USER32.dll"]
      ),
      [],
    )
    for tmp_bad in (
      "libiconv-2.dll",
      "msys-2.0.dll",
      "mfplat.dll",
      "openh264-2.6.0-win64.dll",
      "libwinpthread-1.dll",
      "libgcc_s_seh-1.dll",
      "libstdc++-6.dll",
      "zlib1.dll",
    ):
      with self.subTest(dll=tmp_bad):
        self.assertTrue(
          verify_ffmpeg.check_windows_imports(["KERNEL32.dll", tmp_bad])
        )

  def test_macos_dylibs_rejects_non_system_paths(self) -> None:
    """Apple system dylibs pass; Homebrew or local dylibs fail."""
    tmp_clean_otool = (
      "/tmp/ffmpeg:\n"
      "\t/System/Library/Frameworks/VideoToolbox.framework/Versions/A/"
      "VideoToolbox (compatibility version 1.0.0)\n"
      "\t/usr/lib/libSystem.B.dylib (compatibility version 1.0.0)\n"
      "\t/usr/lib/libz.1.dylib (compatibility version 1.0.0)\n"
    )
    self.assertEqual(verify_ffmpeg.check_macos_dylibs(tmp_clean_otool), [])
    tmp_homebrew_otool = (
      tmp_clean_otool
      + "\t/opt/homebrew/opt/libvpx/lib/libvpx.9.dylib (version 9.0.0)\n"
    )
    self.assertTrue(verify_ffmpeg.check_macos_dylibs(tmp_homebrew_otool))

  def test_muxers_valid_and_missing(self) -> None:
    """check_muxers accepts required muxers and rejects missing ones."""
    tmp_muxers = (
      "File formats:\n"
      " D. = Demuxing supported\n"
      " .E = Muxing supported\n"
      " --\n"
      "  E gif             GIF Animation\n"
      "  E image2          image2 sequence\n"
      "  E mov             QuickTime / MOV\n"
      "  E mp4             MP4 (MPEG-4 Part 14)\n"
      "  E mpeg            MPEG-1 Systems / MPEG program stream\n"
      "  E null            raw null video\n"
      "  E webm            WebM\n"
    )
    self.assertEqual(verify_ffmpeg.check_muxers(tmp_muxers), [])
    self.assertTrue(
      verify_ffmpeg.check_muxers(tmp_muxers.replace("  E mpeg ", "  E avi "))
    )

  def _run_build_script(self, *args: str) -> subprocess.CompletedProcess[str]:
    """Runs build_ffmpeg.sh through a POSIX-capable bash executable.

    Args:
      *args: Arguments passed after the script path.

    Returns:
      Completed process output.
    """
    tmp_bash = _find_bash()
    if tmp_bash is None:
      self.skipTest("bash not available on Windows host")
    return subprocess.run(
      [tmp_bash, _BUILD_SCRIPT.as_posix(), *args],
      capture_output=True,
      encoding="utf-8",
      check=False,
      timeout=30,
    )

  def test_detect_platform_and_cli_defaults(self) -> None:
    """detect_platform and build_ffmpeg.sh --help / defaults work cleanly."""
    self.assertIn(
      verify_ffmpeg.detect_platform(), verify_ffmpeg.REQUIRED_ENCODERS
    )
    tmp_help = self._run_build_script("--help")
    self.assertEqual(tmp_help.returncode, 0)
    self.assertIn("Usage: build_ffmpeg.sh", tmp_help.stdout)

    tmp_missing_val = self._run_build_script("--platform")
    self.assertEqual(tmp_missing_val.returncode, 2)
    self.assertIn("requires a value", tmp_missing_val.stderr)

    tmp_auto_flags = self._run_build_script("--print-configure-flags")
    self.assertEqual(tmp_auto_flags.returncode, 0, tmp_auto_flags.stderr)
    self.assertIn("--disable-gpl", tmp_auto_flags.stdout.splitlines())

  def test_read_base_system_libraries_parses_bzl_list(self) -> None:
    """_read_base_system_libraries extracts BASE_SYSTEM_LIBRARIES safely."""
    with tempfile.TemporaryDirectory() as tmp_dir:
      tmp_bzl = pathlib.Path(tmp_dir) / "dependencies.bzl"
      tmp_bzl.write_text(
        'OTHER = ["foo"]\nBASE_SYSTEM_LIBRARIES = ["libc.so.6", "libz.so.1"]\n',
        encoding="utf-8",
      )
      self.assertEqual(
        verify_ffmpeg._read_base_system_libraries(tmp_bzl),
        {"libc.so.6", "libz.so.1"},
      )

  def test_smoke_jobs_exercise_gif_and_strip_openh264_env(self) -> None:
    """Smoke jobs include paletteuse GIF and strip PYMOL_OPENH264_PATH."""
    tmp_jobs = verify_ffmpeg._smoke_jobs(
      "mov%04d.png", pathlib.Path("/tmp"), "linux-x86_64"
    )
    tmp_labels = {
      tmp_label: tmp_command_args for tmp_label, tmp_command_args in tmp_jobs
    }
    self.assertIn("gif-palette", tmp_labels)
    self.assertIn("gif", tmp_labels)
    self.assertIn("paletteuse", " ".join(tmp_labels["gif"]))
    self.assertTrue(tmp_labels["gif"][-1].endswith("out.gif"))
    tmp_env = verify_ffmpeg._env_without_openh264(
      {"PYMOL_OPENH264_PATH": "/tmp/lib.so", "PATH": "/usr/bin"}
    )
    self.assertNotIn("PYMOL_OPENH264_PATH", tmp_env)
    self.assertEqual(tmp_env["PATH"], "/usr/bin")

  def test_build_script_configure_flags_per_platform(self) -> None:
    """build_ffmpeg.sh emits valid minimal LGPL configure flags per platform."""
    for tmp_platform in _PLATFORMS:
      with self.subTest(platform=tmp_platform):
        tmp_result = self._run_build_script(
          "--print-configure-flags", "--platform", tmp_platform
        )
        self.assertEqual(tmp_result.returncode, 0, tmp_result.stderr)
        tmp_flags = tmp_result.stdout.splitlines()
        self.assertIn("--disable-gpl", tmp_flags)
        self.assertIn("--disable-nonfree", tmp_flags)
        self.assertIn("--disable-autodetect", tmp_flags)
        self.assertNotIn("--enable-gpl", tmp_flags)
        self.assertNotIn("--enable-nonfree", tmp_flags)
        self.assertIn(
          "--enable-encoder=png,gif,mpeg1video,libvpx_vp9", tmp_flags
        )
        self.assertIn(
          "--enable-muxer=mp4,mov,webm,gif,mpeg1system,image2,null", tmp_flags
        )
        if tmp_platform == "linux-x86_64":
          self.assertIn("--enable-libopenh264", tmp_flags)
          self.assertIn("--enable-encoder=libopenh264", tmp_flags)
        elif tmp_platform.startswith("macos-"):
          self.assertIn("--enable-videotoolbox", tmp_flags)
          self.assertIn("--enable-encoder=h264_videotoolbox", tmp_flags)
          self.assertIn("--extra-cflags=-mmacosx-version-min=12.0", tmp_flags)
          self.assertNotIn("--enable-libopenh264", tmp_flags)
        elif tmp_platform == "windows-x86_64":
          self.assertIn("--enable-mediafoundation", tmp_flags)
          self.assertIn("--enable-encoder=h264_mf", tmp_flags)
          self.assertIn("--enable-libopenh264", tmp_flags)
          self.assertIn("--enable-encoder=libopenh264", tmp_flags)
          self.assertIn("--extra-ldflags=-static", tmp_flags)
          self.assertFalse(
            any("-Wl,-Bdynamic" in tmp_flag for tmp_flag in tmp_flags),
            tmp_flags,
          )


if __name__ == "__main__":
  unittest.main(argv=sys.argv[:1])
