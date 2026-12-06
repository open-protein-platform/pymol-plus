# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Plugin-Manager-style Movie Export dialog for Classic and New PyMOL+ GUIs."""

from __future__ import annotations

import dataclasses
import os
import threading

import pymol.movie
import pymol.Qt
from pymol.Qt.utils import getSaveFileNameWithExt
from pymol3 import _theme
from pymol3 import _widgets
from pymol3 import movie as pymol3_movie

QtCore = pymol.Qt.QtCore
"""QtCore module from PyMOL's active Qt binding."""

QtGui = pymol.Qt.QtGui
"""QtGui module from PyMOL's active Qt binding."""

QtWidgets = pymol.Qt.QtWidgets
"""QtWidgets module from PyMOL's active Qt binding."""

_PRESET_HEIGHTS: tuple[tuple[str, str, int], ...] = (
  ("1080p", "1080p", 1080),
  ("720p", "720p", 720),
  ("480p", "480p", 480),
  ("360p", "360p", 360),
)
"""Standard height resolution presets offered as pill chips."""

_ENCODER_ORDER: tuple[str, ...] = ("ffmpeg", "mpeg_encode", "convert")
"""Candidate movie encoders in preference order."""

_ENCODER_SUPPORT: dict[str, frozenset[str]] = {
  "": frozenset(("png",)),
  "ffmpeg": frozenset(("mp4", "webm", "gif", "mov", "png", "mpg")),
  "mpeg_encode": frozenset(("mpg", "png")),
  "convert": frozenset(("gif", "png")),
}
"""Export format keys supported by each selectable encoder."""


@dataclasses.dataclass(frozen=True)
class FormatSpec:
  """Metadata and UI copy for one movie export output format.

  Attributes:
    key: Short internal format key (e.g., ``mp4``, ``webm``, ``png``).
    label: Pill chip text in the dialog.
    hint: Concise one-line suitability hint displayed below the chips.
    file_filter: Save-dialog file filter string.
    button_label: Primary action button label when selected.
    uses_quality: Whether PyMOL's ``quality`` slider affects output.
    requires_even: Whether dimensions must be rounded to even pixels.
    primary: Whether shown in the main format strip (vs. Advanced).
  """

  key: str
  label: str
  hint: str
  file_filter: str
  button_label: str
  uses_quality: bool
  requires_even: bool
  primary: bool = True


FORMAT_SPECS: tuple[FormatSpec, ...] = (
  FormatSpec(
    key="mp4",
    label="MP4 (H.264)",
    hint="Best for PowerPoint & Keynote",
    file_filter="MPEG 4 movie file (*.mp4)",
    button_label="Export MP4",
    uses_quality=True,
    requires_even=True,
  ),
  FormatSpec(
    key="webm",
    label="WebM (VP9)",
    hint="Open standard, plays everywhere without downloads",
    file_filter="WebM movie file (*.webm)",
    button_label="Export WebM",
    uses_quality=True,
    requires_even=True,
  ),
  FormatSpec(
    key="gif",
    label="GIF",
    hint="Loops automatically in slides without video controls",
    file_filter="Animated GIF (*.gif)",
    button_label="Export GIF",
    uses_quality=False,
    requires_even=False,
  ),
  FormatSpec(
    key="mov",
    label="MOV",
    hint="QuickTime H.264 for macOS & Keynote",
    file_filter="QuickTime (*.mov)",
    button_label="Export MOV",
    uses_quality=True,
    requires_even=True,
  ),
  FormatSpec(
    key="png",
    label="PNG Frames",
    hint="Lossless numbered frames",
    file_filter="Numbered PNG Files (*.png)",
    button_label="Export PNG",
    uses_quality=False,
    requires_even=False,
  ),
  FormatSpec(
    key="mpg",
    label="MPEG 1 (.mpg)",
    hint="Legacy MPEG-1 video",
    file_filter="MPEG 1 movie file (*.mpg *.mpeg)",
    button_label="Export MPG",
    uses_quality=True,
    requires_even=False,
    primary=False,
  ),
)
"""All supported export formats in UI order."""

_FORMAT_BY_KEY: dict[str, FormatSpec] = {
  tmp_spec.key: tmp_spec for tmp_spec in FORMAT_SPECS
}
"""Lookup mapping from format key to ``FormatSpec``."""


class _DownloadCancelled(Exception):
  """Raised inside the OpenH264 worker when the user cancels."""


def _round_even(value: float, minimum: int = 2) -> int:
  """Rounds a numeric pixel dimension to the nearest even integer.

  Args:
    value: Target dimension value.
    minimum: Lowest allowed even dimension.

  Returns:
    Even integer >= ``minimum``.
  """
  return max(minimum, int(round(value / 2.0)) * 2)


