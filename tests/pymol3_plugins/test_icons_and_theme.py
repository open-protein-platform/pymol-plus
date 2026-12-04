# SPDX-License-Identifier: BSD-3-Clause
"""Tests for the folder vector icon and Plugin Manager theme stylesheet."""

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
  """Ensures an offscreen ``QApplication`` exists before painting pixmaps."""
  if qt.QtWidgets.QApplication.instance() is None:
    _APPLICATION.append(qt.QtWidgets.QApplication(["pymol3-icon-tests"]))


def _has_non_transparent_pixels(pixmap) -> bool:
  """Returns True when at least one pixel in ``pixmap`` has non-zero alpha.

  Args:
    pixmap: Rendered ``QPixmap``.

  Returns:
    True when the pixmap is non-empty.
  """
  tmp_image = pixmap.toImage()
  for tmp_x in range(tmp_image.width()):
    for tmp_y in range(tmp_image.height()):
      if tmp_image.pixelColor(tmp_x, tmp_y).alpha() > 0:
        return True
  return False


def test_draw_folder_renders_in_dark_and_light_modes() -> None:
  """``draw_folder`` renders visible pixmaps in dark and light palettes."""
  _ensure_qt()
  for tmp_scheme in (_theme.DARK, _theme.LIGHT):
    tmp_palette = _theme.palette_for(tmp_scheme)
    tmp_icon = _icons.make_icon(
        _icons.draw_folder, 16, tmp_palette.text_primary
    )
    tmp_pixmap = tmp_icon.pixmap(qt.QtCore.QSize(16, 16))
    assert not tmp_pixmap.isNull()
    assert _has_non_transparent_pixels(tmp_pixmap)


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
    assert tmp_palette.surface_panel in tmp_qss
    assert tmp_palette.accent in tmp_qss
