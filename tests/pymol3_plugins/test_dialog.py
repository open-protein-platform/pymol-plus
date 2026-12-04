# SPDX-License-Identifier: BSD-3-Clause
"""Offscreen Qt tests for PluginManagerView and supporting dialogs."""

from __future__ import annotations

import os
import pathlib

from pymol3 import _theme
from pymol3._plugins import service
from pymol3._plugins import view
from tests.pymol3_ui import qt_binding

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

qt = qt_binding.import_qt()
"""Active Qt binding."""

_APPLICATION: list[object] = []
"""Session-lifetime QApplication instance."""


def _ensure_qt() -> None:
  """Ensures an offscreen ``QApplication`` exists for widget tests."""
  if qt.QtWidgets.QApplication.instance() is None:
    _APPLICATION.append(qt.QtWidgets.QApplication(["pymol3-dialog-tests"]))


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
    assert tmp_view.tabs.tabText(0) == "Installed"
    assert tmp_view.tabs.tabText(1) == "Catalog"
    assert tmp_view.tabs.tabText(2) == "Settings"

    assert tmp_view.location_edit.isReadOnly() is True
    assert tmp_view.location_button.toolTip() == "Change location"
    assert tmp_view.location_button.accessibleName() == "Change location"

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
            folder=str(tmp_path / "other"),
            is_default_folder=False,
            status="restart_pending",
            autoload=False,
            loaded=False,
            restart_reasons=("Plugin registered key bindings",),
        ),
    ]
    tmp_view.set_installed_entries(tmp_entries)
    assert len(tmp_view.row_widgets) == 2
    assert (
        tmp_view.row_widgets["beta_tool"].status_label.text()
        == "Removed, restart to finish"
    )

    tmp_view.filter_edit.setText("alpha")
    assert tmp_view.row_widgets["alpha_tool"].isHidden() is False
    assert tmp_view.row_widgets["beta_tool"].isHidden() is True
    tmp_view.filter_edit.clear()

    tmp_view.apply_theme(_theme.DARK)
    assert _theme.DARK_PALETTE.surface_panel in tmp_view.styleSheet()
    tmp_view.apply_theme(_theme.LIGHT)
    assert _theme.LIGHT_PALETTE.surface_panel in tmp_view.styleSheet()
  finally:
    tmp_view.close()
    tmp_view.deleteLater()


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
    assert tmp_dialog.location_button.toolTip() == "Change location"
    assert tmp_dialog.location_button.accessibleName() == "Change location"
    assert tmp_dialog.shared_note_label.isHidden() is False

    tmp_dialog.switch_to_progress(1)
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
