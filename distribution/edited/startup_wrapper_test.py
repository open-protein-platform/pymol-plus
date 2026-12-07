# SPDX-License-Identifier: BSD-3-Clause
# Authors: Martin Urban, Hannah Kullik
"""startup_wrapper turns --new-gui and --classic-gui into PYMOL_PLUS_GUI.

PyMOL itself must never receive the two options: it ends its own
arguments at an unknown long option and hands the rest to a script.
"""

import importlib
import importlib.util
import io
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock


def _load_wrapper():
  """Loads startup_wrapper.py from its place beside this test.

  Returns:
    The module; loading it runs no start-up, which only ``__main__`` does.
  """
  tmp_path = pathlib.Path(__file__).with_name("pymol") / "startup_wrapper.py"
  tmp_spec = importlib.util.spec_from_file_location(
      "startup_wrapper", tmp_path
  )
  tmp_module = importlib.util.module_from_spec(tmp_spec)
  tmp_spec.loader.exec_module(tmp_module)
  return tmp_module


_WRAPPER = _load_wrapper()
"""The module under test."""

_VARIABLE = "PYMOL_PLUS_GUI"
"""The environment variable pymol3.app reads."""


class TakeGuiOptionTest(unittest.TestCase):
  """The GUI options leave the arguments and set the variable."""

  def setUp(self) -> None:
    """Runs each test with no PYMOL_PLUS_GUI in the environment."""
    tmp_patch = mock.patch.dict(os.environ)
    tmp_patch.start()
    self.addCleanup(tmp_patch.stop)
    os.environ.pop(_VARIABLE, None)

  def test_new_gui(self) -> None:
    """--new-gui sets the new style and is removed."""
    tmp_arguments = _WRAPPER._take_gui_option(
        ["pymol", "--new-gui", "1abc.pdb"]
    )
    self.assertEqual(tmp_arguments, ["pymol", "1abc.pdb"])
    self.assertEqual(os.environ[_VARIABLE], "new")

  def test_classic_gui(self) -> None:
    """--classic-gui sets the classic style and is removed."""
    tmp_arguments = _WRAPPER._take_gui_option(["pymol", "--classic-gui"])
    self.assertEqual(tmp_arguments, ["pymol"])
    self.assertEqual(os.environ[_VARIABLE], "classic")

  def test_last_option_wins(self) -> None:
    """With both options, the last one decides; neither reaches PyMOL."""
    tmp_arguments = _WRAPPER._take_gui_option(
        ["pymol", "--new-gui", "-q", "--classic-gui"]
    )
    self.assertEqual(tmp_arguments, ["pymol", "-q"])
    self.assertEqual(os.environ[_VARIABLE], "classic")

  def test_option_overrides_environment(self) -> None:
    """The command line wins over a variable the user set."""
    os.environ[_VARIABLE] = "classic"
    _WRAPPER._take_gui_option(["pymol", "--new-gui"])
    self.assertEqual(os.environ[_VARIABLE], "new")

  def test_without_option(self) -> None:
    """Without an option the arguments and the environment stay as they are."""
    os.environ[_VARIABLE] = "new"
    tmp_arguments = _WRAPPER._take_gui_option(["pymol", "-q", "1abc.pdb"])
    self.assertEqual(tmp_arguments, ["pymol", "-q", "1abc.pdb"])
    self.assertEqual(os.environ[_VARIABLE], "new")

  def test_after_python_script_arguments(self) -> None:
    """Options after ``--`` belong to a script and stay untouched."""
    tmp_arguments = _WRAPPER._take_gui_option(
        ["pymol", "script.py", "--", "--new-gui"]
    )
    self.assertEqual(tmp_arguments, ["pymol", "script.py", "--", "--new-gui"])
    self.assertNotIn(_VARIABLE, os.environ)

  def test_after_unknown_long_option(self) -> None:
    """Options after a long option PyMOL does not know belong to a script."""
    tmp_arguments = _WRAPPER._take_gui_option(
        ["pymol", "script.py", "--verbose", "--new-gui"]
    )
    self.assertEqual(
        tmp_arguments, ["pymol", "script.py", "--verbose", "--new-gui"]
    )
    self.assertNotIn(_VARIABLE, os.environ)

  def test_after_pymol_long_option(self) -> None:
    """PyMOL's own long options do not end the search."""
    tmp_arguments = _WRAPPER._take_gui_option(
        ["pymol", "--gldebug", "--new-gui", "1abc.pdb"]
    )
    self.assertEqual(tmp_arguments, ["pymol", "--gldebug", "1abc.pdb"])
    self.assertEqual(os.environ[_VARIABLE], "new")

  def test_names_match_pymol3_app(self) -> None:
    """The variable and the styles are the ones pymol3.app reads."""
    from pymol3 import app

    self.assertEqual(_WRAPPER.GUI_VARIABLE, app.ENVIRONMENT_VARIABLE)
    self.assertEqual(
        sorted(_WRAPPER.GUI_OPTIONS.values()), sorted(app.STYLES)
    )


