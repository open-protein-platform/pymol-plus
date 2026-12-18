# SPDX-License-Identifier: BSD-3-Clause
"""Tests for the Qt-free ProjectLibrary core and public pymol3.projects."""

import os
import pathlib
import subprocess
import sys
import zipfile

import pytest

from pymol3 import projects
from pymol3._projects import core
from pymol3._projects import locks
from pymol3._projects import manifest
from pymol3._projects import seam


def _make_library(
    root: pathlib.Path,
    cmd_module,
    owner_id: str,
    clock=None,
) -> core.ProjectLibrary:
  """Builds a headless ``ProjectLibrary`` wired to a non-Qt platform seam.

  Args:
    root: Temporary library root folder.
    cmd_module: Headless PyMOL ``Cmd`` instance.
    owner_id: Unique owner identifier simulating a PyMOL+ window.
    clock: Optional injectable epoch clock callable.

  Returns:
    Configured ``ProjectLibrary``.
  """
  return core.ProjectLibrary(
      root=root,
      cmd_module=cmd_module,
      seam=seam.default_platform_seam(use_qt=False),
      owner_id=owner_id,
      clock=clock,
  )


def test_import_projects_needs_no_qt_binding():
  """Importing pymol3.projects loads no Qt binding in a fresh interpreter."""
  tmp_environment = dict(os.environ)
  tmp_environment["PYTHONPATH"] = os.pathsep.join(sys.path)
  tmp_result = subprocess.run(
      [
          sys.executable,
          "-c",
          "import sys, pymol3.projects; "
          "sys.exit(any(name == 'pymol.Qt' or name.split('.')[0] in "
          "('PySide6', 'PyQt5', 'PyQt6', 'shiboken6') "
          "for name in sys.modules))",
      ],
      env=tmp_environment,
      capture_output=True,
      text=True,
      check=False,
  )
  assert tmp_result.returncode == 0, tmp_result.stderr
  assert projects.FEATURE.name == projects.FEATURE_NAME


def test_first_start_creates_unsorted_and_subsequent_start_restores_last_chat(
    tmp_path: pathlib.Path, pymol_cmd
):
  """First start creates Unsorted + 1 chat; next start restores last chat.

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
  """
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_first = _make_library(tmp_root, pymol_cmd, "win-1")
  tmp_chat_one = tmp_first.open_startup_chat()
  assert tmp_first.current_project is not None
  assert tmp_first.current_project.title == core.UNSORTED_PROJECT_NAME
  pymol_cmd.pseudoatom("ligand_a", pos=[1.0, 2.0, 3.0])
  tmp_project_two = tmp_first.create_project("Kinase study")
  tmp_chat_two = tmp_first.create_chat(tmp_project_two.project_id, "Binding")
  pymol_cmd.pseudoatom("kinase_b", pos=[4.0, 5.0, 6.0])
  tmp_first.close()

  tmp_second = _make_library(tmp_root, pymol_cmd, "win-2")
  tmp_restored = tmp_second.open_startup_chat()
  assert tmp_restored.chat_id == tmp_chat_two.chat_id
  assert tmp_second.current_project.project_id == tmp_project_two.project_id
  assert "kinase_b" in pymol_cmd.get_names("all")
  assert "ligand_a" not in pymol_cmd.get_names("all")
  tmp_second.close()
  assert tmp_chat_one.chat_id != tmp_chat_two.chat_id


def test_second_process_opens_new_chat_in_unsorted_and_respects_locks(
    tmp_path: pathlib.Path, pymol_cmd
):
  """A second window on the same library starts in Unsorted and sees locks.

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
  """
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_win_one = _make_library(tmp_root, pymol_cmd, "win-1")
  tmp_chat_one = tmp_win_one.open_startup_chat()
  tmp_proj_one = tmp_win_one.current_project

  tmp_win_two = _make_library(tmp_root, pymol_cmd, "win-2")
  tmp_chat_two = tmp_win_two.open_startup_chat()
  assert tmp_win_two.current_project.title == core.UNSORTED_PROJECT_NAME
  assert tmp_chat_two.chat_id != tmp_chat_one.chat_id
  assert tmp_win_two.is_chat_locked(
      tmp_proj_one.project_id, tmp_chat_one.chat_id
  )
  with pytest.raises(locks.ChatLockError):
    tmp_win_two.open_chat(tmp_proj_one.project_id, tmp_chat_one.chat_id)
  assert tmp_win_two.current_chat.chat_id == tmp_chat_two.chat_id
  tmp_win_two.close()
  tmp_win_one.close()


