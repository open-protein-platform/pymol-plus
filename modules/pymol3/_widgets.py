# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Shared themed Qt widgets and tooltip helpers for PyMOL+ dialogs."""

from __future__ import annotations

import os
import re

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

_ICON_SIZE = 16
"""Logical icon size in pixels inside toolbar and row icon buttons."""


def _icon_color_for_variant(
    palette: _theme.ThemePalette, variant: str
) -> str:
  """Selects the semantic stroke color token for a button variant.

  Args:
    palette: Active theme palette.
    variant: Button variant (default, primary, danger, or info).

  Returns:
    Color token string from palette.
  """
  if variant == "primary":
    return palette.text_on_accent
  if variant == "danger":
    return palette.danger
  if variant == "info":
    return palette.info
  return palette.text_primary


class _IconToolButton(QtWidgets.QToolButton):
  """Icon-only tool button painting pixel-snapped borders and vector icons."""

  def __init__(
      self,
      parent: QtWidgets.QWidget,
      drawer: _icons.IconDrawer,
      palette: _theme.ThemePalette,
      variant: str = "default",
      icon_size: int = _ICON_SIZE,
  ) -> None:
    """Initializes the vector-backed tool button with crisp frame painting.

    Args:
      parent: Parent widget owning the button.
      drawer: Vector icon drawing callback.
      palette: Active dark or light ThemePalette.
      variant: Visual variant (default, primary, danger, or info).
      icon_size: Logical icon side length in pixels.
    """
    super().__init__(parent)
    self._drawer = drawer
    """Vector icon drawing callback."""
    self._palette = palette
    """Active dark or light ThemePalette."""
    self._variant = variant
    """Button visual variant (default, primary, danger, or info)."""
    self._icon_size = icon_size
    """Logical icon side length in pixels."""
    self._hovered = False
    """Tracks pointer hover state for smooth border and fill transitions."""
    self.set_icon_spec(drawer, palette, variant, icon_size=icon_size)

  def set_icon_spec(
      self,
      drawer: _icons.IconDrawer,
      palette: _theme.ThemePalette,
      variant: str,
      icon_size: int | None = None,
  ) -> None:
    """Updates the button drawer, palette, and variant and refreshes icon.

    Args:
      drawer: Vector icon drawing callback.
      palette: Active dark or light ThemePalette.
      variant: Visual variant (default, primary, danger, or info).
      icon_size: Optional logical icon side length override in pixels.
    """
    self._drawer = drawer
    self._palette = palette
    self._variant = variant
    if icon_size is not None:
      self._icon_size = icon_size
    self.setIcon(
        _icons.make_icon(
            drawer,
            self._icon_size,
            _icon_color_for_variant(palette, variant),
        )
    )
    self.update()

  def enterEvent(self, event: QtCore.QEvent) -> None:
    """Marks button hovered and repaints.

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
    """Paints a pixel-snapped rounded border, fill, and centered icon.

    Args:
      _event: Qt paint event (unused).
    """
    tmp_painter = QtGui.QPainter(self)
    tmp_painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
    tmp_enabled = self.isEnabled()
    tmp_pressed = self.isDown()
    tmp_focused = self.hasFocus() and tmp_enabled

    if self._variant == "primary":
      if not tmp_enabled:
        tmp_fill = _theme.parse_color(self._palette.surface_placeholder)
        tmp_border = _theme.parse_color(self._palette.border_subtle)
      elif tmp_pressed:
        tmp_fill = _theme.parse_color(self._palette.accent_pressed)
        tmp_border = _theme.parse_color(self._palette.accent_pressed)
      elif self._hovered:
        tmp_fill = _theme.parse_color(self._palette.accent_hover)
        tmp_border = _theme.parse_color(self._palette.accent_hover)
      else:
        tmp_fill = _theme.parse_color(self._palette.accent)
        tmp_border = _theme.parse_color(self._palette.accent)
      if tmp_focused:
        tmp_border = _theme.parse_color(self._palette.text_on_accent)
    elif self._variant == "info":
      tmp_fill = _theme.parse_color(
          self._palette.surface_card_hover
          if self._hovered and tmp_enabled
          else self._palette.info_subtle
      )
      tmp_border = _theme.parse_color(
          self._palette.accent
          if tmp_focused
          else (
              self._palette.info
              if self._hovered and tmp_enabled
              else self._palette.info_border
          )
      )
    elif self._variant == "danger":
      tmp_fill = _theme.parse_color(
          self._palette.danger_subtle
          if self._hovered and tmp_enabled
          else (
              self._palette.surface_card
              if tmp_enabled
              else self._palette.surface_panel
          )
      )
      tmp_border = _theme.parse_color(
          self._palette.danger
          if tmp_focused
          else (
              self._palette.danger
              if self._hovered and tmp_enabled
              else (
                  self._palette.danger_border
                  if tmp_enabled
                  else self._palette.border_strong
              )
          )
      )
    else:
      if not tmp_enabled:
        tmp_fill = _theme.parse_color(self._palette.surface_panel)
        tmp_border = _theme.parse_color(self._palette.border_subtle)
      elif tmp_pressed or self._hovered:
        tmp_fill = _theme.parse_color(self._palette.surface_card_hover)
        tmp_border = _theme.parse_color(
            self._palette.accent
            if tmp_focused
            else self._palette.border_strong
        )
      else:
        tmp_fill = _theme.parse_color(self._palette.surface_card)
        tmp_border = _theme.parse_color(
            self._palette.accent
            if tmp_focused
            else self._palette.border_strong
        )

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
    tmp_pen = QtGui.QPen(tmp_border, tmp_pen_width)
    tmp_pen.setJoinStyle(QtCore.Qt.PenJoinStyle.RoundJoin)
    tmp_painter.setPen(tmp_pen)
    tmp_painter.setBrush(tmp_fill)
    tmp_painter.drawRoundedRect(tmp_rectangle, 6.0, 6.0)

    tmp_icon_x = round((self.width() - self._icon_size) * 0.5)
    tmp_icon_y = round((self.height() - self._icon_size) * 0.5)
    tmp_icon_rectangle = QtCore.QRectF(
        float(tmp_icon_x),
        float(tmp_icon_y),
        float(self._icon_size),
        float(self._icon_size),
    )
    tmp_icon_color = _icon_color_for_variant(self._palette, self._variant)
    if not tmp_enabled:
      tmp_painter.setOpacity(0.42)
    self._drawer(tmp_painter, tmp_icon_rectangle, tmp_icon_color)
    tmp_painter.end()


def _make_icon_button(
    parent: QtWidgets.QWidget,
    drawer: _icons.IconDrawer,
    tooltip: str,
    palette: _theme.ThemePalette,
    registry_list: list[tuple[_IconToolButton, _icons.IconDrawer, str]],
    variant: str = "default",
    icon_size: int = _ICON_SIZE,
) -> _IconToolButton:
  """Builds a uniform icon-only QToolButton and registers it for theming.

  Args:
    parent: Parent widget owning the button.
    drawer: Vector icon callback.
    tooltip: Operation label shown on hover and used as accessible name.
    palette: Active theme palette.
    registry_list: List collecting themed icon buttons for theme refreshes.
    variant: Visual variant (default, primary, danger, or info).
    icon_size: Logical icon side length in pixels.

  Returns:
    Configured icon-only _IconToolButton.
  """
  tmp_button = _IconToolButton(
      parent, drawer, palette, variant=variant, icon_size=icon_size
  )
  tmp_button.setText("")
  tmp_button.setToolTip(tooltip)
  tmp_button.setAccessibleName(tooltip)
  tmp_button.setFixedSize(CONTROL_HEIGHT, CONTROL_HEIGHT)
  tmp_button.setIconSize(QtCore.QSize(icon_size, icon_size))
  tmp_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
  tmp_button.setAutoRaise(False)
  if variant != "default":
    tmp_button.setProperty("variant", variant)
  registry_list.append((tmp_button, drawer, variant))
  return tmp_button


def _refresh_icon_buttons(
    registry_list: list[tuple[_IconToolButton, _icons.IconDrawer, str]],
    palette: _theme.ThemePalette,
) -> None:
  """Repaints registered icon buttons when the color scheme changes.

  Args:
    registry_list: Registered (button, drawer, variant) tuples.
    palette: Newly active theme palette.
  """
  for tmp_button, tmp_drawer, tmp_variant in registry_list:
    tmp_button.set_icon_spec(tmp_drawer, palette, tmp_variant)


def _configure_line_edit(
    edit: QtWidgets.QLineEdit, readonly: bool = False
) -> QtWidgets.QLineEdit:
  """Applies uniform height metrics to a QLineEdit control.

  Args:
    edit: Line edit widget to configure.
    readonly: Whether the field is read-only.

  Returns:
    Configured QLineEdit.
  """
  edit.setReadOnly(readonly)
  edit.setFixedHeight(CONTROL_HEIGHT)
  edit.resize(edit.width(), CONTROL_HEIGHT)
  return edit


def _make_location_row(
    parent: QtWidgets.QWidget,
    palette: _theme.ThemePalette,
    registry_list: list[tuple[_IconToolButton, _icons.IconDrawer, str]],
) -> tuple[QtWidgets.QHBoxLayout, QtWidgets.QLineEdit, _IconToolButton]:
  """Builds a read-only path field paired with a Change location icon button.

  Args:
    parent: Parent widget owning the controls.
    palette: Active theme palette.
    registry_list: List collecting themed icon buttons.

  Returns:
    (layout, path_edit, folder_button).
  """
  tmp_layout = QtWidgets.QHBoxLayout()
  tmp_layout.setContentsMargins(0, 0, 0, 0)
  tmp_layout.setSpacing(6)
  tmp_edit = _configure_line_edit(QtWidgets.QLineEdit(parent), readonly=True)
  tmp_button = _make_icon_button(
      parent,
      _icons.draw_folder,
      "Change location",
      palette,
      registry_list,
  )
  tmp_layout.addWidget(tmp_edit, 1)
  tmp_layout.addWidget(tmp_button)
  return tmp_layout, tmp_edit, tmp_button


def _paint_chevron(
    painter: QtGui.QPainter,
    rect: QtCore.QRect,
    palette: _theme.ThemePalette,
    enabled: bool,
    hovered: bool,
    direction: str,
    half_width: float = 3.2,
    half_height: float = 1.6,
) -> None:
  """Paints an antialiased up or down vector chevron inside rect.

  Args:
    painter: Active QPainter on the target widget.
    rect: Sub-control rectangle to center the chevron inside.
    palette: Active ThemePalette providing text colors.
    enabled: Whether the control is enabled.
    hovered: Whether the pointer is hovering the control.
    direction: Chevron direction, either up or down.
    half_width: Horizontal half-span of the chevron legs in logical pixels.
    half_height: Vertical half-span of the chevron legs in logical pixels.
  """
  if not rect.isValid() or rect.width() <= 0 or rect.height() <= 0:
    return
  tmp_color_token = (
      palette.text_muted
      if not enabled
      else (palette.text_primary if hovered else palette.text_secondary)
  )
  tmp_painter_pen = QtGui.QPen(
      _theme.parse_color(tmp_color_token),
      1.6,
      QtCore.Qt.PenStyle.SolidLine,
      QtCore.Qt.PenCapStyle.RoundCap,
      QtCore.Qt.PenJoinStyle.RoundJoin,
  )
  painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
  painter.setPen(tmp_painter_pen)
  tmp_cx = float(rect.center().x())
  tmp_cy = float(rect.center().y())
  tmp_dy = -half_height if direction == "up" else half_height
  tmp_path = QtGui.QPainterPath()
  tmp_path.moveTo(tmp_cx - half_width, tmp_cy - tmp_dy)
  tmp_path.lineTo(tmp_cx, tmp_cy + tmp_dy)
  tmp_path.lineTo(tmp_cx + half_width, tmp_cy - tmp_dy)
  painter.drawPath(tmp_path)


class ModernSpinBox(QtWidgets.QSpinBox):
  """SpinBox with uniform control height and crisp vector chevrons."""

  def __init__(
      self,
      parent: QtWidgets.QWidget | None = None,
      palette: _theme.ThemePalette | None = None,
  ) -> None:
    """Initializes the modern spinbox with uniform height and theme palette.

    Args:
      parent: Optional parent widget.
      palette: Optional initial ThemePalette.
    """
    super().__init__(parent)
    self._palette = (
        _theme.palette_for(_theme.detect_color_scheme())
        if palette is None
        else palette
    )
    """Active ThemePalette for painting chevrons."""
    self._hovered = False
    """Tracks pointer hover state over the spinbox."""
    self.setFixedHeight(CONTROL_HEIGHT)

  def apply_palette(self, palette: _theme.ThemePalette) -> None:
    """Updates palette tokens and schedules a repaint.

    Args:
      palette: Newly active ThemePalette.
    """
    self._palette = palette
    self.update()

  def enterEvent(self, event: QtCore.QEvent) -> None:
    """Marks spinbox hovered and repaints.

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

  def focusInEvent(self, event: QtGui.QFocusEvent) -> None:
    """Repaints focus border and chevrons on focus entry.

    Args:
      event: Qt focus-in event.
    """
    self.update()
    super().focusInEvent(event)

  def focusOutEvent(self, event: QtGui.QFocusEvent) -> None:
    """Repaints border and chevrons when focus leaves.

    Args:
      event: Qt focus-out event.
    """
    self.update()
    super().focusOutEvent(event)

  def paintEvent(self, event: QtGui.QPaintEvent) -> None:
    """Paints the styled frame/value and overlays crisp vector chevrons.

    Args:
      event: Qt paint event.
    """
    super().paintEvent(event)
    tmp_option = QtWidgets.QStyleOptionSpinBox()
    self.initStyleOption(tmp_option)
    tmp_style = self.style()
    if tmp_style is None:
      return
    tmp_up_rect = tmp_style.subControlRect(
        QtWidgets.QStyle.ComplexControl.CC_SpinBox,
        tmp_option,
        QtWidgets.QStyle.SubControl.SC_SpinBoxUp,
        self,
    )
    tmp_down_rect = tmp_style.subControlRect(
        QtWidgets.QStyle.ComplexControl.CC_SpinBox,
        tmp_option,
        QtWidgets.QStyle.SubControl.SC_SpinBoxDown,
        self,
    )
    tmp_painter = QtGui.QPainter(self)
    _paint_chevron(
        tmp_painter,
        tmp_up_rect,
        self._palette,
        self.isEnabled(),
        self._hovered,
        "up",
    )
    _paint_chevron(
        tmp_painter,
        tmp_down_rect,
        self._palette,
        self.isEnabled(),
        self._hovered,
        "down",
    )
    tmp_painter.end()


