# SPDX-License-Identifier: BSD-3-Clause
"""Integration tests for pymol3.projects and edited PyMOLQtGUI hooks."""

from __future__ import annotations

import importlib
import importlib.util
import pathlib
import sys
import types

import pytest

import pymol
from pymol3 import app
from pymol3 import projects
from pymol3._projects import assets
from pymol3._projects import core
from pymol3._projects import seam
from tests.pymol3_projects import conftest as projects_conftest
from tests.pymol3_ui import qt_binding

qt = qt_binding.import_qt()
"""The Qt binding PyMOL found."""

file_dialogs = importlib.import_module("pmg_qt.file_dialogs")
"""Upstream file dialogs module loaded after Qt availability check."""

sidebar = importlib.import_module("pymol3._projects.sidebar")
"""Sidebar module loaded after Qt availability check."""

_EDITED_ROOT = (
    pathlib.Path(__file__).resolve().parents[2] / "distribution" / "edited"
)
"""Root directory holding edited PyMOL overlay files."""


def _load_edited(module_name: str, relative_path: str):
  """Loads an overlay module from ``distribution/edited/`` by file path.

  Args:
    module_name: Synthetic target module name.
    relative_path: Path relative to ``distribution/edited/``.

  Returns:
    Loaded module object.
  """
  tmp_path = _EDITED_ROOT / relative_path
  tmp_spec = importlib.util.spec_from_file_location(module_name, tmp_path)
  assert tmp_spec is not None and tmp_spec.loader is not None
  tmp_module = importlib.util.module_from_spec(tmp_spec)
  tmp_previous = sys.modules.get(module_name)
  sys.modules[module_name] = tmp_module
  try:
    tmp_spec.loader.exec_module(tmp_module)
  finally:
    if tmp_previous is None:
      sys.modules.pop(module_name, None)
    else:
      sys.modules[module_name] = tmp_previous
  return tmp_module


@pytest.fixture
def gui_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path, pymol_cmd
):
  """Sets up an isolated window, QSettings, and edited ``PyMOLQtGUI`` module.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.

  Yields:
    Tuple ``(gui_module, window, library_root, platform_seam, cmd)``.
  """
  with projects_conftest.qt_project_window_env(
      monkeypatch,
      tmp_path,
      pymol_cmd,
      feature_modules=("pymol3.projects",),
      new_gui=False,
  ) as (tmp_qt, tmp_window, tmp_library_root, tmp_seam):
    del tmp_qt
    monkeypatch.setattr(
        seam, "default_platform_seam", lambda use_qt=None: tmp_seam
    )
    monkeypatch.setattr(pymol.invocation.options, "deferred", [])
    monkeypatch.setattr(pymol.invocation.options, "pymolrc", None)

    tmp_gui_mod = _load_edited(
        "pmg_qt._test_projects_qt_gui", "pmg_qt/pymol_qt_gui.py"
    )

    tmp_window.recent_filenames = []
    tmp_window.recent_filenames_add = (
        lambda path: tmp_window.recent_filenames.append(path)
    )
    tmp_window.load_dialog = types.MethodType(
        tmp_gui_mod.PyMOLQtGUI.load_dialog, tmp_window
    )
    tmp_window.session_save = types.MethodType(
        tmp_gui_mod.PyMOLQtGUI.session_save, tmp_window
    )
    tmp_window.session_save_as = types.MethodType(
        tmp_gui_mod.PyMOLQtGUI.session_save_as, tmp_window
    )
    tmp_window.closeEvent = types.MethodType(
        tmp_gui_mod.PyMOLQtGUI.closeEvent, tmp_window
    )
    tmp_window.confirm_quit = types.MethodType(
        tmp_gui_mod.PyMOLQtGUI.confirm_quit, tmp_window
    )
    tmp_window.show()

    yield tmp_gui_mod, tmp_window, tmp_library_root, tmp_seam, pymol_cmd

    tmp_controller = getattr(tmp_window, projects._CONTROLLER_ATTRIBUTE, None)
    if tmp_controller is not None:
      tmp_controller.shutdown_best_effort()
    projects._ACTIVE_CONTROLLER = None
    monkeypatch.setattr(pymol_cmd, "quit", lambda code=0: None)
    tmp_window.close()
    tmp_window.deleteLater()


