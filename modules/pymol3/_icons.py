# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Resolution-independent QPainter vector icons for PyMOL+ panels."""

from __future__ import annotations

import math
from collections.abc import Callable

import pymol.Qt
from pymol3 import _theme

QtCore = pymol.Qt.QtCore
"""QtCore module from PyMOL's active Qt binding."""

QtGui = pymol.Qt.QtGui
"""QtGui module from PyMOL's active Qt binding."""

IconDrawer = Callable[[QtGui.QPainter, QtCore.QRectF, object], None]
"""Callable rendering a vector icon inside a rectangle with a color."""


def painter_device_scale(painter: QtGui.QPainter) -> float:
  """Returns the active device pixel ratio of painter's paint device.

  Args:
    painter: Active Qt painter.

  Returns:
    Positive physical pixel ratio (at least 1.0).
  """
  tmp_device = painter.device()
  if tmp_device is not None and hasattr(tmp_device, "devicePixelRatioF"):
    return max(1.0, float(tmp_device.devicePixelRatioF()))
  return 1.0


def _configure_stroke(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
    stroke_scale: float = 0.095,
) -> QtGui.QColor:
  """Configures antialiasing and a device-pixel-snapped stroke pen.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box in logical coordinates.
    color: Token color string or QColor.
    stroke_scale: Pen thickness as a fraction of min(width, height).

  Returns:
    Resolved QtGui.QColor.
  """
  tmp_color, _scale, _pen_px = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=stroke_scale
  )
  return tmp_color


def _configure_pixel_stroke(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
    stroke_scale: float = 0.088,
) -> tuple[QtGui.QColor, float, int]:
  """Configures antialiasing and returns physical pen pixel metrics.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box in logical coordinates.
    color: Token color string or QColor.
    stroke_scale: Pen thickness as a fraction of min(width, height).

  Returns:
    Tuple of (resolved QColor, device scale ratio, physical pen width px).
  """
  tmp_color = (
      color
      if isinstance(color, QtGui.QColor)
      else _theme.parse_color(str(color))
  )
  tmp_side = max(1.0, min(rectangle.width(), rectangle.height()))
  tmp_scale = painter_device_scale(painter)
  tmp_raw_stroke = max(1.0, tmp_side * stroke_scale)
  tmp_physical_px = max(1, round(tmp_raw_stroke * tmp_scale))
  tmp_snapped_stroke = tmp_physical_px / tmp_scale
  tmp_pen = QtGui.QPen(
      tmp_color,
      tmp_snapped_stroke,
      QtCore.Qt.PenStyle.SolidLine,
      QtCore.Qt.PenCapStyle.RoundCap,
      QtCore.Qt.PenJoinStyle.RoundJoin,
  )
  painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
  painter.setPen(tmp_pen)
  painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
  return tmp_color, tmp_scale, tmp_physical_px


def _snap_coord(
    value: float, scale: float, physical_pen_px: int
) -> float:
  """Snaps a logical coordinate to an exact pixel center or edge.

  Args:
    value: Logical axis coordinate.
    scale: Active device pixel ratio.
    physical_pen_px: Rounded physical stroke width in pixels.

  Returns:
    Pixel-aligned logical coordinate.
  """
  if physical_pen_px % 2 == 1:
    return (round(value * scale - 0.5) + 0.5) / scale
  return round(value * scale) / scale


def _grid_point(
    rectangle: QtCore.QRectF,
    x16: float,
    y16: float,
    scale: float,
    physical_pen_px: int,
) -> QtCore.QPointF:
  """Maps a 16x16 grid point into rectangle snapped to physical pixels.

  Args:
    rectangle: Target bounding box in logical coordinates.
    x16: Horizontal grid coordinate in [0, 16].
    y16: Vertical grid coordinate in [0, 16].
    scale: Active device pixel ratio.
    physical_pen_px: Physical stroke width in pixels.

  Returns:
    Pixel-aligned QPointF inside rectangle.
  """
  tmp_raw_x = rectangle.left() + rectangle.width() * (x16 / 16.0)
  tmp_raw_y = rectangle.top() + rectangle.height() * (y16 / 16.0)
  return QtCore.QPointF(
      _snap_coord(tmp_raw_x, scale, physical_pen_px),
      _snap_coord(tmp_raw_y, scale, physical_pen_px),
  )


