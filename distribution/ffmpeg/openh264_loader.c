/**
 * @file openh264_loader.c
 * Dynamic loader stub for Cisco's OpenH264 shared library.
 *
 * FFmpeg links this translation unit statically on Linux and Windows so the
 * ffmpeg executable can start and encode WebM, GIF and MPEG-1 without Cisco's
 * OpenH264 library installed. When libopenh264 is actually invoked, the stub
 * lazily loads the shared library named by PYMOL_OPENH264_PATH.
 *
 * @copyright Copyright (c) 2026, Hannah Kullik.
 * SPDX-License-Identifier: BSD-3-Clause
 */

#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef PYMOL_OPENH264_WITH_HEADERS
#include <wels/codec_api.h>
#else
typedef struct ISVCEncoderVtbl ISVCEncoder;
typedef struct ISVCDecoderVtbl ISVCDecoder;

/** ABI-compatible version struct matching Cisco OpenH264's codec_api.h. */
typedef struct OpenH264VersionTag {
  unsigned int uMajor;
  unsigned int uMinor;
  unsigned int uRevision;
  unsigned int uReserved;
} OpenH264Version;
#endif

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#else
#include <dlfcn.h>
#include <pthread.h>
#endif

typedef int (*WelsCreateSVCEncoderFn)(ISVCEncoder** ppEncoder);
typedef void (*WelsDestroySVCEncoderFn)(ISVCEncoder* pEncoder);
typedef long (*WelsCreateDecoderFn)(ISVCDecoder** ppDecoder);
typedef void (*WelsDestroyDecoderFn)(ISVCDecoder* pDecoder);
typedef OpenH264Version (*WelsGetCodecVersionFn)(void);
typedef void (*WelsGetCodecVersionExFn)(OpenH264Version* pVersion);

/** Resolved entry points in the dynamically loaded Cisco OpenH264 library. */
typedef struct OpenH264ApiTag {
  WelsCreateSVCEncoderFn create_encoder;
  WelsDestroySVCEncoderFn destroy_encoder;
  WelsCreateDecoderFn create_decoder;
  WelsDestroyDecoderFn destroy_decoder;
  WelsGetCodecVersionFn get_version;
  WelsGetCodecVersionExFn get_version_ex;
} OpenH264Api;

static OpenH264Api g_api = {NULL, NULL, NULL, NULL, NULL, NULL};

#ifdef _WIN32
static INIT_ONCE g_load_once = INIT_ONCE_STATIC_INIT;
#else
static pthread_once_t g_load_once = PTHREAD_ONCE_INIT;
#endif

/** Clears all cached OpenH264 function pointers. */
static void clear_api(void)
{
  memset(&g_api, 0, sizeof(g_api));
}

#ifdef _WIN32
/** Looks up one symbol from a Windows DLL, copying via memcpy for strict C. */
static int load_symbol(HMODULE module, const char* name, void* out_fn)
{
  FARPROC sym = GetProcAddress(module, name);
  if(sym == NULL) {
    fprintf(stderr,
            "pymol-ffmpeg: OpenH264 library is missing required symbol '%s'\n",
            name);
    return 0;
  }
  memcpy(out_fn, &sym, sizeof(sym));
  return 1;
}

/** One-time loader callback for Windows. */
static BOOL CALLBACK load_openh264_once(PINIT_ONCE once, PVOID param,
                                        PVOID* context)
{
  (void) once;
  (void) param;
  (void) context;
  const wchar_t* path = _wgetenv(L"PYMOL_OPENH264_PATH");
  if(path == NULL || path[0] == L'\0') {
    fprintf(stderr, "pymol-ffmpeg: PYMOL_OPENH264_PATH is not set; OpenH264 is "
                    "unavailable\n");
    return TRUE;
  }
  HMODULE module = LoadLibraryW(path);
  if(module == NULL) {
    DWORD err = GetLastError();
    fprintf(
        stderr,
        "pymol-ffmpeg: failed to load OpenH264 library (Windows error %lu)\n",
        (unsigned long) err);
    return TRUE;
  }
  if(!load_symbol(module, "WelsCreateSVCEncoder", &g_api.create_encoder) ||
     !load_symbol(module, "WelsDestroySVCEncoder", &g_api.destroy_encoder) ||
     !load_symbol(module, "WelsCreateDecoder", &g_api.create_decoder) ||
     !load_symbol(module, "WelsDestroyDecoder", &g_api.destroy_decoder) ||
     !load_symbol(module, "WelsGetCodecVersion", &g_api.get_version) ||
     !load_symbol(module, "WelsGetCodecVersionEx", &g_api.get_version_ex)) {
    clear_api();
    FreeLibrary(module);
  }
  return TRUE;
}
#else
/** Looks up one symbol from a POSIX shared object without UB casts. */
static int load_symbol(void* handle, const char* name, void* out_fn)
{
  void* sym = dlsym(handle, name);
  if(sym == NULL) {
    fprintf(stderr,
            "pymol-ffmpeg: OpenH264 library is missing required symbol '%s'\n",
            name);
    return 0;
  }
  memcpy(out_fn, &sym, sizeof(sym));
  return 1;
}