class EnablePymolPlusPluginsTest(unittest.TestCase):
  """Tests the startup hook enabling PyMOL+ plugins in both GUIs."""

  def test_enable_pymol_plus_plugins_installs_tracker_hooks(self) -> None:
    """Calls get_default_tracker().install_hooks() when available."""
    tmp_tracker = mock.MagicMock()
    tmp_module = mock.MagicMock()
    tmp_module.get_default_tracker.return_value = tmp_tracker
    with mock.patch.object(
        importlib, "import_module", return_value=tmp_module
    ) as tmp_import:
      _WRAPPER._enable_pymol_plus_plugins()
    tmp_import.assert_called_once_with("pymol3._plugins.tracker")
    tmp_tracker.install_hooks.assert_called_once_with()

  def test_enable_pymol_plus_plugins_warns_on_error(self) -> None:
    """Failure to install plugin hooks prints a warning and never raises."""
    tmp_stdout = io.StringIO()
    with mock.patch.object(
        importlib, "import_module", side_effect=RuntimeError("boom")
    ):
      with mock.patch.object(sys, "stdout", tmp_stdout):
        _WRAPPER._enable_pymol_plus_plugins()
    self.assertIn("boom", tmp_stdout.getvalue())


class EnablePymolPlusPluginPackagesTest(unittest.TestCase):
  """Tests appending the per-user plugin-packages folder after site-packages."""

  def test_appends_existing_packages_dir_without_duplicates(self) -> None:
    """Appends existing plugin-packages dir at end of sys.path once."""
    with tempfile.TemporaryDirectory() as tmp_dir:
      tmp_pkg_dir = pathlib.Path(tmp_dir) / "plugin-packages" / "py3.13"
      tmp_pkg_dir.mkdir(parents=True)
      tmp_paths_mod = mock.MagicMock()
      tmp_paths_mod.plugin_packages_dir.return_value = tmp_pkg_dir
      tmp_sys_path = ["/bundle/site-packages"]
      with mock.patch.object(
          importlib, "import_module", return_value=tmp_paths_mod
      ):
        with mock.patch.object(sys, "path", tmp_sys_path):
          _WRAPPER._enable_pymol_plus_plugin_packages()
          _WRAPPER._enable_pymol_plus_plugin_packages()
      self.assertEqual(
          tmp_sys_path, ["/bundle/site-packages", str(tmp_pkg_dir)]
      )

  def test_skips_missing_packages_dir_and_warns_on_error(self) -> None:
    """Skips missing plugin-packages dir and catches errors cleanly."""
    with tempfile.TemporaryDirectory() as tmp_dir:
      tmp_missing = pathlib.Path(tmp_dir) / "does-not-exist"
      tmp_paths_mod = mock.MagicMock()
      tmp_paths_mod.plugin_packages_dir.return_value = tmp_missing
      tmp_sys_path = ["/bundle/site-packages"]
      with mock.patch.object(
          importlib, "import_module", return_value=tmp_paths_mod
      ):
        with mock.patch.object(sys, "path", tmp_sys_path):
          _WRAPPER._enable_pymol_plus_plugin_packages()
      self.assertEqual(tmp_sys_path, ["/bundle/site-packages"])

    tmp_stdout = io.StringIO()
    with mock.patch.object(
        importlib, "import_module", side_effect=RuntimeError("no_paths")
    ):
      with mock.patch.object(sys, "stdout", tmp_stdout):
        _WRAPPER._enable_pymol_plus_plugin_packages()
    self.assertIn("no_paths", tmp_stdout.getvalue())


