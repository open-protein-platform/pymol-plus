# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Wheel-only pip dependency installer, constraints, and RECORD cleanup."""

from __future__ import annotations

import csv
import dataclasses
import importlib
import importlib.metadata
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from collections.abc import Mapping
from collections.abc import Sequence

from pymol3._plugins import paths

_NORMALIZE_RE = re.compile(r"[-_.]+")
"""Regex normalizing PEP 503 distribution names."""

_REQ_NAME_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
"""Regex extracting the package name prefix from a pip requirement line."""

_SPEC_CLAUSE_RE = re.compile(
    r"^\s*(==|!=|>=|<=|~=|>|<)\s*([0-9A-Za-z.*_+!-]+)\s*$"
)
"""Regex parsing one PEP 440 version comparison clause."""


class DependencyError(Exception):
  """Raised when installing or removing plugin Python dependencies fails."""


class DependencyConflictError(DependencyError):
  """Raised when a plugin requirement conflicts with a bundled package."""


class DependencyCancelledError(DependencyError):
  """Raised when a running pip dependency install is cancelled."""


@dataclasses.dataclass(frozen=True)
class DependencyInstallResult:
  """Result returned after resolving and installing a plugin's pip packages.

  Attributes:
    installed_distributions: Distributions recorded for the plugin.
    skipped_bundled: Requirements satisfied by packages bundled in the app.
  """

  installed_distributions: tuple[str, ...]
  skipped_bundled: tuple[str, ...]


def normalize_dist_name(name: str) -> str:
  """Normalizes a distribution name according to PEP 503.

  Args:
    name: Raw Python package or distribution name.

  Returns:
    Lowercased name with runs of -, _, and . collapsed to -.
  """
  return _NORMALIZE_RE.sub("-", name.strip()).lower()


def extract_requirement_name(requirement: str) -> str:
  """Extracts the base package name from a pip requirement specifier.

  Args:
    requirement: Pip requirement string (e.g. "scipy>=1.12; python_version").

  Returns:
    Raw package name prefix before extras, operators, or markers.
  """
  tmp_base = requirement.split(";", 1)[0].strip()
  tmp_base = tmp_base.split("@", 1)[0].strip()
  tmp_base = tmp_base.split("[", 1)[0].strip()
  tmp_match = _REQ_NAME_RE.match(tmp_base)
  return tmp_match.group(1) if tmp_match is not None else tmp_base


def _version_tuple(version_str: str) -> tuple[int, ...]:
  """Extracts integer release segments from a version string.

  Args:
    version_str: Version string such as "2.5.4" or "6.9.3rc1".

  Returns:
    Tuple of integer components.
  """
  tmp_core = version_str.strip().split("+", 1)[0]
  return tuple(int(tmp_part) for tmp_part in re.findall(r"\d+", tmp_core))


def _pad_versions(
    left: tuple[int, ...], right: tuple[int, ...]
) -> tuple[tuple[int, ...], tuple[int, ...]]:
  """Right-pads two version integer tuples with zeros to equal length.

  Args:
    left: First version tuple.
    right: Second version tuple.

  Returns:
    Pair of equal-length integer tuples.
  """
  tmp_len = max(len(left), len(right))
  return (
      left + (0,) * (tmp_len - len(left)),
      right + (0,) * (tmp_len - len(right)),
  )


_PY_VERSION_MARKER_RE = re.compile(
    r"""^\s*python_version\s*(==|!=|>=|<=|>|<)\s*['"]([0-9.]+)['"]\s*$"""
)
"""Fallback regex matching simple PEP 508 python_version marker clauses."""

_SYS_PLATFORM_MARKER_RE = re.compile(
    r"""^\s*sys_platform\s*(==|!=)\s*['"]([^'"]+)['"]\s*$"""
)
"""Fallback regex matching simple PEP 508 sys_platform marker clauses."""

_EXTRA_MARKER_RE = re.compile(r"\bextra\s*==")
"""Regex detecting optional extra environment markers in Requires-Dist."""


