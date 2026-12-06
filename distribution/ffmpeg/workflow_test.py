# SPDX-License-Identifier: BSD-3-Clause
"""Tests invariants of .github/workflows/ffmpeg.yaml against build_ffmpeg.sh."""

import pathlib
import re
import sys
import unittest


_WORKFLOW = pathlib.Path(sys.argv[1]).resolve()
"""Path to .github/workflows/ffmpeg.yaml."""

_BUILD_SCRIPT = pathlib.Path(sys.argv[2]).resolve()
"""Path to distribution/ffmpeg/build_ffmpeg.sh."""

_PINNED_VARS = (
  "FFMPEG_VERSION",
  "FFMPEG_SHA256",
  "LIBVPX_VERSION",
  "LIBVPX_SHA256",
  "OPENH264_VERSION",
  "OPENH264_SHA256",
)
"""Pinned version and checksum variable names shared by script and workflow."""


def _extract_script_defaults(script_text: str) -> dict[str, str]:
  """Extracts `${VAR:-default}` values from build_ffmpeg.sh.

  Args:
    script_text: Contents of build_ffmpeg.sh.

  Returns:
    Mapping of variable name to its default value.
  """
  tmp_values: dict[str, str] = {}
  for tmp_name in _PINNED_VARS:
    tmp_match = re.search(
      rf'^{tmp_name}="\$\{{{tmp_name}:-([^}}]+)\}}"',
      script_text,
      re.MULTILINE,
    )
    if tmp_match is not None:
      tmp_values[tmp_name] = tmp_match.group(1)
  return tmp_values


def _extract_workflow_env(workflow_text: str) -> dict[str, str]:
  """Extracts workflow-level env pins from ffmpeg.yaml.

  Args:
    workflow_text: Contents of .github/workflows/ffmpeg.yaml.

  Returns:
    Mapping of variable name to pinned string value.
  """
  tmp_values: dict[str, str] = {}
  for tmp_name in _PINNED_VARS:
    tmp_match = re.search(
      rf'^\s+{tmp_name}:\s+"([^"]+)"',
      workflow_text,
      re.MULTILINE,
    )
    if tmp_match is not None:
      tmp_values[tmp_name] = tmp_match.group(1)
  return tmp_values


class WorkflowTest(unittest.TestCase):
  """Verifies triggers, pins, platforms, and release safety of ffmpeg.yaml."""

  def setUp(self) -> None:
    """Loads workflow and build script text."""
    self.workflow_text = _WORKFLOW.read_text(encoding="utf-8")
    self.script_text = _BUILD_SCRIPT.read_text(encoding="utf-8")

  def test_triggers_exclude_pull_request(self) -> None:
    """ffmpeg.yaml triggers only on workflow_dispatch and ffmpeg-* tags."""
    self.assertNotIn("pull_request", self.workflow_text)
    self.assertIn("workflow_dispatch:", self.workflow_text)
    self.assertIn("ffmpeg-*", self.workflow_text)

  def test_pinned_versions_and_checksums_match_build_script(self) -> None:
    """Workflow env pins match build_ffmpeg.sh defaults verbatim."""
    tmp_script_pins = _extract_script_defaults(self.script_text)
    tmp_workflow_pins = _extract_workflow_env(self.workflow_text)
    self.assertEqual(set(tmp_script_pins.keys()), set(_PINNED_VARS))
    self.assertEqual(tmp_workflow_pins, tmp_script_pins)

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
