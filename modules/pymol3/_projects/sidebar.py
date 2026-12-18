# SPDX-License-Identifier: BSD-3-Clause
"""Themed left Projects sidebar, dialogs, and PyMOL+ lifecycle controller."""

from __future__ import annotations

import atexit
import importlib
import pathlib
import shutil
import time
from collections.abc import Callable
from collections.abc import Sequence

import pymol
import pymol.Qt
from pymol3 import _icons
from pymol3 import _theme
from pymol3 import ui
from pymol3._projects import assets
from pymol3._projects import core
from pymol3._projects import locks
from pymol3._projects import manifest
from pymol3._projects import seam

QtCore = pymol.Qt.QtCore
"""QtCore module from PyMOL's active Qt binding."""

QtGui = pymol.Qt.QtGui
"""QtGui module from PyMOL's active Qt binding."""

QtWidgets = pymol.Qt.QtWidgets
"""QtWidgets module from PyMOL's active Qt binding."""

PANEL_ID = "projects"
"""Dock panel identifier registered with ``pymol3.ui``."""

PANEL_TITLE = "Projects"
"""Title shown on the left dock panel."""

PROJECT_ID_ROLE = int(QtCore.Qt.ItemDataRole.UserRole) + 1
"""Tree item role storing the owning project identifier."""

CHAT_ID_ROLE = int(QtCore.Qt.ItemDataRole.UserRole) + 2
"""Tree item role storing the chat identifier, or None on project rows."""

IS_LOCKED_ROLE = int(QtCore.Qt.ItemDataRole.UserRole) + 3
"""Tree item role storing whether the chat is locked by another window."""

LOCK_REFRESH_INTERVAL_SECONDS = 5.0
"""Minimum interval in seconds between sidebar lock-status refreshes."""

_LIBRARY_ACTION_ERRORS = (
    core.ProjectLibraryError,
    locks.ChatLockError,
    OSError,
)
"""Exceptions handled uniformly by ``ProjectsController`` user actions."""

_LIBRARY_ACTION_NAME = "pymol3_projects_library_location"
"""Qt objectName for the File -> Library location... menu action."""

_IMPORT_ACTION_NAME = "pymol3_projects_import_project"
"""Qt objectName for the File -> Import project... menu action."""


def _format_byte_size(size_bytes: int) -> str:
  """Formats a file size in human-readable MB or GB units.

  Args:
    size_bytes: File size in bytes.

  Returns:
    Formatted size string such as ``"245.3 MB"``.
  """
  tmp_gigabytes = 1024.0 * 1024.0 * 1024.0
  if size_bytes >= tmp_gigabytes:
    return f"{size_bytes / tmp_gigabytes:.2f} GB"
  tmp_megabytes = 1024.0 * 1024.0
  return f"{size_bytes / tmp_megabytes:.1f} MB"


class PseOpenModeDialog(QtWidgets.QDialog):
  """Two-choice dialog shown when opening a ``.pse`` into a non-empty chat."""

  def __init__(self, parent: QtWidgets.QWidget, filename: str) -> None:
    """Initializes the open-as-new-chat vs. merge dialog.

    Args:
      parent: Parent main window.
      filename: Path or basename of the ``.pse`` file being opened.
    """
    super().__init__(parent)
    self.setObjectName("pymol3_projects_pse_dialog")
    self.setWindowTitle("Open PyMOL Session")
    self._choice = "cancel"
    """Selected action: ``"new_chat"``, ``"merge"``, or ``"cancel"``."""
    self._buttons: dict[str, QtWidgets.QPushButton] = {}
    """Action buttons keyed by choice identifier."""

    tmp_layout = QtWidgets.QVBoxLayout(self)
    tmp_layout.setContentsMargins(16, 16, 16, 16)
    tmp_layout.setSpacing(12)

    tmp_name = pathlib.Path(filename).name
    tmp_label = QtWidgets.QLabel(
        f'Open "{tmp_name}" as a new chat in the current project, '
        "or merge its contents into the current chat?",
        self,
    )
    tmp_label.setWordWrap(True)
    tmp_layout.addWidget(tmp_label)

    tmp_button_row = QtWidgets.QHBoxLayout()
    tmp_button_row.addStretch()

    tmp_cancel = QtWidgets.QPushButton("Cancel", self)
    tmp_merge = QtWidgets.QPushButton("Merge into this chat", self)
    tmp_new_chat = QtWidgets.QPushButton("Open as new chat", self)
    tmp_new_chat.setDefault(True)
    tmp_new_chat.setAutoDefault(True)

    self._buttons["cancel"] = tmp_cancel
    self._buttons["merge"] = tmp_merge
    self._buttons["new_chat"] = tmp_new_chat

    tmp_cancel.clicked.connect(lambda: self._choose("cancel"))
    tmp_merge.clicked.connect(lambda: self._choose("merge"))
    tmp_new_chat.clicked.connect(lambda: self._choose("new_chat"))

    tmp_button_row.addWidget(tmp_cancel)
    tmp_button_row.addWidget(tmp_merge)
    tmp_button_row.addWidget(tmp_new_chat)
    tmp_layout.addLayout(tmp_button_row)

    tmp_palette = _theme.palette_for(_theme.detect_color_scheme())
    self.setStyleSheet(_theme.build_projects_dialog_stylesheet(tmp_palette))

  def _choose(self, choice: str) -> None:
    """Records ``choice`` and closes the dialog.

    Args:
      choice: One of ``"new_chat"``, ``"merge"``, or ``"cancel"``.
    """
    self._choice = choice
    if choice == "cancel":
      self.reject()
    else:
      self.accept()

  @property
  def choice(self) -> str:
    """Selected mode: ``"new_chat"``, ``"merge"``, or ``"cancel"``."""
    return self._choice

  def buttons_by_role(self) -> dict[str, QtWidgets.QPushButton]:
    """Returns the dialog's buttons keyed by role string.

    Returns:
      Mapping from ``"new_chat"``, ``"merge"``, and ``"cancel"`` to buttons.
    """
    return dict(self._buttons)

  def default_button_text(self) -> str:
    """Returns the label of the default dialog button.

    Returns:
      Text of the button marked default, or empty string.
    """
    for tmp_button in self._buttons.values():
      if tmp_button.isDefault():
        return tmp_button.text()
    return ""


def ask_pse_open_mode(parent: QtWidgets.QWidget, filename: str) -> str:
  """Prompts the user whether to open a ``.pse`` as a new chat or merge it.

  Args:
    parent: Parent window for the modal dialog.
    filename: Session file path.

  Returns:
    ``"new_chat"``, ``"merge"``, or ``"cancel"``.
  """
  tmp_dialog = PseOpenModeDialog(parent, filename)
  tmp_dialog.exec()
  return tmp_dialog.choice


