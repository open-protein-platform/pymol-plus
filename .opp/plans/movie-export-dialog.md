# Movie Export Dialog Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace PyMOL's legacy `movieexport.ui` dialog in both Classic and New GUIs with a clean, Plugin-Manager-styled `MovieExportDialog` backed by shared PyMOL+ Qt widgets and theme tokens.

**Architecture:** Extract reusable Qt primitives (`ModernCheckBox`, `ToggleSwitch`, `_ModernToolTip`, `_ModernToolTipFilter`, `CONTROL_HEIGHT`) from `modules/pymol3/_plugins/_widgets.py` into `modules/pymol3/_widgets.py` (with re-exports so Plugin Manager stays unchanged), add a shared dialog base stylesheet helper plus `build_movie_export_stylesheet` to `modules/pymol3/_theme.py`, and implement `MovieExportDialog` in `modules/pymol3/_movie_dialog.py`. `distribution/edited/pmg_qt/file_dialogs.py` delegates `file_save_mpeg` via a 5-line marked edit and `distribution/edited/pmg_qt/forms/movieexport.ui` is deleted.

**Architecture Diagram:**

```mermaid
graph TD
    subgraph "modules/pymol3 (shared UI kit + dialog)"
        T[_theme.py] --> W[_widgets.py]
        W --> PW[_plugins/_widgets.py]
        T --> MD[_movie_dialog.py]
        W --> MD
        MV[movie.py] --> MD
    end
    subgraph "distribution/edited (minimal hook)"
        FD[pmg_qt/file_dialogs.py] --> MD
    end
    subgraph "tests/pymol3_movie"
        TM[test_movie_dialog.py] --> MD
        TE[test_edited_movie.py] --> FD
    end
```

**Tech Stack:** Python 3.13, PySide6 (`pymol.Qt`), `pymol3._theme`, `pymol3.movie`, Bazel, pytest (offscreen Qt).

**Spec:** Approved design from the 2026-12-06 conversation (Approach 1: shared PyMOL+ UI kit + `MovieExportDialog` in both Classic and New GUI, deleting `movieexport.ui`).

## Global Constraints

- Follow `opp-workflow:python-style`: 2-space indent, max 80 chars/line, single-line sorted absolute imports, `tmp_` locals, Google docstrings on all functions/classes/module constants (`1` blank line after imports under `modules/pymol3/` and `tests/`, `2` under `distribution/`).
- Preserve existing Classic & New GUI `file_save_mpeg(parent, _preselect=None)` entry points (`None`, `'png'`, `'mov'`) and headless `movie.produce` CLI behavior.
- Never import `pymol.Qt` at top level in non-GUI modules; `pymol3._movie_dialog` is imported lazily inside `file_save_mpeg`.
- Keep all `distribution/edited/` changes minimal and marked with `BEGIN EDITED CODE SEGMENT` / `END EDITED CODE SEGMENT`, and keep `distribution/edited/upstream.sha256` synchronized so `//distribution/edited:edited_base_test` passes.
- Pass `--lockfile_mode=off` to Bazel and never commit `MODULE.bazel.lock`.

## Review Focus

- **Qt binding import:** `MovieExportDialog` imports Qt via `import pymol.Qt` so tests under both PySide6 and offscreen CI pass cleanly.
- **Aspect-ratio lock & odd viewports:** Viewports with odd pixel dimensions round down cleanly to even widths/heights for video formats when `Viewport` or preset chips are clicked, without triggering infinite `valueChanged` recursion between `width_spin` and `height_spin`.
- **Non-blocking OpenH264 download & cancellation:** Downloading OpenH264 runs on a background thread polled by `QTimer` with a `threading.Event` cancel flag (no nested `processEvents` loop), and closing the dialog during download cancels cleanly without accessing deleted widgets.
- **Zero modal prompts during export flow:** Clicking Export MP4 when OpenH264 is needed and not ready highlights the inline OpenH264 card and reveals inline `Download & Export` / `Use WebM` / `Use GIF` actions instead of raising modal `QMessageBox` dialogs.
- **Upstream `edited_base_test` consistency:** Deleting `movieexport.ui` updates both `distribution/edited/upstream.sha256` and `distribution/bundle/BUILD.bazel` overlays so no stale reference remains.

---

### Task 1: Extract shared PyMOL+ UI kit (`_widgets.py` and `_theme.py`)

