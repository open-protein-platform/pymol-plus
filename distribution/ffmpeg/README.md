# Bundled LGPL FFmpeg Build

Builds minimal LGPL FFmpeg (`libvpx-vp9`, `mpeg1video`, `gif`, `png`, plus
`h264_mf` on Windows, `h264_videotoolbox` on macOS, and `libopenh264` behind
the lazy `PYMOL_OPENH264_PATH` loader stub on Linux and Windows).

## Files

- `versions.env`: Single source of truth for pinned FFmpeg, libvpx, and OpenH264 versions and SHA-256 checksums.
- `openh264_loader.c`: Static C stub lazily loading Cisco's OpenH264 library from `PYMOL_OPENH264_PATH` (`dlopen` / `LoadLibraryW`).
- `build_ffmpeg.sh`: Cross-platform build script (auto-detects host platform and temp directories).
- `verify_ffmpeg.py`: Verifies LGPL license/config, encoders/muxers, platform binary deps, and smoke encodes.
- `update_module_bazel.py`: Updates the four `http_archive` pins in `MODULE.bazel` and release tag in `THIRD-PARTY-NOTICES.txt` from a published release's `SHA256SUMS.txt`.
- `.github/workflows/ffmpeg.yaml`: Builds all four platforms + upstream sources into a draft pre-release.

## Local usage

```bash
# Build FFmpeg for the current host into ./ffmpeg-out-<platform>/
distribution/ffmpeg/build_ffmpeg.sh

# Verify a built binary (auto-detects host platform)
python3 distribution/ffmpeg/verify_ffmpeg.py --ffmpeg ./ffmpeg-out-<platform>/stage-<platform>/ffmpeg

# Run unit tests and lint/workflow checks
bazel test --lockfile_mode=off //distribution/ffmpeg/...
bazel run --lockfile_mode=off //distribution:checks
```

## Updating FFmpeg / libvpx / OpenH264

1. Update the version and SHA-256 in `versions.env` and merge the PR into `production`.
2. Run **Build FFmpeg** (`ffmpeg.yaml`) via `workflow_dispatch` and publish the draft release as a **pre-release** (so `docs.yaml` skips it).
3. Update `MODULE.bazel` and `distribution/licenses/THIRD-PARTY-NOTICES.txt` from the published `SHA256SUMS.txt`:

```bash
bazel run --lockfile_mode=off //distribution/ffmpeg:update_module_bazel -- ffmpeg-<version>-<build>
```