_SAMPLE_PDB = (
    "ATOM      1  CA  ALA A   1       1.000   2.000   3.000"
    "  1.00  0.00           C\nEND\n"
)
"""Minimal valid PDB payload used in GUI integration tests."""


def test_classic_gui_leaves_load_save_close_and_title_unchanged(
    gui_env, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
):
  """In classic GUI mode, project library hooks are inert no-ops.

  Args:
    gui_env: GUI integration test fixture.
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  tmp_gui_mod, tmp_window, tmp_root, _, tmp_cmd = gui_env
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, app.CLASSIC)
  app.register(projects.FEATURE)
  app.start(tmp_window)
  app.ready(tmp_window)
  assert not tmp_root.exists()
  assert projects.format_window_title(tmp_window, "demo.pse") is None

  tmp_pdb = tmp_path / "sample.pdb"
  tmp_pdb.write_text(_SAMPLE_PDB, encoding="utf-8")
  tmp_seen: list[str] = []
  monkeypatch.setattr(
      file_dialogs,
      "load_dialog",
      lambda parent, fname, **kw: tmp_seen.append(fname) or True,
  )
  tmp_window.load_dialog(str(tmp_pdb))
  assert tmp_seen == [str(tmp_pdb)]

  tmp_saved: list[str] = []
  monkeypatch.setattr(
      tmp_window,
      "session_save_as",
      lambda fname="": tmp_saved.append(fname),
  )
  tmp_out = tmp_path / "classic.pse"
  tmp_cmd.set("session_file", str(tmp_out), quiet=1)
  tmp_window.session_save()
  assert tmp_saved == [str(tmp_out)]


def test_new_gui_imports_assets_scripts_urls_large_files_and_pse(
    gui_env, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
):
  """New GUI routes structures to assets/, scripts in place, and .pse to chats.

  Args:
    gui_env: GUI integration test fixture.
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  _, tmp_window, _, _, tmp_cmd = gui_env
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, app.NEW)
  app.register(projects.FEATURE)
  app.start(tmp_window)
  app.ready(tmp_window)

  tmp_controller = getattr(tmp_window, projects._CONTROLLER_ATTRIBUTE)
  tmp_assets_dir = tmp_controller.library.current_assets_dir
  assert tmp_assets_dir is not None

  tmp_pdb = tmp_path / "outside.pdb"
  tmp_pdb.write_text(_SAMPLE_PDB, encoding="utf-8")
  tmp_loaded_paths: list[str] = []
  monkeypatch.setattr(
      file_dialogs,
      "load_dialog",
      lambda parent, fname, **kw: tmp_loaded_paths.append(fname) or True,
  )
  assert tmp_window.load_dialog(str(tmp_pdb))
  assert pathlib.Path(tmp_loaded_paths[-1]).parent == tmp_assets_dir

  tmp_script = tmp_path / "run_me.pml"
  tmp_script.write_text("bg_color white\n", encoding="utf-8")
  assert tmp_window.load_dialog(str(tmp_script))
  assert tmp_loaded_paths[-1] == str(tmp_script)
  assert not (tmp_assets_dir / "run_me.pml").exists()

  tmp_url = "https://files.rcsb.org/download/1UBQ.cif"
  assert tmp_window.load_dialog(tmp_url)
  assert tmp_loaded_paths[-1] == tmp_url

  tmp_traj = tmp_path / "big.xtc"
  tmp_traj.write_bytes(b"traj")
  monkeypatch.setattr(assets, "LARGE_FILE_THRESHOLD_BYTES", 2)
  monkeypatch.setattr(
      sidebar,
      "ask_copy_large_file",
      lambda parent, fname, size: "in_place",
  )
  assert tmp_window.load_dialog(str(tmp_traj))
  assert tmp_loaded_paths[-1] == str(tmp_traj)
  assert not (tmp_assets_dir / "big.xtc").exists()

  tmp_pse_a = tmp_path / "SavedA.pse"
  tmp_cmd.pseudoatom("from_saved_a")
  tmp_cmd.save(str(tmp_pse_a), format="pse", quiet=1)
  tmp_cmd.reinitialize()
  assert tmp_controller.library.is_current_session_empty()
  assert tmp_window.load_dialog(str(tmp_pse_a))
  assert tmp_controller.library.current_chat.title == "SavedA"
  assert "from_saved_a" in tmp_cmd.get_names("all")

  tmp_pse_b = tmp_path / "SavedB.pse"
  tmp_cmd.reinitialize()
  tmp_cmd.pseudoatom("from_saved_b")
  tmp_cmd.save(str(tmp_pse_b), format="pse", quiet=1)
  tmp_cmd.reinitialize()
  tmp_cmd.pseudoatom("existing_atom")

  monkeypatch.setattr(
      sidebar,
      "ask_pse_open_mode",
      lambda parent, fname: "merge",
  )
  monkeypatch.setattr(
      file_dialogs,
      "load_dialog",
      lambda parent, fname, **kw: tmp_cmd.load(
          fname, partial=kw.get("partial", 0), quiet=1
      )
      or True,
  )
  assert tmp_window.load_dialog(str(tmp_pse_b))
  assert tmp_controller.library.current_chat.title == "SavedA"
  assert "existing_atom" in tmp_cmd.get_names("all")
  assert "from_saved_b" in tmp_cmd.get_names("all")