def test_switching_chats_isolates_settings_wizards_and_fetch_path(
    tmp_path: pathlib.Path, pymol_cmd
):
  """Switching sessions clears settings, wizards, and fetch_path cleanly.

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
  """
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_lib = _make_library(tmp_root, pymol_cmd, "win-1")
  tmp_chat_one = tmp_lib.open_startup_chat()
  tmp_proj_one = tmp_lib.current_project
  pymol_cmd.pseudoatom("obj_one")
  pymol_cmd.set("cartoon_fancy_helices", 1)
  pymol_cmd.wizard("message", ["temporary wizard"])
  assert pymol_cmd.get_wizard() is not None

  tmp_proj_two = tmp_lib.create_project("Beta")
  tmp_chat_two = tmp_lib.create_chat(tmp_proj_two.project_id, "Clean")
  assert pymol_cmd.get_wizard() is None
  assert pymol_cmd.get_setting_boolean("cartoon_fancy_helices") is False
  assert "obj_one" not in pymol_cmd.get_names("all")
  assert pathlib.Path(pymol_cmd.get("fetch_path")) == (
      tmp_root / tmp_proj_two.folder / manifest.ASSETS_DIR_NAME
  )

  tmp_lib.open_chat(tmp_proj_one.project_id, tmp_chat_one.chat_id)
  assert pymol_cmd.get_setting_boolean("cartoon_fancy_helices") is True
  assert "obj_one" in pymol_cmd.get_names("all")
  assert pathlib.Path(pymol_cmd.get("fetch_path")) == (
      tmp_root / tmp_proj_one.folder / manifest.ASSETS_DIR_NAME
  )
  tmp_lib.open_chat(tmp_proj_two.project_id, tmp_chat_two.chat_id)
  assert "obj_one" not in pymol_cmd.get_names("all")
  tmp_lib.close()


