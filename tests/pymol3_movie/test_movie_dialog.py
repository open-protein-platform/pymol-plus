# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Offscreen Qt tests for the Plugin-Manager-style MovieExportDialog."""

from __future__ import annotations

import importlib
import pathlib
import re
import shutil
import threading
import types

import pytest

import pymol.movie
from pymol3 import _theme
from pymol3 import movie as pymol3_movie
from tests.pymol3_ui import qt_binding


def _qt():
  """Imports the active Qt binding for GUI tests.

  Returns:
    The pymol.Qt module.
  """
  return qt_binding.import_qt()


def _movie_dialog_module():
  """Imports pymol3._movie_dialog lazily after Qt is available.

  Returns:
    The pymol3._movie_dialog module.
  """
  return importlib.import_module("pymol3._movie_dialog")


def _widgets_module():
  """Imports pymol3._widgets lazily after Qt is available.

  Returns:
    The pymol3._widgets module.
  """
  return importlib.import_module("pymol3._widgets")


class _FakeCmd:
  """Minimal mock of PyMOL's cmd API for dialog tests."""

  def __init__(
      self,
      viewport: tuple[int, int] = (1920, 1080),
      frames: int = 30,
      fps: float = 30.0,
      quality: int = 90,
      ray_trace: int = 0,
      create_output: bool = True,
  ) -> None:
    """Configures mocked viewport, frame count, and settings.

    Args:
      viewport: Width and height tuple returned by get_viewport.
      frames: Frame count returned by count_frames.
      fps: Movie frame rate returned for movie_fps.
      quality: Movie quality percent returned for movie_quality.
      ray_trace: Initial ray-tracing toggle for ray_trace_frames.
      create_output: Whether synchronous export writes output file stubs.
    """
    self._viewport = viewport
    """Mocked (width, height) viewport dimensions."""
    self._frames = frames
    """Mocked movie frame count."""
    self._fps = fps
    """Mocked movie frame rate."""
    self._quality = quality
    """Mocked movie_quality percentage."""
    self._ray_trace = ray_trace
    """Mocked ray_trace_frames toggle."""
    self._create_output = create_output
    """Whether synchronous mocked produce/mpng creates output files."""
    self._modal_draw = False
    """Current mocked get_modal_draw state."""
    self.produce_calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    """Recorded calls to cmd.movie.produce."""
    self.mpng_calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    """Recorded calls to cmd.mpng."""
    self.movie = types.SimpleNamespace(produce=self._record_produce)
    """Mocked cmd.movie namespace exposing produce."""

  def _record_produce(
      self,
      filename: str,
      *,
      width: int = 0,
      height: int = 0,
      quality: int = 90,
      mode: str = "draw",
      encoder: str = "ffmpeg",
      quiet: int = 0,
  ) -> None:
    """Records calls to cmd.movie.produce.

    Args:
      filename: Destination file path.
      width: Output width in pixels.
      height: Output height in pixels.
      quality: Quality percentage.
      mode: Render mode (draw or ray).
      encoder: Selected encoder tool name.
      quiet: PyMOL quietness flag.
    """
    self.produce_calls.append(
        (
            (filename,),
            {
                "width": width,
                "height": height,
                "quality": quality,
                "mode": mode,
                "encoder": encoder,
                "quiet": quiet,
            },
        )
    )
    if self._create_output:
      tmp_target = pathlib.Path(filename)
      tmp_target.parent.mkdir(parents=True, exist_ok=True)
      tmp_target.write_bytes(b"video")

  def mpng(
      self,
      filename: str,
      *,
      width: int = 0,
      height: int = 0,
      mode: int = 1,
      quiet: int = 0,
      modal: int = -1,
  ) -> None:
    """Records calls to cmd.mpng.

    Args:
      filename: Output path prefix.
      width: Output width in pixels.
      height: Output height in pixels.
      mode: PyMOL mpng render mode integer.
      quiet: PyMOL quietness flag.
      modal: Modal flag forwarded to mpng.
    """
    self.mpng_calls.append(
        (
            (filename,),
            {
                "width": width,
                "height": height,
                "mode": mode,
                "quiet": quiet,
                "modal": modal,
            },
        )
    )
    if self._create_output and not self._modal_draw:
      tmp_prefix = re.sub(r"[0-9]*\.png$", "", filename, flags=re.IGNORECASE)
      tmp_last = pathlib.Path(f"{tmp_prefix}{max(1, self._frames):04d}.png")
      tmp_last.parent.mkdir(parents=True, exist_ok=True)
      tmp_last.write_bytes(b"png")

  def get_modal_draw(self) -> bool:
    """Returns mocked asynchronous rendering flag.

    Returns:
      True while async frame drawing is active.
    """
    return self._modal_draw

  def get_viewport(self) -> tuple[int, int]:
    """Returns configured viewport dimensions.

    Returns:
      (width, height) in pixels.
    """
    return self._viewport

  def count_frames(self) -> int:
    """Returns configured frame count.

    Returns:
      Number of movie frames.
    """
    return self._frames

  def get_setting_int(self, name: str) -> int:
    """Returns mocked integer PyMOL settings.

    Args:
      name: Setting name.

    Returns:
      Integer setting value.
    """
    if name == "movie_quality":
      return self._quality
    if name == "ray_trace_frames":
      return self._ray_trace
    return 0

  def get_setting_float(self, name: str) -> float:
    """Returns mocked float PyMOL settings.

    Args:
      name: Setting name.

    Returns:
      Float setting value.
    """
    if name == "movie_fps":
      return self._fps
    return 0.0


