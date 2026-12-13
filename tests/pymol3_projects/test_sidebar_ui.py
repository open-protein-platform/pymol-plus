# SPDX-License-Identifier: BSD-3-Clause
"""Offscreen Qt tests for the left Projects sidebar and controller."""

from __future__ import annotations

import collections
import importlib
import pathlib
import time

import pytest

import pymol.gui
from pymol3 import _theme
from pymol3 import app
from pymol3 import projects
from pymol3 import ui
from pymol3._projects import core
from pymol3._projects import locks
from pymol3._projects import seam
from tests.pymol3_ui import qt_binding

qt = qt_binding.import_qt()
"""The Qt binding PyMOL found."""

sidebar = importlib.import_module("pymol3._projects.sidebar")
"""Sidebar module loaded only after Qt availability is verified."""

_APPLICATION: list[object] = []
"""QApplication kept alive for the session."""


@pytest.fixture
def sidebar_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path, pymol_cmd
):
  """Sets up an isolated main window, library dir, and QSettings store.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
    pymol_cmd: Headless PyMOL ``Cmd`` instance.

  Yields:
    Tuple ``(window, library_root, platform_seam, settings_file)``.
  """
  if qt.QtWidgets.QApplication.instance() is None:
    _APPLICATION.append(qt.QtWidgets.QApplication(["pymol3-projects-tests"]))
  tmp_ini = str(tmp_path / "settings.ini")
  tmp_xdg_data = tmp_path / "xdg_data"
  tmp_xdg_data.mkdir()
  monkeypatch.setenv("XDG_DATA_HOME", str(tmp_xdg_data))
  tmp_library_root = tmp_path / "PyMOL Projects"
  monkeypatch.setattr(app, "_state", app._State())
  monkeypatch.setattr(app, "FEATURE_MODULES", ())
  app.register(projects.FEATURE)
  monkeypatch.setenv(app.ENVIRONMENT_VARIABLE, app.NEW)
  monkeypatch.setattr(
      app,
      "_open_settings",
      lambda: qt.QtCore.QSettings(
          tmp_ini, qt.QtCore.QSettings.Format.IniFormat
      ),
  )
  monkeypatch.setattr(
      seam,
      "_open_qsettings",
      lambda: qt.QtCore.QSettings(
          tmp_ini, qt.QtCore.QSettings.Format.IniFormat
      ),
  )

  tmp_seam = seam.PlatformSeam(
      use_qt=True,
      settings_opener=lambda: qt.QtCore.QSettings(
          tmp_ini, qt.QtCore.QSettings.Format.IniFormat
      ),
  )
  tmp_seam.store_library_dir(tmp_library_root)
  tmp_trash_seam = seam.PlatformSeam(use_qt=False)
  monkeypatch.setattr(tmp_seam, "move_to_trash", tmp_trash_seam.move_to_trash)

  tmp_window = qt.QtWidgets.QMainWindow()
  tmp_window.setCentralWidget(qt.QtWidgets.QWidget())
  tmp_menubar = tmp_window.menuBar()
  tmp_window.menudict = {
      "": tmp_menubar,
      "File": tmp_menubar.addMenu("File"),
      "Display": tmp_menubar.addMenu("Display"),
  }
  tmp_window.cmd = pymol_cmd
  tmp_window.initialdir = str(tmp_path)
  tmp_window.setting_callbacks = collections.defaultdict(list)
  tmp_window.resize(960, 640)
  tmp_window.show()
  monkeypatch.setattr(pymol.gui, "get_qtwindow", lambda: tmp_window)

  yield tmp_window, tmp_library_root, tmp_seam, pymol_cmd

  tmp_controller = getattr(tmp_window, projects._CONTROLLER_ATTRIBUTE, None)
  if tmp_controller is not None:
    tmp_controller.shutdown_best_effort()
  tmp_window.close()
  tmp_window.deleteLater()


