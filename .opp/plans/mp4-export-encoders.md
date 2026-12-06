# MP4 Export Step 2: Encoder Choice and OpenH264 Download Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Enable out-of-the-box H.264 `.mp4`/`.mov` and VP9 `.webm` movie export across Windows, macOS, and Linux by adding `pymol3.movie` (encoder selection, `h264_mf` / user `libopenh264` probes, pinned Cisco OpenH264 download/cache/QSettings) and marked edits to PyMOL's `movie.py`, `file_dialogs.py`, `movieexport.ui`, and `pymol_qt_gui.py` (`show_about`).

**Architecture:** `modules/pymol3/movie.py` holds all pure PyMOL+ logic (importing `pymol.Qt` lazily only for `QSettings` so headless `pymol -c` works without Qt). Marked copies under `distribution/edited/` wire `movie.produce`/`_encode` to `pymol3.movie` (never opening a Qt dialog from `produce`), add WebM and the one-time Cisco OpenH264 prompt + checkbox to the Movie Export dialog, and display Cisco's credit in About PyMOL. `edited_base_test` and `overlays` expand to track both `.py` and `.ui` edits under `distribution/edited/pymol/` and `distribution/edited/pmg_qt/`.

**Architecture Diagram:**

```mermaid
graph TD
    subgraph "GUI Thread (distribution/edited/pmg_qt/)"
        A["movieexport.ui (WebM radio + OpenH264 checkbox)"] --> B["file_dialogs.py (one-time prompt, download, fallback)"]
        C["pymol_qt_gui.py (show_about Cisco credit)"]
    end

    subgraph "PyMOL+ Core (modules/pymol3/movie.py)"
        D["select_h264_encoder (libx264 > h264_mf > videotoolbox > libopenh264)"]
        E["download_openh264 / enable_openh264 (SHA-256 + QSettings)"]
        F["build_ffmpeg_args (yuv420p, +faststart, quality mapping)"]
        G["format_encode_error / missing_h264_message"]
    end

    subgraph "Encoder Thread (distribution/edited/pymol/movie.py)"
        H["produce() headless/API check -> CmdException"]
        I["_encode() -> build_ffmpeg_args + env PYMOL_OPENH264_PATH"]
    end

    B --> D
    B --> E
    H --> D
    I --> F
    I --> G
    C --> D
```

**Tech Stack:** Python 3.10+ (`modules/pymol3`), Python 3.13 (`distribution/`), `pymol.Qt` (PySide6 6.9), Bazel (`rules_python`, `--lockfile_mode=off`), pytest (`QT_QPA_PLATFORM=offscreen`), Cisco OpenH264 `v2.6.0`.