def test_failed_save_aborts_switch_and_preserves_session(
    tmp_path: pathlib.Path, pymol_cmd, monkeypatch: pytest.MonkeyPatch
):
  """A failed save aborts switching and leaves the active session untouched.

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_lib = _make_library(tmp_root, pymol_cmd, "win-1")
  tmp_chat_one = tmp_lib.open_startup_chat()
  tmp_proj_one = tmp_lib.current_project
  tmp_chat_two = tmp_lib.create_chat(tmp_proj_one.project_id, "Second")
  tmp_lib.open_chat(tmp_proj_one.project_id, tmp_chat_one.chat_id)
  pymol_cmd.pseudoatom("important_unsaved_atom")

  def _broken_save(filename: str, format: str = "", quiet: int = 1):
    """Simulates a disk-full write failure during save.

    Args:
      filename: Destination path.
      format: PyMOL export format.
      quiet: Quiet flag.

    Raises:
      OSError: Always.
    """
    raise OSError("disk full")

  monkeypatch.setattr(pymol_cmd, "save", _broken_save)
  with pytest.raises(core.SaveFailedError):
    tmp_lib.open_chat(tmp_proj_one.project_id, tmp_chat_two.chat_id)
  assert tmp_lib.current_chat.chat_id == tmp_chat_one.chat_id
  assert "important_unsaved_atom" in pymol_cmd.get_names("all")

  monkeypatch.undo()
  tmp_lib.close()


def test_fork_rename_move_and_delete_to_trash(
    tmp_path: pathlib.Path, pymol_cmd
):
  """Fork, rename, move, and delete manage files, assets, and Unsorted safely.

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
  """
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_lib = _make_library(tmp_root, pymol_cmd, "win-1")
  tmp_unsorted = tmp_lib.ensure_unsorted()
  tmp_orig = tmp_lib.open_startup_chat()
  pymol_cmd.pseudoatom("fork_target")
  tmp_asset = (
      tmp_root / tmp_unsorted.folder / manifest.ASSETS_DIR_NAME / "ref.cif"
  )
  tmp_asset.write_text("data_ref", encoding="utf-8")

  tmp_fork = tmp_lib.fork_chat(tmp_unsorted.project_id, tmp_orig.chat_id)
  assert tmp_fork.title == f"{tmp_orig.title} (fork)"
  assert tmp_fork.forked_from == tmp_orig.chat_id
  assert "fork_target" in pymol_cmd.get_names("all")

  tmp_renamed_chat = tmp_lib.rename_chat(
      tmp_unsorted.project_id, tmp_fork.chat_id, "Refined Pose"
  )
  assert tmp_renamed_chat.file == "Refined Pose.pse"
  assert (
      tmp_root
      / tmp_unsorted.folder
      / manifest.SESSIONS_DIR_NAME
      / "Refined Pose.pse"
  ).is_file()
  assert pathlib.Path(pymol_cmd.get("session_file")).name == "Refined Pose.pse"

  tmp_target_proj = tmp_lib.create_project("Target Study")
  tmp_moved = tmp_lib.move_chat(
      tmp_unsorted.project_id,
      tmp_renamed_chat.chat_id,
      tmp_target_proj.project_id,
  )
  assert tmp_lib.current_project.project_id == tmp_target_proj.project_id
  assert (
      tmp_root
      / tmp_target_proj.folder
      / manifest.SESSIONS_DIR_NAME
      / tmp_moved.file
  ).is_file()
  assert tmp_asset.is_file()
  assert not (
      tmp_root / tmp_target_proj.folder / manifest.ASSETS_DIR_NAME / "ref.cif"
  ).exists()

  tmp_renamed_proj = tmp_lib.rename_project(
      tmp_target_proj.project_id, "Renamed Study"
  )
  assert tmp_renamed_proj.folder == "Renamed Study"
  assert pathlib.Path(pymol_cmd.get("fetch_path")) == (
      tmp_root / "Renamed Study" / manifest.ASSETS_DIR_NAME
  )

  with pytest.raises(core.ProjectLibraryError):
    tmp_lib.rename_project(tmp_unsorted.project_id, "Other")
  with pytest.raises(core.ProjectLibraryError):
    tmp_lib.delete_project(tmp_unsorted.project_id)

  tmp_lib.delete_chat(tmp_renamed_proj.project_id, tmp_moved.chat_id)
  assert tmp_lib.current_chat.chat_id == tmp_orig.chat_id
  assert (tmp_root / seam.TRASH_DIR_NAME).is_dir()
  tmp_lib.close()


def test_export_session_and_dirty_autosave_and_zip_round_trip(
    tmp_path: pathlib.Path, pymol_cmd
):
  """Export session preserves session_file; dirty ticks trigger 5-min autosave.

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
  """
  tmp_now = [1000.0]
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_lib = _make_library(
      tmp_root, pymol_cmd, "win-1", clock=lambda: tmp_now[0]
  )
  tmp_chat = tmp_lib.open_startup_chat()
  tmp_proj = tmp_lib.current_project
  tmp_expected_session = tmp_lib.current_session_path

  assert not tmp_lib.observe_tick()
  assert not tmp_lib.maybe_autosave()

  pymol_cmd.pseudoatom("autosave_atom")
  assert tmp_lib.observe_tick()
  tmp_now[0] += core.AUTOSAVE_INTERVAL_SECONDS - 10.0
  assert not tmp_lib.maybe_autosave()
  tmp_now[0] += 15.0
  assert tmp_lib.maybe_autosave()
  assert not tmp_lib.is_dirty

  pymol_cmd.set("bg_rgb", [0.2, 0.3, 0.4])
  assert tmp_lib.observe_tick(
      setting_updates=[pymol_cmd.setting._get_index("bg_rgb")]
  )

  tmp_exported_pse = tmp_path / "outside.pse"
  tmp_lib.export_session(tmp_exported_pse)
  assert tmp_exported_pse.is_file()
  assert pathlib.Path(pymol_cmd.get("session_file")) == tmp_expected_session

  tmp_external_pse = tmp_path / "cli_loaded.pse"
  pymol_cmd.save(str(tmp_external_pse), format="pse", quiet=1)
  pymol_cmd.load(str(tmp_external_pse), quiet=1)
  assert tmp_lib.observe_tick()
  assert pathlib.Path(pymol_cmd.get("session_file")) == tmp_expected_session

  tmp_zip = tmp_path / "export.zip"
  tmp_lib.export_project(tmp_proj.project_id, tmp_zip)
  assert zipfile.is_zipfile(tmp_zip)
  tmp_imported = tmp_lib.import_project(tmp_zip)
  assert tmp_imported.title == f"{tmp_proj.title} 2"
  tmp_imported_pse = (
      tmp_root
      / tmp_imported.folder
      / manifest.SESSIONS_DIR_NAME
      / tmp_imported.chats[0].file
  )
  tmp_lib.close()

  pymol_cmd.reinitialize()
  pymol_cmd.load(str(tmp_imported_pse), quiet=1)
  assert "autosave_atom" in pymol_cmd.get_names("all")
  assert tmp_chat.chat_id


def test_dirty_detection_covers_visual_edits_and_ignores_open_batch(
    tmp_path: pathlib.Path, pymol_cmd
):
  """Dirty tracking catches color/rep/vis/object-settings, ignores open batch.

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
  """
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_lib = _make_library(tmp_root, pymol_cmd, "win-1")
  tmp_chat_one = tmp_lib.open_startup_chat()
  tmp_proj = tmp_lib.current_project
  pymol_cmd.pseudoatom("mol1", pos=[0.0, 0.0, 0.0])
  pymol_cmd.get_setting_updates()
  tmp_chat_two = tmp_lib.create_chat(tmp_proj.project_id, "Second")
  assert tmp_chat_two.chat_id != tmp_chat_one.chat_id

  tmp_lib.open_chat(tmp_proj.project_id, tmp_chat_one.chat_id)
  tmp_open_updates = pymol_cmd.get_setting_updates()
  assert not tmp_lib.observe_tick(setting_updates=tmp_open_updates)
  assert not tmp_lib.is_dirty

  pymol_cmd.color("red", "mol1", quiet=1)
  assert tmp_lib.observe_tick()
  tmp_lib.save_current_chat()

  pymol_cmd.show("spheres", "mol1")
  assert tmp_lib.observe_tick()
  tmp_lib.save_current_chat()

  pymol_cmd.disable("mol1")
  assert tmp_lib.observe_tick()
  tmp_lib.save_current_chat()

  pymol_cmd.set("sphere_scale", 0.5, "mol1", quiet=1)
  assert tmp_lib.observe_tick()
  tmp_lib.close()


def test_corrupt_target_pse_preserves_previous_session_in_memory(
    tmp_path: pathlib.Path, pymol_cmd
):
  """Opening a corrupt .pse fails safely and keeps the previous session loaded.

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
  """
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_lib = _make_library(tmp_root, pymol_cmd, "win-1")
  tmp_chat_one = tmp_lib.open_startup_chat()
  tmp_proj = tmp_lib.current_project
  tmp_chat_two = tmp_lib.create_chat(tmp_proj.project_id, "Corrupt")
  tmp_corrupt_path = tmp_lib.chat_session_path(tmp_proj, tmp_chat_two)
  tmp_lib.open_chat(tmp_proj.project_id, tmp_chat_one.chat_id)
  pymol_cmd.pseudoatom("preserved_atom")
  tmp_lib.save_current_chat()
  tmp_corrupt_path.write_bytes(b"corrupted-pse-bytes")

  with pytest.raises(core.ProjectLibraryError):
    tmp_lib.open_chat(tmp_proj.project_id, tmp_chat_two.chat_id)
  assert tmp_lib.current_chat.chat_id == tmp_chat_one.chat_id
  assert "preserved_atom" in pymol_cmd.get_names("all")
  assert not tmp_lib.is_dirty
  tmp_lib.close()


def test_open_chat_preserves_display_scale_factor_across_reinitialize(
    tmp_path: pathlib.Path, pymol_cmd
):
  """Switching chats preserves display_scale_factor across reinitialize().

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
  """
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_lib = _make_library(tmp_root, pymol_cmd, "win-1")
  tmp_chat_one = tmp_lib.open_startup_chat()
  tmp_proj = tmp_lib.current_project
  pymol_cmd.set("display_scale_factor", 2, quiet=1)
  tmp_chat_two = tmp_lib.create_chat(tmp_proj.project_id, "Second")
  assert pymol_cmd.get_setting_int("display_scale_factor") == 2
  tmp_lib.open_chat(tmp_proj.project_id, tmp_chat_one.chat_id)
  assert pymol_cmd.get_setting_int("display_scale_factor") == 2
  assert tmp_chat_two.chat_id != tmp_chat_one.chat_id
  tmp_lib.close()


def test_delete_project_preserves_active_chat_and_lock_if_trash_fails(
    tmp_path: pathlib.Path, pymol_cmd, monkeypatch: pytest.MonkeyPatch
):
  """If moving a project to trash fails, active chat and lock stay intact.

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_lib = _make_library(tmp_root, pymol_cmd, "win-1")
  tmp_lib.open_startup_chat()
  tmp_proj = tmp_lib.create_project("LockedFolder")
  tmp_chat = tmp_lib.create_chat(tmp_proj.project_id, "Work")

  monkeypatch.setattr(
      tmp_lib._seam,
      "move_to_trash",
      lambda path, root: (_ for _ in ()).throw(OSError("in use")),
  )
  with pytest.raises(OSError):
    tmp_lib.delete_project(tmp_proj.project_id)
  assert tmp_lib.current_project is not None
  assert tmp_lib.current_project.project_id == tmp_proj.project_id
  assert tmp_lib.current_chat is not None
  assert tmp_lib.current_chat.chat_id == tmp_chat.chat_id
  assert locks.is_locked_by_other(
      tmp_lib.project_dir(tmp_proj), tmp_chat.chat_id, "other-win"
  )
  monkeypatch.undo()
  tmp_lib.close()