def test_sidebar_populates_projects_and_greys_locked_chats(sidebar_env):
  """Sidebar shows Unsorted first, highlights active, and greys locked chats.

  Args:
    sidebar_env: Isolated sidebar test fixture.
  """
  tmp_window, tmp_root, tmp_seam, tmp_cmd = sidebar_env
  tmp_external = core.ProjectLibrary(
      root=tmp_root,
      cmd_module=tmp_cmd,
      seam=seam.default_platform_seam(use_qt=False),
      owner_id="other-window",
  )
  tmp_ext_proj = tmp_external.create_project("Kinase")
  tmp_ext_chat = tmp_external.create_chat(
      tmp_ext_proj.project_id, "Locked Pose"
  )

  tmp_controller = sidebar.install(
      tmp_window, seam_override=tmp_seam, defer_startup=False
  )
  tmp_panel = ui.get_dock_panel(projects.PANEL_ID)
  assert tmp_panel is not None
  assert tmp_window.dockWidgetArea(tmp_panel.dock_widget) == (
      qt.QtCore.Qt.DockWidgetArea.LeftDockWidgetArea
  )
  assert tmp_panel.is_visible()

  tmp_widget = tmp_controller.widget
  tmp_locked_item = tmp_widget.find_chat_item(
      tmp_ext_proj.project_id, tmp_ext_chat.chat_id
  )
  assert tmp_locked_item is not None
  assert "open in another window" in tmp_locked_item.text(0).lower()
  assert not (tmp_locked_item.flags() & qt.QtCore.Qt.ItemFlag.ItemIsEnabled)

  tmp_before_chat = tmp_controller.library.current_chat.chat_id
  tmp_controller.switch_to_chat(tmp_ext_proj.project_id, tmp_ext_chat.chat_id)
  assert tmp_controller.library.current_chat.chat_id == tmp_before_chat
  assert not tmp_widget.notice_banner.isHidden()
  tmp_external.close()


def test_sidebar_create_switch_fork_rename_move_delete_and_title(
    sidebar_env,
):
  """Sidebar actions update library, window title, and Unsorted protections.

  Args:
    sidebar_env: Isolated sidebar test fixture.
  """
  tmp_window, _, tmp_seam, _ = sidebar_env
  tmp_controller = sidebar.install(
      tmp_window, seam_override=tmp_seam, defer_startup=False
  )
  tmp_widget = tmp_controller.widget
  tmp_unsorted = tmp_controller.library.ensure_unsorted()

  tmp_proj = tmp_controller.create_project("Binding Study")
  tmp_chat = tmp_controller.create_chat(tmp_proj.project_id, "Holo")
  assert tmp_window.windowTitle() == "PyMOL-Open-Source — Binding Study / Holo"

  tmp_fork = tmp_controller.fork_chat(tmp_proj.project_id, tmp_chat.chat_id)
  assert tmp_fork.title == "Holo (fork)"
  assert (
      tmp_window.windowTitle()
      == "PyMOL-Open-Source — Binding Study / Holo (fork)"
  )

  tmp_renamed = tmp_controller.rename_chat(
      tmp_proj.project_id, tmp_fork.chat_id, "Apo Variant"
  )
  assert tmp_renamed.title == "Apo Variant"
  assert (
      tmp_window.windowTitle()
      == "PyMOL-Open-Source — Binding Study / Apo Variant"
  )

  tmp_moved = tmp_controller.move_chat(
      tmp_proj.project_id, tmp_renamed.chat_id, tmp_unsorted.project_id
  )
  assert (
      tmp_window.windowTitle()
      == "PyMOL-Open-Source — Unsorted / Apo Variant"
  )

  tmp_proj_menu = tmp_widget.build_project_context_menu(tmp_unsorted.project_id)
  tmp_actions = {tmp_act.text(): tmp_act for tmp_act in tmp_proj_menu.actions()}
  assert not tmp_actions["Rename"].isEnabled()
  assert not tmp_actions["Delete"].isEnabled()

  tmp_chat_menu = tmp_widget.build_chat_context_menu(
      tmp_unsorted.project_id, tmp_moved.chat_id
  )
  tmp_chat_actions = [tmp_act.text() for tmp_act in tmp_chat_menu.actions()]
  for tmp_label in ("Fork", "Rename", "Move to…", "Export session…", "Delete"):
    assert tmp_label in tmp_chat_actions

  tmp_controller.delete_chat(tmp_unsorted.project_id, tmp_moved.chat_id)
  assert tmp_controller.library.current_chat is not None
  assert tmp_controller.library.current_chat.chat_id != tmp_moved.chat_id