def _marker_applies(marker_expr: str) -> bool:
  """Evaluates a PEP 508 environment marker string against this Python host.

  Args:
    marker_expr: Marker expression after semicolon in a requirement line.

  Returns:
    True when marker_expr applies on this interpreter with no extras.
  """
  tmp_cleaned = marker_expr.strip()
  if not tmp_cleaned:
    return True
  try:
    tmp_markers_mod = importlib.import_module("packaging.markers")
    return bool(tmp_markers_mod.Marker(tmp_cleaned).evaluate())
  except Exception:
    pass

  if _EXTRA_MARKER_RE.search(tmp_cleaned):
    return False
  tmp_py_match = _PY_VERSION_MARKER_RE.match(tmp_cleaned)
  if tmp_py_match is not None:
    tmp_op, tmp_rhs_str = tmp_py_match.groups()
    tmp_current = sys.version_info[:2]
    tmp_rhs = _pad_versions(
        _version_tuple(tmp_rhs_str), tmp_current
    )[0][:2]
    if tmp_op == "==":
      return tmp_current == tmp_rhs
    if tmp_op == "!=":
      return tmp_current != tmp_rhs
    if tmp_op == ">=":
      return tmp_current >= tmp_rhs
    if tmp_op == "<=":
      return tmp_current <= tmp_rhs
    if tmp_op == ">":
      return tmp_current > tmp_rhs
    if tmp_op == "<":
      return tmp_current < tmp_rhs
  tmp_plat_match = _SYS_PLATFORM_MARKER_RE.match(tmp_cleaned)
  if tmp_plat_match is not None:
    tmp_op, tmp_target_plat = tmp_plat_match.groups()
    if tmp_op == "==":
      return sys.platform == tmp_target_plat
    return sys.platform != tmp_target_plat
  return True


def _version_satisfies(installed_version: str, requirement: str) -> bool:
  """Checks whether installed_version satisfies PEP 440 specifier clauses.

  Args:
    installed_version: Bundled distribution version string.
    requirement: Pip requirement specifier string.

  Returns:
    True when all parsed comparison clauses match installed_version.
  """
  tmp_head = requirement.split(";", 1)[0].strip()
  tmp_name = extract_requirement_name(tmp_head)
  tmp_rest = tmp_head[len(tmp_name) :].strip()
  if tmp_rest.startswith("[") and "]" in tmp_rest:
    tmp_rest = tmp_rest.split("]", 1)[1].strip()
  if not tmp_rest:
    return True

  tmp_inst = _version_tuple(installed_version)
  if not tmp_inst:
    return True

  for tmp_clause in tmp_rest.split(","):
    tmp_clause_clean = tmp_clause.strip()
    if not tmp_clause_clean:
      continue
    tmp_match = _SPEC_CLAUSE_RE.match(tmp_clause_clean)
    if tmp_match is None:
      continue
    tmp_op, tmp_rhs_raw = tmp_match.groups()
    tmp_wildcard = tmp_rhs_raw.endswith(".*")
    tmp_rhs = _version_tuple(
        tmp_rhs_raw[:-2] if tmp_wildcard else tmp_rhs_raw
    )
    if not tmp_rhs:
      continue

    if tmp_op == "==" and tmp_wildcard:
      if tmp_inst[: len(tmp_rhs)] != tmp_rhs:
        return False
      continue
    if tmp_op == "!=" and tmp_wildcard:
      if tmp_inst[: len(tmp_rhs)] == tmp_rhs:
        return False
      continue
    if tmp_op == "~=":
      tmp_floor_pad, tmp_inst_pad = _pad_versions(tmp_rhs, tmp_inst)
      if tmp_inst_pad < tmp_floor_pad:
        return False
      tmp_prefix_len = max(1, len(tmp_rhs) - 1)
      if tmp_inst[:tmp_prefix_len] != tmp_rhs[:tmp_prefix_len]:
        return False
      continue

    tmp_left_pad, tmp_right_pad = _pad_versions(tmp_inst, tmp_rhs)
    if tmp_op == "==" and tmp_left_pad != tmp_right_pad:
      return False
    if tmp_op == "!=" and tmp_left_pad == tmp_right_pad:
      return False
    if tmp_op == ">=" and tmp_left_pad < tmp_right_pad:
      return False
    if tmp_op == "<=" and tmp_left_pad > tmp_right_pad:
      return False
    if tmp_op == ">" and tmp_left_pad <= tmp_right_pad:
      return False
    if tmp_op == "<" and tmp_left_pad >= tmp_right_pad:
      return False
  return True


