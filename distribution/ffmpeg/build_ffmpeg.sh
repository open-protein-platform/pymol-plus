#!/usr/bin/env bash
# SPDX-License-Identifier: BSD-3-Clause
# Builds minimal LGPL FFmpeg with libvpx and (on Linux and Windows) the
# OpenH264 dynamic loader stub. Versions and checksums live in versions.env.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
FFMPEG_VERSION=""
FFMPEG_SHA256=""
LIBVPX_VERSION=""
LIBVPX_SHA256=""
OPENH264_VERSION=""
OPENH264_SHA256=""
while IFS='=' read -r key value; do
  value="${value%$'\r'}"
  case "$key" in
    ''|'#'*) continue ;;
    FFMPEG_VERSION|FFMPEG_SHA256|LIBVPX_VERSION|LIBVPX_SHA256|OPENH264_VERSION|OPENH264_SHA256)
      printf -v "$key" '%s' "$value"
      ;;
  esac
done < "${SCRIPT_DIR}/versions.env"

usage() {
  cat <<'EOF'
Usage: build_ffmpeg.sh [OPTIONS]

Build minimal LGPL FFmpeg with static libvpx and the OpenH264 loader stub.

Options:
  --platform <name>       Target platform: linux-x86_64, macos-arm64,
                          macos-x86_64, or windows-x86_64 (default: host)
  --build-number <n>      Build suffix for release archives (default: 1)
  --work-dir <dir>        Scratch directory for downloads/builds (default: temp)
  --out-dir <dir>         Output directory for archives (default: ./ffmpeg-out-<platform>)
  --print-configure-flags Print FFmpeg ./configure flags and exit
  -h, --help              Show this help and exit
EOF
}

detect_platform() {
  local sys=""
  local arch=""
  sys="$(uname -s)"
  arch="$(uname -m)"
  case "$sys" in
    Linux)
      if [ "$arch" = "x86_64" ]; then
        echo "linux-x86_64"
        return 0
      fi
      ;;
    Darwin)
      if [ "$arch" = "arm64" ]; then
        echo "macos-arm64"
        return 0
      elif [ "$arch" = "x86_64" ]; then
        echo "macos-x86_64"
        return 0
      fi
      ;;
    MINGW*|MSYS*|CYGWIN*)
      if [ "$arch" = "x86_64" ]; then
        echo "windows-x86_64"
        return 0
      fi
      ;;
  esac
  echo "Unsupported host platform: ${sys} (${arch}); pass --platform explicitly" >&2
  return 2
}

require_arg() {
  if [ "$#" -lt 2 ] || [ -z "${2:-}" ]; then
    echo "Option ${1} requires a value" >&2
    exit 2
  fi
}

PLATFORM=""
BUILD_NUMBER="1"
WORK_DIR=""
OUT_DIR=""
PRINT_FLAGS=0

while [ "$#" -gt 0 ]; do
  case "$1" in
    --platform)
      require_arg "$@"
      PLATFORM="$2"
      shift 2
      ;;
    --build-number)
      require_arg "$@"
      BUILD_NUMBER="$2"
      shift 2
      ;;
    --work-dir)
      require_arg "$@"
      WORK_DIR="$2"
      shift 2
      ;;
    --out-dir)
      require_arg "$@"
      OUT_DIR="$2"
      shift 2
      ;;
    --print-configure-flags)
      PRINT_FLAGS=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [ -z "$PLATFORM" ]; then
  PLATFORM="$(detect_platform)"
fi

case "$PLATFORM" in
  linux-x86_64|macos-arm64|macos-x86_64|windows-x86_64) ;;
  *)
    echo "Expected --platform to be one of linux-x86_64, macos-arm64, macos-x86_64, windows-x86_64; got '${PLATFORM}'" >&2
    exit 2
    ;;
esac

