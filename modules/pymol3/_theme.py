# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Shared semantic Dark/Light theme tokens and scoped stylesheets for PyMOL+."""

from __future__ import annotations

import dataclasses
import importlib
from collections.abc import Callable

DARK = "dark"
"""Identifier for the dark color scheme."""

LIGHT = "light"
"""Identifier for the light color scheme."""


@dataclasses.dataclass(frozen=True)
class ThemePalette:
  """Semantic color tokens for PyMOL+ Qt panels and menus.

  Attributes:
    surface_panel: Root panel and viewport background.
    surface_header: Custom dock header surface.
    surface_card: Resting item card fill.
    surface_card_hover: Hovered item card fill.
    surface_well: Matte dark well framing 16:9 OpenGL thumbnails.
    surface_placeholder: Background for scenes with missing thumbnails.
    surface_input: Inline text editor background.
    surface_menu: Floating context menu background.
    border_subtle: Hairline card and divider border.
    border_strong: Hovered card and secondary button border.
    border_thumbnail: Subtle 1 px frame around scene thumbnails.
    accent: Primary PyMOL+ brand accent (#9B0034).
    accent_hover: Hovered primary accent.
    accent_pressed: Pressed primary accent.
    accent_text: High-contrast accent text and icon color on card/header.
    accent_subtle: Soft translucent accent tint for active cards and pills.
    accent_border: Accent border on active cards.
    focus_ring: Keyboard selection outline distinct from active scene tint.
    text_primary: Primary titles and scene names.
    text_secondary: Secondary metadata, subtitles, and index captions.
    text_muted: Disabled labels, drag grip, and keyboard hints.
    text_on_accent: Foreground text and icon color on solid accent controls.
    danger: Destructive hover and error notice foreground.
    danger_subtle: Destructive pill hover and notice banner fill.
    danger_border: Error banner border.
    scrollbar_thumb: Resting scrollbar handle fill.
    scrollbar_hover: Hovered scrollbar handle fill.
  """

  surface_panel: str
  surface_header: str
  surface_card: str
  surface_card_hover: str
  surface_well: str
  surface_placeholder: str
  surface_input: str
  surface_menu: str
  border_subtle: str
  border_strong: str
  border_thumbnail: str
  accent: str
  accent_hover: str
  accent_pressed: str
  accent_text: str
  accent_subtle: str
  accent_border: str
  focus_ring: str
  text_primary: str
  text_secondary: str
  text_muted: str
  text_on_accent: str
  danger: str
  danger_subtle: str
  danger_border: str
  scrollbar_thumb: str
  scrollbar_hover: str
  info: str = "#38BDF8"
  """Informational accent token."""
  info_subtle: str = "rgba(56, 189, 248, 0.14)"
  """Subtle background tint for informational controls."""
  info_border: str = "rgba(56, 189, 248, 0.36)"
  """Border token for informational controls."""
  surface_list: str = "#13151B"
  """Recessed rounded background for Installed and Catalog list views."""
  tooltip_bg: str = "rgba(24, 27, 36, 0.84)"
  """Translucent floating tooltip fill."""
  tooltip_border: str = "rgba(255, 255, 255, 0.14)"
  """Crisp 1 px floating tooltip border."""
  scrollbar_pressed: str = "rgba(255, 255, 255, 0.48)"
  """Pressed scrollbar thumb fill."""


DARK_PALETTE = ThemePalette(
    surface_panel="#181A20",
    surface_header="#181A20",
    surface_card="#22252F",
    surface_card_hover="#292D3A",
    surface_well="#121419",
    surface_placeholder="#282C38",
    surface_input="#16181F",
    surface_menu="#222630",
    border_subtle="#2E3342",
    border_strong="#40475C",
    border_thumbnail="rgba(255, 255, 255, 0.12)",
    accent="#9B0034",
    accent_hover="#B8003E",
    accent_pressed="#7D002A",
    accent_text="#FF6B93",
    accent_subtle="rgba(155, 0, 52, 0.22)",
    accent_border="rgba(214, 40, 96, 0.68)",
    focus_ring="#7A7F8E",
    text_primary="#ECEFF6",
    text_secondary="#969FB4",
    text_muted="#666F85",
    text_on_accent="#FFFFFF",
    danger="#F87171",
    danger_subtle="rgba(248, 113, 113, 0.16)",
    danger_border="rgba(248, 113, 113, 0.72)",
    scrollbar_thumb="rgba(255, 255, 255, 0.18)",
    scrollbar_hover="rgba(255, 255, 255, 0.34)",
    info="#60A5FA",
    info_subtle="rgba(96, 165, 250, 0.14)",
    info_border="rgba(96, 165, 250, 0.36)",
    surface_list="#13151B",
    tooltip_bg="rgba(24, 27, 36, 0.84)",
    tooltip_border="rgba(255, 255, 255, 0.14)",
    scrollbar_pressed="rgba(255, 255, 255, 0.48)",
)
"""Dark theme token palette matching PyMOL's OpenGL viewport."""

LIGHT_PALETTE = ThemePalette(
    surface_panel="#F5F6F9",
    surface_header="#F5F6F9",
    surface_card="#FFFFFF",
    surface_card_hover="#F8F9FC",
    surface_well="#161922",
    surface_placeholder="#E9ECF3",
    surface_input="#FFFFFF",
    surface_menu="#FFFFFF",
    border_subtle="#E2E5EE",
    border_strong="#C7CDDC",
    border_thumbnail="rgba(15, 23, 42, 0.14)",
    accent="#9B0034",
    accent_hover="#B5003D",
    accent_pressed="#7D002A",
    accent_text="#9B0034",
    accent_subtle="rgba(155, 0, 52, 0.10)",
    accent_border="rgba(155, 0, 52, 0.48)",
    focus_ring="#848A99",
    text_primary="#171A23",
    text_secondary="#5D657A",
    text_muted="#8B93A7",
    text_on_accent="#FFFFFF",
    danger="#DC2626",
    danger_subtle="rgba(220, 38, 38, 0.10)",
    danger_border="rgba(220, 38, 38, 0.65)",
    scrollbar_thumb="rgba(15, 23, 42, 0.18)",
    scrollbar_hover="rgba(15, 23, 42, 0.34)",
    info="#2563EB",
    info_subtle="rgba(37, 99, 235, 0.10)",
    info_border="rgba(37, 99, 235, 0.28)",
    surface_list="#ECEFF5",
    tooltip_bg="rgba(255, 255, 255, 0.86)",
    tooltip_border="rgba(15, 23, 42, 0.14)",
    scrollbar_pressed="rgba(15, 23, 42, 0.48)",
)
"""Light theme token palette with crisp neutral surfaces."""


def palette_for(scheme: str | None) -> ThemePalette:
  """Returns the ThemePalette matching scheme.

  Args:
    scheme: DARK, LIGHT, or None.

  Returns:
    DARK_PALETTE when scheme is DARK, else LIGHT_PALETTE.
  """
  if scheme == DARK:
    return DARK_PALETTE
  return LIGHT_PALETTE


def parse_color(color_value: str):
  """Parses a hex or rgba(...) token string into a QColor.

  Args:
    color_value: Color token value from ThemePalette.

  Returns:
    Constructed QtGui.QColor.
  """
  tmp_qt = importlib.import_module("pymol.Qt")
  tmp_trimmed = color_value.strip()
  if tmp_trimmed.startswith("rgba(") and tmp_trimmed.endswith(")"):
    tmp_parts = [
        tmp_piece.strip() for tmp_piece in tmp_trimmed[5:-1].split(",")
    ]
    if len(tmp_parts) == 4:
      tmp_red = int(tmp_parts[0])
      tmp_green = int(tmp_parts[1])
      tmp_blue = int(tmp_parts[2])
      tmp_alpha_raw = float(tmp_parts[3])
      tmp_alpha = (
          round(tmp_alpha_raw * 255)
          if tmp_alpha_raw <= 1.0
          else round(tmp_alpha_raw)
      )
      return tmp_qt.QtGui.QColor(tmp_red, tmp_green, tmp_blue, tmp_alpha)
  return tmp_qt.QtGui.QColor(tmp_trimmed)