**Files:**
- Create: [`modules/pymol3/_widgets.py`](file:///home/hannah/github_repos/pymol-plus/modules/pymol3/_widgets.py)
- Modify: [`modules/pymol3/_plugins/_widgets.py`](file:///home/hannah/github_repos/pymol-plus/modules/pymol3/_plugins/_widgets.py)
- Modify: [`modules/pymol3/_theme.py`](file:///home/hannah/github_repos/pymol-plus/modules/pymol3/_theme.py)

- [ ] **Step 1:** Move `CONTROL_HEIGHT`, `ModernCheckBox`, `ToggleSwitch`, `_ModernToolTip`, and `_ModernToolTipFilter` into `modules/pymol3/_widgets.py` and re-export them from `modules/pymol3/_plugins/_widgets.py`.
- [ ] **Step 2:** Verify `bazel test --lockfile_mode=off //tests:pymol3_plugins_tests` passes.
- [ ] **Step 3:** Add `_build_dialog_base_stylesheet` and `build_movie_export_stylesheet` to `modules/pymol3/_theme.py`.
- [ ] **Step 4:** Commit `refactor(ui): extract shared PyMOL+ dialog widgets and theme base`.

### Task 2: Build `MovieExportDialog` and unit tests

**Files:**
- Create: [`modules/pymol3/_movie_dialog.py`](file:///home/hannah/github_repos/pymol-plus/modules/pymol3/_movie_dialog.py)
- Create: [`tests/pymol3_movie/test_movie_dialog.py`](file:///home/hannah/github_repos/pymol-plus/tests/pymol3_movie/test_movie_dialog.py)

- [ ] **Step 1:** Write offscreen Qt tests in `tests/pymol3_movie/test_movie_dialog.py` covering Dark/Light styling, format chips & quality toggle, resolution presets & aspect lock, inline OpenH264 card (show/hide, download, cancel, error, fallback to WebM/GIF), Advanced collapse/expand, and `cmd.movie.produce` / `cmd.mpng` export calls.
- [ ] **Step 2:** Run `bazel test --lockfile_mode=off //tests:tests` and confirm failure before implementation.
- [ ] **Step 3:** Implement `MovieExportDialog` and `show_movie_export_dialog` in `modules/pymol3/_movie_dialog.py`.
- [ ] **Step 4:** Run `bazel test --lockfile_mode=off //tests:tests` and confirm all tests pass.
- [ ] **Step 5:** Commit `feat(movie): add Plugin-Manager-style MovieExportDialog`.

### Task 3: Replace `distribution/edited/` legacy movie dialog with minimal hook

**Files:**
- Delete: `distribution/edited/pmg_qt/forms/movieexport.ui`
- Modify: [`distribution/edited/upstream.sha256`](file:///home/hannah/github_repos/pymol-plus/distribution/edited/upstream.sha256)
- Modify: [`distribution/bundle/BUILD.bazel`](file:///home/hannah/github_repos/pymol-plus/distribution/bundle/BUILD.bazel)
- Modify: [`distribution/edited/pmg_qt/file_dialogs.py`](file:///home/hannah/github_repos/pymol-plus/distribution/edited/pmg_qt/file_dialogs.py)
- Modify: [`tests/pymol3_movie/test_edited_movie.py`](file:///home/hannah/github_repos/pymol-plus/tests/pymol3_movie/test_edited_movie.py)

- [ ] **Step 1:** Delete `distribution/edited/pmg_qt/forms/movieexport.ui` and remove its entries in `upstream.sha256` and `distribution/bundle/BUILD.bazel`.
- [ ] **Step 2:** Restore `distribution/edited/pmg_qt/file_dialogs.py` to upstream except a 5-line marked edit in `file_save_mpeg` calling `pymol3._movie_dialog.show_movie_export_dialog(parent, preselect=_preselect)`.
- [ ] **Step 3:** Update `tests/pymol3_movie/test_edited_movie.py` to test delegation from `file_save_mpeg` to `show_movie_export_dialog`.
- [ ] **Step 4:** Run `bazel test --lockfile_mode=off //tests/... //distribution/edited/...` and verify `edited_base_test` and all pytest tests pass.
- [ ] **Step 5:** Commit `refactor(edited): delegate file_save_mpeg to pymol3 MovieExportDialog and drop movieexport.ui`.

### Task 4: Full verification and bundle build

- [ ] **Step 1:** Run `python3 .opp/style/check.py --committed --base origin/production` (`0` findings).
- [ ] **Step 2:** Run `bazel run --lockfile_mode=off //distribution:checks` (all checks pass).
- [ ] **Step 3:** Run `bazel test --lockfile_mode=off //tests/... //distribution/edited/... //distribution/bundle:ffmpeg_bundle_test //distribution/tests:bundle_smoke_test //distribution/checks/...`.
- [ ] **Step 4:** Run `bazel build --lockfile_mode=off //distribution/bundle`.
