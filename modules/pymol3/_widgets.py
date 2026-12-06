# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Shared themed Qt widgets and tooltip helpers for PyMOL+ dialogs."""

from __future__ import annotations

import pymol.Qt
from pymol3 import _icons
from pymol3 import _theme

QtCore = pymol.Qt.QtCore
"""QtCore module from PyMOL's active Qt binding."""

QtGui = pymol.Qt.QtGui
"""QtGui module from PyMOL's active Qt binding."""

QtWidgets = pymol.Qt.QtWidgets
"""QtWidgets module from PyMOL's active Qt binding."""

CONTROL_HEIGHT = 30
"""Uniform height in logical pixels for line edits and icon tool buttons."""


class ModernCheckBox(QtWidgets.QCheckBox):
  """Rounded-square vector checkbox styled with PyMOL+ theme tokens."""

  _BOX_SIZE = 16
  """Logical indicator square dimension in pixels."""

  _GAP = 8
  """Horizontal gap between indicator and optional label text."""

  def __init__(
      self,
      text: str = "",
      parent: QtWidgets.QWidget | None = None,
      palette: _theme.ThemePalette | None = None,
  ) -> None:
    """Initializes the modern checkbox with optional text and palette.

    Args:
      text: Optional label text beside the checkbox indicator.
      parent: Optional parent widget.
      palette: Optional initial ThemePalette.
    """
    super().__init__(text, parent)
    self._palette = (
        _theme.palette_for(_theme.detect_color_scheme())
        if palette is None
        else palette
    )
    """Active color palette for painting."""
    self._hovered = False
    """Tracks pointer hover over the checkbox."""
    self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)

  def apply_palette(self, palette: _theme.ThemePalette) -> None:
    """Updates palette tokens and schedules a repaint.

    Args:
      palette: Newly active ThemePalette.
    """
    self._palette = palette
    self.update()

  def sizeHint(self) -> QtCore.QSize:
    """Computes compact, unclipped dimensions including optional text.

    Returns:
      Recommended logical QSize.
    """
    tmp_text = self.text()
    tmp_width = self._BOX_SIZE + 4
    tmp_height = self._BOX_SIZE + 4
    if tmp_text:
      tmp_metrics = self.fontMetrics()
      tmp_width += self._GAP + tmp_metrics.horizontalAdvance(tmp_text) + 4
      tmp_height = max(tmp_height, tmp_metrics.height() + 4)
    return QtCore.QSize(tmp_width, tmp_height)

  def minimumSizeHint(self) -> QtCore.QSize:
    """Returns minimum dimensions matching sizeHint.

    Returns:
      Minimum logical QSize.
    """
    return self.sizeHint()

  def enterEvent(self, event: QtCore.QEvent) -> None:
    """Marks checkbox hovered and repaints.

    Args:
      event: Qt enter event.
    """
    self._hovered = True
    self.update()
    super().enterEvent(event)

  def leaveEvent(self, event: QtCore.QEvent) -> None:
    """Clears hover highlight and repaints.

    Args:
      event: Qt leave event.
    """
    self._hovered = False
    self.update()
    super().leaveEvent(event)

  def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
    """Paints the rounded checkbox indicator, checkmark, and optional label.

    Args:
      _event: Qt paint event (unused).
    """
    tmp_painter = QtGui.QPainter(self)
    tmp_painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
    if not self.isEnabled():
      tmp_painter.setOpacity(0.45)

    tmp_top = (self.height() - self._BOX_SIZE) * 0.5
    tmp_box = QtCore.QRectF(1.0, tmp_top, self._BOX_SIZE, self._BOX_SIZE)
    tmp_checked = self.isChecked()
    if tmp_checked:
      tmp_fill = _theme.parse_color(
          self._palette.accent_hover
          if self._hovered
          else self._palette.accent
      )
      tmp_border = tmp_fill
    else:
      tmp_fill = _theme.parse_color(self._palette.surface_input)
      tmp_border = _theme.parse_color(
          self._palette.accent
          if self.hasFocus() and self.isEnabled()
          else (
              self._palette.accent_border
              if self._hovered
              else self._palette.border_strong
          )
      )

    tmp_painter.setPen(QtGui.QPen(tmp_border, 1.5))
    tmp_painter.setBrush(tmp_fill)
    tmp_painter.drawRoundedRect(tmp_box, 4.0, 4.0)
    if self.hasFocus() and self.isEnabled() and tmp_checked:
      tmp_ring = tmp_box.adjusted(-1.0, -1.0, 1.0, 1.0)
      tmp_painter.setPen(
          QtGui.QPen(_theme.parse_color(self._palette.accent_border), 1.0)
      )
      tmp_painter.setBrush(QtCore.Qt.BrushStyle.NoBrush)
      tmp_painter.drawRoundedRect(tmp_ring, 5.0, 5.0)

    if tmp_checked:
      tmp_check_pen = QtGui.QPen(
          _theme.parse_color(self._palette.text_on_accent),
          2.0,
          QtCore.Qt.PenStyle.SolidLine,
          QtCore.Qt.PenCapStyle.RoundCap,
          QtCore.Qt.PenJoinStyle.RoundJoin,
      )
      tmp_painter.setPen(tmp_check_pen)
      tmp_painter.drawLine(
          QtCore.QPointF(tmp_box.left() + 3.5, tmp_box.top() + 8.3),
          QtCore.QPointF(tmp_box.left() + 6.6, tmp_box.top() + 11.4),
      )
      tmp_painter.drawLine(
          QtCore.QPointF(tmp_box.left() + 6.6, tmp_box.top() + 11.4),
          QtCore.QPointF(tmp_box.left() + 12.4, tmp_box.top() + 4.8),
      )

    tmp_text = self.text()
    if tmp_text:
      tmp_painter.setPen(_theme.parse_color(self._palette.text_primary))
      tmp_text_rectangle = QtCore.QRectF(
          tmp_box.right() + self._GAP,
          0.0,
          max(0.0, self.width() - tmp_box.right() - self._GAP),
          float(self.height()),
      )
      tmp_painter.drawText(
          tmp_text_rectangle,
          int(
              QtCore.Qt.AlignmentFlag.AlignLeft
              | QtCore.Qt.AlignmentFlag.AlignVCenter
          ),
          tmp_text,
      )
    tmp_painter.end()