def _resolve_application_and_hints(
    qt_module: object,
    application: object | None,
) -> tuple[object | None, object | None]:
  """Resolves the active Qt application object and its styleHints().

  Args:
    qt_module: Imported pymol.Qt binding module.
    application: Explicit Qt application object, or None for active instance.

  Returns:
    Tuple (application, style_hints) where either entry may be None.
  """
  tmp_application = application
  if tmp_application is None:
    tmp_application = qt_module.QtWidgets.QApplication.instance()
  if tmp_application is None:
    tmp_application = qt_module.QtGui.QGuiApplication.instance()
  if tmp_application is None:
    return None, None
  tmp_hints_getter = getattr(tmp_application, "styleHints", None)
  if tmp_hints_getter is None:
    return tmp_application, None
  return tmp_application, tmp_hints_getter()


def detect_color_scheme(application: object | None = None) -> str:
  """Detects the operating system color scheme via QStyleHints.

  Falls back to LIGHT when Qt exposes no ColorScheme enum or reports
  Unknown, matching the Objects panel behavior.

  Args:
    application: Optional Qt application object; defaults to active instance.

  Returns:
    DARK or LIGHT.
  """
  tmp_qt = importlib.import_module("pymol.Qt")
  _tmp_application, tmp_hints = _resolve_application_and_hints(
      tmp_qt, application
  )
  if tmp_hints is None:
    return LIGHT
  tmp_scheme_getter = getattr(tmp_hints, "colorScheme", None)
  if tmp_scheme_getter is None:
    return LIGHT
  tmp_scheme = tmp_scheme_getter()
  tmp_enum = getattr(tmp_qt.QtCore.Qt, "ColorScheme", None)
  tmp_dark_member = getattr(tmp_enum, "Dark", 2)
  if tmp_scheme == tmp_dark_member:
    return DARK
  return LIGHT


def connect_scheme_changed(
    callback: Callable[[str], None],
    application: object | None = None,
    owner: object | None = None,
) -> bool:
  """Subscribes callback to live OS color scheme changes when supported.

  Args:
    callback: Callable receiving the new DARK or LIGHT scheme string.
    application: Optional Qt application object; defaults to active instance.
    owner: Optional QObject whose destroyed signal disconnects the hook.

  Returns:
    True when connected to styleHints().colorSchemeChanged, else False.
  """
  tmp_qt = importlib.import_module("pymol.Qt")
  tmp_application, tmp_hints = _resolve_application_and_hints(
      tmp_qt, application
  )
  if tmp_application is None or tmp_hints is None:
    return False
  tmp_signal = getattr(tmp_hints, "colorSchemeChanged", None)
  if tmp_signal is None:
    return False

  def _on_scheme_changed(_qt_scheme=None) -> None:
    """Forwards OS scheme updates as DARK or LIGHT strings.

    Args:
      _qt_scheme: Unused Qt enum payload passed by the signal.
    """
    callback(detect_color_scheme(tmp_application))

  tmp_signal.connect(_on_scheme_changed)
  tmp_destroyed = getattr(owner, "destroyed", None)
  if tmp_destroyed is not None and hasattr(tmp_signal, "disconnect"):
    def _disconnect(_deleted=None) -> None:
      """Disconnects the scheme listener when owner is destroyed.

      Args:
        _deleted: Destroyed QObject reference (unused).
      """
      try:
        tmp_signal.disconnect(_on_scheme_changed)
      except (RuntimeError, TypeError):
        pass

    tmp_destroyed.connect(_disconnect)
  return True


def _build_combo_view_stylesheet(prefix: str, palette: ThemePalette) -> str:
  """Builds shared QAbstractItemView popup QSS rules under prefix.

  Args:
    prefix: Selector prefix before QAbstractItemView.
    palette: Active dark or light ThemePalette.

  Returns:
    Qt stylesheet fragment styling dropdown lists and items.
  """
  return (
      f"{prefix} QAbstractItemView {{\n"
      f"  background-color: {palette.surface_menu};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.border_strong};\n"
      f"  border-radius: 8px;\n"
      f"  padding: 4px;\n"
      f"  outline: none;\n"
      f"  selection-background-color: {palette.accent_subtle};\n"
      f"  selection-color: {palette.text_primary};\n"
      f"}}\n"
      f"{prefix} QAbstractItemView::item {{\n"
      f"  min-height: 26px;\n"
      f"  padding: 4px 10px;\n"
      f"  border: none;\n"
      f"  border-radius: 5px;\n"
      f"}}\n"
      f"{prefix} QAbstractItemView::item:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"}}\n"
      f"{prefix} QAbstractItemView::item:selected {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  color: {palette.text_primary};\n"
      f"}}\n"
  )


def _build_scrollbar_stylesheet(
    scoped_prefix: str,
    palette: ThemePalette,
    *,
    thickness: int = 8,
    radius: int = 3,
    min_length: int = 28,
    horizontal: bool = True,
    include_pressed: bool = False,
) -> str:
  """Builds shared rounded QScrollBar QSS rules for vertical/horizontal bars.

  Args:
    scoped_prefix: Container CSS selector prepended to QScrollBar rules.
    palette: Active dark or light ThemePalette.
    thickness: Track width/height in pixels.
    radius: Handle corner radius in pixels.
    min_length: Minimum handle length in pixels.
    horizontal: Whether to include horizontal scrollbar styling.
    include_pressed: Whether to style handle pressed state and borders.

  Returns:
    Scoped Qt stylesheet fragment styling scrollbars cleanly.
  """
  tmp_space = "margin: 4px 1px 4px 1px;" if thickness == 8 else (
      "padding: 2px 1px 2px 1px;\n  margin: 0px;\n  border: none;"
  )
  tmp_hspace = "margin: 1px 4px 1px 4px;" if thickness == 8 else (
      "padding: 1px 2px 1px 2px;\n  margin: 0px;\n  border: none;"
  )
  tmp_parts = [
      f"{scoped_prefix} QScrollBar:vertical {{\n"
      f"  background-color: transparent;\n"
      f"  width: {thickness}px;\n"
      f"  {tmp_space}\n"
      f"}}\n"
  ]
  if horizontal:
    tmp_parts.append(
        f"{scoped_prefix} QScrollBar:horizontal {{\n"
        f"  background-color: transparent;\n"
        f"  height: {thickness}px;\n"
        f"  {tmp_hspace}\n"
        f"}}\n"
        f"{scoped_prefix} QScrollBar::handle:vertical,\n"
        f"{scoped_prefix} QScrollBar::handle:horizontal {{\n"
        f"  background-color: {palette.scrollbar_thumb};\n"
        f"  border: none;\n"
        f"  border-radius: {radius}px;\n"
        f"  min-height: {min_length}px;\n"
        f"  min-width: {min_length}px;\n"
        f"}}\n"
        f"{scoped_prefix} QScrollBar::handle:vertical:hover,\n"
        f"{scoped_prefix} QScrollBar::handle:horizontal:hover {{\n"
        f"  background-color: {palette.scrollbar_hover};\n"
        f"}}\n"
    )
    if include_pressed:
      tmp_parts.append(
          f"{scoped_prefix} QScrollBar::handle:vertical:pressed,\n"
          f"{scoped_prefix} QScrollBar::handle:horizontal:pressed {{\n"
          f"  background-color: {palette.scrollbar_pressed};\n"
          f"}}\n"
      )
  else:
    tmp_parts.append(
        f"{scoped_prefix} QScrollBar::handle:vertical {{\n"
        f"  background-color: {palette.scrollbar_thumb};\n"
        f"  border-radius: {radius}px;\n"
        f"  min-height: {min_length}px;\n"
        f"}}\n"
        f"{scoped_prefix} QScrollBar::handle:vertical:hover {{\n"
        f"  background-color: {palette.scrollbar_hover};\n"
        f"}}\n"
    )
  tmp_reset_selectors = (
      "QScrollBar::add-line",
      "QScrollBar::sub-line",
      "QScrollBar::add-page",
      "QScrollBar::sub-page",
      "QScrollBar::up-arrow",
      "QScrollBar::down-arrow",
      "QScrollBar::left-arrow",
      "QScrollBar::right-arrow",
  )
  tmp_joined = ",\n".join(
      f"{scoped_prefix} {tmp_sel}" for tmp_sel in tmp_reset_selectors
  )
  tmp_parts.append(
      f"{tmp_joined} {{\n"
      f"  background: transparent;\n"
      f"  border: none;\n"
      f"  width: 0px;\n"
      f"  height: 0px;\n"
      f"}}\n"
  )
  return "".join(tmp_parts)