def test_new_gui_save_export_close_quit_library_switch_and_launch_args(
    gui_env, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
):
  """Save, Save As, close/quit guards, Library location, and launch args work.

  Args:
    gui_env: GUI integration test fixture.
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  tmp_gui_mod, tmp_window, tmp_root, _, tmp_cmd = gui_env
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, app.NEW)
  tmp_launch_pdb = tmp_path / "double_clicked.pdb"
  tmp_launch_pdb.write_text(_SAMPLE_PDB, encoding="utf-8")
  monkeypatch.setattr(
      pymol.invocation.options,
      "deferred",
      ["_do__ cmd.splash(1)", str(tmp_launch_pdb)],
  )
  app.register(projects.FEATURE)
  app.start(tmp_window)
  assert str(tmp_launch_pdb) not in pymol.invocation.options.deferred
  app.ready(tmp_window)

  tmp_controller = getattr(tmp_window, projects._CONTROLLER_ATTRIBUTE)
  assert (
      tmp_controller.library.current_assets_dir / "double_clicked.pdb"
  ).is_file()
  assert "double_clicked" in tmp_cmd.get_names("all")

  tmp_export_target = tmp_path / "exported.pse"
  tmp_window.session_save_as(str(tmp_export_target))
  assert tmp_export_target.is_file()
  assert (
      pathlib.Path(tmp_cmd.get("session_file"))
      == tmp_controller.library.current_session_path
  )

  tmp_window.session_save()
  assert tmp_controller.library.current_session_path.is_file()

  tmp_other_library = tmp_path / "Synced Library"
  assert tmp_controller.choose_library_location(tmp_other_library)
  assert tmp_controller.library.root == tmp_other_library
  assert tmp_other_library.exists()
  assert tmp_root.exists()

  tmp_quit_calls: list[int] = []
  monkeypatch.setattr(
      tmp_cmd, "quit", lambda code=0: tmp_quit_calls.append(code)
  )
  tmp_ignored: list[bool] = []
  tmp_event = types.SimpleNamespace(ignore=lambda: tmp_ignored.append(True))
  with monkeypatch.context() as tmp_patch:
    tmp_patch.setattr(
        tmp_controller.library,
        "close",
        lambda: (_ for _ in ()).throw(core.SaveFailedError("disk full")),
    )
    tmp_window.closeEvent(tmp_event)
    assert tmp_ignored == [True]
    assert tmp_quit_calls == []
    assert not tmp_controller.widget.notice_banner.isHidden()

    tmp_app_quit_calls: list[bool] = []
    tmp_patch.setattr(
        qt.QtWidgets.QApplication.instance(),
        "quit",
        lambda: tmp_app_quit_calls.append(True),
    )
    tmp_window.confirm_quit()
    assert tmp_app_quit_calls == []

  tmp_window.closeEvent(tmp_event)
  assert tmp_quit_calls == [0]

  tmp_menu_texts = [
      tmp_action.text() for tmp_action in tmp_window.menudict["File"].actions()
  ]
  assert "Library location…" in tmp_menu_texts
  assert "Import project…" in tmp_menu_texts
  assert tmp_gui_mod is not None


def test_windows_quit_command_runs_save_before_pymol_free(
    gui_env, monkeypatch: pytest.MonkeyPatch
):
  """On Windows too, pymol._cmd.quit runs shutdown save before C quit.

  Args:
    gui_env: GUI integration test fixture.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_gui_mod, tmp_window, _, _, tmp_cmd = gui_env
  tmp_events: list[str] = []
  with monkeypatch.context() as tmp_patch:
    tmp_patch.setattr(pymol, "IS_WINDOWS", True)
    tmp_patch.setattr(pymol.cmd, "_COb", object())
    tmp_patch.setattr(
        pymol._cmd,
        "quit",
        lambda instance, code=0: tmp_events.append(f"c_quit:{code}"),
    )
    tmp_patch.setattr(
        projects,
        "handle_quit_command",
        lambda: tmp_events.append("save_hook"),
    )
    tmp_result = tmp_gui_mod.quit_without_exit_handlers()
    assert tmp_result is False
    pymol._cmd.quit(pymol.cmd._COb, 0)
    assert tmp_events == ["save_hook", "c_quit:0"]

    tmp_events.clear()
    pymol._cmd.quit(object(), 0)
    assert tmp_events == ["c_quit:0"]
  assert tmp_window is not None and tmp_cmd is not None


