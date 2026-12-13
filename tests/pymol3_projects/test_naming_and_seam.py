# SPDX-License-Identifier: BSD-3-Clause
"""Tests for cross-platform project/chat naming and the OS platform seam."""

import importlib
import pathlib
import types

import pytest

from pymol3._projects import naming
from pymol3._projects import seam
from tests.pymol3_ui import qt_binding


def test_sanitize_name_replaces_windows_invalid_characters():
  """Invalid Windows filename characters and control chars become safe."""
  tmp_raw = '  Kinase: <A/B\\C> * ? "test" | \x01\n  '
  tmp_result = naming.sanitize_name(tmp_raw)
  for tmp_bad in '<>:"/\\|?*':
    assert tmp_bad not in tmp_result
  assert "\n" not in tmp_result
  assert "\x01" not in tmp_result
  assert tmp_result.startswith("Kinase")


def test_sanitize_name_strips_trailing_dots_and_spaces():
  """Leading and trailing dots and spaces are stripped safely."""
  assert naming.sanitize_name("  Project Alpha...  ") == "Project Alpha"
  assert naming.sanitize_name(".kinase") == "kinase"
  assert naming.sanitize_name("...hidden...") == "hidden"
  assert naming.sanitize_name("...") == "Untitled"
  assert naming.sanitize_name("   ", fallback="Fallback") == "Fallback"


@pytest.mark.parametrize(
    "reserved",
    ["CON", "con", "prn", "Aux", "NUL", "COM1", "com9", "LPT1", "lpt9"],
)
def test_sanitize_name_guards_windows_reserved_device_names(reserved: str):
  """Reserved Windows device names receive a trailing underscore.

  Args:
    reserved: Reserved Windows device stem under test.
  """
  tmp_result = naming.sanitize_name(reserved)
  assert tmp_result.casefold() != reserved.casefold()
  assert tmp_result.startswith(reserved)


def test_sanitize_name_truncates_long_names_without_trailing_dot():
  """Names longer than max_length truncate cleanly within the limit."""
  tmp_long = "A" * 50 + "." + "B" * 150
  tmp_result = naming.sanitize_name(tmp_long, max_length=60)
  assert len(tmp_result) <= 60
  assert not tmp_result.endswith(".")


def test_unique_name_is_case_insensitive():
  """Case-only variants are treated as collisions for macOS and Windows."""
  tmp_existing = ["Kinase Study", "kinase study 2"]
  assert naming.unique_name("kinase study", tmp_existing) == "kinase study 3"
  assert naming.unique_name("Novel", tmp_existing) == "Novel"


def test_unique_filename_preserves_suffix_and_avoids_case_collision():
  """Session and asset filenames keep suffixes and avoid case collisions."""
  tmp_existing = ["4hhb.cif", "4HHB (2).cif"]
  tmp_result = naming.unique_filename("4HHB", ".cif", tmp_existing)
  assert tmp_result == "4HHB (3).cif"


def test_unique_filename_keeps_long_stem_within_max_length():
  """Appending a collision counter still respects MAX_NAME_LENGTH."""
  tmp_base = "X" * naming.MAX_NAME_LENGTH
  tmp_result = naming.unique_filename(tmp_base, ".pse", [f"{tmp_base}.pse"])
  assert tmp_result.endswith(".pse")
  assert len(tmp_result[: -len(".pse")]) <= naming.MAX_NAME_LENGTH