class ToggleSwitch(QtWidgets.QAbstractButton):
  """Modern pill toggle switch for boolean settings."""

  _TRACK_WIDTH = 34
  """Logical pill track width in pixels."""

  _TRACK_HEIGHT = 18
  """Logical pill track height in pixels."""

  _GAP = 8
  """Horizontal gap between pill track and optional label."""

  def __init__(
      self,
      text: str = "",
      parent: QtWidgets.QWidget | None = None,
      palette: _theme.ThemePalette | None = None,
  ) -> None:
    """Initializes a checkable pill switch with optional adjacent label.

    Args:
      text: Optional text drawn beside the toggle track.
      parent: Optional parent widget.
      palette: Optional initial ThemePalette.
    """
    super().__init__(parent)
    self.setCheckable(True)
    self.setText(text)
    self._palette = (
        _theme.palette_for(_theme.detect_color_scheme())
        if palette is None
        else palette
    )
    """Active color palette for painting."""
    self._hovered = False
    """Tracks pointer hover over the switch."""
    self._mixed = False
    """Tracks indeterminate mixed state across multi-row selections."""
    self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)

  def is_mixed(self) -> bool:
    """Returns True when the switch displays an indeterminate mixed state.

    Returns:
      Boolean indicating whether mixed mode is active.
    """
    return self._mixed

  def set_mixed(self, mixed: bool) -> None:
    """Sets mixed selection display state and schedules a repaint.

    Args:
      mixed: Whether to paint an indeterminate centered-knob state.
    """
    tmp_flag = bool(mixed)
    if self._mixed != tmp_flag:
      self._mixed = tmp_flag
      self.update()

  def apply_palette(self, palette: _theme.ThemePalette) -> None:
    """Updates palette tokens and schedules a repaint.

    Args:
      palette: Newly active ThemePalette.
    """
    self._palette = palette
    self.update()

  def sizeHint(self) -> QtCore.QSize:
    """Computes pill dimensions plus optional label text width.

    Returns:
      Recommended logical QSize.
    """
    tmp_width = self._TRACK_WIDTH + 2
    tmp_height = max(self._TRACK_HEIGHT + 4, 24)
    tmp_text = self.text()
    if tmp_text:
      tmp_metrics = self.fontMetrics()
      tmp_width += self._GAP + tmp_metrics.horizontalAdvance(tmp_text) + 4
      tmp_height = max(tmp_height, tmp_metrics.height() + 4)
    return QtCore.QSize(tmp_width, tmp_height)

  def minimumSizeHint(self) -> QtCore.QSize:
    """Returns minimum dimensions matching sizeHint.

    Returns:
      Minimum logical QSize.
    """
    return self.sizeHint()

  def enterEvent(self, event: QtCore.QEvent) -> None:
    """Marks switch hovered and repaints.

    Args:
      event: Qt enter event.
    """
    self._hovered = True
    self.update()
    super().enterEvent(event)

  def leaveEvent(self, event: QtCore.QEvent) -> None:
    """Clears hover state and repaints.

    Args:
      event: Qt leave event.
    """
    self._hovered = False
    self.update()
    super().leaveEvent(event)

  def focusInEvent(self, event: QtGui.QFocusEvent) -> None:
    """Repaints solid focus outline when keyboard focus enters.

    Args:
      event: Qt focus-in event.
    """
    self.update()
    super().focusInEvent(event)

  def focusOutEvent(self, event: QtGui.QFocusEvent) -> None:
    """Clears focus outline repaint when keyboard focus leaves.

    Args:
      event: Qt focus-out event.
    """
    self.update()
    super().focusOutEvent(event)

  def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
    """Paints the pill track, thumb knob, and optional text label.

    Args:
      _event: Qt paint event (unused).
    """
    tmp_painter = QtGui.QPainter(self)
    tmp_painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
    tmp_enabled = self.isEnabled()
    if not tmp_enabled:
      tmp_painter.setOpacity(0.45)

    tmp_top = (self.height() - self._TRACK_HEIGHT) * 0.5
    tmp_track = QtCore.QRectF(
        1.0, tmp_top, self._TRACK_WIDTH, self._TRACK_HEIGHT
    )
    tmp_checked = self.isChecked()
    tmp_focused = self.hasFocus() and tmp_enabled
    tmp_knob_size = self._TRACK_HEIGHT - 4.0
    if self._mixed:
      tmp_track_color = _theme.parse_color(self._palette.accent_subtle)
      tmp_track_border = QtGui.QPen(
          _theme.parse_color(
              self._palette.accent
              if tmp_focused
              else self._palette.accent_border
          ),
          1.0,
      )
      tmp_knob_x = tmp_track.center().x() - tmp_knob_size * 0.5
      tmp_knob_color = _theme.parse_color(self._palette.accent_text)
    else:
      if tmp_checked:
        tmp_track_color = _theme.parse_color(
            self._palette.accent_hover
            if self._hovered
            else self._palette.accent
        )
      else:
        tmp_track_color = _theme.parse_color(
            self._palette.border_strong
            if not self._hovered
            else self._palette.focus_ring
        )
      tmp_track_border = (
          QtGui.QPen(_theme.parse_color(self._palette.accent), 1.0)
          if tmp_focused
          else QtCore.Qt.PenStyle.NoPen
      )
      tmp_knob_x = (
          tmp_track.right() - tmp_knob_size - 2.0
          if tmp_checked
          else tmp_track.left() + 2.0
      )
      tmp_knob_color = _theme.parse_color(self._palette.text_on_accent)

    tmp_painter.setPen(tmp_track_border)
    tmp_painter.setBrush(tmp_track_color)
    tmp_radius = self._TRACK_HEIGHT * 0.5
    tmp_painter.drawRoundedRect(tmp_track, tmp_radius, tmp_radius)

    tmp_knob = QtCore.QRectF(
        tmp_knob_x, tmp_track.top() + 2.0, tmp_knob_size, tmp_knob_size
    )
    tmp_painter.setPen(QtCore.Qt.PenStyle.NoPen)
    tmp_painter.setBrush(tmp_knob_color)
    tmp_painter.drawEllipse(tmp_knob)

    tmp_text = self.text()
    if tmp_text:
      tmp_painter.setPen(_theme.parse_color(self._palette.text_primary))
      tmp_text_rectangle = QtCore.QRectF(
          tmp_track.right() + self._GAP,
          0.0,
          max(0.0, self.width() - tmp_track.right() - self._GAP),
          float(self.height()),
      )
      tmp_painter.drawText(
          tmp_text_rectangle,
          int(
              QtCore.Qt.AlignmentFlag.AlignLeft
              | QtCore.Qt.AlignmentFlag.AlignVCenter
          ),
          tmp_text,
      )
    tmp_painter.end()


