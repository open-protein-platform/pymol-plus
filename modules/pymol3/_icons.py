# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Resolution-independent QPainter vector icons for PyMOL+ panels."""

from __future__ import annotations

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
  """Returns the active device pixel ratio of ``painter``'s paint device.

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
    color: Token color string or ``QColor``.
    stroke_scale: Pen thickness as a fraction of min(width, height).

  Returns:
    Resolved ``QtGui.QColor``.
  """
  tmp_color = (
      color
      if isinstance(color, QtGui.QColor)
      else _theme.parse_color(str(color))
  )
  tmp_side = max(1.0, min(rectangle.width(), rectangle.height()))
  tmp_scale = painter_device_scale(painter)
  tmp_raw_stroke = max(1.15, tmp_side * stroke_scale)
  tmp_snapped_stroke = max(1.0, round(tmp_raw_stroke * tmp_scale)) / tmp_scale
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
  return tmp_color


def _point(
    rectangle: QtCore.QRectF, fraction_x: float, fraction_y: float
) -> QtCore.QPointF:
  """Maps normalized ``[0, 1]`` fractions into ``rectangle`` coordinates.

  Args:
    rectangle: Target bounding box.
    fraction_x: Normalized horizontal offset.
    fraction_y: Normalized vertical offset.

  Returns:
    Scaled ``QPointF`` inside ``rectangle``.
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
  """Draws a centered plus icon.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or ``QColor``.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color)
  painter.drawLine(
      _point(rectangle, 0.5, 0.22), _point(rectangle, 0.5, 0.78)
  )
  painter.drawLine(
      _point(rectangle, 0.22, 0.5), _point(rectangle, 0.78, 0.5)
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
    color: Stroke color string or ``QColor``.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color)
  painter.drawLine(
      _point(rectangle, 0.26, 0.26), _point(rectangle, 0.74, 0.74)
  )
  painter.drawLine(
      _point(rectangle, 0.74, 0.26), _point(rectangle, 0.26, 0.74)
  )
  painter.restore()


def draw_refresh(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a circular refresh/update arrow icon.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or ``QColor``.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color)
  tmp_arc_rect = QtCore.QRectF(
      rectangle.left() + rectangle.width() * 0.20,
      rectangle.top() + rectangle.height() * 0.20,
      rectangle.width() * 0.60,
      rectangle.height() * 0.60,
  )
  painter.drawArc(tmp_arc_rect, 40 * 16, 285 * 16)
  tmp_tip = _point(rectangle, 0.78, 0.34)
  painter.drawLine(tmp_tip, _point(rectangle, 0.78, 0.17))
  painter.drawLine(tmp_tip, _point(rectangle, 0.61, 0.34))
  painter.restore()


