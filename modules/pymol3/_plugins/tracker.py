# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Runtime plugin load tracker and restart-free uninstaller."""

from __future__ import annotations

import dataclasses
import functools
import importlib
import os
import pathlib
import shutil
import sys
from collections.abc import Callable

import pymol.cmd
import pymol.gui
import pymol.plugins
from pmg_tk import startup
from pymol3 import ui
from pymol3._plugins import paths
from pymol3._plugins import registry

_NATIVE_SUFFIXES = (".so", ".pyd", ".dylib")
"""File suffixes identifying compiled C extensions CPython cannot unload."""


@dataclasses.dataclass
class TrackedPluginState:
  """Runtime side effects recorded while a plugin loads.

  Attributes:
    name: Plugin name.
    mod_name: Fully qualified module name under pmg_tk.startup.
    filename: Plugin entry file path on disk.
    plugin_qt_actions: Actions added directly to menudict['PluginQt'].
    plugin_legacy_actions: Actions added directly to menudict['Plugin'].
    added_menudict_keys: Cascade menu keys added to window.menudict.
    other_menu_additions: Non-Plugin menu names mutated during load.
    commands: Command names registered via cmd.extend.
    auto_arg_entries: (slot_index, cmd_name) entries added to auto_arg.
    dock_panel_ids: pymol3.ui dock panel IDs created during load.
    modules: Module names added to sys.modules by this plugin.
    native_extensions: Loaded plugin modules backed by native binaries.
    key_bindings_added: True if cmd.set_key ran during load.
    load_error: Error text if loading failed.
  """

  name: str
  mod_name: str
  filename: str
  plugin_qt_actions: list[object] = dataclasses.field(default_factory=list)
  plugin_legacy_actions: list[object] = dataclasses.field(default_factory=list)
  added_menudict_keys: list[str] = dataclasses.field(default_factory=list)
  other_menu_additions: list[str] = dataclasses.field(default_factory=list)
  commands: list[str] = dataclasses.field(default_factory=list)
  auto_arg_entries: list[tuple[int, str]] = dataclasses.field(
      default_factory=list
  )
  dock_panel_ids: list[str] = dataclasses.field(default_factory=list)
  modules: list[str] = dataclasses.field(default_factory=list)
  native_extensions: list[str] = dataclasses.field(default_factory=list)
  key_bindings_added: bool = False
  load_error: str | None = None


@dataclasses.dataclass(frozen=True)
class UninstallResult:
  """Outcome of uninstalling a single plugin.

  Attributes:
    name: Plugin name.
    removed: True when the plugin was unregistered and removed (or queued).
    restart_required: True when leftover state requires an app restart.
    restart_reasons: Human-readable reasons why a restart is needed.
    error: Optional fatal error message when removal aborted.
  """

  name: str
  removed: bool
  restart_required: bool
  restart_reasons: tuple[str, ...] = ()
  error: str | None = None


def _get_window() -> object | None:
  """Returns PyMOL's main Qt window when available, else None.

  Returns:
    Main window object or None.
  """
  try:
    return pymol.gui.get_qtwindow()
  except Exception:
    return None


def _menu_snapshot(
    window: object | None,
) -> tuple[dict[str, list[object]], set[str]]:
  """Captures current action lists per menu and known menudict keys.

  Args:
    window: PyMOL's main window or None.

  Returns:
    (actions_by_menu_name, menudict_keys).
  """
  tmp_menudict = getattr(window, "menudict", None)
  if not isinstance(tmp_menudict, dict):
    return {}, set()
  tmp_actions: dict[str, list[object]] = {}
  for tmp_key, tmp_menu in tmp_menudict.items():
    tmp_getter = getattr(tmp_menu, "actions", None)
    if callable(tmp_getter):
      tmp_actions[str(tmp_key)] = list(tmp_getter())
  return tmp_actions, set(tmp_menudict.keys())