def test_failed_save_on_switch_shows_notice_and_keeps_active_chat(
    sidebar_env, monkeypatch: pytest.MonkeyPatch
):
  """Failed save shows error banner and refuses to switch chats.

  Args:
    sidebar_env: Isolated sidebar test fixture.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_window, _, tmp_seam, tmp_cmd = sidebar_env
  tmp_controller = sidebar.install(
      tmp_window, seam_override=tmp_seam, defer_startup=False
  )
  tmp_proj = tmp_controller.library.current_project
  tmp_first = tmp_controller.library.current_chat
  tmp_second = tmp_controller.create_chat(tmp_proj.project_id, "Second")
  tmp_controller.switch_to_chat(tmp_proj.project_id, tmp_first.chat_id)

  def _fail_save(filename: str, format: str = "", quiet: int = 1):
    """Simulates a write failure when saving the active session.

    Args:
      filename: Destination path.
      format: File format.
      quiet: Quiet flag.

    Raises:
      OSError: Always.
    """
    raise OSError("read-only volume")

  monkeypatch.setattr(tmp_cmd, "save", _fail_save)
  tmp_controller.switch_to_chat(tmp_proj.project_id, tmp_second.chat_id)
  assert tmp_controller.library.current_chat.chat_id == tmp_first.chat_id
  assert not tmp_controller.widget.notice_banner.isHidden()
  monkeypatch.undo()


def test_theme_stylesheets_and_dialogs(sidebar_env):
  """Both dark and light stylesheets build cleanly; PSE dialog has 2 choices.

  Args:
    sidebar_env: Isolated sidebar test fixture.
  """
  tmp_window, _, _, _ = sidebar_env
  tmp_dark = _theme.build_projects_sidebar_stylesheet(_theme.DARK_PALETTE)
  tmp_light = _theme.build_projects_sidebar_stylesheet(_theme.LIGHT_PALETTE)
  assert "#pymol3_panel_projects" in tmp_dark
  assert "#pymol3_panel_projects" in tmp_light
  assert _theme.DARK_PALETTE.accent in tmp_dark

  tmp_dialog = sidebar.PseOpenModeDialog(tmp_window, "example.pse")
  tmp_button_texts = [
      tmp_button.text()
      for tmp_button in tmp_dialog.buttons_by_role().values()
  ]
  assert "Open as new chat" in tmp_button_texts
  assert "Merge into this chat" in tmp_button_texts
  assert tmp_dialog.default_button_text() == "Open as new chat"
  tmp_dialog.close()


def test_report_error_reveals_hidden_sidebar_and_shows_nonblocking_dialog(
    sidebar_env, monkeypatch: pytest.MonkeyPatch
):
  """Failed save on close reveals a hidden sidebar and shows a dialog.

  Args:
    sidebar_env: Isolated sidebar test fixture.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_window, _, tmp_seam, _ = sidebar_env
  tmp_controller = sidebar.install(
      tmp_window, seam_override=tmp_seam, defer_startup=False
  )
  tmp_controller.dock_panel.hide()
  assert not tmp_controller.dock_panel.is_visible()
  monkeypatch.setattr(
      tmp_controller.library,
      "close",
      lambda: (_ for _ in ()).throw(core.SaveFailedError("disk full")),
  )
  assert tmp_controller.handle_window_close() is False
  assert tmp_controller.dock_panel.is_visible()
  assert not tmp_controller.widget.notice_banner.isHidden()
  tmp_boxes = tmp_window.findChildren(qt.QtWidgets.QMessageBox)
  assert len(tmp_boxes) >= 1
  for tmp_box in tmp_boxes:
    tmp_box.close()