def draw_camera(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a minimalist viewport/scene frame icon with focal circle.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or ``QColor``.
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
    color: Dot fill color string or ``QColor``.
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
    color: Stroke color string or ``QColor``.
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
    color: Stroke color string or ``QColor``.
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
  """Draws a clean minimal trash bin icon for delete menu actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or ``QColor``.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.085)
  painter.drawLine(
      _point(rectangle, 0.22, 0.28), _point(rectangle, 0.78, 0.28)
  )
  painter.drawLine(
      _point(rectangle, 0.38, 0.18), _point(rectangle, 0.62, 0.18)
  )
  tmp_bucket = QtGui.QPolygonF(
      [
          _point(rectangle, 0.28, 0.28),
          _point(rectangle, 0.33, 0.82),
          _point(rectangle, 0.67, 0.82),
          _point(rectangle, 0.72, 0.28),
      ]
  )
  painter.drawPolyline(tmp_bucket)
  painter.drawLine(
      _point(rectangle, 0.44, 0.42), _point(rectangle, 0.44, 0.68)
  )
  painter.drawLine(
      _point(rectangle, 0.56, 0.42), _point(rectangle, 0.56, 0.68)
  )
  painter.restore()


def draw_folder(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a minimalist folder outline icon for location-picker buttons.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.085)
  tmp_outline = QtGui.QPolygonF(
      [
          _point(rectangle, 0.14, 0.28),
          _point(rectangle, 0.38, 0.28),
          _point(rectangle, 0.46, 0.38),
          _point(rectangle, 0.86, 0.38),
          _point(rectangle, 0.86, 0.78),
          _point(rectangle, 0.14, 0.78),
      ]
  )
  painter.drawPolygon(tmp_outline)
  painter.restore()


def draw_arrow_up(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a clean upward arrow icon for move-up actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.09)
  painter.drawLine(
      _point(rectangle, 0.50, 0.22), _point(rectangle, 0.50, 0.78)
  )
  painter.drawLine(
      _point(rectangle, 0.26, 0.44), _point(rectangle, 0.50, 0.22)
  )
  painter.drawLine(
      _point(rectangle, 0.74, 0.44), _point(rectangle, 0.50, 0.22)
  )
  painter.restore()


def draw_arrow_down(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a clean downward arrow icon for move-down actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.09)
  painter.drawLine(
      _point(rectangle, 0.50, 0.22), _point(rectangle, 0.50, 0.78)
  )
  painter.drawLine(
      _point(rectangle, 0.26, 0.56), _point(rectangle, 0.50, 0.78)
  )
  painter.drawLine(
      _point(rectangle, 0.74, 0.56), _point(rectangle, 0.50, 0.78)
  )
  painter.restore()


def draw_download(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a downward arrow into an open tray for install actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.09)
  painter.drawLine(
      _point(rectangle, 0.50, 0.18), _point(rectangle, 0.50, 0.64)
  )
  painter.drawLine(
      _point(rectangle, 0.30, 0.46), _point(rectangle, 0.50, 0.64)
  )
  painter.drawLine(
      _point(rectangle, 0.70, 0.46), _point(rectangle, 0.50, 0.64)
  )
  tmp_tray = QtGui.QPolygonF(
      [
          _point(rectangle, 0.20, 0.66),
          _point(rectangle, 0.20, 0.82),
          _point(rectangle, 0.80, 0.82),
          _point(rectangle, 0.80, 0.66),
      ]
  )
  painter.drawPolyline(tmp_tray)
  painter.restore()


def draw_upload(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws an upward arrow from an open tray for export actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.09)
  painter.drawLine(
      _point(rectangle, 0.50, 0.20), _point(rectangle, 0.50, 0.66)
  )
  painter.drawLine(
      _point(rectangle, 0.30, 0.38), _point(rectangle, 0.50, 0.20)
  )
  painter.drawLine(
      _point(rectangle, 0.70, 0.38), _point(rectangle, 0.50, 0.20)
  )
  tmp_tray = QtGui.QPolygonF(
      [
          _point(rectangle, 0.20, 0.66),
          _point(rectangle, 0.20, 0.82),
          _point(rectangle, 0.80, 0.82),
          _point(rectangle, 0.80, 0.66),
      ]
  )
  painter.drawPolyline(tmp_tray)
  painter.restore()


def draw_file_plus(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a document outline with a plus mark for file-install actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.085)
  tmp_page = QtGui.QPolygonF(
      [
          _point(rectangle, 0.22, 0.16),
          _point(rectangle, 0.60, 0.16),
          _point(rectangle, 0.78, 0.34),
          _point(rectangle, 0.78, 0.84),
          _point(rectangle, 0.22, 0.84),
      ]
  )
  painter.drawPolygon(tmp_page)
  painter.drawLine(
      _point(rectangle, 0.50, 0.44), _point(rectangle, 0.50, 0.70)
  )
  painter.drawLine(
      _point(rectangle, 0.37, 0.57), _point(rectangle, 0.63, 0.57)
  )
  painter.restore()


def draw_list_import(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws list rows with an inward arrow for importing a plugin list.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.085)
  tmp_path = QtGui.QPainterPath()
  tmp_path.moveTo(_point(rectangle, 0.52, 0.84))
  tmp_path.lineTo(_point(rectangle, 0.18, 0.84))
  tmp_path.lineTo(_point(rectangle, 0.18, 0.16))
  tmp_path.lineTo(_point(rectangle, 0.66, 0.16))
  tmp_path.lineTo(_point(rectangle, 0.66, 0.34))
  painter.drawPath(tmp_path)
  painter.drawLine(
      _point(rectangle, 0.28, 0.34), _point(rectangle, 0.54, 0.34)
  )
  painter.drawLine(
      _point(rectangle, 0.28, 0.50), _point(rectangle, 0.54, 0.50)
  )
  painter.drawLine(
      _point(rectangle, 0.28, 0.66), _point(rectangle, 0.48, 0.66)
  )
  painter.drawLine(
      _point(rectangle, 0.74, 0.42), _point(rectangle, 0.74, 0.82)
  )
  painter.drawLine(
      _point(rectangle, 0.62, 0.70), _point(rectangle, 0.74, 0.82)
  )
  painter.drawLine(
      _point(rectangle, 0.86, 0.70), _point(rectangle, 0.74, 0.82)
  )
  painter.restore()


def draw_update(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a circular badge with an upward arrow for update actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.085)
  tmp_circle = QtCore.QRectF(
      rectangle.left() + rectangle.width() * 0.16,
      rectangle.top() + rectangle.height() * 0.16,
      rectangle.width() * 0.68,
      rectangle.height() * 0.68,
  )
  painter.drawEllipse(tmp_circle)
  painter.drawLine(
      _point(rectangle, 0.50, 0.34), _point(rectangle, 0.50, 0.68)
  )
  painter.drawLine(
      _point(rectangle, 0.36, 0.48), _point(rectangle, 0.50, 0.34)
  )
  painter.drawLine(
      _point(rectangle, 0.64, 0.48), _point(rectangle, 0.50, 0.34)
  )
  painter.restore()


def draw_info(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a clean circle-i icon for plugin info actions.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.085)
  tmp_circle = QtCore.QRectF(
      rectangle.left() + rectangle.width() * 0.16,
      rectangle.top() + rectangle.height() * 0.16,
      rectangle.width() * 0.68,
      rectangle.height() * 0.68,
  )
  painter.drawEllipse(tmp_circle)
  painter.drawPoint(_point(rectangle, 0.50, 0.34))
  painter.drawLine(
      _point(rectangle, 0.50, 0.46), _point(rectangle, 0.50, 0.68)
  )
  painter.restore()


def draw_check_all(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a circled checkmark icon for enabling autoload on selected items.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.09)
  tmp_circle = QtCore.QRectF(
      rectangle.left() + rectangle.width() * 0.16,
      rectangle.top() + rectangle.height() * 0.16,
      rectangle.width() * 0.68,
      rectangle.height() * 0.68,
  )
  painter.drawEllipse(tmp_circle)
  painter.drawLine(
      _point(rectangle, 0.34, 0.52), _point(rectangle, 0.46, 0.64)
  )
  painter.drawLine(
      _point(rectangle, 0.46, 0.64), _point(rectangle, 0.68, 0.38)
  )
  painter.restore()


def draw_power_off(
    painter: QtGui.QPainter,
    rectangle: QtCore.QRectF,
    color: object,
) -> None:
  """Draws a crossed circle icon for disabling autoload on selected items.

  Args:
    painter: Active Qt painter.
    rectangle: Target bounding box.
    color: Stroke color string or QColor.
  """
  painter.save()
  _configure_stroke(painter, rectangle, color, stroke_scale=0.09)
  tmp_circle = QtCore.QRectF(
      rectangle.left() + rectangle.width() * 0.16,
      rectangle.top() + rectangle.height() * 0.16,
      rectangle.width() * 0.68,
      rectangle.height() * 0.68,
  )
  painter.drawEllipse(tmp_circle)
  painter.drawLine(
      _point(rectangle, 0.36, 0.36), _point(rectangle, 0.64, 0.64)
  )
  painter.restore()


class _VectorIconEngine(QtGui.QIconEngine):
  """Resolution-independent ``QIconEngine`` drawing via ``IconDrawer``."""

  def __init__(self, drawer: IconDrawer, color: object) -> None:
    """Stores the vector drawing callback and semantic icon color.

    Args:
      drawer: Drawing callback accepting ``(painter, rectangle, color)``.
      color: Icon color token string or ``QColor``.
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
    """Paints the vector icon inside ``rectangle``, dimming disabled mode.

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
    """Renders a 1.0x ``QPixmap`` of the vector icon at ``size``.

    Args:
      size: Logical pixmap dimensions.
      mode: Active Qt icon mode.
      state: Qt icon state.

    Returns:
      Rendered ``QtGui.QPixmap``.
    """
    return self.scaledPixmap(size, mode, state, 1.0)

  def scaledPixmap(
      self,
      size: QtCore.QSize,
      mode: QtGui.QIcon.Mode,
      state: QtGui.QIcon.State,
      scale: float,
  ) -> QtGui.QPixmap:
    """Renders a HiDPI ``QPixmap`` tailored to the target display ``scale``.

    Args:
      size: Logical pixmap dimensions.
      mode: Active Qt icon mode.
      state: Qt icon state.
      scale: Monitor or window device pixel ratio.

    Returns:
      Rendered ``QtGui.QPixmap`` sized to physical pixels and tagged ``scale``.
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
    """Returns a duplicate ``_VectorIconEngine`` instance for Qt copying.

    Returns:
      Fresh ``_VectorIconEngine`` sharing drawer and color.
    """
    return _VectorIconEngine(self._drawer, self._color)


def make_icon(
    drawer: IconDrawer,
    size: int,
    color: object,
) -> QtGui.QIcon:
  """Builds a resolution-independent ``QIcon`` backed by ``_VectorIconEngine``.

  Args:
    drawer: Drawing callback accepting ``(painter, rectangle, color)``.
    size: Nominal logical size hint (kept for caller clarity).
    color: Icon color token string or ``QColor``.

  Returns:
    ``QtGui.QIcon`` rendering dynamically at any physical display scale.
  """
  del size
  return QtGui.QIcon(_VectorIconEngine(drawer, color))