configure_flags() {
  local flags=(
    "--pkg-config-flags=--static"
    "--disable-gpl"
    "--disable-nonfree"
    "--disable-everything"
    "--disable-autodetect"
    "--disable-doc"
    "--disable-debug"
    "--disable-network"
    "--disable-ffplay"
    "--disable-ffprobe"
    "--disable-avdevice"
    "--disable-swresample"
    "--disable-postproc"
    "--enable-ffmpeg"
    "--enable-avcodec"
    "--enable-avformat"
    "--enable-avutil"
    "--enable-avfilter"
    "--enable-swscale"
    "--enable-zlib"
    "--enable-protocol=file,pipe"
    "--enable-demuxer=image2,rawvideo"
    "--enable-muxer=mp4,mov,webm,gif,mpeg1system,image2,null"
    "--enable-decoder=png,rawvideo"
    "--enable-encoder=png,gif,mpeg1video,libvpx_vp9"
    "--enable-filter=fps,scale,format,palettegen,paletteuse,null"
    "--enable-libvpx"
  )
  case "$PLATFORM" in
    linux-x86_64)
      flags+=(
        "--enable-libopenh264"
        "--enable-encoder=libopenh264"
      )
      ;;
    macos-arm64|macos-x86_64)
      flags+=(
        "--enable-videotoolbox"
        "--enable-encoder=h264_videotoolbox"
        "--extra-cflags=-mmacosx-version-min=12.0"
        "--extra-ldflags=-mmacosx-version-min=12.0"
      )
      ;;
    windows-x86_64)
      flags+=(
        "--enable-mediafoundation"
        "--enable-encoder=h264_mf"
        "--enable-libopenh264"
        "--enable-encoder=libopenh264"
        "--extra-ldflags=-static"
      )
      ;;
  esac
  printf '%s\n' "${flags[@]}"
}

if [ "$PRINT_FLAGS" -eq 1 ]; then
  configure_flags
  exit 0
fi

if [ -z "$WORK_DIR" ]; then
  WORK_DIR="${TMPDIR:-/tmp}/pymol-ffmpeg-work-${PLATFORM}"
fi
if [ -z "$OUT_DIR" ]; then
  OUT_DIR="${PWD}/ffmpeg-out-${PLATFORM}"
fi

cpu_count() {
  if command -v nproc > /dev/null 2>&1; then
    nproc
  elif command -v sysctl > /dev/null 2>&1; then
    sysctl -n hw.ncpu
  else
    echo 4
  fi
}

verify_sha256() {
  local file="$1"
  local expected="$2"
  local actual=""
  if command -v sha256sum > /dev/null 2>&1; then
    actual="$(sha256sum "$file" | awk '{print $1}')"
  else
    actual="$(shasum -a 256 "$file" | awk '{print $1}')"
  fi
  if [ "$actual" != "$expected" ]; then
    echo "SHA-256 mismatch for ${file}: expected ${expected}, got ${actual}" >&2
    exit 1
  fi
}

download_checked() {
  local url="$1"
  local dest="$2"
  local sha256="$3"
  mkdir -p "$(dirname "$dest")"
  if [ ! -f "$dest" ]; then
    curl -fsSL --retry 3 --retry-delay 5 -o "$dest" "$url"
  fi
  verify_sha256 "$dest" "$sha256"
}

mkdir -p "$WORK_DIR" "$OUT_DIR"
WORK_DIR="$(cd "$WORK_DIR" && pwd)"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
PREFIX="${WORK_DIR}/prefix"
SRC_DIR="${WORK_DIR}/src"
mkdir -p "$PREFIX" "$SRC_DIR"
JOBS="$(cpu_count)"

FFMPEG_TAR="${WORK_DIR}/downloads/ffmpeg-${FFMPEG_VERSION}.tar.xz"
LIBVPX_TAR="${WORK_DIR}/downloads/libvpx-${LIBVPX_VERSION}.tar.gz"

