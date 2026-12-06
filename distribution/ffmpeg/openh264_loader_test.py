# SPDX-License-Identifier: BSD-3-Clause
"""Tests for the OpenH264 dynamic loader stub (openh264_loader.c)."""

import json
import os
import pathlib
import subprocess
import sys
import tempfile
import unittest


if sys.platform.startswith("linux"):
  import elf
elif sys.platform == "win32":
  import pe_imports


_PROBE = pathlib.Path(sys.argv[1]).resolve()
"""The probe executable linked against openh264_loader."""

_FAKE_OPENH264 = pathlib.Path(sys.argv[2]).resolve()
"""Test shared library implementing all six OpenH264 symbols."""

_FAKE_INCOMPLETE = pathlib.Path(sys.argv[3]).resolve()
"""Test shared library missing WelsCreateSVCEncoder."""

_ENV_VAR = "PYMOL_OPENH264_PATH"
"""Environment variable naming the OpenH264 library path."""


def _run_probe(library_path: str | None) -> tuple[dict[str, object], str]:
  """Runs the probe binary with PYMOL_OPENH264_PATH set or unset.

  Args:
    library_path: Value for PYMOL_OPENH264_PATH, or None to unset it.

  Returns:
    Parsed JSON stdout and decoded stderr.
  """
  tmp_env = dict(os.environ)
  if library_path is None:
    tmp_env.pop(_ENV_VAR, None)
  else:
    tmp_env[_ENV_VAR] = library_path
  tmp_result = subprocess.run(
    [str(_PROBE)],
    capture_output=True,
    encoding="utf-8",
    errors="replace",
    env=tmp_env,
    check=True,
    timeout=30,
  )
  return json.loads(tmp_result.stdout), tmp_result.stderr


class OpenH264LoaderTest(unittest.TestCase):
  """Verifies lazy runtime loading and error handling of openh264_loader."""

  def _assert_failed_cleanly(self, payload: dict[str, object]) -> None:
    """Asserts that all entry points returned safe failure values.

    Args:
      payload: Parsed JSON output from the probe binary.
    """
    self.assertEqual(payload["version"], [0, 0, 0, 0])
    self.assertEqual(payload["version_ex"], [0, 0, 0, 0])
    self.assertNotEqual(payload["enc_rc"], 0)
    self.assertFalse(payload["enc_nonnull"])
    self.assertNotEqual(payload["dec_rc"], 0)
    self.assertFalse(payload["dec_nonnull"])

  def test_unset_env_returns_error_and_reports_variable(self) -> None:
    """Unset PYMOL_OPENH264_PATH fails safely and names the env var."""
    tmp_payload, tmp_stderr = _run_probe(None)
    self._assert_failed_cleanly(tmp_payload)
    self.assertIn(_ENV_VAR, tmp_stderr)

  def test_empty_env_returns_error_and_reports_variable(self) -> None:
    """Empty PYMOL_OPENH264_PATH fails safely and names the env var."""
    tmp_payload, tmp_stderr = _run_probe("")
    self._assert_failed_cleanly(tmp_payload)
    self.assertIn(_ENV_VAR, tmp_stderr)

  def test_missing_library_path_fails_cleanly(self) -> None:
    """A nonexistent library path fails safely with a diagnostic."""
    with tempfile.TemporaryDirectory() as tmp_dir:
      tmp_missing = pathlib.Path(tmp_dir) / "missing_openh264.so"
      tmp_payload, tmp_stderr = _run_probe(str(tmp_missing))
    self._assert_failed_cleanly(tmp_payload)
    self.assertTrue(tmp_stderr.strip())

  def test_incomplete_library_fails_cleanly(self) -> None:
    """A library missing WelsCreateSVCEncoder fails cleanly."""
    tmp_payload, tmp_stderr = _run_probe(str(_FAKE_INCOMPLETE))
    self._assert_failed_cleanly(tmp_payload)
    self.assertIn("WelsCreateSVCEncoder", tmp_stderr)

  def test_valid_library_loads_and_delegates_all_calls(self) -> None:
    """A complete OpenH264 library loads lazily and handles all calls."""
    tmp_payload, tmp_stderr = _run_probe(str(_FAKE_OPENH264))
    self.assertEqual(tmp_stderr.strip(), "")
    self.assertEqual(tmp_payload["version"], [2, 6, 0, 0])
    self.assertEqual(tmp_payload["version_ex"], [2, 6, 0, 0])
    self.assertEqual(tmp_payload["enc_rc"], 0)
    self.assertTrue(tmp_payload["enc_nonnull"])
    self.assertEqual(tmp_payload["dec_rc"], 0)
    self.assertTrue(tmp_payload["dec_nonnull"])

  def test_probe_has_no_static_openh264_dependency(self) -> None:
    """The binary linked against the loader does not depend on OpenH264."""
    if sys.platform.startswith("linux"):
      tmp_needed = elf.needed_libraries(_PROBE)
      self.assertFalse(
        any("openh264" in tmp_lib.lower() for tmp_lib in tmp_needed),
        tmp_needed,
      )
    elif sys.platform == "win32":
      tmp_needed = pe_imports.imported_dlls(_PROBE)
      self.assertFalse(
        any("openh264" in tmp_lib.lower() for tmp_lib in tmp_needed),
        tmp_needed,
      )
    elif sys.platform == "darwin":
      tmp_otool = subprocess.run(
        ["otool", "-L", str(_PROBE)],
        capture_output=True,
        encoding="utf-8",
        check=True,
        timeout=30,
      )
      self.assertNotIn("openh264", tmp_otool.stdout.lower())


if __name__ == "__main__":
  unittest.main(argv=sys.argv[:1])
