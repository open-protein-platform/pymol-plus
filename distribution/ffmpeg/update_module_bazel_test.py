# SPDX-License-Identifier: BSD-3-Clause
"""Unit tests for distribution/ffmpeg/update_module_bazel.py."""

import pathlib
import sys
import tempfile
import unittest

import update_module_bazel


_SAMPLE_MODULE_BAZEL = (
  '# Minimal LGPL FFmpeg 7.1.3 builds (with static libvpx and,'
  ' on Linux/Windows,\n'
  '# the OpenH264 dynamic loader stub), built by'
  ' .github/workflows/ffmpeg.yaml and\n'
  '# published under tag ffmpeg-7.1.3-1 (Step 1.2/1.3'
  ' of mp4-export.md).\n'
  'http_archive(\n'
  '    name = "ffmpeg_linux_x86_64",\n'
  '    build_file = "//distribution/ffmpeg:BUILD.ffmpeg.bazel",\n'
  '    sha256 = "' + "0" * 64 + '",\n'
  '    urls = ["https://github.com/open-protein-platform/pymol-plus/'
  'releases/download/ffmpeg-7.1.3-1/ffmpeg-7.1.3-1-linux-x86_64.tar.gz"],\n'
  ')\n\n'
  'http_archive(\n'
  '    name = "ffmpeg_macos_arm64",\n'
  '    build_file = "//distribution/ffmpeg:BUILD.ffmpeg.bazel",\n'
  '    sha256 = "' + "1" * 64 + '",\n'
  '    urls = ["https://github.com/open-protein-platform/pymol-plus/'
  'releases/download/ffmpeg-7.1.3-1/ffmpeg-7.1.3-1-macos-arm64.tar.gz"],\n'
  ')\n\n'
  'http_archive(\n'
  '    name = "ffmpeg_macos_x86_64",\n'
  '    build_file = "//distribution/ffmpeg:BUILD.ffmpeg.bazel",\n'
  '    sha256 = "' + "2" * 64 + '",\n'
  '    urls = ["https://github.com/open-protein-platform/pymol-plus/'
  'releases/download/ffmpeg-7.1.3-1/ffmpeg-7.1.3-1-macos-x86_64.tar.gz"],\n'
  ')\n\n'
  'http_archive(\n'
  '    name = "ffmpeg_windows_x86_64",\n'
  '    build_file = "//distribution/ffmpeg:BUILD.ffmpeg.bazel",\n'
  '    sha256 = "' + "3" * 64 + '",\n'
  '    urls = ["https://github.com/open-protein-platform/pymol-plus/'
  'releases/download/ffmpeg-7.1.3-1/ffmpeg-7.1.3-1-windows-x86_64.zip"],\n'
  ')\n'
)
"""Minimal MODULE.bazel snippet containing all four FFmpeg archives."""

_SAMPLE_NOTICES = (
  "FFmpeg 7.1.3 (LGPL v2.1 or later) and libvpx 1.15.2 (BSD-3-Clause)\n"
  "    are published at\n"
  "    https://github.com/open-protein-platform/pymol-plus/"
  "releases/tag/ffmpeg-7.1.3-1\n"
)
"""Minimal THIRD-PARTY-NOTICES.txt snippet containing FFmpeg metadata."""

_NEW_TAG = "ffmpeg-7.2.0-2"
"""Target release tag used across update tests."""

_NEW_CHECKSUMS_TEXT = (
  f"{'a' * 64}  {_NEW_TAG}-linux-x86_64.tar.gz\n"
  f"{'b' * 64}  {_NEW_TAG}-macos-arm64.tar.gz\n"
  f"{'c' * 64}  {_NEW_TAG}-macos-x86_64.tar.gz\n"
  f"{'d' * 64}  {_NEW_TAG}-windows-x86_64.zip\n"
)
"""Sample SHA256SUMS.txt contents for _NEW_TAG."""


