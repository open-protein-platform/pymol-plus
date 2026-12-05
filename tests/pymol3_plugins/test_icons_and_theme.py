# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Tests for vector icons and the Plugin Manager theme stylesheet."""

from __future__ import annotations

import os

from pymol3 import _icons
from pymol3 import _theme
from tests.pymol3_ui import qt_binding

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

qt = qt_binding.import_qt()
"""Active Qt binding."""

_APPLICATION: list[object] = []
"""Session-lifetime QApplication instance."""


def _ensure_qt() -> None:
  """Ensures an offscreen QApplication exists before painting pixmaps."""
  if qt.QtWidgets.QApplication.instance() is None:
    _APPLICATION.append(qt.QtWidgets.QApplication(["pymol3-icon-tests"]))


def _has_non_transparent_pixels(pixmap) -> bool:
  """Returns True when at least one pixel in pixmap has non-zero alpha.

  Args:
    pixmap: Rendered QPixmap.

  Returns:
    True when the pixmap is non-empty.
  """
  tmp_image = pixmap.toImage()
  for tmp_x in range(tmp_image.width()):
    for tmp_y in range(tmp_image.height()):
      if tmp_image.pixelColor(tmp_x, tmp_y).alpha() > 0:
        return True
  return False


def _image_bytes(pixmap) -> bytes:
  """Returns raw pixel bytes of pixmap for visual comparison tests.

  Args:
    pixmap: Rendered QPixmap.

  Returns:
    Raw ARGB32 byte buffer of the converted image.
  """
  tmp_image = pixmap.toImage().convertToFormat(
      qt.QtGui.QImage.Format.Format_ARGB32
  )
  return bytes(tmp_image.constBits())


def test_plugin_manager_icons_render_in_dark_and_light_modes() -> None:
  """All Plugin Manager vector icons render visible pixels in both themes."""
  _ensure_qt()
  tmp_drawer_names = (
      "draw_plus",
      "draw_close",
      "draw_refresh",
      "draw_trash",
      "draw_folder",
      "draw_arrow_up",
      "draw_arrow_down",
      "draw_download",
      "draw_upload",
      "draw_file_plus",
      "draw_list_import",
      "draw_update",
      "draw_update_all",
      "draw_info",
      "draw_autoload_on",
      "draw_autoload_off",
      "draw_check_all",
      "draw_power_off",
      "draw_external_link",
  )
  for tmp_scheme in (_theme.DARK, _theme.LIGHT):
    tmp_palette = _theme.palette_for(tmp_scheme)
    for tmp_name in tmp_drawer_names:
      tmp_drawer = getattr(_icons, tmp_name)
      tmp_icon = _icons.make_icon(tmp_drawer, 16, tmp_palette.text_primary)
      for tmp_scale in (1.0, 2.0):
        tmp_pixmap = tmp_icon.pixmap(qt.QtCore.QSize(16, 16), tmp_scale)
        assert not tmp_pixmap.isNull(), (tmp_name, tmp_scale)
        assert _has_non_transparent_pixels(tmp_pixmap), (tmp_name, tmp_scale)


def test_distinct_autoload_and_update_icons() -> None:
  """Autoload on/off, update, update-all, and refresh icons differ cleanly."""
  _ensure_qt()
  tmp_color = _theme.DARK_PALETTE.text_primary
  tmp_on = _image_bytes(
      _icons.make_icon(_icons.draw_autoload_on, 16, tmp_color).pixmap(
          qt.QtCore.QSize(16, 16), 2.0
      )
  )
  tmp_off = _image_bytes(
      _icons.make_icon(_icons.draw_autoload_off, 16, tmp_color).pixmap(
          qt.QtCore.QSize(16, 16), 2.0
      )
  )
  tmp_update = _image_bytes(
      _icons.make_icon(_icons.draw_update, 16, tmp_color).pixmap(
          qt.QtCore.QSize(16, 16), 2.0
      )
  )
  tmp_update_all = _image_bytes(
      _icons.make_icon(_icons.draw_update_all, 16, tmp_color).pixmap(
          qt.QtCore.QSize(16, 16), 2.0
      )
  )
  tmp_refresh = _image_bytes(
      _icons.make_icon(_icons.draw_refresh, 16, tmp_color).pixmap(
          qt.QtCore.QSize(16, 16), 2.0
      )
  )
  tmp_upload = _image_bytes(
      _icons.make_icon(_icons.draw_upload, 16, tmp_color).pixmap(
          qt.QtCore.QSize(16, 16), 2.0
      )
  )
  tmp_arrow_up = _image_bytes(
      _icons.make_icon(_icons.draw_arrow_up, 16, tmp_color).pixmap(
          qt.QtCore.QSize(16, 16), 2.0
      )
  )
  assert tmp_on != tmp_off
  assert tmp_update != tmp_update_all
  assert tmp_update != tmp_refresh
  assert tmp_update_all != tmp_refresh
  assert tmp_update != tmp_upload
  assert tmp_update_all != tmp_upload
  assert tmp_update != tmp_arrow_up
  assert tmp_update_all != tmp_arrow_up

  tmp_update_img = (
      _icons.make_icon(_icons.draw_update, 16, tmp_color)
      .pixmap(qt.QtCore.QSize(16, 16), 2.0)
      .toImage()
  )
  assert tmp_update_img.pixelColor(16, 16).alpha() == 0

  tmp_update_all_img = (
      _icons.make_icon(_icons.draw_update_all, 16, tmp_color)
      .pixmap(qt.QtCore.QSize(16, 16), 2.0)
      .toImage()
  )
  for tmp_x in range(12, 21):
    for tmp_y in range(12, 21):
      assert tmp_update_all_img.pixelColor(tmp_x, tmp_y).alpha() == 0