def test_deferred_startup_with_live_gl_widget_waits_for_exec_deferred(
    gui_env, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
):
  """When a GL widget exists, startup waits for _on_deferred_complete().

  Args:
    gui_env: GUI integration test fixture.
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  _, tmp_window, _, _, tmp_cmd = gui_env
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, app.NEW)
  tmp_window.pymolwidget = object()
  tmp_pdb = tmp_path / "deferred_open.pdb"
  tmp_pdb.write_text(_SAMPLE_PDB, encoding="utf-8")
  monkeypatch.setattr(
      pymol.invocation.options,
      "deferred",
      ["_do__ cmd.splash(1)", str(tmp_pdb)],
  )
  app.register(projects.FEATURE)
  app.start(tmp_window)
  app.ready(tmp_window)
  tmp_controller = getattr(tmp_window, projects._CONTROLLER_ATTRIBUTE)
  assert tmp_controller.library is None

  projects._on_deferred_complete()
  app.tick(tmp_window, [])
  assert tmp_controller.library is not None
  assert (
      tmp_controller.library.current_assets_dir / "deferred_open.pdb"
  ).is_file()
  assert "deferred_open" in tmp_cmd.get_names("all")


def test_launch_with_pse_creates_single_imported_chat_without_stray_new_chat(
    gui_env, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
):
  """Launching PyMOL+ with a .pse file creates one imported chat in Unsorted.

  Args:
    gui_env: GUI integration test fixture.
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  _, tmp_window, _, _, tmp_cmd = gui_env
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, app.NEW)
  tmp_launch_pse = tmp_path / "StartupStudy.pse"
  tmp_cmd.pseudoatom("startup_atom")
  tmp_cmd.save(str(tmp_launch_pse), format="pse", quiet=1)
  tmp_cmd.reinitialize()

  monkeypatch.setattr(
      pymol.invocation.options,
      "deferred",
      ["_do__ cmd.splash(1)", str(tmp_launch_pse)],
  )
  app.register(projects.FEATURE)
  app.start(tmp_window)
  app.ready(tmp_window)

  tmp_controller = getattr(tmp_window, projects._CONTROLLER_ATTRIBUTE)
  tmp_unsorted = tmp_controller.library.ensure_unsorted()
  assert len(tmp_unsorted.chats) == 1
  assert tmp_unsorted.chats[0].title == "StartupStudy"
  assert tmp_controller.library.current_chat is not None
  assert (
      tmp_controller.library.current_chat.chat_id
      == tmp_unsorted.chats[0].chat_id
  )
  assert "startup_atom" in tmp_cmd.get_names("all")