def build_scenes_panel_stylesheet(palette: ThemePalette) -> str:
  """Builds a strictly scoped QSS stylesheet for #pymol3_panel_scenes.

  Args:
    palette: Active dark or light ThemePalette.

  Returns:
    Qt stylesheet string affecting only #pymol3_panel_scenes descendants.
  """
  return (
      f"#pymol3_panel_scenes {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"  color: {palette.text_primary};\n"
      f"  border-left: 1px solid {palette.border_subtle};\n"
      f"}}\n"
      f"#pymol3_panel_scenes QWidget#scenes_panel_body {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"}}\n"
      f"#pymol3_panel_scenes QWidget#scenes_title_bar {{\n"
      f"  background-color: {palette.surface_header};\n"
      f"  border: none;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QLabel#scenes_title_label {{\n"
      f"  color: {palette.text_primary};\n"
      f"  font-size: 13px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QLabel#scenes_count_pill {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  color: {palette.accent_text};\n"
      f"  border-radius: 9px;\n"
      f"  min-width: 10px;\n"
      f"  min-height: 18px;\n"
      f"  max-height: 18px;\n"
      f"  padding: 0px 4px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QWidget#scenes_title_bar QToolButton {{\n"
      f"  background-color: transparent;\n"
      f"  border: none;\n"
      f"  border-radius: 6px;\n"
      f"  padding: 4px;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QWidget#scenes_title_bar QToolButton:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"}}\n"
      f"#pymol3_panel_scenes QPushButton#scenes_add_button,\n"
      f"#pymol3_panel_scenes QPushButton#scenes_empty_cta {{\n"
      f"  background-color: {palette.accent};\n"
      f"  color: {palette.text_on_accent};\n"
      f"  border: 1px solid {palette.accent};\n"
      f"  border-radius: 6px;\n"
      f"  height: 26px;\n"
      f"  min-height: 26px;\n"
      f"  max-height: 26px;\n"
      f"  font-size: 12px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QPushButton#scenes_add_button {{\n"
      f"  padding: 0px 10px;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QPushButton#scenes_empty_cta {{\n"
      f"  padding: 0px 12px;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QPushButton#scenes_add_button:hover,\n"
      f"#pymol3_panel_scenes QPushButton#scenes_empty_cta:hover {{\n"
      f"  background-color: {palette.accent_hover};\n"
      f"  border-color: {palette.accent_hover};\n"
      f"}}\n"
      f"#pymol3_panel_scenes QPushButton#scenes_add_button:pressed,\n"
      f"#pymol3_panel_scenes QPushButton#scenes_empty_cta:pressed {{\n"
      f"  background-color: {palette.accent_pressed};\n"
      f"  border-color: {palette.accent_pressed};\n"
      f"}}\n"
      f"#pymol3_panel_scenes QFrame#scenes_notice_banner {{\n"
      f"  background-color: {palette.danger_subtle};\n"
      f"  border: 1px solid {palette.danger_border};\n"
      f"  border-radius: 8px;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QLabel#scenes_notice_label {{\n"
      f"  background-color: transparent;\n"
      f"  color: {palette.danger};\n"
      f"  font-size: 12px;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QToolButton#scenes_notice_dismiss {{\n"
      f"  background-color: transparent;\n"
      f"  border: none;\n"
      f"  border-radius: 4px;\n"
      f"  padding: 2px;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QToolButton#scenes_notice_dismiss:hover {{\n"
      f"  background-color: {palette.danger_subtle};\n"
      f"}}\n"
      f"#pymol3_panel_scenes QWidget#scenes_empty_state {{\n"
      f"  background-color: transparent;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QLabel#scenes_empty_label {{\n"
      f"  color: {palette.text_primary};\n"
      f"  font-size: 13px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QLabel#scenes_empty_subtitle {{\n"
      f"  color: {palette.text_secondary};\n"
      f"  font-size: 12px;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QLabel#scenes_empty_hint {{\n"
      f"  color: {palette.text_muted};\n"
      f"  font-size: 11px;\n"
      f"}}\n"
      f"#pymol3_panel_scenes QListView#scenes_list_view {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"  border: none;\n"
      f"  outline: none;\n"
      f"}}\n"
      + _build_scrollbar_stylesheet(
          "#pymol3_panel_scenes QListView#scenes_list_view",
          palette,
          thickness=8,
          radius=3,
          min_length=28,
          horizontal=False,
      )
      + f"#pymol3_panel_scenes QLineEdit#scenes_inline_editor {{\n"
      f"  background-color: {palette.surface_input};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.accent_border};\n"
      f"  border-radius: 6px;\n"
      f"  padding: 0px 6px;\n"
      f"  font-size: 13px;\n"
      f"  selection-background-color: {palette.accent};\n"
      f"  selection-color: {palette.text_on_accent};\n"
      f"}}\n"
      f"#pymol3_panel_scenes QToolTip {{\n"
      f"  background-color: {palette.surface_menu};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.border_strong};\n"
      f"  border-radius: 6px;\n"
      f"  padding: 4px 8px;\n"
      f"  font-size: 11px;\n"
      f"}}\n"
  )


def build_context_menu_stylesheet(
    palette: ThemePalette,
    menu_id: str = "scenes_context_menu",
) -> str:
  """Builds a scoped QSS stylesheet for a PyMOL+ context menu.

  Overrides the light-only QMenu rules from data/pymol/base.css when
  opening a panel context menu in either dark or light mode.

  Args:
    palette: Active dark or light ThemePalette.
    menu_id: Qt objectName of the QMenu widget.

  Returns:
    Qt stylesheet string scoped to ``#<menu_id>``.
  """
  return (
      f"#{menu_id} {{\n"
      f"  background-color: {palette.surface_menu};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.border_strong};\n"
      f"  border-radius: 8px;\n"
      f"  margin: 0px;\n"
      f"  padding: 4px;\n"
      f"}}\n"
      f"#{menu_id}::item {{\n"
      f"  background-color: transparent;\n"
      f"  color: {palette.text_primary};\n"
      f"  border: none;\n"
      f"  padding: 6px 20px 6px 10px;\n"
      f"  border-radius: 5px;\n"
      f"}}\n"
      f"#{menu_id}::item:selected {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: none;\n"
      f"}}\n"
      f"#{menu_id}::item:disabled {{\n"
      f"  color: {palette.text_muted};\n"
      f"}}\n"
      f"#{menu_id}::separator {{\n"
      f"  height: 1px;\n"
      f"  background-color: {palette.border_subtle};\n"
      f"  margin: 4px 8px;\n"
      f"}}\n"
  )


