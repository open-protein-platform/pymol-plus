# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Qt views and supporting dialogs for the PyMOL+ Plugin Manager."""

from __future__ import annotations

import html
import pathlib
from collections.abc import Callable
from collections.abc import Sequence

import pymol.Qt
from pymol3 import _icons
from pymol3 import _theme
from pymol3._plugins import catalog
from pymol3._plugins import registry
from pymol3._plugins import service

QtCore = pymol.Qt.QtCore
"""QtCore module from PyMOL's active Qt binding."""

QtGui = pymol.Qt.QtGui
"""QtGui module from PyMOL's active Qt binding."""

QtWidgets = pymol.Qt.QtWidgets
"""QtWidgets module from PyMOL's active Qt binding."""

CONTROL_HEIGHT = 30
"""Uniform height in logical pixels for line edits and icon tool buttons."""

CATALOG_REFRESH_LINGER_MS = 3000
"""Milliseconds to keep finished catalog progress bar visible after refresh."""

_ICON_SIZE = 16
"""Logical icon size in pixels inside toolbar and row icon buttons."""

_DROP_SUFFIXES = (".py", ".zip", ".tar.gz", ".tgz")
"""File suffixes accepted when dragged onto the Plugin Manager."""

_STATUS_LABELS = {
    "loaded": ("Loaded", "accent"),
    "off_at_start": ("Off at start", "muted"),
    "not_loaded": ("Not loaded", "muted"),
    "failed": ("Failed", "danger"),
    "restart_pending": ("Removed, restart to finish", "danger"),
}
"""Display text and badge variant per plugin runtime status."""