class _ModernToolTip(QtWidgets.QWidget):
  """Frameless translucent rounded tooltip popup without opaque corners."""

  def __init__(
      self,
      parent: QtWidgets.QWidget | None = None,
      palette: _theme.ThemePalette | None = None,
  ) -> None:
    """Initializes the translucent floating tooltip widget.

    Args:
      parent: Optional owner widget for automatic cleanup.
      palette: Optional initial ThemePalette.
    """
    super().__init__(
        parent,
        QtCore.Qt.WindowType.ToolTip
        | QtCore.Qt.WindowType.FramelessWindowHint
        | QtCore.Qt.WindowType.WindowTransparentForInput,
    )
    self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)
    self.setAttribute(QtCore.Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
    self._palette = (
        _theme.palette_for(_theme.detect_color_scheme())
        if palette is None
        else palette
    )
    """Active color palette for translucent backdrop and border."""
    tmp_layout = QtWidgets.QVBoxLayout(self)
    tmp_layout.setContentsMargins(10, 6, 10, 6)
    tmp_layout.setSpacing(0)
    self._label = QtWidgets.QLabel("", self)
    """Tooltip message label rendered on the translucent rounded surface."""
    self._label.setWordWrap(True)
    self._label.setMaximumWidth(340)
    tmp_font = self._label.font()
    tmp_font.setPointSize(9)
    self._label.setFont(tmp_font)
    tmp_layout.addWidget(self._label)
    self.apply_palette(self._palette)

  def text(self) -> str:
    """Returns the currently configured tooltip text.

    Returns:
      Current tooltip string.
    """
    return self._label.text()

  def apply_palette(self, palette: _theme.ThemePalette) -> None:
    """Updates tooltip surface and foreground colors for palette.

    Args:
      palette: Newly active ThemePalette.
    """
    self._palette = palette
    self._label.setStyleSheet(
        f"color: {palette.text_primary}; background: transparent; border: none;"
    )
    self.update()

  def show_text(self, text: str, global_pos: QtCore.QPoint) -> None:
    """Displays the translucent tooltip near global_pos clamped to screen.

    Args:
      text: Tooltip message string.
      global_pos: Cursor or anchor point in global screen coordinates.
    """
    tmp_trimmed = text.strip()
    if not tmp_trimmed:
      self.hide()
      return
    self._label.setText(tmp_trimmed)
    self.adjustSize()
    tmp_size = self.sizeHint()
    self.resize(tmp_size)
    tmp_x = global_pos.x() + 12
    tmp_y = global_pos.y() + 18
    tmp_screen = QtWidgets.QApplication.screenAt(global_pos)
    if tmp_screen is None:
      tmp_screen = QtWidgets.QApplication.primaryScreen()
    if tmp_screen is not None:
      tmp_bounds = tmp_screen.availableGeometry()
      if tmp_x + tmp_size.width() > tmp_bounds.right() - 4:
        tmp_x = max(
            tmp_bounds.left() + 4,
            global_pos.x() - tmp_size.width() - 8,
        )
      if tmp_y + tmp_size.height() > tmp_bounds.bottom() - 4:
        tmp_y = max(
            tmp_bounds.top() + 4,
            global_pos.y() - tmp_size.height() - 10,
        )
    self.move(tmp_x, tmp_y)
    self.show()
    self.update()

  def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
    """Paints an antialiased translucent rounded rectangle without corners.

    Args:
      _event: Qt paint event (unused).
    """
    tmp_painter = QtGui.QPainter(self)
    tmp_painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
    tmp_scale = _icons.painter_device_scale(tmp_painter)
    tmp_pen_px = max(1, round(1.0 * tmp_scale))
    tmp_pen_width = tmp_pen_px / tmp_scale
    tmp_inset = tmp_pen_width * 0.5
    tmp_rectangle = QtCore.QRectF(
        tmp_inset,
        tmp_inset,
        max(1.0, self.width() - tmp_pen_width),
        max(1.0, self.height() - tmp_pen_width),
    )
    tmp_pen = QtGui.QPen(
        _theme.parse_color(self._palette.tooltip_border), tmp_pen_width
    )
    tmp_painter.setPen(tmp_pen)
    tmp_painter.setBrush(_theme.parse_color(self._palette.tooltip_bg))
    tmp_painter.drawRoundedRect(tmp_rectangle, 7.0, 7.0)
    tmp_painter.end()


class _ModernToolTipFilter(QtCore.QObject):
  """Event filter routing widget and item tooltips to _ModernToolTip."""

  _HIDE_EVENTS = (
      QtCore.QEvent.Type.Leave,
      QtCore.QEvent.Type.MouseButtonPress,
      QtCore.QEvent.Type.Wheel,
      QtCore.QEvent.Type.KeyPress,
      QtCore.QEvent.Type.FocusOut,
      QtCore.QEvent.Type.Hide,
      QtCore.QEvent.Type.WindowDeactivate,
      QtCore.QEvent.Type.Close,
  )
  """Qt event types that dismiss an active floating tooltip."""

  def __init__(
      self,
      popup: _ModernToolTip,
      parent: QtCore.QObject | None = None,
  ) -> None:
    """Initializes the tooltip event filter targeting popup.

    Args:
      popup: Shared _ModernToolTip instance.
      parent: Optional parent QObject.
    """
    super().__init__(parent)
    self._popup = popup
    """Target translucent tooltip widget."""

  def install_on(self, root: QtWidgets.QWidget) -> None:
    """Installs this filter on root and all current child widgets.

    Args:
      root: Subtree root widget to cover.
    """
    if root is self._popup:
      return
    root.installEventFilter(self)
    for tmp_child in root.findChildren(QtWidgets.QWidget):
      if tmp_child is not self._popup:
        tmp_child.installEventFilter(self)

  def _resolve_tooltip(
      self, target: QtCore.QObject, help_event: QtGui.QHelpEvent
  ) -> str:
    """Resolves tooltip text from a widget or QAbstractItemView item.

    Args:
      target: Widget receiving the ToolTip help event.
      help_event: Qt help event with local and global cursor positions.

    Returns:
      Tooltip text string, or empty string when none applies.
    """
    if isinstance(target, QtWidgets.QWidget):
      tmp_parent = target.parent()
      if isinstance(tmp_parent, QtWidgets.QAbstractItemView):
        tmp_index = tmp_parent.indexAt(help_event.pos())
        if tmp_index.isValid():
          tmp_data = tmp_index.data(QtCore.Qt.ItemDataRole.ToolTipRole)
          if tmp_data:
            return str(tmp_data)
      if target.toolTip():
        return target.toolTip()
    return ""

  def eventFilter(
      self, watched: QtCore.QObject, event: QtCore.QEvent
  ) -> bool:
    """Intercepts ToolTip, ChildAdded, and dismissal events cleanly.

    Args:
      watched: Filtered QObject.
      event: Incoming Qt event.

    Returns:
      True when event is handled and native QToolTip should not show.
    """
    tmp_type = event.type()
    if tmp_type == QtCore.QEvent.Type.ChildAdded and isinstance(
        event, QtCore.QChildEvent
    ):
      tmp_child = event.child()
      if isinstance(tmp_child, QtWidgets.QWidget):
        self.install_on(tmp_child)
      return False
    if tmp_type == QtCore.QEvent.Type.ToolTip and isinstance(
        event, QtGui.QHelpEvent
    ):
      tmp_text = self._resolve_tooltip(watched, event)
      QtWidgets.QToolTip.hideText()
      if tmp_text:
        self._popup.show_text(tmp_text, event.globalPos())
      else:
        self._popup.hide()
      return True
    if tmp_type in self._HIDE_EVENTS:
      self._popup.hide()
    return False