**Spec:** [mp4-export.md](file:///home/hannah/github_repos/pymol-plus/.opp/plans/features/mp4-export.md) (Issue #20, Step 2).

## Global Constraints

- `modules/pymol3/movie.py` and `tests/pymol3_movie/*.py` support Python 3.10+ (`from __future__ import annotations`) and import no Qt binding at module import time.
- Python in `modules/pymol3/` and `tests/pymol3_movie/` follows `opp-workflow:python-style` (2-space indent, 80-char line limit, `tmp_` locals, full-word names, Google docstrings, single-line absolute top-level imports, `# SPDX-License-Identifier: BSD-3-Clause`).
- Upstream `modules/pymol/` and `modules/pmg_qt/` stay untouched; edits go strictly into marked `# BEGIN EDITED CODE SEGMENT` / `<!-- BEGIN EDITED CODE SEGMENT -->` blocks under `distribution/edited/` with LF SHA-256 hashes recorded in `distribution/edited/upstream.sha256`.
- `edited_base_test`, `//distribution:checks`, `//tests`, and `python3 .opp/style/check.py --committed --base origin/production` must pass with 0 findings.
- Always pass `--lockfile_mode=off` to every `bazel` invocation.

## Review Focus

- **User ffmpeg without H.264 or with stubbed `libopenh264`:** Must fall back cleanly to the bundled ffmpeg instead of producing MPEG-4 Part 2 or crashing on Fedora `noopenh264`.
- **Windows N without Media Foundation H.264:** `ffmpeg -encoders` still lists `h264_mf`; `probe_h264_mf` must detect failure and fall back to OpenH264 cleanly.
- **Headless / wrong thread prompt safety:** `movie.produce` must never touch Qt or show a dialog; missing H.264 raises `CmdException` naming `pymol3.movie.enable_openh264()`.
- **Corrupt / tampered OpenH264 download or cache:** Checksum mismatch raises `ValueError`, leaves no partial/corrupt file in cache, and `cached_openh264_path` rejects tampered files.
- **One-time prompt & "Not now" fallback:** Declining saves `False` in `QSettings`, offers WebM/GIF fallback, and never re-opens the Cisco download prompt on subsequent exports unless re-enabled.

## Scope

- `.opp/plans/mp4-export-encoders.md`
- `modules/pymol3/movie.py`
- `tests/pymol3_movie/__init__.py`
- `tests/pymol3_movie/conftest.py`
- `tests/pymol3_movie/test_movie.py`
- `tests/pymol3_movie/test_edited_movie.py`
- `tests/BUILD.bazel`
- `distribution/edited/BUILD.bazel`
- `distribution/edited/upstream.sha256`
- `distribution/edited/pymol/movie.py`
- `distribution/edited/pmg_qt/file_dialogs.py`
- `distribution/edited/pmg_qt/forms/movieexport.ui`
- `distribution/edited/pmg_qt/pymol_qt_gui.py`
- `distribution/bundle/tests/edited_base_test.py`
- `distribution/bundle/BUILD.bazel`

## Interfaces

- `modules/pymol3/movie.py`:
  - `CISCO_CREDIT`, `OPENH264_ENV_VAR`, `BUNDLED_FFMPEG_ENV_VAR`, `OPENH264_VERSION`, `OPENH264_PROMPT_TEXT`, `OPENH264_ASSETS`
  - `OpenH264Asset`, `H264Selection`
  - `openh264_preference() -> bool | None`, `set_openh264_preference(enabled: bool) -> None`
  - `openh264_cache_dir(platform: str | None = None) -> pathlib.Path`
  - `cached_openh264_path(platform: str | None = None) -> pathlib.Path | None`
  - `download_openh264(platform: str | None = None, progress_callback: Callable[[int, int], None] | None = None, timeout: float = 60.0) -> pathlib.Path`
  - `enable_openh264(progress_callback: Callable[[int, int], None] | None = None) -> pathlib.Path`, `disable_openh264() -> None`
  - `bundled_ffmpeg_path() -> str | None`, `list_ffmpeg_encoders(ffmpeg_path: str) -> set[str]`
  - `probe_h264_mf(ffmpeg_path: str) -> bool`, `probe_user_openh264(ffmpeg_path: str) -> bool`
  - `select_h264_encoder(first_ffmpeg: str | None, bundled_ffmpeg: str | None = None, platform: str | None = None) -> H264Selection | None`
  - `needs_openh264_option(first_ffmpeg: str | None, bundled_ffmpeg: str | None = None, platform: str | None = None) -> bool`
  - `build_ffmpeg_args(...) -> tuple[list[str], dict[str, str]]`
  - `format_encode_error(encoder_name: str, returncode: int, stderr: str) -> str`
  - `missing_h264_message(platform: str | None = None) -> str`

---

### Task 1: `modules/pymol3/movie.py` and unit tests

**Files:**
- Create: [movie.py](file:///home/hannah/github_repos/pymol-plus/modules/pymol3/movie.py)
- Create: [__init__.py](file:///home/hannah/github_repos/pymol-plus/tests/pymol3_movie/__init__.py)
- Create: [conftest.py](file:///home/hannah/github_repos/pymol-plus/tests/pymol3_movie/conftest.py)
- Create: [test_movie.py](file:///home/hannah/github_repos/pymol-plus/tests/pymol3_movie/test_movie.py)

**Interfaces:**
- Produces: all `pymol3.movie` public symbols listed in `## Interfaces`.

- [ ] **Step 1: Write failing unit tests in `tests/pymol3_movie/test_movie.py` and minimal stub `modules/pymol3/movie.py`**
- [ ] **Step 2: Run tests to verify RED**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=tests/pymol3_movie/test_movie.py`
  Expected: FAIL.
- [ ] **Step 3: Implement `modules/pymol3/movie.py`**
- [ ] **Step 4: Run tests, ruff/checks, and style check**
  Run: `bazel test --lockfile_mode=off //tests --test_output=errors --test_arg=tests/pymol3_movie/test_movie.py`, `bazel run --lockfile_mode=off //distribution:checks`, `python3 .opp/style/check.py --base production`.
  Expected: PASS, 0 findings.
- [ ] **Step 5: Commit**
  `git commit -m "feat(movie): add pymol3.movie encoder selection and OpenH264 manager"`

---

### Task 2: Extend `distribution/edited/` infrastructure and add marked copies

**Files:**
- Modify: [BUILD.bazel](file:///home/hannah/github_repos/pymol-plus/distribution/edited/BUILD.bazel)
- Modify: [edited_base_test.py](file:///home/hannah/github_repos/pymol-plus/distribution/bundle/tests/edited_base_test.py)
- Modify: [upstream.sha256](file:///home/hannah/github_repos/pymol-plus/distribution/edited/upstream.sha256)
- Modify: [BUILD.bazel](file:///home/hannah/github_repos/pymol-plus/distribution/bundle/BUILD.bazel)
- Modify: [BUILD.bazel](file:///home/hannah/github_repos/pymol-plus/tests/BUILD.bazel)
- Create: [movie.py](file:///home/hannah/github_repos/pymol-plus/distribution/edited/pymol/movie.py)
- Create: [file_dialogs.py](file:///home/hannah/github_repos/pymol-plus/distribution/edited/pmg_qt/file_dialogs.py)
- Create: [movieexport.ui](file:///home/hannah/github_repos/pymol-plus/distribution/edited/pmg_qt/forms/movieexport.ui)
- Modify: [pymol_qt_gui.py](file:///home/hannah/github_repos/pymol-plus/distribution/edited/pmg_qt/pymol_qt_gui.py)
- Create: [test_edited_movie.py](file:///home/hannah/github_repos/pymol-plus/tests/pymol3_movie/test_edited_movie.py)

**Interfaces:**
- Consumes: `pymol3.movie`
- Produces: edited copies, overlays, `edited_base_test` `.ui` + `pymol/` coverage, and GUI/headless integration tests.

- [ ] **Step 1: Write failing tests in `tests/pymol3_movie/test_edited_movie.py`**
- [ ] **Step 2: Run tests to verify RED**
  Run: `bazel test --lockfile_mode=off //distribution/edited:edited_base_test //tests --test_output=errors --test_arg=tests/pymol3_movie/`
  Expected: FAIL.
- [ ] **Step 3: Implement edited copies, `edited_base_test.py`, `upstream.sha256`, and `BUILD.bazel` updates**
- [ ] **Step 4: Run full test suite, `//distribution:checks`, and style check**
  Run: `bazel test --lockfile_mode=off //distribution/edited:all //distribution/bundle:assemble_bundle_test //tests --test_output=errors`, `bazel run --lockfile_mode=off //distribution:checks`, `python3 .opp/style/check.py --base production`.
  Expected: PASS, 0 findings.
- [ ] **Step 5: Commit**
  `git commit -m "feat(movie): add edited movie export encoder selection, WebM, and OpenH264 dialog"`