def test_non_qt_seam_moves_to_library_trash_and_defaults_documents(
    tmp_path: pathlib.Path,
):
  """Without Qt, trash moves into <library>/.trash without overwriting.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_library = tmp_path / "library"
  tmp_library.mkdir()
  tmp_first = tmp_path / "first.pse"
  tmp_second = tmp_path / "second.pse"
  tmp_first.write_text("one", encoding="utf-8")
  tmp_second.write_text("two", encoding="utf-8")
  tmp_seam = seam.default_platform_seam(use_qt=False)
  tmp_docs = tmp_seam.documents_dir()
  assert tmp_docs.name
  assert tmp_seam.default_library_dir().name == seam.DEFAULT_LIBRARY_DIR_NAME
  tmp_trashed_one = tmp_seam.move_to_trash(tmp_first, tmp_library)
  tmp_trashed_two = tmp_seam.move_to_trash(tmp_second, tmp_library)
  assert not tmp_first.exists()
  assert not tmp_second.exists()
  assert tmp_trashed_one is not None and tmp_trashed_one.exists()
  assert tmp_trashed_two is not None and tmp_trashed_two.exists()
  assert tmp_trashed_one.parent == tmp_library / ".trash"
  assert tmp_trashed_one != tmp_trashed_two


def test_fallback_documents_dir_handles_missing_home(
    monkeypatch: pytest.MonkeyPatch,
):
  """Non-Qt Documents lookup falls back cleanly when HOME/USERPROFILE is unset.

  Args:
    monkeypatch: Pytest monkeypatch helper.
  """

  def _raise_missing_home() -> pathlib.Path:
    """Simulates Windows/CI environments without a user home variable.

    Returns:
      Never returns; always raises ``RuntimeError``.

    Raises:
      RuntimeError: Always.
    """
    raise RuntimeError("Could not determine home directory.")

  monkeypatch.setattr(
      pathlib.Path, "home", staticmethod(_raise_missing_home)
  )
  tmp_seam = seam.default_platform_seam(use_qt=False)
  assert tmp_seam.documents_dir().name == "Documents"
  assert tmp_seam.default_library_dir().name == seam.DEFAULT_LIBRARY_DIR_NAME


def test_qt_seam_handles_pyside_tuple_and_pyqt_bool(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
):
  """Qt moveToTrash wrapper handles both (bool, str) tuples and plain bools.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  tmp_target = tmp_path / "item.pse"
  tmp_target.write_text("data", encoding="utf-8")
  tmp_calls = []

  class _FakeQFile:
    """Stub QFile returning a PySide6-style (bool, path) tuple."""

    @staticmethod
    def moveToTrash(path: str):
      """Records the path and reports success with a destination path.

      Args:
        path: Target file path passed to QFile.moveToTrash.

      Returns:
        Tuple of (True, trashed_path).
      """
      tmp_calls.append(path)
      return (True, str(tmp_path / "Trash" / "item.pse"))

  tmp_qt = types.SimpleNamespace(
      QtCore=types.SimpleNamespace(
          QFile=_FakeQFile,
          QStandardPaths=types.SimpleNamespace(
              StandardLocation=types.SimpleNamespace(DocumentsLocation=1),
              writableLocation=lambda loc: str(tmp_path / "Docs"),
          ),
      )
  )
  monkeypatch.setattr(seam, "_load_qt_module", lambda: tmp_qt)
  tmp_seam = seam.default_platform_seam(use_qt=True)
  assert tmp_seam.documents_dir() == tmp_path / "Docs"
  tmp_result = tmp_seam.move_to_trash(tmp_target, tmp_path)
  assert tmp_calls == [str(tmp_target)]
  assert tmp_result == tmp_path / "Trash" / "item.pse"

  class _FakeBoolQFile:
    """Stub QFile returning a PyQt-style boolean failure."""

    @staticmethod
    def moveToTrash(path: str):
      """Reports failure to move ``path`` to trash.

      Args:
        path: Target file path passed to QFile.moveToTrash.

      Returns:
        False always.
      """
      return False

  tmp_qt.QtCore.QFile = _FakeBoolQFile
  with pytest.raises(OSError):
    tmp_seam.move_to_trash(tmp_target, tmp_path)


def test_seam_settings_round_trip(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
):
  """Library location and sidebar visibility persist through QSettings.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  tmp_qt = qt_binding.import_qt()
  tmp_ini = str(tmp_path / "projects.ini")
  monkeypatch.setattr(
      seam,
      "_open_qsettings",
      lambda: tmp_qt.QtCore.QSettings(
          tmp_ini, tmp_qt.QtCore.QSettings.Format.IniFormat
      ),
  )
  tmp_seam = seam.default_platform_seam(use_qt=True)
  assert tmp_seam.stored_library_dir() is None
  assert tmp_seam.stored_sidebar_visible() is True
  tmp_custom = tmp_path / "Shared Projects"
  tmp_seam.store_library_dir(tmp_custom)
  tmp_seam.store_sidebar_visible(False)
  assert tmp_seam.stored_library_dir() == tmp_custom
  assert tmp_seam.stored_sidebar_visible() is False
  assert tmp_seam.plugin_downloads_dir().name == "plugin_downloads"
  assert importlib.import_module("pymol3._projects.seam") is seam


def test_seam_env_var_overrides_stored_and_default_library_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
):
  """PYMOL_PLUS_LIBRARY_DIR overrides stored QSettings and default folders.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  assert seam.LIBRARY_DIR_ENV_VAR == "PYMOL_PLUS_LIBRARY_DIR"
  tmp_qt = qt_binding.import_qt()
  tmp_ini = str(tmp_path / "env_projects.ini")
  monkeypatch.setattr(
      seam,
      "_open_qsettings",
      lambda: tmp_qt.QtCore.QSettings(
          tmp_ini, tmp_qt.QtCore.QSettings.Format.IniFormat
      ),
  )
  tmp_seam = seam.default_platform_seam(use_qt=True)
  monkeypatch.delenv(seam.LIBRARY_DIR_ENV_VAR, raising=False)
  assert tmp_seam.env_library_dir() is None
  assert tmp_seam.resolve_library_dir() == tmp_seam.default_library_dir()

  tmp_stored = tmp_path / "StoredProjects"
  tmp_seam.store_library_dir(tmp_stored)
  assert tmp_seam.resolve_library_dir() == tmp_stored

  monkeypatch.setenv(seam.LIBRARY_DIR_ENV_VAR, "   ")
  assert tmp_seam.env_library_dir() is None
  assert tmp_seam.resolve_library_dir() == tmp_stored

  tmp_env_dir = tmp_path / "EnvOverrideProjects"
  monkeypatch.setenv(seam.LIBRARY_DIR_ENV_VAR, str(tmp_env_dir))
  assert tmp_seam.env_library_dir() == tmp_env_dir
  assert tmp_seam.resolve_library_dir() == tmp_env_dir

  monkeypatch.chdir(tmp_path)
  monkeypatch.setenv(seam.LIBRARY_DIR_ENV_VAR, "relative_lib")
  tmp_relative_resolved = tmp_seam.env_library_dir()
  assert tmp_relative_resolved == tmp_path / "relative_lib"
  assert tmp_relative_resolved.is_absolute()