class BundledFfmpegPathTest(unittest.TestCase):
  """Bundled ffmpeg is appended after user PATH and exported if present."""

  def setUp(self) -> None:
    """Isolates environment variables modified by startup_wrapper."""
    tmp_patch = mock.patch.dict(os.environ)
    tmp_patch.start()
    self.addCleanup(tmp_patch.stop)
    os.environ.pop("PYMOL_APP_ROOT", None)
    os.environ.pop(_WRAPPER.BUNDLED_FFMPEG_VARIABLE, None)

  def _create_bundled_binary(self, root: pathlib.Path) -> pathlib.Path:
    """Creates a placeholder bundled ffmpeg binary in a temp app folder.

    Args:
      root: Temporary app root folder.

    Returns:
      Path to the created placeholder executable.
    """
    tmp_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    tmp_binary = root / "ffmpeg" / tmp_name
    tmp_binary.parent.mkdir(parents=True, exist_ok=True)
    tmp_binary.write_text("", encoding="utf-8")
    return tmp_binary

  def test_appends_ffmpeg_dir_and_sets_bundled_env(self) -> None:
    """Appends <root>/ffmpeg after existing PATH entries once."""
    with tempfile.TemporaryDirectory() as tmp_dir:
      tmp_root = pathlib.Path(tmp_dir)
      tmp_binary = self._create_bundled_binary(tmp_root)
      os.environ["PYMOL_APP_ROOT"] = str(tmp_root)
      os.environ["PATH"] = os.pathsep.join(["/user/bin", "/usr/bin"])

      _WRAPPER._add_bundled_ffmpeg_to_path()
      self.assertEqual(
        os.environ["PATH"].split(os.pathsep),
        ["/user/bin", "/usr/bin", str(tmp_binary.parent)],
      )
      self.assertEqual(
        os.environ[_WRAPPER.BUNDLED_FFMPEG_VARIABLE], str(tmp_binary)
      )

      _WRAPPER._add_bundled_ffmpeg_to_path()
      self.assertEqual(
        os.environ["PATH"].split(os.pathsep),
        ["/user/bin", "/usr/bin", str(tmp_binary.parent)],
      )

  def test_preserves_existing_bundled_ffmpeg_override(self) -> None:
    """An explicit PYMOL_BUNDLED_FFMPEG override is kept via setdefault."""
    with tempfile.TemporaryDirectory() as tmp_dir:
      tmp_root = pathlib.Path(tmp_dir)
      self._create_bundled_binary(tmp_root)
      os.environ["PYMOL_APP_ROOT"] = str(tmp_root)
      os.environ[_WRAPPER.BUNDLED_FFMPEG_VARIABLE] = "/custom/ffmpeg"

      _WRAPPER._add_bundled_ffmpeg_to_path()
      self.assertEqual(
        os.environ[_WRAPPER.BUNDLED_FFMPEG_VARIABLE], "/custom/ffmpeg"
      )

  def test_missing_app_root_or_ffmpeg_leaves_env_unchanged(self) -> None:
    """Unset PYMOL_APP_ROOT or missing ffmpeg folder changes nothing."""
    os.environ["PATH"] = "/usr/bin"
    _WRAPPER._add_bundled_ffmpeg_to_path()
    self.assertEqual(os.environ["PATH"], "/usr/bin")
    self.assertNotIn(_WRAPPER.BUNDLED_FFMPEG_VARIABLE, os.environ)

    with tempfile.TemporaryDirectory() as tmp_dir:
      os.environ["PYMOL_APP_ROOT"] = tmp_dir
      _WRAPPER._add_bundled_ffmpeg_to_path()
      self.assertEqual(os.environ["PATH"], "/usr/bin")
      self.assertNotIn(_WRAPPER.BUNDLED_FFMPEG_VARIABLE, os.environ)

  def test_unset_or_empty_path_and_trailing_slash_dedupe(self) -> None:
    """Empty/unset PATH gets no leading separator and trailing slash dedupes."""
    with tempfile.TemporaryDirectory() as tmp_dir:
      tmp_root = pathlib.Path(tmp_dir)
      tmp_binary = self._create_bundled_binary(tmp_root)
      os.environ["PYMOL_APP_ROOT"] = str(tmp_root)

      os.environ.pop("PATH", None)
      _WRAPPER._add_bundled_ffmpeg_to_path()
      self.assertEqual(os.environ["PATH"], str(tmp_binary.parent))

      os.environ["PATH"] = ""
      _WRAPPER._add_bundled_ffmpeg_to_path()
      self.assertEqual(os.environ["PATH"], str(tmp_binary.parent))

      os.environ["PATH"] = str(tmp_binary.parent) + os.sep
      _WRAPPER._add_bundled_ffmpeg_to_path()
      self.assertEqual(os.environ["PATH"], str(tmp_binary.parent) + os.sep)

  def test_bundled_ffmpeg_variable_matches_pymol3_movie(self) -> None:
    """startup_wrapper and pymol3.movie share the exact bundled env var name."""
    from pymol3 import movie

    self.assertEqual(
      _WRAPPER.BUNDLED_FFMPEG_VARIABLE, movie.BUNDLED_FFMPEG_ENV_VAR
    )


if __name__ == "__main__":
  sys.exit(unittest.main())