def test_case_only_rename_executes_disk_rename_for_chat_and_project(
    tmp_path: pathlib.Path, pymol_cmd, monkeypatch: pytest.MonkeyPatch
):
  """Case-only renames always rename on disk even when Path compares equal.

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_lib = _make_library(tmp_root, pymol_cmd, "win-1")
  tmp_lib.open_startup_chat()
  tmp_proj = tmp_lib.create_project("kinase")
  tmp_chat = tmp_lib.create_chat(tmp_proj.project_id, "overview")
  tmp_replacements: list[tuple[str, str]] = []
  tmp_real_replace = os.replace

  def _recording_replace(source: str, target: str) -> None:
    """Records os.replace calls and performs the rename.

    Args:
      source: Source path string.
      target: Target path string.
    """
    tmp_replacements.append(
        (pathlib.Path(source).name, pathlib.Path(target).name)
    )
    tmp_real_replace(source, target)

  monkeypatch.setattr(os, "replace", _recording_replace)
  tmp_renamed_chat = tmp_lib.rename_chat(
      tmp_proj.project_id, tmp_chat.chat_id, "Overview"
  )
  assert tmp_renamed_chat.file == "Overview.pse"
  tmp_chat_renames = [
      tmp_pair
      for tmp_pair in tmp_replacements
      if tmp_pair[1] != "project.json"
  ]
  assert len(tmp_chat_renames) == 2
  assert tmp_chat_renames[-1][1] == "Overview.pse"

  tmp_replacements.clear()
  tmp_renamed_proj = tmp_lib.rename_project(tmp_proj.project_id, "Kinase")
  assert tmp_renamed_proj.folder == "Kinase"
  tmp_proj_renames = [
      tmp_pair
      for tmp_pair in tmp_replacements
      if tmp_pair[1] != "project.json"
  ]
  assert len(tmp_proj_renames) == 2
  assert tmp_proj_renames[-1][1] == "Kinase"
  tmp_lib.close()


def test_export_session_selects_psw_format_for_show_files(
    tmp_path: pathlib.Path, pymol_cmd, monkeypatch: pytest.MonkeyPatch
):
  """export_session chooses psw for .psw/.pzw/.psw.gz and keeps session_file.

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_lib = _make_library(tmp_root, pymol_cmd, "win-1")
  tmp_lib.open_startup_chat()
  pymol_cmd.pseudoatom("export_probe")

  tmp_recorded_formats: list[tuple[str, str]] = []
  tmp_original_save = pymol_cmd.save

  def _recording_save(
      filename: str,
      selection: str = "(all)",
      state: int = -1,
      format: str = "",
      quiet: int = 1,
  ):
    """Records save filename/format pairs and delegates to ``pymol_cmd.save``.

    Args:
      filename: Output path passed to ``save``.
      selection: Selection string.
      state: State index.
      format: Explicit session format string.
      quiet: Quiet flag.

    Returns:
      Result of the underlying ``save`` call.
    """
    tmp_recorded_formats.append((pathlib.Path(filename).name, format))
    return tmp_original_save(
        filename, selection=selection, state=state, format=format, quiet=quiet
    )

  monkeypatch.setattr(pymol_cmd, "save", _recording_save)

  tmp_targets = [
      (tmp_path / "out.pse", "pse"),
      (tmp_path / "out.psw", "psw"),
      (tmp_path / "out.pzw", "psw"),
      (tmp_path / "out.psw.gz", "psw"),
  ]
  for tmp_target, tmp_expected in tmp_targets:
    tmp_lib.export_session(tmp_target)
    assert tmp_target.is_file()
    assert tmp_recorded_formats[-1] == (tmp_target.name, tmp_expected)
    assert pathlib.Path(pymol_cmd.get("session_file")) == (
        tmp_lib.current_session_path
    )

  monkeypatch.undo()
  tmp_lib.close()