/** One-time loader callback for POSIX platforms. */
static void load_openh264_once(void)
{
  const char* path = getenv("PYMOL_OPENH264_PATH");
  if(path == NULL || path[0] == '\0') {
    fprintf(stderr, "pymol-ffmpeg: PYMOL_OPENH264_PATH is not set; OpenH264 is "
                    "unavailable\n");
    return;
  }
  void* handle = dlopen(path, RTLD_LAZY | RTLD_LOCAL);
  if(handle == NULL) {
    const char* err = dlerror();
    fprintf(stderr, "pymol-ffmpeg: failed to load OpenH264 library '%s': %s\n",
            path, err != NULL ? err : "unknown error");
    return;
  }
  if(!load_symbol(handle, "WelsCreateSVCEncoder", &g_api.create_encoder) ||
     !load_symbol(handle, "WelsDestroySVCEncoder", &g_api.destroy_encoder) ||
     !load_symbol(handle, "WelsCreateDecoder", &g_api.create_decoder) ||
     !load_symbol(handle, "WelsDestroyDecoder", &g_api.destroy_decoder) ||
     !load_symbol(handle, "WelsGetCodecVersion", &g_api.get_version) ||
     !load_symbol(handle, "WelsGetCodecVersionEx", &g_api.get_version_ex)) {
    clear_api();
    dlclose(handle);
  }
}
#endif

/** Ensures the OpenH264 library has been resolved at most once. */
static const OpenH264Api* ensure_openh264(void)
{
#ifdef _WIN32
  InitOnceExecuteOnce(&g_load_once, load_openh264_once, NULL, NULL);
#else
  pthread_once(&g_load_once, load_openh264_once);
#endif
  return &g_api;
}

/** Creates an OpenH264 SVC encoder instance or returns -1 if unavailable. */
int WelsCreateSVCEncoder(ISVCEncoder** ppEncoder)
{
  const OpenH264Api* api = ensure_openh264();
  if(api->create_encoder == NULL) {
    if(ppEncoder != NULL) {
      *ppEncoder = NULL;
    }
    return -1;
  }
  return api->create_encoder(ppEncoder);
}

/** Destroys an OpenH264 SVC encoder instance if the library is loaded. */
void WelsDestroySVCEncoder(ISVCEncoder* pEncoder)
{
  const OpenH264Api* api = ensure_openh264();
  if(api->destroy_encoder != NULL && pEncoder != NULL) {
    api->destroy_encoder(pEncoder);
  }
}

/** Creates an OpenH264 decoder instance or returns -1 if unavailable. */
long WelsCreateDecoder(ISVCDecoder** ppDecoder)
{
  const OpenH264Api* api = ensure_openh264();
  if(api->create_decoder == NULL) {
    if(ppDecoder != NULL) {
      *ppDecoder = NULL;
    }
    return -1;
  }
  return api->create_decoder(ppDecoder);
}

/** Destroys an OpenH264 decoder instance if the library is loaded. */
void WelsDestroyDecoder(ISVCDecoder* pDecoder)
{
  const OpenH264Api* api = ensure_openh264();
  if(api->destroy_decoder != NULL && pDecoder != NULL) {
    api->destroy_decoder(pDecoder);
  }
}

/** Returns the loaded OpenH264 version, or zeroes if unavailable. */
OpenH264Version WelsGetCodecVersion(void)
{
  const OpenH264Api* api = ensure_openh264();
  if(api->get_version == NULL) {
    OpenH264Version zero = {0, 0, 0, 0};
    return zero;
  }
  return api->get_version();
}

/** Fills *pVersion with the loaded OpenH264 version, or zeroes on failure. */
void WelsGetCodecVersionEx(OpenH264Version* pVersion)
{
  const OpenH264Api* api = ensure_openh264();
  if(api->get_version_ex == NULL) {
    if(pVersion != NULL) {
      pVersion->uMajor = 0;
      pVersion->uMinor = 0;
      pVersion->uRevision = 0;
      pVersion->uReserved = 0;
    }
    return;
  }
  api->get_version_ex(pVersion);
}