download_checked "https://ffmpeg.org/releases/ffmpeg-${FFMPEG_VERSION}.tar.xz" "$FFMPEG_TAR" "$FFMPEG_SHA256"
download_checked "https://github.com/webmproject/libvpx/archive/refs/tags/v${LIBVPX_VERSION}.tar.gz" "$LIBVPX_TAR" "$LIBVPX_SHA256"

if [ "$PLATFORM" = "macos-arm64" ] || [ "$PLATFORM" = "macos-x86_64" ]; then
  export MACOSX_DEPLOYMENT_TARGET="12.0"
  export CFLAGS="-mmacosx-version-min=12.0"
  export CXXFLAGS="-mmacosx-version-min=12.0"
  export LDFLAGS="-mmacosx-version-min=12.0"
fi

# 1. Static libvpx (VP9 encoder only)
rm -rf "${SRC_DIR}/libvpx-${LIBVPX_VERSION}"
tar -xzf "$LIBVPX_TAR" -C "$SRC_DIR"
pushd "${SRC_DIR}/libvpx-${LIBVPX_VERSION}" > /dev/null
VPX_ARGS=(
  "--prefix=${PREFIX}"
  "--disable-shared"
  "--enable-static"
  "--disable-examples"
  "--disable-tools"
  "--disable-unit-tests"
  "--disable-docs"
  "--disable-vp8"
  "--enable-vp9-encoder"
  "--disable-vp9-decoder"
)
if [ "$PLATFORM" = "linux-x86_64" ]; then
  VPX_ARGS+=("--enable-pic")
fi
if [ "$PLATFORM" = "macos-arm64" ] || [ "$PLATFORM" = "macos-x86_64" ]; then
  VPX_ARGS+=("--extra-cflags=-mmacosx-version-min=12.0")
fi
./configure "${VPX_ARGS[@]}"
make -j"$JOBS"
make install
popd > /dev/null

# 2. Static OpenH264 loader stub (Linux and Windows)
if [ "$PLATFORM" = "linux-x86_64" ] || [ "$PLATFORM" = "windows-x86_64" ]; then
  OPENH264_TAR="${WORK_DIR}/downloads/openh264-${OPENH264_VERSION}.tar.gz"
  download_checked "https://github.com/cisco/openh264/archive/refs/tags/v${OPENH264_VERSION}.tar.gz" "$OPENH264_TAR" "$OPENH264_SHA256"
  rm -rf "${SRC_DIR}/openh264-${OPENH264_VERSION}"
  tar -xzf "$OPENH264_TAR" -C "$SRC_DIR"
  mkdir -p "${PREFIX}/include/wels" "${PREFIX}/lib/pkgconfig"
  cp "${SRC_DIR}/openh264-${OPENH264_VERSION}/codec/api/wels/"*.h "${PREFIX}/include/wels/"
  CC_BIN="${CC:-}"
  if [ -z "$CC_BIN" ]; then
    if command -v gcc > /dev/null 2>&1; then
      CC_BIN="gcc"
    else
      CC_BIN="cc"
    fi
  fi
  AR_BIN="${AR:-ar}"
  OBJ_PATH="${WORK_DIR}/openh264_loader.o"
  LOADER_CFLAGS=(-std=c11 -O2 -Wall -Wextra)
  if [ "$PLATFORM" = "linux-x86_64" ]; then
    LOADER_CFLAGS+=(-fPIC)
  fi
  "$CC_BIN" "${LOADER_CFLAGS[@]}" \
    -DPYMOL_OPENH264_WITH_HEADERS \
    -I"${PREFIX}/include" \
    -c "${SCRIPT_DIR}/openh264_loader.c" \
    -o "$OBJ_PATH"
  "$AR_BIN" rcs "${PREFIX}/lib/libopenh264.a" "$OBJ_PATH"

  LIBS_PRIVATE=""
  if [ "$PLATFORM" = "linux-x86_64" ]; then
    LIBS_PRIVATE="-ldl -lpthread"
  fi
  cat > "${PREFIX}/lib/pkgconfig/openh264.pc" <<EOF