class ModernComboBox(QtWidgets.QComboBox):
  """ComboBox with uniform control height, custom popup, and chevron."""

  def __init__(
      self,
      parent: QtWidgets.QWidget | None = None,
      palette: _theme.ThemePalette | None = None,
  ) -> None:
    """Initializes the modern combobox with themed popup item delegate.

    Args:
      parent: Optional parent widget.
      palette: Optional initial ThemePalette.
    """
    super().__init__(parent)
    self._palette = (
        _theme.palette_for(_theme.detect_color_scheme())
        if palette is None
        else palette
    )
    """Active ThemePalette for painting the dropdown chevron."""
    self._hovered = False
    """Tracks pointer hover state over the combobox."""
    self.setFixedHeight(CONTROL_HEIGHT)
    self.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    self.setItemDelegate(QtWidgets.QStyledItemDelegate(self))
    self._configure_popup()

  def _configure_popup(self) -> None:
    """Removes the rectangular native QFrame border and styles the popup."""
    tmp_view = self.view()
    if tmp_view is None:
      return
    tmp_view.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
    tmp_view.setAutoFillBackground(False)
    tmp_view.setSpacing(2)
    tmp_view.setMouseTracking(True)
    tmp_view.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_view.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    )
    tmp_viewport = tmp_view.viewport()
    if tmp_viewport is not None:
      tmp_viewport.setAutoFillBackground(False)
      tmp_viewport.setStyleSheet("background: transparent;")
    tmp_popup = tmp_view.window()
    if tmp_popup is not None and tmp_popup is not self:
      tmp_popup.setObjectName("pymol3_combo_popup")
      if isinstance(tmp_popup, QtWidgets.QFrame):
        tmp_popup.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        tmp_popup.setLineWidth(0)
        tmp_popup.setMidLineWidth(0)
      tmp_popup.setAutoFillBackground(False)
      tmp_popup.setWindowFlags(
          QtCore.Qt.WindowType.Popup
          | QtCore.Qt.WindowType.FramelessWindowHint
          | QtCore.Qt.WindowType.NoDropShadowWindowHint
      )
      tmp_popup.setAttribute(
          QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True
      )
      tmp_popup.setAttribute(
          QtCore.Qt.WidgetAttribute.WA_NoSystemBackground, True
      )
      tmp_popup_layout = tmp_popup.layout()
      if tmp_popup_layout is not None:
        tmp_popup_layout.setContentsMargins(0, 0, 0, 0)
        tmp_popup_layout.setSpacing(0)
    self._apply_popup_stylesheet()

  def _apply_popup_stylesheet(self) -> None:
    """Refreshes only the popup stylesheet tokens without altering flags."""
    tmp_view = self.view()
    if tmp_view is None:
      return
    tmp_popup = tmp_view.window()
    if tmp_popup is not None and tmp_popup is not self:
      tmp_popup.setStyleSheet(
          _theme.build_combo_popup_stylesheet(self._palette)
      )

  def showPopup(self) -> None:
    """Positions a clean frameless dropdown aligned below the combobox."""
    self._configure_popup()
    tmp_view = self.view()
    if tmp_view is not None:
      tmp_view.setMinimumWidth(self.width())
    super().showPopup()
    if tmp_view is None:
      return
    tmp_popup = tmp_view.window()
    if tmp_popup is None or tmp_popup is self:
      return
    tmp_width = max(self.width(), tmp_popup.width())
    tmp_popup.resize(tmp_width, tmp_popup.height())
    tmp_origin = self.mapToGlobal(QtCore.QPoint(0, 0))
    tmp_target_x = tmp_origin.x()
    tmp_target_y = tmp_origin.y() + self.height() + 4
    tmp_screen = (
        QtWidgets.QApplication.screenAt(tmp_origin) or self.screen()
    )
    if tmp_screen is not None:
      tmp_avail = tmp_screen.availableGeometry()
      tmp_max_x = max(tmp_avail.left(), tmp_avail.right() - tmp_popup.width())
      tmp_target_x = max(tmp_avail.left(), min(tmp_target_x, tmp_max_x))
      if tmp_target_y + tmp_popup.height() > tmp_avail.bottom():
        tmp_above_y = tmp_origin.y() - tmp_popup.height() - 4
        if tmp_above_y >= tmp_avail.top():
          tmp_target_y = tmp_above_y
    tmp_popup.move(tmp_target_x, tmp_target_y)

  def apply_palette(self, palette: _theme.ThemePalette) -> None:
    """Updates palette tokens and schedules a repaint.

    Args:
      palette: Newly active ThemePalette.
    """
    self._palette = palette
    self._apply_popup_stylesheet()
    self.update()

  def enterEvent(self, event: QtCore.QEvent) -> None:
    """Marks combobox hovered and repaints.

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

  def focusInEvent(self, event: QtGui.QFocusEvent) -> None:
    """Repaints focus border and chevron when keyboard focus enters.

    Args:
      event: Qt focus-in event.
    """
    self.update()
    super().focusInEvent(event)

  def focusOutEvent(self, event: QtGui.QFocusEvent) -> None:
    """Repaints border and chevron when keyboard focus leaves.

    Args:
      event: Qt focus-out event.
    """
    self.update()
    super().focusOutEvent(event)

  def paintEvent(self, event: QtGui.QPaintEvent) -> None:
    """Paints the styled selector and overlays a crisp vector down chevron.

    Args:
      event: Qt paint event.
    """
    super().paintEvent(event)
    tmp_option = QtWidgets.QStyleOptionComboBox()
    self.initStyleOption(tmp_option)
    tmp_style = self.style()
    if tmp_style is None:
      return
    tmp_arrow_rect = tmp_style.subControlRect(
        QtWidgets.QStyle.ComplexControl.CC_ComboBox,
        tmp_option,
        QtWidgets.QStyle.SubControl.SC_ComboBoxArrow,
        self,
    )
    tmp_painter = QtGui.QPainter(self)
    _paint_chevron(
        tmp_painter,
        tmp_arrow_rect,
        self._palette,
        self.isEnabled(),
        self._hovered,
        "down",
        half_width=3.8,
        half_height=2.0,
    )
    tmp_painter.end()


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


def set_widget_property(
    widget: QtWidgets.QWidget, name: str, value: object
) -> None:
  """Updates a dynamic Qt stylesheet property and repolishes widget.

  Args:
    widget: Target widget.
    name: Dynamic property name.
    value: New property value.
  """
  widget.setProperty(name, value)
  tmp_style = widget.style()
  if tmp_style is not None:
    tmp_style.unpolish(widget)
    tmp_style.polish(widget)
  widget.update()


def install_modern_tooltips(
    root: QtWidgets.QWidget, palette: _theme.ThemePalette
) -> tuple[_ModernToolTip, _ModernToolTipFilter]:
  """Installs translucent floating Plugin-Manager tooltips on root and children.

  Args:
    root: Dialog or panel widget owning the popup and event filter.
    palette: Active dark or light ThemePalette.

  Returns:
    Tuple of (tooltip_popup, tooltip_filter).
  """
  tmp_popup = _ModernToolTip(root, palette=palette)
  tmp_filter = _ModernToolTipFilter(tmp_popup, root)
  tmp_filter.install_on(root)
  return tmp_popup, tmp_filter


def build_styled_file_dialog(
    parent: QtWidgets.QWidget | None,
    title: str,
    directory: str,
    palette: _theme.ThemePalette,
    *,
    file_mode: QtWidgets.QFileDialog.FileMode,
    accept_mode: QtWidgets.QFileDialog.AcceptMode,
    name_filter: str = "",
) -> QtWidgets.QFileDialog:
  """Builds a non-native QFileDialog styled like the Plugin Manager.

  Args:
    parent: Parent widget owning the modal dialog.
    title: Dialog window title.
    directory: Starting folder path.
    palette: Active dark or light ThemePalette.
    file_mode: QFileDialog FileMode (e.g., Directory or AnyFile).
    accept_mode: QFileDialog AcceptMode (AcceptOpen or AcceptSave).
    name_filter: Optional Qt file filter string.

  Returns:
    Configured, themed QFileDialog ready for exec().
  """
  tmp_dialog = QtWidgets.QFileDialog(parent, title, directory)
  tmp_dialog.setObjectName("pymol3_file_dialog")
  tmp_dialog.setOption(
      QtWidgets.QFileDialog.Option.DontUseNativeDialog, True
  )
  if file_mode == QtWidgets.QFileDialog.FileMode.Directory:
    tmp_dialog.setOption(QtWidgets.QFileDialog.Option.ShowDirsOnly, True)
  tmp_dialog.setFileMode(file_mode)
  tmp_dialog.setAcceptMode(accept_mode)
  if name_filter:
    tmp_dialog.setNameFilter(name_filter)
  tmp_dialog.setStyleSheet(_theme.build_file_dialog_stylesheet(palette))

  tmp_button_box = tmp_dialog.findChild(QtWidgets.QDialogButtonBox)
  if tmp_button_box is not None:
    for tmp_button in tmp_button_box.buttons():
      tmp_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
      if (
          tmp_button_box.buttonRole(tmp_button)
          == QtWidgets.QDialogButtonBox.ButtonRole.AcceptRole
      ):
        set_widget_property(tmp_button, "variant", "primary")
  return tmp_dialog


def choose_existing_directory(
    parent: QtWidgets.QWidget | None,
    title: str,
    directory: str,
    palette: _theme.ThemePalette,
) -> str:
  """Opens a PyMOL+-styled folder chooser dialog and returns the path.

  Args:
    parent: Parent widget owning the modal dialog.
    title: Dialog window title.
    directory: Initial directory path.
    palette: Active dark or light ThemePalette.

  Returns:
    Chosen folder path string, or empty string if cancelled.
  """
  tmp_dialog = build_styled_file_dialog(
      parent,
      title,
      directory,
      palette,
      file_mode=QtWidgets.QFileDialog.FileMode.Directory,
      accept_mode=QtWidgets.QFileDialog.AcceptMode.AcceptOpen,
  )
  try:
    if not tmp_dialog.exec():
      return ""
    tmp_selected = tmp_dialog.selectedFiles()
    return tmp_selected[0] if tmp_selected else ""
  finally:
    tmp_dialog.deleteLater()


def _extract_filter_extensions(name_filter: str) -> list[str]:
  """Extracts dot-prefixed extensions in priority order from name_filter.

  Args:
    name_filter: Qt file filter string such as MPEG 4 (*.mp4).

  Returns:
    List of suffix strings (e.g., ['.mp4'] or ['.mpg', '.mpeg']).
  """
  return re.findall(r"\*(\.[\w\.]+)", name_filter)


def choose_save_file_with_ext(
    parent: QtWidgets.QWidget | None,
    title: str,
    directory: str,
    name_filter: str,
    palette: _theme.ThemePalette,
) -> str:
  """Opens a PyMOL+-styled Save dialog with overwrite check and extension.

  Args:
    parent: Parent widget owning the modal dialog.
    title: Dialog window title.
    directory: Initial directory path.
    name_filter: Qt file filter string with extension glob.
    palette: Active dark or light ThemePalette.

  Returns:
    Target file path with extension, or empty string if cancelled.
  """
  tmp_dialog = build_styled_file_dialog(
      parent,
      title,
      directory,
      palette,
      file_mode=QtWidgets.QFileDialog.FileMode.AnyFile,
      accept_mode=QtWidgets.QFileDialog.AcceptMode.AcceptSave,
      name_filter=name_filter,
  )
  tmp_initial_exts = _extract_filter_extensions(name_filter)
  if tmp_initial_exts:
    tmp_dialog.setDefaultSuffix(tmp_initial_exts[0].lstrip("."))
  try:
    if not tmp_dialog.exec():
      return ""
    tmp_selected = tmp_dialog.selectedFiles()
    if not tmp_selected:
      return ""
    tmp_filename = tmp_selected[0]
    tmp_active_filter = tmp_dialog.selectedNameFilter() or name_filter
    tmp_exts = _extract_filter_extensions(tmp_active_filter)
    if tmp_exts:
      tmp_lower_name = os.path.basename(tmp_filename).lower()
      if not any(
          tmp_lower_name.endswith(tmp_ext.lower()) for tmp_ext in tmp_exts
      ):
        tmp_filename += tmp_exts[0]
    return tmp_filename
  finally:
    tmp_dialog.deleteLater()
