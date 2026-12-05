# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Reusable themed Qt widgets and helpers for the PyMOL+ Plugin Manager."""

from __future__ import annotations

import pathlib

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

_DROP_SUFFIXES = (".py", ".zip", ".tar.gz", ".tgz")
"""File suffixes accepted when dragged onto the Plugin Manager."""


def _extract_dropped_paths(mime_data: QtCore.QMimeData | None) -> list[str]:
  """Extracts local plugin file or folder paths from drop MIME data.

  Args:
    mime_data: Qt MIME payload from a drag or drop event.

  Returns:
    List of accepted local file or directory path strings.
  """
  if mime_data is None or not mime_data.hasUrls():
    return []
  tmp_paths: list[str] = []
  for tmp_url in mime_data.urls():
    if not tmp_url.isLocalFile():
      continue
    tmp_local = tmp_url.toLocalFile()
    if not tmp_local:
      continue
    tmp_path = pathlib.Path(tmp_local)
    if tmp_path.is_dir() or tmp_path.name.lower().endswith(_DROP_SUFFIXES):
      tmp_paths.append(str(tmp_path))
  return tmp_paths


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


class _ModernScrollBar(QtWidgets.QScrollBar):
  """Custom-painted pill scrollbar with true semicircular rounded ends."""

  def __init__(
      self,
      orientation: QtCore.Qt.Orientation,
      parent: QtWidgets.QWidget | None = None,
      palette: _theme.ThemePalette | None = None,
  ) -> None:
    """Initializes the modern capsule-thumb scrollbar.

    Args:
      orientation: Vertical or horizontal scrollbar orientation.
      parent: Optional parent widget.
      palette: Optional initial ThemePalette.
    """
    super().__init__(orientation, parent)
    self._palette = (
        _theme.palette_for(_theme.detect_color_scheme())
        if palette is None
        else palette
    )
    """Active color palette for thumb states."""
    self._hovered = False
    """True while pointer hovers over the scrollbar."""
    self._pressed = False
    """True while dragging or pressing the scrollbar thumb."""
    self.setMouseTracking(True)
    self.setAttribute(QtCore.Qt.WidgetAttribute.WA_TranslucentBackground, True)

  def apply_palette(self, palette: _theme.ThemePalette) -> None:
    """Updates palette tokens and schedules a repaint.

    Args:
      palette: Newly active ThemePalette.
    """
    self._palette = palette
    self.update()

  def enterEvent(self, event: QtCore.QEvent) -> None:
    """Highlights thumb on pointer enter.

    Args:
      event: Qt enter event.
    """
    self._hovered = True
    self.update()
    super().enterEvent(event)

  def leaveEvent(self, event: QtCore.QEvent) -> None:
    """Restores resting thumb styling on pointer leave.

    Args:
      event: Qt leave event.
    """
    self._hovered = False
    self.update()
    super().leaveEvent(event)

  def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
    """Marks thumb pressed during drag interactions.

    Args:
      event: Qt mouse press event.
    """
    self._pressed = True
    self.update()
    super().mousePressEvent(event)

  def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
    """Clears pressed state when pointer releases.

    Args:
      event: Qt mouse release event.
    """
    self._pressed = False
    self.update()
    super().mouseReleaseEvent(event)

  def paintEvent(self, _event: QtGui.QPaintEvent) -> None:
    """Paints an antialiased full-capsule scrollbar thumb on a clear track.

    Args:
      _event: Qt paint event (unused).
    """
    if self.maximum() <= self.minimum():
      return
    tmp_option = QtWidgets.QStyleOptionSlider()
    self.initStyleOption(tmp_option)
    tmp_style = self.style()
    if tmp_style is None:
      return
    tmp_slider = tmp_style.subControlRect(
        QtWidgets.QStyle.ComplexControl.CC_ScrollBar,
        tmp_option,
        QtWidgets.QStyle.SubControl.SC_ScrollBarSlider,
        self,
    )
    if not tmp_slider.isValid():
      return

    tmp_color_token = (
        self._palette.scrollbar_pressed
        if self._pressed
        else (
            self._palette.scrollbar_hover
            if self._hovered
            else self._palette.scrollbar_thumb
        )
    )
    tmp_thickness = 7.0 if (self._hovered or self._pressed) else 6.0
    tmp_radius = tmp_thickness * 0.5
    if self.orientation() == QtCore.Qt.Orientation.Vertical:
      tmp_thumb = QtCore.QRectF(
          self.width() * 0.5 - tmp_radius,
          float(tmp_slider.top()) + 2.0,
          tmp_thickness,
          max(tmp_thickness, float(tmp_slider.height()) - 4.0),
      )
    else:
      tmp_thumb = QtCore.QRectF(
          float(tmp_slider.left()) + 2.0,
          self.height() * 0.5 - tmp_radius,
          max(tmp_thickness, float(tmp_slider.width()) - 4.0),
          tmp_thickness,
      )

    tmp_painter = QtGui.QPainter(self)
    tmp_painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
    tmp_painter.setPen(QtCore.Qt.PenStyle.NoPen)
    tmp_painter.setBrush(_theme.parse_color(tmp_color_token))
    tmp_painter.drawRoundedRect(tmp_thumb, tmp_radius, tmp_radius)
    tmp_painter.end()


