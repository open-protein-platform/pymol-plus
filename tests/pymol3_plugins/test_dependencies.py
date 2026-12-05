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


def test_default_pip_runner_polls_on_wait_and_cancels_cleanly() -> None:
  """Verifies _default_pip_runner pumps on_wait and terminates on cancel."""
  tmp_wait_count = [0]

  def _on_wait() -> None:
    """Counts event-pump wakeups during child subprocess execution."""
    tmp_wait_count[0] += 1

  tmp_code, tmp_out, tmp_error = dependencies._default_pip_runner(
      [sys.executable, "-c", "import time, sys; time.sleep(0.18); print('ok')"],
      on_wait=_on_wait,
      poll_interval=0.02,
  )
  assert tmp_code == 0
  assert "ok" in tmp_out
  assert tmp_error == ""
  assert tmp_wait_count[0] >= 2

  tmp_polls = [0]

  def _cancel_after_two() -> bool:
    """Requests cancellation after two polling ticks.

    Returns:
      True once two polling cycles have elapsed.
    """
    tmp_polls[0] += 1
    return tmp_polls[0] > 2

  with pytest.raises(dependencies.DependencyCancelledError):
    dependencies._default_pip_runner(
        [sys.executable, "-c", "import time; time.sleep(5.0)"],
        on_wait=_on_wait,
        cancel_check=_cancel_after_two,
        poll_interval=0.02,
    )


def test_service_rolls_back_and_marks_cancelled_during_dep_install(
    isolated_plugin_gui: dict[str, object],
    tmp_path: pathlib.Path,
) -> None:
  """Cancelling mid-dependency rolls back copied files and stops the batch.

  Args:
    isolated_plugin_gui: Isolated Qt + PyMOL plugin fixture.
    tmp_path: Pytest temporary directory.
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

  tmp_plugin_dir = tmp_path / "cancel_dep"
  tmp_plugin_dir.mkdir()
  (tmp_plugin_dir / "requirements.txt").write_text(
      "ok_dep>=1.0\n", encoding="utf-8"
  )
  (tmp_plugin_dir / "__init__.py").write_text(
      "def __init_plugin__(app=None):\n  pass\n", encoding="utf-8"
  )

  tmp_stages: list[tuple[str, str]] = []
  tmp_should_cancel = [False]

  def _on_progress(_idx: int, _total: int, name: str, status: str) -> None:
    """Records progress stages and requests cancel on dependency step.

    Args:
      _idx: Batch item index (unused).
      _total: Batch item count (unused).
      name: Plugin name.
      status: Stage identifier.
    """
    tmp_stages.append((name, status))
    if status == "dependencies":
      tmp_should_cancel[0] = True

  tmp_plan = tmp_svc.plan_install([tmp_plugin_dir])
  tmp_batch = tmp_svc.execute_install(
      tmp_plan,
      on_progress=_on_progress,
      cancel_check=lambda: tmp_should_cancel[0],
  )
  assert tmp_batch.cancelled is True
  assert tmp_batch.results == ()
  assert ("cancel_dep", "dependencies") in tmp_stages
  assert not (tmp_reg.get_install_dir() / "cancel_dep").exists()


def test_shared_transitive_dependency_and_environment_markers(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
  """Keeps shared transitive wheels across plugins and evaluates markers.

  Args:
    tmp_path: Pytest temporary directory.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_bundled = {"numpy": "2.5.4"}
  assert (
      dependencies.filter_requirements(
          ['numpy<2.0; python_version < "3.0"'], tmp_bundled
      )
      == []
  )
  with pytest.raises(dependencies.DependencyConflictError):
    dependencies.filter_requirements(
        ['numpy<2.0; python_version >= "3.0"'], tmp_bundled
    )

  tmp_wheelhouse = tmp_path / "wheels"

  def _build_wheel_with_requires(
      dist_name: str,
      version: str,
      module_files: dict[str, bytes],
      requires_dist: tuple[str, ...] = (),
  ) -> pathlib.Path:
    """Creates a pure wheel recording Requires-Dist metadata headers.

    Args:
      dist_name: Distribution name.
      version: Version string.
      module_files: Relative module paths to file bytes.
      requires_dist: Optional Requires-Dist lines to include in METADATA.

    Returns:
      Generated wheel archive path.
    """
    tmp_wheelhouse.mkdir(parents=True, exist_ok=True)
    tmp_dist_info = f"{dist_name}-{version}.dist-info"
    tmp_meta_lines = [
        "Metadata-Version: 2.1",
        f"Name: {dist_name}",
        f"Version: {version}",
        *[f"Requires-Dist: {tmp_req}" for tmp_req in requires_dist],
    ]
    tmp_files = dict(module_files)
    tmp_files[f"{tmp_dist_info}/METADATA"] = (
        "\n".join(tmp_meta_lines) + "\n"
    ).encode("utf-8")
    tmp_files[f"{tmp_dist_info}/WHEEL"] = (
        b"Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\n"
        b"Tag: py3-none-any\n"
    )
    tmp_rows = [
        _record_line(tmp_rel, tmp_data)
        for tmp_rel, tmp_data in tmp_files.items()
    ]
    tmp_record = f"{tmp_dist_info}/RECORD"
    tmp_rows.append(f"{tmp_record},,")
    tmp_files[tmp_record] = ("\n".join(tmp_rows) + "\n").encode("utf-8")
    tmp_whl = tmp_wheelhouse / f"{dist_name}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(tmp_whl, "w") as tmp_zf:
      for tmp_rel, tmp_data in tmp_files.items():
        tmp_zf.writestr(tmp_rel, tmp_data)
    return tmp_whl

  _build_wheel_with_requires(
      "shared_dep",
      "1.0.0",
      {"shared_dep/__init__.py": b"SHARED = 1\n"},
  )
  _build_wheel_with_requires(
      "pkg_a",
      "1.0.0",
      {"pkg_a/__init__.py": b"A = 1\n"},
      requires_dist=("shared_dep>=1.0",),
  )
  _build_wheel_with_requires(
      "pkg_b",
      "1.0.0",
      {"pkg_b/__init__.py": b"B = 1\n"},
      requires_dist=(
          "shared_dep>=1.0",
          "optional_only>=1.0; extra == 'dev'",
      ),
  )

  def _transitive_runner(command: list[str]) -> tuple[int, str, str]:
    """Extracts requested wheels plus shared_dep into --target cleanly.

    Args:
      command: Pip invocation argv list.

    Returns:
      (returncode, stdout, stderr).
    """
    tmp_target = pathlib.Path(command[command.index("--target") + 1])
    tmp_target.mkdir(parents=True, exist_ok=True)
    tmp_base_runner = _offline_wheel_runner(tmp_wheelhouse)
    tmp_code, tmp_out, tmp_error = tmp_base_runner(command)
    if tmp_code != 0:
      return tmp_code, tmp_out, tmp_error
    if not (tmp_target / "shared_dep").exists():
      tmp_shared_whl = tmp_wheelhouse / "shared_dep-1.0.0-py3-none-any.whl"
      with zipfile.ZipFile(tmp_shared_whl, "r") as tmp_zf:
        tmp_zf.extractall(tmp_target)
    return 0, "Successfully installed", ""

  tmp_packages = tmp_path / "plugin-packages" / "py3.13"
  tmp_state = tmp_path / "plugin_dependencies.json"
  monkeypatch.setattr(sys, "path", list(sys.path))

  tmp_installer = dependencies.DependencyInstaller(
      packages_dir=tmp_packages,
      state_path=tmp_state,
      bundled_getter=lambda: tmp_bundled,
      pip_runner=_transitive_runner,
  )
  tmp_res_a = tmp_installer.install_for_plugin("plug_a", ["pkg_a>=1.0"])
  assert "shared_dep" in tmp_res_a.installed_distributions
  tmp_res_b = tmp_installer.install_for_plugin("plug_b", ["pkg_b>=1.0"])
  assert "shared_dep" in tmp_res_b.installed_distributions

  tmp_installer.cleanup_for_plugin("plug_a")
  assert not (tmp_packages / "pkg_a" / "__init__.py").exists()
  assert (tmp_packages / "shared_dep" / "__init__.py").is_file()

  tmp_installer.cleanup_for_plugin("plug_b")
  assert not (tmp_packages / "shared_dep" / "__init__.py").exists()