def build_plugin_manager_stylesheet(palette: ThemePalette) -> str:
  """Builds a strictly scoped QSS stylesheet for Plugin Manager dialogs.

  Args:
    palette: Active dark or light ThemePalette.

  Returns:
    Qt stylesheet string affecting #pymol3_plugin_manager,
    #pymol3_plugin_batch_dialog, #pymol3_plugin_info_dialog, and
    #pymol3_plugin_remove_dialog.
  """
  tmp_root_ids = (
      "#pymol3_plugin_manager",
      "#pymol3_plugin_batch_dialog",
      "#pymol3_plugin_info_dialog",
      "#pymol3_plugin_remove_dialog",
  )
  tmp_roots = ", ".join(tmp_root_ids)

  def _scoped(selector: str) -> str:
    """Expands selector across every Plugin Manager dialog root ID.

    Args:
      selector: Relative Qt CSS selector appended to each dialog ID.

    Returns:
      Comma-separated fully scoped Qt CSS selector list.
    """
    return ",\n".join(f"{tmp_root} {selector}" for tmp_root in tmp_root_ids)
  return (
      f"{tmp_roots} {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"  color: {palette.text_primary};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QLabel,\n"
      f"#pymol3_plugin_batch_dialog QLabel,\n"
      f"#pymol3_plugin_info_dialog QLabel,\n"
      f"#pymol3_plugin_remove_dialog QLabel {{\n"
      f"  color: {palette.text_primary};\n"
      f"  background-color: transparent;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QLabel[role='muted'],\n"
      f"#pymol3_plugin_batch_dialog QLabel[role='muted'],\n"
      f"#pymol3_plugin_remove_dialog QLabel[role='muted'] {{\n"
      f"  color: {palette.text_secondary};\n"
      f"  font-size: 12px;\n"
      f"}}\n"
      f"#pymol3_plugin_remove_dialog QLabel[role='remove_heading'] {{\n"
      f"  color: {palette.text_primary};\n"
      f"  font-size: 14px;\n"
      f"  font-weight: 700;\n"
      f"}}\n"
      f"#pymol3_plugin_remove_dialog QFrame#plugin_remove_list_card {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 8px;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QTabWidget::pane {{\n"
      f"  border: none;\n"
      f"  border-top: 1px solid {palette.border_subtle};\n"
      f"  background-color: {palette.surface_panel};\n"
      f"  padding-top: 10px;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QTabBar {{\n"
      f"  background-color: transparent;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QTabBar::tab {{\n"
      f"  background-color: transparent;\n"
      f"  color: {palette.text_secondary};\n"
      f"  border: none;\n"
      f"  border-bottom: 2px solid transparent;\n"
      f"  padding: 8px 16px;\n"
      f"  margin-right: 4px;\n"
      f"  font-size: 13px;\n"
      f"  font-weight: 600;\n"
      f"  outline: none;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QTabBar::tab:hover:!selected {{\n"
      f"  color: {palette.text_primary};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QTabBar::tab:selected {{\n"
      f"  color: {palette.text_primary};\n"
      f"  border-bottom: 2px solid {palette.accent};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QFrame#plugin_list_surface {{\n"
      f"  background-color: {palette.surface_list};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 10px;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QScrollArea#plugin_list_scroll,\n"
      f"#pymol3_plugin_manager QWidget#plugin_list_container {{\n"
      f"  background-color: transparent;\n"
      f"  border: none;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QFrame#plugin_drop_zone {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  border: 1.5px dashed {palette.border_strong};\n"
      f"  border-radius: 8px;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QFrame#plugin_drop_zone[drag_active='true'] {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  border: 1.5px dashed {palette.accent};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QFrame#plugin_row_card,\n"
      f"#pymol3_plugin_batch_dialog QFrame#batch_item_card {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 8px;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QFrame#plugin_row_card:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"  border-color: {palette.border_strong};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QFrame#plugin_notice_banner,\n"
      f"#pymol3_plugin_batch_dialog QFrame#batch_notice_banner {{\n"
      f"  background-color: {palette.danger_subtle};\n"
      f"  border: 1px solid {palette.danger_border};\n"
      f"  border-radius: 8px;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QLabel#plugin_notice_label,\n"
      f"#pymol3_plugin_batch_dialog QLabel#batch_notice_label {{\n"
      f"  color: {palette.danger};\n"
      f"  font-size: 12px;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QProgressBar#catalog_refresh_progress,\n"
      f"#pymol3_plugin_manager QProgressBar#resolve_install_progress {{\n"
      f"  background-color: {palette.surface_placeholder};\n"
      f"  border: none;\n"
      f"  border-radius: 3px;\n"
      f"  max-height: 6px;\n"
      f"  min-height: 6px;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QProgressBar#catalog_refresh_progress::chunk,\n"
      f"#pymol3_plugin_manager "
      f"QProgressBar#resolve_install_progress::chunk {{\n"
      f"  background-color: {palette.accent};\n"
      f"  border-radius: 3px;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QPushButton[role='filter_chip'] {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  color: {palette.text_secondary};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 11px;\n"
      f"  min-height: 22px;\n"
      f"  max-height: 22px;\n"
      f"  padding: 0px 10px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QPushButton[role='filter_chip']:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"  color: {palette.text_primary};\n"
      f"  border-color: {palette.border_strong};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QPushButton[role='filter_chip']:checked {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  color: {palette.accent_text};\n"
      f"  border: 1px solid {palette.accent_border};\n"
      f"}}\n"
      f"#pymol3_plugin_batch_dialog QProgressBar#batch_install_progress {{\n"
      f"  background-color: {palette.surface_placeholder};\n"
      f"  border: none;\n"
      f"  border-radius: 4px;\n"
      f"  max-height: 8px;\n"
      f"  min-height: 8px;\n"
      f"}}\n"
      f"#pymol3_plugin_batch_dialog "
      f"QProgressBar#batch_install_progress::chunk {{\n"
      f"  background-color: {palette.accent};\n"
      f"  border-radius: 4px;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QLabel[badge='accent'] {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  color: {palette.accent_text};\n"
      f"  border: 1px solid transparent;\n"
      f"  border-radius: 9px;\n"
      f"  padding: 2px 8px;\n"
      f"  min-height: 16px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QLabel[badge='danger'] {{\n"
      f"  background-color: {palette.danger_subtle};\n"
      f"  color: {palette.danger};\n"
      f"  border: 1px solid transparent;\n"
      f"  border-radius: 9px;\n"
      f"  padding: 2px 8px;\n"
      f"  min-height: 16px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QLabel[badge='muted'] {{\n"
      f"  background-color: {palette.surface_placeholder};\n"
      f"  color: {palette.text_secondary};\n"
      f"  border: 1px solid transparent;\n"
      f"  border-radius: 9px;\n"
      f"  padding: 2px 8px;\n"
      f"  min-height: 16px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 500;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QLabel[badge='licence'] {{\n"
      f"  background-color: {palette.surface_placeholder};\n"
      f"  color: {palette.text_secondary};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 9px;\n"
      f"  padding: 2px 8px;\n"
      f"  min-height: 16px;\n"
      f"  min-width: 34px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 500;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QLabel[badge='info'] {{\n"
      f"  background-color: {palette.info_subtle};\n"
      f"  color: {palette.info};\n"
      f"  border: 1px solid {palette.info_border};\n"
      f"  border-radius: 9px;\n"
      f"  padding: 2px 8px;\n"
      f"  min-height: 16px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"#pymol3_plugin_info_dialog QFrame#plugin_info_meta_card {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 8px;\n"
      f"}}\n"
      f"#pymol3_plugin_info_dialog QFrame#plugin_info_divider {{\n"
      f"  background-color: {palette.border_subtle};\n"
      f"  max-height: 1px;\n"
      f"  min-height: 1px;\n"
      f"}}\n"
      f"#pymol3_plugin_info_dialog QLabel[role='meta_key'] {{\n"
      f"  color: {palette.text_secondary};\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"#pymol3_plugin_info_dialog QLabel[role='meta_value'] {{\n"
      f"  color: {palette.text_primary};\n"
      f"  font-size: 12px;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QListWidget#startup_paths_list {{\n"
      f"  background-color: {palette.surface_list};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 10px;\n"
      f"  padding: 6px;\n"
      f"  outline: none;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QListWidget#startup_paths_list:focus {{\n"
      f"  border: 1px solid {palette.accent};\n"
      f"  outline: none;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QListWidget#startup_paths_list::item {{\n"
      f"  background-color: transparent;\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid transparent;\n"
      f"  border-radius: 6px;\n"
      f"  padding: 7px 10px;\n"
      f"  margin: 1px 0;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QListWidget#startup_paths_list::item:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"  border-color: {palette.border_subtle};\n"
      f"}}\n"
      f"#pymol3_plugin_manager "
      f"QListWidget#startup_paths_list::item:selected {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.accent_border};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QLineEdit,\n"
      f"#pymol3_plugin_manager QPlainTextEdit,\n"
      f"#pymol3_plugin_manager QListWidget,\n"
      f"#pymol3_plugin_batch_dialog QLineEdit,\n"
      f"#pymol3_plugin_batch_dialog QListWidget,\n"
      f"#pymol3_plugin_info_dialog QTextBrowser {{\n"
      f"  background-color: {palette.surface_input};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 6px;\n"
      f"  padding: 4px 8px;\n"
      f"  font-size: 12px;\n"
      f"  outline: none;\n"
      f"  selection-background-color: {palette.accent};\n"
      f"  selection-color: {palette.text_on_accent};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QLineEdit:focus,\n"
      f"#pymol3_plugin_manager QPlainTextEdit:focus,\n"
      f"#pymol3_plugin_batch_dialog QLineEdit:focus {{\n"
      f"  border: 1px solid {palette.accent};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QPushButton,\n"
      f"#pymol3_plugin_batch_dialog QPushButton,\n"
      f"#pymol3_plugin_info_dialog QPushButton,\n"
      f"#pymol3_plugin_remove_dialog QPushButton {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.border_strong};\n"
      f"  border-radius: 6px;\n"
      f"  padding: 5px 12px;\n"
      f"  min-height: 20px;\n"
      f"  font-size: 12px;\n"
      f"  font-weight: 600;\n"
      f"  outline: none;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QPushButton:focus,\n"
      f"#pymol3_plugin_batch_dialog QPushButton:focus,\n"
      f"#pymol3_plugin_info_dialog QPushButton:focus,\n"
      f"#pymol3_plugin_remove_dialog QPushButton:focus {{\n"
      f"  border: 1px solid {palette.accent};\n"
      f"  outline: none;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QPushButton:hover,\n"
      f"#pymol3_plugin_batch_dialog QPushButton:hover,\n"
      f"#pymol3_plugin_info_dialog QPushButton:hover,\n"
      f"#pymol3_plugin_remove_dialog QPushButton:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QPushButton:disabled,\n"
      f"#pymol3_plugin_batch_dialog QPushButton:disabled,\n"
      f"#pymol3_plugin_remove_dialog QPushButton:disabled {{\n"
      f"  color: {palette.text_muted};\n"
      f"  border-color: {palette.border_subtle};\n"
      f"}}\n"
      f"#pymol3_plugin_batch_dialog QPushButton[variant='primary'] {{\n"
      f"  background-color: {palette.accent};\n"
      f"  color: {palette.text_on_accent};\n"
      f"  border: 1px solid {palette.accent};\n"
      f"}}\n"
      f"#pymol3_plugin_batch_dialog QPushButton[variant='primary']:hover {{\n"
      f"  background-color: {palette.accent_hover};\n"
      f"  border-color: {palette.accent_hover};\n"
      f"}}\n"
      f"#pymol3_plugin_batch_dialog QPushButton[variant='primary']:pressed {{\n"
      f"  background-color: {palette.accent_pressed};\n"
      f"  border-color: {palette.accent_pressed};\n"
      f"}}\n"
      f"#pymol3_plugin_batch_dialog "
      f"QPushButton[variant='primary']:disabled {{\n"
      f"  background-color: {palette.surface_placeholder};\n"
      f"  color: {palette.text_muted};\n"
      f"  border-color: {palette.border_subtle};\n"
      f"}}\n"
      f"#pymol3_plugin_remove_dialog QPushButton[variant='danger'] {{\n"
      f"  background-color: {palette.danger_subtle};\n"
      f"  color: {palette.danger};\n"
      f"  border: 1px solid {palette.danger_border};\n"
      f"}}\n"
      f"#pymol3_plugin_remove_dialog QPushButton[variant='danger']:hover {{\n"
      f"  background-color: {palette.danger};\n"
      f"  color: {palette.text_on_accent};\n"
      f"  border-color: {palette.danger};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QToolButton,\n"
      f"#pymol3_plugin_batch_dialog QToolButton {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  border: 1px solid {palette.border_strong};\n"
      f"  border-radius: 7px;\n"
      f"  padding: 0px;\n"
      f"  outline: none;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QToolButton:focus,\n"
      f"#pymol3_plugin_batch_dialog QToolButton:focus {{\n"
      f"  border: 1px solid {palette.accent};\n"
      f"  outline: none;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QToolButton:hover,\n"
      f"#pymol3_plugin_batch_dialog QToolButton:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QToolButton:disabled,\n"
      f"#pymol3_plugin_batch_dialog QToolButton:disabled {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"  border-color: {palette.border_subtle};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QFrame#batch_autoload_chip {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  border: 1px solid {palette.border_strong};\n"
      f"  border-radius: 7px;\n"
      f"}}\n"
      f"#pymol3_plugin_manager "
      f"QFrame#batch_autoload_chip[disabled_state='false']:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"}}\n"
      f"#pymol3_plugin_manager "
      f"QFrame#batch_autoload_chip[disabled_state='true'] {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QToolButton[variant='primary'],\n"
      f"#pymol3_plugin_batch_dialog QToolButton[variant='primary'] {{\n"
      f"  background-color: {palette.accent};\n"
      f"  border: 1px solid {palette.accent};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QToolButton[variant='primary']:hover,\n"
      f"#pymol3_plugin_batch_dialog QToolButton[variant='primary']:hover {{\n"
      f"  background-color: {palette.accent_hover};\n"
      f"  border-color: {palette.accent_hover};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QToolButton[variant='primary']:pressed,\n"
      f"#pymol3_plugin_batch_dialog QToolButton[variant='primary']:pressed {{\n"
      f"  background-color: {palette.accent_pressed};\n"
      f"  border-color: {palette.accent_pressed};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QToolButton[variant='primary']:disabled,\n"
      f"#pymol3_plugin_batch_dialog "
      f"QToolButton[variant='primary']:disabled {{\n"
      f"  background-color: {palette.surface_placeholder};\n"
      f"  border-color: {palette.border_subtle};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QToolButton[variant='info'] {{\n"
      f"  background-color: {palette.info_subtle};\n"
      f"  border-color: {palette.info_border};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QToolButton[variant='info']:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"  border-color: {palette.info};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QToolButton[variant='danger'] {{\n"
      f"  border: 1px solid {palette.danger_border};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QToolButton[variant='danger']:hover {{\n"
      f"  background-color: {palette.danger_subtle};\n"
      f"  border-color: {palette.danger};\n"
      f"}}\n"
      f"#pymol3_plugin_manager QScrollArea,\n"
      f"#pymol3_plugin_batch_dialog QScrollArea,\n"
      f"#pymol3_plugin_info_dialog QScrollArea,\n"
      f"#pymol3_plugin_remove_dialog QScrollArea {{\n"
      f"  background-color: transparent;\n"
      f"  border: none;\n"
      f"  outline: none;\n"
      f"}}\n"
      f"{_scoped('QAbstractScrollArea::corner')} {{\n"
      f"  background-color: transparent;\n"
      f"  border: none;\n"
      f"}}\n"
      + "".join(
          _build_scrollbar_stylesheet(
              tmp_root_id,
              palette,
              thickness=10,
              radius=4,
              min_length=36,
              horizontal=True,
              include_pressed=True,
          )
          for tmp_root_id in tmp_root_ids
      )
      + f"QToolTip,\n"
      f"{_scoped('QToolTip')} {{\n"
      f"  background-color: {palette.tooltip_bg};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.tooltip_border};\n"
      f"  border-radius: 7px;\n"
      f"  padding: 5px 10px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 500;\n"
      f"}}\n"
      f"#pymol3_plugin_manager QCheckBox {{\n"
      f"  color: {palette.text_primary};\n"
      f"  outline: none;\n"
      f"}}\n"
  )


def _build_dialog_base_stylesheet(root_id: str, palette: ThemePalette) -> str:
  """Builds shared Plugin-Manager-style QSS rules scoped to root_id.

  Args:
    root_id: CSS ID selector such as #pymol3_movie_export_dialog.
    palette: Active dark or light ThemePalette.

  Returns:
    Scoped Qt stylesheet covering cards, pill chips, inputs, buttons, badges,
    progress bars, sliders, and tooltips.
  """
  return (
      f"{root_id} {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"  color: {palette.text_primary};\n"
      f"}}\n"
      f"{root_id} QLabel {{\n"
      f"  color: {palette.text_primary};\n"
      f"  background-color: transparent;\n"
      f"}}\n"
      f"{root_id} QLabel:disabled {{\n"
      f"  color: {palette.text_muted};\n"
      f"}}\n"
      f"{root_id} QLabel[role='muted'] {{\n"
      f"  color: {palette.text_secondary};\n"
      f"  font-size: 12px;\n"
      f"}}\n"
      f"{root_id} QLabel[role='muted']:disabled {{\n"
      f"  color: {palette.text_muted};\n"
      f"}}\n"
      f"{root_id} QLabel[role='section'] {{\n"
      f"  color: {palette.text_secondary};\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 700;\n"
      f"}}\n"
      f"{root_id} QFrame[role='card'] {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 10px;\n"
      f"}}\n"
      f"{root_id} QFrame[role='notice'] {{\n"
      f"  background-color: {palette.danger_subtle};\n"
      f"  border: 1px solid {palette.danger_border};\n"
      f"  border-radius: 8px;\n"
      f"}}\n"
      f"{root_id} QLabel[role='notice_text'] {{\n"
      f"  color: {palette.danger};\n"
      f"  font-size: 12px;\n"
      f"}}\n"
      f"{root_id} QLabel[badge='accent'] {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  color: {palette.accent_text};\n"
      f"  border: 1px solid transparent;\n"
      f"  border-radius: 9px;\n"
      f"  padding: 2px 8px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"{root_id} QLabel[badge='danger'] {{\n"
      f"  background-color: {palette.danger_subtle};\n"
      f"  color: {palette.danger};\n"
      f"  border: 1px solid transparent;\n"
      f"  border-radius: 9px;\n"
      f"  padding: 2px 8px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"{root_id} QLabel[badge='muted'] {{\n"
      f"  background-color: {palette.surface_placeholder};\n"
      f"  color: {palette.text_secondary};\n"
      f"  border: 1px solid transparent;\n"
      f"  border-radius: 9px;\n"
      f"  padding: 2px 8px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 500;\n"
      f"}}\n"
      f"{root_id} QLabel[badge='info'] {{\n"
      f"  background-color: {palette.info_subtle};\n"
      f"  color: {palette.info};\n"
      f"  border: 1px solid {palette.info_border};\n"
      f"  border-radius: 9px;\n"
      f"  padding: 2px 8px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"{root_id} QPushButton {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.border_strong};\n"
      f"  border-radius: 6px;\n"
      f"  padding: 5px 12px;\n"
      f"  min-height: 20px;\n"
      f"  font-size: 12px;\n"
      f"  font-weight: 600;\n"
      f"  outline: none;\n"
      f"}}\n"
      f"{root_id} QPushButton:focus {{\n"
      f"  border: 1px solid {palette.accent};\n"
      f"  outline: none;\n"
      f"}}\n"
      f"{root_id} QPushButton:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"}}\n"
      f"{root_id} QPushButton:disabled {{\n"
      f"  color: {palette.text_muted};\n"
      f"  border-color: {palette.border_subtle};\n"
      f"}}\n"
      f"{root_id} QPushButton[variant='primary'] {{\n"
      f"  background-color: {palette.accent};\n"
      f"  color: {palette.text_on_accent};\n"
      f"  border: 1px solid {palette.accent};\n"
      f"}}\n"
      f"{root_id} QPushButton[variant='primary']:hover {{\n"
      f"  background-color: {palette.accent_hover};\n"
      f"  border-color: {palette.accent_hover};\n"
      f"}}\n"
      f"{root_id} QPushButton[variant='primary']:pressed {{\n"
      f"  background-color: {palette.accent_pressed};\n"
      f"  border-color: {palette.accent_pressed};\n"
      f"}}\n"
      f"{root_id} QPushButton[variant='primary']:disabled {{\n"
      f"  background-color: {palette.surface_placeholder};\n"
      f"  color: {palette.text_muted};\n"
      f"  border-color: {palette.border_subtle};\n"
      f"}}\n"
      f"{root_id} QPushButton[variant='primary']:focus {{\n"
      f"  border: 1px solid {palette.accent_hover};\n"
      f"  outline: none;\n"
      f"}}\n"
      f"{root_id} QPushButton[role='pill_chip'] {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"  color: {palette.text_secondary};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 13px;\n"
      f"  min-height: 26px;\n"
      f"  max-height: 26px;\n"
      f"  padding: 0px 12px;\n"
      f"  font-size: 12px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"{root_id} QPushButton[role='pill_chip']:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"  color: {palette.text_primary};\n"
      f"  border-color: {palette.border_strong};\n"
      f"}}\n"
      f"{root_id} QPushButton[role='pill_chip']:checked {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  color: {palette.accent_text};\n"
      f"  border: 1px solid {palette.accent_border};\n"
      f"}}\n"
      f"{root_id} QPushButton[role='pill_chip']:disabled {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"  color: {palette.text_muted};\n"
      f"  border-color: {palette.border_subtle};\n"
      f"}}\n"
      f"{root_id} QPushButton[role='pill_chip']:focus {{\n"
      f"  border: 1px solid {palette.accent};\n"
      f"  outline: none;\n"
      f"}}\n"
      f"{root_id} QLineEdit,\n"
      f"{root_id} QSpinBox,\n"
      f"{root_id} QComboBox {{\n"
      f"  background-color: {palette.surface_input};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 6px;\n"
      f"  min-height: 22px;\n"
      f"  font-size: 12px;\n"
      f"  outline: none;\n"
      f"  selection-background-color: {palette.accent};\n"
      f"  selection-color: {palette.text_on_accent};\n"
      f"}}\n"
      f"{root_id} QLineEdit {{\n"
      f"  padding: 4px 8px;\n"
      f"}}\n"
      f"{root_id} QSpinBox {{\n"
      f"  padding: 2px 24px 2px 8px;\n"
      f"}}\n"
      f"{root_id} QSpinBox > QLineEdit,\n"
      f"{root_id} QSpinBox > QLineEdit:hover,\n"
      f"{root_id} QSpinBox > QLineEdit:focus,\n"
      f"{root_id} QSpinBox > QLineEdit:disabled {{\n"
      f"  background-color: transparent;\n"
      f"  border: none;\n"
      f"  border-radius: 0px;\n"
      f"  padding: 0px;\n"
      f"  margin: 0px;\n"
      f"}}\n"
      f"{root_id} QComboBox {{\n"
      f"  padding: 3px 26px 3px 10px;\n"
      f"}}\n"
      f"{root_id} QLineEdit:hover,\n"
      f"{root_id} QSpinBox:hover,\n"
      f"{root_id} QComboBox:hover {{\n"
      f"  border-color: {palette.border_strong};\n"
      f"}}\n"
      f"{root_id} QLineEdit:focus,\n"
      f"{root_id} QSpinBox:focus,\n"
      f"{root_id} QComboBox:focus,\n"
      f"{root_id} QComboBox:on {{\n"
      f"  border: 1px solid {palette.accent};\n"
      f"  outline: none;\n"
      f"}}\n"
      f"{root_id} QLineEdit:disabled,\n"
      f"{root_id} QSpinBox:disabled,\n"
      f"{root_id} QComboBox:disabled {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"  color: {palette.text_muted};\n"
      f"  border-color: {palette.border_subtle};\n"
      f"}}\n"
      f"{root_id} QSpinBox::up-button,\n"
      f"{root_id} QSpinBox::down-button {{\n"
      f"  subcontrol-origin: border;\n"
      f"  width: 21px;\n"
      f"  margin-right: 1px;\n"
      f"  background-color: transparent;\n"
      f"  border: none;\n"
      f"  border-left: 1px solid {palette.border_subtle};\n"
      f"}}\n"
      f"{root_id} QSpinBox::up-button {{\n"
      f"  subcontrol-position: top right;\n"
      f"  margin-top: 1px;\n"
      f"  border-top-right-radius: 5px;\n"
      f"  border-bottom: 1px solid {palette.border_subtle};\n"
      f"}}\n"
      f"{root_id} QSpinBox::down-button {{\n"
      f"  subcontrol-position: bottom right;\n"
      f"  margin-bottom: 1px;\n"
      f"  border-bottom-right-radius: 5px;\n"
      f"}}\n"
      f"{root_id} QSpinBox::up-button:hover,\n"
      f"{root_id} QSpinBox::down-button:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"}}\n"
      f"{root_id} QSpinBox::up-button:pressed,\n"
      f"{root_id} QSpinBox::down-button:pressed {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  border-color: {palette.border_subtle};\n"
      f"}}\n"
      f"{root_id} QSpinBox::up-arrow,\n"
      f"{root_id} QSpinBox::down-arrow {{\n"
      f"  image: none;\n"
      f"  width: 0px;\n"
      f"  height: 0px;\n"
      f"}}\n"
      f"{root_id} QComboBox::drop-down {{\n"
      f"  subcontrol-origin: padding;\n"
      f"  subcontrol-position: center right;\n"
      f"  width: 24px;\n"
      f"  margin: 1px 1px 1px 0px;\n"
      f"  border: none;\n"
      f"  background: transparent;\n"
      f"}}\n"
      f"{root_id} QComboBox::down-arrow {{\n"
      f"  image: none;\n"
      f"  width: 0px;\n"
      f"  height: 0px;\n"
      f"}}\n"
      f"{root_id} QComboBoxPrivateContainer {{\n"
      f"  background-color: transparent;\n"
      f"  border: none;\n"
      f"  padding: 0px;\n"
      f"}}\n"
      + _build_combo_view_stylesheet(f"{root_id} QComboBox", palette)
      + f"{root_id} QSlider::groove:horizontal {{\n"
      f"  background-color: {palette.surface_placeholder};\n"
      f"  height: 4px;\n"
      f"  border-radius: 2px;\n"
      f"}}\n"
      f"{root_id} QSlider::sub-page:horizontal {{\n"
      f"  background-color: {palette.accent};\n"
      f"  height: 4px;\n"
      f"  border-radius: 2px;\n"
      f"}}\n"
      f"{root_id} QSlider::handle:horizontal {{\n"
      f"  background-color: {palette.accent};\n"
      f"  border: 2px solid {palette.surface_card};\n"
      f"  width: 14px;\n"
      f"  height: 14px;\n"
      f"  margin: -5px 0;\n"
      f"  border-radius: 7px;\n"
      f"}}\n"
      f"{root_id} QSlider::handle:horizontal:hover {{\n"
      f"  background-color: {palette.accent_hover};\n"
      f"}}\n"
      f"{root_id} QSlider::groove:horizontal:disabled,\n"
      f"{root_id} QSlider::sub-page:horizontal:disabled {{\n"
      f"  background-color: {palette.border_subtle};\n"
      f"}}\n"
      f"{root_id} QSlider::handle:horizontal:disabled {{\n"
      f"  background-color: {palette.text_muted};\n"
      f"  border-color: {palette.surface_panel};\n"
      f"}}\n"
      f"{root_id} QProgressBar {{\n"
      f"  background-color: {palette.surface_placeholder};\n"
      f"  border: none;\n"
      f"  border-radius: 3px;\n"
      f"  max-height: 6px;\n"
      f"  min-height: 6px;\n"
      f"}}\n"
      f"{root_id} QProgressBar::chunk {{\n"
      f"  background-color: {palette.accent};\n"
      f"  border-radius: 3px;\n"
      f"}}\n"
      f"{root_id} QProgressBar::chunk:disabled {{\n"
      f"  background-color: {palette.border_strong};\n"
      f"}}\n"
      f"{root_id} QToolTip {{\n"
      f"  background-color: {palette.tooltip_bg};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.tooltip_border};\n"
      f"  border-radius: 7px;\n"
      f"  padding: 5px 10px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 500;\n"
      f"}}\n"
  )


def build_combo_popup_stylesheet(palette: ThemePalette) -> str:
  """Builds a scoped QSS stylesheet for QFrame#pymol3_combo_popup.

  Args:
    palette: Active dark or light ThemePalette.

  Returns:
    Scoped Qt stylesheet styling the floating rounded combobox popup.
  """
  tmp_root = "QFrame#pymol3_combo_popup"
  return (
      f"{tmp_root} {{\n"
      f"  background-color: transparent;\n"
      f"  border: none;\n"
      f"  margin: 0px;\n"
      f"  padding: 0px;\n"
      f"}}\n"
      + _build_combo_view_stylesheet(tmp_root, palette)
  )


def build_file_dialog_stylesheet(palette: ThemePalette) -> str:
  """Builds a scoped Plugin-Manager stylesheet for #pymol3_file_dialog.

  Args:
    palette: Active dark or light ThemePalette.

  Returns:
    Scoped Qt stylesheet styling non-native QFileDialog windows.
  """
  tmp_root = "#pymol3_file_dialog"
  return _build_dialog_base_stylesheet(tmp_root, palette) + (
      f"{tmp_root} QTreeView,\n"
      f"{tmp_root} QListView,\n"
      f"{tmp_root} QTableView {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  color: {palette.text_primary};\n"
      f"  alternate-background-color: {palette.surface_panel};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 8px;\n"
      f"  outline: none;\n"
      f"  selection-background-color: {palette.accent_subtle};\n"
      f"  selection-color: {palette.text_primary};\n"
      f"}}\n"
      f"{tmp_root} QTreeView::item,\n"
      f"{tmp_root} QListView::item,\n"
      f"{tmp_root} QTableView::item {{\n"
      f"  padding: 4px 6px;\n"
      f"  border-radius: 4px;\n"
      f"}}\n"
      f"{tmp_root} QTreeView::item:hover,\n"
      f"{tmp_root} QListView::item:hover,\n"
      f"{tmp_root} QTableView::item:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"}}\n"
      f"{tmp_root} QTreeView::item:selected,\n"
      f"{tmp_root} QListView::item:selected,\n"
      f"{tmp_root} QTableView::item:selected {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  color: {palette.text_primary};\n"
      f"}}\n"
      f"{tmp_root} QHeaderView::section {{\n"
      f"  background-color: {palette.surface_header};\n"
      f"  color: {palette.text_secondary};\n"
      f"  border: none;\n"
      f"  border-bottom: 1px solid {palette.border_subtle};\n"
      f"  padding: 5px 8px;\n"
      f"  font-size: 11px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"{tmp_root} QToolButton {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 6px;\n"
      f"  padding: 4px;\n"
      f"}}\n"
      f"{tmp_root} QToolButton:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"  border-color: {palette.border_strong};\n"
      f"}}\n"
      f"{tmp_root} QToolButton:checked {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  border-color: {palette.accent_border};\n"
      f"}}\n"
      f"{tmp_root} QSplitter::handle {{\n"
      f"  background-color: {palette.border_subtle};\n"
      f"  width: 1px;\n"
      f"}}\n"
      + _build_scrollbar_stylesheet(
          tmp_root,
          palette,
          thickness=8,
          radius=3,
          min_length=28,
          horizontal=True,
      )
  )


