# MP4 Export Step 1.1: FFmpeg Build Workflow Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the cross-platform LGPL FFmpeg build pipeline (`ffmpeg.yaml`, `build_ffmpeg.sh`, `openh264_loader.c`, and `verify_ffmpeg.py`) so Step 1.2 can publish verified FFmpeg binaries, sources, patches, and configure lines for all four PyMOL+ platforms as a draft pre-release.

**Architecture:** A small static C loader stub (`distribution/ffmpeg/openh264_loader.c`) implements OpenH264's six C entry points and lazily loads Cisco's downloaded shared library from `PYMOL_OPENH264_PATH` at runtime via `dlopen` / `LoadLibraryW`, keeping FFmpeg runnable for WebM/GIF/MPG without OpenH264 present. A cross-platform build script (`distribution/ffmpeg/build_ffmpeg.sh`) builds minimal LGPL FFmpeg `7.1.3` with `libvpx` `1.15.2` (and the loader stub on Linux/Windows, `h264_mf` on Windows, `h264_videotoolbox` on macOS 12+), verified by `distribution/ffmpeg/verify_ffmpeg.py` and orchestrated by `.github/workflows/ffmpeg.yaml`.

**Architecture Diagram:**

```mermaid
graph TD
    subgraph "GitHub Workflow (.github/workflows/ffmpeg.yaml)"
        A["metadata (tag, build_number)"] --> B["build-linux (manylinux_2_28)"]
        A --> C["build-macos (arm64, x86_64)"]
        A --> D["build-windows (MINGW64)"]
        A --> E["sources (tarballs + build scripts)"]
        B --> F["release (draft pre-release + SHA256SUMS.txt)"]
        C --> F
        D --> F
        E --> F
    end

    subgraph "Build & Verification (distribution/ffmpeg/)"
        G["build_ffmpeg.sh"] --> H["libvpx 1.15.2 (static)"]
        G --> I["openh264_loader.c -> libopenh264.a"]
        H --> J["FFmpeg 7.1.3 (LGPL)"]
        I --> J
        J --> K["verify_ffmpeg.py"]
    end

    B --> G
    C --> G
    D --> G
```

**Tech Stack:** C11 (`dlopen` / `LoadLibraryW`), POSIX shell (`bash`), Python 3.13, Bazel (`rules_cc`, `rules_python`, `--lockfile_mode=off`), GitHub Actions, FFmpeg `7.1.3`, libvpx `1.15.2`, Cisco OpenH264 `2.6.0` headers.