def filter_requirements(
    requirements: Sequence[str],
    bundled: Mapping[str, str],
) -> list[str]:
  """Separates non-bundled requirements and fails on bundled conflicts.

  Args:
    requirements: Pip requirement specifier strings.
    bundled: Mapping from bundled distribution name to installed version.

  Returns:
    Ordered list of non-bundled requirement specifiers needing installation.

  Raises:
    DependencyConflictError: A requirement conflicts with a bundled package.
  """
  tmp_bundled_map = {
      normalize_dist_name(tmp_name): (tmp_name, tmp_ver)
      for tmp_name, tmp_ver in bundled.items()
  }
  tmp_needed: list[str] = []
  for tmp_raw in requirements:
    tmp_req = tmp_raw.strip()
    if not tmp_req or tmp_req.startswith("#"):
      continue
    if ";" in tmp_req:
      tmp_marker = tmp_req.split(";", 1)[1].strip()
      if tmp_marker and not _marker_applies(tmp_marker):
        continue
    tmp_pkg_norm = normalize_dist_name(extract_requirement_name(tmp_req))
    tmp_entry = tmp_bundled_map.get(tmp_pkg_norm)
    if tmp_entry is None:
      tmp_needed.append(tmp_req)
      continue
    tmp_bundled_name, tmp_bundled_ver = tmp_entry
    if not _version_satisfies(tmp_bundled_ver, tmp_req):
      raise DependencyConflictError(
          f"Requirement {tmp_req!r} conflicts with bundled "
          f"{tmp_bundled_name}=={tmp_bundled_ver}."
      )
  return tmp_needed


def collect_bundled_distributions(
    exclude_dir: pathlib.Path | None = None,
) -> dict[str, str]:
  """Collects installed distribution versions excluding plugin-packages dir.

  Args:
    exclude_dir: Optional user plugin-packages folder to exclude.

  Returns:
    Mapping from distribution Name to version string.
  """
  tmp_excluded: pathlib.Path | None = None
  if exclude_dir is not None:
    try:
      tmp_excluded = exclude_dir.resolve()
    except OSError:
      tmp_excluded = exclude_dir

  tmp_result: dict[str, str] = {}
  for tmp_dist in importlib.metadata.distributions():
    if tmp_excluded is not None:
      try:
        tmp_loc = pathlib.Path(str(tmp_dist.locate_file(""))).resolve()
        if tmp_loc == tmp_excluded or tmp_loc.is_relative_to(tmp_excluded):
          continue
      except OSError:
        pass
    tmp_name = tmp_dist.metadata.get("Name", "").strip()
    tmp_ver = tmp_dist.version.strip()
    if tmp_name and tmp_ver:
      tmp_result[tmp_name] = tmp_ver
  return tmp_result


def write_constraints_file(
    dest_path: pathlib.Path, bundled: Mapping[str, str]
) -> pathlib.Path:
  """Writes pinned pip constraint lines for all bundled distributions.

  Args:
    dest_path: Output constraints text path.
    bundled: Mapping from distribution name to pinned version.

  Returns:
    dest_path.
  """
  dest_path.parent.mkdir(parents=True, exist_ok=True)
  tmp_lines = [
      f"{tmp_name}=={tmp_ver}"
      for tmp_name, tmp_ver in sorted(
          bundled.items(), key=lambda tmp_item: tmp_item[0].lower()
      )
  ]
  dest_path.write_text("\n".join(tmp_lines) + "\n", encoding="utf-8")
  return dest_path