def test_import_corrupt_pse_rolls_back_chat_and_session_file(
    tmp_path: pathlib.Path, pymol_cmd
):
  """Corrupt .pse import cleans up copied file and manifest entry on error.

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
  """
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_lib = _make_library(tmp_root, pymol_cmd, "win-1")
  tmp_proj = tmp_lib.create_project("Kinase")
  tmp_chat = tmp_lib.create_chat(tmp_proj.project_id, "Valid")
  tmp_corrupt = tmp_path / "broken.pse"
  tmp_corrupt.write_bytes(b"not-a-valid-pymol-session")

  with pytest.raises(core.ProjectLibraryError):
    tmp_lib.import_pse_as_chat(tmp_corrupt, project_id=tmp_proj.project_id)

  tmp_reloaded = tmp_lib._find_project(tmp_proj.project_id)
  assert [tmp_item.chat_id for tmp_item in tmp_reloaded.chats] == [
      tmp_chat.chat_id
  ]
  assert not (
      tmp_lib.project_dir(tmp_reloaded)
      / manifest.SESSIONS_DIR_NAME
      / "broken.pse"
  ).exists()
  assert tmp_lib.current_chat.chat_id == tmp_chat.chat_id
  tmp_lib.close()


def test_fork_chat_blocks_locked_chat_and_keeps_same_project_save_timestamp(
    tmp_path: pathlib.Path, pymol_cmd
):
  """fork_chat enforces chat locks and reloads manifest after saving active.

  Args:
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.
  """
  tmp_tick = [1000.0]
  tmp_root = tmp_path / "PyMOL Projects"
  tmp_win_one = _make_library(
      tmp_root, pymol_cmd, "win-1", clock=lambda: tmp_tick[0]
  )
  tmp_win_two = _make_library(
      tmp_root, pymol_cmd, "win-2", clock=lambda: tmp_tick[0]
  )
  tmp_proj = tmp_win_one.create_project("Kinase")
  tmp_other = tmp_win_one.create_chat(tmp_proj.project_id, "Other")
  tmp_active = tmp_win_one.create_chat(tmp_proj.project_id, "Active")

  locks.acquire_lock(
      tmp_win_two.project_dir(tmp_proj),
      tmp_other.chat_id,
      "win-2",
      now=tmp_tick[0],
  )
  with pytest.raises(locks.ChatLockError):
    tmp_win_one.fork_chat(tmp_proj.project_id, tmp_other.chat_id)
  locks.release_lock(
      tmp_win_two.project_dir(tmp_proj), tmp_other.chat_id, "win-2"
  )

  tmp_tick[0] += 5.0
  tmp_fork = tmp_win_one.fork_chat(tmp_proj.project_id, tmp_other.chat_id)
  tmp_reloaded = tmp_win_one._find_project(tmp_proj.project_id)
  tmp_saved_active = next(
      tmp_item
      for tmp_item in tmp_reloaded.chats
      if tmp_item.chat_id == tmp_active.chat_id
  )
  assert tmp_fork.forked_from == tmp_other.chat_id
  assert tmp_saved_active.modified >= tmp_active.modified
  tmp_win_one.close()
