/**
 * @file fake_incomplete_openh264.c
 * Test double missing WelsCreateSVCEncoder to test symbol validation.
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

/** No-op destroy symbol; WelsCreateSVCEncoder is intentionally omitted. */
EXPORT void WelsDestroySVCEncoder(ISVCEncoder* pEncoder)
{
  (void) pEncoder;
}

/** Returns version 2.6.0 even though encoder creation symbol is missing. */
EXPORT OpenH264Version WelsGetCodecVersion(void)
{
  OpenH264Version ver = {2, 6, 0, 0};
  return ver;
}

/** Fills *pVersion with 2.6.0 even though encoder creation is missing. */
EXPORT void WelsGetCodecVersionEx(OpenH264Version* pVersion)
{
  if(pVersion != NULL) {
    pVersion->uMajor = 2;
    pVersion->uMinor = 6;
    pVersion->uRevision = 0;
    pVersion->uReserved = 0;
  }
}