def _auto_arg_snapshot() -> dict[int, set[str]]:
  """Captures current command keys in pymol.cmd.auto_arg.

  Returns:
    Mapping from positional argument index to registered command names.
  """
  tmp_snapshot: dict[int, set[str]] = {}
  for tmp_index, tmp_slot in enumerate(pymol.cmd.auto_arg):
    if isinstance(tmp_slot, dict):
      tmp_snapshot[tmp_index] = set(tmp_slot.keys())
  return tmp_snapshot


def _dock_panel_ids(window: object | None) -> set[str]:
  """Returns active pymol3.ui panel IDs attached to window.

  Args:
    window: PyMOL's main window or None.

  Returns:
    Set of registered dock panel identifiers.
  """
  if window is None:
    return set()
  tmp_reg = getattr(window, ui._REGISTRY_ATTRIBUTE, None)
  if isinstance(tmp_reg, dict):
    return set(tmp_reg.keys())
  return set()


def _is_under_plugin_path(
    module: object, plugin_root: pathlib.Path, is_package: bool
) -> bool:
  """Checks whether module.__file__ resides inside plugin_root.

  Args:
    module: Imported module object.
    plugin_root: Plugin directory (if package) or .py file path.
    is_package: True when the plugin is a package folder.

  Returns:
    True when the module file matches the plugin's location on disk.
  """
  tmp_file = getattr(module, "__file__", None)
  if not isinstance(tmp_file, str) or not tmp_file:
    return False
  try:
    tmp_resolved = pathlib.Path(tmp_file).resolve()
    tmp_root = plugin_root.resolve()
  except OSError:
    return False
  if is_package:
    return tmp_resolved == tmp_root or tmp_resolved.is_relative_to(tmp_root)
  return tmp_resolved == tmp_root


def _is_native_module(module: object) -> bool:
  """Tells whether module is backed by a compiled native extension.

  Args:
    module: Imported module object.

  Returns:
    True when __file__ ends with .so, .pyd, or .dylib.
  """
  tmp_file = getattr(module, "__file__", None)
  if not isinstance(tmp_file, str):
    return False
  return tmp_file.lower().endswith(_NATIVE_SUFFIXES)


def _rebuild_shortcut(shortcut: object, removed: set[str]) -> None:
  """Removes removed keywords from a PyMOL Shortcut safely.

  Upstream Shortcut.__delitem__ calls self.rebuild() with no arguments,
  wiping every keyword. Rebuilding with the filtered list keeps PyMOL's own
  commands intact.

  Args:
    shortcut: pymol.shortcut.Shortcut instance.
    removed: Command names to drop.
  """
  tmp_keywords = getattr(shortcut, "keywords", None)
  tmp_rebuild = getattr(shortcut, "rebuild", None)
  if not isinstance(tmp_keywords, list) or not callable(tmp_rebuild):
    return
  tmp_remaining = [
      tmp_word for tmp_word in tmp_keywords if tmp_word not in removed
  ]
  if len(tmp_remaining) != len(tmp_keywords):
    tmp_rebuild(tmp_remaining)


def _clear_plugin_bytecode(filename: str) -> None:
  """Removes compiled bytecode files for a plugin before reload or uninstall.

  Args:
    filename: Entry file path (.../foo.py or .../foo/__init__.py).
  """
  if not filename:
    return
  tmp_path = pathlib.Path(filename)
  try:
    if tmp_path.name == "__init__.py":
      if tmp_path.parent.is_dir():
        for tmp_pycache in tmp_path.parent.rglob("__pycache__"):
          if tmp_pycache.is_dir():
            shutil.rmtree(tmp_pycache, ignore_errors=True)
      return
    for tmp_suffix in ("o", "c"):
      tmp_candidate = pathlib.Path(f"{filename}{tmp_suffix}")
      tmp_candidate.unlink(missing_ok=True)
    tmp_pycache = tmp_path.parent / "__pycache__"
    if tmp_pycache.is_dir():
      for tmp_pyc in tmp_pycache.glob(f"{tmp_path.stem}.*.pyc"):
        tmp_pyc.unlink(missing_ok=True)
  except OSError:
    pass