prefix=${PREFIX}
libdir=\${prefix}/lib
includedir=\${prefix}/include

Name: OpenH264
Description: PyMOL+ dynamic loader stub for Cisco OpenH264
Version: ${OPENH264_VERSION}
Libs: -L\${libdir} -lopenh264
Libs.private: ${LIBS_PRIVATE}
Cflags: -I\${includedir}
EOF
fi

# 3. Minimal LGPL FFmpeg
rm -rf "${SRC_DIR}/ffmpeg-${FFMPEG_VERSION}"
tar -xJf "$FFMPEG_TAR" -C "$SRC_DIR"
pushd "${SRC_DIR}/ffmpeg-${FFMPEG_VERSION}" > /dev/null

FLAGS=()
while IFS= read -r line; do
  FLAGS+=("$line")
done < <(configure_flags)

export PKG_CONFIG_LIBDIR="${PREFIX}/lib/pkgconfig"
unset PKG_CONFIG_PATH || true

./configure "--prefix=${PREFIX}" "${FLAGS[@]}"
make -j"$JOBS"
make install
popd > /dev/null

CONFIGURE_TXT="${OUT_DIR}/configure-${PLATFORM}.txt"
{
  echo "# Platform: ${PLATFORM}"
  echo "# FFmpeg: ${FFMPEG_VERSION} (sha256:${FFMPEG_SHA256})"
  echo "# libvpx: ${LIBVPX_VERSION} (sha256:${LIBVPX_SHA256})"
  if [ "$PLATFORM" = "linux-x86_64" ] || [ "$PLATFORM" = "windows-x86_64" ]; then
    echo "# OpenH264 headers/stub: ${OPENH264_VERSION} (sha256:${OPENH264_SHA256})"
  fi
  echo "./configure \\"
  for tmp_index in "${!FLAGS[@]}"; do
    if [ "$tmp_index" -lt $(( ${#FLAGS[@]} - 1 )) ]; then
      echo "  ${FLAGS[$tmp_index]} \\"
    else
      echo "  ${FLAGS[$tmp_index]}"
    fi
  done
} > "$CONFIGURE_TXT"

STAGE_DIR="${OUT_DIR}/stage-${PLATFORM}"
rm -rf "$STAGE_DIR"
mkdir -p "$STAGE_DIR"

EXT=""
if [ "$PLATFORM" = "windows-x86_64" ]; then
  EXT=".exe"
fi
cp "${PREFIX}/bin/ffmpeg${EXT}" "${STAGE_DIR}/ffmpeg${EXT}"
if [ "$PLATFORM" != "windows-x86_64" ]; then
  chmod 0755 "${STAGE_DIR}/ffmpeg${EXT}"
fi
cp "$CONFIGURE_TXT" "${STAGE_DIR}/configure-${PLATFORM}.txt"
cp "${SRC_DIR}/ffmpeg-${FFMPEG_VERSION}/COPYING.LGPLv2.1" "${STAGE_DIR}/LICENSE.ffmpeg-LGPLv2.1.txt"
cp "${SRC_DIR}/libvpx-${LIBVPX_VERSION}/LICENSE" "${STAGE_DIR}/LICENSE.libvpx.txt"
if [ "$PLATFORM" = "linux-x86_64" ] || [ "$PLATFORM" = "windows-x86_64" ]; then
  cp "${SRC_DIR}/openh264-${OPENH264_VERSION}/LICENSE" "${STAGE_DIR}/LICENSE.openh264-headers.txt"
fi

ARCHIVE_STEM="ffmpeg-${FFMPEG_VERSION}-${BUILD_NUMBER}-${PLATFORM}"
if [ "$PLATFORM" = "windows-x86_64" ]; then
  (cd "$STAGE_DIR" && zip -q "${OUT_DIR}/${ARCHIVE_STEM}.zip" ./*)
else
  tar -czf "${OUT_DIR}/${ARCHIVE_STEM}.tar.gz" -C "$STAGE_DIR" .
fi