def find_bundle_python() -> pathlib.Path:
  """Finds the app bundle's Python interpreter, else sys.executable.

  Returns:
    Path to runtime Python executable suitable for running -m pip.
  """
  tmp_candidates: list[pathlib.Path] = []
  tmp_root = os.environ.get("PYMOL_APP_ROOT", "").strip()
  if tmp_root:
    tmp_base = pathlib.Path(tmp_root)
    if sys.platform == "win32":
      tmp_candidates.append(tmp_base / "runtime" / "python.exe")
    else:
      tmp_candidates.append(tmp_base / "runtime" / "bin" / "python3")
  tmp_exe_dir = pathlib.Path(sys.executable).resolve().parent
  if sys.platform == "win32":
    tmp_candidates.append(tmp_exe_dir / "runtime" / "python.exe")
  else:
    tmp_candidates.append(tmp_exe_dir / "runtime" / "bin" / "python3")
  for tmp_candidate in tmp_candidates:
    if tmp_candidate.is_file():
      return tmp_candidate
  return pathlib.Path(sys.executable)


def ensure_packages_on_sys_path(
    packages_dir: pathlib.Path | None = None,
) -> pathlib.Path:
  """Appends packages_dir to sys.path after bundled site-packages if needed.

  Args:
    packages_dir: Per-user plugin-packages dir; defaults to
      paths.plugin_packages_dir().

  Returns:
    Target packages directory path.
  """
  tmp_dir = (
      paths.plugin_packages_dir() if packages_dir is None else packages_dir
  )
  tmp_dir_str = str(tmp_dir)
  if tmp_dir.is_dir() and tmp_dir_str not in sys.path:
    sys.path.append(tmp_dir_str)
  return tmp_dir