def test_build_plugin_manager_stylesheet_dark_and_light() -> None:
  """Stylesheets differ by scheme, stay scoped, and use palette tokens."""
  tmp_dark_qss = _theme.build_plugin_manager_stylesheet(_theme.DARK_PALETTE)
  tmp_light_qss = _theme.build_plugin_manager_stylesheet(_theme.LIGHT_PALETTE)

  assert tmp_dark_qss != tmp_light_qss
  for tmp_qss, tmp_palette in (
      (tmp_dark_qss, _theme.DARK_PALETTE),
      (tmp_light_qss, _theme.LIGHT_PALETTE),
  ):
    assert "#pymol3_plugin_manager" in tmp_qss
    assert "#pymol3_plugin_batch_dialog" in tmp_qss
    assert "#pymol3_plugin_info_dialog" in tmp_qss
    assert "#pymol3_plugin_remove_dialog" in tmp_qss
    assert "#plugin_remove_list_card" in tmp_qss
    assert "#plugin_list_surface" in tmp_qss
    assert "#batch_autoload_chip" in tmp_qss
    assert "QLabel[badge='licence']" in tmp_qss
    assert "QToolButton[variant='primary']" in tmp_qss
    assert "QToolButton[variant='primary']:disabled" in tmp_qss
    assert "QToolButton[variant='info']" in tmp_qss
    assert "QToolButton[variant='danger']:hover" in tmp_qss
    assert f"border-color: {tmp_palette.danger};" in tmp_qss
    assert (
        "#pymol3_plugin_batch_dialog QPushButton[variant='primary']"
        in tmp_qss
    )
    assert "QPushButton[variant='danger']" in tmp_qss
    assert "QTabBar::tab:selected" in tmp_qss
    assert "#startup_paths_list" in tmp_qss
    assert "QListWidget#startup_paths_list:focus" in tmp_qss
    assert "outline: none;" in tmp_qss
    assert "#plugin_info_meta_card" in tmp_qss
    assert "QToolTip" in tmp_qss
    assert "#pymol3_plugin_manager QAbstractScrollArea::corner" in tmp_qss
    assert "#pymol3_plugin_manager QScrollBar:vertical" in tmp_qss
    assert "#pymol3_plugin_batch_dialog QScrollBar:vertical" in tmp_qss
    assert "#pymol3_plugin_info_dialog QScrollBar:vertical" in tmp_qss
    assert "#pymol3_plugin_remove_dialog QScrollBar:vertical" in tmp_qss
    assert "border-radius: 4px;" in tmp_qss
    assert "QProgressBar#catalog_refresh_progress" in tmp_qss
    assert "QProgressBar#catalog_refresh_progress::chunk" in tmp_qss
    assert (
        "#pymol3_plugin_manager QProgressBar#resolve_install_progress"
        in tmp_qss
    )
    assert (
        "#pymol3_plugin_manager "
        "QProgressBar#resolve_install_progress::chunk" in tmp_qss
    )
    assert "QPushButton[role='filter_chip']" in tmp_qss
    assert "QPushButton[role='filter_chip']:checked" in tmp_qss
    assert (
        "#pymol3_plugin_batch_dialog QProgressBar#batch_install_progress"
        in tmp_qss
    )
    assert (
        "#pymol3_plugin_batch_dialog "
        "QProgressBar#batch_install_progress::chunk" in tmp_qss
    )
    assert "QScrollBar::up-arrow" in tmp_qss
    assert "QScrollBar:horizontal" in tmp_qss
    assert "QScrollBar::handle:vertical:pressed" in tmp_qss
    assert tmp_palette.surface_panel in tmp_qss
    assert tmp_palette.surface_list in tmp_qss
    assert tmp_palette.tooltip_bg in tmp_qss
    assert tmp_palette.scrollbar_pressed in tmp_qss
    assert tmp_palette.accent in tmp_qss
    assert tmp_palette.info in tmp_qss