def _floor_even(value: int, minimum: int = 2) -> int:
  """Floors an integer pixel dimension down to an even number.

  Args:
    value: Raw viewport pixel count.
    minimum: Lowest allowed even dimension.

  Returns:
    Even integer <= ``value`` (clamped to >= ``minimum``).
  """
  return max(minimum, (int(value) // 2) * 2)


def _has_encoder_exe(name: str) -> bool:
  """Checks whether the named movie encoder executable is available.

  Args:
    name: Encoder tool name (``ffmpeg``, ``mpeg_encode``, or ``convert``).

  Returns:
    True when the system executable exists (or bundled ffmpeg for ``ffmpeg``).
  """
  if not name:
    return False
  if name == "ffmpeg":
    return bool(
      pymol.movie.find_exe("ffmpeg") or pymol3_movie.bundled_ffmpeg_path()
    )
  return bool(pymol.movie.find_exe(name))


class MovieExportDialog(QtWidgets.QDialog):
  """Redesigned Movie Export dialog matching the PyMOL+ Plugin Manager."""

  def __init__(
      self,
      parent: QtWidgets.QWidget | None,
      preselect: str | None = None,
      scheme: str | None = None,
  ) -> None:
    """Builds and populates the Movie Export dialog from PyMOL state.

    Args:
      parent: PyMOL main window owning ``cmd`` and ``initialdir``.
      preselect: Optional preselected format key (e.g., ``png`` or ``mov``).
      scheme: Optional initial theme scheme override (``dark`` or ``light``).
    """
    super().__init__(
        parent if isinstance(parent, QtWidgets.QWidget) else None
    )
    self._parent_window = parent
    """PyMOL main window object exposing ``cmd`` and ``initialdir``."""
    self._cmd = parent.cmd
    """PyMOL command API bound to the parent window."""
    self._scheme = (
        _theme.detect_color_scheme() if scheme is None else scheme
    )
    """Active Dark/Light color scheme identifier."""
    self._palette = _theme.palette_for(self._scheme)
    """Active ThemePalette tokens."""
    self._tooltip_popup = _widgets._ModernToolTip(
        self, palette=self._palette
    )
    """Translucent floating tooltip popup matching Plugin Manager."""
    self._tooltip_filter = _widgets._ModernToolTipFilter(
        self._tooltip_popup, self
    )
    """Event filter routing child widget tooltips to ``_tooltip_popup``."""

    self._cancel_event: threading.Event | None = None
    """Cancellation event for active OpenH264 background downloads."""
    self._download_thread: threading.Thread | None = None
    """Active background OpenH264 download worker thread."""
    self._download_state: dict[str, object] = {}
    """Shared progress/completion snapshot protected by ``_download_lock``."""
    self._download_lock = threading.Lock()
    """Mutex guarding ``_download_state`` between worker and poll timer."""
    self._download_timer = QtCore.QTimer(self)
    """30 ms UI poll timer updating the inline OpenH264 progress bar."""
    self._download_timer.setInterval(30)
    self._download_timer.timeout.connect(self._poll_download)
    self._export_after_download = False
    """Whether to immediately open Save As when the active download ends."""

    tmp_vp_w, tmp_vp_h = self._safe_viewport()
    self._aspect_ratio = float(tmp_vp_w) / float(max(1, tmp_vp_h))
    """Current locked width/height aspect ratio."""

    self.setObjectName("pymol3_movie_export_dialog")
    self.setWindowTitle("Export Movie")
    self.setMinimumWidth(460)

    self.format_buttons: dict[str, QtWidgets.QPushButton] = {}
    """Exclusive format pill buttons keyed by format key."""
    self.preset_buttons: dict[str, QtWidgets.QPushButton] = {}
    """Resolution preset pill buttons keyed by preset key."""

    self._build_ui()
    self._initialize_state(preselect)
    self._tooltip_filter.install_on(self)
    self.apply_theme(self._scheme)
    if scheme is None:
      _theme.connect_scheme_changed(self.apply_theme, owner=self)

  def _safe_viewport(self) -> tuple[int, int]:
    """Reads PyMOL's viewport size with a sensible fallback.

    Returns:
      ``(width, height)`` in pixels.
    """
    try:
      tmp_width, tmp_height = self._cmd.get_viewport()
      return max(16, int(tmp_width)), max(16, int(tmp_height))
    except Exception:
      return 1280, 720

  def _safe_setting_int(self, name: str, default: int) -> int:
    """Reads an integer PyMOL setting cleanly.

    Args:
      name: Setting name.
      default: Fallback integer if unavailable.

    Returns:
      Setting value or ``default``.
    """
    try:
      return int(self._cmd.get_setting_int(name))
    except Exception:
      return default

  def _movie_summary_suffix(self) -> str:
    """Builds a concise frame count and duration suffix for the format card.

    Returns:
      Summary text such as ``30 frames (1.0 s)`` or ``Current view``.
    """
    try:
      tmp_frames = int(self._cmd.count_frames())
    except Exception:
      tmp_frames = 0
    if tmp_frames <= 1:
      return "Current view (1 frame)"
    try:
      tmp_fps = float(self._cmd.get_setting_float("movie_fps"))
    except Exception:
      tmp_fps = 0.0
    if tmp_fps <= 0.0:
      tmp_fps = 30.0
    tmp_seconds = tmp_frames / tmp_fps
    return f"{tmp_frames} frames ({tmp_seconds:.1f} s)"

  def _make_section_label(self, text: str) -> QtWidgets.QLabel:
    """Creates an uppercase muted section heading label.

    Args:
      text: Section title string.

    Returns:
      Configured ``QLabel``.
    """
    tmp_label = QtWidgets.QLabel(text, self)
    tmp_label.setProperty("role", "section")
    return tmp_label

  def _make_chip_button(
      self, text: str, checkable: bool = True
  ) -> QtWidgets.QPushButton:
    """Creates a pill chip button styled identically to Plugin Manager chips.

    Args:
      text: Button label.
      checkable: Whether the chip acts as a toggle.

    Returns:
      Configured ``QPushButton``.
    """
    tmp_button = QtWidgets.QPushButton(text, self)
    tmp_button.setProperty("role", "pill_chip")
    tmp_button.setCheckable(checkable)
    tmp_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    return tmp_button

  def _build_ui(self) -> None:
    """Constructs all cards, controls, inline OpenH264 banner, and footer."""
    tmp_root = QtWidgets.QVBoxLayout(self)
    tmp_root.setContentsMargins(16, 16, 16, 16)
    tmp_root.setSpacing(12)

    tmp_root.addWidget(self._make_section_label("FORMAT"))
    self._build_format_card(tmp_root)
    self._build_openh264_card(tmp_root)
    tmp_root.addWidget(self._make_section_label("RESOLUTION & RENDERING"))
    self._build_settings_card(tmp_root)
    self._build_advanced_section(tmp_root)
    self._build_footer(tmp_root)

  def _build_format_card(self, parent_layout: QtWidgets.QVBoxLayout) -> None:
    """Builds the primary format pill-chip strip and live summary subtitle.

    Args:
      parent_layout: Parent vertical box layout.
    """
    tmp_card = QtWidgets.QFrame(self)
    tmp_card.setProperty("role", "card")
    tmp_layout = QtWidgets.QVBoxLayout(tmp_card)
    tmp_layout.setContentsMargins(12, 12, 12, 12)
    tmp_layout.setSpacing(8)

    self._format_group = QtWidgets.QButtonGroup(self)
    """Exclusive button group across primary and Advanced formats."""
    self._format_group.setExclusive(True)

    tmp_row = QtWidgets.QHBoxLayout()
    tmp_row.setSpacing(6)
    for tmp_spec in FORMAT_SPECS:
      if not tmp_spec.primary:
        continue
      tmp_button = self._make_chip_button(tmp_spec.label, checkable=True)
      tmp_button.setProperty("format_key", tmp_spec.key)
      self._format_group.addButton(tmp_button)
      self.format_buttons[tmp_spec.key] = tmp_button
      tmp_row.addWidget(tmp_button)
    tmp_row.addStretch(1)
    tmp_layout.addLayout(tmp_row)

    self.format_subtitle_label = QtWidgets.QLabel("", tmp_card)
    """Shows a format hint plus current movie frame count and duration."""
    self.format_subtitle_label.setProperty("role", "muted")
    self.format_subtitle_label.setWordWrap(True)
    tmp_layout.addWidget(self.format_subtitle_label)

    self._format_group.buttonToggled.connect(self._on_format_changed)
    parent_layout.addWidget(tmp_card)

  def _build_openh264_card(
      self, parent_layout: QtWidgets.QVBoxLayout
  ) -> None:
    """Builds the inline Cisco OpenH264 card (hidden unless needed).

    Args:
      parent_layout: Parent vertical box layout.
    """
    self.openh264_card = QtWidgets.QFrame(self)
    """Inline Cisco OpenH264 opt-in, download progress, and fallback card."""
    self.openh264_card.setObjectName("movie_openh264_card")
    self.openh264_card.setProperty("highlighted", "false")
    tmp_layout = QtWidgets.QVBoxLayout(self.openh264_card)
    tmp_layout.setContentsMargins(12, 10, 12, 10)
    tmp_layout.setSpacing(8)

    tmp_top = QtWidgets.QHBoxLayout()
    tmp_top.setSpacing(8)
    tmp_title = QtWidgets.QLabel("Cisco OpenH264", self.openh264_card)
    tmp_title_font = tmp_title.font()
    tmp_title_font.setWeight(QtGui.QFont.Weight.DemiBold)
    tmp_title.setFont(tmp_title_font)
    tmp_top.addWidget(tmp_title)

    self.openh264_status_badge = QtWidgets.QLabel("", self.openh264_card)
    """Status pill showing whether OpenH264 is ready or needs download."""
    tmp_top.addWidget(self.openh264_status_badge)
    tmp_top.addStretch(1)

    self.openh264_switch = _widgets.ToggleSwitch(
        "Use OpenH264", self.openh264_card, palette=self._palette
    )
    """Switch opting in or out of Cisco's OpenH264 download."""
    self.openh264_switch.setToolTip(pymol3_movie.OPENH264_PROMPT_TEXT)
    self.openh264_switch.clicked.connect(self._on_openh264_switch_clicked)
    tmp_top.addWidget(self.openh264_switch)
    tmp_layout.addLayout(tmp_top)

    tmp_desc = QtWidgets.QLabel(
        "Needed for H.264 MP4/MOV (~1 MB, free from Cisco; patent-covered).",
        self.openh264_card,
    )
    tmp_desc.setProperty("role", "muted")
    tmp_desc.setWordWrap(True)
    tmp_layout.addWidget(tmp_desc)

    # Inline action row shown when Export MP4/MOV needs user action.
    self.openh264_action_row = QtWidgets.QWidget(self.openh264_card)
    """Inline action buttons replacing modal OpenH264 prompt popups."""
    tmp_actions = QtWidgets.QHBoxLayout(self.openh264_action_row)
    tmp_actions.setContentsMargins(0, 2, 0, 0)
    tmp_actions.setSpacing(8)
    self.download_export_button = QtWidgets.QPushButton(
        "Download & Export", self.openh264_action_row
    )
    """Downloads OpenH264 inline and opens Save As immediately afterwards."""
    self.download_export_button.setProperty("variant", "primary")
    self.download_export_button.setCursor(
        QtCore.Qt.CursorShape.PointingHandCursor
    )
    self.download_export_button.clicked.connect(
        lambda: self._start_download(export_after=True)
    )
    self.switch_webm_button = QtWidgets.QPushButton(
        "Use WebM", self.openh264_action_row
    )
    """Switches export format to WebM (VP9) without OpenH264."""
    self.switch_webm_button.setCursor(
        QtCore.Qt.CursorShape.PointingHandCursor
    )
    self.switch_webm_button.clicked.connect(
        lambda: self._switch_format("webm")
    )
    self.switch_gif_button = QtWidgets.QPushButton(
        "Use GIF", self.openh264_action_row
    )
    """Switches export format to Animated GIF without OpenH264."""
    self.switch_gif_button.setCursor(
        QtCore.Qt.CursorShape.PointingHandCursor
    )
    self.switch_gif_button.clicked.connect(
        lambda: self._switch_format("gif")
    )
    tmp_actions.addWidget(self.download_export_button)
    tmp_actions.addWidget(self.switch_webm_button)
    tmp_actions.addWidget(self.switch_gif_button)
    tmp_actions.addStretch(1)
    self.openh264_action_row.hide()
    tmp_layout.addWidget(self.openh264_action_row)

    # Inline progress row shown while downloading from Cisco.
    self.download_row = QtWidgets.QWidget(self.openh264_card)
    """Inline pill progress bar and cancel button during download."""
    tmp_dl = QtWidgets.QHBoxLayout(self.download_row)
    tmp_dl.setContentsMargins(0, 2, 0, 0)
    tmp_dl.setSpacing(8)
    self.download_progress_bar = QtWidgets.QProgressBar(self.download_row)
    """Pill progress bar showing Cisco OpenH264 download progress."""
    self.download_progress_bar.setTextVisible(False)
    self.download_status_label = QtWidgets.QLabel(
        "Downloading...", self.download_row
    )
    """Short status label next to the download progress bar."""
    self.download_status_label.setProperty("role", "muted")
    self.download_cancel_button = QtWidgets.QPushButton(
        "Cancel", self.download_row
    )
    """Aborts an active OpenH264 download."""
    self.download_cancel_button.setCursor(
        QtCore.Qt.CursorShape.PointingHandCursor
    )
    self.download_cancel_button.clicked.connect(self._cancel_download)
    tmp_dl.addWidget(self.download_progress_bar, 1)
    tmp_dl.addWidget(self.download_status_label)
    tmp_dl.addWidget(self.download_cancel_button)
    self.download_row.hide()
    tmp_layout.addWidget(self.download_row)

    # Inline error banner when download fails.
    self.error_banner = QtWidgets.QFrame(self.openh264_card)
    """Inline error notice shown when Cisco download fails."""
    self.error_banner.setProperty("role", "notice")
    tmp_error_layout = QtWidgets.QHBoxLayout(self.error_banner)
    tmp_error_layout.setContentsMargins(10, 6, 10, 6)
    self.error_label = QtWidgets.QLabel("", self.error_banner)
    """Error message text inside ``error_banner``."""
    self.error_label.setProperty("role", "notice_text")
    self.error_label.setWordWrap(True)
    tmp_error_layout.addWidget(self.error_label, 1)
    self.error_banner.hide()
    tmp_layout.addWidget(self.error_banner)

    parent_layout.addWidget(self.openh264_card)

  def _build_settings_card(
      self, parent_layout: QtWidgets.QVBoxLayout
  ) -> None:
    """Builds resolution presets, dimension inputs, Draw/Ray, and quality.

    Args:
      parent_layout: Parent vertical box layout.
    """
    tmp_card = QtWidgets.QFrame(self)
    tmp_card.setProperty("role", "card")
    tmp_layout = QtWidgets.QVBoxLayout(tmp_card)
    tmp_layout.setContentsMargins(12, 12, 12, 12)
    tmp_layout.setSpacing(10)

    # Preset chips row
    tmp_presets = QtWidgets.QHBoxLayout()
    tmp_presets.setSpacing(6)
    for tmp_key, tmp_label, tmp_height in _PRESET_HEIGHTS:
      tmp_button = self._make_chip_button(tmp_label, checkable=False)
      tmp_button.clicked.connect(
          lambda _checked=False, h=tmp_height: self._apply_height_preset(h)
      )
      self.preset_buttons[tmp_key] = tmp_button
      tmp_presets.addWidget(tmp_button)
    tmp_vp_btn = self._make_chip_button("Viewport", checkable=False)
    tmp_vp_btn.setToolTip("Reset width and height to the PyMOL viewport size")
    tmp_vp_btn.clicked.connect(self._apply_viewport_preset)
    self.preset_buttons["viewport"] = tmp_vp_btn
    tmp_presets.addWidget(tmp_vp_btn)
    tmp_presets.addStretch(1)
    tmp_layout.addLayout(tmp_presets)

    # Dimensions + Keep ratio row
    tmp_dims = QtWidgets.QHBoxLayout()
    tmp_dims.setSpacing(8)
    self.width_spin = QtWidgets.QSpinBox(tmp_card)
    """Movie width in pixels."""
    self.width_spin.setRange(16, 9999)
    self.width_spin.setSingleStep(2)
    self.width_spin.valueChanged.connect(self._on_width_changed)

    self.height_spin = QtWidgets.QSpinBox(tmp_card)
    """Movie height in pixels."""
    self.height_spin.setRange(16, 9999)
    self.height_spin.setSingleStep(2)
    self.height_spin.valueChanged.connect(self._on_height_changed)

    tmp_times = QtWidgets.QLabel("x", tmp_card)
    tmp_times.setProperty("role", "muted")
    self.keep_ratio_checkbox = _widgets.ModernCheckBox(
        "Keep ratio", tmp_card, palette=self._palette
    )
    """When checked, editing width or height scales the other axis."""
    self.keep_ratio_checkbox.setChecked(True)
    self.keep_ratio_checkbox.toggled.connect(self._on_keep_ratio_toggled)

    tmp_dims.addWidget(QtWidgets.QLabel("Size", tmp_card))
    tmp_dims.addWidget(self.width_spin)
    tmp_dims.addWidget(tmp_times)
    tmp_dims.addWidget(self.height_spin)
    tmp_dims.addWidget(self.keep_ratio_checkbox)
    tmp_dims.addStretch(1)
    tmp_layout.addLayout(tmp_dims)

    # Render mode segmented pills
    tmp_render_row = QtWidgets.QHBoxLayout()
    tmp_render_row.setSpacing(6)
    tmp_render_row.addWidget(QtWidgets.QLabel("Render", tmp_card))
    self._render_group = QtWidgets.QButtonGroup(self)
    self._render_group.setExclusive(True)
    self.render_draw_button = self._make_chip_button(
        "Draw (fast)", checkable=True
    )
    """Selects fast OpenGL draw rendering for movie frames."""
    self.render_ray_button = self._make_chip_button(
        "Ray (high quality)", checkable=True
    )
    """Selects ray-traced rendering for movie frames."""
    self._render_group.addButton(self.render_draw_button)
    self._render_group.addButton(self.render_ray_button)
    tmp_render_row.addWidget(self.render_draw_button)
    tmp_render_row.addWidget(self.render_ray_button)
    tmp_render_row.addStretch(1)
    tmp_layout.addLayout(tmp_render_row)

    # Quality slider row (hidden for PNG/GIF/convert)
    self.quality_row = QtWidgets.QWidget(tmp_card)
    """Quality slider container hidden for lossless/GIF formats."""
    tmp_qual = QtWidgets.QHBoxLayout(self.quality_row)
    tmp_qual.setContentsMargins(0, 0, 0, 0)
    tmp_qual.setSpacing(10)
    tmp_qual.addWidget(QtWidgets.QLabel("Quality", self.quality_row))
    self.quality_slider = QtWidgets.QSlider(
        QtCore.Qt.Orientation.Horizontal, self.quality_row
    )
    """Video quality percentage slider (0..100)."""
    self.quality_slider.setRange(0, 100)
    self.quality_value_label = QtWidgets.QLabel("90%", self.quality_row)
    """Live percentage readout next to ``quality_slider``."""
    self.quality_value_label.setObjectName("movie_quality_value")
    self.quality_slider.valueChanged.connect(
        lambda val: self.quality_value_label.setText(f"{val}%")
    )
    tmp_qual.addWidget(self.quality_slider, 1)
    tmp_qual.addWidget(self.quality_value_label)
    tmp_layout.addWidget(self.quality_row)

    parent_layout.addWidget(tmp_card)

  def _build_advanced_section(
      self, parent_layout: QtWidgets.QVBoxLayout
  ) -> None:
    """Builds the collapsible Advanced disclosure row for encoders and MPG.

    Args:
      parent_layout: Parent vertical box layout.
    """
    self.advanced_toggle = QtWidgets.QToolButton(self)
    """Collapsible header button showing active encoder summary."""
    self.advanced_toggle.setObjectName("movie_advanced_toggle")
    self.advanced_toggle.setCheckable(True)
    self.advanced_toggle.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    self.advanced_toggle.toggled.connect(self._on_advanced_toggled)
    parent_layout.addWidget(self.advanced_toggle)

    self.advanced_card = QtWidgets.QFrame(self)
    """Collapsible card holding raw encoder choice and legacy MPEG-1."""
    self.advanced_card.setProperty("role", "card")
    tmp_layout = QtWidgets.QVBoxLayout(self.advanced_card)
    tmp_layout.setContentsMargins(12, 10, 12, 10)
    tmp_layout.setSpacing(8)

    tmp_enc_row = QtWidgets.QHBoxLayout()
    tmp_enc_row.setSpacing(8)
    tmp_enc_row.addWidget(QtWidgets.QLabel("Encoder", self.advanced_card))
    self.encoder_combo = QtWidgets.QComboBox(self.advanced_card)
    """Underlying encoder backend selector."""
    for tmp_enc in _ENCODER_ORDER:
      self.encoder_combo.addItem(tmp_enc)
    self.encoder_combo.currentTextChanged.connect(self._on_encoder_changed)
    tmp_enc_row.addWidget(self.encoder_combo)
    self.encoder_status_badge = QtWidgets.QLabel("", self.advanced_card)
    """Badge showing whether the selected encoder uses bundled or system bin."""
    tmp_enc_row.addWidget(self.encoder_status_badge)
    tmp_enc_row.addStretch(1)
    tmp_layout.addLayout(tmp_enc_row)

    tmp_extra_row = QtWidgets.QHBoxLayout()
    tmp_extra_row.setSpacing(8)
    tmp_extra_row.addWidget(
        QtWidgets.QLabel("More formats", self.advanced_card)
    )
    tmp_mpg = self._make_chip_button(
        _FORMAT_BY_KEY["mpg"].label, checkable=True
    )
    tmp_mpg.setProperty("format_key", "mpg")
    self._format_group.addButton(tmp_mpg)
    self.format_buttons["mpg"] = tmp_mpg
    tmp_extra_row.addWidget(tmp_mpg)
    tmp_extra_row.addStretch(1)
    tmp_layout.addLayout(tmp_extra_row)

    self.advanced_card.hide()
    parent_layout.addWidget(self.advanced_card)

  def _build_footer(self, parent_layout: QtWidgets.QVBoxLayout) -> None:
    """Builds the bottom Cancel and dynamic primary Export buttons.

    Args:
      parent_layout: Parent vertical box layout.
    """
    tmp_footer = QtWidgets.QHBoxLayout()
    tmp_footer.setSpacing(8)
    tmp_footer.addStretch(1)

    self.cancel_button = QtWidgets.QPushButton("Cancel", self)
    """Closes the dialog without exporting."""
    self.cancel_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    self.cancel_button.clicked.connect(self.reject)

    self.export_button = QtWidgets.QPushButton("Export MP4", self)
    """Primary export button labeled for the active output format."""
    self.export_button.setProperty("variant", "primary")
    self.export_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    self.export_button.setDefault(True)
    self.export_button.clicked.connect(self._on_export_clicked)

    tmp_footer.addWidget(self.cancel_button)
    tmp_footer.addWidget(self.export_button)
    parent_layout.addLayout(tmp_footer)

  def _initialize_state(self, preselect: str | None) -> None:
    """Initializes encoder, format, viewport dimensions, render, and quality.

    Args:
      preselect: Optional preselected format key (``png`` or ``mov``).
    """
    tmp_found_index = 0
    for tmp_index, tmp_name in enumerate(_ENCODER_ORDER):
      if _has_encoder_exe(tmp_name):
        tmp_found_index = tmp_index
        break
    self.encoder_combo.blockSignals(True)
    self.encoder_combo.setCurrentIndex(tmp_found_index)
    self.encoder_combo.blockSignals(False)

    tmp_enc = self.encoder_combo.currentText()
    if preselect in _FORMAT_BY_KEY:
      tmp_initial_fmt = preselect
      if preselect == "mov":
        self.encoder_combo.setCurrentIndex(0)
    elif tmp_enc == "ffmpeg":
      tmp_initial_fmt = "mp4"
    elif tmp_enc == "mpeg_encode":
      tmp_initial_fmt = "mpg"
    else:
      tmp_initial_fmt = "gif"

    self._switch_format(tmp_initial_fmt)

    tmp_quality = self._safe_setting_int("movie_quality", 90)
    self.quality_slider.setValue(max(0, min(100, tmp_quality)))
    if self._safe_setting_int("ray_trace_frames", 0):
      self.render_ray_button.setChecked(True)
    else:
      self.render_draw_button.setChecked(True)

    self._apply_viewport_preset()
    self._refresh_encoder_ui()
    self._refresh_openh264_card()
    self._refresh_advanced_toggle_text()

  def selected_format(self) -> str:
    """Returns the currently selected format key.

    Returns:
      One of ``mp4``, ``webm``, ``gif``, ``mov``, ``png``, or ``mpg``.
    """
    for tmp_key, tmp_button in self.format_buttons.items():
      if tmp_button.isChecked():
        return tmp_key
    return "mp4"

  def _switch_format(self, format_key: str) -> None:
    """Selects ``format_key`` cleanly if present.

    Args:
      format_key: Target format key.
    """
    tmp_button = self.format_buttons.get(format_key)
    if tmp_button is not None:
      tmp_button.setChecked(True)
      self._sync_format_ui()

  def _on_format_changed(
      self, _button: QtWidgets.QAbstractButton, checked: bool
  ) -> None:
    """Updates dependent UI whenever the active format chip changes.

    Args:
      _button: Toggled format chip button (unused).
      checked: True when entering checked state.
    """
    if checked:
      self._set_openh264_highlighted(False)
      self._sync_format_ui()

  def _sync_format_ui(self) -> None:
    """Updates subtitle, export CTA text, quality visibility, and OpenH264."""
    tmp_spec = _FORMAT_BY_KEY[self.selected_format()]
    tmp_summary = self._movie_summary_suffix()
    self.format_subtitle_label.setText(f"{tmp_spec.hint} · {tmp_summary}")
    self.export_button.setText(tmp_spec.button_label)
    tmp_enc = self.encoder_combo.currentText()
    self.quality_row.setVisible(tmp_spec.uses_quality and tmp_enc != "convert")
    self._refresh_openh264_card()

  def _apply_viewport_preset(self) -> None:
    """Resets width and height spinboxes to the PyMOL viewport dimensions."""
    tmp_width, tmp_height = self._safe_viewport()
    if _FORMAT_BY_KEY[self.selected_format()].requires_even:
      tmp_width = _floor_even(tmp_width, 16)
      tmp_height = _floor_even(tmp_height, 16)
    self._aspect_ratio = float(tmp_width) / float(max(1, tmp_height))
    self._set_dimensions(tmp_width, tmp_height)

  def _apply_height_preset(self, height: int) -> None:
    """Applies a standard height preset scaled to the current aspect ratio.

    Args:
      height: Target height in pixels (e.g., ``1080``, ``720``, ``480``).
    """
    tmp_vp_w, tmp_vp_h = self._safe_viewport()
    tmp_aspect = (
      float(tmp_vp_w) / float(tmp_vp_h) if tmp_vp_w and tmp_vp_h else 16.0 / 9.0
    )
    tmp_width = _round_even(min(tmp_aspect, 16.0 / 9.0) * height, 16)
    self._aspect_ratio = float(tmp_width) / float(max(1, height))
    self._set_dimensions(tmp_width, height)

  def _set_dimensions(self, width: int, height: int) -> None:
    """Writes both dimension spinboxes without recursive change signals.

    Args:
      width: Target width in pixels.
      height: Target height in pixels.
    """
    self.width_spin.blockSignals(True)
    self.height_spin.blockSignals(True)
    self.width_spin.setValue(max(16, min(9999, int(width))))
    self.height_spin.setValue(max(16, min(9999, int(height))))
    self.width_spin.blockSignals(False)
    self.height_spin.blockSignals(False)

  def _on_keep_ratio_toggled(self, checked: bool) -> None:
    """Captures the current ratio whenever aspect locking is enabled.

    Args:
      checked: True if aspect-ratio locking was just enabled.
    """
    if checked:
      self._aspect_ratio = float(self.width_spin.value()) / float(
        max(1, self.height_spin.value())
      )

  def _on_width_changed(self, new_width: int) -> None:
    """Scales height proportionally when Keep ratio is checked.

    Args:
      new_width: Updated width value in pixels.
    """
    if not self.keep_ratio_checkbox.isChecked():
      return
    tmp_raw_h = float(new_width) / max(0.01, self._aspect_ratio)
    tmp_new_h = (
      _round_even(tmp_raw_h, 16)
      if _FORMAT_BY_KEY[self.selected_format()].requires_even
      else max(16, int(round(tmp_raw_h)))
    )
    self.height_spin.blockSignals(True)
    self.height_spin.setValue(max(16, min(9999, tmp_new_h)))
    self.height_spin.blockSignals(False)

  def _on_height_changed(self, new_height: int) -> None:
    """Scales width proportionally when Keep ratio is checked.

    Args:
      new_height: Updated height value in pixels.
    """
    if not self.keep_ratio_checkbox.isChecked():
      return
    tmp_raw_w = float(new_height) * self._aspect_ratio
    tmp_new_w = (
      _round_even(tmp_raw_w, 16)
      if _FORMAT_BY_KEY[self.selected_format()].requires_even
      else max(16, int(round(tmp_raw_w)))
    )
    self.width_spin.blockSignals(True)
    self.width_spin.setValue(max(16, min(9999, tmp_new_w)))
    self.width_spin.blockSignals(False)

  def _on_advanced_toggled(self, expanded: bool) -> None:
    """Shows or hides the Advanced encoder and MPEG-1 card.

    Args:
      expanded: True when Advanced is expanded.
    """
    self.advanced_card.setVisible(expanded)
    self._refresh_advanced_toggle_text()

  def _refresh_advanced_toggle_text(self) -> None:
    """Updates the disclosure arrow and active encoder label."""
    tmp_arrow = "▾" if self.advanced_toggle.isChecked() else "▸"
    tmp_enc = self.encoder_combo.currentText()
    if tmp_enc == "ffmpeg":
      tmp_first = pymol.movie.find_exe("ffmpeg")
      tmp_bundled = pymol3_movie.bundled_ffmpeg_path()
      if tmp_first and tmp_bundled and (
          os.path.normcase(os.path.normpath(tmp_first))
          == os.path.normcase(os.path.normpath(tmp_bundled))
      ):
        tmp_source = "bundled"
      elif tmp_first:
        tmp_source = "system"
      elif tmp_bundled:
        tmp_source = "bundled"
      else:
        tmp_source = "missing"
      tmp_desc = f"ffmpeg ({tmp_source})"
      self.encoder_status_badge.setText(tmp_source.capitalize())
      tmp_variant = "accent" if tmp_source != "missing" else "danger"
    else:
      tmp_ok = _has_encoder_exe(tmp_enc)
      tmp_desc = tmp_enc
      self.encoder_status_badge.setText("Found" if tmp_ok else "Missing")
      tmp_variant = "accent" if tmp_ok else "danger"
    self.advanced_toggle.setText(f"{tmp_arrow} Advanced · Encoder: {tmp_desc}")
    self._set_widget_property(self.encoder_status_badge, "badge", tmp_variant)

  def _on_encoder_changed(self, _text: str) -> None:
    """Updates enabled formats and OpenH264 visibility for the chosen encoder.

    Args:
      _text: Newly selected encoder name (unused).
    """
    self._refresh_encoder_ui()
    self._refresh_advanced_toggle_text()
    self._sync_format_ui()

  def _refresh_encoder_ui(self) -> None:
    """Enables/disables format buttons according to the selected encoder."""
    tmp_enc = self.encoder_combo.currentText()
    tmp_supported = _ENCODER_SUPPORT.get(tmp_enc, frozenset(("png",)))
    tmp_current = self.selected_format()
    for tmp_key, tmp_button in self.format_buttons.items():
      tmp_button.setEnabled(tmp_key in tmp_supported)
    if tmp_current not in tmp_supported:
      if tmp_enc == "mpeg_encode":
        self._switch_format("mpg")
      elif tmp_enc == "convert":
        self._switch_format("gif")
      else:
        self._switch_format("png")

  def _set_widget_property(
      self, widget: QtWidgets.QWidget, name: str, value: object
  ) -> None:
    """Updates a dynamic Qt stylesheet property and repolishes ``widget``.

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

  def _set_openh264_highlighted(self, highlighted: bool) -> None:
    """Highlights the inline OpenH264 card and toggles its action buttons.

    Args:
      highlighted: True when prompting the user inline for OpenH264 action.
    """
    self._set_widget_property(
      self.openh264_card,
      "highlighted",
      "true" if highlighted else "false",
    )
    self.openh264_action_row.setVisible(highlighted)

  def _refresh_openh264_card(self) -> None:
    """Shows/hides the inline Cisco OpenH264 card and syncs its badge."""
    tmp_enc = self.encoder_combo.currentText()
    tmp_fmt = self.selected_format()
    tmp_first = pymol.movie.find_exe("ffmpeg")
    tmp_bundled = pymol3_movie.bundled_ffmpeg_path()
    tmp_needed = (
      tmp_enc == "ffmpeg"
      and tmp_fmt in ("mp4", "mov")
      and pymol3_movie.needs_openh264_option(tmp_first, tmp_bundled)
    )
    self.openh264_card.setVisible(tmp_needed)
    if not tmp_needed:
      self._set_openh264_highlighted(False)
      return

    tmp_pref = pymol3_movie.openh264_preference()
    self.openh264_switch.blockSignals(True)
    self.openh264_switch.setChecked(tmp_pref is True)
    self.openh264_switch.blockSignals(False)

    tmp_ready = (
        pymol3_movie.select_h264_encoder(tmp_first, tmp_bundled) is not None
    )
    if tmp_ready:
      self.openh264_status_badge.setText("Ready")
      self._set_widget_property(self.openh264_status_badge, "badge", "accent")
      self._set_openh264_highlighted(False)
    elif tmp_pref is False:
      self.openh264_status_badge.setText("Disabled")
      self._set_widget_property(self.openh264_status_badge, "badge", "muted")
    else:
      self.openh264_status_badge.setText("~1 MB download")
      self._set_widget_property(self.openh264_status_badge, "badge", "info")

  def _on_openh264_switch_clicked(self, checked: bool) -> None:
    """Handles clicks on the Cisco OpenH264 ToggleSwitch.

    Args:
      checked: True if toggled on; False if toggled off.
    """
    self.error_banner.hide()
    if not checked:
      self._cancel_download()
      pymol3_movie.disable_openh264()
      self._refresh_openh264_card()
      return

    tmp_first = pymol.movie.find_exe("ffmpeg")
    tmp_bundled = pymol3_movie.bundled_ffmpeg_path()
    if pymol3_movie.select_h264_encoder(None, tmp_bundled) is not None:
      pymol3_movie.set_openh264_preference(True)
      self._refresh_openh264_card()
      return
    if pymol3_movie.select_h264_encoder(tmp_first, tmp_bundled) is not None:
      pymol3_movie.set_openh264_preference(True)
      self._refresh_openh264_card()
      return
    self._start_download(export_after=False)

  def _start_download(self, *, export_after: bool) -> None:
    """Starts non-blocking Cisco OpenH264 download with inline progress.

    Args:
      export_after: Whether to open Save As once the download finishes.
    """
    if self._download_thread is not None and self._download_thread.is_alive():
      self._export_after_download = self._export_after_download or export_after
      return

    self._export_after_download = export_after
    self._cancel_event = threading.Event()
    tmp_cancel = self._cancel_event
    self.error_banner.hide()
    self.openh264_action_row.hide()
    self.download_progress_bar.setRange(0, 0)
    self.download_status_label.setText("Downloading...")
    self.download_row.show()
    self.export_button.setEnabled(False)
    self.openh264_switch.setEnabled(False)

    with self._download_lock:
      self._download_state = {
        "done": False,
        "error": None,
        "bytes": 0,
        "total": 0,
      }

    def _on_progress(done_bytes: int, total_bytes: int) -> None:
      """Receives download progress updates on the worker thread.

      Args:
        done_bytes: Downloaded byte count so far.
        total_bytes: Total archive size in bytes, or 0 if unknown.

      Raises:
        _DownloadCancelled: When user requested cancellation.
      """
      if tmp_cancel.is_set():
        raise _DownloadCancelled()
      with self._download_lock:
        self._download_state["bytes"] = done_bytes
        self._download_state["total"] = total_bytes

    def _worker() -> None:
      """Downloads Cisco's OpenH264 archive on a daemon thread."""
      try:
        pymol3_movie.enable_openh264(progress_callback=_on_progress)
      except _DownloadCancelled:
        pass
      except Exception as exception:
        with self._download_lock:
          self._download_state["error"] = exception
      finally:
        with self._download_lock:
          self._download_state["done"] = True

    self._download_thread = threading.Thread(target=_worker, daemon=True)
    self._download_thread.start()
    self._download_timer.start()

  def _cancel_download(self) -> None:
    """Signals cancellation to the active OpenH264 download worker."""
    if self._cancel_event is not None:
      self._cancel_event.set()
    self._download_timer.stop()
    if self._download_thread is not None and self._download_thread.is_alive():
      self._download_thread.join(timeout=1.0)
    self._download_thread = None
    self._export_after_download = False
    self.download_row.hide()
    self.export_button.setEnabled(True)
    self.openh264_switch.setEnabled(True)
    self._refresh_openh264_card()

  def _poll_download(self) -> None:
    """Polls OpenH264 download worker state and updates inline progress."""
    with self._download_lock:
      tmp_done = bool(self._download_state.get("done"))
      tmp_error = self._download_state.get("error")
      tmp_bytes = int(self._download_state.get("bytes", 0))
      tmp_total = int(self._download_state.get("total", 0))

    if tmp_total > 0:
      self.download_progress_bar.setRange(0, tmp_total)
      self.download_progress_bar.setValue(min(tmp_bytes, tmp_total))
      tmp_pct = int(round((min(tmp_bytes, tmp_total) / tmp_total) * 100))
      self.download_status_label.setText(f"{tmp_pct}%")
    else:
      self.download_progress_bar.setRange(0, 0)

    if not tmp_done:
      return

    self._download_timer.stop()
    self._download_thread = None
    self.download_row.hide()
    self.export_button.setEnabled(True)
    self.openh264_switch.setEnabled(True)

    if self._cancel_event is not None and self._cancel_event.is_set():
      self._refresh_openh264_card()
      return

    if tmp_error is not None:
      self._export_after_download = False
      pymol3_movie.disable_openh264()
      self.error_label.setText(f"Could not download OpenH264: {tmp_error}")
      self.error_banner.show()
      self._refresh_openh264_card()
      return

    self._refresh_openh264_card()
    if self._export_after_download:
      self._export_after_download = False
      self._open_save_dialog_and_export()

  def _on_export_clicked(self) -> None:
    """Handles primary Export button clicks without blocking modal popups."""
    tmp_fmt = self.selected_format()
    tmp_enc = self.encoder_combo.currentText()
    if tmp_fmt in ("mp4", "mov") and tmp_enc == "ffmpeg":
      tmp_first = pymol.movie.find_exe("ffmpeg")
      tmp_bundled = pymol3_movie.bundled_ffmpeg_path()
      if pymol3_movie.select_h264_encoder(tmp_first, tmp_bundled) is None:
        if pymol3_movie.needs_openh264_option(tmp_first, tmp_bundled):
          tmp_pref = pymol3_movie.openh264_preference()
          if tmp_pref is True:
            self._start_download(export_after=True)
          else:
            self._set_openh264_highlighted(True)
          return
    self._open_save_dialog_and_export()

  def _open_save_dialog_and_export(self) -> None:
    """Opens the Save As dialog and runs ``cmd.movie.produce`` or ``mpng``."""
    tmp_spec = _FORMAT_BY_KEY[self.selected_format()]
    tmp_initialdir = getattr(self._parent_window, "initialdir", "")
    tmp_fname = getSaveFileNameWithExt(
      self._parent_window,
      "Save As...",
      tmp_initialdir,
      filter=tmp_spec.file_filter,
    )
    if not tmp_fname:
      return
    if self._parent_window is not None and hasattr(
        self._parent_window, "initialdir"
    ):
      self._parent_window.initialdir = os.path.dirname(tmp_fname)

    tmp_width = self.width_spin.value()
    tmp_height = self.height_spin.value()
    tmp_ray = self.render_ray_button.isChecked()
    if tmp_spec.key == "png":
      self._cmd.mpng(
        tmp_fname,
        width=tmp_width,
        height=tmp_height,
        mode=2 if tmp_ray else 1,
        quiet=0,
        modal=-1,
      )
      return

    self._cmd.movie.produce(
      tmp_fname,
      width=tmp_width,
      height=tmp_height,
      quality=self.quality_slider.value(),
      mode="ray" if tmp_ray else "draw",
      encoder=self.encoder_combo.currentText(),
      quiet=0,
    )

  def apply_theme(self, scheme: str) -> None:
    """Applies Dark or Light Plugin Manager theme tokens across all widgets.

    Args:
      scheme: Target color scheme identifier (``dark`` or ``light``).
    """
    self._scheme = scheme
    self._palette = _theme.palette_for(scheme)
    self.setStyleSheet(_theme.build_movie_export_stylesheet(self._palette))
    self._tooltip_popup.apply_palette(self._palette)
    self.keep_ratio_checkbox.apply_palette(self._palette)
    self.openh264_switch.apply_palette(self._palette)

  def reject(self) -> None:
    """Cancels any running download cleanly before dismissing the dialog."""
    self._cancel_download()
    super().reject()

  def closeEvent(self, event: QtGui.QCloseEvent) -> None:
    """Stops active background downloads before closing.

    Args:
      event: Qt close event.
    """
    self._cancel_download()
    super().closeEvent(event)


def show_movie_export_dialog(
    parent: object, preselect: str | None = None
) -> MovieExportDialog:
  """Opens the Plugin-Manager-style Movie Export dialog for ``parent``.

  Args:
    parent: PyMOL main window instance exposing ``cmd`` and ``initialdir``.
    preselect: Optional preselected format key (``png`` or ``mov``).

  Returns:
    Displayed ``MovieExportDialog`` instance.
  """
  tmp_existing = getattr(parent, "_pymol3_movie_export_dialog", None)
  if tmp_existing is not None:
    try:
      tmp_existing.close()
    except RuntimeError:
      pass
  tmp_dialog = MovieExportDialog(
      parent if isinstance(parent, QtWidgets.QWidget) else parent,
      preselect=preselect,
  )
  if parent is not None:
    parent._pymol3_movie_export_dialog = tmp_dialog
  tmp_dialog.show()
  tmp_dialog.raise_()
  tmp_dialog.activateWindow()
  return tmp_dialog