def _default_pip_runner(
    command: list[str],
    on_wait: Callable[[], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    poll_interval: float = 0.05,
) -> tuple[int, str, str]:
  """Runs pip as a child process while polling for cancellation and events.

  Args:
    command: Full argv list invoking python -m pip.
    on_wait: Optional callback invoked periodically while pip is running.
    cancel_check: Optional predicate; True terminates the child process.
    poll_interval: Seconds between subprocess completion checks.

  Returns:
    (returncode, stdout, stderr).

  Raises:
    DependencyCancelledError: When cancel_check returns True before exit.
  """
  tmp_run_options: dict[str, object] = {}
  if sys.platform == "win32":
    tmp_no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    if tmp_no_window:
      tmp_run_options["creationflags"] = tmp_no_window
  tmp_proc = subprocess.Popen(
      command,
      stdout=subprocess.PIPE,
      stderr=subprocess.PIPE,
      text=True,
      **tmp_run_options,
  )
  tmp_step = max(0.01, float(poll_interval))
  while True:
    if cancel_check is not None and cancel_check():
      tmp_proc.terminate()
      try:
        tmp_proc.communicate(timeout=2.0)
      except subprocess.TimeoutExpired:
        tmp_proc.kill()
        tmp_proc.communicate()
      raise DependencyCancelledError("Dependency installation cancelled.")
    try:
      tmp_out, tmp_error = tmp_proc.communicate(timeout=tmp_step)
      return (tmp_proc.returncode, tmp_out, tmp_error)
    except subprocess.TimeoutExpired:
      if on_wait is not None:
        on_wait()


def _scan_target_distributions(
    target_dir: pathlib.Path,
) -> dict[str, tuple[str, pathlib.Path]]:
  """Indexes distributions currently installed inside target_dir.

  Args:
    target_dir: Plugin packages target directory.

  Returns:
    Mapping from normalized dist name to (canonical_name, dist_info_dir).
  """
  tmp_found: dict[str, tuple[str, pathlib.Path]] = {}
  if not target_dir.is_dir():
    return tmp_found
  for tmp_item in target_dir.iterdir():
    if not (tmp_item.is_dir() and tmp_item.name.endswith(".dist-info")):
      continue
    tmp_meta_file = tmp_item / "METADATA"
    tmp_raw_name = ""
    if tmp_meta_file.is_file():
      for tmp_line in tmp_meta_file.read_text(
          encoding="utf-8", errors="replace"
      ).splitlines():
        if tmp_line.startswith("Name:"):
          tmp_raw_name = tmp_line.split(":", 1)[1].strip()
          break
    if not tmp_raw_name:
      tmp_raw_name = tmp_item.name[: -len(".dist-info")].split("-", 1)[0]
    tmp_found[normalize_dist_name(tmp_raw_name)] = (tmp_raw_name, tmp_item)
  return tmp_found


def _read_dist_requires(metadata_path: pathlib.Path) -> tuple[str, ...]:
  """Reads active normalized dependency names from a METADATA file.

  Args:
    metadata_path: Path to a distribution's METADATA file.

  Returns:
    Tuple of normalized distribution names listed in Requires-Dist headers.
  """
  if not metadata_path.is_file():
    return ()
  tmp_deps: list[str] = []
  for tmp_line in metadata_path.read_text(
      encoding="utf-8", errors="replace"
  ).splitlines():
    if tmp_line == "":
      break
    if not tmp_line.startswith("Requires-Dist:"):
      continue
    tmp_spec = tmp_line.split(":", 1)[1].strip()
    if not tmp_spec:
      continue
    if ";" in tmp_spec:
      tmp_marker = tmp_spec.split(";", 1)[1].strip()
      if tmp_marker and not _marker_applies(tmp_marker):
        continue
    tmp_name = extract_requirement_name(tmp_spec)
    if tmp_name:
      tmp_deps.append(normalize_dist_name(tmp_name))
  return tuple(tmp_deps)


def _collect_recorded_distributions(
    before: Mapping[str, tuple[str, pathlib.Path]],
    after: Mapping[str, tuple[str, pathlib.Path]],
    wanted_norms: set[str],
) -> list[str]:
  """Collects newly installed plus shared transitive distributions for plugin.

  Args:
    before: Distributions present in packages_dir before pip ran.
    after: Distributions present in packages_dir after pip ran.
    wanted_norms: Normalized direct requirement names for this plugin.

  Returns:
    Sorted list of canonical distribution names owed by this plugin.
  """
  tmp_recorded: list[str] = [
      tmp_canon
      for tmp_norm, (tmp_canon, _dir) in after.items()
      if tmp_norm not in before
  ]
  tmp_queue = list(wanted_norms)
  tmp_visited: set[str] = set()
  while tmp_queue:
    tmp_norm = tmp_queue.pop(0)
    if tmp_norm in tmp_visited:
      continue
    tmp_visited.add(tmp_norm)
    tmp_record = after.get(tmp_norm)
    if tmp_record is None:
      continue
    tmp_recorded.append(tmp_record[0])
    for tmp_dep_norm in _read_dist_requires(tmp_record[1] / "METADATA"):
      if tmp_dep_norm in after and tmp_dep_norm not in tmp_visited:
        tmp_queue.append(tmp_dep_norm)
  return sorted(set(tmp_recorded))


def _delete_dist_by_record(
    target_dir: pathlib.Path, dist_info_dir: pathlib.Path
) -> None:
  """Deletes all files recorded inside dist_info_dir/RECORD within target_dir.

  Args:
    target_dir: Isolated packages root directory.
    dist_info_dir: Distribution .dist-info folder inside target_dir.
  """
  tmp_root = target_dir.resolve()
  tmp_record_file = dist_info_dir / "RECORD"
  tmp_parent_dirs: set[pathlib.Path] = set()

  if tmp_record_file.is_file():
    tmp_rel_paths: list[str] = []
    with tmp_record_file.open("r", encoding="utf-8", newline="") as tmp_handle:
      for tmp_row in csv.reader(tmp_handle):
        if tmp_row and tmp_row[0].strip():
          tmp_rel_paths.append(tmp_row[0].strip())
    for tmp_rel in tmp_rel_paths:
      tmp_candidate = (tmp_root / tmp_rel).resolve()
      if not (
          tmp_candidate == tmp_root or tmp_candidate.is_relative_to(tmp_root)
      ):
        continue
      if tmp_candidate.is_file() or tmp_candidate.is_symlink():
        tmp_candidate.unlink(missing_ok=True)
        tmp_parent_dirs.add(tmp_candidate.parent)

  if dist_info_dir.is_dir():
    shutil.rmtree(dist_info_dir, ignore_errors=True)

  for tmp_folder in sorted(
      tmp_parent_dirs, key=lambda tmp_p: len(tmp_p.parts), reverse=True
  ):
    tmp_cursor = tmp_folder
    while tmp_cursor != tmp_root and tmp_cursor.is_relative_to(tmp_root):
      if tmp_cursor.is_dir():
        try:
          tmp_cursor.rmdir()
        except OSError:
          break
      tmp_cursor = tmp_cursor.parent


class DependencyInstaller:
  """Manages isolated wheel-only pip dependencies and shared RECORD cleanup."""

  def __init__(
      self,
      packages_dir: pathlib.Path | None = None,
      state_path: pathlib.Path | None = None,
      bundled_getter: Callable[[], Mapping[str, str]] | None = None,
      pip_runner: Callable[[list[str]], tuple[int, str, str]] | None = None,
      python_executable: pathlib.Path | None = None,
  ) -> None:
    """Initializes dependency storage paths and pip runner hooks.

    Args:
      packages_dir: Target folder for plugin pip wheels; defaults to
        paths.plugin_packages_dir().
      state_path: JSON tracking which plugin uses which distribution; defaults
        to <packages_dir.parent>/plugin_dependencies.json.
      bundled_getter: Optional override returning bundled package versions.
      pip_runner: Optional subprocess runner for tests.
      python_executable: Optional interpreter path for invoking -m pip.
    """
    self._packages_dir = (
        paths.plugin_packages_dir() if packages_dir is None else packages_dir
    )
    """Isolated target site-packages folder for plugin wheels."""
    self._state_path = (
        self._packages_dir.parent / "plugin_dependencies.json"
        if state_path is None
        else state_path
    )
    """JSON mapping plugin names to installed distribution names."""
    self._bundled_getter = bundled_getter
    """Optional custom bundled-distribution provider."""
    self._pip_runner = (
        _default_pip_runner if pip_runner is None else pip_runner
    )
    """Subprocess executor for pip install commands."""
    self._python_executable = python_executable
    """Optional override for interpreter executing -m pip."""

  @property
  def packages_dir(self) -> pathlib.Path:
    """Target directory where plugin wheels are installed."""
    return self._packages_dir

  def _load_state(self) -> dict[str, list[str]]:
    """Loads plugin-to-distributions mapping from disk.

    Returns:
      Dictionary mapping plugin name to list of distribution names.
    """
    if not self._state_path.is_file():
      return {}
    try:
      tmp_raw = json.loads(self._state_path.read_text(encoding="utf-8"))
      if not isinstance(tmp_raw, dict):
        return {}
      return {
          str(tmp_key): [str(tmp_item) for tmp_item in tmp_value]
          for tmp_key, tmp_value in tmp_raw.items()
          if isinstance(tmp_value, list)
      }
    except (OSError, ValueError):
      return {}

  def _save_state(self, mapping: Mapping[str, list[str]]) -> None:
    """Atomically writes plugin-to-distributions mapping to disk.

    Args:
      mapping: Plugin dependency tracking dictionary.
    """
    self._state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_fd, tmp_name = tempfile.mkstemp(
        dir=str(self._state_path.parent),
        prefix=".tmp_deps_",
        suffix=".json",
    )
    tmp_path = pathlib.Path(tmp_name)
    try:
      with os.fdopen(tmp_fd, "w", encoding="utf-8") as tmp_handle:
        json.dump(dict(mapping), tmp_handle, indent=2, sort_keys=True)
        tmp_handle.write("\n")
      os.replace(tmp_path, self._state_path)
    finally:
      if tmp_path.exists():
        tmp_path.unlink(missing_ok=True)

  def install_for_plugin(
      self,
      plugin_name: str,
      requirements: Sequence[str],
      on_wait: Callable[[], None] | None = None,
      cancel_check: Callable[[], bool] | None = None,
  ) -> DependencyInstallResult:
    """Installs missing wheel-only requirements for plugin_name.

    Args:
      plugin_name: Installing plugin name.
      requirements: Pip requirement lines declared by plugin or catalog.
      on_wait: Optional callback invoked periodically while pip runs.
      cancel_check: Optional predicate; True cancels dependency install.

    Returns:
      DependencyInstallResult naming recorded dists and skipped bundled ones.

    Raises:
      DependencyCancelledError: Cancelled via cancel_check before completion.
      DependencyConflictError: Requirement conflicts with a bundled package.
      DependencyError: pip fails to resolve or install binary wheels.
    """
    if cancel_check is not None and cancel_check():
      raise DependencyCancelledError("Dependency installation cancelled.")
    tmp_reqs = [
        tmp_requirement.strip()
        for tmp_requirement in requirements
        if tmp_requirement.strip()
    ]
    if not tmp_reqs:
      return DependencyInstallResult((), ())

    tmp_bundled = (
        dict(self._bundled_getter())
        if self._bundled_getter is not None
        else collect_bundled_distributions(exclude_dir=self._packages_dir)
    )
    tmp_needed = filter_requirements(tmp_reqs, tmp_bundled)
    tmp_skipped = tuple(
        tmp_requirement
        for tmp_requirement in tmp_reqs
        if tmp_requirement not in set(tmp_needed)
    )
    if not tmp_needed:
      return DependencyInstallResult((), tmp_skipped)

    self._packages_dir.mkdir(parents=True, exist_ok=True)
    tmp_before = _scan_target_distributions(self._packages_dir)

    with tempfile.TemporaryDirectory(
        prefix="pymol3_pip_constraints_"
    ) as tmp_workdir:
      tmp_constraints = write_constraints_file(
          pathlib.Path(tmp_workdir) / "constraints.txt", tmp_bundled
      )
      tmp_python = self._python_executable or find_bundle_python()
      tmp_cmd = [
          str(tmp_python),
          "-m",
          "pip",
          "install",
          "--disable-pip-version-check",
          "--no-input",
          "--target",
          str(self._packages_dir),
          "--constraint",
          str(tmp_constraints),
          "--only-binary=:all:",
          *tmp_needed,
      ]
      if self._pip_runner is _default_pip_runner:
        tmp_code, tmp_out, tmp_error = _default_pip_runner(
            tmp_cmd, on_wait=on_wait, cancel_check=cancel_check
        )
      else:
        tmp_code, tmp_out, tmp_error = self._pip_runner(tmp_cmd)
        if on_wait is not None:
          on_wait()
        if cancel_check is not None and cancel_check():
          raise DependencyCancelledError(
              "Dependency installation cancelled."
          )
      if tmp_code != 0:
        tmp_detail = (tmp_error or tmp_out or "pip install failed").strip()
        raise DependencyError(tmp_detail)

    tmp_after = _scan_target_distributions(self._packages_dir)
    tmp_wanted_norms = {
        normalize_dist_name(extract_requirement_name(tmp_req))
        for tmp_req in tmp_needed
    }
    tmp_recorded = _collect_recorded_distributions(
        tmp_before, tmp_after, tmp_wanted_norms
    )

    tmp_state = self._load_state()
    tmp_state[plugin_name] = tmp_recorded
    self._save_state(tmp_state)
    ensure_packages_on_sys_path(self._packages_dir)
    importlib.invalidate_caches()
    return DependencyInstallResult(
        installed_distributions=tuple(tmp_state[plugin_name]),
        skipped_bundled=tmp_skipped,
    )

  def cleanup_for_plugin(self, plugin_name: str) -> list[str]:
    """Removes orphaned pip distributions no longer needed by other plugins.

    Args:
      plugin_name: Uninstalled plugin name.

    Returns:
      Sorted list of removed distribution names.
    """
    tmp_state = self._load_state()
    tmp_owned = tmp_state.pop(plugin_name, None)
    if tmp_owned is None:
      return []

    tmp_still_needed = {
        normalize_dist_name(tmp_dist)
        for tmp_dists in tmp_state.values()
        for tmp_dist in tmp_dists
    }
    tmp_installed = _scan_target_distributions(self._packages_dir)
    tmp_removed: list[str] = []
    for tmp_dist in sorted(set(tmp_owned)):
      tmp_norm = normalize_dist_name(tmp_dist)
      if tmp_norm in tmp_still_needed:
        continue
      tmp_dist_record = tmp_installed.get(tmp_norm)
      if tmp_dist_record is not None:
        _delete_dist_by_record(self._packages_dir, tmp_dist_record[1])
        tmp_removed.append(tmp_dist_record[0])

    self._save_state(tmp_state)
    importlib.invalidate_caches()
    return sorted(tmp_removed)
