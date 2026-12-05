# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Offscreen Qt tests for PluginManagerView, Controller, and dialogs."""

from __future__ import annotations

import hashlib
import io
import json
import os
import pathlib
import urllib.error
import zipfile

import pymol.cmd
from pymol3 import _icons
from pymol3 import _theme
from pymol3._plugins import catalog
from pymol3._plugins import manager
from pymol3._plugins import service
from pymol3._plugins import tracker
from pymol3._plugins import view
from tests.pymol3_ui import qt_binding

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

qt = qt_binding.import_qt()
"""Active Qt binding."""

_APPLICATION: list[object] = []
"""Session-lifetime QApplication instance."""


def _ensure_qt() -> None:
  """Ensures an offscreen QApplication exists for widget tests."""
  if qt.QtWidgets.QApplication.instance() is None:
    _APPLICATION.append(qt.QtWidgets.QApplication(["pymol3-dialog-tests"]))


def _make_settings_factory(settings_path: pathlib.Path):
  """Returns an isolated QSettings factory backed by settings_path.

  Args:
    settings_path: INI file path.

  Returns:
    Zero-arg callable returning QtCore.QSettings.
  """

  def _open():
    """Opens the test INI QSettings store.

    Returns:
      Configured QtCore.QSettings instance.
    """
    return qt.QtCore.QSettings(
        str(settings_path), qt.QtCore.QSettings.Format.IniFormat
    )

  return _open


def _write_zip(path: pathlib.Path, entries: dict[str, bytes]) -> pathlib.Path:
  """Writes a ZIP archive at path.

  Args:
    path: Output .zip path.
    entries: Mapping from member path to bytes.

  Returns:
    path.
  """
  tmp_buffer = io.BytesIO()
  with zipfile.ZipFile(tmp_buffer, "w") as tmp_zf:
    for tmp_name, tmp_bytes in entries.items():
      tmp_zf.writestr(tmp_name, tmp_bytes)
  path.write_bytes(tmp_buffer.getvalue())
  return path