def _make_parent(tmp_path: pathlib.Path, cmd: _FakeCmd | None = None):
  """Creates a lightweight mock PyMOL main window object.

  Args:
    tmp_path: Temporary directory used as initialdir.
    cmd: Optional _FakeCmd instance.

  Returns:
    Object with cmd and initialdir attributes.
  """
  return types.SimpleNamespace(
      cmd=_FakeCmd() if cmd is None else cmd,
      initialdir=str(tmp_path),
  )


def _patch_env(
    monkeypatch: pytest.MonkeyPatch,
    *,
    platform: str = "linux",
    first_ffmpeg: str | None = "/app/ffmpeg/ffmpeg",
    bundled_ffmpeg: str | None = "/app/ffmpeg/ffmpeg",
    selection: pymol3_movie.H264Selection | None = None,
    needs_openh264: bool = False,
) -> None:
  """Patches FFmpeg / OpenH264 environment helpers for deterministic UI tests.

  Args:
    monkeypatch: Pytest fixture for patching module attributes.
    platform: Target sys.platform value.
    first_ffmpeg: Value returned by pymol.movie.find_exe('ffmpeg').
    bundled_ffmpeg: Value returned by pymol3.movie.bundled_ffmpeg_path.
    selection: Value returned by select_h264_encoder.
    needs_openh264: Value returned by needs_openh264_option.
  """
  monkeypatch.setattr(pymol3_movie.sys, "platform", platform)
  monkeypatch.setattr(
      pymol.movie,
      "find_exe",
      lambda exe: first_ffmpeg if exe == "ffmpeg" else None,
  )
  monkeypatch.setattr(
      pymol3_movie, "bundled_ffmpeg_path", lambda: bundled_ffmpeg
  )
  monkeypatch.setattr(
      pymol3_movie,
      "select_h264_encoder",
      lambda *_args, **_kwargs: selection,
  )
  monkeypatch.setattr(
      pymol3_movie,
      "needs_openh264_option",
      lambda *_args, **_kwargs: needs_openh264,
  )


