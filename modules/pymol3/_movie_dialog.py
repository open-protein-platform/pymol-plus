# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Plugin-Manager-style Movie Export dialog for Classic and New PyMOL+ GUIs."""

from __future__ import annotations

import dataclasses
import glob
import os
import re
import shutil
import subprocess
import sys
import threading
import time

import pymol.movie
import pymol.Qt
from pymol3 import _icons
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
    key: Short internal format key (e.g., mp4, webm, png).
    label: Pill chip text in the dialog.
    hint: Concise one-line suitability hint displayed below the chips.
    file_filter: Save-dialog file filter string.
    button_label: Primary action button label when selected.
    uses_quality: Whether PyMOL's quality slider affects output.
    requires_even: Whether dimensions must be rounded to even pixels.
  """

  key: str
  label: str
  hint: str
  file_filter: str
  button_label: str
  uses_quality: bool
  requires_even: bool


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
    label="MPEG 1",
    hint="Legacy MPEG-1 video (.mpg)",
    file_filter="MPEG 1 movie file (*.mpg *.mpeg)",
    button_label="Export MPG",
    uses_quality=True,
    requires_even=False,
  ),
)
"""All supported export formats in UI order."""

_FORMAT_BY_KEY: dict[str, FormatSpec] = {
  tmp_spec.key: tmp_spec for tmp_spec in FORMAT_SPECS
}
"""Lookup mapping from format key to FormatSpec."""


class _DownloadCancelled(Exception):
  """Raised inside the OpenH264 worker when the user cancels."""


def _round_even(value: float, minimum: int = 2) -> int:
  """Rounds a numeric pixel dimension to the nearest even integer.

  Args:
    value: Target dimension value.
    minimum: Lowest allowed even dimension.

  Returns:
    Even integer greater than or equal to minimum.
  """
  return max(minimum, int(round(value / 2.0)) * 2)


def _floor_even(value: int, minimum: int = 2) -> int:
  """Floors an integer pixel dimension down to an even number.

  Args:
    value: Raw viewport pixel count.
    minimum: Lowest allowed even dimension.

  Returns:
    Even integer less than or equal to value and at least minimum.
  """
  return max(minimum, (int(value) // 2) * 2)


def _has_encoder_exe(name: str) -> bool:
  """Checks whether the named movie encoder executable is available.

  Args:
    name: Encoder tool name (ffmpeg, mpeg_encode, or convert).

  Returns:
    True when the system executable exists (or bundled ffmpeg for ffmpeg).
  """
  if not name:
    return False
  if name == "ffmpeg":
    return bool(
      pymol.movie.find_exe("ffmpeg") or pymol3_movie.bundled_ffmpeg_path()
    )
  return bool(pymol.movie.find_exe(name))


def _format_elapsed(seconds: float) -> str:
  """Formats an elapsed duration cleanly for progress and status messages.

  Args:
    seconds: Elapsed duration in seconds.

  Returns:
    Compact duration string such as <1 s, 12 s, or 2m 05s.
  """
  if seconds < 0.5:
    return "<1 s"
  tmp_rounded = int(round(seconds))
  if tmp_rounded < 60:
    return f"{tmp_rounded} s"
  tmp_minutes, tmp_rem = divmod(tmp_rounded, 60)
  return f"{tmp_minutes}m {tmp_rem:02d}s"


def _configure_wrapped_label(label: QtWidgets.QLabel) -> QtWidgets.QLabel:
  """Configures word wrapping without inflating dialog minimum height.

  Args:
    label: QLabel instance to configure.

  Returns:
    The configured QLabel.
  """
  label.setWordWrap(True)
  label.setSizePolicy(
      QtWidgets.QSizePolicy.Policy.Preferred,
      QtWidgets.QSizePolicy.Policy.Preferred,
  )
  return label


def _ffmpeg_paths() -> tuple[str | None, str | None]:
  """Returns system ffmpeg executable (if found) and bundled ffmpeg path.

  Returns:
    Tuple of (first_ffmpeg_on_path, bundled_ffmpeg_path).
  """
  return pymol.movie.find_exe("ffmpeg"), pymol3_movie.bundled_ffmpeg_path()


def _png_frame_prefix(target_path: str) -> str:
  """Strips trailing frame digits and case-insensitive .png suffix.

  Args:
    target_path: Target PNG filename or stem chosen by the user.

  Returns:
    Base path prefix passed to PyMOL mpng frame numbering.
  """
  return re.sub(r"[0-9]*\.png$", "", target_path, flags=re.IGNORECASE)


def _frame_file_is_fresh(path: str, prev_mtime_ns: int | None) -> bool:
  """Returns True when path is a non-empty file newer than prev_mtime_ns.

  Args:
    path: Target frame file path.
    prev_mtime_ns: Mtime nanosecond snapshot taken before export, or None.

  Returns:
    True if path exists cleanly and was written after prev_mtime_ns.
  """
  if not os.path.isfile(path) or os.path.getsize(path) <= 0:
    return False
  if prev_mtime_ns is None:
    return True
  return os.stat(path).st_mtime_ns != prev_mtime_ns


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
      parent: PyMOL main window owning cmd and initialdir.
      preselect: Optional preselected format key (e.g., png or mov).
      scheme: Optional initial theme scheme override (dark or light).
    """
    super().__init__(
        parent if isinstance(parent, QtWidgets.QWidget) else None
    )
    self._parent_window = parent
    """PyMOL main window object exposing cmd and initialdir."""
    self._cmd = parent.cmd
    """PyMOL command API bound to the parent window."""
    self._scheme = (
        _theme.detect_color_scheme() if scheme is None else scheme
    )
    """Active Dark/Light color scheme identifier."""
    self._palette = _theme.palette_for(self._scheme)
    """Active ThemePalette tokens."""
    self._icon_buttons: list[
        tuple[_widgets._IconToolButton, _icons.IconDrawer, str]
    ] = []
    """Registered vector icon buttons inside this dialog."""
    self._tooltip_popup, self._tooltip_filter = (
        _widgets.install_modern_tooltips(self, self._palette)
    )
    """Translucent floating tooltip popup and child event filter."""

    self._cancel_event: threading.Event | None = None
    """Cancellation event for active OpenH264 background downloads."""
    self._download_thread: threading.Thread | None = None
    """Active background OpenH264 download worker thread."""
    self._download_state: dict[str, object] = {}
    """Shared progress/completion snapshot protected by _download_lock."""
    self._download_lock = threading.Lock()
    """Mutex guarding _download_state between worker and poll timer."""
    self._download_timer = QtCore.QTimer(self)
    """30 ms UI poll timer updating the inline OpenH264 progress bar."""
    self._download_timer.setInterval(30)
    self._download_timer.timeout.connect(self._poll_download)
    self._export_after_download = False
    """Whether to immediately open Save As when the active download ends."""
    self._openh264_error_message = ""
    """Latest inline OpenH264 download error string shown in status label."""
    self._export_active = False
    """Whether a background movie export is currently running."""
    self._export_started_at = 0.0
    """Monotonic timestamp when the current export began."""
    self._export_job: dict[str, object] = {}
    """Metadata describing the active export job for progress polling."""
    self._export_timer = QtCore.QTimer(self)
    """150 ms UI timer polling rendered frames and encoder completion."""
    self._export_timer.setInterval(150)
    self._export_timer.timeout.connect(self._poll_export_progress)

    tmp_vp_w, tmp_vp_h = self._safe_viewport()
    self._aspect_ratio = float(tmp_vp_w) / float(max(1, tmp_vp_h))
    """Current locked width/height aspect ratio."""

    self.setObjectName("pymol3_movie_export_dialog")
    self.setWindowTitle("Export Movie")
    self.setMinimumWidth(600)

    self.format_buttons: dict[str, QtWidgets.QPushButton] = {}
    """Exclusive format pill buttons keyed by format key."""
    self.preset_buttons: dict[str, QtWidgets.QPushButton] = {}
    """Resolution preset pill buttons keyed by preset key."""

    self._build_ui()
    self._initialize_state(preselect)
    self.apply_theme(self._scheme)
    if scheme is None:
      _theme.connect_scheme_changed(self.apply_theme, owner=self)

  def _safe_viewport(self) -> tuple[int, int]:
    """Reads PyMOL's viewport size with a sensible fallback.

    Returns:
      Width and height tuple in pixels.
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
      Setting value or default.
    """
    try:
      return int(self._cmd.get_setting_int(name))
    except Exception:
      return default

  def _frame_count(self) -> int:
    """Returns the movie frame count with a 1-frame minimum fallback.

    Returns:
      Number of movie frames (at least 1).
    """
    try:
      return max(1, int(self._cmd.count_frames()))
    except Exception:
      return 1

  def _movie_summary_suffix(self) -> str:
    """Builds a concise frame count and duration suffix for the format card.

    Returns:
      Summary text such as 30 frames (1.0 s) or Current view (1 frame).
    """
    tmp_frames = self._frame_count()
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

  def _export_time_hint(self) -> str:
    """Builds a concise render-time expectation caption for the active mode.

    Returns:
      Human-readable estimated export duration hint string.
    """
    tmp_frames = self._frame_count()
    if self.render_ray_button.isChecked():
      if tmp_frames <= 1:
        return "Estimated time: Ray rendering takes a few seconds for 1 frame."
      return (
          f"Estimated time: Ray rendering traces {tmp_frames} frames and may "
          "take several minutes."
      )
    if tmp_frames <= 1:
      return "Estimated time: Draw rendering takes a few seconds."
    return (
        f"Estimated time: Draw rendering is fast (typically a few seconds "
        f"for {tmp_frames} frames)."
    )

  def _initial_destination_dir(self) -> tuple[str, bool]:
    """Reads the remembered destination folder from QSettings.

    Returns:
      Tuple of (valid_dir_or_empty, missing_saved_flag).
    """
    tmp_saved = pymol3_movie.destination_dir_preference()
    if tmp_saved and os.path.isdir(tmp_saved):
      return os.path.abspath(os.path.normpath(tmp_saved)), False
    if tmp_saved:
      return "", True
    return "", False

  def _has_valid_destination(self) -> bool:
    """Returns True when destination_edit holds an existing directory.

    Returns:
      True if a valid destination directory is configured.
    """
    tmp_text = self.destination_edit.text().strip()
    return bool(tmp_text and os.path.isdir(tmp_text))

  def destination_dir(self) -> str:
    """Returns the currently selected destination folder path.

    Returns:
      Folder path string from destination_edit, or empty string if unset.
    """
    return self.destination_edit.text().strip()

  def _browse_start_dir(self) -> str:
    """Chooses the initial directory shown by the folder picker dialog.

    Returns:
      Existing directory path to open the folder dialog in.
    """
    tmp_current = self.destination_dir()
    if tmp_current and os.path.isdir(tmp_current):
      return tmp_current
    tmp_parent_dir = getattr(self._parent_window, "initialdir", "") or ""
    if tmp_parent_dir and os.path.isdir(tmp_parent_dir):
      return os.path.abspath(tmp_parent_dir)
    return os.path.expanduser("~")

  def _set_destination_dir(
      self,
      folder_path: str,
      *,
      persist: bool = True,
      missing_saved: bool = False,
  ) -> None:
    """Updates destination_edit, status badge, QSettings, and export gating.

    Args:
      folder_path: Chosen destination directory path, or empty string.
      persist: Whether to save valid folders to QSettings for next startup.
      missing_saved: True if a previously remembered path no longer exists.
    """
    tmp_text = folder_path.strip() if folder_path else ""
    if tmp_text and os.path.isdir(tmp_text):
      tmp_normalized = os.path.abspath(os.path.normpath(tmp_text))
      self.destination_edit.setText(tmp_normalized)
      self.destination_edit.setToolTip(tmp_normalized)
      if self._parent_window is not None and hasattr(
          self._parent_window, "initialdir"
      ):
        self._parent_window.initialdir = tmp_normalized
      if persist:
        pymol3_movie.set_destination_dir_preference(tmp_normalized)
      self.destination_status_badge.setText("Ready")
      _widgets.set_widget_property(
          self.destination_status_badge, "badge", "accent"
      )
      self.destination_hint_label.setText(
          "Saved for next start. Click the folder icon to change or open "
          "folder icon to view files."
      )
    else:
      self.destination_edit.clear()
      self.destination_edit.setToolTip("")
      self.destination_status_badge.setText("Required")
      _widgets.set_widget_property(
          self.destination_status_badge, "badge", "info"
      )
      if missing_saved or bool(tmp_text):
        self.destination_hint_label.setText(
            "Saved folder no longer exists. Click the folder icon to choose "
            "a new destination."
        )
      else:
        self.destination_hint_label.setText(
            "Click the folder icon to choose where exported movies are saved."
        )
    self._refresh_export_enabled()
    if hasattr(self, "download_export_button"):
      self._refresh_openh264_card()

  def _make_section_label(self, text: str) -> QtWidgets.QLabel:
    """Creates an uppercase muted section heading label.

    Args:
      text: Section title string.

    Returns:
      Configured QLabel.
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
      Configured QPushButton.
    """
    tmp_button = QtWidgets.QPushButton(text, self)
    tmp_button.setProperty("role", "pill_chip")
    tmp_button.setCheckable(checkable)
    tmp_button.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
    return tmp_button

  def _build_ui(self) -> None:
    """Constructs scrollable cards above a pinned footer."""
    tmp_root = QtWidgets.QVBoxLayout(self)
    tmp_root.setContentsMargins(16, 16, 16, 16)
    tmp_root.setSpacing(12)

    tmp_scroll = QtWidgets.QScrollArea(self)
    tmp_scroll.setObjectName("movie_scroll_area")
    tmp_scroll.setWidgetResizable(True)
    tmp_scroll.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
    tmp_scroll.setHorizontalScrollBarPolicy(
        QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    )
    tmp_scroll_vp = tmp_scroll.viewport()
    if tmp_scroll_vp is not None:
      tmp_scroll_vp.setAutoFillBackground(False)

    self._scroll_contents = QtWidgets.QWidget(tmp_scroll)
    """Container widget holding all cards inside the scroll area."""
    self._scroll_contents.setObjectName("movie_scroll_contents")
    tmp_body = QtWidgets.QVBoxLayout(self._scroll_contents)
    tmp_body.setContentsMargins(0, 0, 2, 0)
    tmp_body.setSpacing(10)

    tmp_body.addWidget(self._make_section_label("FORMAT"))
    self._build_format_card(tmp_body)
    self._build_openh264_card(tmp_body)
    tmp_body.addWidget(
        self._make_section_label("RESOLUTION, RENDERING & ENCODER")
    )
    self._build_settings_card(tmp_body)
    tmp_body.addWidget(self._make_section_label("DESTINATION"))
    self._build_destination_card(tmp_body)
    tmp_body.addStretch(1)

    tmp_scroll.setWidget(self._scroll_contents)
    tmp_root.addWidget(tmp_scroll, 1)
    self._build_footer(tmp_root)

  def sizeHint(self) -> QtCore.QSize:
    """Returns full content height when it fits, bounded cleanly on 720p.

    Returns:
      Recommended dialog QSize fitted within screen height.
    """
    tmp_base = super().sizeHint()
    if not hasattr(self, "_scroll_contents"):
      return tmp_base
    tmp_ideal_w = max(620, tmp_base.width())
    tmp_ideal_h = self._scroll_contents.sizeHint().height() + 92
    tmp_screen = QtWidgets.QApplication.primaryScreen()
    if tmp_screen is not None:
      tmp_avail_h = tmp_screen.availableGeometry().height() - 64
      if tmp_avail_h > 200:
        tmp_ideal_h = min(tmp_ideal_h, tmp_avail_h)
    return QtCore.QSize(tmp_ideal_w, tmp_ideal_h)

  def _build_format_card(self, parent_layout: QtWidgets.QVBoxLayout) -> None:
    """Builds the format pill-chip strip and live summary subtitle.

    Args:
      parent_layout: Parent vertical box layout.
    """
    tmp_card = QtWidgets.QFrame(self)
    tmp_card.setProperty("role", "card")
    tmp_layout = QtWidgets.QVBoxLayout(tmp_card)
    tmp_layout.setContentsMargins(12, 12, 12, 12)
    tmp_layout.setSpacing(8)

    self._format_group = QtWidgets.QButtonGroup(self)
    """Exclusive button group across all export formats."""
    self._format_group.setExclusive(True)

    tmp_row = QtWidgets.QHBoxLayout()
    tmp_row.setSpacing(6)
    for tmp_spec in FORMAT_SPECS:
      tmp_button = self._make_chip_button(tmp_spec.label, checkable=True)
      tmp_button.setProperty("format_key", tmp_spec.key)
      tmp_button.setToolTip(tmp_spec.hint)
      self._format_group.addButton(tmp_button)
      self.format_buttons[tmp_spec.key] = tmp_button
      tmp_row.addWidget(tmp_button)
    tmp_row.addStretch(1)
    tmp_layout.addLayout(tmp_row)

    self.format_subtitle_label = _configure_wrapped_label(
        QtWidgets.QLabel("", tmp_card)
    )
    """Shows a format hint plus current movie frame count and duration."""
    self.format_subtitle_label.setProperty("role", "muted")
    tmp_layout.addWidget(self.format_subtitle_label)

    self._format_group.buttonToggled.connect(self._on_format_changed)
    parent_layout.addWidget(tmp_card)

  def _build_openh264_card(
      self, parent_layout: QtWidgets.QVBoxLayout
  ) -> None:
    """Builds the constant-layout inline Cisco OpenH264 card.

    Args:
      parent_layout: Parent vertical box layout.
    """
    self.openh264_card = QtWidgets.QFrame(self)
    """Inline Cisco OpenH264 opt-in, download progress, and fallback card."""
    self.openh264_card.setObjectName("movie_openh264_card")
    self.openh264_card.setProperty("highlighted", "false")
    self.openh264_card.setProperty("inactive", "false")
    tmp_layout = QtWidgets.QVBoxLayout(self.openh264_card)
    tmp_layout.setContentsMargins(12, 10, 12, 10)
    tmp_layout.setSpacing(8)

    tmp_top = QtWidgets.QHBoxLayout()
    tmp_top.setSpacing(8)
    self.openh264_title_label = QtWidgets.QLabel(
        "Cisco OpenH264", self.openh264_card
    )
    """Title label inside the OpenH264 card."""
    tmp_title_font = self.openh264_title_label.font()
    tmp_title_font.setWeight(QtGui.QFont.Weight.DemiBold)
    self.openh264_title_label.setFont(tmp_title_font)
    tmp_top.addWidget(self.openh264_title_label)

    self.openh264_status_badge = QtWidgets.QLabel("", self.openh264_card)
    """Status pill showing whether OpenH264 is ready, needed, or inactive."""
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

    self.openh264_desc_label = _configure_wrapped_label(
        QtWidgets.QLabel("", self.openh264_card)
    )
    """Explanatory description showing why OpenH264 is active or inactive."""
    self.openh264_desc_label.setProperty("role", "muted")
    tmp_layout.addWidget(self.openh264_desc_label)

    # Always-visible inline action row using enable/disable states.
    self.openh264_action_row = QtWidgets.QWidget(self.openh264_card)
    """Always-visible action bar replacing modal OpenH264 prompt popups."""
    tmp_actions = QtWidgets.QHBoxLayout(self.openh264_action_row)
    tmp_actions.setContentsMargins(0, 2, 0, 0)
    tmp_actions.setSpacing(8)
    self.download_export_button = QtWidgets.QPushButton(
        "Download && Export", self.openh264_action_row
    )
    """Downloads OpenH264 inline and opens Save As immediately afterwards."""
    self.download_export_button.setProperty("variant", "primary")
    self.download_export_button.setCursor(
        QtCore.Qt.CursorShape.PointingHandCursor
    )
    self.download_export_button.clicked.connect(
        self._on_download_export_clicked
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
    self.download_cancel_button = QtWidgets.QPushButton(
        "Cancel download", self.openh264_action_row
    )
    """Aborts an active OpenH264 download."""
    self.download_cancel_button.setCursor(
        QtCore.Qt.CursorShape.PointingHandCursor
    )
    self.download_cancel_button.clicked.connect(self._cancel_download)
    tmp_actions.addWidget(self.download_export_button)
    tmp_actions.addWidget(self.switch_webm_button)
    tmp_actions.addWidget(self.switch_gif_button)
    tmp_actions.addStretch(1)
    tmp_actions.addWidget(self.download_cancel_button)
    tmp_layout.addWidget(self.openh264_action_row)

    # Always-visible inline progress bar and status label.
    self.download_row = QtWidgets.QWidget(self.openh264_card)
    """Always-visible progress track and status text for OpenH264."""
    tmp_dl = QtWidgets.QHBoxLayout(self.download_row)
    tmp_dl.setContentsMargins(0, 2, 0, 0)
    tmp_dl.setSpacing(10)
    self.download_progress_bar = QtWidgets.QProgressBar(self.download_row)
    """Pill progress bar showing Cisco OpenH264 download progress."""
    self.download_progress_bar.setTextVisible(False)
    self.download_progress_bar.setRange(0, 100)
    self.download_progress_bar.setValue(0)
    self.download_status_label = QtWidgets.QLabel(
        "Not downloaded", self.download_row
    )
    """Short status or error text beside the OpenH264 progress bar."""
    self.download_status_label.setObjectName("movie_download_status")
    self.download_status_label.setProperty("role", "muted")
    self.download_status_label.setProperty("state", "idle")
    self.download_status_label.setWordWrap(True)
    self.download_status_label.setMaximumWidth(280)
    tmp_dl.addWidget(self.download_progress_bar, 1)
    tmp_dl.addWidget(self.download_status_label)
    tmp_layout.addWidget(self.download_row)

    parent_layout.addWidget(self.openh264_card)

  def _build_settings_card(
      self, parent_layout: QtWidgets.QVBoxLayout
  ) -> None:
    """Builds resolution presets, size, render, quality, and encoder rows.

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

    # Dimensions + Keep ratio row using ModernSpinBox
    tmp_dims = QtWidgets.QHBoxLayout()
    tmp_dims.setSpacing(8)
    self.width_spin = _widgets.ModernSpinBox(tmp_card, palette=self._palette)
    """Movie width in pixels."""
    self.width_spin.setRange(16, 9998)
    self.width_spin.setSingleStep(2)
    self.width_spin.setMinimumWidth(92)
    self.width_spin.valueChanged.connect(self._on_width_changed)

    self.height_spin = _widgets.ModernSpinBox(tmp_card, palette=self._palette)
    """Movie height in pixels."""
    self.height_spin.setRange(16, 9998)
    self.height_spin.setSingleStep(2)
    self.height_spin.setMinimumWidth(92)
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
    self._render_group.buttonToggled.connect(self._on_render_mode_changed)
    tmp_render_row.addWidget(self.render_draw_button)
    tmp_render_row.addWidget(self.render_ray_button)
    tmp_render_row.addStretch(1)
    tmp_layout.addLayout(tmp_render_row)

    # Always-visible Quality slider row (enabled/disabled by format)
    self.quality_row = QtWidgets.QWidget(tmp_card)
    """Quality slider container enabled when the format supports quality."""
    tmp_qual_col = QtWidgets.QVBoxLayout(self.quality_row)
    tmp_qual_col.setContentsMargins(0, 0, 0, 0)
    tmp_qual_col.setSpacing(6)
    tmp_qual = QtWidgets.QHBoxLayout()
    tmp_qual.setContentsMargins(0, 0, 0, 0)
    tmp_qual.setSpacing(10)
    self.quality_label = QtWidgets.QLabel("Quality", self.quality_row)
    """Quality label paired with quality_slider."""
    self.quality_slider = QtWidgets.QSlider(
        QtCore.Qt.Orientation.Horizontal, self.quality_row
    )
    """Video quality percentage slider (0..100)."""
    self.quality_slider.setRange(0, 100)
    self.quality_value_label = QtWidgets.QLabel("90%", self.quality_row)
    """Live percentage readout next to quality_slider."""
    self.quality_value_label.setObjectName("movie_quality_value")
    self.quality_slider.valueChanged.connect(
        lambda val: self.quality_value_label.setText(f"{val}%")
    )
    tmp_qual.addWidget(self.quality_label)
    tmp_qual.addWidget(self.quality_slider, 1)
    tmp_qual.addWidget(self.quality_value_label)
    tmp_qual_col.addLayout(tmp_qual)
    self.quality_hint_label = _configure_wrapped_label(
        QtWidgets.QLabel(
            "0% = smallest file · 90% = recommended · 100% = highest detail",
            self.quality_row,
        )
    )
    """Explains how quality percent maps file size vs. visual detail."""
    self.quality_hint_label.setProperty("role", "muted")
    self.quality_hint_label.setMinimumHeight(20)
    tmp_qual_col.addWidget(self.quality_hint_label)
    tmp_layout.addWidget(self.quality_row)

    # Always-visible modern Encoder dropdown row
    tmp_enc_row = QtWidgets.QHBoxLayout()
    tmp_enc_row.setSpacing(8)
    tmp_enc_row.addWidget(QtWidgets.QLabel("Encoder", tmp_card))
    self.encoder_combo = _widgets.ModernComboBox(
        tmp_card, palette=self._palette
    )
    """Underlying encoder backend selector."""
    self.encoder_combo.setMinimumWidth(148)
    for tmp_enc in _ENCODER_ORDER:
      self.encoder_combo.addItem(tmp_enc)
    self.encoder_combo.currentTextChanged.connect(self._on_encoder_changed)
    tmp_enc_row.addWidget(self.encoder_combo)
    self.encoder_status_badge = QtWidgets.QLabel("", tmp_card)
    """Badge showing whether the selected encoder uses bundled or system bin."""
    tmp_enc_row.addWidget(self.encoder_status_badge)
    tmp_enc_row.addStretch(1)
    tmp_layout.addLayout(tmp_enc_row)

    parent_layout.addWidget(tmp_card)

  def _build_destination_card(
      self, parent_layout: QtWidgets.QVBoxLayout
  ) -> None:
    """Builds the Destination folder card with to-do status and actions.

    Args:
      parent_layout: Parent vertical box layout.
    """
    tmp_card = QtWidgets.QFrame(self)
    tmp_card.setProperty("role", "card")
    tmp_layout = QtWidgets.QVBoxLayout(tmp_card)
    tmp_layout.setContentsMargins(12, 10, 12, 10)
    tmp_layout.setSpacing(6)

    tmp_header = QtWidgets.QHBoxLayout()
    tmp_header.setSpacing(8)
    tmp_title = QtWidgets.QLabel("Destination folder", tmp_card)
    tmp_title_font = tmp_title.font()
    tmp_title_font.setWeight(QtGui.QFont.Weight.DemiBold)
    tmp_title.setFont(tmp_title_font)
    tmp_header.addWidget(tmp_title)
    self.destination_status_badge = QtWidgets.QLabel("Required", tmp_card)
    """Status pill showing whether a destination folder is configured."""
    tmp_header.addWidget(self.destination_status_badge)
    tmp_header.addStretch(1)
    tmp_layout.addLayout(tmp_header)

    tmp_row, self.destination_edit, self.browse_folder_button = (
        _widgets._make_location_row(tmp_card, self._palette, self._icon_buttons)
    )
    """Read-only destination path field and Browse folder button."""
    self.destination_edit.setPlaceholderText(
        "Choose a destination folder before exporting..."
    )
    self.browse_folder_button.setToolTip("Browse destination folder")
    self.browse_folder_button.setAccessibleName("Browse destination folder")
    self.browse_folder_button.clicked.connect(self._browse_destination_folder)

    self.open_folder_button = _widgets._make_icon_button(
        tmp_card,
        _icons.draw_external_link,
        "Open destination folder",
        self._palette,
        self._icon_buttons,
    )
    """Opens the active destination folder in the OS file manager."""
    self.open_folder_button.clicked.connect(self._open_destination_folder)
    tmp_row.addWidget(self.open_folder_button)
    tmp_layout.addLayout(tmp_row)

    self.destination_hint_label = _configure_wrapped_label(
        QtWidgets.QLabel("", tmp_card)
    )
    """Guidance caption showing first-run step or saved folder actions."""
    self.destination_hint_label.setProperty("role", "muted")
    tmp_layout.addWidget(self.destination_hint_label)

    self.export_status_label = _configure_wrapped_label(
        QtWidgets.QLabel("", tmp_card)
    )
    """Estimated export duration or live rendering/encoding status text."""
    self.export_status_label.setObjectName("movie_export_status")
    self.export_status_label.setProperty("role", "muted")
    self.export_status_label.setProperty("state", "idle")
    tmp_layout.addWidget(self.export_status_label)

    self.export_progress_bar = QtWidgets.QProgressBar(tmp_card)
    """Progress bar active while rendering frames and encoding the movie."""
    self.export_progress_bar.setTextVisible(False)
    self.export_progress_bar.setRange(0, 100)
    self.export_progress_bar.setValue(0)
    self.export_progress_bar.setEnabled(False)
    tmp_layout.addWidget(self.export_progress_bar)
    parent_layout.addWidget(tmp_card)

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
    """Initializes encoder, format, destination, viewport, render, quality.

    Args:
      preselect: Optional preselected format key (png or mov).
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
        self.encoder_combo.blockSignals(True)
        self.encoder_combo.setCurrentIndex(0)
        self.encoder_combo.blockSignals(False)
    elif tmp_enc == "ffmpeg":
      tmp_initial_fmt = "mp4"
    elif tmp_enc == "mpeg_encode":
      tmp_initial_fmt = "mpg"
    else:
      tmp_initial_fmt = "gif"

    tmp_saved_dir, tmp_missing_saved = self._initial_destination_dir()
    self._set_destination_dir(
        tmp_saved_dir, persist=False, missing_saved=tmp_missing_saved
    )
    self._switch_format(tmp_initial_fmt)

    tmp_quality = self._safe_setting_int("movie_quality", 90)
    self.quality_slider.setValue(max(0, min(100, tmp_quality)))
    if self._safe_setting_int("ray_trace_frames", 0):
      self.render_ray_button.setChecked(True)
    else:
      self.render_draw_button.setChecked(True)

    self._apply_viewport_preset()
    self._refresh_encoder_ui()
    self._refresh_encoder_badge()
    self._refresh_openh264_card()
    self._refresh_export_status_idle()

  def selected_format(self) -> str:
    """Returns the currently selected format key.

    Returns:
      One of mp4, webm, gif, mov, png, or mpg.
    """
    for tmp_key, tmp_button in self.format_buttons.items():
      if tmp_button.isChecked():
        return tmp_key
    return "mp4"

  def _switch_format(self, format_key: str) -> None:
    """Selects format_key cleanly if present.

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
    """Updates subtitle, export CTA text, even size, quality, OpenH264."""
    tmp_spec = _FORMAT_BY_KEY[self.selected_format()]
    tmp_summary = self._movie_summary_suffix()
    self.format_subtitle_label.setText(f"{tmp_spec.hint} · {tmp_summary}")
    if not self._export_active:
      self.export_button.setText(tmp_spec.button_label)
    if tmp_spec.requires_even:
      tmp_width = self.width_spin.value()
      tmp_height = self.height_spin.value()
      if (tmp_width % 2) or (tmp_height % 2):
        self._set_dimensions(
            _floor_even(tmp_width, 16), _floor_even(tmp_height, 16)
        )
    tmp_enc = self.encoder_combo.currentText()
    self.quality_row.setEnabled(tmp_spec.uses_quality and tmp_enc != "convert")
    self._refresh_openh264_card()

  def _on_render_mode_changed(
      self, _button: QtWidgets.QAbstractButton, checked: bool
  ) -> None:
    """Refreshes the estimated export duration hint when Render toggles.

    Args:
      _button: Toggled render pill button (unused).
      checked: True when entering checked state.
    """
    if checked:
      self._refresh_export_status_idle()

  def _set_export_status(self, text: str, state: str = "idle") -> None:
    """Updates the export status label text and semantic styling state.

    Args:
      text: Export estimate, progress, completion, or error text.
      state: Semantic state (idle, active, ready, or error).
    """
    self.export_status_label.setText(text)
    _widgets.set_widget_property(self.export_status_label, "state", state)

  def _refresh_export_status_idle(self) -> None:
    """Shows the render-time expectation caption when no export is running."""
    if self._export_active:
      return
    self.export_progress_bar.setRange(0, 100)
    self.export_progress_bar.setValue(0)
    self.export_progress_bar.setEnabled(False)
    self._set_export_status(self._export_time_hint(), "idle")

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
      height: Target height in pixels (e.g., 1080, 720, 480).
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
    self.width_spin.setValue(max(16, min(9998, int(width))))
    self.height_spin.setValue(max(16, min(9998, int(height))))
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
    self.height_spin.setValue(max(16, min(9998, tmp_new_h)))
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
    self.width_spin.setValue(max(16, min(9998, tmp_new_w)))
    self.width_spin.blockSignals(False)

  def _refresh_encoder_badge(self) -> None:
    """Updates the status badge beside the encoder dropdown."""
    tmp_enc = self.encoder_combo.currentText()
    if tmp_enc == "ffmpeg":
      tmp_first, tmp_bundled = _ffmpeg_paths()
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
      self.encoder_status_badge.setText(tmp_source.capitalize())
      tmp_variant = "accent" if tmp_source != "missing" else "danger"
    else:
      tmp_ok = _has_encoder_exe(tmp_enc)
      self.encoder_status_badge.setText("Found" if tmp_ok else "Missing")
      tmp_variant = "accent" if tmp_ok else "danger"
    _widgets.set_widget_property(
        self.encoder_status_badge, "badge", tmp_variant
    )

  def _on_encoder_changed(self, _text: str) -> None:
    """Updates enabled formats and OpenH264 state for the chosen encoder.

    Args:
      _text: Newly selected encoder name (unused).
    """
    self._refresh_encoder_ui()
    self._refresh_encoder_badge()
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

  def _set_openh264_highlighted(self, highlighted: bool) -> None:
    """Highlights the inline OpenH264 card when prompting the user inline.

    Args:
      highlighted: True when prompting the user inline for OpenH264 action.
    """
    _widgets.set_widget_property(
        self.openh264_card,
        "highlighted",
        "true" if highlighted else "false",
    )

  def _set_download_status(self, text: str, state: str = "idle") -> None:
    """Updates the steady OpenH264 download status text and state styling.

    Args:
      text: Short status text to show beside the progress bar.
      state: Semantic state (idle, active, ready, error).
    """
    self.download_status_label.setText(text)
    self.download_status_label.setToolTip(text)
    _widgets.set_widget_property(self.download_status_label, "state", state)

  def _is_downloading(self) -> bool:
    """Returns True while an OpenH264 background download is active.

    Returns:
      True when the download worker thread is alive.
    """
    return (
        self._download_thread is not None and self._download_thread.is_alive()
    )

  def _refresh_export_enabled(self) -> None:
    """Enables or disables Export and Open Folder from destination and state."""
    tmp_has_dest = self._has_valid_destination()
    tmp_downloading = self._is_downloading()
    tmp_fmt = self.selected_format()
    tmp_enc = self.encoder_combo.currentText()
    tmp_encoder_ok = tmp_fmt == "png" or _has_encoder_exe(tmp_enc)

    self.open_folder_button.setEnabled(tmp_has_dest)
    self.open_folder_button.setToolTip(
        "Open destination folder"
        if tmp_has_dest
        else "Choose a destination folder first"
    )
    tmp_can_export = (
        tmp_has_dest
        and tmp_encoder_ok
        and not tmp_downloading
        and not self._export_active
    )
    self.export_button.setEnabled(tmp_can_export)
    if self._export_active:
      self.export_button.setText("Exporting...")
      self.export_button.setToolTip("Export is currently running")
    else:
      self.export_button.setText(_FORMAT_BY_KEY[tmp_fmt].button_label)
      if not tmp_has_dest:
        self.export_button.setToolTip(
            "Choose a destination folder before exporting"
        )
      elif not tmp_encoder_ok:
        self.export_button.setToolTip(
            f"Selected encoder ({tmp_enc}) was not found"
        )
      elif tmp_downloading:
        self.export_button.setToolTip(
            "Waiting for Cisco OpenH264 download to finish"
        )
      else:
        self.export_button.setToolTip("")

  def _refresh_openh264_card(self) -> None:
    """Updates steady enabled/disabled states and labels in OpenH264 card."""
    tmp_enc = self.encoder_combo.currentText()
    tmp_spec = _FORMAT_BY_KEY[self.selected_format()]
    tmp_first, tmp_bundled = _ffmpeg_paths()
    tmp_needed = (
      tmp_enc == "ffmpeg"
      and tmp_spec.key in ("mp4", "mov")
      and pymol3_movie.needs_openh264_option(tmp_first, tmp_bundled)
    )
    tmp_downloading = self._is_downloading()
    tmp_has_dest = self._has_valid_destination()

    _widgets.set_widget_property(
        self.openh264_card, "inactive", "false" if tmp_needed else "true"
    )
    self.openh264_title_label.setEnabled(tmp_needed)
    self.openh264_desc_label.setEnabled(tmp_needed)
    self.openh264_switch.setEnabled(tmp_needed and not tmp_downloading)
    self.download_progress_bar.setEnabled(tmp_downloading)
    self.download_cancel_button.setEnabled(tmp_downloading)
    self._refresh_export_enabled()

    if not tmp_needed:
      self._set_openh264_highlighted(False)
      self.openh264_switch.blockSignals(True)
      self.openh264_switch.setChecked(False)
      self.openh264_switch.blockSignals(False)
      self.openh264_status_badge.setText("Not needed")
      _widgets.set_widget_property(
          self.openh264_status_badge, "badge", "muted"
      )
      if tmp_enc != "ffmpeg":
        self.openh264_desc_label.setText(
            f"Only used when Encoder is set to ffmpeg (current: {tmp_enc})."
        )
      elif tmp_spec.key in ("mp4", "mov"):
        self.openh264_desc_label.setText(
            "System H.264 encoder is available; no download required."
        )
      else:
        self.openh264_desc_label.setText(
            f"Not needed for {tmp_spec.label}."
        )
      self.download_export_button.setEnabled(False)
      self.download_export_button.setToolTip("")
      self.switch_webm_button.setEnabled(False)
      self.switch_gif_button.setEnabled(False)
      self.download_progress_bar.setRange(0, 100)
      self.download_progress_bar.setValue(0)
      self._openh264_error_message = ""
      self._set_download_status("Inactive", "idle")
      return

    self.openh264_desc_label.setText(
        "Needed for H.264 MP4/MOV (~1 MB, free from Cisco; patent-covered)."
    )
    tmp_pref = pymol3_movie.openh264_preference()
    tmp_cached = pymol3_movie.cached_openh264_path()
    tmp_ready = (
        pymol3_movie.select_h264_encoder(tmp_first, tmp_bundled) is not None
    )
    self.openh264_switch.blockSignals(True)
    self.openh264_switch.setChecked(tmp_ready or tmp_pref is True)
    self.openh264_switch.blockSignals(False)

    self.download_export_button.setText(
        "Enable && Export" if tmp_cached is not None else "Download && Export"
    )
    self.download_export_button.setEnabled(
        tmp_has_dest
        and not tmp_ready
        and not tmp_downloading
        and not self._export_active
    )
    self.download_export_button.setToolTip(
        ""
        if tmp_has_dest or tmp_ready
        else "Choose a destination folder first"
    )
    self.switch_webm_button.setEnabled(not tmp_ready and not tmp_downloading)
    self.switch_gif_button.setEnabled(not tmp_ready and not tmp_downloading)

    if tmp_ready:
      self.openh264_status_badge.setText("Ready")
      _widgets.set_widget_property(
          self.openh264_status_badge, "badge", "accent"
      )
      self._set_openh264_highlighted(False)
      if not tmp_downloading:
        self.download_progress_bar.setEnabled(True)
        self.download_progress_bar.setRange(0, 100)
        self.download_progress_bar.setValue(100)
        self._set_download_status("Downloaded", "ready")
    elif tmp_pref is False:
      self.openh264_status_badge.setText("Disabled")
      _widgets.set_widget_property(
          self.openh264_status_badge, "badge", "muted"
      )
      if not tmp_downloading and not self._openh264_error_message:
        self.download_progress_bar.setEnabled(False)
        self.download_progress_bar.setRange(0, 100)
        self.download_progress_bar.setValue(0)
        self._set_download_status(
            "Cached (disabled)" if tmp_cached is not None else "Not downloaded",
            "idle",
        )
    else:
      self.openh264_status_badge.setText("~1 MB download")
      _widgets.set_widget_property(self.openh264_status_badge, "badge", "info")
      if not tmp_downloading and not self._openh264_error_message:
        self.download_progress_bar.setEnabled(False)
        self.download_progress_bar.setRange(0, 100)
        self.download_progress_bar.setValue(0)
        self._set_download_status("Not downloaded", "idle")

  def _on_openh264_switch_clicked(self, checked: bool) -> None:
    """Handles clicks on the Cisco OpenH264 ToggleSwitch.

    Args:
      checked: True if toggled on; False if toggled off.
    """
    self._openh264_error_message = ""
    if not checked:
      self._cancel_download()
      pymol3_movie.disable_openh264()
      self._refresh_openh264_card()
      return

    if pymol3_movie.cached_openh264_path() is not None:
      pymol3_movie.set_openh264_preference(True)
      self._refresh_openh264_card()
      return
    tmp_first, tmp_bundled = _ffmpeg_paths()
    if pymol3_movie.select_h264_encoder(None, tmp_bundled) is not None:
      pymol3_movie.set_openh264_preference(True)
      self._refresh_openh264_card()
      return
    if pymol3_movie.select_h264_encoder(tmp_first, tmp_bundled) is not None:
      pymol3_movie.set_openh264_preference(True)
      self._refresh_openh264_card()
      return
    self._start_download(export_after=False)

  def _on_download_export_clicked(self) -> None:
    """Enables cached OpenH264 or downloads it, then opens Save As."""
    if pymol3_movie.cached_openh264_path() is not None:
      pymol3_movie.set_openh264_preference(True)
      self._refresh_openh264_card()
      self._open_save_dialog_and_export()
      return
    self._start_download(export_after=True)

  def _start_download(self, *, export_after: bool) -> None:
    """Starts non-blocking Cisco OpenH264 download with inline progress.

    Args:
      export_after: Whether to open Save As once the download finishes.
    """
    if self._is_downloading():
      self._export_after_download = self._export_after_download or export_after
      return

    self._export_after_download = export_after
    self._openh264_error_message = ""
    self._cancel_event = threading.Event()
    tmp_cancel = self._cancel_event

    tmp_state: dict[str, object] = {
      "done": False,
      "error": None,
      "bytes": 0,
      "total": 0,
    }
    with self._download_lock:
      self._download_state = tmp_state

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
        tmp_state["bytes"] = done_bytes
        tmp_state["total"] = total_bytes

    def _worker() -> None:
      """Downloads Cisco's OpenH264 archive on a daemon thread."""
      try:
        pymol3_movie.enable_openh264(progress_callback=_on_progress)
      except _DownloadCancelled:
        pass
      except Exception as exception:
        with self._download_lock:
          tmp_state["error"] = exception
      finally:
        with self._download_lock:
          tmp_state["done"] = True

    self._download_thread = threading.Thread(target=_worker, daemon=True)
    self._download_thread.start()
    self.download_progress_bar.setRange(0, 0)
    self._set_download_status("Downloading...", "active")
    self._refresh_openh264_card()
    self._download_timer.start()

  def _cancel_download(self) -> None:
    """Signals cancellation to the active OpenH264 download worker."""
    if self._cancel_event is not None:
      self._cancel_event.set()
    self._download_timer.stop()
    self._download_thread = None
    self._export_after_download = False
    self._refresh_openh264_card()

  def _poll_download(self) -> None:
    """Polls OpenH264 download worker state and updates inline progress."""
    if self._cancel_event is not None and self._cancel_event.is_set():
      self._download_timer.stop()
      self._download_thread = None
      self._refresh_openh264_card()
      return

    with self._download_lock:
      tmp_state = self._download_state
      tmp_done = bool(tmp_state.get("done"))
      tmp_error = tmp_state.get("error")
      tmp_bytes = int(tmp_state.get("bytes", 0))
      tmp_total = int(tmp_state.get("total", 0))

    if tmp_total > 0:
      self.download_progress_bar.setRange(0, tmp_total)
      self.download_progress_bar.setValue(min(tmp_bytes, tmp_total))
      tmp_pct = int(round((min(tmp_bytes, tmp_total) / tmp_total) * 100))
      self._set_download_status(f"{tmp_pct}%", "active")
    else:
      self.download_progress_bar.setRange(0, 0)

    if not tmp_done:
      return

    self._download_timer.stop()
    self._download_thread = None

    if self._cancel_event is not None and self._cancel_event.is_set():
      self._refresh_openh264_card()
      return

    if tmp_error is not None:
      self._export_after_download = False
      pymol3_movie.disable_openh264()
      self._openh264_error_message = (
          f"Could not download OpenH264: {tmp_error}"
      )
      self.download_progress_bar.setRange(0, 100)
      self.download_progress_bar.setValue(0)
      self._set_download_status(self._openh264_error_message, "error")
      self._refresh_openh264_card()
      return

    self._openh264_error_message = ""
    self._refresh_openh264_card()
    if self._export_after_download:
      self._export_after_download = False
      self._open_save_dialog_and_export()

  def _browse_destination_folder(self) -> None:
    """Opens a styled folder chooser dialog and remembers the directory."""
    tmp_chosen = _widgets.choose_existing_directory(
        self,
        "Choose Destination Folder",
        self._browse_start_dir(),
        self._palette,
    )
    if tmp_chosen:
      self._set_destination_dir(tmp_chosen, persist=True)

  def _open_destination_folder(self) -> None:
    """Opens the active destination directory in the OS file manager."""
    tmp_dir = self.destination_dir()
    if not tmp_dir or not os.path.isdir(tmp_dir):
      return
    if sys.platform.startswith("linux"):
      tmp_env = dict(os.environ)
      tmp_current_path = tmp_env.get("PATH", "")
      tmp_fallback_dirs = ("/usr/local/bin", "/usr/bin", "/bin")
      tmp_parts = [
          tmp_item
          for tmp_item in tmp_current_path.split(os.pathsep)
          if tmp_item
      ]
      for tmp_bin_dir in tmp_fallback_dirs:
        if tmp_bin_dir not in tmp_parts:
          tmp_parts.append(tmp_bin_dir)
      tmp_search_path = os.pathsep.join(tmp_parts)
      tmp_env["PATH"] = tmp_search_path
      if tmp_current_path:
        if QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(tmp_dir)):
          return
      for tmp_opener in (
          ("xdg-open",),
          ("gio", "open"),
          ("kde-open",),
          ("dolphin",),
          ("nautilus",),
      ):
        tmp_exe = shutil.which(tmp_opener[0], path=tmp_search_path)
        if tmp_exe:
          try:
            subprocess.Popen(
                [tmp_exe, *tmp_opener[1:], tmp_dir],
                env=tmp_env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            return
          except OSError:
            continue
      return
    QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(tmp_dir))

  def _on_export_clicked(self) -> None:
    """Handles primary Export button clicks without blocking modal popups."""
    if not self._has_valid_destination():
      return
    tmp_fmt = self.selected_format()
    tmp_enc = self.encoder_combo.currentText()
    if tmp_fmt in ("mp4", "mov") and tmp_enc == "ffmpeg":
      tmp_first, tmp_bundled = _ffmpeg_paths()
      if pymol3_movie.select_h264_encoder(tmp_first, tmp_bundled) is None:
        if pymol3_movie.needs_openh264_option(tmp_first, tmp_bundled):
          tmp_pref = pymol3_movie.openh264_preference()
          if tmp_pref is True:
            self._start_download(export_after=True)
          else:
            self._set_openh264_highlighted(True)
          return
    self._open_save_dialog_and_export()

  def _finish_export(self, text: str, state: str, value: int = 0) -> None:
    """Stops export polling and displays final completion or error status.

    Args:
      text: Final user-facing status message.
      state: Semantic state (ready, error, or idle).
      value: Final progress bar value (0 or 100).
    """
    self._export_timer.stop()
    self._export_active = False
    self.export_progress_bar.setRange(0, 100)
    self.export_progress_bar.setValue(value)
    self.export_progress_bar.setEnabled(value > 0)
    self._set_export_status(text, state)
    self._refresh_openh264_card()

  def _open_save_dialog_and_export(self) -> None:
    """Opens the Save As dialog and runs cmd.movie.produce or mpng."""
    if not self._has_valid_destination() or self._export_active:
      return
    tmp_spec = _FORMAT_BY_KEY[self.selected_format()]
    tmp_fname = _widgets.choose_save_file_with_ext(
      self,
      "Save As...",
      self.destination_dir(),
      tmp_spec.file_filter,
      self._palette,
    )
    if not tmp_fname:
      return
    tmp_parent_dir = os.path.dirname(tmp_fname)
    if tmp_parent_dir:
      self._set_destination_dir(tmp_parent_dir, persist=True)

    tmp_width = self.width_spin.value()
    tmp_height = self.height_spin.value()
    tmp_ray = self.render_ray_button.isChecked()
    tmp_started_at = time.monotonic()
    tmp_total_frames = self._frame_count()
    tmp_prev_mtime: int | None = None
    if tmp_spec.key == "png":
      tmp_png_prefix = _png_frame_prefix(tmp_fname)
      tmp_last_frame = f"{tmp_png_prefix}{tmp_total_frames:04d}.png"
      if os.path.isfile(tmp_last_frame):
        tmp_prev_mtime = os.stat(tmp_last_frame).st_mtime_ns
    try:
      if tmp_spec.key == "png":
        self._cmd.mpng(
          tmp_fname,
          width=tmp_width,
          height=tmp_height,
          mode=2 if tmp_ray else 1,
          quiet=0,
          modal=-1,
        )
      else:
        self._cmd.movie.produce(
          tmp_fname,
          width=tmp_width,
          height=tmp_height,
          quality=self.quality_slider.value(),
          mode="ray" if tmp_ray else "draw",
          encoder=self.encoder_combo.currentText(),
          quiet=0,
        )
    except Exception as exception:
      self._finish_export(f"Export failed: {exception}", "error", 0)
      return

    self._start_export_tracking(
        tmp_fname,
        tmp_spec.key,
        tmp_total_frames,
        tmp_started_at,
        prev_mtime_ns=tmp_prev_mtime,
    )

  def _start_export_tracking(
      self,
      target_path: str,
      format_key: str,
      total_frames: int,
      started_at: float,
      *,
      prev_mtime_ns: int | None = None,
  ) -> None:
    """Tracks async frame rendering and encoding progress until completion.

    Args:
      target_path: Output movie file path or PNG prefix chosen by the user.
      format_key: Selected export format key (mp4, webm, gif, mov, png, mpg).
      total_frames: Expected number of frames in the export.
      started_at: Monotonic timestamp captured when export began.
      prev_mtime_ns: Mtime nanosecond snapshot before mpng for stale detection.
    """
    tmp_name = os.path.basename(target_path)
    tmp_elapsed = _format_elapsed(time.monotonic() - started_at)
    if format_key == "png":
      tmp_prefix = _png_frame_prefix(target_path)
      tmp_last_frame = f"{tmp_prefix}{total_frames:04d}.png"
      tmp_modal_fn = getattr(self._cmd, "get_modal_draw", None)
      tmp_modal_active = bool(tmp_modal_fn is not None and tmp_modal_fn())
      if not tmp_modal_active:
        if _frame_file_is_fresh(tmp_last_frame, prev_mtime_ns):
          self._finish_export(
              f"Exported {total_frames} PNG frames in {tmp_elapsed}.",
              "ready",
              100,
          )
        else:
          self._finish_export(
              "Export finished without an output file (check PyMOL console).",
              "error",
              0,
          )
        return
      self._export_active = True
      self._export_started_at = started_at
      self._export_job = {
          "target_path": target_path,
          "format_key": format_key,
          "total_frames": total_frames,
          "prefix": tmp_prefix,
          "last_frame": tmp_last_frame,
          "prev_mtime_ns": prev_mtime_ns,
      }
      self.export_progress_bar.setEnabled(True)
      self.export_progress_bar.setRange(0, max(1, total_frames))
      self.export_progress_bar.setValue(0)
      self._set_export_status(
          f"Rendering PNG frames 0 / {total_frames} · {tmp_elapsed} elapsed...",
          "active",
      )
      self._refresh_openh264_card()
      self._export_timer.start()
      return

    tmp_work_dir = os.path.splitext(target_path)[0] + ".tmp"
    if not os.path.isdir(tmp_work_dir):
      if os.path.isfile(target_path):
        self._finish_export(
            f"Exported {tmp_name} in {tmp_elapsed}.", "ready", 100
        )
      else:
        self._finish_export(
            "Export finished without an output file (check PyMOL console).",
            "error",
            0,
        )
      return

    tmp_img_ext = (
        ".ppm" if self.encoder_combo.currentText() == "mpeg_encode" else ".png"
    )
    self._export_active = True
    self._export_started_at = started_at
    self._export_job = {
        "target_path": target_path,
        "format_key": format_key,
        "total_frames": total_frames,
        "work_dir": tmp_work_dir,
        "img_ext": tmp_img_ext,
    }
    self.export_progress_bar.setEnabled(True)
    self.export_progress_bar.setRange(0, 100)
    self.export_progress_bar.setValue(0)
    self._set_export_status(
        f"Rendering frames 0 / {total_frames} · {tmp_elapsed} elapsed...",
        "active",
    )
    self._refresh_openh264_card()
    self._export_timer.start()

  def _poll_export_progress(self) -> None:
    """Updates export progress bar, elapsed duration, and finish state."""
    if not self._export_active:
      self._export_timer.stop()
      return
    tmp_job = self._export_job
    tmp_target_path = str(tmp_job.get("target_path", ""))
    tmp_format_key = str(tmp_job.get("format_key", "mp4"))
    tmp_total_frames = max(1, int(tmp_job.get("total_frames", 1)))
    tmp_elapsed = _format_elapsed(time.monotonic() - self._export_started_at)

    if tmp_format_key == "png":
      tmp_prefix = str(tmp_job.get("prefix", ""))
      tmp_last_frame = str(tmp_job.get("last_frame", ""))
      tmp_prev_mtime = tmp_job.get("prev_mtime_ns")
      tmp_prev_ns = (
          tmp_prev_mtime if isinstance(tmp_prev_mtime, int) else None
      )
      tmp_count = min(
          tmp_total_frames,
          len(glob.glob(f"{glob.escape(tmp_prefix)}*.png")),
      )
      if _frame_file_is_fresh(tmp_last_frame, tmp_prev_ns):
        self._finish_export(
            f"Exported {tmp_total_frames} PNG frames in {tmp_elapsed}.",
            "ready",
            100,
        )
        return
      tmp_modal_fn = getattr(self._cmd, "get_modal_draw", None)
      if tmp_modal_fn is not None and not tmp_modal_fn():
        self._finish_export(
            "Export finished without all PNG frames (check PyMOL console).",
            "error",
            0,
        )
        return
      self.export_progress_bar.setRange(0, tmp_total_frames)
      self.export_progress_bar.setValue(tmp_count)
      self._set_export_status(
          f"Rendering PNG frames {tmp_count} / {tmp_total_frames} · "
          f"{tmp_elapsed} elapsed...",
          "active",
      )
      return

    tmp_work_dir = str(tmp_job.get("work_dir", ""))
    tmp_img_ext = str(tmp_job.get("img_ext", ".png"))
    if os.path.isdir(tmp_work_dir):
      tmp_pattern = os.path.join(
          glob.escape(tmp_work_dir), f"mov*{tmp_img_ext}"
      )
      tmp_frames = glob.glob(tmp_pattern)
      tmp_count = min(tmp_total_frames, len(tmp_frames))
      if tmp_count < tmp_total_frames:
        tmp_pct = int(round((tmp_count / tmp_total_frames) * 80))
        self.export_progress_bar.setRange(0, 100)
        self.export_progress_bar.setValue(tmp_pct)
        self._set_export_status(
            f"Rendering frames {tmp_count} / {tmp_total_frames} · "
            f"{tmp_elapsed} elapsed...",
            "active",
        )
      else:
        self.export_progress_bar.setRange(0, 0)
        self._set_export_status(
            f"Encoding {tmp_format_key.upper()}... · {tmp_elapsed} elapsed",
            "active",
        )
      return

    tmp_name = os.path.basename(tmp_target_path)
    if os.path.isfile(tmp_target_path):
      self._finish_export(
          f"Exported {tmp_name} in {tmp_elapsed}.", "ready", 100
      )
    else:
      self._finish_export(
          "Export finished without an output file (check PyMOL console).",
          "error",
          0,
      )

  def apply_theme(self, scheme: str) -> None:
    """Applies Dark or Light Plugin Manager theme tokens across all widgets.

    Args:
      scheme: Target color scheme identifier (dark or light).
    """
    self._scheme = scheme
    self._palette = _theme.palette_for(scheme)
    self.setStyleSheet(_theme.build_movie_export_stylesheet(self._palette))
    self._tooltip_popup.apply_palette(self._palette)
    self.keep_ratio_checkbox.apply_palette(self._palette)
    self.openh264_switch.apply_palette(self._palette)
    self.width_spin.apply_palette(self._palette)
    self.height_spin.apply_palette(self._palette)
    self.encoder_combo.apply_palette(self._palette)
    _widgets._refresh_icon_buttons(self._icon_buttons, self._palette)

  def reject(self) -> None:
    """Cancels any running download cleanly before dismissing the dialog."""
    self._export_timer.stop()
    self._cancel_download()
    super().reject()

  def closeEvent(self, event: QtGui.QCloseEvent) -> None:
    """Stops active background downloads before closing.

    Args:
      event: Qt close event.
    """
    self._export_timer.stop()
    self._cancel_download()
    super().closeEvent(event)


def show_movie_export_dialog(
    parent: object, preselect: str | None = None
) -> MovieExportDialog:
  """Opens the Plugin-Manager-style Movie Export dialog for parent.

  Args:
    parent: PyMOL main window instance exposing cmd and initialdir.
    preselect: Optional preselected format key (png or mov).

  Returns:
    Displayed MovieExportDialog instance.
  """
  tmp_existing = getattr(parent, "_pymol3_movie_export_dialog", None)
  if tmp_existing is not None:
    try:
      tmp_existing.close()
      tmp_existing.deleteLater()
    except RuntimeError:
      pass
  tmp_dialog = MovieExportDialog(parent, preselect=preselect)
  if parent is not None:
    parent._pymol3_movie_export_dialog = tmp_dialog
  tmp_dialog.show()
  tmp_dialog.raise_()
  tmp_dialog.activateWindow()
  return tmp_dialog
