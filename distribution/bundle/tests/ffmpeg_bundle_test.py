# SPDX-License-Identifier: BSD-3-Clause
"""Verifies bundled FFmpeg binary, LGPL build, encoders, and notices."""

import os
import pathlib
import sys
import tempfile
import unittest

import verify_ffmpeg


_BUNDLE = pathlib.Path(sys.argv[1]).resolve()
"""The built app bundle folder."""

_PLATFORM = sys.argv[2]
"""Target platform name (e.g., linux-x86_64, macos-arm64, windows-x86_64)."""

_VERSIONS_ENV = pathlib.Path(sys.argv[3]).resolve()
"""Pinned FFmpeg, libvpx, and OpenH264 versions (versions.env)."""


def _read_versions_env(a_path: pathlib.Path) -> dict[str, str]:
  """Parses KEY=VALUE lines from distribution/ffmpeg/versions.env.

  Args:
    a_path: Path to versions.env.

  Returns:
    Mapping of variable names to pinned version strings.
  """
  tmp_values: dict[str, str] = {}
  for tmp_line in a_path.read_text(encoding="utf-8").splitlines():
    tmp_stripped = tmp_line.strip()
    if not tmp_stripped or tmp_stripped.startswith("#"):
      continue
    tmp_key, tmp_value = tmp_stripped.split("=", 1)
    tmp_values[tmp_key] = tmp_value
  return tmp_values


def _bundled_ffmpeg_binary() -> pathlib.Path:
  """Returns the path to the bundled ffmpeg executable inside the app folder.

  Returns:
    Path to ``<bundle>/ffmpeg/ffmpeg`` (or ``.exe`` on Windows).
  """
  tmp_name = "ffmpeg.exe" if _PLATFORM.startswith("windows-") else "ffmpeg"
  return _BUNDLE / "ffmpeg" / tmp_name


class FfmpegBundleTest(unittest.TestCase):
  """Checks the bundled FFmpeg executable and its LGPL notices."""

  maxDiff = None
  """Show all error details on failure."""

  def test_bundled_ffmpeg_exists(self) -> None:
    """The bundled ffmpeg binary is present at ffmpeg/ffmpeg[.exe]."""
    self.assertTrue(_bundled_ffmpeg_binary().is_file())

  def test_lgpl_build_and_no_gpl_flags(self) -> None:
    """FFmpeg was configured with --disable-gpl and reports LGPL."""
    tmp_ffmpeg = _bundled_ffmpeg_binary()
    tmp_env = verify_ffmpeg.env_without_openh264()
    tmp_lic = verify_ffmpeg.run_ffmpeg(tmp_ffmpeg, ["-L"], env=tmp_env)
    tmp_conf = verify_ffmpeg.run_ffmpeg(
      tmp_ffmpeg, ["-buildconf"], env=tmp_env
    )
    self.assertEqual(tmp_lic.returncode, 0, tmp_lic.stderr)
    self.assertEqual(tmp_conf.returncode, 0, tmp_conf.stderr)
    self.assertNotIn("--enable-gpl", tmp_conf.stdout)
    self.assertEqual(
      verify_ffmpeg.check_lgpl_build(tmp_lic.stdout, tmp_conf.stdout), []
    )

  def test_expected_encoders_and_muxers_and_no_gpl(self) -> None:
    """Bundled FFmpeg exposes required encoders/muxers and zero GPL ones."""
    tmp_ffmpeg = _bundled_ffmpeg_binary()
    tmp_env = verify_ffmpeg.env_without_openh264()
    tmp_encoders = verify_ffmpeg.run_ffmpeg(
      tmp_ffmpeg, ["-encoders"], env=tmp_env
    )
    tmp_muxers = verify_ffmpeg.run_ffmpeg(
      tmp_ffmpeg, ["-muxers"], env=tmp_env
    )
    self.assertEqual(tmp_encoders.returncode, 0, tmp_encoders.stderr)
    self.assertEqual(tmp_muxers.returncode, 0, tmp_muxers.stderr)
    self.assertEqual(
      verify_ffmpeg.check_encoders(tmp_encoders.stdout, _PLATFORM), []
    )
    self.assertEqual(verify_ffmpeg.check_muxers(tmp_muxers.stdout), [])

  def test_smoke_encode_without_openh264(self) -> None:
    """WebM, GIF, MPG (and native MP4) encode even without OpenH264."""
    tmp_ffmpeg = _bundled_ffmpeg_binary()
    tmp_env = verify_ffmpeg.env_without_openh264()
    with tempfile.TemporaryDirectory() as tmp_dir_str:
      tmp_dir = pathlib.Path(tmp_dir_str)
      for tmp_index in (1, 2):
        verify_ffmpeg.write_test_png(tmp_dir / f"mov{tmp_index:04d}.png")
      tmp_pattern = str(tmp_dir / "mov%04d.png")
      for tmp_label, tmp_command_args in verify_ffmpeg.smoke_jobs(
        tmp_pattern, tmp_dir, _PLATFORM
      ):
        with self.subTest(job=tmp_label):
          tmp_result = verify_ffmpeg.run_ffmpeg(
            tmp_ffmpeg, tmp_command_args, env=tmp_env
          )
          if (
            tmp_label == "mp4-mf"
            and tmp_result.returncode != 0
            and os.environ.get("CI") != "true"
          ):
            self.skipTest("h264_mf unavailable outside standard Windows")
          tmp_out = pathlib.Path(tmp_command_args[-1])
          self.assertEqual(tmp_result.returncode, 0, tmp_result.stderr)
          self.assertTrue(tmp_out.is_file())
          self.assertGreater(tmp_out.stat().st_size, 0)

  def test_ffmpeg_licenses_and_third_party_notices(self) -> None:
    """FFmpeg, libvpx, configure line, and Cisco notices are bundled."""
    tmp_licenses = _BUNDLE / "licenses"
    tmp_expected = [
      tmp_licenses / "ffmpeg" / "LICENSE.ffmpeg-LGPLv2.1.txt",
      tmp_licenses / "ffmpeg" / "LICENSE.libvpx.txt",
      tmp_licenses / "ffmpeg" / f"configure-{_PLATFORM}.txt",
    ]
    if _PLATFORM in ("linux-x86_64", "windows-x86_64"):
      tmp_expected.append(
        tmp_licenses / "ffmpeg" / "LICENSE.openh264-headers.txt"
      )
    for tmp_path in tmp_expected:
      with self.subTest(path=tmp_path.name):
        self.assertTrue(tmp_path.is_file(), f"missing {tmp_path}")

    tmp_pins = _read_versions_env(_VERSIONS_ENV)
    tmp_notices = (tmp_licenses / "THIRD-PARTY-NOTICES.txt").read_text(
      encoding="utf-8"
    )
    self.assertIn(f"FFmpeg {tmp_pins['FFMPEG_VERSION']}", tmp_notices)
    self.assertIn(f"libvpx {tmp_pins['LIBVPX_VERSION']}", tmp_notices)
    self.assertIn(f"OpenH264 {tmp_pins['OPENH264_VERSION']}", tmp_notices)
    self.assertIn(
      "OpenH264 Video Codec provided by Cisco Systems, Inc.", tmp_notices
    )
    self.assertIn(
      f"/releases/tag/ffmpeg-{tmp_pins['FFMPEG_VERSION']}-", tmp_notices
    )


if __name__ == "__main__":
  unittest.main(argv=sys.argv[:1])
