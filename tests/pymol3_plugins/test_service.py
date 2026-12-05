# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Tests for the dialog-free batch install, uninstall, and list service."""

from __future__ import annotations

import io
import pathlib
import sys
import urllib.error
import zipfile

import pytest

import pymol.cmd
import pymol.gui
import pymol.plugins
from pmg_qt import mimic_pmg_tk
from pmg_tk import startup
from pymol3._plugins import registry
from pymol3._plugins import service
from pymol3._plugins import tracker
from tests.pymol3_ui import qt_binding

qt = qt_binding.import_qt()
"""Active Qt binding for menu-bar verification."""

_APPLICATION: list[object] = []
"""Session-lifetime QApplication instance."""


def _make_service(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: pathlib.Path,
    opener=None,
) -> tuple[service.PluginService, pathlib.Path]:
  """Builds an isolated PluginService backed by temporary folders.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
    opener: Optional mockable URL opener.

  Returns:
    (plugin_service, plugins_dir).
  """
  if qt.QtWidgets.QApplication.instance() is None:
    _APPLICATION.append(qt.QtWidgets.QApplication(["pymol3-service-tests"]))
  tmp_window = qt.QtWidgets.QMainWindow()
  tmp_bar = tmp_window.menuBar()
  tmp_plugin_qt = tmp_bar.addMenu("Plugin")
  tmp_window.menudict = {
      "": tmp_bar,
      "Display": tmp_bar.addMenu("Display"),
      "PluginQt": tmp_plugin_qt,
      "Plugin": tmp_plugin_qt.addMenu("Legacy Plugins"),
  }
  tmp_pmgapp = mimic_pmg_tk.PMGApp()
  tmp_pmgapp.menuBar = mimic_pmg_tk.PmwMenuBar(tmp_window.menudict)
  tmp_plugins_dir = tmp_path / "pymol_plus_plugins"
  tmp_rc = tmp_path / "pymolpluginsrc.py"

  monkeypatch.setattr(pymol.gui, "get_qtwindow", lambda: tmp_window)
  monkeypatch.setattr(
      pymol.plugins.legacysupport, "get_pmgapp", lambda: tmp_pmgapp
  )
  monkeypatch.setattr(pymol.plugins, "get_pmgapp", lambda: tmp_pmgapp)
  monkeypatch.setattr(pymol.plugins, "HAVE_QT", True)
  monkeypatch.setattr(pymol.plugins, "PYMOLPLUGINSRC", str(tmp_rc))
  monkeypatch.setattr(pymol.plugins, "plugins", {})
  monkeypatch.setattr(pymol.plugins, "autoload", {})
  monkeypatch.setattr(
      startup,
      "__path__",
      list(startup.__path__[-pymol.plugins.N_NON_USER_PATHS :]),
  )

  tmp_reg = registry.PluginRegistry(
      tmp_path / "plugins_registry.json",
      default_plugins_dir=tmp_plugins_dir,
  )
  tmp_tracker = tracker.PluginTracker()
  tmp_tracker.install_hooks(tmp_reg)
  tmp_svc = service.PluginService(
      plugin_registry=tmp_reg, plugin_tracker=tmp_tracker, opener=opener
  )
  return tmp_svc, tmp_plugins_dir


def _write_zip(path: pathlib.Path, entries: dict[str, bytes]) -> pathlib.Path:
  """Writes a ZIP archive at path.

  Args:
    path: Destination .zip path.
    entries: Mapping from member path to content bytes.

  Returns:
    path.
  """
  tmp_buffer = io.BytesIO()
  with zipfile.ZipFile(tmp_buffer, "w") as tmp_zf:
    for tmp_name, tmp_bytes in entries.items():
      tmp_zf.writestr(tmp_name, tmp_bytes)
  path.write_bytes(tmp_buffer.getvalue())
  return path