def _grid_rect(
    rectangle: QtCore.QRectF,
    x16: float,
    y16: float,
    width16: float,
    height16: float,
    scale: float,
    physical_pen_px: int,
) -> QtCore.QRectF:
  """Maps a 16x16 grid rectangle into rectangle snapped to pixels.

  Args:
    rectangle: Target bounding box in logical coordinates.
    x16: Left edge on a 16x16 grid.
    y16: Top edge on a 16x16 grid.
    width16: Width on a 16x16 grid.
    height16: Height on a 16x16 grid.
    scale: Active device pixel ratio.
    physical_pen_px: Physical stroke width in pixels.

  Returns:
    Pixel-aligned QRectF inside rectangle.
  """
  tmp_top_left = _grid_point(
      rectangle, x16, y16, scale, physical_pen_px
  )
  tmp_bottom_right = _grid_point(
      rectangle, x16 + width16, y16 + height16, scale, physical_pen_px
  )
  return QtCore.QRectF(tmp_top_left, tmp_bottom_right)


def _point(
    rectangle: QtCore.QRectF, fraction_x: float, fraction_y: float
) -> QtCore.QPointF:
  """Maps normalized [0, 1] fractions into rectangle coordinates.

  Args:
    rectangle: Target bounding box.
    fraction_x: Normalized horizontal offset.
    fraction_y: Normalized vertical offset.

  Returns:
    Scaled QPointF inside rectangle.
  """
  return QtCore.QPointF(
      rectangle.left() + rectangle.width() * fraction_x,
      rectangle.top() + rectangle.height() * fraction_y,
  )


def draw_plus(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a centered pixel-aligned plus icon.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.09
  )
  painter.drawLine(
      _grid_point(rectangle, 8.0, 3.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 13.0, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 3.0, 8.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 13.0, 8.0, tmp_scale, tmp_pen),
  )
  painter.restore()


def draw_close(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a crisp symmetrical cross icon.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.09
  )
  painter.drawLine(
      _grid_point(rectangle, 4.0, 4.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 12.0, 12.0, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 12.0, 4.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 4.0, 12.0, tmp_scale, tmp_pen),
  )
  painter.restore()


def draw_refresh(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a circular refresh arrow icon.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.09
  )
  tmp_arc_rect = _grid_rect(
      rectangle, 2.5, 2.5, 11.0, 11.0, tmp_scale, tmp_pen
  )
  painter.drawArc(tmp_arc_rect, 38 * 16, 286 * 16)
  tmp_tip = _grid_point(rectangle, 12.5, 5.2, tmp_scale, tmp_pen)
  painter.drawLine(
      tmp_tip, _grid_point(rectangle, 12.5, 2.5, tmp_scale, tmp_pen)
  )
  painter.drawLine(
      tmp_tip, _grid_point(rectangle, 9.8, 5.2, tmp_scale, tmp_pen)
  )
  painter.restore()


def draw_camera(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a minimalist viewport frame icon with focal circle.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.085)
  tmp_body = QtCore.QRectF(
      rectangle.left() + rectangle.width() * 0.16,
      rectangle.top() + rectangle.height() * 0.24,
      rectangle.width() * 0.68,
      rectangle.height() * 0.52,
  )
  painter.drawRoundedRect(tmp_body, 3.0, 3.0)
  tmp_lens = QtCore.QRectF(
      rectangle.left() + rectangle.width() * 0.38,
      rectangle.top() + rectangle.height() * 0.38,
      rectangle.width() * 0.24,
      rectangle.height() * 0.24,
  )
  painter.drawEllipse(tmp_lens)
  painter.restore()