def build_movie_export_stylesheet(palette: ThemePalette) -> str:
  """Builds a scoped QSS stylesheet for #pymol3_movie_export_dialog.

  Args:
    palette: Active dark or light ThemePalette.

  Returns:
    Scoped Qt stylesheet string affecting the Movie Export dialog.
  """
  tmp_root = "#pymol3_movie_export_dialog"
  return (
      _build_dialog_base_stylesheet(tmp_root, palette)
      + f"{tmp_root} QScrollArea,\n"
      f"{tmp_root} QWidget#movie_scroll_contents {{\n"
      f"  background-color: transparent;\n"
      f"  border: none;\n"
      f"}}\n"
      + _build_scrollbar_stylesheet(
          tmp_root,
          palette,
          thickness=8,
          radius=3,
          min_length=28,
          horizontal=False,
      )
      + f"{tmp_root} QFrame#movie_openh264_card {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  border: 1px solid {palette.info_border};\n"
      f"  border-radius: 10px;\n"
      f"}}\n"
      f"{tmp_root} QFrame#movie_openh264_card[inactive='true'] {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"}}\n"
      f"{tmp_root} QFrame#movie_openh264_card[highlighted='true'] {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  border: 1px solid {palette.accent_border};\n"
      f"}}\n"
      f"{tmp_root} QLabel#movie_quality_value {{\n"
      f"  color: {palette.accent_text};\n"
      f"  font-size: 12px;\n"
      f"  font-weight: 600;\n"
      f"  min-width: 36px;\n"
      f"}}\n"
      f"{tmp_root} QLabel#movie_quality_value:disabled {{\n"
      f"  color: {palette.text_muted};\n"
      f"}}\n"
      f"{tmp_root} QLabel#movie_download_status[state='error'] {{\n"
      f"  color: {palette.danger};\n"
      f"}}\n"
      f"{tmp_root} QLabel#movie_export_status[state='ready'] {{\n"
      f"  color: {palette.accent_text};\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"{tmp_root} QLabel#movie_export_status[state='error'] {{\n"
      f"  color: {palette.danger};\n"
      f"}}\n"
  )


