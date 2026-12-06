# SPDX-License-Identifier: BSD-3-Clause
"""Tests invariants of .github/workflows/ffmpeg.yaml and versions.env."""

import pathlib
import sys
import unittest


_WORKFLOW = pathlib.Path(sys.argv[1]).resolve()
"""Path to .github/workflows/ffmpeg.yaml."""

_BUILD_SCRIPT = pathlib.Path(sys.argv[2]).resolve()
"""Path to distribution/ffmpeg/build_ffmpeg.sh."""

_VERSIONS_ENV = pathlib.Path(sys.argv[3]).resolve()
"""Path to distribution/ffmpeg/versions.env."""

_PINNED_VARS = (
  "FFMPEG_VERSION",
  "FFMPEG_SHA256",
  "LIBVPX_VERSION",
  "LIBVPX_SHA256",
  "OPENH264_VERSION",
  "OPENH264_SHA256",
)
"""Pinned version and checksum variable names in versions.env."""


def _parse_versions_env(env_text: str) -> dict[str, str]:
  """Parses KEY=VALUE lines from distribution/ffmpeg/versions.env.

  Args:
    env_text: Contents of versions.env.

  Returns:
    Mapping of pinned variable names to values.
  """
  tmp_values: dict[str, str] = {}
  for tmp_line in env_text.splitlines():
    tmp_stripped = tmp_line.strip()
    if not tmp_stripped or tmp_stripped.startswith("#"):
      continue
    tmp_key, tmp_value = tmp_stripped.split("=", 1)
    tmp_values[tmp_key] = tmp_value
  return tmp_values


class WorkflowTest(unittest.TestCase):
  """Verifies triggers, pins, platforms, and release safety of ffmpeg.yaml."""

  def setUp(self) -> None:
    """Loads workflow, build script, and versions.env text."""
    self.workflow_text = _WORKFLOW.read_text(encoding="utf-8")
    self.script_text = _BUILD_SCRIPT.read_text(encoding="utf-8")
    self.versions_text = _VERSIONS_ENV.read_text(encoding="utf-8")

  def test_triggers_exclude_pull_request(self) -> None:
    """ffmpeg.yaml triggers only on workflow_dispatch and ffmpeg-* tags."""
    self.assertNotIn("pull_request", self.workflow_text)
    self.assertIn("workflow_dispatch:", self.workflow_text)
    self.assertIn("ffmpeg-*", self.workflow_text)

  def test_versions_env_is_single_source_of_truth(self) -> None:
    """versions.env holds all pins; workflow and script source it cleanly."""
    tmp_pins = _parse_versions_env(self.versions_text)
    self.assertEqual(set(tmp_pins.keys()), set(_PINNED_VARS))
    for tmp_key, tmp_value in tmp_pins.items():
      if tmp_key.endswith("_SHA256"):
        self.assertRegex(tmp_value, r"^[0-9a-f]{64}$")
        self.assertNotIn(tmp_value, self.workflow_text)
        self.assertNotIn(tmp_value, self.script_text)
    self.assertIn("distribution/ffmpeg/versions.env", self.workflow_text)
    self.assertIn("versions.env", self.script_text)

  def test_all_four_platforms_and_sources_present(self) -> None:
    """Workflow builds all four platforms, runs verify_ffmpeg, and packs src."""
    for tmp_token in (
      "linux-x86_64",
      "macos-arm64",
      "macos-x86_64",
      "windows-x86_64",
      "verify_ffmpeg.py",
      "sources:",
      "SHA256SUMS.txt",
      "GITHUB_STEP_SUMMARY",
      "http_archive(",
    ):
      with self.subTest(token=tmp_token):
        self.assertIn(tmp_token, self.workflow_text)

  def test_release_is_draft_prerelease_and_never_clobbers_published(
    self,
  ) -> None:
    """Release step publishes draft prerelease with GH_REPO and safe env."""
    self.assertIn("--draft", self.workflow_text)
    self.assertIn("--prerelease", self.workflow_text)
    self.assertIn("isDraft", self.workflow_text)
    self.assertIn("GH_REPO:", self.workflow_text)
    self.assertIn("INPUT_BUILD_NUMBER:", self.workflow_text)
    self.assertNotIn(
      'BUILD_NUMBER="${{ inputs.build_number }}"', self.workflow_text
    )


if __name__ == "__main__":
  unittest.main(argv=sys.argv[:1])