def _install_modern_scrollbars(
    area: QtWidgets.QAbstractScrollArea,
    palette: _theme.ThemePalette,
    registry_list: list[_ModernScrollBar],
) -> None:
  """Attaches rounded capsule vertical and horizontal scrollbars to area.

  Args:
    area: Scroll area or list widget to upgrade.
    palette: Active dark or light ThemePalette.
    registry_list: List collecting scrollbars for theme refresh callbacks.
  """
  tmp_vertical = _ModernScrollBar(
      QtCore.Qt.Orientation.Vertical, area, palette=palette
  )
  tmp_horizontal = _ModernScrollBar(
      QtCore.Qt.Orientation.Horizontal, area, palette=palette
  )
  area.setVerticalScrollBar(tmp_vertical)
  area.setHorizontalScrollBar(tmp_horizontal)
  registry_list.extend([tmp_vertical, tmp_horizontal])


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
  """Modern pill toggle switch for Load at start controls."""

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


class _StartupPathItemDelegate(QtWidgets.QStyledItemDelegate):
  """Custom item delegate removing dotted focus and painting solid cards."""

  def __init__(
      self,
      parent: QtWidgets.QWidget | None = None,
      palette: _theme.ThemePalette | None = None,
  ) -> None:
    """Initializes the startup folder row delegate.

    Args:
      parent: Optional owner widget.
      palette: Optional active ThemePalette.
    """
    super().__init__(parent)
    self._palette = (
        _theme.palette_for(_theme.detect_color_scheme())
        if palette is None
        else palette
    )
    """Active theme palette for card borders, text, and folder icon."""

  def apply_palette(self, palette: _theme.ThemePalette) -> None:
    """Updates palette tokens for subsequent item repaints.

    Args:
      palette: Newly active ThemePalette.
    """
    self._palette = palette

  def initStyleOption(
      self,
      option: QtWidgets.QStyleOptionViewItem,
      index: QtCore.QModelIndex,
  ) -> None:
    """Populates style option while stripping Qt's dotted State_HasFocus.

    Args:
      option: Mutable Qt item style option.
      index: Model index of the row being styled.
    """
    super().initStyleOption(option, index)
    option.state &= ~QtWidgets.QStyle.StateFlag.State_HasFocus

  def sizeHint(
      self,
      option: QtWidgets.QStyleOptionViewItem,
      index: QtCore.QModelIndex,
  ) -> QtCore.QSize:
    """Returns consistent crisp row height for startup folder entries.

    Args:
      option: Qt item style option.
      index: Model index of the row.

    Returns:
      Logical row QSize with 34 px height.
    """
    tmp_base = super().sizeHint(option, index)
    return QtCore.QSize(tmp_base.width(), max(34, tmp_base.height()))

  def paint(
      self,
      painter: QtGui.QPainter,
      option: QtWidgets.QStyleOptionViewItem,
      index: QtCore.QModelIndex,
  ) -> None:
    """Paints solid rounded selection/hover states, icon, and folder path.

    Args:
      painter: Active Qt painter.
      option: Styled view item option.
      index: Model index for the startup folder item.
    """
    painter.save()
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing, True)
    tmp_selected = bool(
        option.state & QtWidgets.QStyle.StateFlag.State_Selected
    )
    tmp_hovered = bool(
        option.state & QtWidgets.QStyle.StateFlag.State_MouseOver
    )
    tmp_widget = option.widget
    tmp_focused = bool(tmp_widget is not None and tmp_widget.hasFocus())

    tmp_scale = _icons.painter_device_scale(painter)
    tmp_pen_px = max(1, round(1.0 * tmp_scale))
    tmp_pen_width = tmp_pen_px / tmp_scale
    tmp_inset = 1.0 + tmp_pen_width * 0.5
    tmp_rectangle = QtCore.QRectF(option.rect).adjusted(
        tmp_inset, tmp_inset, -tmp_inset, -tmp_inset
    )

    if tmp_selected:
      tmp_border = _theme.parse_color(
          self._palette.accent if tmp_focused else self._palette.accent_border
      )
      painter.setPen(QtGui.QPen(tmp_border, tmp_pen_width))
      painter.setBrush(_theme.parse_color(self._palette.accent_subtle))
      painter.drawRoundedRect(tmp_rectangle, 6.0, 6.0)
    elif tmp_hovered:
      painter.setPen(
          QtGui.QPen(
              _theme.parse_color(self._palette.border_subtle), tmp_pen_width
          )
      )
      painter.setBrush(_theme.parse_color(self._palette.surface_card_hover))
      painter.drawRoundedRect(tmp_rectangle, 6.0, 6.0)

    tmp_icon_rectangle = QtCore.QRectF(
        tmp_rectangle.left() + 9.0,
        tmp_rectangle.center().y() - 7.0,
        14.0,
        14.0,
    )
    tmp_icon_color = (
        self._palette.text_primary
        if tmp_selected
        else self._palette.text_secondary
    )
    _icons.draw_folder(painter, tmp_icon_rectangle, tmp_icon_color)

    tmp_text_left = tmp_icon_rectangle.right() + 8.0
    tmp_text_rectangle = QtCore.QRectF(
        tmp_text_left,
        tmp_rectangle.top(),
        max(0.0, tmp_rectangle.right() - tmp_text_left - 8.0),
        tmp_rectangle.height(),
    )
    tmp_raw_text = str(index.data(QtCore.Qt.ItemDataRole.DisplayRole) or "")
    tmp_elided = option.fontMetrics.elidedText(
        tmp_raw_text,
        QtCore.Qt.TextElideMode.ElideMiddle,
        round(tmp_text_rectangle.width()),
    )
    painter.setPen(_theme.parse_color(self._palette.text_primary))
    painter.drawText(
        tmp_text_rectangle,
        int(
            QtCore.Qt.AlignmentFlag.AlignLeft
            | QtCore.Qt.AlignmentFlag.AlignVCenter
        ),
        tmp_elided,
    )
    painter.restore()