def test_dialog_uses_modern_controls_and_dark_light_theme(
    qt_app, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Dialog uses ModernSpinBox/ModernComboBox, themed popup, and file dialog.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture.
    tmp_path: Per-test temp directory.
  """
  tmp_qt = _qt()
  tmp_movie_dialog = _movie_dialog_module()
  tmp_widgets = _widgets_module()

  _patch_env(
      monkeypatch,
      selection=pymol3_movie.H264Selection("/app/ffmpeg", "libx264", {}),
  )
  tmp_parent = _make_parent(tmp_path)
  tmp_dialog = tmp_movie_dialog.MovieExportDialog(
      tmp_parent, scheme=_theme.DARK
  )
  try:
    assert tmp_dialog.objectName() == "pymol3_movie_export_dialog"
    assert isinstance(tmp_dialog.width_spin, tmp_widgets.ModernSpinBox)
    assert isinstance(tmp_dialog.height_spin, tmp_widgets.ModernSpinBox)
    assert isinstance(tmp_dialog.encoder_combo, tmp_widgets.ModernComboBox)
    assert tmp_dialog.minimumSizeHint().height() <= 700
    assert "0% = smallest file" in tmp_dialog.quality_hint_label.text()
    assert "100% = highest detail" in tmp_dialog.quality_hint_label.text()
    assert tmp_dialog.quality_hint_label.minimumHeight() >= 20
    assert "#pymol3_movie_export_dialog" in tmp_dialog.styleSheet()
    assert "QLabel[role='muted']:disabled" in tmp_dialog.styleSheet()
    assert "QSpinBox::up-button:pressed" in tmp_dialog.styleSheet()
    assert "QSpinBox > QLineEdit" in tmp_dialog.styleSheet()
    assert _theme.DARK_PALETTE.accent in tmp_dialog.styleSheet()
    assert _theme.DARK_PALETTE.surface_panel in tmp_dialog.styleSheet()

    tmp_popup = tmp_dialog.encoder_combo.view().window()
    assert tmp_popup.objectName() == "pymol3_combo_popup"
    assert (
        tmp_popup.frameShape()
        == tmp_qt.QtWidgets.QFrame.Shape.NoFrame
    )
    assert tmp_popup.testAttribute(
        tmp_qt.QtCore.Qt.WidgetAttribute.WA_TranslucentBackground
    )
    assert "QFrame#pymol3_combo_popup" in tmp_popup.styleSheet()
    assert _theme.DARK_PALETTE.surface_menu in tmp_popup.styleSheet()

    tmp_file_dialog = tmp_widgets.build_styled_file_dialog(
        tmp_dialog,
        "Choose Destination Folder",
        str(tmp_path),
        _theme.DARK_PALETTE,
        file_mode=tmp_qt.QtWidgets.QFileDialog.FileMode.Directory,
        accept_mode=tmp_qt.QtWidgets.QFileDialog.AcceptMode.AcceptOpen,
    )
    try:
      assert tmp_file_dialog.objectName() == "pymol3_file_dialog"
      assert tmp_file_dialog.testOption(
          tmp_qt.QtWidgets.QFileDialog.Option.DontUseNativeDialog
      )
      assert _theme.DARK_PALETTE.surface_card in tmp_file_dialog.styleSheet()
    finally:
      tmp_file_dialog.deleteLater()

    tmp_dialog.show()
    qt_app.processEvents()
    tmp_dialog.encoder_combo.showPopup()
    qt_app.processEvents()
    tmp_dialog.encoder_combo.hidePopup()
    tmp_dialog.grab()

    tmp_dialog.apply_theme(_theme.LIGHT)
    assert _theme.LIGHT_PALETTE.surface_panel in tmp_dialog.styleSheet()
    assert _theme.LIGHT_PALETTE.surface_card in tmp_dialog.styleSheet()
    assert _theme.LIGHT_PALETTE.surface_menu in tmp_popup.styleSheet()
    tmp_dialog.grab()
  finally:
    tmp_dialog.close()


def test_format_chips_keep_layout_steady_and_toggle_enabled(
    qt_app, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Format switches update labels and enable/disable without hiding widgets.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture.
    tmp_path: Per-test temp directory.
  """
  del qt_app
  tmp_movie_dialog = _movie_dialog_module()

  _patch_env(
      monkeypatch,
      selection=pymol3_movie.H264Selection("/app/ffmpeg", "libx264", {}),
  )
  tmp_parent = _make_parent(tmp_path)
  tmp_dialog = tmp_movie_dialog.MovieExportDialog(tmp_parent)
  try:
    assert tmp_dialog.selected_format() == "mp4"
    assert tmp_dialog.export_button.text() == "Export MP4"
    assert "30 frames" in tmp_dialog.format_subtitle_label.text()
    assert "mpg" in tmp_dialog.format_buttons
    assert not tmp_dialog.quality_row.isHidden()
    assert tmp_dialog.quality_row.isEnabled()
    assert tmp_dialog.quality_hint_label.isEnabled()

    tmp_dialog.format_buttons["gif"].click()
    assert tmp_dialog.selected_format() == "gif"
    assert tmp_dialog.export_button.text() == "Export GIF"
    assert not tmp_dialog.quality_row.isHidden()
    assert not tmp_dialog.quality_row.isEnabled()
    assert not tmp_dialog.quality_hint_label.isEnabled()

    tmp_dialog.format_buttons["png"].click()
    assert tmp_dialog.selected_format() == "png"
    assert tmp_dialog.export_button.text() == "Export PNG"
    assert not tmp_dialog.quality_row.isHidden()
    assert not tmp_dialog.quality_row.isEnabled()

    tmp_dialog.format_buttons["webm"].click()
    assert tmp_dialog.selected_format() == "webm"
    assert tmp_dialog.export_button.text() == "Export WebM"
    assert tmp_dialog.quality_row.isEnabled()
  finally:
    tmp_dialog.close()

  tmp_png = tmp_movie_dialog.MovieExportDialog(tmp_parent, preselect="png")
  try:
    assert tmp_png.selected_format() == "png"
    assert tmp_png.export_button.text() == "Export PNG"
  finally:
    tmp_png.close()

  tmp_mov = tmp_movie_dialog.MovieExportDialog(tmp_parent, preselect="mov")
  try:
    assert tmp_mov.selected_format() == "mov"
    assert tmp_mov.export_button.text() == "Export MOV"
  finally:
    tmp_mov.close()


def test_resolution_presets_even_rounding_and_aspect_lock(
    qt_app, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Resolution presets round to even video pixels and keep ratio tracks edits.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture.
    tmp_path: Per-test temp directory.
  """
  del qt_app
  tmp_movie_dialog = _movie_dialog_module()

  _patch_env(
      monkeypatch,
      selection=pymol3_movie.H264Selection("/app/ffmpeg", "libx264", {}),
  )
  tmp_cmd = _FakeCmd(viewport=(1601, 901))
  tmp_dialog = tmp_movie_dialog.MovieExportDialog(
      _make_parent(tmp_path, tmp_cmd)
  )
  try:
    assert tmp_dialog.width_spin.value() == 1600
    assert tmp_dialog.height_spin.value() == 900
    assert tmp_dialog.keep_ratio_checkbox.isChecked()

    tmp_dialog.preset_buttons["720p"].click()
    assert tmp_dialog.height_spin.value() == 720
    assert tmp_dialog.width_spin.value() == 1280
    assert tmp_dialog.width_spin.value() % 2 == 0

    tmp_dialog.width_spin.setValue(640)
    assert tmp_dialog.height_spin.value() == 360

    tmp_dialog.height_spin.setValue(720)
    assert tmp_dialog.width_spin.value() == 1280

    tmp_dialog.preset_buttons["viewport"].click()
    assert tmp_dialog.width_spin.value() == 1600
    assert tmp_dialog.height_spin.value() == 900
  finally:
    tmp_dialog.close()


def test_openh264_card_stays_visible_and_uses_enable_disable(
    qt_app, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """OpenH264 card never hides, dims when inactive, and allows WebM fallback.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture.
    tmp_path: Per-test temp directory.
  """
  del qt_app
  tmp_qt = _qt()
  tmp_movie_dialog = _movie_dialog_module()

  _patch_env(monkeypatch, selection=None, needs_openh264=True)
  monkeypatch.setattr(
      tmp_qt.QtWidgets.QMessageBox,
      "question",
      lambda *_args, **_kwargs: pytest.fail("no modal QMessageBox allowed"),
  )

  tmp_todo_dialog = tmp_movie_dialog.MovieExportDialog(_make_parent(tmp_path))
  try:
    assert not tmp_todo_dialog.download_export_button.isEnabled()
    assert not tmp_todo_dialog.export_button.isEnabled()
  finally:
    tmp_todo_dialog.close()

  pymol3_movie.set_destination_dir_preference(str(tmp_path))

  tmp_dialog = tmp_movie_dialog.MovieExportDialog(_make_parent(tmp_path))
  try:
    assert not tmp_dialog.openh264_card.isHidden()
    assert not tmp_dialog.openh264_action_row.isHidden()
    assert not tmp_dialog.download_row.isHidden()
    assert tmp_dialog.openh264_card.property("inactive") == "false"
    assert tmp_dialog.download_export_button.text() == "Download && Export"
    assert tmp_dialog.download_export_button.isEnabled()
    assert tmp_dialog.switch_webm_button.isEnabled()
    assert tmp_dialog.switch_gif_button.isEnabled()
    assert not tmp_dialog.download_cancel_button.isEnabled()

    tmp_dialog.export_button.click()
    assert tmp_dialog.openh264_card.property("highlighted") == "true"

    tmp_dialog.switch_webm_button.click()
    assert tmp_dialog.selected_format() == "webm"
    assert not tmp_dialog.openh264_card.isHidden()
    assert tmp_dialog.openh264_card.property("inactive") == "true"
    assert not tmp_dialog.download_export_button.isEnabled()
    assert not tmp_dialog.switch_webm_button.isEnabled()
    assert not tmp_dialog.switch_gif_button.isEnabled()
    assert tmp_dialog.openh264_status_badge.text() == "Not needed"
  finally:
    tmp_dialog.close()


def test_openh264_ready_disables_fallbacks_and_re_enables_cached(
    qt_app, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Ready disables WebM/GIF buttons and toggles cached binary without fetch.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture.
    tmp_path: Per-test temp directory.
  """
  del qt_app
  tmp_movie_dialog = _movie_dialog_module()
  tmp_widgets = _widgets_module()

  tmp_cached_lib = tmp_path / "libopenh264.so"
  tmp_cached_lib.write_bytes(b"cached")
  _patch_env(monkeypatch, selection=None, needs_openh264=True)
  monkeypatch.setattr(
      pymol3_movie, "cached_openh264_path", lambda *_args: tmp_cached_lib
  )
  monkeypatch.setattr(
      pymol3_movie,
      "select_h264_encoder",
      lambda *_args, **_kwargs: (
          None
          if pymol3_movie.openh264_preference() is False
          else pymol3_movie.H264Selection("/app/ffmpeg", "libopenh264", {})
      ),
  )
  monkeypatch.setattr(
      pymol3_movie,
      "enable_openh264",
      lambda *_args, **_kwargs: pytest.fail("must not re-download cached lib"),
  )

  tmp_cmd = _FakeCmd(viewport=(1280, 720))
  tmp_parent = _make_parent(tmp_path, tmp_cmd)
  pymol3_movie.set_destination_dir_preference(str(tmp_path))
  tmp_out = tmp_path / "cached.mp4"
  monkeypatch.setattr(
      tmp_widgets,
      "choose_save_file_with_ext",
      lambda *_args, **_kwargs: str(tmp_out),
  )

  tmp_dialog = tmp_movie_dialog.MovieExportDialog(tmp_parent)
  try:
    # Preference is None with cached binary: switch is checked, card is Ready.
    assert tmp_dialog.openh264_status_badge.text() == "Ready"
    assert tmp_dialog.openh264_switch.isChecked()
    assert tmp_dialog.download_progress_bar.isEnabled()
    assert tmp_dialog.download_progress_bar.value() == 100
    assert tmp_dialog.download_status_label.text() == "Downloaded"
    assert not tmp_dialog.download_export_button.isEnabled()
    assert not tmp_dialog.switch_webm_button.isEnabled()
    assert not tmp_dialog.switch_gif_button.isEnabled()
    assert not tmp_dialog.download_cancel_button.isEnabled()

    # Toggling OFF keeps cached library noted cleanly and enables fallback.
    tmp_dialog.openh264_switch.click()
    assert pymol3_movie.openh264_preference() is False
    assert tmp_dialog.openh264_status_badge.text() == "Disabled"
    assert tmp_dialog.download_status_label.text() == "Cached (disabled)"
    assert tmp_dialog.download_export_button.text() == "Enable && Export"
    assert tmp_dialog.download_export_button.isEnabled()
    assert tmp_dialog.switch_webm_button.isEnabled()

    # Toggling back ON re-enables synchronously without downloading.
    tmp_dialog.openh264_switch.click()
    assert pymol3_movie.openh264_preference() is True
    assert tmp_dialog.openh264_status_badge.text() == "Ready"
    assert tmp_dialog.openh264_switch.isChecked()

    # Toggle OFF again, then click Enable && Export to re-enable and export.
    tmp_dialog.openh264_switch.click()
    tmp_dialog.download_export_button.click()
    assert pymol3_movie.openh264_preference() is True
    assert len(tmp_cmd.produce_calls) == 1
    assert tmp_cmd.produce_calls[0][0] == (str(tmp_out),)
  finally:
    tmp_dialog.close()


def test_openh264_inline_download_progress_and_error(
    qt_app, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Inline download updates progress, exports on finish, and surfaces errors.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture.
    tmp_path: Per-test temp directory.
  """
  tmp_qt = _qt()
  tmp_movie_dialog = _movie_dialog_module()
  tmp_widgets = _widgets_module()

  tmp_cmd = _FakeCmd(viewport=(1280, 720))
  tmp_parent = _make_parent(tmp_path, tmp_cmd)
  pymol3_movie.set_destination_dir_preference(str(tmp_path))
  _patch_env(monkeypatch, selection=None, needs_openh264=True)

  tmp_out = tmp_path / "talk.mp4"
  monkeypatch.setattr(
      tmp_widgets,
      "choose_save_file_with_ext",
      lambda *_args, **_kwargs: str(tmp_out),
  )

  tmp_state = {"downloaded": False}

  def _fake_enable(progress_callback=None):
    """Simulates downloading Cisco's OpenH264 binary cleanly.

    Args:
      progress_callback: Optional byte progress callback.

    Returns:
      Fake library path under tmp_path.
    """
    if progress_callback is not None:
      progress_callback(512, 1024)
      progress_callback(1024, 1024)
    tmp_state["downloaded"] = True
    return tmp_path / "libopenh264.so"

  monkeypatch.setattr(pymol3_movie, "enable_openh264", _fake_enable)
  monkeypatch.setattr(
      pymol3_movie,
      "select_h264_encoder",
      lambda *_args, **_kwargs: (
          pymol3_movie.H264Selection("/app/ffmpeg", "libopenh264", {})
          if tmp_state["downloaded"]
          else None
      ),
  )

  tmp_dialog = tmp_movie_dialog.MovieExportDialog(tmp_parent)
  try:
    tmp_dialog.export_button.click()
    tmp_dialog.download_export_button.click()
    for _ in range(100):
      qt_app.processEvents()
      if tmp_cmd.produce_calls:
        break
      tmp_qt.QtCore.QThread.msleep(10)
    assert len(tmp_cmd.produce_calls) == 1
    assert tmp_cmd.produce_calls[0][0] == (str(tmp_out),)
    assert tmp_dialog.openh264_status_badge.text() == "Ready"
    assert tmp_dialog.download_status_label.text() == "Downloaded"
    assert tmp_dialog.download_progress_bar.value() == 100
    assert not tmp_dialog.download_export_button.isEnabled()
    assert not tmp_dialog.switch_webm_button.isEnabled()
    assert not tmp_dialog.switch_gif_button.isEnabled()
  finally:
    tmp_dialog.close()

  # Download failure shows error text in the steady status label.
  tmp_state["downloaded"] = False

  def _failing_enable(progress_callback=None):
    """Simulates a failed OpenH264 download.

    Args:
      progress_callback: Optional byte progress callback (unused).
    """
    del progress_callback
    raise RuntimeError("network unreachable")

  monkeypatch.setattr(pymol3_movie, "enable_openh264", _failing_enable)
  tmp_err_dialog = tmp_movie_dialog.MovieExportDialog(_make_parent(tmp_path))
  try:
    tmp_err_dialog.export_button.click()
    tmp_err_dialog.download_export_button.click()
    for _ in range(100):
      qt_app.processEvents()
      if tmp_err_dialog.download_status_label.property("state") == "error":
        break
      tmp_qt.QtCore.QThread.msleep(10)
    assert tmp_err_dialog.download_status_label.property("state") == "error"
    assert "network unreachable" in tmp_err_dialog.download_status_label.text()
    tmp_err_dialog.format_buttons["webm"].click()
    assert tmp_err_dialog.download_status_label.text() == "Inactive"
    tmp_err_dialog.format_buttons["mp4"].click()
    assert tmp_err_dialog.download_status_label.text() == "Not downloaded"
  finally:
    tmp_err_dialog.close()


def test_openh264_download_cancel(
    qt_app, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Clicking Cancel download aborts an active download cleanly.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture.
    tmp_path: Per-test temp directory.
  """
  tmp_qt = _qt()
  tmp_movie_dialog = _movie_dialog_module()

  _patch_env(monkeypatch, selection=None, needs_openh264=True)
  tmp_started = threading.Event()
  tmp_release = threading.Event()

  def _slow_enable(progress_callback=None):
    """Simulates an active slow download that honors test release.

    Args:
      progress_callback: Optional byte progress callback.

    Returns:
      Fake library path under tmp_path.
    """
    tmp_started.set()
    for _ in range(40):
      if tmp_release.wait(0.02):
        break
      if progress_callback is not None:
        progress_callback(100, 1000)
    return tmp_path / "libopenh264.so"

  monkeypatch.setattr(pymol3_movie, "enable_openh264", _slow_enable)
  tmp_dialog = tmp_movie_dialog.MovieExportDialog(_make_parent(tmp_path))
  try:
    tmp_dialog.openh264_switch.click()
    assert tmp_started.wait(1.0)
    assert tmp_dialog.download_cancel_button.isEnabled()
    tmp_dialog.download_cancel_button.click()
    tmp_release.set()
    for _ in range(50):
      qt_app.processEvents()
      if not tmp_dialog.download_cancel_button.isEnabled():
        break
      tmp_qt.QtCore.QThread.msleep(10)
    assert not tmp_dialog.download_cancel_button.isEnabled()
    assert tmp_dialog.download_status_label.property("state") != "error"
  finally:
    tmp_release.set()
    tmp_dialog.close()


def test_destination_folder_todo_persistence_and_explorer_launch(
    qt_app, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Destination starts as required to-do, persists, and opens in explorer.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture.
    tmp_path: Per-test temp directory.
  """
  del qt_app
  tmp_qt = _qt()
  tmp_movie_dialog = _movie_dialog_module()
  tmp_widgets = _widgets_module()

  _patch_env(
      monkeypatch,
      selection=pymol3_movie.H264Selection("/app/ffmpeg", "libx264", {}),
  )
  tmp_start_dir = tmp_path / "start"
  tmp_chosen_dir = tmp_path / "exports"
  tmp_saved_dir = tmp_path / "final"
  tmp_start_dir.mkdir()
  tmp_chosen_dir.mkdir()
  tmp_saved_dir.mkdir()

  tmp_cmd = _FakeCmd(viewport=(1000, 800))
  tmp_parent = _make_parent(tmp_start_dir, tmp_cmd)
  tmp_opened_urls: list[str] = []

  monkeypatch.setattr(
      tmp_widgets,
      "choose_existing_directory",
      lambda *_args, **_kwargs: str(tmp_chosen_dir),
  )
  monkeypatch.setattr(
      tmp_qt.QtGui.QDesktopServices,
      "openUrl",
      staticmethod(
          lambda url: tmp_opened_urls.append(url.toLocalFile()) or True
      ),
  )

  tmp_save_dirs: list[str] = []

  def _fake_save(parent, title, directory, name_filter, palette):
    """Captures directory passed to choose_save_file_with_ext.

    Args:
      parent: Parent dialog widget (unused).
      title: File dialog window title (unused).
      directory: Starting directory path.
      name_filter: File extension filter string (unused).
      palette: Theme palette (unused).

    Returns:
      Target export file path under tmp_saved_dir.
    """
    del parent, title, name_filter, palette
    tmp_save_dirs.append(directory)
    return str(tmp_saved_dir / "talk.mp4")

  monkeypatch.setattr(tmp_widgets, "choose_save_file_with_ext", _fake_save)

  # First start without saved folder: Required state disables Export & Open.
  tmp_dialog = tmp_movie_dialog.MovieExportDialog(tmp_parent)
  try:
    assert tmp_dialog.destination_dir() == ""
    assert "To do:" not in tmp_dialog.destination_edit.placeholderText()
    assert "To do:" not in tmp_dialog.destination_hint_label.text()
    assert (
        "Choose a destination folder"
        in tmp_dialog.destination_edit.placeholderText()
    )
    assert tmp_dialog.destination_status_badge.text() == "Required"
    assert not tmp_dialog.export_button.isEnabled()
    assert not tmp_dialog.open_folder_button.isEnabled()

    tmp_dialog.browse_folder_button.click()
    assert tmp_dialog.destination_dir() == str(tmp_chosen_dir)
    assert tmp_dialog.destination_status_badge.text() == "Ready"
    assert tmp_parent.initialdir == str(tmp_chosen_dir)
    assert pymol3_movie.destination_dir_preference() == str(tmp_chosen_dir)
    assert tmp_dialog.export_button.isEnabled()
    assert tmp_dialog.open_folder_button.isEnabled()

    tmp_dialog.open_folder_button.click()
    assert [
        pathlib.Path(tmp_path_str) for tmp_path_str in tmp_opened_urls
    ] == [tmp_chosen_dir]

    tmp_dialog.export_button.click()
    assert tmp_save_dirs == [str(tmp_chosen_dir)]
    assert tmp_dialog.destination_dir() == str(tmp_saved_dir)
    assert tmp_parent.initialdir == str(tmp_saved_dir)
    assert pymol3_movie.destination_dir_preference() == str(tmp_saved_dir)

    # Linux fallback restores PATH so xdg-open works when env PATH is empty.
    tmp_popen_calls: list[tuple[list[str], str, bool]] = []
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(tmp_movie_dialog.sys, "platform", "linux")
    monkeypatch.setattr(
        tmp_movie_dialog.shutil,
        "which",
        lambda name, path=None: (
            "/usr/bin/xdg-open" if name == "xdg-open" else None
        ),
    )
    monkeypatch.setattr(
        tmp_movie_dialog.subprocess,
        "Popen",
        lambda args, **kwargs: tmp_popen_calls.append(
            (
                list(args),
                kwargs["env"].get("PATH", "") if kwargs.get("env") else "",
                bool(kwargs.get("start_new_session")),
            )
        ),
    )
    tmp_dialog.open_folder_button.click()
    assert len(tmp_popen_calls) == 1
    assert tmp_popen_calls[0][0] == ["/usr/bin/xdg-open", str(tmp_saved_dir)]
    assert "/usr/bin" in tmp_popen_calls[0][1]
    assert tmp_popen_calls[0][2] is True
  finally:
    tmp_dialog.close()

  # Second start restores the remembered folder automatically.
  tmp_reopened = tmp_movie_dialog.MovieExportDialog(tmp_parent)
  try:
    assert tmp_reopened.destination_dir() == str(tmp_saved_dir)
    assert tmp_reopened.destination_status_badge.text() == "Ready"
    assert tmp_reopened.export_button.isEnabled()
    assert tmp_reopened.open_folder_button.isEnabled()
  finally:
    tmp_reopened.close()

  # Removing the remembered folder resets to the Required state.
  shutil.rmtree(tmp_saved_dir)
  tmp_missing = tmp_movie_dialog.MovieExportDialog(tmp_parent)
  try:
    assert tmp_missing.destination_dir() == ""
    assert tmp_missing.destination_status_badge.text() == "Required"
    assert "no longer exists" in tmp_missing.destination_hint_label.text()
    assert not tmp_missing.export_button.isEnabled()
    assert not tmp_missing.open_folder_button.isEnabled()
  finally:
    tmp_missing.close()


def test_encoder_dropdown_and_export_dispatch(
    qt_app, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Encoder dropdown disables unsupported formats and exports cleanly.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture.
    tmp_path: Per-test temp directory.
  """
  del qt_app
  tmp_movie_dialog = _movie_dialog_module()
  tmp_widgets = _widgets_module()

  _patch_env(
      monkeypatch,
      selection=pymol3_movie.H264Selection("/app/ffmpeg", "libx264", {}),
  )
  tmp_cmd = _FakeCmd(viewport=(1000, 800), quality=75, ray_trace=1)
  tmp_parent = _make_parent(tmp_path, tmp_cmd)
  pymol3_movie.set_destination_dir_preference(str(tmp_path))
  tmp_chosen: list[str] = []
  monkeypatch.setattr(
      tmp_widgets,
      "choose_save_file_with_ext",
      lambda *_args, **_kwargs: tmp_chosen[0],
  )

  tmp_dialog = tmp_movie_dialog.MovieExportDialog(tmp_parent)
  try:
    assert not tmp_dialog.encoder_combo.isHidden()
    assert tmp_dialog.encoder_combo.currentText() == "ffmpeg"

    tmp_dialog.encoder_combo.setCurrentText("convert")
    assert not tmp_dialog.format_buttons["mp4"].isEnabled()
    assert tmp_dialog.format_buttons["gif"].isEnabled()
    assert tmp_dialog.selected_format() == "gif"
    assert not tmp_dialog.export_button.isEnabled()
    tmp_dialog.format_buttons["png"].click()
    assert tmp_dialog.export_button.isEnabled()

    tmp_dialog.encoder_combo.setCurrentText("ffmpeg")
    assert tmp_dialog.format_buttons["mp4"].isEnabled()
    tmp_dialog.format_buttons["mp4"].click()
    assert tmp_dialog.export_button.isEnabled()

    tmp_chosen[:] = [str(tmp_path / "clip.mp4")]
    tmp_dialog.export_button.click()
    assert len(tmp_cmd.produce_calls) == 1
    assert tmp_cmd.produce_calls[0][1]["quality"] == 75
    assert tmp_cmd.produce_calls[0][1]["mode"] == "ray"
    assert tmp_cmd.produce_calls[0][1]["encoder"] == "ffmpeg"

    tmp_dialog.format_buttons["png"].click()
    tmp_chosen[:] = [str(tmp_path / "frame.png")]
    tmp_dialog.export_button.click()
    assert len(tmp_cmd.mpng_calls) == 1
    assert tmp_cmd.mpng_calls[0][1]["mode"] == 2
  finally:
    tmp_dialog.close()


def test_export_time_hint_and_live_progress_tracking(
    qt_app, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Shows render-time hint upfront and tracks frame/encoding progress live.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture.
    tmp_path: Per-test temp directory.
  """
  del qt_app
  tmp_movie_dialog = _movie_dialog_module()
  tmp_widgets = _widgets_module()

  _patch_env(
      monkeypatch,
      selection=pymol3_movie.H264Selection("/app/ffmpeg", "libx264", {}),
  )
  tmp_cmd = _FakeCmd(viewport=(1000, 800), frames=30)
  tmp_parent = _make_parent(tmp_path, tmp_cmd)
  pymol3_movie.set_destination_dir_preference(str(tmp_path))

  tmp_out = tmp_path / "clip.mp4"
  tmp_work_dir = tmp_path / "clip.tmp"
  monkeypatch.setattr(
      tmp_widgets,
      "choose_save_file_with_ext",
      lambda *_args, **_kwargs: str(tmp_out),
  )

  tmp_dialog = tmp_movie_dialog.MovieExportDialog(tmp_parent)
  try:
    assert "Draw rendering is fast" in tmp_dialog.export_status_label.text()
    tmp_dialog.render_ray_button.click()
    assert (
        "Ray rendering traces 30 frames"
        in tmp_dialog.export_status_label.text()
    )
    tmp_dialog.render_draw_button.click()
    assert "Draw rendering is fast" in tmp_dialog.export_status_label.text()

    # Simulate async export leaving clip.tmp active during frame rendering.
    tmp_cmd._frames = 2

    def _async_produce(
        filename: str,
        *,
        width: int = 0,
        height: int = 0,
        quality: int = 90,
        mode: str = "draw",
        encoder: str = "ffmpeg",
        quiet: int = 0,
    ) -> None:
      """Simulates PyMOL creating the temp frame directory before encoding.

      Args:
        filename: Destination movie file path.
        width: Output width.
        height: Output height.
        quality: Output quality.
        mode: Render mode.
        encoder: Encoder name.
        quiet: Quietness flag.
      """
      del filename, width, height, quality, mode, encoder, quiet
      tmp_work_dir.mkdir(exist_ok=True)
      (tmp_work_dir / "mov0001.png").write_bytes(b"frame1")

    tmp_cmd.movie.produce = _async_produce
    tmp_dialog.export_button.click()
    assert not tmp_dialog.export_button.isEnabled()
    assert tmp_dialog.export_button.text() == "Exporting..."
    assert "Rendering frames" in tmp_dialog.export_status_label.text()

    tmp_dialog._poll_export_progress()
    assert "Rendering frames 1 / 2" in tmp_dialog.export_status_label.text()
    assert tmp_dialog.export_progress_bar.maximum() == 100
    assert tmp_dialog.export_progress_bar.value() == 40

    (tmp_work_dir / "mov0002.png").write_bytes(b"frame2")
    tmp_dialog._poll_export_progress()
    assert "Encoding MP4..." in tmp_dialog.export_status_label.text()
    assert tmp_dialog.export_progress_bar.maximum() == 0

    (tmp_work_dir / "mov0001.png").unlink()
    (tmp_work_dir / "mov0002.png").unlink()
    tmp_work_dir.rmdir()
    tmp_out.write_bytes(b"mp4data")
    tmp_dialog._poll_export_progress()
    assert "Exported clip.mp4 in" in tmp_dialog.export_status_label.text()
    assert tmp_dialog.export_status_label.property("state") == "ready"
    assert tmp_dialog.export_progress_bar.maximum() == 100
    assert tmp_dialog.export_progress_bar.value() == 100
    assert tmp_dialog.export_button.isEnabled()
    assert tmp_dialog.export_button.text() == "Export MP4"
  finally:
    tmp_dialog.close()


def test_sync_failure_and_png_async_tracking_with_brackets_and_digits(
    qt_app, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Covers sync Ray failure, digit-stripped PNG tracking, and bracket paths.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture.
    tmp_path: Per-test temp directory.
  """
  del qt_app
  tmp_movie_dialog = _movie_dialog_module()
  tmp_widgets = _widgets_module()

  _patch_env(
      monkeypatch,
      selection=pymol3_movie.H264Selection("/app/ffmpeg", "libx264", {}),
  )
  tmp_bracket_dir = tmp_path / "run[1]"
  tmp_bracket_dir.mkdir()
  pymol3_movie.set_destination_dir_preference(str(tmp_bracket_dir))

  # 1. Sync/Ray export failure (no output file written) must report error at 0%.
  tmp_fail_cmd = _FakeCmd(
      viewport=(1000, 800), frames=2, ray_trace=1, create_output=False
  )
  tmp_chosen: list[str] = [str(tmp_bracket_dir / "failed.mp4")]
  monkeypatch.setattr(
      tmp_widgets,
      "choose_save_file_with_ext",
      lambda *_args, **_kwargs: tmp_chosen[0],
  )
  tmp_fail_dialog = tmp_movie_dialog.MovieExportDialog(
      _make_parent(tmp_bracket_dir, tmp_fail_cmd)
  )
  try:
    tmp_fail_dialog.export_button.click()
    assert tmp_fail_dialog.export_status_label.property("state") == "error"
    assert tmp_fail_dialog.export_progress_bar.value() == 0
    assert tmp_fail_dialog.export_button.isEnabled()
  finally:
    tmp_fail_dialog.close()

  # 2. Async PNG with digit-suffixed name, bracketed dir, and stale last frame.
  tmp_png_cmd = _FakeCmd(viewport=(1000, 800), frames=2)
  tmp_stale_last = tmp_bracket_dir / "shot0002.png"
  tmp_stale_last.write_bytes(b"stale")
  tmp_chosen[:] = [str(tmp_bracket_dir / "shot1.png")]

  def _async_mpng(
      filename: str,
      *,
      width: int = 0,
      height: int = 0,
      mode: int = 1,
      quiet: int = 0,
      modal: int = -1,
  ) -> None:
    """Simulates async PyMOL mpng setting get_modal_draw() True.

    Args:
      filename: Output PNG prefix path.
      width: Output width.
      height: Output height.
      mode: Render mode int.
      quiet: Quiet flag.
      modal: Modal draw flag.
    """
    del filename, width, height, mode, quiet, modal
    tmp_png_cmd._modal_draw = True
    (tmp_bracket_dir / "shot0001.png").write_bytes(b"newframe1")

  tmp_png_cmd.mpng = _async_mpng
  tmp_png_dialog = tmp_movie_dialog.MovieExportDialog(
      _make_parent(tmp_bracket_dir, tmp_png_cmd)
  )
  try:
    tmp_png_dialog.format_buttons["png"].click()
    tmp_png_dialog.export_button.click()
    assert tmp_png_dialog._export_active
    assert not tmp_png_dialog.export_button.isEnabled()

    # Stale shot0002.png must not cause early completion while modal_draw=True.
    tmp_png_dialog._poll_export_progress()
    assert tmp_png_dialog._export_active
    assert (
        "Rendering PNG frames 2 / 2"
        in tmp_png_dialog.export_status_label.text()
    )

    # Interrupted export: modal_draw becomes False without a fresh last frame;
    # stale shot0002.png still on disk must report error instead of ready/hang.
    tmp_png_cmd._modal_draw = False
    tmp_png_dialog._poll_export_progress()
    assert not tmp_png_dialog._export_active
    assert tmp_png_dialog.export_status_label.property("state") == "error"
    assert tmp_png_dialog.export_progress_bar.value() == 0
    assert tmp_png_dialog.export_button.isEnabled()

    # Case-insensitive uppercase .PNG suffix still strips and writes Upper0002.
    del tmp_png_cmd.mpng
    tmp_chosen[:] = [str(tmp_bracket_dir / "Upper9.PNG")]
    tmp_png_dialog.export_button.click()
    assert tmp_png_dialog.export_status_label.property("state") == "ready"
    assert (tmp_bracket_dir / "Upper0002.png").is_file()
  finally:
    tmp_png_dialog.close()


def test_save_dialog_suffix_and_dotted_filename(
    qt_app, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
  """Save helper sets defaultSuffix and appends ext even with dotted stems.

  Args:
    qt_app: Session QApplication fixture.
    monkeypatch: Pytest fixture.
    tmp_path: Per-test temp directory.
  """
  del qt_app
  tmp_widgets = _widgets_module()

  tmp_seen_suffix: list[str] = []
  tmp_orig_build = tmp_widgets.build_styled_file_dialog

  def _stub_build(*args, **kwargs):
    """Builds a stubbed QFileDialog whose exec() returns a dotted stem.

    Args:
      *args: Forwarded positional arguments.
      **kwargs: Forwarded keyword arguments.

    Returns:
      Configured stub QFileDialog.
    """
    tmp_dlg = tmp_orig_build(*args, **kwargs)
    tmp_orig_set_suffix = tmp_dlg.setDefaultSuffix

    def _capture_suffix(suffix: str) -> None:
      """Records defaultSuffix passed to the dialog before exec().

      Args:
        suffix: Default suffix string without leading dot.
      """
      tmp_seen_suffix.append(suffix)
      tmp_orig_set_suffix(suffix)

    monkeypatch.setattr(tmp_dlg, "setDefaultSuffix", _capture_suffix)
    monkeypatch.setattr(tmp_dlg, "exec", lambda: 1)
    monkeypatch.setattr(
        tmp_dlg, "selectedFiles", lambda: [str(tmp_path / "run.1")]
    )
    return tmp_dlg

  monkeypatch.setattr(tmp_widgets, "build_styled_file_dialog", _stub_build)
  tmp_result = tmp_widgets.choose_save_file_with_ext(
      None,
      "Save As...",
      str(tmp_path),
      "MPEG 4 movie file (*.mp4)",
      _theme.DARK_PALETTE,
  )
  assert tmp_seen_suffix == ["mp4"]
  assert tmp_result == str(tmp_path / "run.1.mp4")
