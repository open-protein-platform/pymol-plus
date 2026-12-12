# Project library with chat-style sessions implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** PyMOL+ keeps all work in a project library: a sidebar on the left lists projects and their sessions ("chats"), every imported structure is copied into its project, every session saves itself, sessions can be forked, and projects can be exported and imported as ZIP files.

**Architecture:** A Qt-free package `modules/pymol3/_projects/` exposed through `modules/pymol3/projects.py` owns the library on disk (project folders, `project.json` manifests, per-chat lock files, switching by save and load, dirty fingerprinting and auto-saving, forking, asset copying, and ZIP export/import). A themed left sidebar in `modules/pymol3/_projects/sidebar.py` docks through `pymol3.ui.add_dock_panel(..., area="left", visible=False)` and registers through `pymol3.app`. Marked segments in `distribution/edited/pmg_qt/pymol_qt_gui.py` route `load_dialog`, `session_save`, `session_save_as`, `setting_callbacks[440]`, `update_feedback`, `closeEvent`, `confirm_quit`, and `quit_and_end_process` through `pymol3.projects` in the new GUI only.

**Architecture Diagram:**

```mermaid
graph TD
    subgraph "distribution/edited/pmg_qt/pymol_qt_gui.py"
        A["execapp() -> pymol3.app.start / ready"]
        B["update_feedback() -> setting_updates + pymol3.app.tick"]
        C["load_dialog / session_save / session_save_as / closeEvent / confirm_quit / quit_and_end_process"]
    end

    subgraph "modules/pymol3/"
        D["app.py (Feature registry & tick dispatch)"]
        E["ui.py (add_dock_panel area='left')"]
        F["projects.py (Qt-free facade, feature & GUI bridge)"]
        G["_projects/core.py, manifest.py, locks.py, archive.py, assets.py, naming.py, seam.py"]
        H["_projects/sidebar.py (Qt sidebar, dialogs, ProjectsController)"]
    end

    subgraph "PyMOL Core (pymol.cmd)"
        I["load / save / reinitialize / fetch_path / session_file / plugins.repository.fetchscript"]
    end

    A --> D
    B --> F
    B --> D
    C --> F
    D --> F
    F --> H
    H --> E
    H --> G
    G --> I
```

**Tech Stack:** Python 3.13, `zipfile`, `json`, `pathlib`, `pymol.Qt` (PySide6 6.9 in the app), `pymol3.app`, `pymol3.ui`, `pymol3._theme`, `pymol3._widgets`, `pymol3._icons`, Bazel (`rules_python`), pytest with Qt's `offscreen` platform.

