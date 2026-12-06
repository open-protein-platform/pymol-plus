/**
 * @file openh264_probe.c
 * CLI test harness calling OpenH264 entry points through openh264_loader.
 *
 * @copyright Copyright (c) 2026, Hannah Kullik.
 * SPDX-License-Identifier: BSD-3-Clause
 */

#include <stdio.h>

typedef struct ISVCEncoderVtbl ISVCEncoder;
typedef struct ISVCDecoderVtbl ISVCDecoder;

typedef struct OpenH264VersionTag {
  unsigned int uMajor;
  unsigned int uMinor;
  unsigned int uRevision;
  unsigned int uReserved;
} OpenH264Version;

int WelsCreateSVCEncoder(ISVCEncoder** ppEncoder);
void WelsDestroySVCEncoder(ISVCEncoder* pEncoder);
long WelsCreateDecoder(ISVCDecoder** ppDecoder);
void WelsDestroyDecoder(ISVCDecoder* pDecoder);
OpenH264Version WelsGetCodecVersion(void);
void WelsGetCodecVersionEx(OpenH264Version* pVersion);

/** Calls all six OpenH264 entry points and prints results as JSON. */
int main(void)
{
  OpenH264Version ver = WelsGetCodecVersion();
  OpenH264Version ver_ex = {99, 99, 99, 99};
  WelsGetCodecVersionEx(&ver_ex);

  ISVCEncoder* encoder = NULL;
  int enc_rc = WelsCreateSVCEncoder(&encoder);
  WelsDestroySVCEncoder(encoder);

  ISVCDecoder* decoder = NULL;
  long dec_rc = WelsCreateDecoder(&decoder);
  WelsDestroyDecoder(decoder);

  printf("{\"version\":[%u,%u,%u,%u],"
         "\"version_ex\":[%u,%u,%u,%u],"
         "\"enc_rc\":%d,"
         "\"enc_nonnull\":%s,"
         "\"dec_rc\":%ld,"
         "\"dec_nonnull\":%s}\n",
         ver.uMajor, ver.uMinor, ver.uRevision, ver.uReserved, ver_ex.uMajor,
         ver_ex.uMinor, ver_ex.uRevision, ver_ex.uReserved, enc_rc,
         encoder != NULL ? "true" : "false", dec_rc,
         decoder != NULL ? "true" : "false");
  return 0;
}