class _DropZoneFrame(QtWidgets.QFrame):
  """Styled drop target frame forwarding dropped plugin paths."""

  dropped = QtCore.Signal(list)
  """Emits accepted local file/folder paths when dropped."""

  def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
    """Initializes the drop zone frame.

    Args:
      parent: Optional parent widget.
    """
    super().__init__(parent)
    self.setObjectName("plugin_drop_zone")
    self.setAcceptDrops(True)

  def _set_drag_active(self, active: bool) -> None:
    """Updates drag_active property and repolishes the frame style.

    Args:
      active: Whether a valid drag hover is active.
    """
    self.setProperty("drag_active", active)
    tmp_style = self.style()
    if tmp_style is not None:
      tmp_style.unpolish(self)
      tmp_style.polish(self)

  def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
    """Accepts drag events carrying local plugin files or folders.

    Args:
      event: Qt drag-enter event.
    """
    if _extract_dropped_paths(event.mimeData()):
      self._set_drag_active(True)
      event.acceptProposedAction()
      return
    event.ignore()

  def dragLeaveEvent(self, event: QtGui.QDragLeaveEvent) -> None:
    """Clears active drag highlight when pointer leaves the drop zone.

    Args:
      event: Qt drag-leave event.
    """
    self._set_drag_active(False)
    super().dragLeaveEvent(event)

  def dropEvent(self, event: QtGui.QDropEvent) -> None:
    """Emits dropped local plugin paths and accepts the drop.

    Args:
      event: Qt drop event.
    """
    self._set_drag_active(False)
    tmp_paths = _extract_dropped_paths(event.mimeData())
    if tmp_paths:
      self.dropped.emit(tmp_paths)
      event.acceptProposedAction()
      return
    event.ignore()