def test_periodic_lock_refresh_skips_unchanged_tree_rebuilds(
    sidebar_env, monkeypatch: pytest.MonkeyPatch
):
  """5-second lock refresh skips tree rebuilds unless state changed.

  Args:
    sidebar_env: Isolated sidebar test fixture.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_window, tmp_root, tmp_seam, tmp_cmd = sidebar_env
  tmp_now = [1000.0]
  monkeypatch.setattr(time, "time", lambda: tmp_now[0])
  tmp_controller = sidebar.install(
      tmp_window, seam_override=tmp_seam, defer_startup=False
  )
  tmp_proj = tmp_controller.library.current_project
  tmp_other = tmp_controller.library.create_chat(tmp_proj.project_id, "Other")
  tmp_first = tmp_proj.chats[0]
  tmp_controller.switch_to_chat(tmp_proj.project_id, tmp_first.chat_id)

  tmp_populate_calls = [0]
  tmp_original_populate = tmp_controller.widget.populate

  def _counting_populate(*args) -> None:
    """Counts populate invocations before forwarding.

    Args:
      *args: Arguments forwarded to ``ProjectsSidebarWidget.populate``.
    """
    tmp_populate_calls[0] += 1
    tmp_original_populate(*args)

  monkeypatch.setattr(tmp_controller.widget, "populate", _counting_populate)
  tmp_now[0] += sidebar.LOCK_REFRESH_INTERVAL_SECONDS + 1.0
  tmp_controller.on_tick([])
  assert tmp_populate_calls[0] == 0

  locks.acquire_lock(
      tmp_root / tmp_proj.folder,
      tmp_other.chat_id,
      "external-win",
      now=tmp_now[0],
  )
  tmp_now[0] += sidebar.LOCK_REFRESH_INTERVAL_SECONDS + 1.0
  tmp_controller.on_tick([])
  assert tmp_populate_calls[0] == 1
  assert tmp_cmd is not None


def test_rename_dialogs_prefill_current_project_and_chat_titles(
    sidebar_env, monkeypatch: pytest.MonkeyPatch
):
  """Project and chat rename prompts pre-fill their current titles.

  Args:
    sidebar_env: Isolated sidebar test fixture.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_window, _, tmp_seam, _ = sidebar_env
  tmp_controller = sidebar.install(
      tmp_window, seam_override=tmp_seam, defer_startup=False
  )
  tmp_project = tmp_controller.create_project("Kinase")
  tmp_chat = tmp_controller.create_chat(tmp_project.project_id, "Docking")

  tmp_prompts: list[tuple[str, str, str]] = []
  tmp_next_reply: list[str] = ["Renamed"]

  def _fake_get_text(
      parent,
      title: str,
      label: str,
      echo: object = None,
      text: str = "",
  ) -> tuple[str, bool]:
    """Records dialog prompts and simulates returning the configured text.

    Args:
      parent: Parent widget.
      title: Dialog title.
      label: Input field label.
      echo: Echo mode argument.
      text: Pre-filled input text.

    Returns:
      Tuple ``(reply, True)``.
    """
    del parent
    del echo
    tmp_prompts.append((title, label, text))
    tmp_reply = tmp_next_reply[0] if tmp_next_reply[0] else text
    return (tmp_reply, True)

  monkeypatch.setattr(qt.QtWidgets.QInputDialog, "getText", _fake_get_text)
  tmp_controller.widget._prompt_rename_project(tmp_project.project_id)
  assert tmp_prompts[-1][2] == "Kinase"

  tmp_controller.widget._prompt_rename_chat(
      tmp_project.project_id, tmp_chat.chat_id
  )
  assert tmp_prompts[-1][2] == "Docking"

  tmp_rename_calls: list[tuple[str, ...]] = []
  monkeypatch.setattr(
      tmp_controller,
      "rename_project",
      lambda *args: tmp_rename_calls.append(tuple(args)),
  )
  monkeypatch.setattr(
      tmp_controller,
      "rename_chat",
      lambda *args: tmp_rename_calls.append(tuple(args)),
  )
  tmp_next_reply[0] = ""
  tmp_controller.widget._prompt_rename_project(tmp_project.project_id)
  tmp_controller.widget._prompt_rename_chat(
      tmp_project.project_id, tmp_chat.chat_id
  )
  assert tmp_rename_calls == []