def build_projects_sidebar_stylesheet(palette: ThemePalette) -> str:
  """Builds a strictly scoped QSS stylesheet for #pymol3_panel_projects.

  Args:
    palette: Active dark or light ThemePalette.

  Returns:
    Qt stylesheet string affecting only #pymol3_panel_projects descendants.
  """
  tmp_root = "#pymol3_panel_projects"
  return (
      f"{tmp_root} {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"  color: {palette.text_primary};\n"
      f"  border-right: 1px solid {palette.border_subtle};\n"
      f"}}\n"
      f"{tmp_root} QWidget#projects_panel_body {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"}}\n"
      f"{tmp_root} QWidget#projects_title_bar {{\n"
      f"  background-color: {palette.surface_header};\n"
      f"  border: none;\n"
      f"}}\n"
      f"{tmp_root} QLabel#projects_title_label {{\n"
      f"  color: {palette.text_primary};\n"
      f"  font-size: 13px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"{tmp_root} QPushButton#projects_new_chat_button {{\n"
      f"  background-color: {palette.accent};\n"
      f"  color: {palette.text_on_accent};\n"
      f"  border: 1px solid {palette.accent};\n"
      f"  border-radius: 6px;\n"
      f"  height: 28px;\n"
      f"  min-height: 28px;\n"
      f"  max-height: 28px;\n"
      f"  padding: 0px 10px;\n"
      f"  font-size: 12px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"{tmp_root} QPushButton#projects_new_chat_button:hover {{\n"
      f"  background-color: {palette.accent_hover};\n"
      f"  border-color: {palette.accent_hover};\n"
      f"}}\n"
      f"{tmp_root} QPushButton#projects_new_chat_button:pressed {{\n"
      f"  background-color: {palette.accent_pressed};\n"
      f"  border-color: {palette.accent_pressed};\n"
      f"}}\n"
      f"{tmp_root} QPushButton#projects_new_project_button {{\n"
      f"  background-color: {palette.surface_card};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.border_subtle};\n"
      f"  border-radius: 6px;\n"
      f"  height: 28px;\n"
      f"  min-height: 28px;\n"
      f"  max-height: 28px;\n"
      f"  padding: 0px 10px;\n"
      f"  font-size: 12px;\n"
      f"  font-weight: 600;\n"
      f"}}\n"
      f"{tmp_root} QPushButton#projects_new_project_button:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"  border-color: {palette.border_strong};\n"
      f"}}\n"
      f"{tmp_root} QFrame#projects_notice_banner {{\n"
      f"  background-color: {palette.danger_subtle};\n"
      f"  border: 1px solid {palette.danger_border};\n"
      f"  border-radius: 8px;\n"
      f"}}\n"
      f"{tmp_root} QLabel#projects_notice_label {{\n"
      f"  background-color: transparent;\n"
      f"  color: {palette.danger};\n"
      f"  font-size: 12px;\n"
      f"}}\n"
      f"{tmp_root} QToolButton#projects_notice_dismiss {{\n"
      f"  background-color: transparent;\n"
      f"  border: none;\n"
      f"  border-radius: 4px;\n"
      f"  padding: 2px;\n"
      f"}}\n"
      f"{tmp_root} QToolButton#projects_notice_dismiss:hover {{\n"
      f"  background-color: {palette.danger_subtle};\n"
      f"}}\n"
      f"{tmp_root} QTreeWidget#projects_tree {{\n"
      f"  background-color: {palette.surface_panel};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: none;\n"
      f"  outline: none;\n"
      f"  font-size: 12px;\n"
      f"}}\n"
      f"{tmp_root} QTreeWidget#projects_tree::item {{\n"
      f"  border-radius: 6px;\n"
      f"  padding: 5px 6px;\n"
      f"  margin: 1px 0px;\n"
      f"}}\n"
      f"{tmp_root} QTreeWidget#projects_tree::item:hover {{\n"
      f"  background-color: {palette.surface_card_hover};\n"
      f"}}\n"
      f"{tmp_root} QTreeWidget#projects_tree::item:selected {{\n"
      f"  background-color: {palette.accent_subtle};\n"
      f"  color: {palette.text_primary};\n"
      f"}}\n"
      f"{tmp_root} QTreeWidget#projects_tree::item:disabled {{\n"
      f"  color: {palette.text_muted};\n"
      f"}}\n"
      + _build_scrollbar_stylesheet(
          f"{tmp_root} QTreeWidget#projects_tree",
          palette,
          thickness=8,
          radius=3,
          min_length=28,
          horizontal=False,
      )
      + f"{tmp_root} QToolTip {{\n"
      f"  background-color: {palette.surface_menu};\n"
      f"  color: {palette.text_primary};\n"
      f"  border: 1px solid {palette.border_strong};\n"
      f"  border-radius: 6px;\n"
      f"  padding: 4px 8px;\n"
      f"  font-size: 11px;\n"
      f"}}\n"
  )


def build_projects_dialog_stylesheet(palette: ThemePalette) -> str:
  """Builds a scoped QSS stylesheet for #pymol3_projects_pse_dialog.

  Args:
    palette: Active dark or light ThemePalette.

  Returns:
    Qt stylesheet string scoped to #pymol3_projects_pse_dialog.
  """
  return _build_dialog_base_stylesheet("#pymol3_projects_pse_dialog", palette)