def test_plugin_manager_view_tabs_rows_filter_and_themes(
    tmp_path: pathlib.Path,
) -> None:
  """Renders Installed/Catalog/Settings tabs, filter, and both themes.

  Args:
    tmp_path: Pytest temporary directory.
  """
  _ensure_qt()
  tmp_view = view.PluginManagerView()
  try:
    assert tmp_view.objectName() == "pymol3_plugin_manager"
    assert tmp_view.tabs.count() == 3
    assert tmp_view.tabs.documentMode() is True
    assert tmp_view.tabs.tabText(0) == "Installed"
    assert tmp_view.tabs.tabText(1) == "Catalog"
    assert tmp_view.tabs.tabText(2) == "Settings"

    assert tmp_view.drop_zone.maximumHeight() <= 52
    assert tmp_view.install_files_button.parent() is not tmp_view.drop_zone
    assert tmp_view.install_urls_button.isEnabled() is False
    tmp_view.url_input.setPlainText("https://example.com/demo.py")
    assert tmp_view.install_urls_button.isEnabled() is True
    tmp_view.url_input.clear()
    assert tmp_view.install_urls_button.isEnabled() is False

    assert tmp_view.location_edit.isReadOnly() is True
    assert tmp_view.location_edit.height() == view.CONTROL_HEIGHT
    assert tmp_view.filter_edit.height() == view.CONTROL_HEIGHT
    assert tmp_view.location_button.toolTip() == "Change location"
    assert tmp_view.location_button.accessibleName() == "Change location"

    tmp_icon_buttons = [
        tmp_view.dismiss_notice_button,
        tmp_view.install_files_button,
        tmp_view.export_list_button,
        tmp_view.import_list_button,
        tmp_view.install_urls_button,
        tmp_view.batch_update_button,
        tmp_view.batch_uninstall_button,
        tmp_view.catalog_refresh_button,
        tmp_view.catalog_update_all_button,
        tmp_view.catalog_install_button,
        tmp_view.location_button,
        tmp_view.reset_location_button,
        tmp_view.path_add_button,
        tmp_view.path_up_button,
        tmp_view.path_down_button,
        tmp_view.path_remove_button,
        tmp_view.reset_catalog_url_button,
    ]
    for tmp_button in tmp_icon_buttons:
      assert isinstance(tmp_button, qt.QtWidgets.QToolButton)
      assert tmp_button.text() == ""
      assert not tmp_button.icon().isNull()
      assert tmp_button.toolTip()
      assert tmp_button.accessibleName() == tmp_button.toolTip()
      assert "..." not in tmp_button.toolTip()
      assert "\u2026" not in tmp_button.toolTip()
      assert tmp_button.width() == view.CONTROL_HEIGHT
      assert tmp_button.height() == view.CONTROL_HEIGHT

    assert tmp_view.batch_autoload_chip.objectName() == "batch_autoload_chip"
    assert tmp_view.batch_autoload_chip.height() == view.CONTROL_HEIGHT
    assert isinstance(tmp_view.batch_autoload_switch, view.ToggleSwitch)
    assert tmp_view.batch_autoload_switch.text() == "Load at start"
    assert tmp_view.batch_autoload_switch.isEnabled() is False
    assert tmp_view.batch_autoload_switch.isChecked() is False
    assert tmp_view.batch_autoload_switch.is_mixed() is False
    assert isinstance(tmp_view.load_new_checkbox, view.ToggleSwitch)
    assert tmp_view.load_new_checkbox.toolTip() == (
        "Automatically enable Load at start when installing new plugins"
    )
    assert isinstance(tmp_view.network_access_checkbox, view.ToggleSwitch)
    assert (
        tmp_view.network_access_checkbox.text()
        == "Allow online catalog and downloads"
    )
    assert tmp_view.network_access_checkbox.toolTip()
    assert "..." not in tmp_view.network_access_checkbox.toolTip()
    assert "\u2026" not in tmp_view.network_access_checkbox.toolTip()
    assert tmp_view.reset_location_button.isEnabled() is False

    tmp_long_path = str(
        tmp_path
        / ("very_long_folder_segment_" * 5)
        / "custom_plugins_directory"
    )
    tmp_long_error = "Long plugin error: " + ("something failed " * 12)
    tmp_entries = [
        service.PluginStatusEntry(
            name="alpha_tool",
            version="1.0",
            source_kind="catalog",
            source_ref="alpha_tool",
            folder=str(tmp_path / "plugins"),
            is_default_folder=True,
            status="loaded",
            autoload=True,
            loaded=True,
        ),
        service.PluginStatusEntry(
            name="beta_tool",
            version="0.5",
            source_kind="local",
            source_ref=str(tmp_path / "beta.py"),
            folder=tmp_long_path,
            is_default_folder=False,
            status="restart_pending",
            autoload=False,
            loaded=False,
            load_error=tmp_long_error,
            restart_reasons=("Plugin registered key bindings",),
        ),
    ]
    tmp_view.set_installed_entries(tmp_entries)
    assert len(tmp_view.row_widgets) == 2
    tmp_alpha_row = tmp_view.row_widgets["alpha_tool"]
    tmp_beta_row = tmp_view.row_widgets["beta_tool"]
    assert isinstance(tmp_alpha_row.select_checkbox, view.ModernCheckBox)
    assert isinstance(tmp_alpha_row.autoload_checkbox, view.ToggleSwitch)
    assert isinstance(tmp_alpha_row.info_button, qt.QtWidgets.QToolButton)
    assert tmp_alpha_row.info_button.text() == ""
    assert tmp_alpha_row.info_button.toolTip() == "Plugin info"
    assert tmp_alpha_row.info_button.property("variant") == "info"
    assert not tmp_alpha_row.info_button.icon().isNull()
    assert tmp_beta_row.status_label.text() == "Removed, restart to finish"
    assert tmp_beta_row.details_label is not None
    assert tmp_beta_row.details_label.wordWrap() is True
    assert tmp_long_path in tmp_beta_row.details_label.text()
    assert tmp_long_error in tmp_beta_row.details_label.text()

    tmp_view.set_settings(
        tmp_long_path,
        [tmp_long_path, str(tmp_path / "extra_plugins")],
        "https://example.com/cat.json",
        True,
        network_access_allowed=True,
        has_custom_install_dir=True,
    )
    assert tmp_view.reset_location_button.isEnabled() is True
    assert tmp_view.network_access_checkbox.isChecked() is True
    tmp_reset_calls = [0]
    tmp_net_calls: list[bool] = []
    tmp_view.reset_location_requested.connect(
        lambda: tmp_reset_calls.__setitem__(0, tmp_reset_calls[0] + 1)
    )
    tmp_view.network_access_changed.connect(tmp_net_calls.append)
    tmp_view.reset_location_button.click()
    tmp_view.network_access_checkbox.click()
    assert tmp_reset_calls[0] == 1
    assert tmp_net_calls == [False]
    assert tmp_view.location_edit.toolTip() == tmp_long_path
    assert (
        tmp_view.startup_paths_list.objectName() == "startup_paths_list"
    )
    assert (
        tmp_view.startup_paths_list.horizontalScrollBarPolicy()
        == qt.QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    assert tmp_view.startup_paths_list.item(0).toolTip() == tmp_long_path
    assert not tmp_view.startup_paths_list.item(0).icon().isNull()
    assert tmp_view.path_up_button.isEnabled() is False
    assert tmp_view.path_down_button.isEnabled() is False
    assert tmp_view.path_remove_button.isEnabled() is False
    tmp_view.startup_paths_list.setCurrentRow(0)
    assert tmp_view.path_up_button.isEnabled() is False
    assert tmp_view.path_down_button.isEnabled() is True
    assert tmp_view.path_remove_button.isEnabled() is True
    tmp_view.startup_paths_list.setCurrentRow(1)
    assert tmp_view.path_up_button.isEnabled() is True
    assert tmp_view.path_down_button.isEnabled() is False
    assert tmp_view.path_remove_button.isEnabled() is True

    tmp_view.filter_edit.setText("alpha")
    assert tmp_view.row_widgets["alpha_tool"].isHidden() is False
    assert tmp_view.row_widgets["beta_tool"].isHidden() is True
    tmp_view.filter_edit.clear()

    tmp_view.apply_theme(_theme.DARK)
    assert _theme.DARK_PALETTE.surface_panel in tmp_view.styleSheet()
    tmp_view.grab()
    tmp_view.apply_theme(_theme.LIGHT)
    assert _theme.LIGHT_PALETTE.surface_panel in tmp_view.styleSheet()
    tmp_view.grab()
  finally:
    tmp_view.close()
    tmp_view.deleteLater()


def test_modern_checkbox_and_toggle_switch_states() -> None:
  """ModernCheckBox and ToggleSwitch toggle and paint cleanly in both themes."""
  _ensure_qt()
  tmp_box = view.ModernCheckBox("Select")
  tmp_switch = view.ToggleSwitch("Load at start")
  try:
    for tmp_scheme in (_theme.DARK, _theme.LIGHT):
      tmp_palette = _theme.palette_for(tmp_scheme)
      tmp_box.apply_palette(tmp_palette)
      tmp_switch.apply_palette(tmp_palette)
      tmp_box.setChecked(False)
      tmp_switch.setChecked(False)
      tmp_box.grab()
      tmp_switch.grab()
      tmp_box.click()
      tmp_switch.click()
      assert tmp_box.isChecked() is True
      assert tmp_switch.isChecked() is True
      tmp_box.grab()
      tmp_switch.grab()
  finally:
    tmp_box.close()
    tmp_box.deleteLater()
    tmp_switch.close()
    tmp_switch.deleteLater()


def test_batch_confirm_dialog_shows_location_button_warnings_and_progress(
    tmp_path: pathlib.Path,
) -> None:
  """Verifies confirmation sheet location button, warnings, and progress.

  Args:
    tmp_path: Pytest temporary directory.
  """
  _ensure_qt()
  tmp_stage = tmp_path / "stage"
  tmp_stage.mkdir()
  tmp_plan = service.InstallPlan(
      install_dir=tmp_path / "plugins",
      items=(
          service.PlannedPlugin(
              source="demo.py",
              name="demo",
              resolved=None,
              version="1.2",
              installed_version="1.0",
              requirements=("scipy>=1.12",),
              warnings=("Already installed (1.0)",),
              error=None,
          ),
      ),
      staging_dir=tmp_stage,
      shared_folder_note=service.SHARED_FOLDER_PIP_NOTE,
  )
  tmp_dialog = view.BatchConfirmDialog(tmp_plan)
  try:
    assert tmp_dialog.objectName() == "pymol3_plugin_batch_dialog"
    assert tmp_dialog.location_edit.isReadOnly() is True
    assert tmp_dialog.location_edit.height() == view.CONTROL_HEIGHT
    assert tmp_dialog.location_button.toolTip() == "Change location"
    assert tmp_dialog.location_button.accessibleName() == "Change location"
    assert isinstance(tmp_dialog.install_button, qt.QtWidgets.QPushButton)
    assert tmp_dialog.install_button.text() == "Install"
    assert tmp_dialog.install_button.toolTip() == "Install"
    assert tmp_dialog.install_button.property("variant") == "primary"
    assert tmp_dialog.install_button.icon().isNull() is True
    assert tmp_dialog.shared_note_label.isHidden() is False
    assert tmp_dialog.progress_bar.objectName() == "batch_install_progress"
    assert tmp_dialog.progress_bar.isTextVisible() is False
    assert tmp_dialog.progress_bar.height() == 8

    tmp_dialog.switch_to_progress(1)
    tmp_dialog.set_progress_status("Installing dependencies for demo...")
    assert "dependencies for demo" in tmp_dialog.summary_label.text()
    tmp_dialog.append_progress(
        service.InstallItemResult(
            source="demo.py", name="demo", ok=True, message="Installed"
        )
    )
    tmp_dialog.finish_progress(
        service.BatchInstallResult(
            results=(
                service.InstallItemResult(
                    source="demo.py", name="demo", ok=True, message="Installed"
                ),
            )
        )
    )
    assert "1 installed" in tmp_dialog.summary_label.text().lower()
  finally:
    tmp_dialog.close()
    tmp_dialog.deleteLater()


def test_controller_drop_batch_install_location_change_and_uninstall(
    isolated_plugin_gui: dict[str, object], tmp_path: pathlib.Path
) -> None:
  """Drops four sources, changes location in sheet, installs, and uninstalls.

  Args:
    isolated_plugin_gui: Isolated Qt + PyMOL plugin fixture.
    tmp_path: Pytest temporary directory.
  """
  tmp_svc = isolated_plugin_gui["service"]
  tmp_window = isolated_plugin_gui["window"]
  tmp_settings_path = isolated_plugin_gui["settings_path"]
  assert isinstance(tmp_svc, service.PluginService)
  assert isinstance(tmp_settings_path, pathlib.Path)

  tmp_custom_dir = tmp_path / "chosen_plugins"
  tmp_custom_dir.mkdir()

  tmp_f1 = tmp_path / "drop_one.py"
  tmp_f1.write_text(
      "# Version: 1.0\n"
      "from pymol import cmd\n"
      "from pymol import plugins\n"
      "def __init_plugin__(app=None):\n"
      "  plugins.addmenuitemqt('Drop One', lambda: None)\n"
      "  cmd.extend('drop_one_cmd', lambda: 'one')\n",
      encoding="utf-8",
  )
  tmp_f2 = tmp_path / "drop_two.py"
  tmp_f2.write_text(
      "# Version: 1.1\n"
      "from pymol import cmd\n"
      "def __init_plugin__(app=None):\n"
      "  cmd.extend('drop_two_cmd', lambda: 'two')\n",
      encoding="utf-8",
  )
  tmp_z3 = _write_zip(
      tmp_path / "drop_three.zip",
      {
          "drop_three/__init__.py": (
              b"# Version: 2.0\n"
              b"from pymol import cmd\n"
              b"def __init_plugin__(app=None):\n"
              b"  cmd.set_key('F3', lambda: None)\n"
          )
      },
  )
  tmp_d4 = tmp_path / "drop_four"
  tmp_d4.mkdir()
  (tmp_d4 / "__init__.py").write_text("# Version: 3.0\n", encoding="utf-8")

  tmp_allow_uninstall = [False]
  tmp_confirm_calls: list[list[str]] = []

  def _confirm_uninstall(
      _parent: qt.QtWidgets.QWidget, names: list[str]
  ) -> bool:
    """Records uninstall confirmation calls and returns the flag.

    Args:
      _parent: Parent dialog (unused).
      names: Plugin names proposed for removal.

    Returns:
      True when tmp_allow_uninstall allows removal.
    """
    tmp_confirm_calls.append(list(names))
    return tmp_allow_uninstall[0]

  tmp_controller = manager.PluginManagerViewController(
      plugin_service=tmp_svc,
      parent=tmp_window,
      settings_factory=_make_settings_factory(tmp_settings_path),
      directory_picker=lambda _parent, _title, _init: str(tmp_custom_dir),
      uninstall_confirm=_confirm_uninstall,
      use_worker_thread=False,
  )
  try:
    tmp_controller.show()
    tmp_mime = qt.QtCore.QMimeData()
    tmp_mime.setUrls(
        [
            qt.QtCore.QUrl.fromLocalFile(str(tmp_path_item))
            for tmp_path_item in (tmp_f1, tmp_f2, tmp_z3, tmp_d4)
        ]
    )
    tmp_drop = qt.QtGui.QDropEvent(
        qt.QtCore.QPointF(10, 10),
        qt.QtCore.Qt.DropAction.CopyAction,
        tmp_mime,
        qt.QtCore.Qt.MouseButton.LeftButton,
        qt.QtCore.Qt.KeyboardModifier.NoModifier,
    )
    tmp_controller.view.drop_zone.dropEvent(tmp_drop)
    assert tmp_drop.isAccepted() is True

    tmp_confirm = tmp_controller.active_confirm_dialog
    assert tmp_confirm is not None
    assert tmp_confirm.location_button.toolTip() == "Change location"
    assert tmp_confirm.location_button.accessibleName() == "Change location"

    tmp_confirm.location_button.click()
    assert tmp_confirm.location_edit.text() == str(tmp_custom_dir)

    tmp_confirm.install_button.click()
    assert "4 installed" in tmp_confirm.summary_label.text().lower()
    tmp_confirm.progress_cancel_button.click()

    assert (tmp_custom_dir / "drop_one.py").is_file()
    assert (tmp_custom_dir / "drop_three" / "__init__.py").is_file()
    assert "drop_one_cmd" in pymol.cmd.keyword
    assert "drop_two_cmd" in pymol.cmd.keyword
    assert tmp_controller.view.location_edit.text() == str(tmp_custom_dir)

    tmp_controller.view.row_widgets["drop_one"].info_button.click()
    tmp_info_dialog = tmp_controller.active_info_dialog
    assert tmp_info_dialog is not None
    assert tmp_info_dialog.objectName() == "pymol3_plugin_info_dialog"
    assert tmp_info_dialog.meta_card.objectName() == "plugin_info_meta_card"
    tmp_value_labels = tmp_info_dialog.meta_card.findChildren(
        qt.QtWidgets.QLabel
    )
    assert any(
        tmp_label.wordWrap()
        and str(tmp_custom_dir / "drop_one.py") in tmp_label.text()
        for tmp_label in tmp_value_labels
    )
    for tmp_scheme in (_theme.DARK, _theme.LIGHT):
      tmp_info_dialog.setStyleSheet(
          _theme.build_plugin_manager_stylesheet(_theme.palette_for(tmp_scheme))
      )
      tmp_info_dialog.grab()
    tmp_info_dialog.accept()

    tmp_controller.view.set_selected_plugins(
        ["drop_one", "drop_two", "drop_three"]
    )
    tmp_controller.view.batch_uninstall_button.click()

    assert len(tmp_confirm_calls) == 1
    assert sorted(tmp_confirm_calls[0]) == [
        "drop_one",
        "drop_three",
        "drop_two",
    ]
    assert "drop_one" in tmp_controller.view.row_widgets
    assert "drop_two" in tmp_controller.view.row_widgets
    assert "drop_three" in tmp_controller.view.row_widgets
    assert (tmp_custom_dir / "drop_one.py").is_file()

    tmp_allow_uninstall[0] = True
    tmp_controller.view.batch_uninstall_button.click()

    assert len(tmp_confirm_calls) == 2
    assert "drop_one" not in tmp_controller.view.row_widgets
    assert "drop_two" not in tmp_controller.view.row_widgets
    assert "drop_one_cmd" not in pymol.cmd.keyword
    assert "drop_two_cmd" not in pymol.cmd.keyword
    assert "drop_three" in tmp_controller.view.row_widgets
    assert (
        tmp_controller.view.row_widgets["drop_three"].status_label.text()
        == "Removed, restart to finish"
    )
  finally:
    tmp_controller.cleanup()
    tmp_controller.view.close()
    tmp_controller.view.deleteLater()


def test_controller_export_import_network_prompt_and_settings_location(
    isolated_plugin_gui: dict[str, object], tmp_path: pathlib.Path
) -> None:
  """Tests Settings location picker, one-time network prompt, and export/import.

  Args:
    isolated_plugin_gui: Isolated Qt + PyMOL plugin fixture.
    tmp_path: Pytest temporary directory.
  """

  class _FakeResp:
    """Minimal HTTP response context manager."""

    def __init__(self, body: bytes, url: str) -> None:
      """Initializes mock HTTP response.

      Args:
        body: Response payload bytes.
        url: Request URL.
      """
      self._body = body
      """Response bytes."""
      self.url = url
      """Effective response URL."""

    def read(self) -> bytes:
      """Returns response bytes.

      Returns:
        Payload bytes.
      """
      return self._body

    def __enter__(self) -> _FakeResp:
      """Enters context manager.

      Returns:
        Self.
      """
      return self

    def __exit__(self, *_args: object) -> None:
      """Exits context manager.

      Args:
        *_args: Unused exception details.
      """

  tmp_svc = isolated_plugin_gui["service"]
  tmp_window = isolated_plugin_gui["window"]
  tmp_settings_path = isolated_plugin_gui["settings_path"]
  assert isinstance(tmp_svc, service.PluginService)
  assert isinstance(tmp_settings_path, pathlib.Path)
  tmp_svc._opener = lambda req, timeout=15.0: _FakeResp(
      b"# Version: 1.0\nREMOTE_OK = True\n",
      getattr(req, "full_url", str(req)),
  )

  tmp_settings_dir = tmp_path / "settings_plugins"
  tmp_settings_dir.mkdir()
  tmp_export_file = tmp_path / "exported_plugins.json"
  tmp_prompt_calls = [0]

  def _allow_network(_parent) -> bool:
    """Records network confirmation invocation and grants access.

    Args:
      _parent: Parent widget (unused).

    Returns:
      True.
    """
    tmp_prompt_calls[0] += 1
    return True

  tmp_controller = manager.PluginManagerViewController(
      plugin_service=tmp_svc,
      parent=tmp_window,
      settings_factory=_make_settings_factory(tmp_settings_path),
      directory_picker=lambda _parent, _title, _init: str(tmp_settings_dir),
      save_file_picker=lambda _parent, _title, _flt: str(tmp_export_file),
      open_file_picker=lambda _parent, _title, _flt: str(tmp_export_file),
      network_prompt=_allow_network,
      uninstall_confirm=lambda _parent, _names: True,
      use_worker_thread=False,
  )
  try:
    tmp_controller.view.location_button.click()
    assert tmp_controller.view.location_edit.text() == str(tmp_settings_dir)

    tmp_controller.view.url_input.setPlainText(
        "https://example.com/net_tool.py"
    )
    tmp_controller.view.install_urls_button.click()
    assert tmp_prompt_calls[0] == 1
    assert tmp_controller.active_confirm_dialog is not None
    tmp_controller.active_confirm_dialog.install_button.click()
    tmp_controller.active_confirm_dialog.progress_cancel_button.click()
    assert (tmp_settings_dir / "net_tool.py").is_file()

    tmp_controller.view.export_list_button.click()
    assert tmp_export_file.is_file()

    tmp_controller.view.set_selected_plugins(["net_tool"])
    tmp_controller.view.batch_uninstall_button.click()
    assert "net_tool" not in tmp_controller.view.row_widgets

    tmp_controller.view.import_list_button.click()
    assert tmp_prompt_calls[0] == 1
    assert tmp_controller.active_confirm_dialog is not None
    tmp_controller.active_confirm_dialog.install_button.click()
    tmp_controller.active_confirm_dialog.progress_cancel_button.click()
    assert "net_tool" in tmp_controller.view.row_widgets
  finally:
    tmp_controller.cleanup()
    tmp_controller.view.close()
    tmp_controller.view.deleteLater()


def test_confirm_remove_dialog_single_multiple_and_themes() -> None:
  """Verifies ConfirmRemoveDialog wording, item cards, buttons, and themes."""
  _ensure_qt()
  tmp_single = view.ConfirmRemoveDialog(["alpha_tool"])
  try:
    assert tmp_single.objectName() == "pymol3_plugin_remove_dialog"
    assert "Remove Plugin" in tmp_single.windowTitle()
    assert "this plugin" in tmp_single.message_label.text().lower()
    tmp_single_labels = tmp_single.list_card.findChildren(qt.QtWidgets.QLabel)
    assert any(
        tmp_label.wordWrap() and "alpha_tool" in tmp_label.text()
        for tmp_label in tmp_single_labels
    )
    assert tmp_single.cancel_button.isDefault() is True
    assert tmp_single.confirm_button.property("variant") == "danger"
    tmp_single.cancel_button.click()
    assert tmp_single.result() == qt.QtWidgets.QDialog.DialogCode.Rejected
  finally:
    tmp_single.close()
    tmp_single.deleteLater()

  tmp_multi = view.ConfirmRemoveDialog(
      ["alpha_tool", "beta_tool", "gamma_tool"]
  )
  try:
    assert "Remove Plugins" in tmp_multi.windowTitle()
    assert "3" in tmp_multi.message_label.text()
    tmp_multi_text = "\n".join(
        tmp_label.text()
        for tmp_label in tmp_multi.list_card.findChildren(qt.QtWidgets.QLabel)
    )
    assert "alpha_tool" in tmp_multi_text
    assert "beta_tool" in tmp_multi_text
    assert "gamma_tool" in tmp_multi_text
    for tmp_scheme in (_theme.DARK, _theme.LIGHT):
      tmp_multi.apply_theme(tmp_scheme)
      tmp_multi.grab()
    tmp_multi.confirm_button.click()
    assert tmp_multi.result() == qt.QtWidgets.QDialog.DialogCode.Accepted
  finally:
    tmp_multi.close()
    tmp_multi.deleteLater()


def test_settings_startup_path_remove_confirmation(
    tmp_path: pathlib.Path,
) -> None:
  """Requires confirmation before removing a startup plugin folder.

  Args:
    tmp_path: Pytest temporary directory.
  """
  _ensure_qt()
  tmp_view = view.PluginManagerView()
  tmp_emitted: list[list[str]] = []
  tmp_first = str(tmp_path / "dir_one")
  tmp_second = str(tmp_path / "dir_two")
  try:
    tmp_view.startup_paths_changed.connect(
        lambda paths: tmp_emitted.append(list(paths))
    )
    tmp_view.set_settings(
        tmp_first,
        [tmp_first, tmp_second],
        "https://example.com/cat.json",
        True,
    )
    tmp_view.startup_paths_list.setCurrentRow(0)

    tmp_view.set_remove_folder_confirm(lambda _parent, _path: False)
    tmp_view.path_remove_button.click()
    assert tmp_view.startup_paths_list.count() == 2
    assert tmp_emitted == []

    tmp_view.set_remove_folder_confirm(lambda _parent, _path: True)
    tmp_view.path_remove_button.click()
    assert tmp_view.startup_paths_list.count() == 1
    assert tmp_emitted == [[tmp_second]]
  finally:
    tmp_view.close()
    tmp_view.deleteLater()


def test_catalog_tab_rows_badges_filter_and_update_buttons(
    tmp_path: pathlib.Path,
) -> None:
  """Verifies CatalogRowWidget badges, filtering, offline banner, and buttons.

  Args:
    tmp_path: Pytest temporary directory.
  """
  _ensure_qt()
  tmp_view = view.PluginManagerView()
  try:
    tmp_entries = [
        catalog.CatalogEntry(
            name="tool_one",
            title="Tool One",
            description="Computes structural pockets.",
            version="2.0.0",
            licence="MIT",
            homepage="https://example.com/tool_one",
            url="https://example.com/tool_one.py",
            sha256="a" * 64,
            requirements=("scipy",),
            tested_with="3.2.0.3+2",
        ),
        catalog.CatalogEntry(
            name="tool_two",
            title="Tool Two",
            description="Older tested color utility.",
            version="1.0.0",
            licence="BSD-2-Clause",
            homepage="https://example.com/tool_two",
            url="https://example.com/tool_two.py",
            sha256="b" * 64,
            requirements=(),
            tested_with="3.0.0",
        ),
    ]
    tmp_installed = [
        service.PluginStatusEntry(
            name="tool_one",
            version="1.0.0",
            source_kind="catalog",
            source_ref="https://example.com/tool_one.py",
            folder=str(tmp_path / "plugins"),
            is_default_folder=True,
            status="loaded",
            autoload=True,
            loaded=True,
            catalog_name="tool_one",
            update_available_version="2.0.0",
        )
    ]
    tmp_view.set_installed_entries(tmp_installed)
    tmp_view.set_catalog_entries(
        tmp_entries,
        installed_entries=tmp_installed,
        is_offline=True,
        running_version="3.2.0.3+2",
    )

    assert tmp_view.catalog_offline_label.isHidden() is False
    assert "tool_one" in tmp_view.catalog_row_widgets
    assert "tool_two" in tmp_view.catalog_row_widgets
    assert tmp_view.catalog_install_button.isEnabled() is False
    assert tmp_view.catalog_update_all_button.isEnabled() is True
    assert tmp_view.batch_update_button.isEnabled() is False

    tmp_row_one = tmp_view.catalog_row_widgets["tool_one"]
    tmp_row_two = tmp_view.catalog_row_widgets["tool_two"]
    assert isinstance(tmp_row_one.select_checkbox, view.ModernCheckBox)
    assert "Update available" in tmp_row_one.status_badge.text()
    assert tmp_row_two.tested_badge is not None
    assert "Not tested" in tmp_row_two.tested_badge.text()
    assert tmp_row_one.description_label.wordWrap() is True

    tmp_view.catalog_search_edit.setText("pockets")
    assert tmp_row_one.isHidden() is False
    assert tmp_row_two.isHidden() is True
    tmp_view.catalog_search_edit.clear()

    tmp_row_two.select_checkbox.setChecked(True)
    assert tmp_view.catalog_install_button.isEnabled() is True
    assert tmp_view.selected_catalog_names() == ["tool_two"]

    tmp_view.set_selected_plugins(["tool_one"])
    assert tmp_view.batch_update_button.isEnabled() is True

    for tmp_scheme in (_theme.DARK, _theme.LIGHT):
      tmp_view.apply_theme(tmp_scheme)
      tmp_view.grab()
  finally:
    tmp_view.close()
    tmp_view.deleteLater()


def test_controller_catalog_install_offline_tamper_and_update_flows(
    isolated_plugin_gui: dict[str, object], tmp_path: pathlib.Path
) -> None:
  """Tests catalog offline fallback, batch install, SHA-256 block, and updates.

  Args:
    isolated_plugin_gui: Isolated Qt + PyMOL plugin fixture.
    tmp_path: Pytest temporary directory.
  """

  class _FakeResp:
    """Minimal context-managed byte response."""

    def __init__(self, body: bytes, url: str) -> None:
      """Initializes mock HTTP response.

      Args:
        body: Response payload bytes.
        url: Request URL.
      """
      self._body = body
      """Response bytes."""
      self.url = url
      """Effective response URL."""

    def read(self) -> bytes:
      """Returns response bytes.

      Returns:
        Payload bytes.
      """
      return self._body

    def __enter__(self) -> _FakeResp:
      """Enters context manager.

      Returns:
        Self.
      """
      return self

    def __exit__(self, *_args: object) -> None:
      """Exits context manager.

      Args:
        *_args: Unused exception context.
      """

  tmp_good1 = (
      b"from pymol import cmd\n"
      b"def __init_plugin__(app=None):\n"
      b"  cmd.extend('cat_one_cmd', lambda: 'v1')\n"
  )
  tmp_good1_v2 = (
      b"from pymol import cmd\n"
      b"def __init_plugin__(app=None):\n"
      b"  cmd.extend('cat_one_cmd', lambda: 'v2')\n"
  )
  tmp_good2 = (
      b"from pymol import cmd\n"
      b"def __init_plugin__(app=None):\n"
      b"  cmd.extend('cat_two_cmd', lambda: 'v1')\n"
  )
  tmp_sha1_v1 = hashlib.sha256(tmp_good1).hexdigest()
  tmp_sha1_v2 = hashlib.sha256(tmp_good1_v2).hexdigest()
  tmp_sha2 = hashlib.sha256(tmp_good2).hexdigest()

  tmp_cat_url = "https://example.com/catalog.json"
  tmp_catalog_state = [1]

  def _build_cat_bytes(version_one: str, sha_one: str) -> bytes:
    """Builds JSON catalog payload bytes for test server responses.

    Args:
      version_one: Version string for cat_one.
      sha_one: SHA-256 digest for cat_one.

    Returns:
      UTF-8 JSON catalog bytes.
    """
    return json.dumps(
        {
            "schema_version": 1,
            "plugins": [
                {
                    "name": "cat_one",
                    "title": "Cat One",
                    "description": "First catalog plugin",
                    "version": version_one,
                    "licence": "MIT",
                    "homepage": "https://example.com/cat_one",
                    "url": "https://example.com/cat_one.py",
                    "sha256": sha_one,
                    "requirements": [],
                    "tested_with": "3.2.0.3+2",
                },
                {
                    "name": "cat_two",
                    "title": "Cat Two",
                    "description": "Second catalog plugin",
                    "version": "1.0.0",
                    "licence": "BSD-2-Clause",
                    "homepage": "https://example.com/cat_two",
                    "url": "https://example.com/cat_two.py",
                    "sha256": tmp_sha2,
                    "requirements": [],
                    "tested_with": "3.2.0.3+2",
                },
                {
                    "name": "bad_hash",
                    "title": "Bad Hash",
                    "description": "Tampered catalog entry",
                    "version": "1.0.0",
                    "licence": "MIT",
                    "homepage": "https://example.com/bad_hash",
                    "url": "https://example.com/bad_hash.py",
                    "sha256": "f" * 64,
                    "requirements": [],
                    "tested_with": "3.2.0.3+2",
                },
            ],
        }
    ).encode("utf-8")

  def _opener(request: object, timeout: float = 15.0) -> _FakeResp:
    """Serves mock catalog and plugin payloads.

    Args:
      request: Request object or URL string.
      timeout: Request timeout (unused).

    Returns:
      _FakeResp payload.
    """
    tmp_req_url = getattr(request, "full_url", str(request))
    if tmp_req_url == tmp_cat_url:
      if tmp_catalog_state[0] == 1:
        return _FakeResp(_build_cat_bytes("1.0.0", tmp_sha1_v1), tmp_req_url)
      return _FakeResp(_build_cat_bytes("2.0.0", tmp_sha1_v2), tmp_req_url)
    if tmp_req_url == "https://example.com/cat_one.py":
      tmp_body = tmp_good1 if tmp_catalog_state[0] == 1 else tmp_good1_v2
      return _FakeResp(tmp_body, tmp_req_url)
    if tmp_req_url == "https://example.com/cat_two.py":
      return _FakeResp(tmp_good2, tmp_req_url)
    if tmp_req_url == "https://example.com/bad_hash.py":
      return _FakeResp(b"print('tampered')\n", tmp_req_url)
    raise urllib.error.URLError(tmp_req_url)

  tmp_reg = isolated_plugin_gui["registry"]
  tmp_trk = isolated_plugin_gui["tracker"]
  tmp_window = isolated_plugin_gui["window"]
  tmp_settings_path = isolated_plugin_gui["settings_path"]
  assert isinstance(tmp_reg, service.registry.PluginRegistry)
  assert isinstance(tmp_trk, tracker.PluginTracker)
  assert isinstance(tmp_settings_path, pathlib.Path)
  tmp_reg.set_catalog_url(tmp_cat_url)

  tmp_bundled = tmp_path / "bundled.json"
  tmp_bundled.write_bytes(_build_cat_bytes("0.9.0", tmp_sha1_v1))
  tmp_cat_client = catalog.CatalogClient(
      cache_path=tmp_path / "cat_cache.json",
      bundled_path=tmp_bundled,
      opener=_opener,
  )
  tmp_svc = service.PluginService(
      plugin_registry=tmp_reg,
      plugin_tracker=tmp_trk,
      opener=_opener,
      catalog_client=tmp_cat_client,
  )

  tmp_prompt_calls = [0]

  def _allow_network(_parent: qt.QtWidgets.QWidget) -> bool:
    """Grants one-time network permission and increments counter.

    Args:
      _parent: Parent dialog (unused).

    Returns:
      True.
    """
    tmp_prompt_calls[0] += 1
    return True

  tmp_controller = manager.PluginManagerViewController(
      plugin_service=tmp_svc,
      parent=tmp_window,
      settings_factory=_make_settings_factory(tmp_settings_path),
      network_prompt=_allow_network,
      uninstall_confirm=lambda _parent, _names: True,
      use_worker_thread=False,
  )
  try:
    assert tmp_controller.view.catalog_offline_label.isHidden() is False
    assert tmp_prompt_calls[0] == 0

    tmp_view = tmp_controller.view
    tmp_refresh_states: list[bool] = []
    tmp_orig_set_refreshing = tmp_view.set_catalog_refreshing

    def _spy_refreshing(
        refreshing: bool,
        message: str = "Refreshing catalog",
        linger_ms: int = 0,
    ) -> None:
      """Records catalog refreshing state transitions for verification.

      Args:
        refreshing: Active refresh boolean.
        message: Status label caption.
        linger_ms: Completed linger delay in milliseconds.
      """
      tmp_refresh_states.append(refreshing)
      tmp_orig_set_refreshing(refreshing, message=message, linger_ms=linger_ms)

    tmp_view.set_catalog_refreshing = _spy_refreshing
    tmp_controller.view.catalog_refresh_button.click()
    assert tmp_refresh_states == [True, False]
    assert tmp_controller.view.catalog_progress_frame.isHidden() is False
    assert tmp_controller.view.catalog_progress_bar.value() == 100
    assert tmp_controller.view.catalog_progress_label.text() == (
        "Catalog refreshed"
    )
    assert tmp_controller.view._catalog_progress_hide_timer.isActive() is True
    assert (
        tmp_controller.view._catalog_progress_hide_timer.interval()
        == view.CATALOG_REFRESH_LINGER_MS
    )
    assert tmp_controller.view.catalog_refresh_button.isEnabled() is True
    tmp_controller.view._hide_catalog_progress()
    assert tmp_controller.view.catalog_progress_frame.isHidden() is True
    assert tmp_prompt_calls[0] == 1
    assert tmp_controller.view.catalog_offline_label.isHidden() is True
    assert "cat_one" in tmp_controller.view.catalog_row_widgets

    tmp_controller.view.set_selected_catalog(["cat_one", "cat_two", "bad_hash"])
    tmp_controller.view.catalog_install_button.click()

    tmp_confirm = tmp_controller.active_confirm_dialog
    assert tmp_confirm is not None
    tmp_confirm.install_button.click()
    tmp_confirm.progress_cancel_button.click()

    assert "cat_one" in tmp_controller.view.row_widgets
    assert "cat_two" in tmp_controller.view.row_widgets
    assert "bad_hash" not in tmp_controller.view.row_widgets
    assert pymol.cmd.keyword["cat_one_cmd"][0]() == "v1"

    tmp_catalog_state[0] = 2
    tmp_controller.view.catalog_refresh_button.click()
    assert tmp_controller.view.catalog_update_all_button.isEnabled() is True
    tmp_cat_one_row = tmp_controller.view.row_widgets["cat_one"]
    assert tmp_cat_one_row.entry.update_available_version == "2.0.0"

    tmp_controller.view.catalog_update_all_button.click()
    tmp_up_dialog = tmp_controller.active_confirm_dialog
    assert tmp_up_dialog is not None
    tmp_up_dialog.install_button.click()
    tmp_up_dialog.progress_cancel_button.click()

    assert pymol.cmd.keyword["cat_one_cmd"][0]() == "v2"
    assert tmp_controller.view.catalog_update_all_button.isEnabled() is False

    tmp_custom_dir = tmp_path / "custom_plugins"
    tmp_custom_dir.mkdir(parents=True, exist_ok=True)
    tmp_controller._store_install_dir(tmp_custom_dir)
    tmp_controller.refresh()
    assert tmp_controller.view.reset_location_button.isEnabled() is True
    tmp_controller.view.reset_location_button.click()
    assert tmp_reg.load().install_dir is None
    assert tmp_controller.view.reset_location_button.isEnabled() is False

    assert tmp_controller.view.network_access_checkbox.isChecked() is True
    tmp_controller.view.network_access_checkbox.click()
    assert tmp_reg.load().network_access_allowed is False
    tmp_settings = _make_settings_factory(tmp_settings_path)()
    assert (
        tmp_settings.value(manager._SETTINGS_NETWORK_KEY, type=bool) is False
    )
    tmp_controller.view.network_access_checkbox.click()
    assert tmp_reg.load().network_access_allowed is True
  finally:
    tmp_controller.cleanup()
    tmp_controller.view.close()
    tmp_controller.view.deleteLater()


def test_list_surfaces_uniform_licences_focus_icons_and_tooltips() -> None:
  """Verifies list containers, badges, focus delegate, icons, and tooltips."""
  _ensure_qt()
  tmp_view = view.PluginManagerView()
  try:
    assert tmp_view.installed_list_frame.objectName() == "plugin_list_surface"
    assert tmp_view.catalog_list_frame.objectName() == "plugin_list_surface"
    assert tmp_view.installed_scroll.parent() is tmp_view.installed_list_frame
    assert tmp_view.catalog_scroll.parent() is tmp_view.catalog_list_frame

    tmp_entries = [
        catalog.CatalogEntry(
            name="mit_plug",
            title="MIT Plugin",
            description="Short MIT plugin.",
            version="1.0.0",
            licence="MIT",
            homepage="https://example.com/mit",
            url="https://example.com/mit.py",
            sha256="a" * 64,
            requirements=(),
            tested_with="3.2.0.3+2",
        ),
        catalog.CatalogEntry(
            name="hpnd_plug",
            title="HPND Plugin",
            description="Short HPND plugin.",
            version="1.0.0",
            licence="HPND",
            homepage="https://example.com/hpnd",
            url="https://example.com/hpnd.py",
            sha256="b" * 64,
            requirements=(),
            tested_with="3.2.0.3+2",
        ),
        catalog.CatalogEntry(
            name="bsd_plug",
            title="BSD Plugin",
            description="Short BSD-2-Clause plugin.",
            version="1.0.0",
            licence="BSD-2-Clause",
            homepage="https://example.com/bsd",
            url="https://example.com/bsd.py",
            sha256="c" * 64,
            requirements=(),
            tested_with="3.2.0.3+2",
        ),
    ]
    tmp_view.set_catalog_entries(tmp_entries, installed_entries=[])
    tmp_badges = [
        tmp_view.catalog_row_widgets[tmp_name].licence_badge
        for tmp_name in ("mit_plug", "hpnd_plug", "bsd_plug")
    ]
    for tmp_badge in tmp_badges:
      assert tmp_badge.property("badge") == "licence"
      assert tmp_badge.alignment() == qt.QtCore.Qt.AlignmentFlag.AlignCenter
      assert (
          tmp_badge.sizePolicy().horizontalPolicy()
          == qt.QtWidgets.QSizePolicy.Policy.Fixed
      )
      assert (
          tmp_badge.sizePolicy().verticalPolicy()
          == qt.QtWidgets.QSizePolicy.Policy.Fixed
      )
    tmp_heights = {tmp_badge.sizeHint().height() for tmp_badge in tmp_badges}
    assert len(tmp_heights) == 1

    tmp_view.set_settings(
        "/tmp/plugins",
        ["/tmp/plugins", "/tmp/extra_plugins"],
        "https://example.com/catalog.json",
        True,
    )
    tmp_delegate = tmp_view.startup_paths_list.itemDelegate()
    assert isinstance(tmp_delegate, view._StartupPathItemDelegate)
    tmp_opt = qt.QtWidgets.QStyleOptionViewItem()
    tmp_opt.state = (
        qt.QtWidgets.QStyle.StateFlag.State_Selected
        | qt.QtWidgets.QStyle.StateFlag.State_HasFocus
    )
    tmp_index = tmp_view.startup_paths_list.model().index(0, 0)
    tmp_delegate.initStyleOption(tmp_opt, tmp_index)
    assert not (tmp_opt.state & qt.QtWidgets.QStyle.StateFlag.State_HasFocus)

    assert tmp_view.batch_autoload_chip.objectName() == "batch_autoload_chip"
    assert tmp_view.batch_autoload_chip.height() == view.CONTROL_HEIGHT
    assert isinstance(tmp_view.batch_autoload_switch, view.ToggleSwitch)
    assert tmp_view.batch_autoload_switch.text() == "Load at start"
    assert tmp_view.batch_autoload_switch.isEnabled() is False
    assert tmp_view.batch_autoload_switch.isChecked() is False
    assert tmp_view.batch_autoload_switch.is_mixed() is False
    assert tmp_view.batch_autoload_switch.toolTip()
    assert tmp_view.batch_autoload_chip.toolTip()
    assert "..." not in tmp_view.batch_autoload_switch.toolTip()
    assert "\u2026" not in tmp_view.batch_autoload_switch.toolTip()
    tmp_autoload_events: list[tuple[list[str], bool]] = []
    tmp_view.batch_autoload_requested.connect(
        lambda names, enabled: tmp_autoload_events.append(
            (list(names), enabled)
        )
    )
    tmp_batch_entries = [
        service.PluginStatusEntry(
            name="plug_on",
            version="1.0",
            source_kind="local",
            source_ref="/tmp/plug_on.py",
            folder="/tmp",
            is_default_folder=True,
            status="loaded",
            autoload=True,
            loaded=True,
        ),
        service.PluginStatusEntry(
            name="plug_off",
            version="1.0",
            source_kind="local",
            source_ref="/tmp/plug_off.py",
            folder="/tmp",
            is_default_folder=True,
            status="off_at_start",
            autoload=False,
            loaded=False,
        ),
    ]
    tmp_view.set_installed_entries(tmp_batch_entries)
    tmp_view.set_selected_plugins(["plug_on"])
    assert tmp_view.batch_autoload_switch.isEnabled() is True
    assert tmp_view.batch_autoload_switch.isChecked() is True
    assert tmp_view.batch_autoload_switch.is_mixed() is False
    assert tmp_view.batch_autoload_switch.toolTip()
    assert "..." not in tmp_view.batch_autoload_switch.toolTip()
    assert "\u2026" not in tmp_view.batch_autoload_switch.toolTip()
    tmp_view.batch_autoload_switch.click()
    assert tmp_autoload_events[-1] == (["plug_on"], False)

    tmp_view.set_selected_plugins(["plug_off"])
    assert tmp_view.batch_autoload_switch.isChecked() is False
    assert tmp_view.batch_autoload_switch.is_mixed() is False
    tmp_view.batch_autoload_switch.click()
    assert tmp_autoload_events[-1] == (["plug_off"], True)

    tmp_view.set_selected_plugins(["plug_on", "plug_off"])
    assert tmp_view.batch_autoload_switch.isChecked() is False
    assert tmp_view.batch_autoload_switch.is_mixed() is True
    tmp_view.batch_autoload_switch.grab()
    tmp_view.batch_autoload_switch.click()
    assert tmp_autoload_events[-1] == (["plug_on", "plug_off"], True)

    assert isinstance(tmp_view.batch_update_button, view._IconToolButton)
    assert tmp_view.batch_update_button._drawer is _icons.draw_update
    assert tmp_view.batch_update_button.iconSize() == qt.QtCore.QSize(18, 18)
    assert isinstance(
        tmp_view.catalog_update_all_button, view._IconToolButton
    )
    assert (
        tmp_view.catalog_update_all_button._drawer is _icons.draw_update_all
    )
    assert tmp_view.catalog_update_all_button.iconSize() == (
        qt.QtCore.QSize(18, 18)
    )

    assert tmp_view.catalog_progress_frame.isHidden() is True
    assert tmp_view.catalog_progress_bar.minimum() == 0
    assert tmp_view.catalog_progress_bar.maximum() == 0
    tmp_view.set_catalog_refreshing(True)
    assert tmp_view.catalog_progress_frame.isHidden() is False
    assert tmp_view.catalog_refresh_button.isEnabled() is False
    tmp_view.set_catalog_refreshing(False, linger_ms=3000)
    assert tmp_view.catalog_progress_frame.isHidden() is False
    assert tmp_view.catalog_progress_bar.maximum() == 100
    assert tmp_view.catalog_progress_bar.value() == 100
    assert tmp_view.catalog_progress_label.text() == "Catalog refreshed"
    assert tmp_view._catalog_progress_hide_timer.isActive() is True
    assert tmp_view._catalog_progress_hide_timer.interval() == 3000
    assert tmp_view.catalog_refresh_button.isEnabled() is True
    tmp_view._hide_catalog_progress()
    assert tmp_view.catalog_progress_frame.isHidden() is True
    assert tmp_view.catalog_progress_bar.maximum() == 0
    tmp_view.set_catalog_refreshing(False)
    assert tmp_view.catalog_progress_frame.isHidden() is True
    assert tmp_view.catalog_refresh_button.isEnabled() is True

    assert isinstance(
        tmp_view.installed_scroll.verticalScrollBar(), view._ModernScrollBar
    )
    assert isinstance(
        tmp_view.catalog_scroll.verticalScrollBar(), view._ModernScrollBar
    )
    assert isinstance(
        tmp_view.startup_paths_list.verticalScrollBar(), view._ModernScrollBar
    )

    tmp_popup = tmp_view._tooltip_popup
    assert isinstance(tmp_popup, view._ModernToolTip)
    assert tmp_popup.testAttribute(
        qt.QtCore.Qt.WidgetAttribute.WA_TranslucentBackground
    )
    assert bool(
        tmp_popup.windowFlags() & qt.QtCore.Qt.WindowType.FramelessWindowHint
    )

    tmp_view.show()
    tmp_help = qt.QtGui.QHelpEvent(
        qt.QtCore.QEvent.Type.ToolTip,
        qt.QtCore.QPoint(5, 5),
        tmp_view.batch_update_button.mapToGlobal(qt.QtCore.QPoint(5, 5)),
    )
    qt.QtWidgets.QApplication.sendEvent(tmp_view.batch_update_button, tmp_help)
    assert tmp_popup.isVisible() is True
    assert tmp_popup.text() == "Update"
    qt.QtWidgets.QApplication.sendEvent(
        tmp_view.batch_update_button,
        qt.QtCore.QEvent(qt.QtCore.QEvent.Type.Leave),
    )
    assert tmp_popup.isVisible() is False

    tmp_view.tabs.setCurrentIndex(2)
    tmp_item_bounds = tmp_view.startup_paths_list.visualItemRect(
        tmp_view.startup_paths_list.item(0)
    )
    tmp_item_help = qt.QtGui.QHelpEvent(
        qt.QtCore.QEvent.Type.ToolTip,
        tmp_item_bounds.center(),
        tmp_view.startup_paths_list.viewport().mapToGlobal(
            tmp_item_bounds.center()
        ),
    )
    qt.QtWidgets.QApplication.sendEvent(
        tmp_view.startup_paths_list.viewport(), tmp_item_help
    )
    assert tmp_popup.isVisible() is True
    assert tmp_popup.text() == "/tmp/plugins"

    tmp_view.apply_theme(_theme.LIGHT)
    tmp_view.grab()
  finally:
    tmp_view.close()
    tmp_view.deleteLater()

  tmp_remove = view.ConfirmRemoveDialog(["demo_plugin"], scheme=_theme.DARK)
  try:
    assert isinstance(tmp_remove._tooltip_popup, view._ModernToolTip)
    assert isinstance(tmp_remove._tooltip_filter, view._ModernToolTipFilter)
  finally:
    tmp_remove.close()
    tmp_remove.deleteLater()


def test_select_all_empty_states_and_open_folder_ux(
    isolated_plugin_gui: dict[str, object], tmp_path: pathlib.Path
) -> None:
  """Verifies select-all, empty/no-match states, and Settings open folder.

  Args:
    isolated_plugin_gui: Isolated Qt + PyMOL plugin fixture.
    tmp_path: Pytest temporary directory.
  """
  _ensure_qt()
  tmp_view = view.PluginManagerView()
  try:
    assert tmp_view.installed_empty_label.isHidden() is False
    assert tmp_view.installed_scroll.isHidden() is True
    assert "browse the Catalog" in tmp_view.installed_empty_label.text()
    assert isinstance(
        tmp_view.installed_select_all_checkbox, view.ModernCheckBox
    )
    assert tmp_view.installed_select_all_checkbox.isEnabled() is False

    tmp_entries = [
        service.PluginStatusEntry(
            name="alpha_tool",
            version="1.0",
            source_kind="local",
            source_ref="/tmp/alpha.py",
            folder="/tmp",
            is_default_folder=True,
            status="loaded",
            autoload=True,
            loaded=True,
        ),
        service.PluginStatusEntry(
            name="beta_viewer",
            version="1.0",
            source_kind="catalog",
            source_ref="beta_viewer",
            folder="/tmp",
            is_default_folder=True,
            status="loaded",
            autoload=True,
            loaded=True,
        ),
        service.PluginStatusEntry(
            name="gamma_pending",
            version="1.0",
            source_kind="local",
            source_ref="/tmp/gamma.py",
            folder="/tmp",
            is_default_folder=True,
            status="restart_pending",
            autoload=False,
            loaded=False,
        ),
    ]
    tmp_view.set_installed_entries(tmp_entries)
    assert tmp_view.installed_empty_label.isHidden() is True
    assert tmp_view.installed_scroll.isHidden() is False
    assert tmp_view.installed_select_all_checkbox.isEnabled() is True
    assert tmp_view.installed_select_all_checkbox.isChecked() is False

    tmp_view.filter_edit.setText("alpha")
    tmp_view.installed_select_all_checkbox.click()
    assert tmp_view.selected_plugin_names() == ["alpha_tool"]
    assert tmp_view.installed_select_all_checkbox.isChecked() is True

    tmp_view.filter_edit.setText("does_not_exist")
    assert tmp_view.installed_empty_label.isHidden() is False
    assert tmp_view.installed_empty_label.text() == "No matching plugins."
    assert tmp_view.installed_scroll.isHidden() is True
    assert tmp_view.installed_select_all_checkbox.isEnabled() is False

    tmp_view.filter_edit.setText("")
    assert tmp_view.installed_empty_label.isHidden() is True
    assert tmp_view.installed_scroll.isHidden() is False
    assert tmp_view.installed_select_all_checkbox.isEnabled() is True
    assert tmp_view.installed_select_all_checkbox.isChecked() is False

    tmp_view.installed_select_all_checkbox.click()
    assert sorted(tmp_view.selected_plugin_names()) == [
        "alpha_tool",
        "beta_viewer",
    ]
    assert tmp_view.installed_select_all_checkbox.isChecked() is True
    tmp_view.row_widgets["alpha_tool"].select_checkbox.setChecked(False)
    assert tmp_view.installed_select_all_checkbox.isChecked() is False

    assert isinstance(tmp_view.catalog_select_all_checkbox, view.ModernCheckBox)
    assert tmp_view.catalog_select_all_checkbox.isEnabled() is False
    tmp_cat_entries = [
        catalog.CatalogEntry(
            name="first_plugin",
            title="First Plugin",
            description="Molecule helper.",
            version="1.0.0",
            licence="MIT",
            homepage="https://example.com/first",
            url="https://example.com/first.py",
            sha256="a" * 64,
            requirements=(),
            tested_with="3.2.0.3+2",
        ),
        catalog.CatalogEntry(
            name="second_plugin",
            title="Second Plugin",
            description="Surface viewer.",
            version="1.0.0",
            licence="MIT",
            homepage="https://example.com/second",
            url="https://example.com/second.py",
            sha256="b" * 64,
            requirements=(),
            tested_with="3.2.0.3+2",
        ),
    ]
    tmp_view.set_catalog_entries(tmp_cat_entries, installed_entries=[])
    assert tmp_view.catalog_select_all_checkbox.isEnabled() is True
    tmp_view.catalog_search_edit.setText("First")
    tmp_view.catalog_select_all_checkbox.click()
    assert tmp_view.selected_catalog_names() == ["first_plugin"]
    assert tmp_view.catalog_select_all_checkbox.isChecked() is True

    tmp_view.catalog_search_edit.setText("zzzz_missing")
    assert tmp_view.catalog_placeholder.isHidden() is False
    assert tmp_view.catalog_placeholder.text() == "No matching catalog plugins."
    assert tmp_view.catalog_list_frame.isHidden() is True
    assert tmp_view.catalog_select_all_checkbox.isEnabled() is False

    tmp_view.catalog_search_edit.setText("")
    assert tmp_view.catalog_placeholder.isHidden() is True
    assert tmp_view.catalog_list_frame.isHidden() is False
    assert tmp_view.catalog_select_all_checkbox.isChecked() is False
    tmp_view.catalog_select_all_checkbox.click()
    assert sorted(tmp_view.selected_catalog_names()) == [
        "first_plugin",
        "second_plugin",
    ]
    assert isinstance(tmp_view.open_location_button, view._IconToolButton)
    assert tmp_view.open_location_button._drawer is _icons.draw_external_link
    assert tmp_view.open_location_button.toolTip() == "Open install folder"
  finally:
    tmp_view.close()
    tmp_view.deleteLater()

  tmp_reg = isolated_plugin_gui["registry"]
  tmp_trk = isolated_plugin_gui["tracker"]
  tmp_window = isolated_plugin_gui["window"]
  tmp_settings_path = isolated_plugin_gui["settings_path"]
  assert isinstance(tmp_reg, service.registry.PluginRegistry)
  assert isinstance(tmp_trk, tracker.PluginTracker)
  assert isinstance(tmp_settings_path, pathlib.Path)

  tmp_bundled = tmp_path / "empty_cat.json"
  tmp_bundled.write_bytes(b'{"schema_version": 1, "plugins": []}\n')

  def _failing_opener(_request: object, timeout: float = 15.0) -> None:
    """Raises URLError to exercise immediate progress hide on refresh failure.

    Args:
      _request: Unused request object.
      timeout: Unused timeout.
    """
    raise urllib.error.URLError("offline")

  tmp_svc = service.PluginService(
      plugin_registry=tmp_reg,
      plugin_tracker=tmp_trk,
      opener=_failing_opener,
      catalog_client=catalog.CatalogClient(
          cache_path=tmp_path / "cache.json",
          bundled_path=tmp_bundled,
          opener=_failing_opener,
      ),
  )
  tmp_opened_paths: list[pathlib.Path] = []
  tmp_open_result = [True]

  def _fake_open_folder(folder_path: pathlib.Path) -> bool:
    """Records opened install folder path and returns configured boolean.

    Args:
      folder_path: Active plugin installation directory.

    Returns:
      Configured success flag.
    """
    tmp_opened_paths.append(folder_path)
    return tmp_open_result[0]

  tmp_controller = manager.PluginManagerViewController(
      plugin_service=tmp_svc,
      parent=tmp_window,
      settings_factory=_make_settings_factory(tmp_settings_path),
      network_prompt=lambda _parent: True,
      folder_opener=_fake_open_folder,
      use_worker_thread=False,
  )
  try:
    tmp_controller.view.open_location_button.click()
    assert tmp_opened_paths == [tmp_svc.get_install_dir()]
    assert tmp_controller.view.notice_banner.isHidden() is True

    tmp_open_result[0] = False
    tmp_controller.view.open_location_button.click()
    assert tmp_controller.view.notice_banner.isHidden() is False
    assert "Could not open install folder" in (
        tmp_controller.view.notice_label.text()
    )

    tmp_controller._on_catalog_refresh_failed("network error")
    assert tmp_controller.view.catalog_progress_frame.isHidden() is True
    assert "Could not refresh catalog" in (
        tmp_controller.view.notice_label.text()
    )
  finally:
    tmp_controller.cleanup()
    tmp_controller.view.close()
    tmp_controller.view.deleteLater()


def test_batch_install_updates_live_status_and_items_incrementally(
    isolated_plugin_gui: dict[str, object], tmp_path: pathlib.Path
) -> None:
  """Verifies live dependency status text and per-item progress appending.

  Args:
    isolated_plugin_gui: Isolated Qt + PyMOL plugin fixture.
    tmp_path: Pytest temporary directory.
  """
  _ensure_qt()
  tmp_reg = isolated_plugin_gui["registry"]
  tmp_trk = isolated_plugin_gui["tracker"]
  tmp_window = isolated_plugin_gui["window"]
  tmp_settings_path = isolated_plugin_gui["settings_path"]
  assert isinstance(tmp_reg, service.registry.PluginRegistry)
  assert isinstance(tmp_trk, tracker.PluginTracker)
  assert isinstance(tmp_settings_path, pathlib.Path)

  tmp_svc = service.PluginService(
      plugin_registry=tmp_reg,
      plugin_tracker=tmp_trk,
  )
  tmp_plugin_one = tmp_path / "live_one.py"
  tmp_plugin_one.write_text(
      "def __init_plugin__(app=None):\n  pass\n", encoding="utf-8"
  )
  tmp_seen_statuses: list[str] = []
  tmp_saw_escape_guard = [False]
  tmp_orig_execute = tmp_svc.execute_install

  def _wrapped_execute(
      plan: service.InstallPlan, **kwargs: object
  ) -> service.BatchInstallResult:
    """Exercises live status and Escape/close guard while install is active.

    Args:
      plan: Resolved InstallPlan.
      kwargs: Forwarded callbacks from controller.

    Returns:
      BatchInstallResult from PluginService.execute_install.
    """
    tmp_on_progress = kwargs.get("on_progress")
    tmp_on_wait = kwargs.get("on_wait")
    assert callable(tmp_on_wait)
    tmp_dialog = tmp_controller.active_confirm_dialog
    assert tmp_dialog is not None
    if callable(tmp_on_progress):
      tmp_on_progress(0, len(plan.items), "live_one", "dependencies")
      tmp_seen_statuses.append(tmp_dialog.summary_label.text())
    tmp_dialog.show()
    tmp_dialog.reject()
    tmp_saw_escape_guard[0] = (
        tmp_dialog.isVisible() and plan.staging_dir.exists()
    )
    assert tmp_dialog.progress_cancel_button.isEnabled() is False
    tmp_cancel_check = kwargs.get("cancel_check")
    assert callable(tmp_cancel_check) and tmp_cancel_check() is True
    return tmp_orig_execute(plan, **kwargs)

  tmp_svc.execute_install = _wrapped_execute
  tmp_controller = manager.PluginManagerViewController(
      plugin_service=tmp_svc,
      parent=tmp_window,
      settings_factory=_make_settings_factory(tmp_settings_path),
      use_worker_thread=False,
  )
  try:
    tmp_controller.start_install_batch([str(tmp_plugin_one)])
    tmp_confirm = tmp_controller.active_confirm_dialog
    assert tmp_confirm is not None
    tmp_confirm.install_button.click()
    assert any(
        "dependencies for live_one" in tmp_text
        for tmp_text in tmp_seen_statuses
    )
    assert tmp_saw_escape_guard[0] is True
    assert "cancelled" in tmp_confirm.summary_label.text().lower()
    tmp_confirm.progress_cancel_button.click()

    tmp_svc.execute_install = tmp_orig_execute
    tmp_controller.start_install_batch([str(tmp_plugin_one)])
    tmp_confirm_two = tmp_controller.active_confirm_dialog
    assert tmp_confirm_two is not None
    tmp_confirm_two.install_button.click()
    assert tmp_confirm_two.progress_list.count() == 1
    assert tmp_confirm_two.progress_bar.value() == 1
    assert "1 installed" in tmp_confirm_two.summary_label.text()
    tmp_confirm_two.progress_cancel_button.click()

    tmp_controller._on_show_info("live_one")
    tmp_info_dialog = tmp_controller.active_info_dialog
    assert tmp_info_dialog is not None
    tmp_controller._apply_theme(_theme.LIGHT)
    tmp_info_dialog.close()
    assert tmp_controller.active_info_dialog is None
  finally:
    tmp_controller.cleanup()
    tmp_controller.view.close()
    tmp_controller.view.deleteLater()


def test_resolve_progress_catalog_chips_selection_count_and_shortcuts(
    isolated_plugin_gui: dict[str, object], tmp_path: pathlib.Path
) -> None:
  """Verifies resolve bar, Catalog quick filters, count, and shortcuts.

  Args:
    isolated_plugin_gui: Isolated Qt + PyMOL plugin fixture.
    tmp_path: Pytest temporary directory.
  """
  _ensure_qt()
  tmp_view = view.PluginManagerView()
  try:
    assert tmp_view.resolve_progress_frame.isHidden() is True
    assert (
        tmp_view.resolve_progress_bar.objectName()
        == "resolve_install_progress"
    )
    tmp_view.set_resolving(True, message="Preparing 2 plugins")
    assert tmp_view.resolve_progress_frame.isHidden() is False
    assert tmp_view.resolve_progress_label.text() == "Preparing 2 plugins"
    tmp_view.set_resolving(False)
    assert tmp_view.resolve_progress_frame.isHidden() is True

    assert tmp_view.catalog_selection_label.text() == "0 selected"
    assert tmp_view.catalog_filter_all_button.isChecked() is True
    assert tmp_view.catalog_filter_installed_button.isChecked() is False
    assert tmp_view.catalog_filter_updates_button.isChecked() is False

    tmp_cat_entries = [
        catalog.CatalogEntry(
            name="plug_new",
            title="New Plugin",
            description="Available tool.",
            version="1.0.0",
            licence="MIT",
            homepage="https://example.com/new",
            url="https://example.com/new.py",
            sha256="a" * 64,
            requirements=(),
            tested_with="3.2.0.3+2",
        ),
        catalog.CatalogEntry(
            name="plug_inst",
            title="Installed Plugin",
            description="Already installed.",
            version="1.0.0",
            licence="MIT",
            homepage="https://example.com/inst",
            url="https://example.com/inst.py",
            sha256="b" * 64,
            requirements=(),
            tested_with="3.2.0.3+2",
        ),
        catalog.CatalogEntry(
            name="plug_upd",
            title="Updatable Plugin",
            description="Has newer version.",
            version="2.0.0",
            licence="MIT",
            homepage="https://example.com/upd",
            url="https://example.com/upd.py",
            sha256="c" * 64,
            requirements=(),
            tested_with="3.2.0.3+2",
        ),
    ]
    tmp_inst_entries = [
        service.PluginStatusEntry(
            name="plug_inst",
            version="1.0.0",
            source_kind="catalog",
            source_ref="plug_inst",
            folder="/tmp",
            is_default_folder=True,
            status="loaded",
            autoload=True,
            loaded=True,
        ),
        service.PluginStatusEntry(
            name="plug_upd",
            version="1.0.0",
            source_kind="catalog",
            source_ref="plug_upd",
            folder="/tmp",
            is_default_folder=True,
            status="loaded",
            autoload=True,
            loaded=True,
            update_available_version="2.0.0",
        ),
    ]
    tmp_view.set_installed_entries(tmp_inst_entries)
    tmp_view.set_catalog_entries(
        tmp_cat_entries, installed_entries=tmp_inst_entries
    )

    tmp_view.catalog_row_widgets["plug_new"].select_checkbox.setChecked(True)
    assert tmp_view.catalog_selection_label.text() == "1 selected"
    tmp_view.catalog_row_widgets["plug_inst"].select_checkbox.setChecked(True)
    assert tmp_view.catalog_selection_label.text() == "2 selected"

    tmp_view.catalog_filter_installed_button.click()
    assert tmp_view.catalog_row_widgets["plug_new"].isHidden() is True
    assert tmp_view.catalog_row_widgets["plug_inst"].isHidden() is False
    assert tmp_view.catalog_row_widgets["plug_upd"].isHidden() is False
    assert tmp_view.catalog_select_all_checkbox.isChecked() is False

    tmp_view.catalog_filter_updates_button.click()
    assert tmp_view.catalog_row_widgets["plug_new"].isHidden() is True
    assert tmp_view.catalog_row_widgets["plug_inst"].isHidden() is True
    assert tmp_view.catalog_row_widgets["plug_upd"].isHidden() is False
    tmp_view.catalog_select_all_checkbox.click()
    assert tmp_view.catalog_select_all_checkbox.isChecked() is True
    assert (
        tmp_view.catalog_row_widgets["plug_upd"].select_checkbox.isChecked()
        is True
    )

    tmp_view.catalog_search_edit.setText("zzzz")
    assert tmp_view.catalog_placeholder.isHidden() is False
    assert tmp_view.catalog_placeholder.text() == "No matching catalog plugins."
    tmp_view.catalog_search_edit.setText("")
    tmp_view.catalog_filter_all_button.click()
    assert tmp_view.catalog_row_widgets["plug_new"].isHidden() is False

    tmp_view.show()
    tmp_view.activateWindow()
    qt.QtWidgets.QApplication.processEvents()
    tmp_view.tabs.setCurrentIndex(0)
    tmp_view._focus_active_search()
    assert tmp_view.focusWidget() is tmp_view.filter_edit
    tmp_view.tabs.setCurrentIndex(1)
    tmp_view._focus_active_search()
    assert tmp_view.focusWidget() is tmp_view.catalog_search_edit

    tmp_refresh_hits: list[int] = []
    tmp_view.catalog_refresh_requested.connect(
        lambda: tmp_refresh_hits.append(1)
    )
    tmp_view.tabs.setCurrentIndex(0)
    tmp_view._trigger_catalog_refresh_shortcut()
    assert len(tmp_refresh_hits) == 0
    tmp_view.tabs.setCurrentIndex(1)
    tmp_view._trigger_catalog_refresh_shortcut()
    assert len(tmp_refresh_hits) == 1

    tmp_uninstall_hits: list[list[str]] = []
    tmp_view.batch_uninstall_requested.connect(
        lambda names: tmp_uninstall_hits.append(list(names))
    )
    tmp_view.tabs.setCurrentIndex(0)
    tmp_view.set_selected_plugins(["plug_inst"])
    tmp_view.filter_edit.setFocus()
    qt.QtWidgets.QApplication.setActiveWindow(tmp_view)
    qt.QtWidgets.QApplication.processEvents()
    tmp_view._trigger_uninstall_shortcut()
    assert len(tmp_uninstall_hits) == 0
    tmp_view.installed_scroll.setFocus()
    qt.QtWidgets.QApplication.processEvents()
    tmp_view._trigger_uninstall_shortcut()
    assert tmp_uninstall_hits == [["plug_inst"]]

    assert hasattr(tmp_view, "find_shortcut")
    assert hasattr(tmp_view, "refresh_catalog_shortcut")
    assert hasattr(tmp_view, "refresh_catalog_f5_shortcut")
    assert hasattr(tmp_view, "uninstall_shortcut")
  finally:
    tmp_view.close()
    tmp_view.deleteLater()

  tmp_reg = isolated_plugin_gui["registry"]
  tmp_trk = isolated_plugin_gui["tracker"]
  tmp_window = isolated_plugin_gui["window"]
  tmp_settings_path = isolated_plugin_gui["settings_path"]
  assert isinstance(tmp_reg, service.registry.PluginRegistry)
  assert isinstance(tmp_trk, tracker.PluginTracker)
  assert isinstance(tmp_settings_path, pathlib.Path)
  tmp_svc = service.PluginService(
      plugin_registry=tmp_reg, plugin_tracker=tmp_trk
  )
  tmp_sample = tmp_path / "resolve_demo.py"
  tmp_sample.write_text("# Version: 1.0\n", encoding="utf-8")
  tmp_controller = manager.PluginManagerViewController(
      plugin_service=tmp_svc,
      parent=tmp_window,
      settings_factory=_make_settings_factory(tmp_settings_path),
      use_worker_thread=False,
  )
  try:
    tmp_resolve_states: list[bool] = []
    tmp_orig_set_resolving = tmp_controller.view.set_resolving

    def _spy_resolving(
        resolving: bool, message: str = "Preparing plugins"
    ) -> None:
      """Records resolving bar transitions around start_install_batch.

      Args:
        resolving: Active resolving boolean.
        message: Status caption displayed beside progress bar.
      """
      tmp_resolve_states.append(resolving)
      tmp_orig_set_resolving(resolving, message=message)

    tmp_controller.view.set_resolving = _spy_resolving
    tmp_controller.start_install_batch([str(tmp_sample)])
    assert tmp_resolve_states == [True, False]
    assert tmp_controller.view.resolve_progress_frame.isHidden() is True
    assert tmp_controller.active_confirm_dialog is not None
    tmp_controller.active_confirm_dialog.reject()
  finally:
    tmp_controller.cleanup()
    tmp_controller.view.close()
    tmp_controller.view.deleteLater()


def test_installed_row_update_button_and_signal() -> None:
  """Verifies installed row update icon button state, theme, and signal."""
  _ensure_qt()
  tmp_view = view.PluginManagerView()
  try:
    tmp_entries = [
        service.PluginStatusEntry(
            name="plain_plug",
            version="1.0.0",
            source_kind="catalog",
            source_ref="plain_plug",
            folder="/tmp",
            is_default_folder=True,
            status="loaded",
            autoload=True,
            loaded=True,
        ),
        service.PluginStatusEntry(
            name="demo",
            version="1.0.0",
            source_kind="catalog",
            source_ref="demo",
            folder="/tmp",
            is_default_folder=True,
            status="loaded",
            autoload=True,
            loaded=True,
            update_available_version="2.0.0",
        ),
        service.PluginStatusEntry(
            name="stale_plug",
            version="1.0.0",
            source_kind="catalog",
            source_ref="stale_plug",
            folder="/tmp",
            is_default_folder=True,
            status="restart_pending",
            autoload=False,
            loaded=False,
            update_available_version="3.0.0",
        ),
    ]
    tmp_view.set_installed_entries(tmp_entries)

    assert tmp_view.row_widgets["plain_plug"].update_button is None

    tmp_demo_row = tmp_view.row_widgets["demo"]
    assert tmp_demo_row.update_button is not None
    assert tmp_demo_row.update_button.isEnabled() is True
    assert tmp_demo_row.update_button.iconSize() == qt.QtCore.QSize(18, 18)
    assert tmp_demo_row.update_button.toolTip() == "Update to v2.0.0"
    assert tmp_demo_row.update_button.accessibleName() == "Update to v2.0.0"
    assert "..." not in tmp_demo_row.update_button.toolTip()
    assert "\u2026" not in tmp_demo_row.update_button.toolTip()

    tmp_stale_row = tmp_view.row_widgets["stale_plug"]
    assert tmp_stale_row.update_button is not None
    assert tmp_stale_row.update_button.isEnabled() is False

    tmp_requested: list[list[str]] = []
    tmp_view.batch_update_requested.connect(
        lambda names: tmp_requested.append(list(names))
    )
    tmp_demo_row.update_button.click()
    assert tmp_requested == [["demo"]]

    tmp_view.apply_theme("light")
    tmp_view.apply_theme("dark")
  finally:
    tmp_view.close()
    tmp_view.deleteLater()


def test_installed_row_update_button_controller_flow(
    isolated_plugin_gui: dict[str, object],
    tmp_path: pathlib.Path,
) -> None:
  """Verifies row Update icon launches BatchConfirmDialog and updates plugin.

  Args:
    isolated_plugin_gui: Isolated Qt and PyMOL plugin fixture.
    tmp_path: Pytest temporary directory.
  """
  tmp_v1 = (
      b"from pymol import cmd\n"
      b"def __init_plugin__(app=None):\n"
      b"  cmd.extend('row_upd_cmd', lambda: 'v1')\n"
  )
  tmp_v2 = (
      b"from pymol import cmd\n"
      b"def __init_plugin__(app=None):\n"
      b"  cmd.extend('row_upd_cmd', lambda: 'v2')\n"
  )
  tmp_sha_v1 = hashlib.sha256(tmp_v1).hexdigest()
  tmp_sha_v2 = hashlib.sha256(tmp_v2).hexdigest()
  tmp_cat_url = "https://example.com/row_upd_catalog.json"
  tmp_version_state = [1]

  class _SimpleResp:
    """Minimal byte-buffer context manager response for urllib mock."""

    def __init__(self, body: bytes, url: str) -> None:
      """Stores response payload and effective URL.

      Args:
        body: Response payload bytes.
        url: Request URL.
      """
      self._body = body
      """Payload bytes."""
      self.url = url
      """Resolved URL."""

    def read(self) -> bytes:
      """Returns stored response bytes.

      Returns:
        Payload bytes.
      """
      return self._body

    def __enter__(self) -> _SimpleResp:
      """Enters response context manager.

      Returns:
        Self.
      """
      return self

    def __exit__(self, *_args: object) -> None:
      """Exits response context manager.

      Args:
        *_args: Unused exception details.
      """

  def _opener(request: object, timeout: float = 15.0) -> _SimpleResp:
    """Serves version 1 or version 2 catalog and plugin payloads.

    Args:
      request: HTTP request object or URL string.
      timeout: Unused request timeout.

    Returns:
      _SimpleResp for requested URL.
    """
    tmp_url = getattr(request, "full_url", str(request))
    if tmp_url == tmp_cat_url:
      tmp_ver = "1.0.0" if tmp_version_state[0] == 1 else "2.0.0"
      tmp_sha = tmp_sha_v1 if tmp_version_state[0] == 1 else tmp_sha_v2
      tmp_payload = json.dumps(
          {
              "schema_version": 1,
              "plugins": [
                  {
                      "name": "row_upd_plug",
                      "title": "Row Update Plugin",
                      "description": "Plugin updated via row button.",
                      "version": tmp_ver,
                      "licence": "MIT",
                      "homepage": "https://example.com/row_upd",
                      "url": "https://example.com/row_upd_plug.py",
                      "sha256": tmp_sha,
                      "requirements": [],
                      "tested_with": "3.2.0.3+2",
                  }
              ],
          }
      ).encode("utf-8")
      return _SimpleResp(tmp_payload, tmp_url)
    if tmp_url == "https://example.com/row_upd_plug.py":
      tmp_body = tmp_v1 if tmp_version_state[0] == 1 else tmp_v2
      return _SimpleResp(tmp_body, tmp_url)
    raise urllib.error.URLError(tmp_url)

  tmp_reg = isolated_plugin_gui["registry"]
  tmp_trk = isolated_plugin_gui["tracker"]
  tmp_window = isolated_plugin_gui["window"]
  tmp_settings_path = isolated_plugin_gui["settings_path"]
  assert isinstance(tmp_reg, service.registry.PluginRegistry)
  assert isinstance(tmp_trk, tracker.PluginTracker)
  assert isinstance(tmp_settings_path, pathlib.Path)
  tmp_reg.set_catalog_url(tmp_cat_url)
  tmp_reg.set_network_access_allowed(True)

  tmp_bundled = tmp_path / "bundled.json"
  tmp_bundled.write_bytes(b'{"schema_version": 1, "plugins": []}')
  tmp_cat_client = catalog.CatalogClient(
      cache_path=tmp_path / "cat_cache.json",
      bundled_path=tmp_bundled,
      opener=_opener,
  )
  tmp_svc = service.PluginService(
      plugin_registry=tmp_reg,
      plugin_tracker=tmp_trk,
      opener=_opener,
      catalog_client=tmp_cat_client,
  )
  tmp_controller = manager.PluginManagerViewController(
      plugin_service=tmp_svc,
      parent=tmp_window,
      settings_factory=_make_settings_factory(tmp_settings_path),
      network_prompt=lambda _parent: True,
      use_worker_thread=False,
  )
  try:
    tmp_controller.view.catalog_refresh_button.click()
    tmp_controller.view.set_selected_catalog(["row_upd_plug"])
    tmp_controller.view.catalog_install_button.click()
    tmp_install_dlg = tmp_controller.active_confirm_dialog
    assert tmp_install_dlg is not None
    tmp_install_dlg.install_button.click()
    tmp_install_dlg.progress_cancel_button.click()
    assert pymol.cmd.keyword["row_upd_cmd"][0]() == "v1"
    assert tmp_controller.view.row_widgets["row_upd_plug"].update_button is None

    tmp_version_state[0] = 2
    tmp_controller.view.catalog_refresh_button.click()
    tmp_upd_row = tmp_controller.view.row_widgets["row_upd_plug"]
    assert tmp_upd_row.update_button is not None
    assert tmp_upd_row.update_button.isEnabled() is True

    tmp_upd_row.update_button.click()
    tmp_confirm = tmp_controller.active_confirm_dialog
    assert tmp_confirm is not None
    tmp_confirm.install_button.click()
    tmp_confirm.progress_cancel_button.click()

    assert pymol.cmd.keyword["row_upd_cmd"][0]() == "v2"
    assert tmp_controller.view.row_widgets["row_upd_plug"].update_button is None
  finally:
    tmp_controller.cleanup()
    tmp_controller.view.close()
    tmp_controller.view.deleteLater()
