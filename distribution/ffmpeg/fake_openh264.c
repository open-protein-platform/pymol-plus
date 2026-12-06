/**
 * @file fake_openh264.c
 * Test double implementing Cisco OpenH264's encoder C API symbols.
 * Compile with -DOMIT_CREATE_ENCODER to simulate an incomplete library.
 *
 * @copyright Copyright (c) 2026, Hannah Kullik.
 * SPDX-License-Identifier: BSD-3-Clause
 */

#include <stddef.h>

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT __attribute__((visibility("default")))
#endif

typedef struct ISVCEncoderVtbl ISVCEncoder;

typedef struct OpenH264VersionTag {
  unsigned int uMajor;
  unsigned int uMinor;
  unsigned int uRevision;
  unsigned int uReserved;
} OpenH264Version;

#ifndef OMIT_CREATE_ENCODER
static int fake_encoder_sentinel = 1;

/** Returns a sentinel encoder pointer and success status 0. */
EXPORT int WelsCreateSVCEncoder(ISVCEncoder** ppEncoder)
{
  if(ppEncoder == NULL) {
    return -1;
  }
  *ppEncoder = (ISVCEncoder*) &fake_encoder_sentinel;
  return 0;
}
#endif

/** Accepts a sentinel encoder pointer safely. */
EXPORT void WelsDestroySVCEncoder(ISVCEncoder* pEncoder)
{
  (void) pEncoder;
}

/** Returns OpenH264 version 2.6.0. */
EXPORT OpenH264Version WelsGetCodecVersion(void)
{
  OpenH264Version ver = {2, 6, 0, 0};
  return ver;
}

/** Fills *pVersion with OpenH264 version 2.6.0. */
EXPORT void WelsGetCodecVersionEx(OpenH264Version* pVersion)
{
  if(pVersion != NULL) {
    pVersion->uMajor = 2;
    pVersion->uMinor = 6;
    pVersion->uRevision = 0;
    pVersion->uReserved = 0;
  }
}
