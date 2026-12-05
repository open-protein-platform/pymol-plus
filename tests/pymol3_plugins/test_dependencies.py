# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Tests for wheel-only pip dependency installer and RECORD cleanup."""

from __future__ import annotations

import base64
import hashlib
import pathlib
import sys
import zipfile

import pytest

import pymol.cmd
from pymol3._plugins import dependencies
from pymol3._plugins import registry
from pymol3._plugins import service
from pymol3._plugins import tracker


def _record_line(relative_path: str, data: bytes) -> str:
  """Formats one PEP 376 RECORD CSV line with SHA-256 digest and size.

  Args:
    relative_path: POSIX relative path inside site-packages.
    data: Exact file payload bytes.

  Returns:
    Formatted RECORD CSV row string.
  """
  tmp_digest = (
      base64.urlsafe_b64encode(hashlib.sha256(data).digest())
      .rstrip(b"=")
      .decode("ascii")
  )
  return f"{relative_path},sha256={tmp_digest},{len(data)}"


def _build_pure_wheel(
    dest_dir: pathlib.Path,
    dist_name: str,
    version: str,
    module_files: dict[str, bytes],
) -> pathlib.Path:
  """Creates a valid pure-Python wheel file in dest_dir with dist-info RECORD.

  Args:
    dest_dir: Output folder for the .whl file.
    dist_name: Distribution name (Python identifier style).
    version: Version string.
    module_files: Mapping from relative module path to file bytes.

  Returns:
    Path to the generated .whl archive.
  """
  dest_dir.mkdir(parents=True, exist_ok=True)
  tmp_dist_info = f"{dist_name}-{version}.dist-info"
  tmp_meta = (
      f"Metadata-Version: 2.1\nName: {dist_name}\nVersion: {version}\n"
  ).encode("utf-8")
  tmp_wheel_meta = (
      b"Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\n"
      b"Tag: py3-none-any\n"
  )
  tmp_rows = []
  tmp_all_files = dict(module_files)
  tmp_all_files[f"{tmp_dist_info}/METADATA"] = tmp_meta
  tmp_all_files[f"{tmp_dist_info}/WHEEL"] = tmp_wheel_meta
  for tmp_rel, tmp_data in tmp_all_files.items():
    tmp_rows.append(_record_line(tmp_rel, tmp_data))
  tmp_record_path = f"{tmp_dist_info}/RECORD"
  tmp_rows.append(f"{tmp_record_path},,")
  tmp_all_files[tmp_record_path] = ("\n".join(tmp_rows) + "\n").encode("utf-8")

  tmp_whl_path = dest_dir / f"{dist_name}-{version}-py3-none-any.whl"
  with zipfile.ZipFile(tmp_whl_path, "w") as tmp_zf:
    for tmp_rel, tmp_data in tmp_all_files.items():
      tmp_zf.writestr(tmp_rel, tmp_data)
  return tmp_whl_path


def _offline_wheel_runner(wheelhouse: pathlib.Path):
  """Returns a mock pip runner extracting wheels from wheelhouse into --target.

  Args:
    wheelhouse: Directory holding prebuilt .whl files for offline tests.

  Returns:
    Callable matching subprocess runner signature.
  """

  def _run(command: list[str]) -> tuple[int, str, str]:
    """Executes offline wheel extraction mimicking pip install --target.

    Args:
      command: Subprocess pip argv list.

    Returns:
      (returncode, stdout, stderr).
    """
    assert "--only-binary=:all:" in command
    assert "--constraint" in command
    tmp_target_idx = command.index("--target") + 1
    tmp_target = pathlib.Path(command[tmp_target_idx])
    tmp_target.mkdir(parents=True, exist_ok=True)
    tmp_req_specs = [
        tmp_arg
        for tmp_arg in command[command.index("--only-binary=:all:") + 1 :]
        if not tmp_arg.startswith("-")
    ]
    for tmp_spec in tmp_req_specs:
      tmp_pkg = (
          dependencies.extract_requirement_name(tmp_spec)
          .lower()
          .replace("-", "_")
      )
      tmp_matches = sorted(wheelhouse.glob(f"{tmp_pkg}-*.whl"))
      if not tmp_matches:
        return (1, "", f"No wheel found for {tmp_spec}")
      with zipfile.ZipFile(tmp_matches[0], "r") as tmp_zf:
        tmp_zf.extractall(tmp_target)
    return (0, "Successfully installed", "")

  return _run


def test_filter_requirements_respects_bundled_packages() -> None:
  """Skips satisfied bundled deps and rejects conflicting constraints."""
  tmp_bundled = {"numpy": "2.5.4", "PySide6-Essentials": "6.9.3"}
  tmp_to_install = dependencies.filter_requirements(
      ["numpy>=2.0", "pyside6-essentials>=6.9", "scipy>=1.12"], tmp_bundled
  )
  assert tmp_to_install == ["scipy>=1.12"]

  with pytest.raises(dependencies.DependencyConflictError, match="numpy"):
    dependencies.filter_requirements(["numpy==1.26.0"], tmp_bundled)

  with pytest.raises(dependencies.DependencyConflictError, match="2.5.4"):
    dependencies.filter_requirements(["numpy<2.5"], tmp_bundled)