def draw_drag_grip(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a vertical six-dot drag-reorder grip handle.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Dot fill color string or QColor.
  """
  painter.save()
  tmp_color = _configure_stroke(painter, rectangle, color)
  painter.setPen(QtCore.Qt.PenStyle.NoPen)
  painter.setBrush(tmp_color)
  tmp_radius = max(1.0, min(rectangle.width(), rectangle.height()) * 0.085)
  for tmp_row_fraction in (0.24, 0.50, 0.76):
    for tmp_column_fraction in (0.33, 0.67):
      painter.drawEllipse(
          _point(rectangle, tmp_column_fraction, tmp_row_fraction),
          tmp_radius,
          tmp_radius,
      )
  painter.restore()


def draw_warning(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a clean triangle warning icon for inline notice banners.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.09)
  tmp_triangle = QtGui.QPolygonF(
      [
          _point(rectangle, 0.50, 0.18),
          _point(rectangle, 0.84, 0.80),
          _point(rectangle, 0.16, 0.80),
      ]
  )
  painter.drawPolygon(tmp_triangle)
  painter.drawLine(
      _point(rectangle, 0.50, 0.40), _point(rectangle, 0.50, 0.58)
  )
  painter.drawPoint(_point(rectangle, 0.50, 0.70))
  painter.restore()


def draw_rename(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a minimal pencil icon for rename menu actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.085)
  tmp_shaft = QtGui.QPolygonF(
      [
          _point(rectangle, 0.22, 0.78),
          _point(rectangle, 0.26, 0.60),
          _point(rectangle, 0.66, 0.20),
          _point(rectangle, 0.80, 0.34),
          _point(rectangle, 0.40, 0.74),
      ]
  )
  painter.drawPolygon(tmp_shaft)
  painter.restore()


def draw_trash(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a clean pixel-aligned trash bin icon for delete actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.085
  )
  painter.drawLine(
      _grid_point(rectangle, 3.0, 4.5, tmp_scale, tmp_pen),
      _grid_point(rectangle, 13.0, 4.5, tmp_scale, tmp_pen),
  )
  tmp_handle = QtGui.QPainterPath()
  tmp_handle.moveTo(_grid_point(rectangle, 6.0, 4.5, tmp_scale, tmp_pen))
  tmp_handle.lineTo(_grid_point(rectangle, 6.0, 2.5, tmp_scale, tmp_pen))
  tmp_handle.lineTo(_grid_point(rectangle, 10.0, 2.5, tmp_scale, tmp_pen))
  tmp_handle.lineTo(_grid_point(rectangle, 10.0, 4.5, tmp_scale, tmp_pen))
  painter.drawPath(tmp_handle)
  tmp_bucket = QtGui.QPainterPath()
  tmp_bucket.moveTo(_grid_point(rectangle, 4.2, 4.5, tmp_scale, tmp_pen))
  tmp_bucket.lineTo(_grid_point(rectangle, 4.8, 13.5, tmp_scale, tmp_pen))
  tmp_bucket.lineTo(_grid_point(rectangle, 11.2, 13.5, tmp_scale, tmp_pen))
  tmp_bucket.lineTo(_grid_point(rectangle, 11.8, 4.5, tmp_scale, tmp_pen))
  painter.drawPath(tmp_bucket)
  painter.drawLine(
      _grid_point(rectangle, 6.8, 7.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 6.8, 11.2, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 9.2, 7.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 9.2, 11.2, tmp_scale, tmp_pen),
  )
  painter.restore()


def draw_folder(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a pixel-aligned minimalist folder outline icon.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.085
  )
  tmp_outline = QtGui.QPolygonF(
      [
          _grid_point(rectangle, 2.0, 3.5, tmp_scale, tmp_pen),
          _grid_point(rectangle, 6.2, 3.5, tmp_scale, tmp_pen),
          _grid_point(rectangle, 7.6, 5.2, tmp_scale, tmp_pen),
          _grid_point(rectangle, 14.0, 5.2, tmp_scale, tmp_pen),
          _grid_point(rectangle, 14.0, 12.5, tmp_scale, tmp_pen),
          _grid_point(rectangle, 2.0, 12.5, tmp_scale, tmp_pen),
      ]
  )
  painter.drawPolygon(tmp_outline)
  painter.restore()


def draw_external_link(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a pixel-aligned open-box with top-right arrow icon.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.088
  )
  tmp_box = QtGui.QPolygonF(
      [
          _grid_point(rectangle, 8.2, 3.0, tmp_scale, tmp_pen),
          _grid_point(rectangle, 2.5, 3.0, tmp_scale, tmp_pen),
          _grid_point(rectangle, 2.5, 13.5, tmp_scale, tmp_pen),
          _grid_point(rectangle, 13.0, 13.5, tmp_scale, tmp_pen),
          _grid_point(rectangle, 13.0, 7.8, tmp_scale, tmp_pen),
      ]
  )
  painter.drawPolyline(tmp_box)
  painter.drawLine(
      _grid_point(rectangle, 7.5, 8.5, tmp_scale, tmp_pen),
      _grid_point(rectangle, 13.5, 2.5, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 9.8, 2.5, tmp_scale, tmp_pen),
      _grid_point(rectangle, 13.5, 2.5, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 13.5, 2.5, tmp_scale, tmp_pen),
      _grid_point(rectangle, 13.5, 6.2, tmp_scale, tmp_pen),
  )
  painter.restore()


def draw_arrow_up(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a pixel-aligned upward arrow icon for move-up actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.09
  )
  painter.drawLine(
      _grid_point(rectangle, 8.0, 3.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 13.0, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 4.0, 7.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 3.0, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 12.0, 7.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 3.0, tmp_scale, tmp_pen),
  )
  painter.restore()


def draw_arrow_down(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a pixel-aligned downward arrow icon for move-down actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.09
  )
  painter.drawLine(
      _grid_point(rectangle, 8.0, 3.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 13.0, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 4.0, 9.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 13.0, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 12.0, 9.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 13.0, tmp_scale, tmp_pen),
  )
  painter.restore()


def draw_download(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a pixel-aligned downward arrow into a tray for install actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.09
  )
  painter.drawLine(
      _grid_point(rectangle, 8.0, 2.5, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 10.0, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 5.0, 7.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 10.0, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 11.0, 7.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 10.0, tmp_scale, tmp_pen),
  )
  tmp_tray = QtGui.QPolygonF(
      [
          _grid_point(rectangle, 3.0, 10.5, tmp_scale, tmp_pen),
          _grid_point(rectangle, 3.0, 13.5, tmp_scale, tmp_pen),
          _grid_point(rectangle, 13.0, 13.5, tmp_scale, tmp_pen),
          _grid_point(rectangle, 13.0, 10.5, tmp_scale, tmp_pen),
      ]
  )
  painter.drawPolyline(tmp_tray)
  painter.restore()


def draw_upload(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a pixel-aligned upward arrow from a tray for export actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.09
  )
  painter.drawLine(
      _grid_point(rectangle, 8.0, 10.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 2.5, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 5.0, 5.5, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 2.5, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 11.0, 5.5, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 2.5, tmp_scale, tmp_pen),
  )
  tmp_tray = QtGui.QPolygonF(
      [
          _grid_point(rectangle, 3.0, 10.5, tmp_scale, tmp_pen),
          _grid_point(rectangle, 3.0, 13.5, tmp_scale, tmp_pen),
          _grid_point(rectangle, 13.0, 13.5, tmp_scale, tmp_pen),
          _grid_point(rectangle, 13.0, 10.5, tmp_scale, tmp_pen),
      ]
  )
  painter.drawPolyline(tmp_tray)
  painter.restore()


def draw_file_plus(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a pixel-aligned document outline with a plus mark.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.085
  )
  tmp_page = QtGui.QPolygonF(
      [
          _grid_point(rectangle, 3.5, 2.0, tmp_scale, tmp_pen),
          _grid_point(rectangle, 9.5, 2.0, tmp_scale, tmp_pen),
          _grid_point(rectangle, 12.5, 5.0, tmp_scale, tmp_pen),
          _grid_point(rectangle, 12.5, 14.0, tmp_scale, tmp_pen),
          _grid_point(rectangle, 3.5, 14.0, tmp_scale, tmp_pen),
      ]
  )
  painter.drawPolygon(tmp_page)
  tmp_fold = QtGui.QPainterPath()
  tmp_fold.moveTo(_grid_point(rectangle, 9.5, 2.0, tmp_scale, tmp_pen))
  tmp_fold.lineTo(_grid_point(rectangle, 9.5, 5.0, tmp_scale, tmp_pen))
  tmp_fold.lineTo(_grid_point(rectangle, 12.5, 5.0, tmp_scale, tmp_pen))
  painter.drawPath(tmp_fold)
  painter.drawLine(
      _grid_point(rectangle, 8.0, 7.5, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 11.5, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 6.0, 9.5, tmp_scale, tmp_pen),
      _grid_point(rectangle, 10.0, 9.5, tmp_scale, tmp_pen),
  )
  painter.restore()


def draw_list_import(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a pixel-aligned list sheet with an inward import arrow.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.085
  )
  tmp_path = QtGui.QPainterPath()
  tmp_path.moveTo(_grid_point(rectangle, 8.2, 13.5, tmp_scale, tmp_pen))
  tmp_path.lineTo(_grid_point(rectangle, 2.5, 13.5, tmp_scale, tmp_pen))
  tmp_path.lineTo(_grid_point(rectangle, 2.5, 2.5, tmp_scale, tmp_pen))
  tmp_path.lineTo(_grid_point(rectangle, 10.5, 2.5, tmp_scale, tmp_pen))
  tmp_path.lineTo(_grid_point(rectangle, 10.5, 5.2, tmp_scale, tmp_pen))
  painter.drawPath(tmp_path)
  painter.drawLine(
      _grid_point(rectangle, 4.5, 5.2, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.5, 5.2, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 4.5, 8.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.5, 8.0, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 4.5, 10.8, tmp_scale, tmp_pen),
      _grid_point(rectangle, 7.5, 10.8, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 11.8, 6.8, tmp_scale, tmp_pen),
      _grid_point(rectangle, 11.8, 13.2, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 9.8, 11.2, tmp_scale, tmp_pen),
      _grid_point(rectangle, 11.8, 13.2, tmp_scale, tmp_pen),
  )
  painter.drawLine(
      _grid_point(rectangle, 13.8, 11.2, tmp_scale, tmp_pen),
      _grid_point(rectangle, 11.8, 13.2, tmp_scale, tmp_pen),
  )
  painter.restore()


def _smooth_point(
    rectangle: QtCore.QRectF, x16: float, y16: float
) -> QtCore.QPointF:
  """Maps unquantized 16x16 grid coordinates into rectangle.

  Args:
    rectangle: Target bounding box in logical coordinates.
    x16: Horizontal coordinate in [0, 16].
    y16: Vertical coordinate in [0, 16].

  Returns:
    Floating-point QPointF inside rectangle.
  """
  return QtCore.QPointF(
      rectangle.left() + rectangle.width() * (x16 / 16.0),
      rectangle.top() + rectangle.height() * (y16 / 16.0),
  )


def _render_supersampled(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    draw_fn: Callable[[QtGui.QPainter, QtCore.QRectF], None],
    supersample: float = 4.0,
) -> None:
  """Renders draw_fn at supersample resolution then downsamples smoothly.

  Args:
    painter: Destination Qt painter.
    rectangle: Target bounding box in destination logical coordinates.
    draw_fn: Callback receiving (sub_painter, local_rect) at local origin.
    supersample: Internal oversampling multiplier above display scale.
  """
  tmp_scale = painter_device_scale(painter)
  tmp_factor = tmp_scale * max(1.0, float(supersample))
  tmp_width = max(1.0, rectangle.width())
  tmp_height = max(1.0, rectangle.height())
  tmp_image = QtGui.QImage(
      max(1, round(tmp_width * tmp_factor)),
      max(1, round(tmp_height * tmp_factor)),
      QtGui.QImage.Format.Format_ARGB32_Premultiplied,
  )
  tmp_image.setDevicePixelRatio(tmp_factor)
  tmp_image.fill(QtCore.Qt.GlobalColor.transparent)
  tmp_sub_painter = QtGui.QPainter(tmp_image)
  try:
    tmp_sub_painter.setRenderHint(
        QtGui.QPainter.RenderHint.Antialiasing, True
    )
    tmp_sub_painter.setRenderHint(
        QtGui.QPainter.RenderHint.SmoothPixmapTransform, True
    )
    draw_fn(tmp_sub_painter, QtCore.QRectF(0.0, 0.0, tmp_width, tmp_height))
  finally:
    tmp_sub_painter.end()

  painter.save()
  painter.setRenderHint(QtGui.QPainter.RenderHint.SmoothPixmapTransform, True)
  painter.drawImage(rectangle, tmp_image)
  painter.restore()


def _draw_smooth_arc_arrowhead(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    radius16: float,
    angle_degrees: float,
) -> None:
  """Draws a smooth unquantized clockwise arrowhead along a circular arc.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    radius16: Circle radius in 16x16 grid units around (8, 8).
    angle_degrees: Qt arc endpoint angle in degrees.
  """
  tmp_theta = math.radians(angle_degrees)
  tmp_radial_x = math.cos(tmp_theta)
  tmp_radial_y = -math.sin(tmp_theta)
  tmp_tangent_x = math.sin(tmp_theta)
  tmp_tangent_y = math.cos(tmp_theta)

  tmp_tip_x = 8.0 + radius16 * tmp_radial_x
  tmp_tip_y = 8.0 + radius16 * tmp_radial_y
  tmp_back_x = tmp_tip_x - 2.0 * tmp_tangent_x
  tmp_back_y = tmp_tip_y - 2.0 * tmp_tangent_y

  tmp_tip = _smooth_point(rectangle, tmp_tip_x, tmp_tip_y)
  tmp_outer = _smooth_point(
      rectangle,
      tmp_back_x + 1.35 * tmp_radial_x,
      tmp_back_y + 1.35 * tmp_radial_y,
  )
  tmp_inner = _smooth_point(
      rectangle,
      tmp_back_x - 1.35 * tmp_radial_x,
      tmp_back_y - 1.35 * tmp_radial_y,
  )
  painter.drawLine(tmp_tip, tmp_outer)
  painter.drawLine(tmp_tip, tmp_inner)


def _configure_smooth_pen(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
    stroke_scale: float = 0.095,
) -> None:
  """Configures an antialiased round-cap pen on a supersampled painter.

  Args:
    painter: Supersampled Qt painter.
    rectangle: Local icon bounding box.
    color: Stroke color string or QColor.
    stroke_scale: Pen thickness fraction of icon side length.
  """
  tmp_color = (
      color
      if isinstance(color, QtGui.QColor)
      else _theme.parse_color(str(color))
  )
  tmp_side = max(1.0, min(rectangle.width(), rectangle.height()))
  tmp_width = max(1.35, tmp_side * stroke_scale)
  tmp_pen = QtGui.QPen(
      tmp_color,
      tmp_width,
      QtCore.Qt.PenStyle.SolidLine,
      QtCore.Qt.PenCapStyle.RoundCap,
      QtCore.Qt.PenJoinStyle.RoundJoin,
  )
  painter.setPen(tmp_pen)
  painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)


def draw_update(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws supersampled open-center opposing clockwise sync arrows.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """

  def _paint(sub_painter: QtGui.QPainter, box: QtCore.QRectF) -> None:
    """Paints dual opposing update arcs at 4x resolution into box.

    Args:
      sub_painter: Oversampled QPainter.
      box: Local icon bounding rectangle.
    """
    _configure_smooth_pen(sub_painter, box, color, stroke_scale=0.095)
    tmp_arc_rect = QtCore.QRectF(
        _smooth_point(box, 2.2, 2.2), _smooth_point(box, 13.8, 13.8)
    )
    for tmp_angle_deg in (28, 208):
      sub_painter.drawArc(tmp_arc_rect, tmp_angle_deg * 16, 128 * 16)
      _draw_smooth_arc_arrowhead(
          sub_painter, box, 5.8, float(tmp_angle_deg)
      )

  _render_supersampled(painter, rectangle, _paint, supersample=4.0)


def draw_update_all(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws supersampled open-center triple-arc sync arrows for Update All.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """

  def _paint(sub_painter: QtGui.QPainter, box: QtCore.QRectF) -> None:
    """Paints triple sync update arcs at 4x resolution into box.

    Args:
      sub_painter: Oversampled QPainter.
      box: Local icon bounding rectangle.
    """
    _configure_smooth_pen(sub_painter, box, color, stroke_scale=0.092)
    tmp_radius16 = 5.6
    tmp_arc_rect = QtCore.QRectF(
        _smooth_point(box, 8.0 - tmp_radius16, 8.0 - tmp_radius16),
        _smooth_point(box, 8.0 + tmp_radius16, 8.0 + tmp_radius16),
    )
    for tmp_angle_deg in (30, 150, 270):
      sub_painter.drawArc(tmp_arc_rect, tmp_angle_deg * 16, 78 * 16)
      _draw_smooth_arc_arrowhead(
          sub_painter, box, tmp_radius16, float(tmp_angle_deg)
      )

  _render_supersampled(painter, rectangle, _paint, supersample=4.0)


def draw_info(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a pixel-aligned circle-i icon for plugin info actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  tmp_color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.085
  )
  tmp_circle = _grid_rect(
      rectangle, 2.0, 2.0, 12.0, 12.0, tmp_scale, tmp_pen
  )
  painter.drawEllipse(tmp_circle)
  painter.drawLine(
      _grid_point(rectangle, 8.0, 7.2, tmp_scale, tmp_pen),
      _grid_point(rectangle, 8.0, 11.4, tmp_scale, tmp_pen),
  )
  painter.setPen(QtCore.Qt.PenStyle.NoPen)
  painter.setBrush(tmp_color)
  tmp_dot_radius = max(0.85, (tmp_pen / tmp_scale) * 0.68)
  painter.drawEllipse(
      _grid_point(rectangle, 8.0, 4.9, tmp_scale, tmp_pen),
      tmp_dot_radius,
      tmp_dot_radius,
  )
  painter.restore()


def draw_autoload_on(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a pill toggle switch in the ON position for enabling autoload.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke and knob color string or QColor.
  """
  painter.save()
  tmp_color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.088
  )
  tmp_track = _grid_rect(
      rectangle, 1.5, 4.5, 13.0, 7.0, tmp_scale, tmp_pen
  )
  tmp_radius = tmp_track.height() * 0.5
  tmp_fill = QtGui.QColor(tmp_color)
  tmp_fill.setAlpha(44)
  painter.setBrush(tmp_fill)
  painter.drawRoundedRect(tmp_track, tmp_radius, tmp_radius)
  painter.setPen(QtCore.Qt.PenStyle.NoPen)
  painter.setBrush(tmp_color)
  tmp_knob_radius = tmp_track.height() * 0.30
  painter.drawEllipse(
      _grid_point(rectangle, 11.0, 8.0, tmp_scale, tmp_pen),
      tmp_knob_radius,
      tmp_knob_radius,
  )
  painter.restore()


def draw_autoload_off(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a pill toggle switch in the OFF position for disabling autoload.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  tmp_color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.088
  )
  tmp_track = _grid_rect(
      rectangle, 1.5, 4.5, 13.0, 7.0, tmp_scale, tmp_pen
  )
  tmp_radius = tmp_track.height() * 0.5
  painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
  painter.drawRoundedRect(tmp_track, tmp_radius, tmp_radius)
  tmp_knob_color = QtGui.QColor(tmp_color)
  tmp_knob_radius = tmp_track.height() * 0.27
  painter.setPen(QtGui.QPen(tmp_knob_color, tmp_pen / tmp_scale))
  painter.drawEllipse(
      _grid_point(rectangle, 5.0, 8.0, tmp_scale, tmp_pen),
      tmp_knob_radius,
      tmp_knob_radius,
  )
  painter.restore()


def draw_check_all(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws the autoload-on switch icon for backwards compatibility.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  draw_autoload_on(painter, rectangle, color)


def draw_power_off(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws the autoload-off switch icon for backwards compatibility.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  draw_autoload_off(painter, rectangle, color)


class _VectorIconEngine(QtGui.QIconEngine):
  """Resolution-independent QIconEngine drawing via IconDrawer."""

  def __init__(self, drawer: IconDrawer, color: object) -> None:
    """Stores the vector drawing callback and semantic icon color.

    Args:
      drawer: Drawing callback accepting (painter, rectangle, color).
      color: Icon color token string or QColor.
    """
    super().__init__()
    self._drawer = drawer
    """Callable rendering the vector icon shape."""
    self._color = color
    """Resolved or string color used when painting."""

  def paint(
      self,
      painter: QtGui.QPainter,
      rectangle: QtCore.QRect,
      mode: QtGui.QIcon.Mode,
      _state: QtGui.QIcon.State,
  ) -> None:
    """Paints the vector icon inside rectangle, dimming disabled mode.

    Args:
      painter: Active Qt painter.
      rectangle: Target rectangle in logical coordinates.
      mode: Active Qt icon mode.
      _state: Qt icon on/off state (unused).
    """
    if mode == QtGui.QIcon.Mode.Disabled:
      painter.save()
      painter.setOpacity(0.42)
      self._drawer(painter, QtCore.QRectF(rectangle), self._color)
      painter.restore()
      return
    self._drawer(painter, QtCore.QRectF(rectangle), self._color)

  def pixmap(
      self,
      size: QtCore.QSize,
      mode: QtGui.QIcon.Mode,
      state: QtGui.QIcon.State,
  ) -> QtGui.QPixmap:
    """Renders a 1.0x QPixmap of the vector icon at size.

    Args:
      size: Logical pixmap dimensions.
      mode: Active Qt icon mode.
      state: Qt icon state.

    Returns:
      Rendered QtGui.QPixmap.
    """
    return self.scaledPixmap(size, mode, state, 1.0)

  def scaledPixmap(
      self,
      size: QtCore.QSize,
      mode: QtGui.QIcon.Mode,
      state: QtGui.QIcon.State,
      scale: float,
  ) -> QtGui.QPixmap:
    """Renders a HiDPI QPixmap tailored to the target display scale.

    Args:
      size: Logical pixmap dimensions.
      mode: Active Qt icon mode.
      state: Qt icon state.
      scale: Monitor or window device pixel ratio.

    Returns:
      Rendered QtGui.QPixmap sized to physical pixels and tagged scale.
    """
    tmp_scale = max(1.0, float(scale))
    tmp_logical_width = max(1, size.width())
    tmp_logical_height = max(1, size.height())
    tmp_physical_width = max(1, round(tmp_logical_width * tmp_scale))
    tmp_physical_height = max(1, round(tmp_logical_height * tmp_scale))
    tmp_pixmap = QtGui.QPixmap(tmp_physical_width, tmp_physical_height)
    tmp_pixmap.fill(QtCore.Qt.GlobalColor.transparent)
    tmp_pixmap.setDevicePixelRatio(tmp_scale)
    tmp_painter = QtGui.QPainter(tmp_pixmap)
    try:
      self.paint(
          tmp_painter,
          QtCore.QRect(0, 0, tmp_logical_width, tmp_logical_height),
          mode,
          state,
      )
    finally:
      tmp_painter.end()
    return tmp_pixmap

  def clone(self) -> QtGui.QIconEngine:
    """Returns a duplicate _VectorIconEngine instance for Qt copying.

    Returns:
      Fresh _VectorIconEngine sharing drawer and color.
    """
    return _VectorIconEngine(self._drawer, self._color)


def draw_fork(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a minimal pixel-aligned branch/fork icon for session forking.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.085
  )
  painter.drawLine(
      _grid_point(rectangle, 5.0, 3.0, tmp_scale, tmp_pen),
      _grid_point(rectangle, 5.0, 13.0, tmp_scale, tmp_pen),
  )
  tmp_branch = QtGui.QPainterPath()
  tmp_branch.moveTo(_grid_point(rectangle, 5.0, 9.0, tmp_scale, tmp_pen))
  tmp_branch.lineTo(_grid_point(rectangle, 11.0, 6.0, tmp_scale, tmp_pen))
  tmp_branch.lineTo(_grid_point(rectangle, 11.0, 3.0, tmp_scale, tmp_pen))
  painter.drawPath(tmp_branch)
  painter.restore()


def draw_lock(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a minimal pixel-aligned padlock icon for locked sessions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _color, tmp_scale, tmp_pen = _configure_pixel_stroke(
      painter, rectangle, color, stroke_scale=0.085
  )
  tmp_shackle = QtGui.QPainterPath()
  tmp_shackle.moveTo(_grid_point(rectangle, 5.5, 7.0, tmp_scale, tmp_pen))
  tmp_shackle.lineTo(_grid_point(rectangle, 5.5, 4.5, tmp_scale, tmp_pen))
  tmp_shackle.lineTo(_grid_point(rectangle, 10.5, 4.5, tmp_scale, tmp_pen))
  tmp_shackle.lineTo(_grid_point(rectangle, 10.5, 7.0, tmp_scale, tmp_pen))
  painter.drawPath(tmp_shackle)
  painter.drawRect(
      _grid_rect(rectangle, 3.5, 7.0, 9.0, 6.0, tmp_scale, tmp_pen)
  )
  painter.restore()


def make_icon(
    drawer: IconDrawer,
    size: int,
    color: object,
) -> QtGui.QIcon:
  """Builds a resolution-independent QIcon backed by _VectorIconEngine.

  Args:
    drawer: Drawing callback accepting (painter, rectangle, color).
    size: Nominal logical size hint (kept for caller clarity).
    color: Icon color token string or QColor.

  Returns:
    QtGui.QIcon rendering dynamically at any physical display scale.
  """
  del size
  return QtGui.QIcon(_VectorIconEngine(drawer, color))