def ask_copy_large_file(
    parent: QtWidgets.QWidget,
    filename: str,
    size_bytes: int,
) -> str:
  """Asks whether a large file (>200 MB) should be copied into ``assets/``.

  Args:
    parent: Parent window for the confirmation dialog.
    filename: Source file path.
    size_bytes: Measured file size in bytes.

  Returns:
    ``"copy"``, ``"in_place"``, or ``"cancel"``.
  """
  tmp_box = QtWidgets.QMessageBox(parent)
  tmp_box.setIcon(QtWidgets.QMessageBox.Icon.Question)
  tmp_box.setWindowTitle("Large File")
  tmp_name = pathlib.Path(filename).name
  tmp_size_text = _format_byte_size(size_bytes)
  tmp_box.setText(
      f'"{tmp_name}" is {tmp_size_text}. Copy it into this project\'s '
      "assets folder, or load it from its current location?"
  )
  tmp_copy_btn = tmp_box.addButton(
      "Copy into project", QtWidgets.QMessageBox.ButtonRole.AcceptRole
  )
  tmp_in_place_btn = tmp_box.addButton(
      "Load in place", QtWidgets.QMessageBox.ButtonRole.ActionRole
  )
  tmp_box.addButton("Cancel", QtWidgets.QMessageBox.ButtonRole.RejectRole)
  tmp_box.setDefaultButton(tmp_copy_btn)
  tmp_box.exec()
  tmp_clicked = tmp_box.clickedButton()
  if tmp_clicked is tmp_copy_btn:
    return "copy"
  if tmp_clicked is tmp_in_place_btn:
    return "in_place"
  return "cancel"


