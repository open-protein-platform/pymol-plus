/**
 * @file fake_openh264.c
 * Test double implementing Cisco OpenH264's six C API symbols.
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
typedef struct ISVCDecoderVtbl ISVCDecoder;

typedef struct OpenH264VersionTag {
  unsigned int uMajor;
  unsigned int uMinor;
  unsigned int uRevision;
  unsigned int uReserved;
} OpenH264Version;

static int fake_encoder_sentinel = 1;
static int fake_decoder_sentinel = 2;

/** Returns a sentinel encoder pointer and success status 0. */
EXPORT int WelsCreateSVCEncoder(ISVCEncoder** ppEncoder)
{
  if(ppEncoder == NULL) {
    return -1;
  }
  *ppEncoder = (ISVCEncoder*) &fake_encoder_sentinel;
  return 0;
}

/** Accepts a sentinel encoder pointer safely. */
EXPORT void WelsDestroySVCEncoder(ISVCEncoder* pEncoder)
{
  (void) pEncoder;
}

/** Returns a sentinel decoder pointer and success status 0. */
EXPORT long WelsCreateDecoder(ISVCDecoder** ppDecoder)
{
  if(ppDecoder == NULL) {
    return -1;
  }
  *ppDecoder = (ISVCDecoder*) &fake_decoder_sentinel;
  return 0;
}

/** Accepts a sentinel decoder pointer safely. */
EXPORT void WelsDestroyDecoder(ISVCDecoder* pDecoder)
{
  (void) pDecoder;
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