def test_launch_with_missing_pse_falls_back_gracefully(
    gui_env, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
):
  """Launching with a missing .pse path falls back to a normal startup chat.

  Args:
    gui_env: GUI integration test fixture.
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  _, tmp_window, _, _, _ = gui_env
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, app.NEW)
  tmp_missing_pse = tmp_path / "DoesNotExist.pse"
  monkeypatch.setattr(
      pymol.invocation.options,
      "deferred",
      [str(tmp_missing_pse)],
  )
  app.register(projects.FEATURE)
  app.start(tmp_window)
  app.ready(tmp_window)

  tmp_controller = getattr(tmp_window, projects._CONTROLLER_ATTRIBUTE)
  assert tmp_controller.library is not None
  assert tmp_controller.library.current_chat is not None
  tmp_unsorted = tmp_controller.library.ensure_unsorted()
  assert len(tmp_unsorted.chats) == 1
  assert tmp_unsorted.chats[0].title == "New chat"
  assert not tmp_controller.widget.notice_banner.isHidden()


def test_startup_tick_ignores_startup_feedback_and_initial_load_settings(
    gui_env, monkeypatch: pytest.MonkeyPatch
):
  """Deferred startup tick keeps clean startup chat clean across next tick.

  Args:
    gui_env: GUI integration test fixture.
    monkeypatch: Pytest monkeypatch helper.
  """
  _, tmp_window, _, _, _ = gui_env
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, app.NEW)
  tmp_window.pymolwidget = object()
  app.register(projects.FEATURE)
  app.start(tmp_window)
  app.ready(tmp_window)
  tmp_controller = getattr(tmp_window, projects._CONTROLLER_ATTRIBUTE)

  projects.handle_setting_updates(tmp_window, [1])
  projects._on_deferred_complete()
  app.tick(tmp_window, [" Detected 8 CPU cores."])
  assert tmp_controller.library is not None
  assert not tmp_controller.library.is_dirty

  projects.handle_setting_updates(tmp_window, [1])
  app.tick(tmp_window, [])
  assert not tmp_controller.library.is_dirty


def test_handle_load_dialog_reports_asset_copy_oserror(
    gui_env, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
):
  """OSError while copying an imported asset reports an error and returns False.

  Args:
    gui_env: GUI integration test fixture.
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  _, tmp_window, _, _, _ = gui_env
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, app.NEW)
  app.register(projects.FEATURE)
  app.start(tmp_window)
  app.ready(tmp_window)
  tmp_controller = getattr(tmp_window, projects._CONTROLLER_ATTRIBUTE)
  tmp_pdb = tmp_path / "disk_full.pdb"
  tmp_pdb.write_text(_SAMPLE_PDB, encoding="utf-8")

  def _fail_copy(source: pathlib.Path, assets_dir: pathlib.Path):
    """Raises OSError to simulate a full disk during asset copy.

    Args:
      source: Unused source path.
      assets_dir: Unused assets folder.

    Raises:
      OSError: Always.
    """
    del source, assets_dir
    raise OSError("No space left on device")

  monkeypatch.setattr(assets, "copy_asset_into_project", _fail_copy)
  assert tmp_window.load_dialog(str(tmp_pdb)) is False
  assert "No space left on device" in tmp_controller.widget.notice_label.text()


def test_choose_library_location_rolls_back_on_open_failure(
    gui_env, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
):
  """Unwritable target library rolls back QSettings and restores prior root.

  Args:
    gui_env: GUI integration test fixture.
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  _, tmp_window, tmp_library_root, tmp_seam, _ = gui_env
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, app.NEW)
  app.register(projects.FEATURE)
  app.start(tmp_window)
  app.ready(tmp_window)
  tmp_controller = getattr(tmp_window, projects._CONTROLLER_ATTRIBUTE)
  tmp_bad_dir = tmp_path / "blocked_library"
  tmp_original_open = core.ProjectLibrary.open_startup_chat

  def _fail_target_open(self, has_launch_files: bool = False):
    """Fails when opening ``tmp_bad_dir`` while allowing rollback to succeed.

    Args:
      self: ``ProjectLibrary`` instance.
      has_launch_files: Whether launch files were provided.

    Returns:
      Opened ``ChatRecord`` when not targeting ``tmp_bad_dir``.

    Raises:
      OSError: When targeting ``tmp_bad_dir``.
    """
    if self.root == tmp_bad_dir:
      raise OSError("Permission denied")
    return tmp_original_open(self, has_launch_files=has_launch_files)

  monkeypatch.setattr(
      core.ProjectLibrary, "open_startup_chat", _fail_target_open
  )
  assert tmp_controller.choose_library_location(tmp_bad_dir) is False
  assert tmp_seam.stored_library_dir() == tmp_library_root
  assert tmp_controller.library.root == tmp_library_root
  assert tmp_controller.library.current_chat is not None
  assert "Permission denied" in tmp_controller.widget.notice_label.text()