class ProjectsSidebarWidget(QtWidgets.QWidget):
  """Left-docked Claude-style project and chat navigation sidebar."""

  def __init__(
      self,
      parent: QtWidgets.QWidget,
      controller: ProjectsController,
  ) -> None:
    """Builds the sidebar widgets, action bar, notice banner, and tree.

    Args:
      parent: Parent main window.
      controller: Owning ``ProjectsController`` handling actions.
    """
    super().__init__(parent)
    self.setObjectName("projects_panel_body")
    self._controller = controller
    """Owning ``ProjectsController``."""
    self._collapsed_projects: set[str] = set()
    """Project ids collapsed by the user."""
    self._rebuilding = False
    """Guards itemChanged/expanded signals while repopulating the tree."""

    tmp_layout = QtWidgets.QVBoxLayout(self)
    tmp_layout.setContentsMargins(10, 10, 10, 10)
    tmp_layout.setSpacing(8)

    self.title_bar = QtWidgets.QWidget(self)
    """Top header widget holding action buttons."""
    self.title_bar.setObjectName("projects_title_bar")
    tmp_header_layout = QtWidgets.QHBoxLayout(self.title_bar)
    tmp_header_layout.setContentsMargins(0, 0, 0, 0)
    tmp_header_layout.setSpacing(6)

    self.new_chat_button = QtWidgets.QPushButton("New chat", self.title_bar)
    """Primary button creating a chat in the current project."""
    self.new_chat_button.setObjectName("projects_new_chat_button")
    self.new_chat_button.clicked.connect(
        lambda: self._controller.create_chat()
    )

    self.new_project_button = QtWidgets.QPushButton(
        "New project", self.title_bar
    )
    """Secondary button creating a new project."""
    self.new_project_button.setObjectName("projects_new_project_button")
    self.new_project_button.clicked.connect(self._prompt_new_project)

    tmp_header_layout.addWidget(self.new_chat_button, 1)
    tmp_header_layout.addWidget(self.new_project_button)
    tmp_layout.addWidget(self.title_bar)

    self.notice_banner = QtWidgets.QFrame(self)
    """Inline dismissible error/warning banner."""
    self.notice_banner.setObjectName("projects_notice_banner")
    tmp_notice_layout = QtWidgets.QHBoxLayout(self.notice_banner)
    tmp_notice_layout.setContentsMargins(8, 6, 6, 6)
    tmp_notice_layout.setSpacing(6)
    self.notice_label = QtWidgets.QLabel("", self.notice_banner)
    """Text label inside the inline error banner."""
    self.notice_label.setObjectName("projects_notice_label")
    self.notice_label.setWordWrap(True)
    self.notice_dismiss = QtWidgets.QToolButton(self.notice_banner)
    """Dismiss button hiding the inline error banner."""
    self.notice_dismiss.setObjectName("projects_notice_dismiss")
    self.notice_dismiss.clicked.connect(self.clear_notice)
    tmp_notice_layout.addWidget(self.notice_label, 1)
    tmp_notice_layout.addWidget(self.notice_dismiss)
    self.notice_banner.hide()
    tmp_layout.addWidget(self.notice_banner)

    self.tree_widget = QtWidgets.QTreeWidget(self)
    """Expandable tree listing projects and their chats newest first."""
    self.tree_widget.setObjectName("projects_tree")
    self.tree_widget.setHeaderHidden(True)
    self.tree_widget.setIndentation(14)
    self.tree_widget.setRootIsDecorated(True)
    self.tree_widget.setExpandsOnDoubleClick(False)
    self.tree_widget.setContextMenuPolicy(
        QtCore.Qt.ContextMenuPolicy.CustomContextMenu
    )
    self.tree_widget.itemClicked.connect(self._on_item_clicked)
    self.tree_widget.itemCollapsed.connect(self._on_item_collapsed)
    self.tree_widget.itemExpanded.connect(self._on_item_expanded)
    self.tree_widget.customContextMenuRequested.connect(
        self._on_context_menu
    )
    tmp_layout.addWidget(self.tree_widget, 1)

    self._palette = _theme.palette_for(_theme.detect_color_scheme())
    """Active theme palette."""
    self._refresh_icons()

  def apply_palette(self, palette: _theme.ThemePalette) -> None:
    """Applies ``palette`` icons to the sidebar controls.

    Args:
      palette: Active dark or light ``ThemePalette``.
    """
    self._palette = palette
    self._refresh_icons()

  def _refresh_icons(self) -> None:
    """Updates vector icons for the active theme palette."""
    self.new_chat_button.setIcon(
        _icons.make_icon(_icons.draw_plus, 14, self._palette.text_on_accent)
    )
    self.new_project_button.setIcon(
        _icons.make_icon(_icons.draw_folder, 14, self._palette.text_primary)
    )
    self.notice_dismiss.setIcon(
        _icons.make_icon(_icons.draw_close, 12, self._palette.danger)
    )

  def show_notice(self, message: str) -> None:
    """Displays an inline error notice above the project tree.

    Args:
      message: Human-readable warning or error message.
    """
    self.notice_label.setText(message)
    self.notice_banner.show()

  def clear_notice(self) -> None:
    """Hides the inline notice banner."""
    self.notice_label.clear()
    self.notice_banner.hide()

  def populate(
      self,
      projects_list: Sequence[manifest.ProjectRecord],
      active_project_id: str | None,
      active_chat_id: str | None,
      is_locked_fn: Callable[[str, str], bool],
  ) -> None:
    """Rebuilds the project/chat tree from ``projects_list``.

    Args:
      projects_list: Ordered projects with chats newest first.
      active_project_id: Currently open project identifier, or None.
      active_chat_id: Currently open chat identifier, or None.
      is_locked_fn: Predicate ``(project_id, chat_id) -> bool``.
    """
    self._rebuilding = True
    try:
      self.tree_widget.clear()
      tmp_folder_icon = _icons.make_icon(
          _icons.draw_folder, 14, self._palette.text_secondary
      )
      tmp_lock_icon = _icons.make_icon(
          _icons.draw_lock, 13, self._palette.text_muted
      )
      tmp_active_brush = QtGui.QBrush(
          _theme.parse_color(self._palette.accent_text)
      )
      tmp_muted_brush = QtGui.QBrush(
          _theme.parse_color(self._palette.text_muted)
      )
      tmp_bold_font = QtGui.QFont(self.tree_widget.font())
      tmp_bold_font.setWeight(QtGui.QFont.Weight.DemiBold)

      for tmp_project in projects_list:
        tmp_proj_item = QtWidgets.QTreeWidgetItem([tmp_project.title])
        tmp_proj_item.setIcon(0, tmp_folder_icon)
        tmp_proj_item.setFont(0, tmp_bold_font)
        tmp_proj_item.setData(0, PROJECT_ID_ROLE, tmp_project.project_id)
        tmp_proj_item.setData(0, CHAT_ID_ROLE, None)
        tmp_proj_item.setData(0, IS_LOCKED_ROLE, False)
        self.tree_widget.addTopLevelItem(tmp_proj_item)

        for tmp_chat in tmp_project.chats:
          tmp_locked = is_locked_fn(tmp_project.project_id, tmp_chat.chat_id)
          tmp_label = (
              f"{tmp_chat.title} (open in another window)"
              if tmp_locked
              else tmp_chat.title
          )
          tmp_chat_item = QtWidgets.QTreeWidgetItem([tmp_label])
          tmp_chat_item.setData(0, PROJECT_ID_ROLE, tmp_project.project_id)
          tmp_chat_item.setData(0, CHAT_ID_ROLE, tmp_chat.chat_id)
          tmp_chat_item.setData(0, IS_LOCKED_ROLE, tmp_locked)

          if tmp_locked:
            tmp_chat_item.setFlags(
                tmp_chat_item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEnabled
            )
            tmp_chat_item.setIcon(0, tmp_lock_icon)
            tmp_chat_item.setForeground(0, tmp_muted_brush)
            tmp_chat_item.setToolTip(
                0, "This session is open in another PyMOL+ window."
            )
          elif (
              tmp_project.project_id == active_project_id
              and tmp_chat.chat_id == active_chat_id
          ):
            tmp_chat_item.setFont(0, tmp_bold_font)
            tmp_chat_item.setForeground(0, tmp_active_brush)
            tmp_chat_item.setSelected(True)
          tmp_proj_item.addChild(tmp_chat_item)

        tmp_proj_item.setExpanded(
            tmp_project.project_id not in self._collapsed_projects
        )
    finally:
      self._rebuilding = False

  def find_chat_item(
      self,
      project_id: str,
      chat_id: str,
  ) -> QtWidgets.QTreeWidgetItem | None:
    """Finds the tree item representing ``(project_id, chat_id)``.

    Args:
      project_id: Owning project identifier.
      chat_id: Chat identifier.

    Returns:
      Matching ``QTreeWidgetItem``, or None if absent.
    """
    for tmp_index in range(self.tree_widget.topLevelItemCount()):
      tmp_proj_item = self.tree_widget.topLevelItem(tmp_index)
      if tmp_proj_item.data(0, PROJECT_ID_ROLE) != project_id:
        continue
      for tmp_child_index in range(tmp_proj_item.childCount()):
        tmp_child = tmp_proj_item.child(tmp_child_index)
        if tmp_child.data(0, CHAT_ID_ROLE) == chat_id:
          return tmp_child
    return None

  def _on_item_collapsed(self, item: QtWidgets.QTreeWidgetItem) -> None:
    """Tracks collapsed project folders across tree refreshes.

    Args:
      item: Collapsed project tree item.
    """
    if self._rebuilding:
      return
    tmp_project_id = item.data(0, PROJECT_ID_ROLE)
    if tmp_project_id and item.data(0, CHAT_ID_ROLE) is None:
      self._collapsed_projects.add(str(tmp_project_id))

  def _on_item_expanded(self, item: QtWidgets.QTreeWidgetItem) -> None:
    """Tracks expanded project folders across tree refreshes.

    Args:
      item: Expanded project tree item.
    """
    if self._rebuilding:
      return
    tmp_project_id = item.data(0, PROJECT_ID_ROLE)
    if tmp_project_id and item.data(0, CHAT_ID_ROLE) is None:
      self._collapsed_projects.discard(str(tmp_project_id))

  def _on_item_clicked(
      self,
      item: QtWidgets.QTreeWidgetItem,
      _column: int,
  ) -> None:
    """Switches to the clicked chat or toggles the clicked project node.

    Args:
      item: Clicked ``QTreeWidgetItem``.
      _col: Clicked column index (unused).
    """
    tmp_project_id = item.data(0, PROJECT_ID_ROLE)
    tmp_chat_id = item.data(0, CHAT_ID_ROLE)
    if tmp_chat_id is None:
      item.setExpanded(not item.isExpanded())
      return
    if item.data(0, IS_LOCKED_ROLE):
      self.show_notice("This session is open in another PyMOL+ window.")
      return
    self._controller.switch_to_chat(str(tmp_project_id), str(tmp_chat_id))

  def _style_menu(self, menu: QtWidgets.QMenu) -> None:
    """Applies PyMOL+'s dark/light context menu stylesheet to ``menu``.

    Args:
      menu: Context menu or submenu to style.
    """
    menu.setObjectName("projects_context_menu")
    menu.setStyleSheet(
        _theme.build_context_menu_stylesheet(
            self._palette, menu_id="projects_context_menu"
        )
    )

  def _add_menu_action(
      self,
      menu: QtWidgets.QMenu,
      label: str,
      icon_drawer: Callable[..., None],
      callback: Callable[[], object],
      *,
      color: str | None = None,
      enabled: bool = True,
  ) -> QtWidgets.QAction:
    """Appends a themed action to ``menu`` and connects its trigger.

    Args:
      menu: Target ``QMenu``.
      label: Action text shown in the menu.
      icon_drawer: Vector icon draw function from ``_icons``.
      callback: Callback invoked when the action triggers.
      color: Hex color for the icon; defaults to ``self._palette.text_primary``.
      enabled: Whether the action is enabled.

    Returns:
      Created ``QAction``.
    """
    tmp_action = menu.addAction(label)
    tmp_action.setIcon(
        _icons.make_icon(
            icon_drawer,
            14,
            self._palette.text_primary if color is None else color,
        )
    )
    tmp_action.setEnabled(enabled)
    tmp_action.triggered.connect(callback)
    return tmp_action

  def build_project_context_menu(self, project_id: str) -> QtWidgets.QMenu:
    """Builds the right-click context menu for a project row.

    Args:
      project_id: Target project identifier.

    Returns:
      Configured ``QMenu``.
    """
    tmp_menu = QtWidgets.QMenu(self)
    self._style_menu(tmp_menu)
    tmp_project = self._controller.find_project(project_id)
    tmp_is_unsorted = (
        tmp_project is not None
        and tmp_project.title.casefold()
        == core.UNSORTED_PROJECT_NAME.casefold()
    )

    self._add_menu_action(
        tmp_menu,
        "New chat",
        _icons.draw_plus,
        lambda: self._controller.create_chat(project_id),
    )
    self._add_menu_action(
        tmp_menu,
        "Rename",
        _icons.draw_rename,
        lambda: self._prompt_rename_project(project_id),
        enabled=not tmp_is_unsorted,
    )
    self._add_menu_action(
        tmp_menu,
        "Export project…",
        _icons.draw_upload,
        lambda: self._controller.export_project_dialog(project_id),
    )
    tmp_menu.addSeparator()
    self._add_menu_action(
        tmp_menu,
        "Delete",
        _icons.draw_trash,
        lambda: self._controller.delete_project(project_id),
        color=self._palette.danger,
        enabled=not tmp_is_unsorted,
    )
    return tmp_menu

  def build_chat_context_menu(
      self,
      project_id: str,
      chat_id: str,
  ) -> QtWidgets.QMenu:
    """Builds the right-click context menu for a chat row.

    Args:
      project_id: Owning project identifier.
      chat_id: Target chat identifier.

    Returns:
      Configured ``QMenu``.
    """
    tmp_menu = QtWidgets.QMenu(self)
    self._style_menu(tmp_menu)
    tmp_locked = self._controller.is_chat_locked(project_id, chat_id)

    self._add_menu_action(
        tmp_menu,
        "Fork",
        _icons.draw_fork,
        lambda: self._controller.fork_chat(project_id, chat_id),
        enabled=not tmp_locked,
    )
    self._add_menu_action(
        tmp_menu,
        "Rename",
        _icons.draw_rename,
        lambda: self._prompt_rename_chat(project_id, chat_id),
        enabled=not tmp_locked,
    )

    tmp_move_menu = tmp_menu.addMenu("Move to…")
    self._style_menu(tmp_move_menu)
    tmp_other_projects = [
        tmp_item
        for tmp_item in self._controller.list_projects()
        if tmp_item.project_id != project_id
    ]
    tmp_move_menu.setEnabled(not tmp_locked and bool(tmp_other_projects))
    for tmp_target in tmp_other_projects:
      tmp_target_id = tmp_target.project_id
      tmp_action = tmp_move_menu.addAction(tmp_target.title)
      tmp_action.triggered.connect(
          lambda _checked=False, tmp_dest=tmp_target_id: (
              self._controller.move_chat(project_id, chat_id, tmp_dest)
          )
      )

    self._add_menu_action(
        tmp_menu,
        "Export session…",
        _icons.draw_upload,
        lambda: self._controller.export_session_dialog(project_id, chat_id),
        enabled=not tmp_locked,
    )
    tmp_menu.addSeparator()
    self._add_menu_action(
        tmp_menu,
        "Delete",
        _icons.draw_trash,
        lambda: self._controller.delete_chat(project_id, chat_id),
        color=self._palette.danger,
        enabled=not tmp_locked,
    )
    return tmp_menu

  def _on_context_menu(self, position: QtCore.QPoint) -> None:
    """Displays the appropriate project or chat context menu at ``position``.

    Args:
      position: Viewport coordinate where the context menu was requested.
    """
    tmp_item = self.tree_widget.itemAt(position)
    if tmp_item is None:
      return
    tmp_project_id = str(tmp_item.data(0, PROJECT_ID_ROLE))
    tmp_chat_id = tmp_item.data(0, CHAT_ID_ROLE)
    if tmp_chat_id is None:
      tmp_menu = self.build_project_context_menu(tmp_project_id)
    else:
      tmp_menu = self.build_chat_context_menu(tmp_project_id, str(tmp_chat_id))
    tmp_menu.exec(self.tree_widget.viewport().mapToGlobal(position))
    tmp_menu.deleteLater()

  def _prompt_new_project(self) -> None:
    """Prompts for a project name and creates the project."""
    tmp_title, tmp_ok = QtWidgets.QInputDialog.getText(
        self, "New Project", "Project name:"
    )
    if tmp_ok and tmp_title.strip():
      self._controller.create_project(tmp_title)

  def _prompt_rename_project(self, project_id: str) -> None:
    """Prompts for a new title and renames ``project_id``.

    Args:
      project_id: Target project identifier.
    """
    tmp_project = self._controller.find_project(project_id)
    tmp_current = "" if tmp_project is None else tmp_project.title
    tmp_title, tmp_ok = QtWidgets.QInputDialog.getText(
        self,
        "Rename Project",
        "New project name:",
        QtWidgets.QLineEdit.EchoMode.Normal,
        tmp_current,
    )
    if tmp_ok and tmp_title.strip() and tmp_title.strip() != tmp_current:
      self._controller.rename_project(project_id, tmp_title)

  def _prompt_rename_chat(self, project_id: str, chat_id: str) -> None:
    """Prompts for a new title and renames ``chat_id``.

    Args:
      project_id: Owning project identifier.
      chat_id: Target chat identifier.
    """
    _, tmp_chat = self._controller.find_chat(project_id, chat_id)
    tmp_current = "" if tmp_chat is None else tmp_chat.title
    tmp_title, tmp_ok = QtWidgets.QInputDialog.getText(
        self,
        "Rename Chat",
        "New chat name:",
        QtWidgets.QLineEdit.EchoMode.Normal,
        tmp_current,
    )
    if tmp_ok and tmp_title.strip() and tmp_title.strip() != tmp_current:
      self._controller.rename_chat(project_id, chat_id, tmp_title)