def _delete_plugin_files(filename: str) -> bool:
  """Deletes a single-file or package plugin from disk.

  Args:
    filename: Entry file path (.../foo.py or .../foo/__init__.py).

  Returns:
    True when deletion succeeded, False if an OSError left files behind.
  """
  tmp_path = pathlib.Path(filename)
  _clear_plugin_bytecode(filename)
  try:
    if tmp_path.name == "__init__.py":
      if tmp_path.parent.exists():
        shutil.rmtree(tmp_path.parent)
      return True
    if tmp_path.exists() or tmp_path.is_symlink():
      tmp_path.unlink()
    return True
  except OSError:
    return False


def _belongs_to_modules(
    obj: object, plugin_modules: set[str]
) -> bool:
  """Checks whether obj's class originates from plugin_modules.

  Args:
    obj: Python object or Qt widget.
    plugin_modules: Tracked module names belonging to the plugin.

  Returns:
    True if type(obj).__module__ matches any plugin module.
  """
  tmp_cls_mod = getattr(type(obj), "__module__", "")
  return tmp_cls_mod in plugin_modules or any(
      tmp_cls_mod.startswith(f"{tmp_mod}.") for tmp_mod in plugin_modules
  )


class PluginTracker:
  """Tracks plugin load side effects and performs restart-free uninstall."""

  def __init__(self) -> None:
    """Initializes empty tracking tables and hook references."""
    self._states: dict[str, TrackedPluginState] = {}
    """Recorded load side effects keyed by plugin name."""
    self._registry: registry.PluginRegistry | None = None
    """Optional registry used for startup paths and deferred cleanup."""
    self._orig_load: Callable[..., object] | None = None
    """Original PluginInfo.load method before wrapping."""
    self._orig_find_plugins: Callable[..., dict[str, str]] | None = None
    """Original pymol.plugins.findPlugins before wrapping."""
    self._orig_pref_save: Callable[..., object] | None = None
    """Original pymol.plugins.pref_save before wrapping."""
    self._installed = False
    """Whether runtime hooks are currently active."""

  def get_state(self, name: str) -> TrackedPluginState | None:
    """Returns tracked runtime state for name, or None if untracked.

    Args:
      name: Plugin name.

    Returns:
      TrackedPluginState or None.
    """
    return self._states.get(name)

  def install_hooks(
      self, plugin_registry: registry.PluginRegistry | None = None
  ) -> None:
    """Installs runtime wrappers on pymol.plugins idempotently.

    Args:
      plugin_registry: Optional registry instance; defaults to
        registry.PluginRegistry().
    """
    self._registry = (
        registry.PluginRegistry()
        if plugin_registry is None
        else plugin_registry
    )
    if self._installed:
      return
    self._orig_load = pymol.plugins.PluginInfo.load
    self._orig_find_plugins = pymol.plugins.findPlugins
    self._orig_pref_save = pymol.plugins.pref_save
    tmp_tracker = self

    @functools.wraps(self._orig_load)
    def _wrapped_load(
        info: pymol.plugins.PluginInfo, pmgapp=None, force: int = 0
    ) -> bool:
      """Tracks menu, command, dock, key, and module changes during load.

      Args:
        info: Plugin info instance being loaded.
        pmgapp: Optional PMGApp instance.
        force: Reload flag forwarded to PluginInfo.load.

      Returns:
        True when loading succeeded.
      """
      return tmp_tracker._tracked_load(info, pmgapp=pmgapp, force=force)

    @functools.wraps(self._orig_find_plugins)
    def _wrapped_find_plugins(
        plugin_paths: list[str],
    ) -> dict[str, str]:
      """Ensures PyMOL+'s private dir is scanned after rc-file execution.

      Args:
        plugin_paths: Startup directories scanned for plugins.

      Returns:
        Mapping from plugin name to entry file path.
      """
      return tmp_tracker._wrapped_find_plugins(plugin_paths)

    @functools.wraps(self._orig_pref_save)
    def _wrapped_pref_save(
        filename: str | None = None, quiet: int = 1
    ) -> object:
      """Strips PyMOL+'s private dir when writing ~/.pymolpluginsrc.py.

      Args:
        filename: Optional target rc file path.
        quiet: Whether to suppress confirmation output.

      Returns:
        Result from the wrapped pref_save function.
      """
      return tmp_tracker._safe_pref_save(filename=filename, quiet=quiet)

    pymol.plugins.PluginInfo.load = _wrapped_load
    pymol.plugins.findPlugins = _wrapped_find_plugins
    pymol.plugins.pref_save = _wrapped_pref_save
    self._installed = True

  def uninstall_hooks(self) -> None:
    """Restores original pymol.plugins functions (used in tests)."""
    if not self._installed:
      return
    if self._orig_load is not None:
      pymol.plugins.PluginInfo.load = self._orig_load
    if self._orig_find_plugins is not None:
      pymol.plugins.findPlugins = self._orig_find_plugins
    if self._orig_pref_save is not None:
      pymol.plugins.pref_save = self._orig_pref_save
    self._installed = False

  def ensure_private_startup_path(self) -> pathlib.Path | None:
    """Flushes deferred deletions and adds PyMOL+'s plugins dir to startup.

    Returns:
      Configured PyMOL+ install directory, or None when no registry is set.
    """
    if self._registry is None:
      return None
    self._registry.flush_deferred_deletions()
    tmp_install_dir = self._registry.get_install_dir()
    tmp_install_str = str(tmp_install_dir)
    if tmp_install_str not in startup.__path__:
      tmp_insert_at = max(
          0, len(startup.__path__) - pymol.plugins.N_NON_USER_PATHS
      )
      startup.__path__.insert(tmp_insert_at, tmp_install_str)
    tmp_data = self._registry.load()
    for tmp_name, tmp_flag in tmp_data.autoload_overrides.items():
      pymol.plugins.autoload[tmp_name] = tmp_flag
    return tmp_install_dir

  def _wrapped_find_plugins(self, plugin_paths: list[str]) -> dict[str, str]:
    """Injects PyMOL+'s private plugin dir before scanning plugin_paths.

    Args:
      plugin_paths: Candidate startup directories passed to findPlugins.

    Returns:
      Mapping from plugin names to entry filenames.
    """
    assert self._orig_find_plugins is not None
    tmp_install_dir = self.ensure_private_startup_path()
    tmp_scan_paths = list(plugin_paths)
    if tmp_install_dir is not None:
      tmp_install_str = str(tmp_install_dir)
      if tmp_install_str not in tmp_scan_paths:
        tmp_insert_at = max(
            0, len(tmp_scan_paths) - pymol.plugins.N_NON_USER_PATHS
        )
        tmp_scan_paths.insert(tmp_insert_at, tmp_install_str)
    return self._orig_find_plugins(tmp_scan_paths)

  def _safe_pref_save(
      self, filename: str | None = None, quiet: int = 1
  ) -> object:
    """Writes ~/.pymolpluginsrc.py without leaking PyMOL+'s private dir.

    Args:
      filename: Optional destination rc file path.
      quiet: Whether to suppress confirmation output.

    Returns:
      Return value of the wrapped pref_save.
    """
    assert self._orig_pref_save is not None
    tmp_target = (
        pymol.plugins.PYMOLPLUGINSRC if filename is None else filename
    )
    if self._registry is None:
      return self._orig_pref_save(tmp_target, quiet=quiet)

    tmp_private = str(self._registry.get_install_dir())
    if paths.is_shared_pymol_dir(pathlib.Path(tmp_private)):
      return self._orig_pref_save(tmp_target, quiet=quiet)

    tmp_orig_user_paths = list(pymol.plugins.get_startup_path(True))
    tmp_filtered = [
        tmp_path for tmp_path in tmp_orig_user_paths if tmp_path != tmp_private
    ]
    tmp_orig_autoload = dict(pymol.plugins.autoload)
    tmp_private_names = set(self._registry.load().autoload_overrides.keys())
    try:
      startup.__path__[: -pymol.plugins.N_NON_USER_PATHS] = tmp_filtered
      for tmp_name in tmp_private_names:
        pymol.plugins.autoload.pop(tmp_name, None)
      return self._orig_pref_save(tmp_target, quiet=quiet)
    finally:
      startup.__path__[: -pymol.plugins.N_NON_USER_PATHS] = tmp_orig_user_paths
      pymol.plugins.autoload.clear()
      pymol.plugins.autoload.update(tmp_orig_autoload)

  def _tracked_load(
      self,
      info: pymol.plugins.PluginInfo,
      pmgapp=None,
      force: int = 0,
  ) -> bool:
    """Runs PluginInfo.load while recording all added runtime state.

    Args:
      info: Target PluginInfo instance.
      pmgapp: Optional PMGApp argument passed to PluginInfo.load.
      force: Reload flag passed to PluginInfo.load.

    Returns:
      True when loading succeeded, False otherwise.
    """
    assert self._orig_load is not None
    tmp_window = _get_window()
    tmp_menus_before, tmp_keys_before = _menu_snapshot(tmp_window)
    tmp_cmds_before = set(pymol.cmd.keyword.keys())
    tmp_auto_before = _auto_arg_snapshot()
    tmp_docks_before = _dock_panel_ids(tmp_window)
    tmp_modules_before = set(sys.modules.keys())

    tmp_key_flag = [False]
    tmp_orig_set_key = getattr(pymol.cmd, "set_key", None)

    def _wrapped_set_key(*args, **kwargs):
      """Flags key-binding mutations performed during plugin load.

      Args:
        *args: Positional arguments forwarded to cmd.set_key.
        **kwargs: Keyword arguments forwarded to cmd.set_key.

      Returns:
        Result from the wrapped cmd.set_key.
      """
      tmp_key_flag[0] = True
      assert tmp_orig_set_key is not None
      return tmp_orig_set_key(*args, **kwargs)

    if callable(tmp_orig_set_key):
      pymol.cmd.set_key = _wrapped_set_key

    tmp_error: str | None = None
    tmp_ok = False
    try:
      tmp_ok = bool(self._orig_load(info, pmgapp=pmgapp, force=force))
      if not tmp_ok:
        tmp_error = f"Unable to initialize plugin {info.name!r}."
    except Exception as exception:
      tmp_ok = False
      tmp_error = str(exception) or type(exception).__name__
    finally:
      if callable(tmp_orig_set_key):
        pymol.cmd.set_key = tmp_orig_set_key

    tmp_menus_after, tmp_keys_after = _menu_snapshot(tmp_window)
    tmp_cmds_after = set(pymol.cmd.keyword.keys())
    tmp_auto_after = _auto_arg_snapshot()
    tmp_docks_after = _dock_panel_ids(tmp_window)
    tmp_modules_after = set(sys.modules.keys())

    tmp_added_keys = sorted(tmp_keys_after - tmp_keys_before)
    tmp_qt_before = set(tmp_menus_before.get("PluginQt", []))
    tmp_qt_added = [
        tmp_act
        for tmp_act in tmp_menus_after.get("PluginQt", [])
        if tmp_act not in tmp_qt_before
    ]
    tmp_leg_before = set(tmp_menus_before.get("Plugin", []))
    tmp_leg_added = [
        tmp_act
        for tmp_act in tmp_menus_after.get("Plugin", [])
        if tmp_act not in tmp_leg_before
    ]

    tmp_new_docks = sorted(tmp_docks_after - tmp_docks_before)
    tmp_other_menus: list[str] = []
    for tmp_menu_name, tmp_after_actions in tmp_menus_after.items():
      if (
          tmp_menu_name in ("PluginQt", "Plugin")
          or tmp_menu_name in tmp_added_keys
      ):
        continue
      tmp_before_set = set(tmp_menus_before.get(tmp_menu_name, []))
      tmp_new_actions = [
          tmp_act
          for tmp_act in tmp_after_actions
          if tmp_act not in tmp_before_set
      ]
      if tmp_menu_name == "Display" and tmp_new_docks:
        tmp_new_actions = [
            tmp_act
            for tmp_act in tmp_new_actions
            if not (
                getattr(tmp_act, "text", lambda: "")() == ui._MENU_TITLE
                or getattr(tmp_act, "isSeparator", lambda: False)()
            )
        ]
      if tmp_new_actions:
        tmp_other_menus.append(tmp_menu_name)

    tmp_added_cmds = sorted(tmp_cmds_after - tmp_cmds_before)
    tmp_added_auto: list[tuple[int, str]] = []
    for tmp_index, tmp_after_keys in tmp_auto_after.items():
      tmp_prev = tmp_auto_before.get(tmp_index, set())
      for tmp_cmd_name in sorted(tmp_after_keys - tmp_prev):
        tmp_added_auto.append((tmp_index, tmp_cmd_name))

    tmp_entry_path = pathlib.Path(info.filename)
    tmp_is_pkg = tmp_entry_path.name == "__init__.py"
    tmp_plugin_root = tmp_entry_path.parent if tmp_is_pkg else tmp_entry_path
    tmp_new_mods = tmp_modules_after - tmp_modules_before
    tmp_plugin_mods: list[str] = []
    for tmp_mod_key in sorted(tmp_modules_after):
      if (
          tmp_mod_key == info.mod_name
          or (info.mod_name and tmp_mod_key.startswith(f"{info.mod_name}."))
      ):
        tmp_plugin_mods.append(tmp_mod_key)
      elif tmp_mod_key in tmp_new_mods:
        tmp_mod_obj = sys.modules.get(tmp_mod_key)
        if tmp_mod_obj is not None and _is_under_plugin_path(
            tmp_mod_obj, tmp_plugin_root, tmp_is_pkg
        ):
          tmp_plugin_mods.append(tmp_mod_key)

    tmp_native = [
        tmp_mod_key
        for tmp_mod_key in tmp_plugin_mods
        if (tmp_mod_obj := sys.modules.get(tmp_mod_key)) is not None
        and _is_native_module(tmp_mod_obj)
    ]

    self._states[info.name] = TrackedPluginState(
        name=info.name,
        mod_name=info.mod_name or "",
        filename=info.filename,
        plugin_qt_actions=tmp_qt_added,
        plugin_legacy_actions=tmp_leg_added,
        added_menudict_keys=tmp_added_keys,
        other_menu_additions=tmp_other_menus,
        commands=tmp_added_cmds,
        auto_arg_entries=tmp_added_auto,
        dock_panel_ids=tmp_new_docks,
        modules=tmp_plugin_mods,
        native_extensions=tmp_native,
        key_bindings_added=tmp_key_flag[0],
        load_error=tmp_error,
    )
    return tmp_ok

  def _close_plugin_widgets(
      self,
      window: object | None,
      plugin_modules: set[str],
      dock_panel_ids: list[str],
  ) -> list[str]:
    """Removes dock panels and closes plugin widgets/windows.

    Args:
      window: PyMOL's main window or None.
      plugin_modules: Module names owned by the plugin.
      dock_panel_ids: Tracked pymol3.ui panel IDs.

    Returns:
      Any restart reasons if widgets refused to close.
    """
    tmp_reasons: list[str] = []
    if window is not None:
      for tmp_panel_id in list(dock_panel_ids):
        tmp_panel = ui.get_dock_panel(tmp_panel_id)
        if tmp_panel is not None:
          tmp_panel.remove()

      tmp_registry = getattr(window, ui._REGISTRY_ATTRIBUTE, None)
      if isinstance(tmp_registry, dict):
        for tmp_panel_id, tmp_panel in list(tmp_registry.items()):
          tmp_inner = tmp_panel.dock_widget.widget()
          if tmp_inner is not None and _belongs_to_modules(
              tmp_inner, plugin_modules
          ):
            tmp_panel.remove()

    if "pymol.Qt" not in sys.modules:
      return tmp_reasons
    tmp_widgets = importlib.import_module("pymol.Qt").QtWidgets
    if window is not None and hasattr(window, "findChildren"):
      for tmp_dock in list(window.findChildren(tmp_widgets.QDockWidget)):
        tmp_inner = tmp_dock.widget()
        if _belongs_to_modules(tmp_dock, plugin_modules) or (
            tmp_inner is not None
            and _belongs_to_modules(tmp_inner, plugin_modules)
        ):
          if hasattr(window, "removeDockWidget"):
            window.removeDockWidget(tmp_dock)
          tmp_dock.close()
          tmp_dock.deleteLater()

    tmp_app = tmp_widgets.QApplication.instance()
    if tmp_app is not None:
      for tmp_top in list(tmp_app.topLevelWidgets()):
        if tmp_top is window:
          continue
        if _belongs_to_modules(tmp_top, plugin_modules):
          if not tmp_top.close():
            tmp_reasons.append(
                f"Window {tmp_top.objectName() or type(tmp_top).__name__} "
                "refused to close"
            )
          else:
            tmp_top.deleteLater()
    return tmp_reasons

  def _remove_menu_items(
      self,
      window: object | None,
      state: TrackedPluginState,
  ) -> None:
    """Removes tracked actions and cascade menus from window.menudict.

    Args:
      window: PyMOL's main window or None.
      state: Recorded load state for the plugin.
    """
    tmp_menudict = getattr(window, "menudict", None)
    if not isinstance(tmp_menudict, dict):
      return
    for tmp_menu_key, tmp_actions in (
        ("PluginQt", state.plugin_qt_actions),
        ("Plugin", state.plugin_legacy_actions),
    ):
      tmp_menu = tmp_menudict.get(tmp_menu_key)
      if tmp_menu is None:
        continue
      for tmp_action in tmp_actions:
        if hasattr(tmp_menu, "removeAction"):
          tmp_menu.removeAction(tmp_action)
    for tmp_key in sorted(state.added_menudict_keys, reverse=True):
      tmp_sub = tmp_menudict.pop(tmp_key, None)
      if tmp_sub is not None and hasattr(tmp_sub, "deleteLater"):
        tmp_sub.deleteLater()

  def _remove_commands(self, state: TrackedPluginState) -> None:
    """Unregisters tracked PyMOL commands and rebuilds completion shortcuts.

    Args:
      state: Recorded load state for the plugin.
    """
    tmp_removed = set(state.commands)
    for tmp_cmd_name in tmp_removed:
      pymol.cmd.keyword.pop(tmp_cmd_name, None)
    for tmp_index, tmp_cmd_name in state.auto_arg_entries:
      if 0 <= tmp_index < len(pymol.cmd.auto_arg):
        tmp_slot = pymol.cmd.auto_arg[tmp_index]
        if isinstance(tmp_slot, dict):
          tmp_slot.pop(tmp_cmd_name, None)
    if tmp_removed:
      _rebuild_shortcut(pymol.cmd.kwhash, tmp_removed)
      _rebuild_shortcut(pymol.cmd.help_sc, tmp_removed)

  def remove_plugin_runtime(
      self,
      info: pymol.plugins.PluginInfo,
      plugin_registry: registry.PluginRegistry | None = None,
      delete_files: bool = True,
  ) -> UninstallResult:
    """Removes a plugin's runtime hooks, UI, commands, modules, and files.

    Args:
      info: PluginInfo entry for the plugin being removed.
      plugin_registry: Optional registry for deferred cleanup and provenance.
      delete_files: When True, delete plugin files from disk (or queue them).

    Returns:
      UninstallResult describing whether a restart is required and why.
    """
    tmp_reg = plugin_registry or self._registry
    tmp_state = self._states.get(info.name)
    tmp_reasons: list[str] = []

    tmp_module = info.module
    if tmp_module is not None:
      tmp_hook = getattr(tmp_module, "__uninstall_plugin__", None)
      if callable(tmp_hook):
        try:
          tmp_pmgapp = pymol.plugins.get_pmgapp()
          try:
            tmp_hook(tmp_pmgapp)
          except TypeError:
            tmp_hook()
        except Exception as exception:
          tmp_reasons.append(f"__uninstall_plugin__ failed: {exception}")

    tmp_plugin_mods: set[str] = set()
    if tmp_state is not None:
      tmp_plugin_mods.update(tmp_state.modules)
    if info.mod_name:
      tmp_plugin_mods.add(info.mod_name)
      for tmp_mod_name in list(sys.modules):
        if tmp_mod_name.startswith(f"{info.mod_name}."):
          tmp_plugin_mods.add(tmp_mod_name)

    tmp_window = _get_window()
    tmp_dock_ids = tmp_state.dock_panel_ids if tmp_state is not None else []
    tmp_reasons.extend(
        self._close_plugin_widgets(tmp_window, tmp_plugin_mods, tmp_dock_ids)
    )

    if tmp_state is not None:
      self._remove_menu_items(tmp_window, tmp_state)
      self._remove_commands(tmp_state)
      if tmp_state.native_extensions:
        tmp_reasons.append(
            "Loaded native C extension(s): "
            + ", ".join(tmp_state.native_extensions)
        )
      if tmp_state.key_bindings_added:
        tmp_reasons.append("Plugin registered key bindings")
      if tmp_state.other_menu_additions:
        tmp_reasons.append(
            "Plugin added items to non-Plugin menu(s): "
            + ", ".join(tmp_state.other_menu_additions)
        )

    for tmp_mod_name in sorted(tmp_plugin_mods, reverse=True):
      sys.modules.pop(tmp_mod_name, None)
    if hasattr(startup, info.name):
      delattr(startup, info.name)
    _clear_plugin_bytecode(info.filename)
    importlib.invalidate_caches()

    if delete_files and info.filename:
      if not _delete_plugin_files(info.filename):
        tmp_target = (
            str(pathlib.Path(info.filename).parent)
            if os.path.basename(info.filename) == "__init__.py"
            else info.filename
        )
        if tmp_reg is not None:
          tmp_reg.add_deferred_deletion(tmp_target)
        tmp_reasons.append("Plugin files locked until restart")

    self._states.pop(info.name, None)
    pymol.plugins.plugins.pop(info.name, None)
    pymol.plugins.autoload.pop(info.name, None)
    if tmp_reg is not None:
      tmp_is_isolated = False
      try:
        tmp_entry = pathlib.Path(info.filename).resolve()
        tmp_priv = tmp_reg.get_install_dir().resolve()
        tmp_is_isolated = not paths.is_shared_pymol_dir(tmp_priv) and (
            tmp_entry.is_relative_to(tmp_priv)
        )
      except OSError:
        tmp_is_isolated = False
      tmp_reg.remove_record(info.name)
      if not tmp_is_isolated:
        pymol.plugins.set_pref_changed()
    else:
      pymol.plugins.set_pref_changed()

    return UninstallResult(
        name=info.name,
        removed=True,
        restart_required=bool(tmp_reasons),
        restart_reasons=tuple(tmp_reasons),
    )


_DEFAULT_TRACKER: PluginTracker | None = None
"""Process-wide shared PluginTracker instance."""


def get_default_tracker() -> PluginTracker:
  """Returns the shared process-wide PluginTracker instance.

  Returns:
    Shared PluginTracker singleton.
  """
  global _DEFAULT_TRACKER
  if _DEFAULT_TRACKER is None:
    _DEFAULT_TRACKER = PluginTracker()
  return _DEFAULT_TRACKER