def test_delete_dist_by_record_closes_record_before_unlinking(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
  """Closes dist-info RECORD handle before unlinking files listed in it.

  Args:
    tmp_path: Pytest temporary directory.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_target = tmp_path / "plugin-packages" / "py3.13"
  tmp_pkg_dir = tmp_target / "demo_pkg"
  tmp_dist_info = tmp_target / "demo_pkg-1.0.0.dist-info"
  tmp_pkg_dir.mkdir(parents=True)
  tmp_dist_info.mkdir(parents=True)
  (tmp_pkg_dir / "__init__.py").write_text("VALUE = 1\n", encoding="utf-8")
  tmp_record_file = tmp_dist_info / "RECORD"
  tmp_record_file.write_text(
      "demo_pkg/__init__.py,,\n"
      "demo_pkg-1.0.0.dist-info/RECORD,,\n",
      encoding="utf-8",
  )

  tmp_orig_open = pathlib.Path.open
  tmp_orig_unlink = pathlib.Path.unlink
  tmp_opened_records: list[object] = []

  def _tracking_open(self: pathlib.Path, *args: object, **kwargs: object):
    """Tracks opened handle when reading the target RECORD file.

    Args:
      self: Path instance being opened.
      *args: Positional arguments forwarded to Path.open.
      **kwargs: Keyword arguments forwarded to Path.open.

    Returns:
      Opened file object.
    """
    tmp_handle = tmp_orig_open(self, *args, **kwargs)
    if self == tmp_record_file:
      tmp_opened_records.append(tmp_handle)
    return tmp_handle

  def _checked_unlink(
      self: pathlib.Path, *args: object, **kwargs: object
  ) -> None:
    """Rejects unlinking RECORD while its file handle remains open.

    Args:
      self: Path instance being unlinked.
      *args: Positional arguments forwarded to Path.unlink.
      **kwargs: Keyword arguments forwarded to Path.unlink.

    Raises:
      PermissionError: When a handle to self is still open, mimicking Win32.
    """
    if self == tmp_record_file and any(
        not getattr(tmp_handle, "closed", True)
        for tmp_handle in tmp_opened_records
    ):
      raise PermissionError("RECORD handle still open during unlink")
    tmp_orig_unlink(self, *args, **kwargs)

  monkeypatch.setattr(pathlib.Path, "open", _tracking_open)
  monkeypatch.setattr(pathlib.Path, "unlink", _checked_unlink)

  dependencies._delete_dist_by_record(tmp_target, tmp_dist_info)
  assert len(tmp_opened_records) == 1
  assert not (tmp_pkg_dir / "__init__.py").exists()
  assert not tmp_dist_info.exists()
