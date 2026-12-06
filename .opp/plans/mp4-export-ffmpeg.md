# Step 1.3: Bundle LGPL FFmpeg (`mp4-export-ffmpeg`)

Implements Step 1.3 of [mp4-export.md](file:///home/hannah/github_repos/pymol-plus/.opp/plans/features/mp4-export.md) on branch `mp4-export-ffmpeg` (part of `#20`).

## Goal

Bundle the verified, minimal LGPL FFmpeg `7.1.3` builds (published by Step 1.2 under tag `ffmpeg-7.1.3-1`) into the PyMOL-Open-Source app on Windows, macOS (`arm64` and `x86_64`), and Linux (`x86_64`), put `ffmpeg/` on `PATH` and `PYMOL_BUNDLED_FFMPEG` via `startup_wrapper.py`, document FFmpeg/libvpx/OpenH264 in `licenses/THIRD-PARTY-NOTICES.txt`, and verify encoders, licences, and headless movie export in Bazel tests.

## Tasks

### Task 1: Independent foundation (executable before `ffmpeg-7.1.3-1` is published)
- Create [BUILD.ffmpeg.bazel](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/BUILD.ffmpeg.bazel) and export it in [BUILD.bazel](file:///home/hannah/github_repos/pymol-plus/distribution/ffmpeg/BUILD.bazel).
- Add `_add_bundled_ffmpeg_to_path()` and `BUNDLED_FFMPEG_VARIABLE = "PYMOL_BUNDLED_FFMPEG"` to [startup_wrapper.py](file:///home/hannah/github_repos/pymol-plus/distribution/edited/pymol/startup_wrapper.py), appending `<PYMOL_APP_ROOT>/ffmpeg` after user `PATH` entries and setting `PYMOL_BUNDLED_FFMPEG` (`setdefault`) when the binary exists; test via TDD in [startup_wrapper_test.py](file:///home/hannah/github_repos/pymol-plus/distribution/edited/startup_wrapper_test.py).
- Add the FFmpeg (`LGPL v2.1+`, `--disable-gpl --disable-nonfree`), `libvpx` (`BSD-3-Clause`), OpenH264 headers (`BSD-2-Clause`), Cisco attribution (`OpenH264 Video Codec provided by Cisco Systems, Inc.`), and exact source pointer (`https://github.com/open-protein-platform/pymol-plus/releases/tag/ffmpeg-7.1.3-1`) to [THIRD-PARTY-NOTICES.txt](file:///home/hannah/github_repos/pymol-plus/distribution/licenses/THIRD-PARTY-NOTICES.txt).

### Task 2: Wire published FFmpeg archives and bundle tests (after PR #35 merges & `ffmpeg-7.1.3-1` pre-release is published)
- Rebase `mp4-export-ffmpeg` onto `origin/production`.
- Add pinned `http_archive`s (`ffmpeg_linux_x86_64`, `ffmpeg_macos_arm64`, `ffmpeg_macos_x86_64`, `ffmpeg_windows_x86_64`) in `MODULE.bazel` using the published pre-release URLs and SHA-256 checksums.
- Bundle `ffmpeg/ffmpeg` (`ffmpeg/ffmpeg.exe` on Windows) and `licenses/ffmpeg/*` (LGPL/BSD licence texts + `configure-*.txt`) in `distribution/bundle/BUILD.bazel`.
- Add `distribution/bundle/tests/ffmpeg_bundle_test.py` (+ `py_test` in `distribution/bundle/BUILD.bazel`) verifying expected encoders, absence of `--enable-gpl` / GPL encoders, LGPL licence files, and headless WebM/GIF encode without OpenH264.
- Extend `distribution/tests/smoke_test.py` with FFmpeg binary/licence checks and headless WebM (all platforms) + MP4 (Windows/macOS) smoke export.

## Review Focus

- `PYMOL_APP_ROOT/ffmpeg` is **appended** to `PATH` (never prepended) so a user-installed `ffmpeg` takes precedence.
- Bundle contains no GPL encoders (`--enable-gpl` absent in `ffmpeg -version` / configure line) and keeps all FFmpeg/libvpx/OpenH264 licence texts + configure line inside `licenses/ffmpeg/`.
- Existing platform checks (`//distribution/linux:linux_libraries_test` glibc <= 2.28, `//distribution/macos:app_checks_test` macOS 12 + single-arch, `//distribution/windows:msvc_runtime_test`) cover the bundled `ffmpeg` binary automatically.