_SOURCE_LABELS = {
    "catalog": "Catalog",
    "github": "GitHub",
    "pymolwiki": "PyMOLWiki",
    "url": "URL",
    "local": "File",
}
"""Human-readable badge labels per provenance source kind."""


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
    tmp_icon_rect = QtCore.QRectF(
        float(tmp_icon_x),
        float(tmp_icon_y),
        float(self._icon_size),
        float(self._icon_size),
    )
    tmp_icon_color = _icon_color_for_variant(self._palette, self._variant)
    if not tmp_enabled:
      tmp_painter.setOpacity(0.42)
    self._drawer(tmp_painter, tmp_icon_rect, tmp_icon_color)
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
    tmp_opt = QtWidgets.QStyleOptionSlider()
    self.initStyleOption(tmp_opt)
    tmp_style = self.style()
    if tmp_style is None:
      return
    tmp_slider = tmp_style.subControlRect(
        QtWidgets.QStyle.ComplexControl.CC_ScrollBar,
        tmp_opt,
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
  tmp_vbar = _ModernScrollBar(
      QtCore.Qt.Orientation.Vertical, area, palette=palette
  )
  tmp_hbar = _ModernScrollBar(
      QtCore.Qt.Orientation.Horizontal, area, palette=palette
  )
  area.setVerticalScrollBar(tmp_vbar)
  area.setHorizontalScrollBar(tmp_hbar)
  registry_list.extend([tmp_vbar, tmp_hbar])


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
      tmp_text_rect = QtCore.QRectF(
          tmp_box.right() + self._GAP,
          0.0,
          max(0.0, self.width() - tmp_box.right() - self._GAP),
          float(self.height()),
      )
      tmp_painter.drawText(
          tmp_text_rect,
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
      tmp_text_rect = QtCore.QRectF(
          tmp_track.right() + self._GAP,
          0.0,
          max(0.0, self.width() - tmp_track.right() - self._GAP),
          float(self.height()),
      )
      tmp_painter.drawText(
          tmp_text_rect,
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

    tmp_icon_rect = QtCore.QRectF(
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
    _icons.draw_folder(painter, tmp_icon_rect, tmp_icon_color)

    tmp_text_left = tmp_icon_rect.right() + 8.0
    tmp_text_rect = QtCore.QRectF(
        tmp_text_left,
        tmp_rectangle.top(),
        max(0.0, tmp_rectangle.right() - tmp_text_left - 8.0),
        tmp_rectangle.height(),
    )
    tmp_raw_text = str(index.data(QtCore.Qt.ItemDataRole.DisplayRole) or "")
    tmp_elided = option.fontMetrics.elidedText(
        tmp_raw_text,
        QtCore.Qt.TextElideMode.ElideMiddle,
        round(tmp_text_rect.width()),
    )
    painter.setPen(_theme.parse_color(self._palette.text_primary))
    painter.drawText(
        tmp_text_rect,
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


class PluginRowWidget(QtWidgets.QFrame):
  """Row card representing one installed or restart-pending plugin."""

  selection_changed = QtCore.Signal()
  """Emitted when the row's selection checkbox changes."""

  autoload_toggled = QtCore.Signal(str, bool)
  """Emitted with (plugin_name, enabled) when Load at start toggles."""

  info_clicked = QtCore.Signal(str)
  """Emitted with plugin_name when the Info icon button is clicked."""

  def __init__(
      self,
      entry: service.PluginStatusEntry,
      parent: QtWidgets.QWidget | None = None,
      palette: _theme.ThemePalette | None = None,
  ) -> None:
    """Builds the row UI from entry.

    Args:
      entry: Current status snapshot for the plugin.
      parent: Optional parent widget.
      palette: Optional active ThemePalette.
    """
    super().__init__(parent)
    self.setObjectName("plugin_row_card")
    self.entry = entry
    """Snapshot displayed by this row."""
    tmp_palette = (
        _theme.palette_for(_theme.detect_color_scheme())
        if palette is None
        else palette
    )
    self._icon_buttons: list[
        tuple[_IconToolButton, _icons.IconDrawer, str]
    ] = []
    """Themed icon buttons inside this row."""

    tmp_layout = QtWidgets.QHBoxLayout(self)
    tmp_layout.setContentsMargins(12, 9, 12, 9)
    tmp_layout.setSpacing(10)

    self.select_checkbox = ModernCheckBox("", self, palette=tmp_palette)
    """Modern selection checkbox for batch actions."""
    self.select_checkbox.setToolTip("Select plugin")
    self.select_checkbox.setAccessibleName("Select plugin")
    self.select_checkbox.setEnabled(entry.status != "restart_pending")
    self.select_checkbox.toggled.connect(
        lambda _checked: self.selection_changed.emit()
    )
    tmp_layout.addWidget(self.select_checkbox)

    tmp_info_col = QtWidgets.QVBoxLayout()
    tmp_info_col.setSpacing(4)

    tmp_top_line = QtWidgets.QHBoxLayout()
    tmp_top_line.setSpacing(6)
    self.name_label = QtWidgets.QLabel(entry.name, self)
    """Plugin module name label."""
    tmp_font = self.name_label.font()
    tmp_font.setBold(True)
    self.name_label.setFont(tmp_font)
    self.name_label.setWordWrap(False)
    tmp_top_line.addWidget(
        self.name_label, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )

    tmp_ver_text = f"v{entry.version}" if entry.version else ""
    self.version_label = QtWidgets.QLabel(tmp_ver_text, self)
    """Version caption label."""
    self.version_label.setProperty("role", "muted")
    tmp_top_line.addWidget(
        self.version_label, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )

    tmp_source_text = _SOURCE_LABELS.get(entry.source_kind, "File")
    self.source_badge = QtWidgets.QLabel(tmp_source_text, self)
    """Source provenance badge."""
    self.source_badge.setProperty("badge", "muted")
    self.source_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    self.source_badge.setSizePolicy(
        QtWidgets.QSizePolicy.Policy.Fixed,
        QtWidgets.QSizePolicy.Policy.Fixed,
    )
    tmp_top_line.addWidget(
        self.source_badge, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )

    tmp_status_text, tmp_badge_kind = _STATUS_LABELS.get(
        entry.status, ("Not loaded", "muted")
    )
    self.status_label = QtWidgets.QLabel(tmp_status_text, self)
    """Status badge label."""
    self.status_label.setProperty("badge", tmp_badge_kind)
    self.status_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    self.status_label.setSizePolicy(
        QtWidgets.QSizePolicy.Policy.Fixed,
        QtWidgets.QSizePolicy.Policy.Fixed,
    )
    tmp_top_line.addWidget(
        self.status_label, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )
    if entry.update_available_version:
      tmp_update_badge = QtWidgets.QLabel(
          f"Update v{entry.update_available_version}", self
      )
      tmp_update_badge.setProperty("badge", "info")
      tmp_update_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
      tmp_update_badge.setSizePolicy(
          QtWidgets.QSizePolicy.Policy.Fixed,
          QtWidgets.QSizePolicy.Policy.Fixed,
      )
      tmp_top_line.addWidget(
          tmp_update_badge, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
      )
    tmp_top_line.addStretch(1)
    tmp_info_col.addLayout(tmp_top_line)

    tmp_details: list[str] = []
    if not entry.is_default_folder and entry.folder:
      tmp_details.append(f"Folder: {entry.folder}")
    if entry.load_error:
      tmp_details.append(entry.load_error)
    if entry.restart_reasons:
      tmp_details.append("; ".join(entry.restart_reasons))

    self.details_label: QtWidgets.QLabel | None = None
    """Optional wrapped secondary line showing folder path, errors, or notes."""
    if tmp_details:
      tmp_detail_text = " | ".join(tmp_details)
      self.details_label = QtWidgets.QLabel(tmp_detail_text, self)
      self.details_label.setProperty("role", "muted")
      self.details_label.setWordWrap(True)
      self.details_label.setTextInteractionFlags(
          QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
      )
      self.details_label.setToolTip(tmp_detail_text)
      tmp_detail_font = self.details_label.font()
      tmp_detail_font.setPointSize(9)
      self.details_label.setFont(tmp_detail_font)
      tmp_info_col.addWidget(self.details_label)

    tmp_layout.addLayout(tmp_info_col, 1)

    self.autoload_checkbox = ToggleSwitch("", self, palette=tmp_palette)
    """Modern pill toggle controlling startup autoload."""
    self.autoload_checkbox.setToolTip("Load at start")
    self.autoload_checkbox.setAccessibleName("Load at start")
    self.autoload_checkbox.setChecked(entry.autoload)
    self.autoload_checkbox.setEnabled(entry.status != "restart_pending")
    self.autoload_checkbox.toggled.connect(
        lambda checked: self.autoload_toggled.emit(entry.name, checked)
    )
    tmp_layout.addWidget(self.autoload_checkbox)

    self.info_button = _make_icon_button(
        self,
        _icons.draw_info,
        "Plugin info",
        tmp_palette,
        self._icon_buttons,
        variant="info",
    )
    """Icon button opening plugin metadata and docstring."""
    self.info_button.setEnabled(entry.status != "restart_pending")
    self.info_button.clicked.connect(
        lambda _checked=False: self.info_clicked.emit(entry.name)
    )
    tmp_layout.addWidget(self.info_button)

  def apply_palette(self, palette: _theme.ThemePalette) -> None:
    """Applies palette colors to custom-painted controls and icons.

    Args:
      palette: Active dark or light ThemePalette.
    """
    self.select_checkbox.apply_palette(palette)
    self.autoload_checkbox.apply_palette(palette)
    _refresh_icon_buttons(self._icon_buttons, palette)


class CatalogRowWidget(QtWidgets.QFrame):
  """Row card representing one entry in the curated PyMOL+ Catalog."""

  selection_changed = QtCore.Signal()
  """Emitted when the catalog row selection checkbox toggles."""

  def __init__(
      self,
      entry: catalog.CatalogEntry,
      installed_version: str | None = None,
      update_available: bool = False,
      older_tested: bool = False,
      parent: QtWidgets.QWidget | None = None,
      palette: _theme.ThemePalette | None = None,
  ) -> None:
    """Builds a curated catalog row card from entry and install status.

    Args:
      entry: Curated CatalogEntry metadata.
      installed_version: Currently installed version string, or None.
      update_available: True when catalog version exceeds installed_version.
      older_tested: True when tested_with is older than running PyMOL+.
      parent: Optional parent widget.
      palette: Optional active ThemePalette.
    """
    super().__init__(parent)
    self.setObjectName("plugin_row_card")
    self.entry = entry
    """Curated catalog entry metadata."""
    tmp_palette = (
        _theme.palette_for(_theme.detect_color_scheme())
        if palette is None
        else palette
    )

    tmp_layout = QtWidgets.QHBoxLayout(self)
    tmp_layout.setContentsMargins(12, 9, 12, 9)
    tmp_layout.setSpacing(10)

    self.select_checkbox = ModernCheckBox("", self, palette=tmp_palette)
    """Modern checkbox selecting this catalog plugin for install."""
    self.select_checkbox.setToolTip(f"Select {entry.title}")
    self.select_checkbox.setAccessibleName(f"Select {entry.title}")
    self.select_checkbox.toggled.connect(
        lambda _checked: self.selection_changed.emit()
    )
    tmp_layout.addWidget(self.select_checkbox)

    tmp_info_col = QtWidgets.QVBoxLayout()
    tmp_info_col.setSpacing(4)

    tmp_top = QtWidgets.QHBoxLayout()
    tmp_top.setSpacing(6)
    self.title_label = QtWidgets.QLabel(entry.title, self)
    """Catalog display title label."""
    tmp_font = self.title_label.font()
    tmp_font.setBold(True)
    self.title_label.setFont(tmp_font)
    self.title_label.setWordWrap(False)
    tmp_top.addWidget(
        self.title_label, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )

    self.version_label = QtWidgets.QLabel(f"v{entry.version}", self)
    """Catalog version label."""
    self.version_label.setProperty("role", "muted")
    tmp_top.addWidget(
        self.version_label, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )

    self.licence_badge = QtWidgets.QLabel(entry.licence, self)
    """Plugin SPDX or open-source licence badge."""
    self.licence_badge.setProperty("badge", "licence")
    self.licence_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    self.licence_badge.setSizePolicy(
        QtWidgets.QSizePolicy.Policy.Fixed,
        QtWidgets.QSizePolicy.Policy.Fixed,
    )
    tmp_top.addWidget(
        self.licence_badge, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )

    self.status_badge: QtWidgets.QLabel | None = None
    """Badge indicating Installed or Update available status."""
    if update_available:
      self.status_badge = QtWidgets.QLabel(
          f"Update available (v{entry.version})", self
      )
      self.status_badge.setProperty("badge", "info")
      self.status_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
      self.status_badge.setSizePolicy(
          QtWidgets.QSizePolicy.Policy.Fixed,
          QtWidgets.QSizePolicy.Policy.Fixed,
      )
      tmp_top.addWidget(
          self.status_badge, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
      )
    elif installed_version is not None:
      self.status_badge = QtWidgets.QLabel("Installed", self)
      self.status_badge.setProperty("badge", "accent")
      self.status_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
      self.status_badge.setSizePolicy(
          QtWidgets.QSizePolicy.Policy.Fixed,
          QtWidgets.QSizePolicy.Policy.Fixed,
      )
      tmp_top.addWidget(
          self.status_badge, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
      )

    self.tested_badge: QtWidgets.QLabel | None = None
    """Optional badge shown when tested_with predates this PyMOL+ build."""
    if older_tested:
      self.tested_badge = QtWidgets.QLabel(
          "Not tested with this version", self
      )
      self.tested_badge.setProperty("badge", "muted")
      self.tested_badge.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
      self.tested_badge.setSizePolicy(
          QtWidgets.QSizePolicy.Policy.Fixed,
          QtWidgets.QSizePolicy.Policy.Fixed,
      )
      tmp_top.addWidget(
          self.tested_badge, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
      )

    tmp_top.addStretch(1)
    tmp_info_col.addLayout(tmp_top)

    self.description_label = QtWidgets.QLabel(entry.description, self)
    """Wrapped plugin description."""
    self.description_label.setProperty("role", "muted")
    self.description_label.setWordWrap(True)
    self.description_label.setTextInteractionFlags(
        QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
    )
    tmp_info_col.addWidget(self.description_label)

    tmp_meta = QtWidgets.QHBoxLayout()
    tmp_meta.setSpacing(10)
    tmp_safe_url = html.escape(entry.homepage, quote=True)
    self.homepage_label = QtWidgets.QLabel(
        f"<a href='{tmp_safe_url}'>{tmp_safe_url}</a>", self
    )
    """Clickable HTTPS homepage link."""
    self.homepage_label.setProperty("role", "muted")
    self.homepage_label.setOpenExternalLinks(True)
    self.homepage_label.setToolTip(entry.homepage)
    tmp_meta.addWidget(self.homepage_label)
    if entry.requirements:
      tmp_reqs_text = "Requires: " + ", ".join(entry.requirements)
      tmp_reqs_label = QtWidgets.QLabel(tmp_reqs_text, self)
      tmp_reqs_label.setProperty("role", "muted")
      tmp_reqs_label.setWordWrap(True)
      tmp_meta.addWidget(tmp_reqs_label, 1)
    else:
      tmp_meta.addStretch(1)
    tmp_info_col.addLayout(tmp_meta)

    tmp_layout.addLayout(tmp_info_col, 1)

  def apply_palette(self, palette: _theme.ThemePalette) -> None:
    """Applies dark or light palette colors to checkbox painting.

    Args:
      palette: Active ThemePalette.
    """
    self.select_checkbox.apply_palette(palette)


class PluginManagerView(QtWidgets.QDialog):
  """Main PyMOL+ Plugin Manager dialog with Installed, Catalog, Settings."""

  files_dropped = QtCore.Signal(list)
  """Emits dropped local plugin paths."""

  install_files_requested = QtCore.Signal()
  """Emits when the user clicks Install from files."""

  install_urls_requested = QtCore.Signal(list)
  """Emits non-empty URL lines submitted for batch install."""

  batch_uninstall_requested = QtCore.Signal(list)
  """Emits selected plugin names to uninstall."""

  batch_update_requested = QtCore.Signal(list)
  """Emits selected installed catalog plugin names to update."""

  batch_autoload_requested = QtCore.Signal(list, bool)
  """Emits (plugin_names, enabled) for batch autoload changes."""

  autoload_toggled = QtCore.Signal(str, bool)
  """Emits (plugin_name, enabled) when one row's switch toggles."""

  info_requested = QtCore.Signal(str)
  """Emits plugin name when Info is clicked."""

  catalog_refresh_requested = QtCore.Signal()
  """Emits when the user clicks Refresh catalog."""

  catalog_install_requested = QtCore.Signal(list)
  """Emits selected catalog plugin names to install."""

  catalog_update_all_requested = QtCore.Signal()
  """Emits when the user clicks Update all on the Catalog tab."""

  export_list_requested = QtCore.Signal()
  """Emits when Export plugin list is clicked."""

  import_list_requested = QtCore.Signal()
  """Emits when Install from list is clicked."""

  change_location_requested = QtCore.Signal()
  """Emits when the Settings Change location button is clicked."""

  reset_location_requested = QtCore.Signal()
  """Emits when Reset install location is clicked on Settings."""

  startup_paths_changed = QtCore.Signal(list)
  """Emits updated startup plugin directories from Settings."""

  catalog_url_changed = QtCore.Signal(str)
  """Emits updated catalog URL from Settings."""

  load_new_at_start_changed = QtCore.Signal(bool)
  """Emits updated Load new plugins at start setting."""

  network_access_changed = QtCore.Signal(bool)
  """Emits updated Allow online catalog and downloads preference."""

  def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
    """Initializes the three-tab Plugin Manager dialog.

    Args:
      parent: Optional parent widget.
    """
    super().__init__(parent)
    self.setObjectName("pymol3_plugin_manager")
    self.setWindowTitle("Plugin Manager")
    self.setAcceptDrops(True)
    self.setMinimumSize(760, 560)
    self.resize(820, 640)

    self._scheme = _theme.detect_color_scheme()
    """Active theme scheme (dark or light)."""
    self._icon_buttons: list[
        tuple[_IconToolButton, _icons.IconDrawer, str]
    ] = []
    """Registered icon buttons refreshed when the theme changes."""
    self._scrollbars: list[_ModernScrollBar] = []
    """Registered modern pill scrollbars refreshed on theme change."""
    self._catalog_has_updates = False
    """Tracks whether the currently loaded catalog has available updates."""
    self._catalog_progress_hide_timer = QtCore.QTimer(self)
    """Single-shot timer hiding finished catalog progress after lingering."""
    self._catalog_progress_hide_timer.setSingleShot(True)
    self._catalog_progress_hide_timer.timeout.connect(
        self._hide_catalog_progress
    )
    self.row_widgets: dict[str, PluginRowWidget] = {}
    """Rendered installed plugin rows keyed by plugin name."""
    self.catalog_row_widgets: dict[str, CatalogRowWidget] = {}
    """Rendered curated catalog rows keyed by catalog plugin name."""
    self._default_location_path = ""
    """Fallback location shown when install dir is reset."""
    self._remove_folder_confirm: Callable[
        [QtWidgets.QWidget, str], bool
    ] = self._default_remove_folder_confirm
    """Confirmation callback invoked before removing a startup folder."""

    tmp_palette = _theme.palette_for(self._scheme)
    self._tooltip_popup = _ModernToolTip(self, palette=tmp_palette)
    """Translucent rounded floating tooltip popup for PluginManagerView."""
    self._tooltip_filter = _ModernToolTipFilter(self._tooltip_popup, self)
    """Event filter routing child tooltips to _tooltip_popup."""
    tmp_root = QtWidgets.QVBoxLayout(self)
    tmp_root.setContentsMargins(14, 14, 14, 14)
    tmp_root.setSpacing(10)

    self.notice_banner = QtWidgets.QFrame(self)
    """Inline warning/error banner."""
    self.notice_banner.setObjectName("plugin_notice_banner")
    tmp_banner_layout = QtWidgets.QHBoxLayout(self.notice_banner)
    tmp_banner_layout.setContentsMargins(10, 6, 10, 6)
    tmp_banner_layout.setSpacing(8)
    tmp_notice_scroll = QtWidgets.QScrollArea(self.notice_banner)
    tmp_notice_scroll.setWidgetResizable(True)
    tmp_notice_scroll.setMaximumHeight(68)
    _install_modern_scrollbars(tmp_notice_scroll, tmp_palette, self._scrollbars)
    tmp_notice_scroll.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_notice_scroll.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.notice_label = QtWidgets.QLabel("", tmp_notice_scroll)
    """Message shown inside notice_banner."""
    self.notice_label.setObjectName("plugin_notice_label")
    self.notice_label.setWordWrap(True)
    self.notice_label.setTextInteractionFlags(
        QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
    )
    tmp_notice_scroll.setWidget(self.notice_label)
    self.dismiss_notice_button = _make_icon_button(
        self.notice_banner,
        _icons.draw_close,
        "Dismiss",
        tmp_palette,
        self._icon_buttons,
    )
    """Icon button dismissing the inline notice banner."""
    self.dismiss_notice_button.clicked.connect(self.clear_notice)
    tmp_banner_layout.addWidget(tmp_notice_scroll, 1)
    tmp_banner_layout.addWidget(self.dismiss_notice_button)
    self.notice_banner.hide()
    tmp_root.addWidget(self.notice_banner)

    self.tabs = QtWidgets.QTabWidget(self)
    """Primary tab widget holding Installed, Catalog, and Settings."""
    self.tabs.setDocumentMode(True)
    self.tabs.tabBar().setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    tmp_root.addWidget(self.tabs, 1)

    self._build_installed_tab(tmp_palette)
    self._build_catalog_tab(tmp_palette)
    self._build_settings_tab(tmp_palette)
    self._tooltip_filter.install_on(self)
    self.apply_theme(self._scheme)

  def _build_installed_tab(self, palette: _theme.ThemePalette) -> None:
    """Constructs the Installed tab with drop zone, URL box, and list.

    Args:
      palette: Active ThemePalette.
    """
    tmp_tab = QtWidgets.QWidget(self.tabs)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_tab)
    tmp_layout.setSpacing(10)

    tmp_top_bar = QtWidgets.QHBoxLayout()
    tmp_top_bar.setSpacing(6)
    self.drop_zone = _DropZoneFrame(tmp_tab)
    """Drag-and-drop install bar."""
    self.drop_zone.setFixedHeight(46)
    self.drop_zone.dropped.connect(self.files_dropped.emit)
    tmp_dz_layout = QtWidgets.QHBoxLayout(self.drop_zone)
    tmp_dz_layout.setContentsMargins(12, 4, 12, 4)
    tmp_dz_label = QtWidgets.QLabel(
        "Drop .py, .zip, or plugin folders here", self.drop_zone
    )
    tmp_dz_label.setProperty("role", "muted")
    tmp_dz_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    tmp_dz_layout.addWidget(tmp_dz_label, 1)

    self.install_files_button = _make_icon_button(
        tmp_tab,
        _icons.draw_file_plus,
        "Install from files",
        palette,
        self._icon_buttons,
    )
    """Icon button opening multi-file plugin picker."""
    self.install_files_button.clicked.connect(
        lambda _checked=False: self.install_files_requested.emit()
    )
    self.export_list_button = _make_icon_button(
        tmp_tab,
        _icons.draw_upload,
        "Export plugin list",
        palette,
        self._icon_buttons,
    )
    """Icon button exporting installed plugins to JSON."""
    self.export_list_button.clicked.connect(
        lambda _checked=False: self.export_list_requested.emit()
    )
    self.import_list_button = _make_icon_button(
        tmp_tab,
        _icons.draw_list_import,
        "Install from list",
        palette,
        self._icon_buttons,
    )
    """Icon button importing and installing plugins from JSON."""
    self.import_list_button.clicked.connect(
        lambda _checked=False: self.import_list_requested.emit()
    )
    tmp_top_bar.addWidget(self.drop_zone, 1)
    tmp_top_bar.addWidget(
        self.install_files_button, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )
    tmp_top_bar.addWidget(
        self.export_list_button, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )
    tmp_top_bar.addWidget(
        self.import_list_button, 0, QtCore.Qt.AlignmentFlag.AlignVCenter
    )
    tmp_layout.addLayout(tmp_top_bar)

    tmp_url_row = QtWidgets.QHBoxLayout()
    tmp_url_row.setSpacing(6)
    self.url_input = QtWidgets.QPlainTextEdit(tmp_tab)
    """Multi-line URL input for PyMOLWiki, GitHub, ZIP, or .py URLs."""
    self.url_input.setPlaceholderText(
        "Paste one or more URLs (PyMOLWiki, GitHub, ZIP, or .py)…"
    )
    self.url_input.setMinimumHeight(62)
    self.url_input.setMaximumHeight(92)
    _install_modern_scrollbars(self.url_input, palette, self._scrollbars)
    self.url_input.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.url_input.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.install_urls_button = _make_icon_button(
        tmp_tab,
        _icons.draw_download,
        "Install",
        palette,
        self._icon_buttons,
        variant="primary",
    )
    """Primary icon button launching batch install for pasted URLs."""
    self.install_urls_button.setEnabled(False)
    self.url_input.textChanged.connect(self._update_url_install_button)
    self.install_urls_button.clicked.connect(self._emit_install_urls)
    tmp_url_row.addWidget(self.url_input, 1)
    tmp_url_row.addWidget(
        self.install_urls_button, 0, QtCore.Qt.AlignmentFlag.AlignTop
    )
    tmp_layout.addLayout(tmp_url_row)

    tmp_filter_row = QtWidgets.QHBoxLayout()
    tmp_filter_row.setSpacing(6)
    self.filter_edit = _configure_line_edit(QtWidgets.QLineEdit(tmp_tab))
    """Filter box narrowing visible installed plugin rows."""
    self.filter_edit.setPlaceholderText("Filter installed plugins…")
    self.filter_edit.textChanged.connect(self._apply_filter)
    tmp_filter_row.addWidget(self.filter_edit, 1)

    self.selection_label = QtWidgets.QLabel("0 selected", tmp_tab)
    """Selection count caption."""
    self.selection_label.setProperty("role", "muted")
    tmp_filter_row.addWidget(self.selection_label)

    self.batch_autoload_chip = QtWidgets.QFrame(tmp_tab)
    """Pill-framed container grouping the batch Load at start toggle."""
    self.batch_autoload_chip.setObjectName("batch_autoload_chip")
    self.batch_autoload_chip.setFixedHeight(CONTROL_HEIGHT)
    self.batch_autoload_chip.setProperty("disabled_state", True)
    tmp_chip_layout = QtWidgets.QHBoxLayout(self.batch_autoload_chip)
    tmp_chip_layout.setContentsMargins(8, 0, 10, 0)
    tmp_chip_layout.setSpacing(0)
    self.batch_autoload_switch = ToggleSwitch(
        "Load at start", self.batch_autoload_chip, palette=palette
    )
    """Batch toggle switch enabling or disabling Load at start cleanly."""
    self.batch_autoload_switch.setAccessibleName("Load at start")
    self.batch_autoload_switch.setEnabled(False)
    self.batch_autoload_switch.clicked.connect(
        self._on_batch_autoload_clicked
    )
    tmp_chip_layout.addWidget(self.batch_autoload_switch)

    self.batch_update_button = _make_icon_button(
        tmp_tab,
        _icons.draw_update,
        "Update",
        palette,
        self._icon_buttons,
        icon_size=18,
    )
    """Icon button updating selected catalog plugins."""
    self.batch_update_button.setEnabled(False)
    self.batch_update_button.clicked.connect(
        lambda _checked=False: self.batch_update_requested.emit(
            self.selected_updatable_plugin_names()
        )
    )
    self.batch_uninstall_button = _make_icon_button(
        tmp_tab,
        _icons.draw_trash,
        "Uninstall",
        palette,
        self._icon_buttons,
        variant="danger",
    )
    """Danger icon button uninstalling all ticked plugins without restart."""
    self.batch_uninstall_button.clicked.connect(
        lambda _checked=False: self.batch_uninstall_requested.emit(
            self.selected_plugin_names()
        )
    )
    tmp_filter_row.addWidget(self.batch_autoload_chip)
    tmp_filter_row.addWidget(self.batch_update_button)
    tmp_filter_row.addWidget(self.batch_uninstall_button)
    tmp_layout.addLayout(tmp_filter_row)

    self.installed_list_frame = QtWidgets.QFrame(tmp_tab)
    """Rounded container frame framing the installed plugins list view."""
    self.installed_list_frame.setObjectName("plugin_list_surface")
    tmp_inst_frame_layout = QtWidgets.QVBoxLayout(self.installed_list_frame)
    tmp_inst_frame_layout.setContentsMargins(6, 6, 6, 6)
    tmp_inst_frame_layout.setSpacing(0)

    self.installed_scroll = QtWidgets.QScrollArea(self.installed_list_frame)
    """Scroll container holding installed plugin rows."""
    self.installed_scroll.setObjectName("plugin_list_scroll")
    self.installed_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
    self.installed_scroll.viewport().setAutoFillBackground(False)
    self.installed_scroll.setWidgetResizable(True)
    _install_modern_scrollbars(
        self.installed_scroll, palette, self._scrollbars
    )
    self.installed_scroll.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.installed_scroll.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self._installed_container = QtWidgets.QWidget(self.installed_scroll)
    """Inner container widget inside installed_scroll."""
    self._installed_container.setObjectName("plugin_list_container")
    self._installed_list_layout = QtWidgets.QVBoxLayout(
        self._installed_container
    )
    """Vertical layout holding PluginRowWidget cards."""
    self._installed_list_layout.setContentsMargins(2, 2, 4, 2)
    self._installed_list_layout.setSpacing(6)
    self._installed_list_layout.addStretch(1)
    self.installed_scroll.setWidget(self._installed_container)
    tmp_inst_frame_layout.addWidget(self.installed_scroll)
    tmp_layout.addWidget(self.installed_list_frame, 1)

    self._update_batch_buttons()
    self.tabs.addTab(tmp_tab, "Installed")

  def _build_catalog_tab(self, palette: _theme.ThemePalette) -> None:
    """Constructs the Catalog tab scaffold before catalog fetching loads it.

    Args:
      palette: Active ThemePalette.
    """
    tmp_tab = QtWidgets.QWidget(self.tabs)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_tab)
    tmp_layout.setSpacing(10)

    tmp_top = QtWidgets.QHBoxLayout()
    tmp_top.setSpacing(6)
    self.catalog_search_edit = _configure_line_edit(
        QtWidgets.QLineEdit(tmp_tab)
    )
    """Search box for the curated plugin catalog."""
    self.catalog_search_edit.setPlaceholderText("Search catalog…")
    self.catalog_search_edit.textChanged.connect(self._apply_catalog_filter)
    self.catalog_refresh_button = _make_icon_button(
        tmp_tab,
        _icons.draw_refresh,
        "Refresh catalog",
        palette,
        self._icon_buttons,
    )
    """Icon button refreshing the catalog list."""
    self.catalog_refresh_button.clicked.connect(
        self.catalog_refresh_requested.emit
    )
    self.catalog_update_all_button = _make_icon_button(
        tmp_tab,
        _icons.draw_update_all,
        "Update all",
        palette,
        self._icon_buttons,
        icon_size=18,
    )
    """Icon button updating all installed catalog plugins."""
    self.catalog_update_all_button.setEnabled(False)
    self.catalog_update_all_button.clicked.connect(
        self.catalog_update_all_requested.emit
    )
    self.catalog_install_button = _make_icon_button(
        tmp_tab,
        _icons.draw_download,
        "Install selected",
        palette,
        self._icon_buttons,
        variant="primary",
    )
    """Primary icon button installing ticked catalog entries."""
    self.catalog_install_button.setEnabled(False)
    self.catalog_install_button.clicked.connect(
        lambda _checked=False: self.catalog_install_requested.emit(
            self.selected_catalog_names()
        )
    )
    tmp_top.addWidget(self.catalog_search_edit, 1)
    tmp_top.addWidget(self.catalog_refresh_button)
    tmp_top.addWidget(self.catalog_update_all_button)
    tmp_top.addWidget(self.catalog_install_button)
    tmp_layout.addLayout(tmp_top)

    self.catalog_progress_frame = QtWidgets.QFrame(tmp_tab)
    """Live progress bar banner displayed while refreshing the catalog."""
    tmp_prog_layout = QtWidgets.QHBoxLayout(self.catalog_progress_frame)
    tmp_prog_layout.setContentsMargins(2, 0, 2, 0)
    tmp_prog_layout.setSpacing(10)
    self.catalog_progress_label = QtWidgets.QLabel(
        "Refreshing catalog", self.catalog_progress_frame
    )
    """Status caption shown alongside catalog_progress_bar."""
    self.catalog_progress_label.setProperty("role", "muted")
    self.catalog_progress_bar = QtWidgets.QProgressBar(
        self.catalog_progress_frame
    )
    """Indeterminate progress bar active during catalog refresh."""
    self.catalog_progress_bar.setObjectName("catalog_refresh_progress")
    self.catalog_progress_bar.setRange(0, 0)
    self.catalog_progress_bar.setTextVisible(False)
    self.catalog_progress_bar.setFixedHeight(6)
    tmp_prog_layout.addWidget(self.catalog_progress_label)
    tmp_prog_layout.addWidget(self.catalog_progress_bar, 1)
    self.catalog_progress_frame.hide()
    tmp_layout.addWidget(self.catalog_progress_frame)

    self.catalog_offline_label = QtWidgets.QLabel("", tmp_tab)
    """Banner shown when displaying the bundled offline catalog copy."""
    self.catalog_offline_label.setProperty("role", "muted")
    self.catalog_offline_label.setWordWrap(True)
    self.catalog_offline_label.hide()
    tmp_layout.addWidget(self.catalog_offline_label)

    self.catalog_list_frame = QtWidgets.QFrame(tmp_tab)
    """Rounded container frame framing the curated catalog list view."""
    self.catalog_list_frame.setObjectName("plugin_list_surface")
    tmp_cat_frame_layout = QtWidgets.QVBoxLayout(self.catalog_list_frame)
    tmp_cat_frame_layout.setContentsMargins(6, 6, 6, 6)
    tmp_cat_frame_layout.setSpacing(0)

    self.catalog_scroll = QtWidgets.QScrollArea(self.catalog_list_frame)
    """Scroll container holding curated CatalogRowWidget cards."""
    self.catalog_scroll.setObjectName("plugin_list_scroll")
    self.catalog_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
    self.catalog_scroll.viewport().setAutoFillBackground(False)
    self.catalog_scroll.setWidgetResizable(True)
    _install_modern_scrollbars(self.catalog_scroll, palette, self._scrollbars)
    self.catalog_scroll.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.catalog_scroll.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self._catalog_container = QtWidgets.QWidget(self.catalog_scroll)
    """Inner container holding curated catalog cards."""
    self._catalog_container.setObjectName("plugin_list_container")
    self._catalog_list_layout = QtWidgets.QVBoxLayout(self._catalog_container)
    """Vertical layout holding CatalogRowWidget cards."""
    self._catalog_list_layout.setContentsMargins(2, 2, 4, 2)
    self._catalog_list_layout.setSpacing(6)
    self._catalog_list_layout.addStretch(1)
    self.catalog_scroll.setWidget(self._catalog_container)
    tmp_cat_frame_layout.addWidget(self.catalog_scroll)
    tmp_layout.addWidget(self.catalog_list_frame, 1)

    self.catalog_placeholder = QtWidgets.QLabel(
        "No catalog entries available.", tmp_tab
    )
    """Fallback label shown when catalog contains zero entries."""
    self.catalog_placeholder.setProperty("role", "muted")
    self.catalog_placeholder.setWordWrap(True)
    self.catalog_placeholder.setAlignment(
        QtCore.Qt.AlignmentFlag.AlignCenter
    )
    self.catalog_placeholder.hide()
    tmp_layout.addWidget(self.catalog_placeholder)
    self.tabs.addTab(tmp_tab, "Catalog")

  def _build_settings_tab(self, palette: _theme.ThemePalette) -> None:
    """Constructs the Settings tab for install location, path, and catalog.

    Args:
      palette: Active ThemePalette.
    """
    tmp_tab = QtWidgets.QWidget(self.tabs)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_tab)
    tmp_layout.setSpacing(12)

    tmp_layout.addWidget(QtWidgets.QLabel("Install location", tmp_tab))
    tmp_loc_row, self.location_edit, self.location_button = _make_location_row(
        tmp_tab, palette, self._icon_buttons
    )
    """Read-only install location field and Change location folder button."""
    self.location_button.clicked.connect(
        lambda _checked=False: self.change_location_requested.emit()
    )
    self.reset_location_button = _make_icon_button(
        tmp_tab,
        _icons.draw_refresh,
        "Reset install location",
        palette,
        self._icon_buttons,
    )
    """Icon button restoring the default PyMOL+ install location."""
    self.reset_location_button.setEnabled(False)
    self.reset_location_button.clicked.connect(
        lambda _checked=False: self.reset_location_requested.emit()
    )
    tmp_loc_row.addWidget(self.reset_location_button)
    tmp_layout.addLayout(tmp_loc_row)

    tmp_layout.addWidget(
        QtWidgets.QLabel("Plugin folders (startup path)", tmp_tab)
    )
    tmp_path_row = QtWidgets.QHBoxLayout()
    tmp_path_row.setSpacing(6)
    self.startup_paths_list = QtWidgets.QListWidget(tmp_tab)
    """List of PyMOL startup plugin search directories."""
    self.startup_paths_list.setObjectName("startup_paths_list")
    self.startup_paths_list.setSpacing(2)
    self.startup_paths_list.setIconSize(QtCore.QSize(14, 14))
    self.startup_paths_list.setMouseTracking(True)
    self._startup_path_delegate = _StartupPathItemDelegate(
        self.startup_paths_list, palette=palette
    )
    """Custom delegate drawing solid focus/hover states without dotted lines."""
    self.startup_paths_list.setItemDelegate(self._startup_path_delegate)
    _install_modern_scrollbars(
        self.startup_paths_list, palette, self._scrollbars
    )
    self.startup_paths_list.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.startup_paths_list.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_path_row.addWidget(self.startup_paths_list, 1)

    tmp_path_btns = QtWidgets.QVBoxLayout()
    tmp_path_btns.setSpacing(6)
    self.path_add_button = _make_icon_button(
        tmp_tab,
        _icons.draw_plus,
        "Add plugin folder",
        palette,
        self._icon_buttons,
    )
    """Icon button adding a folder to the startup path."""
    self.path_up_button = _make_icon_button(
        tmp_tab,
        _icons.draw_arrow_up,
        "Move up",
        palette,
        self._icon_buttons,
    )
    """Icon button moving the selected startup path higher."""
    self.path_down_button = _make_icon_button(
        tmp_tab,
        _icons.draw_arrow_down,
        "Move down",
        palette,
        self._icon_buttons,
    )
    """Icon button moving the selected startup path lower."""
    self.path_remove_button = _make_icon_button(
        tmp_tab,
        _icons.draw_trash,
        "Remove plugin folder",
        palette,
        self._icon_buttons,
        variant="danger",
    )
    """Danger icon button removing the selected startup path."""
    self.path_add_button.clicked.connect(self._add_startup_path)
    self.path_up_button.clicked.connect(lambda: self._move_startup_path(-1))
    self.path_down_button.clicked.connect(lambda: self._move_startup_path(1))
    self.path_remove_button.clicked.connect(self._remove_startup_path)
    self.startup_paths_list.currentRowChanged.connect(
        lambda _row: self._update_startup_path_buttons()
    )
    self._update_startup_path_buttons()
    for tmp_button in (
        self.path_add_button,
        self.path_up_button,
        self.path_down_button,
        self.path_remove_button,
    ):
      tmp_path_btns.addWidget(tmp_button)
    tmp_path_btns.addStretch(1)
    tmp_path_row.addLayout(tmp_path_btns)
    tmp_layout.addLayout(tmp_path_row, 1)

    tmp_layout.addWidget(QtWidgets.QLabel("Catalog address", tmp_tab))
    tmp_cat_row = QtWidgets.QHBoxLayout()
    tmp_cat_row.setSpacing(6)
    self.catalog_url_edit = _configure_line_edit(QtWidgets.QLineEdit(tmp_tab))
    """Editable URL of the remote catalog JSON."""
    self.catalog_url_edit.editingFinished.connect(self._emit_catalog_url)
    self.reset_catalog_url_button = _make_icon_button(
        tmp_tab,
        _icons.draw_refresh,
        "Reset catalog address",
        palette,
        self._icon_buttons,
    )
    """Icon button resetting catalog URL to default."""
    self.reset_catalog_url_button.clicked.connect(self._reset_catalog_url)
    tmp_cat_row.addWidget(self.catalog_url_edit, 1)
    tmp_cat_row.addWidget(self.reset_catalog_url_button)
    tmp_layout.addLayout(tmp_cat_row)

    self.load_new_checkbox = ToggleSwitch(
        "Load new plugins at start", tmp_tab, palette=palette
    )
    """Modern toggle controlling whether newly installed plugins autoload."""
    self.load_new_checkbox.setToolTip(
        "Automatically enable Load at start when installing new plugins"
    )
    self.load_new_checkbox.setAccessibleName("Load new plugins at start")
    self.load_new_checkbox.toggled.connect(
        lambda checked: self.load_new_at_start_changed.emit(checked)
    )
    tmp_layout.addWidget(self.load_new_checkbox)

    self.network_access_checkbox = ToggleSwitch(
        "Allow online catalog and downloads", tmp_tab, palette=palette
    )
    """Modern toggle controlling online catalog fetches and URL installs."""
    self.network_access_checkbox.setToolTip(
        "Allow fetching the online plugin catalog and installing from URLs"
    )
    self.network_access_checkbox.setAccessibleName(
        "Allow online catalog and downloads"
    )
    self.network_access_checkbox.clicked.connect(
        lambda checked: self.network_access_changed.emit(bool(checked))
    )
    tmp_layout.addWidget(self.network_access_checkbox)

    self.tabs.addTab(tmp_tab, "Settings")

  def dragEnterEvent(self, event: QtGui.QDragEnterEvent) -> None:
    """Accepts drag events anywhere on the dialog with valid plugin sources.

    Args:
      event: Qt drag-enter event.
    """
    if _extract_dropped_paths(event.mimeData()):
      event.acceptProposedAction()
      return
    event.ignore()

  def dropEvent(self, event: QtGui.QDropEvent) -> None:
    """Forwards dropped plugin file/folder paths to files_dropped.

    Args:
      event: Qt drop event.
    """
    tmp_paths = _extract_dropped_paths(event.mimeData())
    if tmp_paths:
      self.files_dropped.emit(tmp_paths)
      event.acceptProposedAction()
      return
    event.ignore()

  def _update_url_install_button(self) -> None:
    """Enables the URL install button only when url_input has text."""
    tmp_has_text = bool(self.url_input.toPlainText().strip())
    self.install_urls_button.setEnabled(tmp_has_text)

  def _emit_install_urls(self) -> None:
    """Splits non-empty lines from url_input and emits them."""
    tmp_lines = [
        tmp_line.strip()
        for tmp_line in self.url_input.toPlainText().splitlines()
        if tmp_line.strip()
    ]
    if tmp_lines:
      self.install_urls_requested.emit(tmp_lines)

  def _emit_catalog_url(self) -> None:
    """Updates catalog URL tooltip and emits catalog_url_changed."""
    tmp_url = self.catalog_url_edit.text()
    self.catalog_url_edit.setToolTip(tmp_url)
    self.catalog_url_changed.emit(tmp_url)

  def set_installed_entries(
      self, entries: Sequence[service.PluginStatusEntry]
  ) -> None:
    """Rebuilds the Installed plugin row cards from entries.

    Args:
      entries: Ordered PluginStatusEntry sequence.
    """
    tmp_selected = set(self.selected_plugin_names())
    tmp_palette = _theme.palette_for(self._scheme)
    self.row_widgets.clear()
    while self._installed_list_layout.count() > 1:
      tmp_item = self._installed_list_layout.takeAt(0)
      tmp_widget = tmp_item.widget()
      if tmp_widget is not None:
        tmp_widget.deleteLater()

    for tmp_entry in entries:
      tmp_row = PluginRowWidget(
          tmp_entry, self._installed_container, palette=tmp_palette
      )
      if (
          tmp_entry.name in tmp_selected
          and tmp_entry.status != "restart_pending"
      ):
        tmp_row.select_checkbox.setChecked(True)
      tmp_row.selection_changed.connect(self._update_batch_buttons)
      tmp_row.autoload_toggled.connect(self.autoload_toggled.emit)
      tmp_row.autoload_toggled.connect(
          lambda _name, _enabled: self._update_batch_buttons()
      )
      tmp_row.info_clicked.connect(self.info_requested.emit)
      self.row_widgets[tmp_entry.name] = tmp_row
      tmp_insert_at = max(0, self._installed_list_layout.count() - 1)
      self._installed_list_layout.insertWidget(tmp_insert_at, tmp_row)

    self._apply_filter(self.filter_edit.text())
    self._update_batch_buttons()

  def selected_plugin_names(self) -> list[str]:
    """Returns names of currently ticked installed plugins.

    Returns:
      List of selected plugin names.
    """
    return [
        tmp_name
        for tmp_name, tmp_row in self.row_widgets.items()
        if tmp_row.select_checkbox.isChecked()
    ]

  def set_selected_plugins(self, names: Sequence[str]) -> None:
    """Checks rows matching names and unchecks others.

    Args:
      names: Plugin names to select.
    """
    tmp_target = set(names)
    for tmp_name, tmp_row in self.row_widgets.items():
      if tmp_row.select_checkbox.isEnabled():
        tmp_row.select_checkbox.setChecked(tmp_name in tmp_target)
    self._update_batch_buttons()

  def _apply_filter(self, text: str) -> None:
    """Shows only installed plugin rows matching text.

    Args:
      text: Case-insensitive filter string.
    """
    tmp_query = text.strip().lower()
    for tmp_name, tmp_row in self.row_widgets.items():
      tmp_row.setVisible(not tmp_query or tmp_query in tmp_name.lower())

  def selected_updatable_plugin_names(self) -> list[str]:
    """Returns selected installed plugin names that have catalog updates.

    Returns:
      List of selected plugin names with a newer catalog version available.
    """
    return [
        tmp_name
        for tmp_name, tmp_row in self.row_widgets.items()
        if tmp_row.select_checkbox.isChecked()
        and bool(tmp_row.entry.update_available_version)
    ]

  def _on_batch_autoload_clicked(self, checked: bool) -> None:
    """Applies checked Load at start state to all selected plugins.

    Args:
      checked: Target autoload boolean emitted by batch_autoload_switch.
    """
    tmp_names = self.selected_plugin_names()
    if not tmp_names:
      return
    self.batch_autoload_switch.set_mixed(False)
    self.batch_autoload_requested.emit(tmp_names, bool(checked))

  def _update_batch_buttons(self) -> None:
    """Updates selection label and batch action control states cleanly."""
    tmp_selected_rows = [
        tmp_row
        for tmp_row in self.row_widgets.values()
        if tmp_row.select_checkbox.isChecked()
    ]
    tmp_count = len(tmp_selected_rows)
    self.selection_label.setText(f"{tmp_count} selected")
    tmp_any = tmp_count > 0
    self.batch_uninstall_button.setEnabled(tmp_any)
    self.batch_autoload_switch.setEnabled(tmp_any)
    self.batch_autoload_chip.setProperty("disabled_state", not tmp_any)
    tmp_style = self.batch_autoload_chip.style()
    if tmp_style is not None:
      tmp_style.unpolish(self.batch_autoload_chip)
      tmp_style.polish(self.batch_autoload_chip)

    self.batch_autoload_switch.blockSignals(True)
    if not tmp_any:
      self.batch_autoload_switch.set_mixed(False)
      self.batch_autoload_switch.setChecked(False)
      tmp_tip = "Select plugins to change Load at start"
    else:
      tmp_states = {
          tmp_row.autoload_checkbox.isChecked()
          for tmp_row in tmp_selected_rows
      }
      if tmp_states == {True}:
        self.batch_autoload_switch.set_mixed(False)
        self.batch_autoload_switch.setChecked(True)
        tmp_tip = "Turn off Load at start for selected plugins"
      elif tmp_states == {False}:
        self.batch_autoload_switch.set_mixed(False)
        self.batch_autoload_switch.setChecked(False)
        tmp_tip = "Turn on Load at start for selected plugins"
      else:
        self.batch_autoload_switch.set_mixed(True)
        self.batch_autoload_switch.setChecked(False)
        tmp_tip = "Mixed Load at start state (click to turn all on)"
    self.batch_autoload_switch.blockSignals(False)
    self.batch_autoload_switch.setToolTip(tmp_tip)
    self.batch_autoload_chip.setToolTip(tmp_tip)

    self.batch_update_button.setEnabled(
        bool(self.selected_updatable_plugin_names())
    )

  def set_catalog_entries(
      self,
      entries: Sequence[catalog.CatalogEntry],
      installed_entries: Sequence[service.PluginStatusEntry] = (),
      is_offline: bool = False,
      running_version: str = "",
  ) -> None:
    """Populates the Catalog tab rows, offline banner, and update buttons.

    Args:
      entries: Curated CatalogEntry sequence.
      installed_entries: Active installed rows for status/update badges.
      is_offline: True when showing the shipped offline catalog copy.
      running_version: Running PyMOL+ version for tested_with warnings.
    """
    tmp_selected = set(self.selected_catalog_names())
    tmp_palette = _theme.palette_for(self._scheme)
    tmp_installed_map = {
        (tmp_row.catalog_name or tmp_row.name): tmp_row
        for tmp_row in installed_entries
        if tmp_row.status != "restart_pending"
    }
    self.catalog_row_widgets.clear()
    while self._catalog_list_layout.count() > 1:
      tmp_item = self._catalog_list_layout.takeAt(0)
      tmp_widget = tmp_item.widget()
      if tmp_widget is not None:
        tmp_widget.deleteLater()

    tmp_has_updates = False
    for tmp_entry in entries:
      tmp_inst = tmp_installed_map.get(tmp_entry.name)
      tmp_inst_ver = tmp_inst.version if tmp_inst is not None else None
      tmp_update_avail = False
      if tmp_inst is not None:
        tmp_update_avail = bool(
            tmp_inst.update_available_version
            or catalog.is_update_available(
                tmp_inst.version, tmp_entry.version
            )
        )
      if tmp_update_avail:
        tmp_has_updates = True
      tmp_older = (
          catalog.is_older_tested_version(
              tmp_entry.tested_with, running_version
          )
          if running_version
          else False
      )
      tmp_row = CatalogRowWidget(
          tmp_entry,
          installed_version=tmp_inst_ver,
          update_available=tmp_update_avail,
          older_tested=tmp_older,
          parent=self._catalog_container,
          palette=tmp_palette,
      )
      if tmp_entry.name in tmp_selected:
        tmp_row.select_checkbox.setChecked(True)
      tmp_row.selection_changed.connect(self._update_catalog_buttons)
      self.catalog_row_widgets[tmp_entry.name] = tmp_row
      tmp_insert_at = max(0, self._catalog_list_layout.count() - 1)
      self._catalog_list_layout.insertWidget(tmp_insert_at, tmp_row)

    if is_offline:
      self.catalog_offline_label.setText(
          "Showing offline catalog copy (may be out of date)."
      )
      self.catalog_offline_label.show()
    else:
      self.catalog_offline_label.clear()
      self.catalog_offline_label.hide()

    self._catalog_has_updates = tmp_has_updates
    self.catalog_list_frame.setVisible(bool(entries))
    self.catalog_scroll.setVisible(bool(entries))
    self.catalog_placeholder.setVisible(not bool(entries))
    self.catalog_update_all_button.setEnabled(
        tmp_has_updates and self.catalog_progress_frame.isHidden()
    )
    self._apply_catalog_filter(self.catalog_search_edit.text())
    self._update_catalog_buttons()

  def _hide_catalog_progress(self) -> None:
    """Hides the catalog refresh status banner and resets its range."""
    self.catalog_progress_frame.hide()
    self.catalog_progress_bar.setRange(0, 0)

  def set_catalog_refreshing(
      self,
      refreshing: bool,
      message: str = "Refreshing catalog",
      linger_ms: int = 0,
  ) -> None:
    """Shows, lingers at 100%, or hides the Catalog refresh progress bar.

    Args:
      refreshing: True while catalog refresh work is in flight.
      message: Status label displayed beside the progress bar.
      linger_ms: Optional milliseconds to keep a completed bar visible.
    """
    self._catalog_progress_hide_timer.stop()
    if refreshing:
      self.catalog_progress_bar.setRange(0, 0)
      self.catalog_progress_label.setText(message)
      self.catalog_progress_frame.show()
      self.catalog_refresh_button.setEnabled(False)
      self.catalog_update_all_button.setEnabled(False)
      return

    self.catalog_refresh_button.setEnabled(True)
    self.catalog_update_all_button.setEnabled(self._catalog_has_updates)
    if linger_ms > 0:
      tmp_done_message = (
          "Catalog refreshed" if message == "Refreshing catalog" else message
      )
      self.catalog_progress_bar.setRange(0, 100)
      self.catalog_progress_bar.setValue(100)
      self.catalog_progress_label.setText(tmp_done_message)
      self.catalog_progress_frame.show()
      self._catalog_progress_hide_timer.start(linger_ms)
      return

    self._hide_catalog_progress()

  def selected_catalog_names(self) -> list[str]:
    """Returns names of currently ticked curated catalog entries.

    Returns:
      List of selected catalog entry names.
    """
    return [
        tmp_name
        for tmp_name, tmp_row in self.catalog_row_widgets.items()
        if tmp_row.select_checkbox.isChecked()
    ]

  def set_selected_catalog(self, names: Sequence[str]) -> None:
    """Checks catalog rows matching names and unchecks others.

    Args:
      names: Catalog entry names to select.
    """
    tmp_target = set(names)
    for tmp_name, tmp_row in self.catalog_row_widgets.items():
      tmp_row.select_checkbox.setChecked(tmp_name in tmp_target)
    self._update_catalog_buttons()

  def _apply_catalog_filter(self, text: str) -> None:
    """Filters visible Catalog rows by name, title, or description.

    Args:
      text: Case-insensitive search query string.
    """
    tmp_query = text.strip().lower()
    for tmp_row in self.catalog_row_widgets.values():
      tmp_haystack = (
          f"{tmp_row.entry.name} {tmp_row.entry.title} "
          f"{tmp_row.entry.description}"
      ).lower()
      tmp_row.setVisible(not tmp_query or tmp_query in tmp_haystack)

  def _update_catalog_buttons(self) -> None:
    """Enables Catalog Install selected only when rows are checked."""
    self.catalog_install_button.setEnabled(bool(self.selected_catalog_names()))

  def set_settings(
      self,
      install_dir: str,
      startup_paths: Sequence[str],
      catalog_url: str,
      load_new_at_start: bool,
      network_access_allowed: bool | None = None,
      has_custom_install_dir: bool = False,
  ) -> None:
    """Populates Settings tab controls from persistent configuration.

    Args:
      install_dir: Current plugin installation folder path.
      startup_paths: User startup search paths.
      catalog_url: Active catalog JSON URL.
      load_new_at_start: Default autoload flag for newly installed plugins.
      network_access_allowed: Saved network permission, or None if unasked.
      has_custom_install_dir: True when a custom install folder is stored.
    """
    self._default_location_path = install_dir
    self.location_edit.setText(install_dir)
    self.location_edit.setToolTip(install_dir)
    self.location_edit.setCursorPosition(0)
    self.reset_location_button.setEnabled(bool(has_custom_install_dir))
    self.startup_paths_list.clear()
    for tmp_path in startup_paths:
      tmp_item = QtWidgets.QListWidgetItem(tmp_path)
      tmp_item.setToolTip(tmp_path)
      self.startup_paths_list.addItem(tmp_item)
    self._refresh_startup_path_icons(_theme.palette_for(self._scheme))
    self._update_startup_path_buttons()
    self.catalog_url_edit.setText(catalog_url)
    self.catalog_url_edit.setToolTip(catalog_url)
    self.catalog_url_edit.setCursorPosition(0)
    self.load_new_checkbox.blockSignals(True)
    self.load_new_checkbox.setChecked(load_new_at_start)
    self.load_new_checkbox.blockSignals(False)
    self.network_access_checkbox.blockSignals(True)
    self.network_access_checkbox.setChecked(network_access_allowed is True)
    self.network_access_checkbox.blockSignals(False)

  def _emit_startup_paths(self) -> None:
    """Emits the current startup_paths_list items."""
    tmp_paths = [
        self.startup_paths_list.item(tmp_index).text()
        for tmp_index in range(self.startup_paths_list.count())
    ]
    self.startup_paths_changed.emit(tmp_paths)

  def _update_startup_path_buttons(self) -> None:
    """Updates Up, Down, and Remove buttons for the selected startup path."""
    tmp_row = self.startup_paths_list.currentRow()
    tmp_count = self.startup_paths_list.count()
    self.path_up_button.setEnabled(tmp_row > 0)
    self.path_down_button.setEnabled(0 <= tmp_row < tmp_count - 1)
    self.path_remove_button.setEnabled(0 <= tmp_row < tmp_count)

  def _refresh_startup_path_icons(
      self, palette: _theme.ThemePalette
  ) -> None:
    """Repaints folder icons on startup path entries using palette.

    Args:
      palette: Active dark or light ThemePalette.
    """
    tmp_folder_icon = _icons.make_icon(
        _icons.draw_folder, 14, palette.text_secondary
    )
    for tmp_index in range(self.startup_paths_list.count()):
      self.startup_paths_list.item(tmp_index).setIcon(tmp_folder_icon)

  def _add_startup_path(self) -> None:
    """Prompts for an additional startup plugin directory and adds it."""
    tmp_chosen = QtWidgets.QFileDialog.getExistingDirectory(
        self, "Add plugin folder", self.location_edit.text()
    )
    if tmp_chosen:
      tmp_palette = _theme.palette_for(self._scheme)
      tmp_item = QtWidgets.QListWidgetItem(tmp_chosen)
      tmp_item.setToolTip(tmp_chosen)
      tmp_item.setIcon(
          _icons.make_icon(_icons.draw_folder, 14, tmp_palette.text_secondary)
      )
      self.startup_paths_list.addItem(tmp_item)
      self._update_startup_path_buttons()
      self._emit_startup_paths()

  def _move_startup_path(self, delta: int) -> None:
    """Moves the selected startup folder up or down by delta.

    Args:
      delta: -1 to move up, 1 to move down.
    """
    tmp_row = self.startup_paths_list.currentRow()
    tmp_next = tmp_row + delta
    if tmp_row < 0 or not (0 <= tmp_next < self.startup_paths_list.count()):
      return
    tmp_item = self.startup_paths_list.takeItem(tmp_row)
    self.startup_paths_list.insertItem(tmp_next, tmp_item)
    self.startup_paths_list.setCurrentRow(tmp_next)
    self._update_startup_path_buttons()
    self._emit_startup_paths()

  def set_remove_folder_confirm(
      self, callback: Callable[[QtWidgets.QWidget, str], bool]
  ) -> None:
    """Overrides the confirmation callback used before folder removal.

    Args:
      callback: Callable taking (parent, folder_path) and returning bool.
    """
    self._remove_folder_confirm = callback

  def _default_remove_folder_confirm(
      self, parent: QtWidgets.QWidget, folder_path: str
  ) -> bool:
    """Asks the user before removing a startup plugin folder.

    Args:
      parent: Parent dialog widget.
      folder_path: Startup directory path selected for removal.

    Returns:
      True when the user confirms removal.
    """
    tmp_dialog = ConfirmRemoveDialog(
        [folder_path],
        parent=parent,
        scheme=self._scheme,
        title="Remove Plugin Folder",
        heading="Remove plugin folder?",
        message=(
            "Do you really want to remove this folder from the startup "
            "search path? Files on disk will not be deleted."
        ),
        confirm_label="Remove",
    )
    return tmp_dialog.exec() == QtWidgets.QDialog.DialogCode.Accepted

  def _remove_startup_path(self) -> None:
    """Confirms and removes the selected startup folder from the list."""
    tmp_row = self.startup_paths_list.currentRow()
    if tmp_row < 0:
      return
    tmp_item = self.startup_paths_list.item(tmp_row)
    if tmp_item is None:
      return
    if not self._remove_folder_confirm(self, tmp_item.text()):
      return
    self.startup_paths_list.takeItem(tmp_row)
    self._update_startup_path_buttons()
    self._emit_startup_paths()

  def _reset_catalog_url(self) -> None:
    """Resets the catalog URL field to registry.DEFAULT_CATALOG_URL."""
    self.catalog_url_edit.setText(registry.DEFAULT_CATALOG_URL)
    self.catalog_url_edit.setToolTip(registry.DEFAULT_CATALOG_URL)
    self.catalog_url_edit.setCursorPosition(0)
    self.catalog_url_changed.emit(registry.DEFAULT_CATALOG_URL)

  def show_notice(self, message: str) -> None:
    """Displays message in the top inline notice banner.

    Args:
      message: Warning or status summary text.
    """
    self.notice_label.setText(message)
    self.notice_label.setToolTip(message)
    self.notice_banner.show()

  def clear_notice(self) -> None:
    """Hides the inline notice banner."""
    self.notice_label.clear()
    self.notice_label.setToolTip("")
    self.notice_banner.hide()

  def apply_theme(self, scheme: str) -> None:
    """Applies the dark or light PyMOL+ stylesheet and refreshes controls.

    Args:
      scheme: _theme.DARK or _theme.LIGHT.
    """
    self._scheme = scheme
    tmp_palette = _theme.palette_for(scheme)
    self.setStyleSheet(_theme.build_plugin_manager_stylesheet(tmp_palette))
    self._tooltip_popup.apply_palette(tmp_palette)
    _refresh_icon_buttons(self._icon_buttons, tmp_palette)
    for tmp_scrollbar in self._scrollbars:
      tmp_scrollbar.apply_palette(tmp_palette)
    self.batch_autoload_switch.apply_palette(tmp_palette)
    self.load_new_checkbox.apply_palette(tmp_palette)
    self.network_access_checkbox.apply_palette(tmp_palette)
    for tmp_scrollbar in self._scrollbars:
      tmp_scrollbar.apply_palette(tmp_palette)
    self._startup_path_delegate.apply_palette(tmp_palette)
    self.startup_paths_list.viewport().update()
    self._refresh_startup_path_icons(tmp_palette)
    for tmp_row in self.row_widgets.values():
      tmp_row.apply_palette(tmp_palette)
    for tmp_cat_row in self.catalog_row_widgets.values():
      tmp_cat_row.apply_palette(tmp_palette)


class BatchConfirmDialog(QtWidgets.QDialog):
  """Single-sheet batch confirmation, progress, and result summary dialog."""

  change_location_requested = QtCore.Signal()
  """Emitted when the user clicks the Change location folder button."""

  install_confirmed = QtCore.Signal()
  """Emitted when the user confirms installing the batch."""

  cancel_requested = QtCore.Signal()
  """Emitted when the user cancels during an active batch install."""

  def __init__(
      self,
      plan: service.InstallPlan,
      parent: QtWidgets.QWidget | None = None,
      scheme: str | None = None,
  ) -> None:
    """Builds the confirmation and progress dialog for plan.

    Args:
      plan: Prepared InstallPlan from PluginService.plan_install.
      parent: Optional parent widget.
      scheme: Optional initial theme scheme override.
    """
    super().__init__(parent)
    self.setObjectName("pymol3_plugin_batch_dialog")
    self.setWindowTitle("Confirm Plugin Installation")
    self.setMinimumSize(560, 440)
    self.resize(660, 520)

    self._scheme = (
        _theme.detect_color_scheme() if scheme is None else scheme
    )
    """Active theme scheme."""
    self._icon_buttons: list[
        tuple[_IconToolButton, _icons.IconDrawer, str]
    ] = []
    """Registered icon buttons inside this dialog."""
    self._scrollbars: list[_ModernScrollBar] = []
    """Registered modern pill scrollbars inside this dialog."""
    self._stack = QtWidgets.QStackedWidget(self)
    """Page switcher between confirmation sheet and progress/summary."""

    tmp_palette = _theme.palette_for(self._scheme)
    self._tooltip_popup = _ModernToolTip(self, palette=tmp_palette)
    """Translucent rounded floating tooltip popup for BatchConfirmDialog."""
    self._tooltip_filter = _ModernToolTipFilter(self._tooltip_popup, self)
    """Event filter routing child tooltips to _tooltip_popup."""

    tmp_root = QtWidgets.QVBoxLayout(self)
    tmp_root.setContentsMargins(14, 14, 14, 14)
    tmp_root.addWidget(self._stack)

    self._build_confirm_page(tmp_palette)
    self._build_progress_page()
    self._tooltip_filter.install_on(self)
    self.set_plan(plan)
    self.apply_theme(self._scheme)

  def _build_confirm_page(self, palette: _theme.ThemePalette) -> None:
    """Constructs the batch confirmation page.

    Args:
      palette: Active ThemePalette.
    """
    tmp_page = QtWidgets.QWidget(self._stack)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_page)
    tmp_layout.setSpacing(10)

    self._items_scroll = QtWidgets.QScrollArea(tmp_page)
    """Scroll area listing every plugin in the batch."""
    self._items_scroll.setWidgetResizable(True)
    _install_modern_scrollbars(
        self._items_scroll, palette, self._scrollbars
    )
    self._items_scroll.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self._items_scroll.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self._items_container = QtWidgets.QWidget(self._items_scroll)
    """Container inside _items_scroll."""
    self._items_layout = QtWidgets.QVBoxLayout(self._items_container)
    """Layout holding per-item confirmation cards."""
    self._items_layout.setContentsMargins(0, 0, 4, 0)
    self._items_layout.setSpacing(6)
    self._items_scroll.setWidget(self._items_container)
    tmp_layout.addWidget(self._items_scroll, 1)

    tmp_layout.addWidget(QtWidgets.QLabel("Install location", tmp_page))
    tmp_loc_row, self.location_edit, self.location_button = _make_location_row(
        tmp_page, palette, self._icon_buttons
    )
    """Read-only install path field and Change location folder icon button."""
    self.location_button.clicked.connect(
        lambda _checked=False: self.change_location_requested.emit()
    )
    tmp_layout.addLayout(tmp_loc_row)

    self.shared_note_label = QtWidgets.QLabel("", tmp_page)
    """Warning displayed when installing into a shared PyMOL folder."""
    self.shared_note_label.setObjectName("batch_notice_label")
    self.shared_note_label.setWordWrap(True)
    self.shared_note_label.hide()
    tmp_layout.addWidget(self.shared_note_label)

    tmp_btns = QtWidgets.QHBoxLayout()
    tmp_btns.setSpacing(8)
    tmp_btns.addStretch(1)
    self.cancel_confirm_button = QtWidgets.QPushButton("Cancel", tmp_page)
    """Cancels the batch before copying begins."""
    self.cancel_confirm_button.setCursor(
        QtCore.Qt.CursorShape.PointingHandCursor
    )
    self.cancel_confirm_button.clicked.connect(self.reject)
    self.install_button = QtWidgets.QPushButton("Install", tmp_page)
    """Primary button starting batch installation."""
    self.install_button.setProperty("variant", "primary")
    self.install_button.setToolTip("Install")
    self.install_button.setAccessibleName("Install")
    self.install_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    self.install_button.setDefault(True)
    self.install_button.clicked.connect(self._on_install_clicked)
    tmp_btns.addWidget(self.cancel_confirm_button)
    tmp_btns.addWidget(self.install_button)
    tmp_layout.addLayout(tmp_btns)
    self._stack.addWidget(tmp_page)

  def _build_progress_page(self) -> None:
    """Constructs the live progress and final summary page."""
    tmp_page = QtWidgets.QWidget(self._stack)
    tmp_layout = QtWidgets.QVBoxLayout(tmp_page)
    tmp_layout.setSpacing(10)

    self.progress_bar = QtWidgets.QProgressBar(tmp_page)
    """Overall batch progress bar."""
    tmp_layout.addWidget(self.progress_bar)

    self.progress_list = QtWidgets.QListWidget(tmp_page)
    """Per-plugin progress and outcome log."""
    self.progress_list.setWordWrap(True)
    _install_modern_scrollbars(
        self.progress_list, _theme.palette_for(self._scheme), self._scrollbars
    )
    self.progress_list.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    self.progress_list.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_layout.addWidget(self.progress_list, 1)

    self.summary_label = QtWidgets.QLabel("", tmp_page)
    """Final batch result summary."""
    self.summary_label.setWordWrap(True)
    self.summary_label.setTextInteractionFlags(
        QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
    )
    tmp_layout.addWidget(self.summary_label)

    tmp_btns = QtWidgets.QHBoxLayout()
    tmp_btns.addStretch(1)
    self.progress_cancel_button = QtWidgets.QPushButton("Cancel", tmp_page)
    """Requests cancellation between plugins, or closes once complete."""
    self.progress_cancel_button.clicked.connect(self._on_progress_button)
    tmp_btns.addWidget(self.progress_cancel_button)
    tmp_layout.addLayout(tmp_btns)
    self._progress_done = False
    """Tracks whether the progress page has completed."""
    self._stack.addWidget(tmp_page)

  def _on_install_clicked(self) -> None:
    """Emits confirmation or accepts dialog when no external handler runs."""
    tmp_signal = QtCore.QMetaMethod.fromSignal(self.install_confirmed)
    tmp_connected = self.isSignalConnected(tmp_signal)
    self.install_confirmed.emit()
    if not tmp_connected:
      self.accept()

  def _on_progress_button(self) -> None:
    """Requests cancellation while running, or closes after completion."""
    if self._progress_done:
      self.accept()
      return
    self.progress_cancel_button.setEnabled(False)
    self.cancel_requested.emit()

  def set_plan(self, plan: service.InstallPlan) -> None:
    """Populates confirmation rows, location field, and shared notice.

    Args:
      plan: Current InstallPlan.
    """
    while self._items_layout.count():
      tmp_item = self._items_layout.takeAt(0)
      tmp_widget = tmp_item.widget()
      if tmp_widget is not None:
        tmp_widget.deleteLater()

    tmp_valid_count = 0
    for tmp_planned in plan.items:
      tmp_card = QtWidgets.QFrame(self._items_container)
      tmp_card.setObjectName("batch_item_card")
      tmp_card_layout = QtWidgets.QVBoxLayout(tmp_card)
      tmp_card_layout.setContentsMargins(10, 8, 10, 8)
      tmp_card_layout.setSpacing(3)

      tmp_title = tmp_planned.name or pathlib.Path(tmp_planned.source).name
      tmp_ver = f" v{tmp_planned.version}" if tmp_planned.version else ""
      tmp_header = QtWidgets.QLabel(f"{tmp_title}{tmp_ver}", tmp_card)
      tmp_font = tmp_header.font()
      tmp_font.setBold(True)
      tmp_header.setFont(tmp_font)
      tmp_header.setWordWrap(True)
      tmp_card_layout.addWidget(tmp_header)

      tmp_source_label = QtWidgets.QLabel(
          f"Source: {tmp_planned.source}", tmp_card
      )
      tmp_source_label.setProperty("role", "muted")
      tmp_source_label.setWordWrap(True)
      tmp_source_label.setTextInteractionFlags(
          QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
      )
      tmp_card_layout.addWidget(tmp_source_label)

      if tmp_planned.requirements:
        tmp_reqs = QtWidgets.QLabel(
            "Python packages: " + ", ".join(tmp_planned.requirements),
            tmp_card,
        )
        tmp_reqs.setWordWrap(True)
        tmp_card_layout.addWidget(tmp_reqs)

      if tmp_planned.error:
        tmp_error_label = QtWidgets.QLabel(
            f"Error: {tmp_planned.error}", tmp_card
        )
        tmp_error_label.setObjectName("batch_notice_label")
        tmp_error_label.setWordWrap(True)
        tmp_error_label.setTextInteractionFlags(
            QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
        )
        tmp_card_layout.addWidget(tmp_error_label)
      else:
        tmp_valid_count += 1
        if tmp_planned.warnings:
          tmp_warn = QtWidgets.QLabel(
              "Warnings: " + "; ".join(tmp_planned.warnings), tmp_card
          )
          tmp_warn.setProperty("role", "muted")
          tmp_warn.setWordWrap(True)
          tmp_card_layout.addWidget(tmp_warn)

      self._items_layout.addWidget(tmp_card)

    self._items_layout.addStretch(1)
    tmp_loc_text = str(plan.install_dir)
    self.location_edit.setText(tmp_loc_text)
    self.location_edit.setToolTip(tmp_loc_text)
    self.location_edit.setCursorPosition(0)
    if plan.shared_folder_note:
      self.shared_note_label.setText(plan.shared_folder_note)
      self.shared_note_label.show()
    else:
      self.shared_note_label.hide()
    self.install_button.setEnabled(tmp_valid_count > 0)

  def switch_to_progress(self, total: int) -> None:
    """Switches the dialog to live batch progress tracking.

    Args:
      total: Number of items in the batch.
    """
    self._progress_done = False
    self.progress_bar.setRange(0, max(1, total))
    self.progress_bar.setValue(0)
    self.progress_list.clear()
    self.summary_label.setText("Installing plugins…")
    self.progress_cancel_button.setText("Cancel")
    self.progress_cancel_button.setEnabled(True)
    self.setWindowTitle("Installing Plugins")
    self._stack.setCurrentIndex(1)

  def append_progress(self, item_result: service.InstallItemResult) -> None:
    """Records one completed plugin item in the progress list.

    Args:
      item_result: Result for one plugin.
    """
    tmp_prefix = "OK" if item_result.ok else "Failed"
    tmp_line = f"[{tmp_prefix}] {item_result.name}: {item_result.message}"
    tmp_entry = QtWidgets.QListWidgetItem(tmp_line)
    tmp_entry.setToolTip(tmp_line)
    self.progress_list.addItem(tmp_entry)
    self.progress_bar.setValue(self.progress_bar.value() + 1)

  def finish_progress(self, result: service.BatchInstallResult) -> None:
    """Displays the final install summary and turns Cancel into Close.

    Args:
      result: Aggregate BatchInstallResult.
    """
    self._progress_done = True
    tmp_ok = sum(1 for tmp_item in result.results if tmp_item.ok)
    tmp_fail = sum(1 for tmp_item in result.results if not tmp_item.ok)
    tmp_summary = f"{tmp_ok} installed, {tmp_fail} failed"
    if result.cancelled:
      tmp_summary += " (cancelled)"
    self.summary_label.setText(tmp_summary)
    self.progress_cancel_button.setText("Close")
    self.progress_cancel_button.setEnabled(True)

  def apply_theme(self, scheme: str) -> None:
    """Applies the dark or light PyMOL+ stylesheet and refreshes folder icon.

    Args:
      scheme: _theme.DARK or _theme.LIGHT.
    """
    self._scheme = scheme
    tmp_palette = _theme.palette_for(scheme)
    self.setStyleSheet(_theme.build_plugin_manager_stylesheet(tmp_palette))
    self._tooltip_popup.apply_palette(tmp_palette)
    _refresh_icon_buttons(self._icon_buttons, tmp_palette)
    for tmp_scrollbar in self._scrollbars:
      tmp_scrollbar.apply_palette(tmp_palette)


class PluginInfoDialog(QtWidgets.QDialog):
  """Metadata, registered commands, and docstring viewer for one plugin."""

  def __init__(
      self,
      plugin_info: object,
      parent: QtWidgets.QWidget | None = None,
      scheme: str | None = None,
  ) -> None:
    """Populates the metadata table and docstring browser for plugin_info.

    Args:
      plugin_info: pymol.plugins.PluginInfo instance.
      parent: Optional parent widget.
      scheme: Optional theme scheme override.
    """
    super().__init__(parent)
    self.setObjectName("pymol3_plugin_info_dialog")
    self.setWindowTitle(f"Plugin Info: {plugin_info.name}")
    self.setMinimumSize(540, 400)
    self.resize(640, 480)

    tmp_layout = QtWidgets.QVBoxLayout(self)
    tmp_layout.setContentsMargins(14, 14, 14, 14)
    tmp_layout.setSpacing(10)

    tmp_rows: list[tuple[str, str]] = [("Name", str(plugin_info.name))]
    if not getattr(plugin_info, "is_temporary", False):
      tmp_rows.append(("Python Module Name", str(plugin_info.mod_name)))
      tmp_rows.append(("Filename", str(plugin_info.filename)))
    for tmp_key, tmp_value in plugin_info.get_metadata().items():
      tmp_rows.append((str(tmp_key), str(tmp_value)))
    if getattr(plugin_info, "loaded", False) and getattr(
        plugin_info, "commands", None
    ):
      tmp_rows.append(("Commands", ", ".join(plugin_info.commands)))

    tmp_meta_scroll = QtWidgets.QScrollArea(self)
    tmp_meta_scroll.setWidgetResizable(True)
    tmp_meta_scroll.setMaximumHeight(210)
    tmp_meta_scroll.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_meta_scroll.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )

    self.meta_card = QtWidgets.QFrame(tmp_meta_scroll)
    """Styled metadata card displaying non-truncated plugin properties."""
    self.meta_card.setObjectName("plugin_info_meta_card")
    tmp_card_layout = QtWidgets.QVBoxLayout(self.meta_card)
    tmp_card_layout.setContentsMargins(14, 10, 14, 10)
    tmp_card_layout.setSpacing(6)

    for tmp_index, (tmp_label, tmp_value) in enumerate(tmp_rows):
      if tmp_index > 0:
        tmp_divider = QtWidgets.QFrame(self.meta_card)
        tmp_divider.setObjectName("plugin_info_divider")
        tmp_divider.setFixedHeight(1)
        tmp_card_layout.addWidget(tmp_divider)

      tmp_row_widget = QtWidgets.QWidget(self.meta_card)
      tmp_row_layout = QtWidgets.QHBoxLayout(tmp_row_widget)
      tmp_row_layout.setContentsMargins(0, 2, 0, 2)
      tmp_row_layout.setSpacing(12)

      tmp_key_label = QtWidgets.QLabel(tmp_label, tmp_row_widget)
      tmp_key_label.setProperty("role", "meta_key")
      tmp_key_label.setFixedWidth(148)
      tmp_key_label.setAlignment(
          QtCore.Qt.AlignmentFlag.AlignLeft | QtCore.Qt.AlignmentFlag.AlignTop
      )

      tmp_value_label = QtWidgets.QLabel(tmp_value, tmp_row_widget)
      tmp_value_label.setProperty("role", "meta_value")
      tmp_value_label.setWordWrap(True)
      tmp_value_label.setTextInteractionFlags(
          QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
      )
      tmp_value_label.setToolTip(tmp_value)

      tmp_row_layout.addWidget(
          tmp_key_label, 0, QtCore.Qt.AlignmentFlag.AlignTop
      )
      tmp_row_layout.addWidget(tmp_value_label, 1)
      tmp_card_layout.addWidget(tmp_row_widget)

    tmp_meta_scroll.setWidget(self.meta_card)
    tmp_layout.addWidget(tmp_meta_scroll)

    tmp_doc = plugin_info.get_docstring() or "No documentation available."
    tmp_browser = QtWidgets.QTextBrowser(self)
    tmp_browser.setPlainText(tmp_doc)
    tmp_browser.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_browser.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_layout.addWidget(tmp_browser, 1)

    tmp_close = QtWidgets.QPushButton("Close", self)
    tmp_close.clicked.connect(self.accept)
    tmp_layout.addWidget(
        tmp_close, 0, QtCore.Qt.AlignmentFlag.AlignRight
    )

    tmp_scheme = _theme.detect_color_scheme() if scheme is None else scheme
    tmp_palette = _theme.palette_for(tmp_scheme)
    self._scrollbars: list[_ModernScrollBar] = []
    """Registered modern pill scrollbars inside PluginInfoDialog."""
    _install_modern_scrollbars(tmp_meta_scroll, tmp_palette, self._scrollbars)
    _install_modern_scrollbars(tmp_browser, tmp_palette, self._scrollbars)
    self._tooltip_popup = _ModernToolTip(self, palette=tmp_palette)
    """Translucent rounded floating tooltip popup for PluginInfoDialog."""
    self._tooltip_filter = _ModernToolTipFilter(self._tooltip_popup, self)
    """Event filter routing child tooltips to _tooltip_popup."""
    self._tooltip_filter.install_on(self)
    self.setStyleSheet(
        _theme.build_plugin_manager_stylesheet(tmp_palette)
    )