**Spec:** [mp4-export.md](file:///home/hannah/github_repos/pymol-plus/.opp/plans/features/mp4-export.md) (Issue #20, Step 1.1).

## Global Constraints

- App package and AppStream license: `BSD-3-Clause AND LGPL-3.0-only AND HPND`; no GPL or nonfree code in the bundle (`--disable-gpl --disable-nonfree --disable-autodetect`).
- New dependency versions only when they are at least 14 days old: FFmpeg `7.1.3`, libvpx `1.15.2`, OpenH264 `2.6.0`.
- macOS minimum `12.0` (`-mmacosx-version-min=12.0`, single-arch binaries); Linux binaries need at most glibc `2.28` (`manylinux_2_28`).
- Windows FFmpeg must not statically import `mfplat.dll`, `openh264*`, or MinGW runtime DLLs (`libgcc*`, `libstdc++*`, `libwinpthread*`).
- Python in `distribution/ffmpeg/` follows `opp-workflow:python-style` (2-space indent, 80-char line limit, `tmp_` locals, full-word names, Google docstrings, single-line absolute top-level imports, `SPDX-License-Identifier: BSD-3-Clause`).
- Pull requests get the Bazel check only; `ffmpeg.yaml` runs only on `workflow_dispatch` and `ffmpeg-*` tag pushes, never on `pull_request`, and creates a draft pre-release.
- Every `bazel` command runs with `--lockfile_mode=off`; `bazel run --lockfile_mode=off //distribution:checks` and `python3 .opp/style/check.py --committed` pass with 0 findings.

## Review Focus

- **Loader stub starting without `PYMOL_OPENH264_PATH`:** `ffmpeg` linked against the stub must start and encode WebM/GIF/MPG when `PYMOL_OPENH264_PATH` is unset, empty, or invalid, and fail cleanly with a clear error only when `libopenh264` is actually invoked.
- **Incomplete or missing Cisco binary:** Missing required symbols or an invalid path must return non-zero from `WelsCreateSVCEncoder` and zero from `WelsGetCodecVersion` without crashing.
- **GPL / nonfree or unwanted dynamic deps slipping in:** Configure flags, `-L`, `-buildconf`, `DT_NEEDED`/glibc, Mach-O arch/min-OS, and PE import checks must catch GPL, nonfree, Homebrew, `mfplat.dll`, or MinGW runtime DLL dependencies.
- **Included formats for PyMOL:** FFmpeg must include `libvpx_vp9`, `mpeg1video`, `gif`, `png`, and `null` muxer alongside the platform H.264 encoder(s).
- **Draft pre-release safety:** `ffmpeg.yaml` must never run on `pull_request`, must always publish `--draft --prerelease`, and must fail rather than overwrite an already published release.

## Scope

- `.opp/plans/features/mp4-export.md`
- `.opp/plans/mp4-export-ffmpeg-workflow.md`
- `distribution/checks/BUILD.bazel`
- `distribution/ffmpeg/BUILD.bazel`
- `distribution/ffmpeg/openh264_loader.c`
- `distribution/ffmpeg/fake_openh264.c`
- `distribution/ffmpeg/fake_incomplete_openh264.c`
- `distribution/ffmpeg/openh264_probe.c`
- `distribution/ffmpeg/openh264_loader_test.py`
- `distribution/ffmpeg/verify_ffmpeg.py`
- `distribution/ffmpeg/verify_ffmpeg_test.py`
- `distribution/ffmpeg/build_ffmpeg.sh`
- `distribution/ffmpeg/workflow_test.py`
- `.github/workflows/ffmpeg.yaml`
- `.github/workflows/build_app.yaml`
- `.github/workflows/bazel.yaml`
- `BUILD.bazel` (if exporting `.github/workflows/ffmpeg.yaml` for `workflow_test`)

## Interfaces

- `distribution/ffmpeg/openh264_loader.c`:
  - Env var: `PYMOL_OPENH264_PATH`
  - Functions: `WelsCreateSVCEncoder`, `WelsDestroySVCEncoder`, `WelsCreateDecoder`, `WelsDestroyDecoder`, `WelsGetCodecVersion`, `WelsGetCodecVersionEx`
- `distribution/ffmpeg/build_ffmpeg.sh`:
  - `--print-configure-flags --platform <linux-x86_64|macos-arm64|macos-x86_64|windows-x86_64>`
  - `--platform <p> --build-number <n> --work-dir <dir> --out-dir <dir>`
- `distribution/ffmpeg/verify_ffmpeg.py`:
  - `REQUIRED_ENCODERS`, `FORBIDDEN_ENCODERS`
  - `check_lgpl_build(license_output: str, buildconf_output: str) -> list[str]`
  - `parse_encoders(encoders_output: str) -> set[str]`
  - `check_encoders(encoders_output: str, platform: str) -> list[str]`
  - `check_windows_imports(imported_dlls: Sequence[str]) -> list[str]`
  - `check_macos_dylibs(otool_output: str) -> list[str]`
  - `verify_binary(ffmpeg_path: pathlib.Path, platform: str) -> list[str]`

---

### Task 1: Settle gaps in spec & write Step 1.1 plan

**Files:**
- Modify: [mp4-export.md](file:///home/hannah/github_repos/pymol-plus/.opp/plans/features/mp4-export.md)
- Create: [mp4-export-ffmpeg-workflow.md](file:///home/hannah/github_repos/pymol-plus/.opp/plans/mp4-export-ffmpeg-workflow.md)

**Interfaces:**
- Produces: Pinned versions, checksums, loader stub contract, and Step 1.1 task specifications.

- [ ] **Step 1:** Update `.opp/plans/features/mp4-export.md` with the settled gap resolutions (pinned versions, `PYMOL_OPENH264_PATH` loader stub, `h264_mf`/cache probing, `mpeg1video`/`png`/`null` muxer, `<app_root>/ffmpeg/` layout, About box credit).
- [ ] **Step 2:** Write `.opp/plans/mp4-export-ffmpeg-workflow.md` with Goal, Architecture, Global Constraints, Review Focus, Scope, Interfaces, and Tasks 1-4.
- [ ] **Step 3:** Verify baseline `bazel run --lockfile_mode=off //distribution:checks` and `bazel test --lockfile_mode=off //distribution/edited:all //distribution/launcher:all --test_output=errors` pass.
- [ ] **Step 4:** Commit: `git commit -m "docs(plan): settle mp4-export gaps and add step 1.1 workflow plan"`.

---

### Task 2: OpenH264 dynamic loader stub (`openh264_loader.c`) and Bazel tests

**Files:**
- Create: [BUILD.bazel](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/BUILD.bazel)
- Create: [openh264_loader.c](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/openh264_loader.c)
- Create: [fake_openh264.c](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/fake_openh264.c)
- Create: [fake_incomplete_openh264.c](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/fake_incomplete_openh264.c)
- Create: [openh264_probe.c](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/openh264_probe.c)
- Create: [openh264_loader_test.py](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/openh264_loader_test.py)
- Modify: [BUILD.bazel](file:///home/hannah/github_repos/pymol-plus/distribution/checks/BUILD.bazel)

**Interfaces:**
- Produces: `distribution/ffmpeg/openh264_loader.c` implementing `WelsCreateSVCEncoder`, `WelsDestroySVCEncoder`, `WelsCreateDecoder`, `WelsDestroyDecoder`, `WelsGetCodecVersion`, `WelsGetCodecVersionEx` via `PYMOL_OPENH264_PATH`.

- [ ] **Step 1: Write failing tests and minimal failing stub**
  Create `BUILD.bazel`, `fake_openh264.c`, `fake_incomplete_openh264.c`, `openh264_probe.c`, `openh264_loader_test.py`, and a stub `openh264_loader.c` that returns failure/zeros without loading.
- [ ] **Step 2: Run test to verify it fails**
  Run: `bazel test --lockfile_mode=off //distribution/ffmpeg:openh264_loader_test --test_output=errors`
  Expected: FAIL on delegation/diagnostic assertions.
- [ ] **Step 3: Implement `distribution/ffmpeg/openh264_loader.c` and register `:python_srcs` in `distribution/checks/BUILD.bazel`**
  Implement lazy thread-safe loading (`pthread_once` + `dlopen` on POSIX, `InitOnceExecuteOnce` + `_wgetenv` + `LoadLibraryW` on Windows).
- [ ] **Step 4: Run tests and checks**
  Run: `bazel test --lockfile_mode=off //distribution/ffmpeg:openh264_loader_test --test_output=errors`, `bazel run --lockfile_mode=off //distribution:checks`, and `python3 .opp/style/check.py --base production`.
  Expected: PASS, 0 findings.
- [ ] **Step 5: Commit**
  `git commit -m "feat(ffmpeg): add OpenH264 dynamic loader stub and Bazel tests"`

---

### Task 3: Cross-platform LGPL FFmpeg build script (`build_ffmpeg.sh`) and verifier (`verify_ffmpeg.py`)

**Files:**
- Create: [verify_ffmpeg.py](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/verify_ffmpeg.py)
- Create: [verify_ffmpeg_test.py](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/verify_ffmpeg_test.py)
- Create: [build_ffmpeg.sh](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/build_ffmpeg.sh)
- Modify: [BUILD.bazel](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/BUILD.bazel)

**Interfaces:**
- Consumes: `distribution/ffmpeg/openh264_loader.c`
- Produces: `build_ffmpeg.sh` and `verify_ffmpeg.py` functions and CLI.

- [ ] **Step 1: Write failing tests in `verify_ffmpeg_test.py`**
  Test `check_lgpl_build`, `check_encoders`, `check_windows_imports`, `check_macos_dylibs`, and `build_ffmpeg.sh --print-configure-flags` across all four platforms.
- [ ] **Step 2: Run test to verify it fails**
  Run: `bazel test --lockfile_mode=off //distribution/ffmpeg:verify_ffmpeg_test --test_output=errors`
  Expected: FAIL (module/script missing).
- [ ] **Step 3: Implement `verify_ffmpeg.py` and `build_ffmpeg.sh`**
- [ ] **Step 4: Run tests, ShellCheck/Ruff, and style check**
  Run: `bazel test --lockfile_mode=off //distribution/ffmpeg/... --test_output=errors`, `bazel run --lockfile_mode=off //distribution:checks`, and `python3 .opp/style/check.py --base production`.
  Expected: PASS, 0 findings.
- [ ] **Step 5: Commit**
  `git commit -m "feat(ffmpeg): add cross-platform LGPL build and verification scripts"`

---

### Task 4: `.github/workflows/ffmpeg.yaml`, CI filter updates, and workflow tests

**Files:**
- Create: [ffmpeg.yaml](file:///home/hannah/github_repos/pymol-plus/.github/workflows/ffmpeg.yaml)
- Modify: [build_app.yaml](file:///home/hannah/github_repos/pymol-plus/.github/workflows/build_app.yaml)
- Modify: [bazel.yaml](file:///home/hannah/github_repos/pymol-plus/.github/workflows/bazel.yaml)
- Create: [workflow_test.py](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/workflow_test.py)
- Modify: [BUILD.bazel](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/BUILD.bazel)
- Modify: [BUILD.bazel](file:///home/hannah/github_repos/pymol-plus/BUILD.bazel)

**Interfaces:**
- Consumes: `distribution/ffmpeg/build_ffmpeg.sh`, `distribution/ffmpeg/verify_ffmpeg.py`, `distribution/linux/elf.py`, `distribution/linux/dependencies.bzl`, `distribution/macos/macho.py`, `distribution/windows/pe_imports.py`
- Produces: `.github/workflows/ffmpeg.yaml` creating draft pre-releases `ffmpeg-<version>-<build>`.

- [ ] **Step 1: Write failing tests in `workflow_test.py`**
  Verify `ffmpeg.yaml` has no `pull_request` trigger, matches the pinned versions and SHA-256 checksums in `build_ffmpeg.sh`, passes `--draft --prerelease`, and covers all four platforms plus `sources`.
- [ ] **Step 2: Run test to verify it fails**
  Run: `bazel test --lockfile_mode=off //distribution/ffmpeg:workflow_test --test_output=errors`
  Expected: FAIL (`ffmpeg.yaml` missing).
- [ ] **Step 3: Create `.github/workflows/ffmpeg.yaml` and update `build_app.yaml` and `bazel.yaml`**
- [ ] **Step 4: Run tests, Actionlint/ShellCheck/Ruff, and style check**
  Run: `bazel run --lockfile_mode=off //distribution:checks`, `bazel test --lockfile_mode=off //distribution/ffmpeg/... //distribution/checks/... --test_output=errors`, and `python3 .opp/style/check.py --base production`.
  Expected: PASS, 0 findings.
- [ ] **Step 5: Commit**
  `git commit -m "ci(ffmpeg): add LGPL FFmpeg build and draft pre-release workflow"`