class UpdateModuleBazelTest(unittest.TestCase):
  """Tests FFmpeg tag parsing, checksum parsing, and file rewriting."""

  def test_parse_release_tag_valid_and_invalid(self) -> None:
    """Valid ffmpeg-<ver>-<build> tags parse; malformed ones raise."""
    self.assertEqual(
      update_module_bazel.parse_release_tag("ffmpeg-7.1.3-1"), "7.1.3"
    )
    self.assertEqual(
      update_module_bazel.parse_release_tag("ffmpeg-7.2.0-12"), "7.2.0"
    )
    for tmp_bad in ("7.1.3", "ffmpeg-7.1.3", "v7.1.3-1", "ffmpeg-7.1-1"):
      with self.subTest(tag=tmp_bad), self.assertRaises(ValueError):
        update_module_bazel.parse_release_tag(tmp_bad)

  def test_parse_checksums_valid_and_malformed(self) -> None:
    """Parses valid SHA256SUMS.txt and rejects malformed entries."""
    tmp_parsed = update_module_bazel.parse_checksums(
      "\n" + _NEW_CHECKSUMS_TEXT + "\n"
    )
    self.assertEqual(tmp_parsed[f"{_NEW_TAG}-linux-x86_64.tar.gz"], "a" * 64)
    self.assertEqual(tmp_parsed[f"{_NEW_TAG}-windows-x86_64.zip"], "d" * 64)
    with self.assertRaises(ValueError):
      update_module_bazel.parse_checksums("not-a-hash  file.tar.gz\n")
    with self.assertRaises(ValueError):
      update_module_bazel.parse_checksums(f"{'a' * 63}  file.tar.gz\n")

  def test_update_module_bazel_text_rewrites_all_archives(self) -> None:
    """Updates comment header and all four http_archive blocks."""
    tmp_checksums = update_module_bazel.parse_checksums(_NEW_CHECKSUMS_TEXT)
    tmp_updated = update_module_bazel.update_module_bazel_text(
      _SAMPLE_MODULE_BAZEL, _NEW_TAG, tmp_checksums
    )
    self.assertIn("Minimal LGPL FFmpeg 7.2.0 builds", tmp_updated)
    self.assertIn(f"published under tag {_NEW_TAG}", tmp_updated)
    self.assertIn(f'sha256 = "{"a" * 64}"', tmp_updated)
    self.assertIn(f'sha256 = "{"b" * 64}"', tmp_updated)
    self.assertIn(f'sha256 = "{"c" * 64}"', tmp_updated)
    self.assertIn(f'sha256 = "{"d" * 64}"', tmp_updated)
    self.assertIn(
      f"releases/download/{_NEW_TAG}/{_NEW_TAG}-linux-x86_64.tar.gz",
      tmp_updated,
    )
    self.assertIn(
      f"releases/download/{_NEW_TAG}/{_NEW_TAG}-windows-x86_64.zip",
      tmp_updated,
    )

  def test_update_module_bazel_text_noop_is_idempotent(self) -> None:
    """Re-running with matching hashes leaves identical output."""
    tmp_checksums = update_module_bazel.parse_checksums(_NEW_CHECKSUMS_TEXT)
    tmp_first = update_module_bazel.update_module_bazel_text(
      _SAMPLE_MODULE_BAZEL, _NEW_TAG, tmp_checksums
    )
    tmp_second = update_module_bazel.update_module_bazel_text(
      tmp_first, _NEW_TAG, tmp_checksums
    )
    self.assertEqual(tmp_first, tmp_second)

  def test_update_module_bazel_text_errors_on_missing_data(self) -> None:
    """Missing checksum or missing archive block raises ValueError."""
    tmp_checksums = update_module_bazel.parse_checksums(_NEW_CHECKSUMS_TEXT)
    tmp_checksums.pop(f"{_NEW_TAG}-macos-arm64.tar.gz")
    with self.assertRaises(ValueError):
      update_module_bazel.update_module_bazel_text(
        _SAMPLE_MODULE_BAZEL, _NEW_TAG, tmp_checksums
      )
    tmp_full = update_module_bazel.parse_checksums(_NEW_CHECKSUMS_TEXT)
    with self.assertRaises(ValueError):
      update_module_bazel.update_module_bazel_text(
        "# no archives here\n", _NEW_TAG, tmp_full
      )

  def test_update_notices_text_rewrites_version_and_tag(self) -> None:
    """Updates FFmpeg version and release tag URL in notices text."""
    tmp_updated = update_module_bazel.update_notices_text(
      _SAMPLE_NOTICES, _NEW_TAG
    )
    self.assertIn("FFmpeg 7.2.0 (LGPL", tmp_updated)
    self.assertIn(f"/releases/tag/{_NEW_TAG}", tmp_updated)
    with self.assertRaises(ValueError):
      update_module_bazel.update_notices_text("no ffmpeg metadata\n", _NEW_TAG)

  def test_main_updates_files_from_local_checksums(self) -> None:
    """End-to-end CLI run rewrites MODULE.bazel and notices on disk."""
    with tempfile.TemporaryDirectory() as tmp_dir_str:
      tmp_dir = pathlib.Path(tmp_dir_str)
      tmp_module = tmp_dir / "MODULE.bazel"
      tmp_notices = tmp_dir / "THIRD-PARTY-NOTICES.txt"
      tmp_sums = tmp_dir / "SHA256SUMS.txt"
      tmp_module.write_text(_SAMPLE_MODULE_BAZEL, encoding="utf-8")
      tmp_notices.write_text(_SAMPLE_NOTICES, encoding="utf-8")
      tmp_sums.write_text(_NEW_CHECKSUMS_TEXT, encoding="utf-8")

      tmp_code = update_module_bazel.main(
        [
          _NEW_TAG,
          "--checksums",
          str(tmp_sums),
          "--module-bazel",
          str(tmp_module),
          "--notices",
          str(tmp_notices),
        ]
      )
      self.assertEqual(tmp_code, 0)
      self.assertIn(
        f'sha256 = "{"d" * 64}"', tmp_module.read_text(encoding="utf-8")
      )
      self.assertIn(
        f"/releases/tag/{_NEW_TAG}", tmp_notices.read_text(encoding="utf-8")
      )


if __name__ == "__main__":
  unittest.main(argv=sys.argv[:1])