def test_batch_install_files_zip_and_folder_loads_all_and_cleans_staging(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Installs three files/ZIPs and one folder in one batch cleanly.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  tmp_svc, tmp_plugins_dir = _make_service(monkeypatch, tmp_path)
  try:
    tmp_p1 = tmp_path / "alpha.py"
    tmp_p1.write_text(
        "# Version: 1.0\n"
        "from pymol import cmd\n"
        "def __init_plugin__(app=None):\n"
        "  cmd.extend('alpha_cmd', lambda: 'a')\n",
        encoding="utf-8",
    )
    tmp_p2 = tmp_path / "beta.py"
    tmp_p2.write_text("# Version: 2.0\n", encoding="utf-8")
    tmp_z3 = _write_zip(
        tmp_path / "gamma.zip",
        {"gamma/__init__.py": b"# Version: 3.0\n"},
    )
    tmp_d4 = tmp_path / "delta"
    tmp_d4.mkdir()
    (tmp_d4 / "__init__.py").write_text("# Version: 4.0\n", encoding="utf-8")

    tmp_plan = tmp_svc.plan_install([tmp_p1, tmp_p2, tmp_z3, tmp_d4])
    assert len(tmp_plan.items) == 4
    assert all(tmp_item.error is None for tmp_item in tmp_plan.items)

    tmp_result = tmp_svc.execute_install(tmp_plan)
    assert tmp_result.cancelled is False
    assert len(tmp_result.results) == 4
    assert all(tmp_item_res.ok for tmp_item_res in tmp_result.results)
    assert not tmp_plan.staging_dir.exists()
    assert "alpha_cmd" in pymol.cmd.keyword
    assert (tmp_plugins_dir / "gamma" / "__init__.py").is_file()
    assert (tmp_plugins_dir / "delta" / "__init__.py").is_file()

    tmp_entries = {
        tmp_entry.name: tmp_entry for tmp_entry in tmp_svc.list_installed()
    }
    assert set(tmp_entries) >= {"alpha", "beta", "gamma", "delta"}
    assert tmp_entries["alpha"].status == "loaded"
  finally:
    tmp_svc.tracker.uninstall_hooks()
    for tmp_mod in list(sys.modules):
      if tmp_mod.startswith("pmg_tk.startup."):
        sys.modules.pop(tmp_mod, None)


def test_bad_plugins_in_batch_do_not_stop_good_ones(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Broken ZIP, 404 URL, and raising __init_plugin__ do not block others.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """

  def _failing_opener(req: object, timeout: float = 15.0):
    """Raises an HTTP 404 error for every request.

    Args:
      req: Request object or URL string.
      timeout: Request timeout in seconds (unused).

    Raises:
      urllib.error.HTTPError: Always.
    """
    del timeout
    tmp_url = getattr(req, "full_url", str(req))
    raise urllib.error.HTTPError(
        tmp_url, 404, "Not Found", {}, io.BytesIO(b"")
    )

  tmp_svc, tmp_plugins_dir = _make_service(
      monkeypatch, tmp_path, opener=_failing_opener
  )
  try:
    tmp_good = tmp_path / "good_one.py"
    tmp_good.write_text("# Version: 1.0\nGOOD = True\n", encoding="utf-8")
    tmp_broken_zip = tmp_path / "broken.zip"
    tmp_broken_zip.write_bytes(b"not a zip at all")
    tmp_bad_init = tmp_path / "raises_init.py"
    tmp_bad_init.write_text(
        "def __init_plugin__(app=None):\n  raise RuntimeError('init boom')\n",
        encoding="utf-8",
    )

    tmp_plan = tmp_svc.plan_install(
        [
            tmp_broken_zip,
            "https://example.com/missing.py",
            tmp_bad_init,
            tmp_good,
        ]
    )
    assert tmp_plan.items[0].error is not None
    assert tmp_plan.items[1].error is not None
    assert tmp_plan.items[2].error is None
    assert tmp_plan.items[3].error is None

    tmp_result = tmp_svc.execute_install(tmp_plan)
    tmp_by_src = {
        tmp_item.source: tmp_item for tmp_item in tmp_result.results
    }
    assert tmp_by_src[str(tmp_broken_zip)].ok is False
    assert tmp_by_src["https://example.com/missing.py"].ok is False
    assert tmp_by_src[str(tmp_bad_init)].ok is False
    assert tmp_by_src[str(tmp_good)].ok is True
    assert not (tmp_plugins_dir / "broken").exists()
    assert (tmp_plugins_dir / "good_one.py").is_file()
  finally:
    tmp_svc.tracker.uninstall_hooks()


def test_cancel_between_plugins_and_warnings_and_shared_note(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Checks warnings, shared-folder notice, and mid-batch cancellation.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  tmp_svc, _tmp_dir = _make_service(monkeypatch, tmp_path)
  try:
    tmp_shared = tmp_path / ".pymol" / "startup"
    tmp_shared.mkdir(parents=True)
    monkeypatch.setattr(pathlib.Path, "home", lambda: tmp_path)

    tmp_first = tmp_path / "plug_a.py"
    tmp_first.write_text("# Version: 2.0\n", encoding="utf-8")
    tmp_svc.execute_install(tmp_svc.plan_install([tmp_first]))

    tmp_first_older = tmp_path / "older" / "plug_a.py"
    tmp_first_older.parent.mkdir()
    tmp_first_older.write_text("# Version: 1.0\n", encoding="utf-8")
    tmp_second = tmp_path / "plug_b.py"
    tmp_second.write_text("# Version: 1.0\n", encoding="utf-8")

    tmp_plan = tmp_svc.plan_install(
        [tmp_first_older, tmp_second], install_dir=tmp_shared
    )
    assert tmp_plan.shared_folder_note is not None
    assert any(
        "older" in tmp_warning.lower()
        for tmp_warning in tmp_plan.items[0].warnings
    )

    tmp_calls = [0]

    def _cancel_after_one() -> bool:
      """Returns True after the first plugin has been checked.

      Returns:
        Whether cancellation is requested.
      """
      tmp_calls[0] += 1
      return tmp_calls[0] > 1

    tmp_result = tmp_svc.execute_install(
        tmp_plan, cancel_check=_cancel_after_one
    )
    assert tmp_result.cancelled is True
    assert len(tmp_result.results) == 1
  finally:
    tmp_svc.tracker.uninstall_hooks()


def test_uninstall_batch_restart_pending_autoload_and_export_import(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Checks batch uninstall, restart-pending status, autoload, and list JSON.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  tmp_routes_data = (
      b"# Version: 1.4\n"
      b"def __init_plugin__(app=None):\n"
      b"  pass\n"
  )

  class _Resp:
    """Minimal mock HTTP response for service tests."""

    def __init__(self, body: bytes, url: str) -> None:
      """Initializes mock response.

      Args:
        body: Response payload bytes.
        url: Request URL.
      """
      self._body = body
      """Payload bytes."""
      self.url = url
      """Effective response URL."""

    def read(self) -> bytes:
      """Returns payload bytes.

      Returns:
        Response bytes.
      """
      return self._body

    def __enter__(self) -> _Resp:
      """Enters context manager.

      Returns:
        Self.
      """
      return self

    def __exit__(self, *_a: object) -> None:
      """Exits context manager.

      Args:
        *_a: Exception details, unused.
      """

  tmp_svc, _tmp_dir = _make_service(
      monkeypatch,
      tmp_path,
      opener=lambda req, timeout=15.0: _Resp(
          tmp_routes_data, getattr(req, "full_url", str(req))
      ),
  )
  try:
    tmp_local = tmp_path / "local_only.py"
    tmp_local.write_text(
        "from pymol import cmd\n"
        "def __init_plugin__(app=None):\n"
        "  cmd.set_key('F2', lambda: None)\n",
        encoding="utf-8",
    )
    tmp_plan = tmp_svc.plan_install(
        ["https://example.com/remote_tool.py", tmp_local]
    )
    assert any(
        "unknown url" in tmp_warning.lower()
        for tmp_warning in tmp_plan.items[0].warnings
    )
    tmp_svc.execute_install(tmp_plan)

    tmp_svc.set_autoload_batch(["remote_tool"], False)
    tmp_map = {
        tmp_entry.name: tmp_entry for tmp_entry in tmp_svc.list_installed()
    }
    assert tmp_map["remote_tool"].autoload is False

    tmp_export_path = tmp_path / "exported.json"
    tmp_exported = tmp_svc.export_plugin_list(tmp_export_path)
    assert tmp_exported.format_version == 1
    tmp_parsed = tmp_svc.parse_plugin_list(tmp_export_path)
    assert tmp_parsed.installable_sources == (
        "https://example.com/remote_tool.py",
    )
    assert tmp_parsed.skipped_local == ("local_only",)

    tmp_uninstalled = tmp_svc.uninstall_batch(["remote_tool", "local_only"])
    assert len(tmp_uninstalled.results) == 2
    tmp_after = {
        tmp_entry.name: tmp_entry for tmp_entry in tmp_svc.list_installed()
    }
    assert "remote_tool" not in tmp_after
    assert tmp_after["local_only"].status == "restart_pending"
  finally:
    tmp_svc.tracker.uninstall_hooks()


def test_reinstall_switches_cleanly_between_file_and_package_layouts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Replacing <name>.py with <name>/ or vice versa leaves no stale sibling.

  Args:
    monkeypatch: Pytest monkeypatch helper.
    tmp_path: Pytest temporary directory.
  """
  tmp_svc, tmp_install_dir = _make_service(monkeypatch, tmp_path)
  try:
    tmp_file_v1 = tmp_path / "src_file" / "morph_plug.py"
    tmp_file_v1.parent.mkdir(parents=True)
    tmp_file_v1.write_text(
        "# Version: 1.0\n"
        "from pymol import cmd\n"
        "def __init_plugin__(app=None):\n"
        "  cmd.extend('morph_ver', lambda: 'single_v1')\n",
        encoding="utf-8",
    )
    tmp_res_v1 = tmp_svc.execute_install(tmp_svc.plan_install([tmp_file_v1]))
    assert tmp_res_v1.results[0].ok is True
    assert (tmp_install_dir / "morph_plug.py").is_file()
    assert pymol.cmd.keyword["morph_ver"][0]() == "single_v1"

    tmp_pkg_v2 = tmp_path / "src_pkg" / "morph_plug"
    tmp_pkg_v2.mkdir(parents=True)
    (tmp_pkg_v2 / "__init__.py").write_text(
        "# Version: 2.0\n"
        "from pymol import cmd\n"
        "def __init_plugin__(app=None):\n"
        "  cmd.extend('morph_ver', lambda: 'package_v2')\n",
        encoding="utf-8",
    )
    tmp_res_v2 = tmp_svc.execute_install(tmp_svc.plan_install([tmp_pkg_v2]))
    assert tmp_res_v2.results[0].ok is True
    assert (tmp_install_dir / "morph_plug" / "__init__.py").is_file()
    assert not (tmp_install_dir / "morph_plug.py").exists()
    assert pymol.cmd.keyword["morph_ver"][0]() == "package_v2"

    tmp_file_v3 = tmp_path / "src_file_v3" / "morph_plug.py"
    tmp_file_v3.parent.mkdir(parents=True)
    tmp_file_v3.write_text(
        "# Version: 3.0\n"
        "from pymol import cmd\n"
        "def __init_plugin__(app=None):\n"
        "  cmd.extend('morph_ver', lambda: 'single_v3')\n",
        encoding="utf-8",
    )
    tmp_res_v3 = tmp_svc.execute_install(tmp_svc.plan_install([tmp_file_v3]))
    assert tmp_res_v3.results[0].ok is True
    assert (tmp_install_dir / "morph_plug.py").is_file()
    assert not (tmp_install_dir / "morph_plug").exists()
    assert pymol.cmd.keyword["morph_ver"][0]() == "single_v3"
  finally:
    tmp_svc.tracker.uninstall_hooks()