**Spec:** [.opp/plans/features/project-library.md](file:///home/hannah/github_repos/pymol-plus/.opp/plans/features/project-library.md) (Issue #18).

## Global Constraints

- App: PySide6 stays at 6.9; Python 3.13; no new runtime dependencies.
- `distribution/edited/` holds upstream PyMOL files with marked edits (`BEGIN EDITED CODE SEGMENT`); no file under `modules/pymol/`, `modules/pmg_qt/`, `modules/pmg_tk/`, `modules/chempy/`, or `modules/pymol2/` changes.
- Never remove or change anything in PyMOL's existing command or Python API; only add. Classic GUI mode behaves identically to before.
- Python follows `opp-workflow:python-style` (2-space indent, 80-char line limit, `tmp_` locals, full-word names, docstrings on all modules/classes/functions/attributes, one import per line); `python3 .opp/style/check.py --committed` passes on the last push.
- Pull requests get the Bazel check only; `bazel test --lockfile_mode=off //...`, `bazel test --lockfile_mode=off //distribution/...`, and `bazel run --lockfile_mode=off //distribution:checks` pass.
- New files carry `SPDX-License-Identifier: BSD-3-Clause`.

## Review Focus

- **Losing work on switch or close.** A failed save must stop the switch or the close and say so, never discard the session. Covered by tests in `test_core.py`, `test_sidebar_ui.py`, and `test_gui_integration.py`.
- **A second PyMOL+ on the same library.** Two windows auto-saving the same chat overwrite each other. Per-chat lock files with stale-lock clearing keep other windows out; a second process starts in a new chat in `Unsorted`. Covered by tests in `test_locks_and_manifest.py`, `test_core.py`, and `test_sidebar_ui.py`.
- **Names from users.** Chat and project titles become file and folder names: characters invalid on Windows, reserved Windows device names, names differing only in case on macOS/Windows, and very long names. Covered by `test_naming_and_seam.py`.
- **Switching inherits state.** Loading the next session must not keep settings, wizards, or `fetch_path` of the previous one. Covered by `test_core.py`.
- **Startup timing & dirty detection.** Initial chat restore must happen after `exec_deferred()` so `.pymolrc` and `adapt_to_hardware()` do not overwrite project state, and color/representation/setting changes must mark the session dirty for auto-save. Covered by `test_core.py` and `test_gui_integration.py`.

## Scope

- `modules/pymol3/projects.py`
- `modules/pymol3/_projects/__init__.py`
- `modules/pymol3/_projects/naming.py`
- `modules/pymol3/_projects/seam.py`
- `modules/pymol3/_projects/locks.py`
- `modules/pymol3/_projects/manifest.py`
- `modules/pymol3/_projects/archive.py`
- `modules/pymol3/_projects/assets.py`
- `modules/pymol3/_projects/core.py`
- `modules/pymol3/_projects/sidebar.py`
- `modules/pymol3/app.py`
- `modules/pymol3/_theme.py`
- `modules/pymol3/_icons.py`
- `distribution/edited/pmg_qt/pymol_qt_gui.py`
- `tests/pymol3_app/test_app.py`
- `tests/pymol3_projects/**`
- `.opp/plans/project-library.md`

## Interfaces

- `pymol3._projects.naming`: `MAX_NAME_LENGTH`, `sanitize_name`, `unique_name`, `unique_filename`
- `pymol3._projects.seam`: `PlatformSeam`, `default_platform_seam`, `SETTINGS_ORGANIZATION`, `SETTINGS_APPLICATION`, `LIBRARY_LOCATION_KEY`, `SIDEBAR_VISIBLE_KEY`, `DEFAULT_LIBRARY_DIR_NAME`
- `pymol3._projects.locks`: `LOCKS_DIR_NAME`, `LOCK_STALE_SECONDS`, `ChatLockError`, `LockInfo`, `is_pid_alive`, `is_lock_stale`, `acquire_lock`, `refresh_lock`, `release_lock`, `is_locked_by_other`, `any_locked_by_other`
- `pymol3._projects.manifest`: `MANIFEST_FILENAME`, `ASSETS_DIR_NAME`, `SESSIONS_DIR_NAME`, `LIBRARY_STATE_FILENAME`, `MANIFEST_VERSION`, `ChatRecord`, `ProjectRecord`, `read_project_manifest`, `write_project_manifest`, `read_library_state`, `write_library_state`
- `pymol3._projects.archive`: `ArchiveError`, `export_project_zip`, `import_project_zip`
- `pymol3._projects.assets`: `LARGE_FILE_THRESHOLD_BYTES`, `classify_import_path`, `is_large_file`, `copy_asset_into_project`, `install_fetchscript_hook`, `uninstall_fetchscript_hook`
- `pymol3._projects.core`: `UNSORTED_PROJECT_NAME`, `DEFAULT_CHAT_TITLE`, `AUTOSAVE_INTERVAL_SECONDS`, `INTERNAL_SETTINGS`, `ProjectLibraryError`, `SaveFailedError`, `ProjectLibrary`
- `pymol3._projects.sidebar`: `ask_pse_open_mode`, `ask_copy_large_file`, `ProjectsSidebarWidget`, `ProjectsController`, `install`
- `pymol3.projects`: `FEATURE_NAME`, `PANEL_ID`, `PANEL_TITLE`, `FEATURE`, `start`, `ready`, `tick`, `handle_load_dialog`, `handle_session_save`, `handle_session_save_as`, `handle_window_close`, `handle_quit_command`, `handle_setting_updates`, `format_window_title`

---

### Task 1: Cross-Platform Naming and Platform Seam

**Files:**
- Create: `modules/pymol3/_projects/__init__.py`
- Create: `modules/pymol3/_projects/naming.py`
- Create: `modules/pymol3/_projects/seam.py`
- Create: `tests/pymol3_projects/__init__.py`
- Create: `tests/pymol3_projects/test_naming_and_seam.py`

**Interfaces:**
- Produces: `sanitize_name`, `unique_name`, `unique_filename`, `MAX_NAME_LENGTH`, `PlatformSeam`, `default_platform_seam`

- [ ] **Step 1: Write the failing tests** in `tests/pymol3_projects/test_naming_and_seam.py` covering Windows-invalid characters, reserved names, trailing dots/spaces, case-insensitive uniquification, long name truncation, non-Qt `.trash` fallback, Qt `moveToTrash` tuple/bool handling, and `QSettings` round-trip.
- [ ] **Step 2: Run tests to verify they fail.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=-k --test_arg=test_naming_and_seam`
  Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `naming.py` and `seam.py`**.
- [ ] **Step 4: Run tests and style check.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=-k --test_arg=test_naming_and_seam` and `python3 .opp/style/check.py --base origin/production`
  Expected: PASS, 0 style findings.
- [ ] **Step 5: Commit.**
  `git commit -m "feat(projects): add cross-platform naming and platform seam"`

---

### Task 2: Per-Chat Locks and Atomic Project Manifests

**Files:**
- Create: `modules/pymol3/_projects/locks.py`
- Create: `modules/pymol3/_projects/manifest.py`
- Create: `tests/pymol3_projects/test_locks_and_manifest.py`

**Interfaces:**
- Consumes: `naming.sanitize_name`, `naming.unique_name`
- Produces: `LOCKS_DIR_NAME`, `LOCK_STALE_SECONDS`, `ChatLockError`, `LockInfo`, `is_pid_alive`, `is_lock_stale`, `acquire_lock`, `refresh_lock`, `release_lock`, `is_locked_by_other`, `any_locked_by_other`, `ChatRecord`, `ProjectRecord`, `read_project_manifest`, `write_project_manifest`, `read_library_state`, `write_library_state`

- [ ] **Step 1: Write the failing tests** in `tests/pymol3_projects/test_locks_and_manifest.py` covering lock acquisition, refusal by second owner, heartbeat refresh, stale clearing (dead PID, expired heartbeat, corrupt JSON), owner-only release, `any_locked_by_other`, atomic manifest round-trip, newest-modified ordering, and reconciliation of external `.pse` files.
- [ ] **Step 2: Run tests to verify they fail.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=-k --test_arg=test_locks_and_manifest`
  Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `locks.py` and `manifest.py`**.
- [ ] **Step 4: Run tests and style check.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=-k --test_arg=test_locks_and_manifest` and `python3 .opp/style/check.py --base origin/production`
  Expected: PASS, 0 style findings.
- [ ] **Step 5: Commit.**
  `git commit -m "feat(projects): add per-chat lock files and atomic project manifests"`

---

### Task 3: Project ZIP Export and Safe Import

**Files:**
- Create: `modules/pymol3/_projects/archive.py`
- Create: `tests/pymol3_projects/test_archive.py`

**Interfaces:**
- Consumes: `locks.LOCKS_DIR_NAME`, `manifest.*`, `naming.sanitize_name`, `naming.unique_name`
- Produces: `ArchiveError`, `export_project_zip`, `import_project_zip`

- [ ] **Step 1: Write the failing tests** in `tests/pymol3_projects/test_archive.py` covering `.locks/` exclusion, full round-trip, duplicate project name suffixing (`"Kinase study 2"`), single top-level wrapper folder ZIPs, manifest synthesis when `project.json` is absent, and zip-slip / symlink / empty archive rejection.
- [ ] **Step 2: Run tests to verify they fail.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=-k --test_arg=test_archive`
  Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `archive.py`**.
- [ ] **Step 4: Run tests and style check.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=-k --test_arg=test_archive` and `python3 .opp/style/check.py --base origin/production`
  Expected: PASS, 0 style findings.
- [ ] **Step 5: Commit.**
  `git commit -m "feat(projects): add ZIP export and safe import for projects"`

---

### Task 4: Qt-Free Library Core and Public Facade

**Files:**
- Create: `modules/pymol3/_projects/core.py`
- Create: `modules/pymol3/projects.py`
- Create: `tests/pymol3_projects/conftest.py`
- Create: `tests/pymol3_projects/test_core.py`

**Interfaces:**
- Consumes: `naming`, `seam`, `locks`, `manifest`, `archive`
- Produces: `ProjectLibrary`, `ProjectLibraryError`, `SaveFailedError`, `UNSORTED_PROJECT_NAME`, `DEFAULT_CHAT_TITLE`, `AUTOSAVE_INTERVAL_SECONDS`, `INTERNAL_SETTINGS`, `pymol3.projects.FEATURE`

- [ ] **Step 1: Write the failing tests** in `tests/pymol3_projects/test_core.py` (including subprocess Qt-free import check, startup Unsorted + restore, second-process rule, state isolation across chat switches, failed-save abort, fork/rename/move/delete, `export_session`, dirty fingerprint + 5-min auto-save + CLI `load`/`save` `session_file` restore, and ZIP export/import round-trip).
- [ ] **Step 2: Run tests to verify they fail.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=-k --test_arg=test_core`
  Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `core.py` and `projects.py`**.
- [ ] **Step 4: Run tests and style check.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=-k --test_arg=test_core` and `python3 .opp/style/check.py --base origin/production`
  Expected: PASS, 0 style findings.
- [ ] **Step 5: Commit.**
  `git commit -m "feat(projects): add Qt-free ProjectLibrary core and public facade"`

---

### Task 5: Asset Import Pipeline and `fetchscript` Hook

**Files:**
- Create: `modules/pymol3/_projects/assets.py`
- Create: `tests/pymol3_projects/test_assets_and_hooks.py`

**Interfaces:**
- Consumes: `naming.sanitize_name`, `naming.unique_filename`
- Produces: `LARGE_FILE_THRESHOLD_BYTES`, `classify_import_path`, `is_large_file`, `copy_asset_into_project`, `install_fetchscript_hook`, `uninstall_fetchscript_hook`

- [ ] **Step 1: Write the failing tests** in `tests/pymol3_projects/test_assets_and_hooks.py` covering classification of structures/maps/alignments/trajectories/sessions/scripts/URLs, deduplicating copy, collision renaming, already-in-assets no-op, large file threshold, and `fetchscript` destination interception.
- [ ] **Step 2: Run tests to verify they fail.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=-k --test_arg=test_assets_and_hooks`
  Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement `assets.py`**.
- [ ] **Step 4: Run tests and style check.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=-k --test_arg=test_assets_and_hooks` and `python3 .opp/style/check.py --base origin/production`
  Expected: PASS, 0 style findings.
- [ ] **Step 5: Commit.**
  `git commit -m "feat(projects): add asset import classifier, deduplicating copier, and fetchscript hook"`

---

### Task 6: Themed Left Sidebar UI and Controller

**Files:**
- Modify: `modules/pymol3/_theme.py`
- Modify: `modules/pymol3/_icons.py`
- Create: `modules/pymol3/_projects/sidebar.py`
- Create: `tests/pymol3_projects/test_sidebar_ui.py`

**Interfaces:**
- Consumes: `pymol3._theme`, `pymol3._icons`, `pymol3._widgets`, `pymol3.ui`, `core`, `assets`, `seam`
- Produces: `ask_pse_open_mode`, `ask_copy_large_file`, `ProjectsSidebarWidget`, `ProjectsController`, `install`

- [ ] **Step 1: Write the failing tests** in `tests/pymol3_projects/test_sidebar_ui.py` covering sidebar population, active highlight, locked chat greyed state & block, New chat / New project / Fork / Rename / Move to / Delete / Unsorted protection, failed save notice keeping active chat, dark/light stylesheets, and `ask_pse_open_mode` options.
- [ ] **Step 2: Run tests to verify they fail.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=-k --test_arg=test_sidebar_ui`
  Expected: FAIL (`ModuleNotFoundError`).
- [ ] **Step 3: Implement theme stylesheet in `_theme.py`, icons in `_icons.py`, and `sidebar.py`**.
- [ ] **Step 4: Run tests and style check.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=-k --test_arg=test_sidebar_ui` and `python3 .opp/style/check.py --base origin/production`
  Expected: PASS, 0 style findings.
- [ ] **Step 5: Commit.**
  `git commit -m "feat(projects): add themed left sidebar widget and ProjectsController"`

---

### Task 7: Wire `pymol3.app` and `PyMOLQtGUI` Marked Hooks

**Files:**
- Modify: `modules/pymol3/app.py`
- Modify: `modules/pymol3/projects.py`
- Modify: `distribution/edited/pmg_qt/pymol_qt_gui.py`
- Modify: `tests/pymol3_app/test_app.py`
- Create: `tests/pymol3_projects/test_gui_integration.py`

**Interfaces:**
- Consumes: `sidebar.install`, `sidebar.ProjectsController`
- Produces: `app.FEATURE_MODULES` with `"pymol3.projects"`, `projects.handle_*` / `format_window_title`, marked segments in `PyMOLQtGUI`

- [ ] **Step 1: Write the failing tests** in `tests/pymol3_app/test_app.py` and `tests/pymol3_projects/test_gui_integration.py` covering `FEATURE_MODULES` inclusion, classic GUI non-interference, `load_dialog` routing (assets copy, scripts in place, URLs, >200 MB prompt, `.pse` open/merge), `Ctrl+S` / `Save Session As...`, `closeEvent` / `confirm_quit` / `quit_and_end_process`, `Library location...`, `Import project...`, and launch-file startup.
- [ ] **Step 2: Run tests to verify they fail.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=-k --test_arg="test_gui_integration or default_feature_modules_includes_projects"`
  Expected: FAIL.
- [ ] **Step 3: Wire `projects.py`, `app.py`, and `distribution/edited/pmg_qt/pymol_qt_gui.py`**.
- [ ] **Step 4: Run tests, `edited_base_test`, and style check.**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors`, `bazel test --lockfile_mode=off //distribution/edited:edited_base_test`, and `python3 .opp/style/check.py --base origin/production`
  Expected: PASS, 0 style findings.
- [ ] **Step 5: Commit.**
  `git commit -m "feat(projects): wire project library hooks into pymol3.app and PyMOLQtGUI"`

---

### Task 8: Full Verification, Whole-Branch Pro Review, and Finish

- [ ] **Step 1: Run full test & check suite:**
  - `bazel test --lockfile_mode=off //...`
  - `bazel test --lockfile_mode=off //distribution/...`
  - `bazel run --lockfile_mode=off //distribution:checks`
  - `python3 .opp/style/check.py --committed`
  - Verify `git diff --name-only origin/production..HEAD` modifies no upstream files under `modules/pymol/`, `modules/pmg_qt/`, `modules/pmg_tk/`, `modules/chempy/`, or `modules/pymol2/`.
- [ ] **Step 2: Dispatch `final-reviewer` over `MERGE_BASE..HEAD`.**
- [ ] **Step 3: Address any Critical/Important findings in one TDD pass, re-verify full suite, write walkthrough artifact, clean up `.superpowers/sdd/project-library/`, and finish with `superpowers:finishing-a-development-branch`.**