class ProjectsController:
  """Coordinates the Qt sidebar, lifecycle hooks, and ``ProjectLibrary``."""

  def __init__(
      self,
      window: QtWidgets.QMainWindow,
      platform_seam: seam.PlatformSeam,
      defer_startup: bool = True,
  ) -> None:
    """Creates the docked sidebar widget and wires lifecycle hooks.

    Args:
      window: PyMOL's main Qt window.
      platform_seam: Platform seam for trash, Documents, and QSettings.
      defer_startup: Whether to wait for PyMOL's ``exec_deferred`` before
        opening the startup chat.
    """
    self._window = window
    """PyMOL's main Qt window."""
    self._seam = platform_seam
    """Platform seam instance."""
    self._defer_startup = defer_startup
    """Whether startup chat loading waits for deferred init."""
    self._deferred_completed = False
    """Set True once PyMOL's ``exec_deferred`` finishes."""
    self._initialized = False
    """Whether ``ProjectLibrary`` has been initialized."""
    self._library: core.ProjectLibrary | None = None
    """Active ``ProjectLibrary`` instance once initialized."""
    self._pending_launch_files: list[str] = []
    """Launch file arguments captured before ``exec_deferred`` runs."""
    self._pending_setting_updates: list[int] = []
    """Changed setting indices captured on the current tick."""
    self._last_lock_refresh = 0.0
    """Epoch timestamp of the last periodic lock refresh."""
    self._handling_visibility = False
    """Guards ``visibilityChanged`` during programmatic show/hide."""
    self._last_tree_snapshot: tuple[object, ...] | None = None
    """Latest sidebar tree snapshot used to skip unchanged 5s rebuilds."""
    self._error_message_box: QtWidgets.QMessageBox | None = None
    """Active non-modal error dialog kept alive while shown."""

    self.widget = ProjectsSidebarWidget(window, self)
    """Left sidebar widget."""
    self.dock_panel = ui.add_dock_panel(
        self.widget,
        PANEL_TITLE,
        area="left",
        panel_id=PANEL_ID,
        visible=False,
    )
    """Docked left panel handle."""
    self._apply_theme(_theme.detect_color_scheme())
    _theme.connect_scheme_changed(
        self.dock_panel.dock_widget, self._apply_theme
    )
    self._capture_launch_files()
    assets.install_fetchscript_hook(self._seam.plugin_downloads_dir)
    self._install_file_menu_actions()
    atexit.register(self.shutdown_best_effort)
    if not self._defer_startup:
      self.initialize_library()

  @property
  def library(self) -> core.ProjectLibrary | None:
    """Active ``ProjectLibrary`` instance once initialized, else None."""
    return self._library

  def _apply_theme(self, scheme: str) -> None:
    """Applies dark or light theme QSS and icons to the left dock panel.

    Args:
      scheme: Theme identifier (``"dark"`` or ``"light"``).
    """
    tmp_palette = _theme.palette_for(scheme)
    self.dock_panel.dock_widget.setStyleSheet(
        _theme.build_projects_sidebar_stylesheet(tmp_palette)
    )
    self.widget.apply_palette(tmp_palette)

  def _capture_launch_files(self) -> None:
    """Extracts launch file paths from ``pymol.invocation.options.deferred``.

    Keeps ``_do_*`` commands and ``pymolrc`` scripts in ``options.deferred``
    and appends a completion marker so initialization runs after ``.pymolrc``.
    """
    tmp_options = getattr(pymol.invocation, "options", None)
    tmp_deferred = getattr(tmp_options, "deferred", None)
    if not isinstance(tmp_deferred, list):
      return
    tmp_pymolrc = set(getattr(tmp_options, "pymolrc", None) or ())
    tmp_remaining: list[str] = []
    for tmp_entry in tmp_deferred:
      if (
          isinstance(tmp_entry, str)
          and not tmp_entry.startswith("_do_")
          and tmp_entry not in tmp_pymolrc
      ):
        self._pending_launch_files.append(tmp_entry)
      else:
        tmp_remaining.append(tmp_entry)
    tmp_marker = (
        "_do__ /import pymol3.projects;"
        "pymol3.projects._on_deferred_complete()"
    )
    if tmp_marker not in tmp_remaining:
      tmp_remaining.append(tmp_marker)
    tmp_deferred[:] = tmp_remaining

  def _install_file_menu_actions(self) -> None:
    """Adds Library location... and Import project... to the File menu."""
    tmp_menus = getattr(self._window, "menudict", None)
    if not isinstance(tmp_menus, dict) or "File" not in tmp_menus:
      return
    tmp_file_menu = tmp_menus["File"]
    tmp_actions = tmp_file_menu.actions()
    tmp_existing = {tmp_action.objectName() for tmp_action in tmp_actions}
    if (
        _LIBRARY_ACTION_NAME in tmp_existing
        and _IMPORT_ACTION_NAME in tmp_existing
    ):
      return

    tmp_anchor = None
    for tmp_index, tmp_action in enumerate(tmp_actions):
      if "Save Session As" in tmp_action.text():
        if tmp_index + 1 < len(tmp_actions):
          tmp_anchor = tmp_actions[tmp_index + 1]
        break

    tmp_entries = (
        (
            _LIBRARY_ACTION_NAME,
            "Library location…",
            lambda: self.choose_library_location(),
        ),
        (
            _IMPORT_ACTION_NAME,
            "Import project…",
            lambda: self.import_project_dialog(),
        ),
    )
    for tmp_name, tmp_label, tmp_callback in tmp_entries:
      if tmp_name in tmp_existing:
        continue
      tmp_menu_action = QtWidgets.QAction(tmp_label, self._window)
      tmp_menu_action.setObjectName(tmp_name)
      tmp_menu_action.triggered.connect(tmp_callback)
      if tmp_anchor is not None:
        tmp_file_menu.insertAction(tmp_anchor, tmp_menu_action)
      else:
        tmp_file_menu.addAction(tmp_menu_action)

  def _has_live_gl_widget(self) -> bool:
    """Tells whether the main window hosts a real ``PyMOLGLWidget``.

    Returns:
      True when ``window.pymolwidget`` exists and drives ``exec_deferred``.
    """
    return hasattr(self._window, "pymolwidget")

  def mark_deferred_complete(self) -> None:
    """Marks PyMOL's startup ``exec_deferred`` pass as completed."""
    self._deferred_completed = True

  def on_ready(self) -> None:
    """Initializes immediately when no GL widget defers startup."""
    if not self._initialized and (
        not self._defer_startup or not self._has_live_gl_widget()
    ):
      self.initialize_library()

  def initialize_library(self) -> None:
    """Opens the library, restores or starts a chat, and shows the sidebar."""
    if self._initialized:
      return
    self._initialized = True
    tmp_root = self._seam.resolve_library_dir()
    tmp_cmd = getattr(self._window, "cmd", pymol.cmd)
    self._library = core.ProjectLibrary(
        root=tmp_root,
        cmd_module=tmp_cmd,
        seam=self._seam,
    )
    tmp_launch_files = list(self._pending_launch_files)
    self._pending_launch_files.clear()
    tmp_remaining_files = tmp_launch_files
    if (
        tmp_launch_files
        and assets.classify_import_path(tmp_launch_files[0]) == "session"
        and pathlib.Path(tmp_launch_files[0]).is_file()
    ):
      tmp_unsorted = self._library.ensure_unsorted()
      try:
        self._library.import_pse_as_chat(
            pathlib.Path(tmp_launch_files[0]),
            project_id=tmp_unsorted.project_id,
        )
      except (
          core.ProjectLibraryError,
          locks.ChatLockError,
          OSError,
      ) as exception:
        self._library.open_startup_chat(has_launch_files=True)
        self._report_error(str(exception))
      tmp_remaining_files = tmp_launch_files[1:]
    else:
      self._library.open_startup_chat(has_launch_files=bool(tmp_launch_files))
    for tmp_file in tmp_remaining_files:
      self.handle_load_dialog(tmp_file)
    self._sync_ui_and_title()
    self._last_lock_refresh = time.time()
    self._handling_visibility = True
    try:
      if self._seam.stored_sidebar_visible():
        self.dock_panel.show()
      else:
        self.dock_panel.hide()
    finally:
      self._handling_visibility = False
    self.dock_panel.dock_widget.visibilityChanged.connect(
        self._on_dock_visibility_changed
    )

  def _on_dock_visibility_changed(self, visible: bool) -> None:
    """Persists the user's sidebar visibility toggle in ``QSettings``.

    Args:
      visible: New dock widget visibility state.
    """
    if self._handling_visibility or not self._initialized:
      return
    if not visible and (
        self._window.isMinimized() or not self._window.isVisible()
    ):
      return
    self._seam.store_sidebar_visible(visible)

  def window_title(self) -> str | None:
    """Returns ``PyMOL-Open-Source — <project> / <chat>`` when bound.

    Returns:
      Formatted window title, or None before a chat is active.
    """
    if (
        self._library is None
        or self._library.current_project is None
        or self._library.current_chat is None
    ):
      return None
    return (
        "PyMOL-Open-Source — "
        f"{self._library.current_project.title} / "
        f"{self._library.current_chat.title}"
    )

  def _tree_snapshot(
      self,
      projects_list: Sequence[manifest.ProjectRecord],
      locked_keys: frozenset[tuple[str, str]],
  ) -> tuple[object, ...]:
    """Builds a comparable snapshot of sidebar projects, chats, and locks.

    Args:
      projects_list: Projects ordered for sidebar display.
      locked_keys: Precomputed ``(project_id, chat_id)`` pairs locked elsewhere.

    Returns:
      Hashable snapshot tuple reflecting titles, membership, active id, locks.
    """
    if self._library is None:
      return ()
    tmp_active_proj = (
        self._library.current_project.project_id
        if self._library.current_project is not None
        else None
    )
    tmp_active_chat = (
        self._library.current_chat.chat_id
        if self._library.current_chat is not None
        else None
    )
    tmp_rows = tuple(
        (
            tmp_proj.project_id,
            tmp_proj.title,
            tuple(
                (
                    tmp_chat.chat_id,
                    tmp_chat.title,
                    (tmp_proj.project_id, tmp_chat.chat_id) in locked_keys,
                )
                for tmp_chat in tmp_proj.chats
            ),
        )
        for tmp_proj in projects_list
    )
    return (tmp_active_proj, tmp_active_chat, tmp_rows)

  def _sync_ui_and_title(
      self,
      projects_list: Sequence[manifest.ProjectRecord] | None = None,
      locked_keys: frozenset[tuple[str, str]] | None = None,
      snapshot: tuple[object, ...] | None = None,
  ) -> None:
    """Refreshes the sidebar tree and main window title from library state.

    Args:
      projects_list: Optional pre-fetched project list.
      locked_keys: Optional precomputed locked ``(project_id, chat_id)`` pairs.
      snapshot: Optional precomputed tree snapshot matching ``projects_list``.
    """
    if self._library is None:
      return
    tmp_projects = (
        self._library.list_projects()
        if projects_list is None
        else projects_list
    )
    tmp_locked = (
        self._library.locked_chat_keys(tmp_projects)
        if locked_keys is None
        else locked_keys
    )
    tmp_active_proj = (
        self._library.current_project.project_id
        if self._library.current_project is not None
        else None
    )
    tmp_active_chat = (
        self._library.current_chat.chat_id
        if self._library.current_chat is not None
        else None
    )
    self.widget.populate(
        tmp_projects,
        tmp_active_proj,
        tmp_active_chat,
        lambda tmp_pid, tmp_cid: (tmp_pid, tmp_cid) in tmp_locked,
    )
    self._last_tree_snapshot = (
        self._tree_snapshot(tmp_projects, tmp_locked)
        if snapshot is None
        else snapshot
    )
    tmp_title = self.window_title()
    if tmp_title:
      self._window.setWindowTitle(tmp_title)

  def _report_error(self, message: str) -> None:
    """Shows an inline error banner, reveals the dock, and opens a dialog.

    Args:
      message: Human-readable error message.
    """
    self.widget.show_notice(message)
    self._handling_visibility = True
    try:
      self.dock_panel.show()
    finally:
      self._handling_visibility = False
    if self._error_message_box is not None:
      self._error_message_box.close()
    tmp_box = QtWidgets.QMessageBox(self._window)
    tmp_box.setIcon(QtWidgets.QMessageBox.Icon.Warning)
    tmp_box.setWindowTitle("PyMOL+ Projects")
    tmp_box.setText(message)
    tmp_box.setModal(False)
    tmp_box.finished.connect(lambda _res: self._clear_error_box(tmp_box))
    self._error_message_box = tmp_box
    tmp_box.show()
    print(f" PyMOL+ Projects: {message}")

  def _clear_error_box(self, box: QtWidgets.QMessageBox) -> None:
    """Clears the saved reference once an error dialog closes.

    Args:
      box: Closed ``QMessageBox`` instance.
    """
    if self._error_message_box is box:
      self._error_message_box = None
    box.deleteLater()

  def list_projects(self) -> list[manifest.ProjectRecord]:
    """Lists all projects in the active library.

    Returns:
      Ordered list of ``ProjectRecord`` objects.
    """
    if self._library is None:
      return []
    return self._library.list_projects()

  def find_project(self, project_id: str) -> manifest.ProjectRecord | None:
    """Finds a project record by ``project_id`` in the active library.

    Args:
      project_id: Target project identifier.

    Returns:
      Matching ``ProjectRecord``, or None if absent.
    """
    for tmp_project in self.list_projects():
      if tmp_project.project_id == project_id:
        return tmp_project
    return None

  def find_chat(
      self,
      project_id: str,
      chat_id: str,
  ) -> tuple[manifest.ProjectRecord | None, manifest.ChatRecord | None]:
    """Finds a ``(project, chat)`` pair by identifiers in the active library.

    Args:
      project_id: Owning project identifier.
      chat_id: Target chat identifier.

    Returns:
      ``(project, chat)`` pair, with None for missing entries.
    """
    tmp_project = self.find_project(project_id)
    if tmp_project is None:
      return None, None
    for tmp_chat in tmp_project.chats:
      if tmp_chat.chat_id == chat_id:
        return tmp_project, tmp_chat
    return tmp_project, None

  def is_chat_locked(self, project_id: str, chat_id: str) -> bool:
    """Tells whether ``chat_id`` is locked by another PyMOL+ window.

    Args:
      project_id: Owning project identifier.
      chat_id: Chat identifier.

    Returns:
      True if locked by another process.
    """
    if self._library is None:
      return False
    return self._library.is_chat_locked(project_id, chat_id)

  def _run_library_action(
      self,
      action: Callable[[core.ProjectLibrary], object],
      *,
      default: object,
      sync_on_error: bool = False,
  ) -> object:
    """Runs a library operation with error notice reporting and UI sync.

    Args:
      action: Callable receiving the initialized ``ProjectLibrary``.
      default: Value returned when the library is uninitialized or fails.
      sync_on_error: Whether to refresh the sidebar even when ``action`` fails.

    Returns:
      Result of ``action``, or ``default`` when unavailable or failed.
    """
    if self._library is None:
      return default
    self.widget.clear_notice()
    try:
      tmp_result = action(self._library)
    except _LIBRARY_ACTION_ERRORS as exception:
      self._report_error(str(exception))
      if sync_on_error:
        self._sync_ui_and_title()
      return default
    self._sync_ui_and_title()
    return tmp_result

  def _run_library_command(
      self,
      action: Callable[[core.ProjectLibrary], object],
      *,
      sync_on_error: bool = False,
  ) -> bool:
    """Runs a side-effect-only library operation returning success status.

    Args:
      action: Callable receiving the initialized ``ProjectLibrary``.
      sync_on_error: Whether to refresh the sidebar even when ``action`` fails.

    Returns:
      True on success, False when uninitialized or failed.
    """
    return bool(
        self._run_library_action(
            lambda tmp_lib: (action(tmp_lib), True)[1],
            default=False,
            sync_on_error=sync_on_error,
        )
    )

  def create_project(self, title: str) -> manifest.ProjectRecord | None:
    """Creates a project and refreshes the sidebar.

    Args:
      title: Desired project title.

    Returns:
      Created ``ProjectRecord``, or None on failure.
    """
    return self._run_library_action(
        lambda tmp_lib: tmp_lib.create_project(title), default=None
    )

  def rename_project(
      self,
      project_id: str,
      new_title: str,
  ) -> manifest.ProjectRecord | None:
    """Renames a project and refreshes the sidebar and window title.

    Args:
      project_id: Target project identifier.
      new_title: New project title.

    Returns:
      Updated ``ProjectRecord``, or None on failure.
    """
    return self._run_library_action(
        lambda tmp_lib: tmp_lib.rename_project(project_id, new_title),
        default=None,
    )

  def delete_project(self, project_id: str) -> bool:
    """Moves ``project_id`` to trash and refreshes the sidebar.

    Args:
      project_id: Target project identifier.

    Returns:
      True on success, False on failure.
    """
    return self._run_library_command(
        lambda tmp_lib: tmp_lib.delete_project(project_id)
    )

  def create_chat(
      self,
      project_id: str | None = None,
      title: str | None = None,
  ) -> manifest.ChatRecord | None:
    """Creates a new chat in ``project_id`` (or current project) and opens it.

    Args:
      project_id: Target project id, or None for current project.
      title: Optional desired chat title.

    Returns:
      Created ``ChatRecord``, or None on failure.
    """
    return self._run_library_action(
        lambda tmp_lib: tmp_lib.create_chat(
            project_id=project_id, title=title, open_chat=True
        ),
        default=None,
    )

  def switch_to_chat(self, project_id: str, chat_id: str) -> bool:
    """Saves the current chat and switches the viewer to ``chat_id``.

    Args:
      project_id: Destination project identifier.
      chat_id: Destination chat identifier.

    Returns:
      True when switched, False when aborted (save failure or lock conflict).
    """
    return self._run_library_command(
        lambda tmp_lib: tmp_lib.open_chat(project_id, chat_id),
        sync_on_error=True,
    )

  def fork_chat(
      self,
      project_id: str,
      chat_id: str,
  ) -> manifest.ChatRecord | None:
    """Forks ``chat_id`` as ``"<title> (fork)"`` and opens the fork.

    Args:
      project_id: Owning project identifier.
      chat_id: Source chat identifier.

    Returns:
      Forked ``ChatRecord``, or None on failure.
    """
    return self._run_library_action(
        lambda tmp_lib: tmp_lib.fork_chat(project_id, chat_id),
        default=None,
    )

  def rename_chat(
      self,
      project_id: str,
      chat_id: str,
      new_title: str,
  ) -> manifest.ChatRecord | None:
    """Renames ``chat_id`` and updates the sidebar and window title.

    Args:
      project_id: Owning project identifier.
      chat_id: Target chat identifier.
      new_title: Desired new chat title.

    Returns:
      Updated ``ChatRecord``, or None on failure.
    """
    return self._run_library_action(
        lambda tmp_lib: tmp_lib.rename_chat(project_id, chat_id, new_title),
        default=None,
    )

  def move_chat(
      self,
      source_project_id: str,
      chat_id: str,
      target_project_id: str,
  ) -> manifest.ChatRecord | None:
    """Moves ``chat_id`` to ``target_project_id`` and refreshes the sidebar.

    Args:
      source_project_id: Source project identifier.
      chat_id: Chat identifier to move.
      target_project_id: Destination project identifier.

    Returns:
      Moved ``ChatRecord``, or None on failure.
    """
    return self._run_library_action(
        lambda tmp_lib: tmp_lib.move_chat(
            source_project_id, chat_id, target_project_id
        ),
        default=None,
    )

  def delete_chat(self, project_id: str, chat_id: str) -> bool:
    """Moves ``chat_id``'s session file to trash and refreshes the sidebar.

    Args:
      project_id: Owning project identifier.
      chat_id: Chat identifier to delete.

    Returns:
      True on success, False on failure.
    """
    return self._run_library_command(
        lambda tmp_lib: tmp_lib.delete_chat(project_id, chat_id)
    )

  def handle_load_dialog(self, fname: str, **kwargs: object) -> bool | None:
    """Routes ``load_dialog`` through asset copy or ``.pse`` chat import.

    Args:
      fname: File path or URL passed to ``load_dialog``.
      **kwargs: Additional keyword arguments for ``file_dialogs.load_dialog``.

    Returns:
      True/False from loading, or None if the library is not ready yet.
    """
    if self._library is None:
      self.initialize_library()
    if self._library is None:
      return None

    tmp_file_dialogs = importlib.import_module("pmg_qt.file_dialogs")
    tmp_kind = assets.classify_import_path(fname)
    if tmp_kind in ("url", "script"):
      tmp_result = tmp_file_dialogs.load_dialog(self._window, fname, **kwargs)
      if tmp_result:
        self._library.mark_dirty()
      return bool(tmp_result)

    tmp_source = pathlib.Path(fname)
    if tmp_kind == "session":
      tmp_merge_args: dict[str, object] | None = None
      if kwargs.get("partial", 0):
        tmp_merge_args = dict(kwargs)
      else:
        tmp_mode = (
            "new_chat"
            if self._library.is_current_session_empty()
            else ask_pse_open_mode(self._window, fname)
        )
        if tmp_mode == "cancel":
          return False
        if tmp_mode == "merge":
          tmp_merge_args = dict(kwargs)
          tmp_merge_args["partial"] = 1
      if tmp_merge_args is not None:
        tmp_result = tmp_file_dialogs.load_dialog(
            self._window, fname, **tmp_merge_args
        )
        if tmp_result:
          self._library.observe_tick()
          self._library.mark_dirty()
        return bool(tmp_result)
      try:
        self._library.import_pse_as_chat(tmp_source)
      except _LIBRARY_ACTION_ERRORS as exception:
        self._report_error(str(exception))
        return False
      self._sync_ui_and_title()
      return True

    tmp_load_path = fname
    if tmp_source.exists():
      tmp_should_copy = self._library.current_assets_dir is not None
      tmp_is_large, tmp_size = assets.is_large_file(tmp_source)
      if tmp_is_large:
        tmp_decision = ask_copy_large_file(self._window, fname, tmp_size)
        if tmp_decision == "cancel":
          return False
        tmp_should_copy = tmp_should_copy and tmp_decision == "copy"
      if tmp_should_copy and self._library.current_assets_dir is not None:
        try:
          tmp_load_path = str(
              assets.copy_asset_into_project(
                  tmp_source, self._library.current_assets_dir
              )
          )
        except OSError as exception:
          self._report_error(str(exception))
          return False

    tmp_result = tmp_file_dialogs.load_dialog(
        self._window, tmp_load_path, **kwargs
    )
    if tmp_result:
      self._library.mark_dirty()
    return bool(tmp_result)

  def handle_session_save(self) -> bool:
    """Saves the current chat immediately (``Ctrl+S`` / Save Session).

    Returns:
      True on success, False if saving failed.
    """
    return self._run_library_command(
        lambda tmp_lib: tmp_lib.save_current_chat()
    )

  def handle_session_save_as(self, fname: str = "") -> bool:
    """Exports a copy of the current session outside the library.

    Args:
      fname: Optional destination path; prompts with a save dialog if empty.

    Returns:
      True if exported, False if cancelled or failed.
    """
    if self._library is None:
      return False
    tmp_target = fname
    if not tmp_target:
      tmp_utils = importlib.import_module("pymol.Qt.utils")
      tmp_formats = ";;".join(
          [
              "PyMOL Session File (*.pse *.pze *.pse.gz)",
              "PyMOL Show File (*.psw *.pzw *.psw.gz)",
          ]
      )
      tmp_initial = getattr(self._window, "initialdir", "") or str(
          self._seam.documents_dir()
      )
      tmp_target = tmp_utils.getSaveFileNameWithExt(
          self._window,
          "Save Session As...",
          tmp_initial,
          filter=tmp_formats,
      )
    if not tmp_target:
      return False
    try:
      self._library.export_session(pathlib.Path(tmp_target))
    except (core.ProjectLibraryError, OSError) as exception:
      self._report_error(str(exception))
      return False
    return True

  def export_session_dialog(
      self,
      project_id: str,
      chat_id: str,
      destination: pathlib.Path | None = None,
  ) -> bool:
    """Exports a specific chat's ``.pse`` outside the library.

    Args:
      project_id: Owning project identifier.
      chat_id: Target chat identifier.
      destination: Optional destination path for testing without a file dialog.

    Returns:
      True if exported, False if cancelled or failed.
    """
    if self._library is None:
      return False
    if self._library.is_active_chat(project_id, chat_id):
      return self.handle_session_save_as(
          "" if destination is None else str(destination)
      )
    tmp_project, tmp_chat = self.find_chat(project_id, chat_id)
    if tmp_project is None or tmp_chat is None:
      return False
    tmp_target = destination
    if tmp_target is None:
      tmp_utils = importlib.import_module("pymol.Qt.utils")
      tmp_chosen = tmp_utils.getSaveFileNameWithExt(
          self._window,
          "Export Session...",
          str(self._seam.documents_dir()),
          filter="PyMOL Session File (*.pse)",
      )
      if not tmp_chosen:
        return False
      tmp_target = pathlib.Path(tmp_chosen)
    tmp_source = self._library.chat_session_path(tmp_project, tmp_chat)
    if not tmp_source.is_file():
      self._report_error("This session has not been saved yet.")
      return False
    try:
      tmp_target.parent.mkdir(parents=True, exist_ok=True)
      shutil.copy2(str(tmp_source), str(tmp_target))
    except OSError as exception:
      self._report_error(str(exception))
      return False
    return True

  def export_project_dialog(
      self,
      project_id: str,
      destination_zip: pathlib.Path | None = None,
  ) -> bool:
    """Exports ``project_id`` as a standalone ZIP archive.

    Args:
      project_id: Project identifier to export.
      destination_zip: Optional destination ``.zip`` path.

    Returns:
      True if exported, False if cancelled or failed.
    """
    if self._library is None:
      return False
    tmp_target = destination_zip
    if tmp_target is None:
      tmp_utils = importlib.import_module("pymol.Qt.utils")
      tmp_chosen = tmp_utils.getSaveFileNameWithExt(
          self._window,
          "Export Project...",
          str(self._seam.documents_dir()),
          filter="ZIP Archive (*.zip)",
      )
      if not tmp_chosen:
        return False
      tmp_target = pathlib.Path(tmp_chosen)
    try:
      self._library.export_project(project_id, tmp_target)
    except Exception as exception:
      self._report_error(str(exception))
      return False
    return True

  def import_project_dialog(
      self,
      source_zip: pathlib.Path | None = None,
  ) -> manifest.ProjectRecord | None:
    """Imports a project ZIP archive into the active library.

    Args:
      source_zip: Optional ZIP path; prompts with an open dialog if omitted.

    Returns:
      Imported ``ProjectRecord``, or None if cancelled or failed.
    """
    if self._library is None:
      self.initialize_library()
    if self._library is None:
      return None
    tmp_source = source_zip
    if tmp_source is None:
      tmp_chosen, _ = QtWidgets.QFileDialog.getOpenFileName(
          self._window,
          "Import Project...",
          str(self._seam.documents_dir()),
          "ZIP Archive (*.zip)",
      )
      if not tmp_chosen:
        return None
      tmp_source = pathlib.Path(tmp_chosen)
    try:
      tmp_record = self._library.import_project(tmp_source)
    except Exception as exception:
      self._report_error(str(exception))
      return None
    self._sync_ui_and_title()
    return tmp_record

  def choose_library_location(
      self,
      new_dir: pathlib.Path | None = None,
  ) -> bool:
    """Switches the active library root folder without moving files.

    Args:
      new_dir: Optional target folder; prompts with a directory dialog if None.

    Returns:
      True if switched, False if cancelled or saving the current chat failed.
    """
    if self._library is None:
      self.initialize_library()
    if self._library is None:
      return False
    tmp_target = new_dir
    if tmp_target is None:
      tmp_chosen = QtWidgets.QFileDialog.getExistingDirectory(
          self._window,
          "Library Location",
          str(self._library.root),
      )
      if not tmp_chosen:
        return False
      tmp_target = pathlib.Path(tmp_chosen)
    tmp_target = pathlib.Path(tmp_target)
    if tmp_target == self._library.root:
      return True
    tmp_previous_root = self._library.root
    try:
      self._library.close()
    except (core.ProjectLibraryError, OSError) as exception:
      self._report_error(str(exception))
      return False
    tmp_cmd = getattr(self._window, "cmd", pymol.cmd)
    tmp_new_library = core.ProjectLibrary(
        root=tmp_target,
        cmd_module=tmp_cmd,
        seam=self._seam,
    )
    try:
      tmp_new_library.open_startup_chat(has_launch_files=False)
    except _LIBRARY_ACTION_ERRORS as exception:
      tmp_restored = core.ProjectLibrary(
          root=tmp_previous_root,
          cmd_module=tmp_cmd,
          seam=self._seam,
      )
      try:
        tmp_restored.open_startup_chat(has_launch_files=False)
        self._library = tmp_restored
        self._sync_ui_and_title()
      except _LIBRARY_ACTION_ERRORS:
        pass
      self._report_error(str(exception))
      return False
    self._seam.store_library_dir(tmp_target)
    self._library = tmp_new_library
    self._sync_ui_and_title()
    return True

  def handle_window_close(self) -> bool:
    """Saves the current chat before closing PyMOL+; aborts close on error.

    Returns:
      True if closing may proceed, False if saving failed.
    """
    if self._library is None:
      return True
    try:
      self._library.close()
    except (core.ProjectLibraryError, OSError) as exception:
      self._report_error(str(exception))
      return False
    return True

  def handle_quit_command(self) -> None:
    """Best-effort save and lock release invoked during ``quit`` command."""
    if self._library is not None:
      self._library.best_effort_shutdown_save()

  def shutdown_best_effort(self) -> None:
    """Releases hooks and performs best-effort save at process exit."""
    assets.uninstall_fetchscript_hook()
    self.handle_quit_command()

  def record_setting_updates(self, setting_indices: Sequence[int]) -> None:
    """Records PyMOL setting indices changed during ``update_feedback``.

    Args:
      setting_indices: Changed setting indices from ``cmd.get_setting_updates``.
    """
    self._pending_setting_updates.extend(setting_indices)

  def on_tick(self, feedback: Sequence[str] = ()) -> None:
    """Runs deferred startup, dirty checks, auto-save, and lock refreshes.

    Args:
      feedback: Console feedback lines emitted since the previous tick.
    """
    if not self._initialized:
      if (
          self._deferred_completed
          or not self._defer_startup
          or not self._has_live_gl_widget()
      ):
        self.initialize_library()
        self._pending_setting_updates.clear()
      return
    if self._library is None:
      return

    tmp_updates = tuple(self._pending_setting_updates)
    self._pending_setting_updates.clear()
    self._library.observe_tick(setting_updates=tmp_updates, feedback=feedback)
    try:
      if self._library.maybe_autosave():
        self._sync_ui_and_title()
    except (core.ProjectLibraryError, OSError) as exception:
      self._report_error(str(exception))

    tmp_now = time.time()
    if tmp_now - self._last_lock_refresh >= LOCK_REFRESH_INTERVAL_SECONDS:
      self._last_lock_refresh = tmp_now
      tmp_projects = self._library.list_projects()
      tmp_locked = self._library.locked_chat_keys(tmp_projects)
      tmp_snapshot = self._tree_snapshot(tmp_projects, tmp_locked)
      if tmp_snapshot != self._last_tree_snapshot:
        self._sync_ui_and_title(tmp_projects, tmp_locked, tmp_snapshot)


def install(
    window: QtWidgets.QMainWindow,
    seam_override: seam.PlatformSeam | None = None,
    defer_startup: bool = True,
) -> ProjectsController:
  """Creates and installs the ``ProjectsController`` onto ``window``.

  Args:
    window: PyMOL's main Qt window.
    seam_override: Optional ``PlatformSeam`` override for testing.
    defer_startup: Whether startup chat opening waits for ``exec_deferred``.

  Returns:
    Installed ``ProjectsController`` instance.
  """
  tmp_seam = seam_override or seam.default_platform_seam(use_qt=True)
  return ProjectsController(
      window=window,
      platform_seam=tmp_seam,
      defer_startup=defer_startup,
  )