class ConfirmRemoveDialog(QtWidgets.QDialog):
  """Confirmation dialog asking before removing plugins or folders."""

  def __init__(
      self,
      items: Sequence[str],
      parent: QtWidgets.QWidget | None = None,
      scheme: str | None = None,
      title: str | None = None,
      heading: str | None = None,
      message: str | None = None,
      confirm_label: str = "Remove",
  ) -> None:
    """Builds the styled removal confirmation dialog for items.

    Args:
      items: Names or paths queued for removal.
      parent: Optional parent widget.
      scheme: Optional dark or light scheme override.
      title: Optional window title override.
      heading: Optional bold heading override.
      message: Optional body prompt override.
      confirm_label: Label shown on the danger confirm button.
    """
    super().__init__(parent)
    self.setObjectName("pymol3_plugin_remove_dialog")
    tmp_count = len(items)
    tmp_default_title = "Remove Plugin" if tmp_count == 1 else "Remove Plugins"
    tmp_default_heading = (
        "Remove plugin?" if tmp_count == 1 else f"Remove {tmp_count} plugins?"
    )
    tmp_default_message = (
        "Do you really want to remove this plugin? "
        "Its files will be deleted from disk."
        if tmp_count == 1
        else f"Do you really want to remove these {tmp_count} plugins? "
        "Their files will be deleted from disk."
    )
    self.setWindowTitle(tmp_default_title if title is None else title)
    self.setMinimumWidth(420)
    self.resize(460, 260)

    self._scheme = _theme.detect_color_scheme() if scheme is None else scheme
    """Active theme scheme for icon and stylesheet updates."""
    self._tooltip_popup = _ModernToolTip(
        self, palette=_theme.palette_for(self._scheme)
    )
    """Translucent rounded floating tooltip popup for ConfirmRemoveDialog."""
    self._tooltip_filter = _ModernToolTipFilter(self._tooltip_popup, self)
    """Event filter routing child tooltips to _tooltip_popup."""

    tmp_layout = QtWidgets.QVBoxLayout(self)
    tmp_layout.setContentsMargins(16, 16, 16, 16)
    tmp_layout.setSpacing(12)

    tmp_header_row = QtWidgets.QHBoxLayout()
    tmp_header_row.setSpacing(10)
    self._icon_label = QtWidgets.QLabel(self)
    """Trash icon badge highlighting destructive removal."""
    self._icon_label.setFixedSize(24, 24)
    self._icon_label.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
    tmp_header_row.addWidget(
        self._icon_label, 0, QtCore.Qt.AlignmentFlag.AlignTop
    )

    tmp_text_col = QtWidgets.QVBoxLayout()
    tmp_text_col.setSpacing(4)
    self.heading_label = QtWidgets.QLabel(
        tmp_default_heading if heading is None else heading, self
    )
    """Bold confirmation heading."""
    self.heading_label.setProperty("role", "remove_heading")
    self.heading_label.setWordWrap(True)
    tmp_text_col.addWidget(self.heading_label)

    self.message_label = QtWidgets.QLabel(
        tmp_default_message if message is None else message, self
    )
    """Explanatory prompt asking whether to proceed."""
    self.message_label.setProperty("role", "muted")
    self.message_label.setWordWrap(True)
    tmp_text_col.addWidget(self.message_label)
    tmp_header_row.addLayout(tmp_text_col, 1)
    tmp_layout.addLayout(tmp_header_row)

    tmp_scroll = QtWidgets.QScrollArea(self)
    tmp_scroll.setWidgetResizable(True)
    tmp_scroll.setMaximumHeight(160)
    self._scrollbars: list[_ModernScrollBar] = []
    """Registered modern pill scrollbars inside ConfirmRemoveDialog."""
    _install_modern_scrollbars(
        tmp_scroll, _theme.palette_for(self._scheme), self._scrollbars
    )
    tmp_scroll.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )
    tmp_scroll.setVerticalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAsNeeded
    )

    self.list_card = QtWidgets.QFrame(tmp_scroll)
    """Card listing all items to be removed without truncation."""
    self.list_card.setObjectName("plugin_remove_list_card")
    tmp_list_layout = QtWidgets.QVBoxLayout(self.list_card)
    tmp_list_layout.setContentsMargins(12, 8, 12, 8)
    tmp_list_layout.setSpacing(4)
    for tmp_entry in items:
      tmp_label = QtWidgets.QLabel(str(tmp_entry), self.list_card)
      tmp_label.setWordWrap(True)
      tmp_label.setTextInteractionFlags(
          QtCore.Qt.TextInteractionFlag.TextSelectableByMouse
      )
      tmp_label.setToolTip(str(tmp_entry))
      tmp_list_layout.addWidget(tmp_label)
    tmp_scroll.setWidget(self.list_card)
    tmp_layout.addWidget(tmp_scroll, 1)

    tmp_button_row = QtWidgets.QHBoxLayout()
    tmp_button_row.setSpacing(8)
    tmp_button_row.addStretch(1)
    self.cancel_button = QtWidgets.QPushButton("Cancel", self)
    """Safe default button cancelling removal."""
    self.cancel_button.setDefault(True)
    self.cancel_button.setAutoDefault(True)
    self.cancel_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    self.cancel_button.clicked.connect(self.reject)
    tmp_button_row.addWidget(self.cancel_button)

    self.confirm_button = QtWidgets.QPushButton(confirm_label, self)
    """Danger confirmation button proceeding with removal."""
    self.confirm_button.setProperty("variant", "danger")
    self.confirm_button.setAutoDefault(False)
    self.confirm_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    self.confirm_button.clicked.connect(self.accept)
    tmp_button_row.addWidget(self.confirm_button)
    tmp_layout.addLayout(tmp_button_row)

    self._tooltip_filter.install_on(self)
    self.apply_theme(self._scheme)

  def apply_theme(self, scheme: str) -> None:
    """Applies the dark or light stylesheet and repaints the warning icon.

    Args:
      scheme: _theme.DARK or _theme.LIGHT.
    """
    self._scheme = scheme
    tmp_palette = _theme.palette_for(scheme)
    self.setStyleSheet(_theme.build_plugin_manager_stylesheet(tmp_palette))
    self._tooltip_popup.apply_palette(tmp_palette)
    for tmp_scrollbar in self._scrollbars:
      tmp_scrollbar.apply_palette(tmp_palette)
    tmp_icon = _icons.make_icon(_icons.draw_trash, 20, tmp_palette.danger)
    self._icon_label.setPixmap(tmp_icon.pixmap(QtCore.QSize(20, 20)))