def test_installer_record_cleanup_and_sys_path_order(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
  """Installs wheels to packages_dir after site-packages and cleans RECORDs.

  Args:
    tmp_path: Pytest temporary directory.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_wheelhouse = tmp_path / "wheels"
  _build_pure_wheel(
      tmp_wheelhouse,
      "tiny_mod",
      "1.0.0",
      {"tiny_mod/__init__.py": b"TINY_VALUE = 42\n"},
  )
  _build_pure_wheel(
      tmp_wheelhouse,
      "shared_mod",
      "1.0.0",
      {"shared_mod/__init__.py": b"SHARED_VALUE = 'ok'\n"},
  )

  tmp_packages = tmp_path / "plugin-packages" / "py3.13"
  tmp_state = tmp_path / "plugin_dependencies.json"
  tmp_sys_path = list(sys.path)
  monkeypatch.setattr(sys, "path", tmp_sys_path)

  tmp_installer = dependencies.DependencyInstaller(
      packages_dir=tmp_packages,
      state_path=tmp_state,
      bundled_getter=lambda: {"numpy": "2.5.4"},
      pip_runner=_offline_wheel_runner(tmp_wheelhouse),
  )

  tmp_res_a = tmp_installer.install_for_plugin(
      "plugin_a", ["tiny_mod>=1.0", "shared_mod>=1.0", "numpy>=2.0"]
  )
  assert tmp_res_a.installed_distributions
  assert str(tmp_packages) in sys.path
  assert sys.path[-1] == str(tmp_packages)
  assert (tmp_packages / "tiny_mod" / "__init__.py").is_file()
  assert (tmp_packages / "shared_mod" / "__init__.py").is_file()

  tmp_installer.install_for_plugin("plugin_b", ["shared_mod>=1.0"])

  tmp_removed_a = tmp_installer.cleanup_for_plugin("plugin_a")
  assert "tiny_mod" in tmp_removed_a
  assert not (tmp_packages / "tiny_mod" / "__init__.py").exists()
  assert (tmp_packages / "shared_mod" / "__init__.py").is_file()

  tmp_removed_b = tmp_installer.cleanup_for_plugin("plugin_b")
  assert "shared_mod" in tmp_removed_b
  assert not (tmp_packages / "shared_mod" / "__init__.py").exists()


def test_service_installs_deps_before_load_and_rolls_back_conflicts(
    isolated_plugin_gui: dict[str, object],
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
  """Service installs plugin deps, blocks conflicts cleanly, and cleans up.

  Args:
    isolated_plugin_gui: Isolated Qt + PyMOL plugin fixture.
    tmp_path: Pytest temporary directory.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_wheelhouse = tmp_path / "wheels"
  _build_pure_wheel(
      tmp_wheelhouse,
      "ok_dep",
      "1.0.0",
      {"ok_dep/__init__.py": b"MESSAGE = 'from_dep'\n"},
  )
  tmp_packages = tmp_path / "plugin-packages" / "py3.13"
  tmp_state = tmp_path / "plugin_dependencies.json"
  monkeypatch.setattr(sys, "path", list(sys.path))

  tmp_installer = dependencies.DependencyInstaller(
      packages_dir=tmp_packages,
      state_path=tmp_state,
      bundled_getter=lambda: {"numpy": "2.5.4"},
      pip_runner=_offline_wheel_runner(tmp_wheelhouse),
  )

  tmp_reg = isolated_plugin_gui["registry"]
  tmp_trk = isolated_plugin_gui["tracker"]
  assert isinstance(tmp_reg, registry.PluginRegistry)
  assert isinstance(tmp_trk, tracker.PluginTracker)
  tmp_svc = service.PluginService(
      plugin_registry=tmp_reg,
      plugin_tracker=tmp_trk,
      dependency_installer=tmp_installer,
  )

  tmp_good_dir = tmp_path / "dep_good"
  tmp_good_dir.mkdir()
  (tmp_good_dir / "requirements.txt").write_text(
      "ok_dep>=1.0\n", encoding="utf-8"
  )
  (tmp_good_dir / "__init__.py").write_text(
      "import ok_dep\n"
      "from pymol import cmd\n"
      "def __init_plugin__(app=None):\n"
      "  cmd.extend('dep_good_cmd', lambda: ok_dep.MESSAGE)\n",
      encoding="utf-8",
  )

  tmp_conflict_dir = tmp_path / "dep_conflict"
  tmp_conflict_dir.mkdir()
  (tmp_conflict_dir / "requirements.txt").write_text(
      "numpy==1.26.0\n", encoding="utf-8"
  )
  (tmp_conflict_dir / "__init__.py").write_text(
      "from pymol import cmd\n"
      "def __init_plugin__(app=None):\n"
      "  cmd.extend('dep_conflict_cmd', lambda: 'bad')\n",
      encoding="utf-8",
  )

  tmp_plan = tmp_svc.plan_install([tmp_conflict_dir, tmp_good_dir])
  tmp_batch = tmp_svc.execute_install(tmp_plan)
  assert len(tmp_batch.results) == 2
  assert tmp_batch.results[0].ok is False
  assert "numpy" in tmp_batch.results[0].message
  assert not (tmp_reg.get_install_dir() / "dep_conflict").exists()

  assert tmp_batch.results[1].ok is True
  assert pymol.cmd.keyword["dep_good_cmd"][0]() == "from_dep"
  assert (tmp_packages / "ok_dep" / "__init__.py").is_file()

  tmp_svc.uninstall_batch(["dep_good"])
  assert not (tmp_packages / "ok_dep" / "__init__.py").exists()
