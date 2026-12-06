# SPDX-License-Identifier: BSD-3-Clause
"""Updates FFmpeg archive pins in MODULE.bazel and THIRD-PARTY-NOTICES.txt."""

import argparse
import os
import pathlib
import re
import sys
import urllib.request


DEFAULT_REPO = "open-protein-platform/pymol-plus"
"""Default GitHub owner/repo hosting published FFmpeg release assets."""

TAG_PATTERN = re.compile(r"^ffmpeg-(\d+\.\d+\.\d+)-(\d+)$")
"""Matches FFmpeg release tags like ffmpeg-7.1.3-1."""

PLATFORMS = (
  ("linux_x86_64", "linux-x86_64.tar.gz"),
  ("macos_arm64", "macos-arm64.tar.gz"),
  ("macos_x86_64", "macos-x86_64.tar.gz"),
  ("windows_x86_64", "windows-x86_64.zip"),
)
"""Mapping from MODULE.bazel repo suffix to release asset suffix."""

_CHECKSUM_LINE_RE = re.compile(r"^([0-9a-f]{64})\s+\*?(\S+)$")
"""Matches one SHA256SUMS.txt line."""


def parse_release_tag(a_tag: str) -> str:
  """Validates an FFmpeg release tag and returns its upstream version.

  Args:
    a_tag: Release tag such as ``ffmpeg-7.1.3-1``.

  Returns:
    Upstream FFmpeg version string (e.g., ``7.1.3``).

  Raises:
    ValueError: If ``a_tag`` does not match ``ffmpeg-<major.minor.patch>-<n>``.
  """
  tmp_match = TAG_PATTERN.match(a_tag)
  if not tmp_match:
    raise ValueError(
      f"Invalid FFmpeg release tag {a_tag!r}; expected ffmpeg-<ver>-<build>."
    )
  return tmp_match.group(1)


def parse_checksums(a_text: str) -> dict[str, str]:
  """Parses a SHA256SUMS.txt file into a filename-to-digest mapping.

  Args:
    a_text: Raw contents of ``SHA256SUMS.txt``.

  Returns:
    Dictionary mapping each filename to its 64-character hex SHA-256 digest.

  Raises:
    ValueError: If any non-empty line is malformed.
  """
  tmp_checksums: dict[str, str] = {}
  for tmp_line in a_text.splitlines():
    tmp_stripped = tmp_line.strip()
    if not tmp_stripped:
      continue
    tmp_match = _CHECKSUM_LINE_RE.match(tmp_stripped)
    if not tmp_match:
      raise ValueError(f"Malformed SHA256SUMS line: {tmp_stripped!r}")
    tmp_digest, tmp_filename = tmp_match.groups()
    tmp_checksums[pathlib.Path(tmp_filename).name] = tmp_digest
  return tmp_checksums


def fetch_checksums_text(a_tag: str, a_repo: str = DEFAULT_REPO) -> str:
  """Downloads SHA256SUMS.txt from a published GitHub FFmpeg release.

  Args:
    a_tag: Published release tag (e.g., ``ffmpeg-7.1.3-1``).
    a_repo: GitHub ``owner/repo`` slug.

  Returns:
    UTF-8 contents of ``SHA256SUMS.txt``.
  """
  tmp_url = (
    f"https://github.com/{a_repo}/releases/download/{a_tag}/SHA256SUMS.txt"
  )
  with urllib.request.urlopen(tmp_url, timeout=30) as tmp_response:
    return tmp_response.read().decode("utf-8")


def update_module_bazel_text(
  a_text: str,
  a_tag: str,
  a_checksums: dict[str, str],
  a_repo: str = DEFAULT_REPO,
) -> str:
  """Rewrites the four FFmpeg http_archive definitions in MODULE.bazel.

  Args:
    a_text: Existing ``MODULE.bazel`` text.
    a_tag: Target release tag (e.g., ``ffmpeg-7.2.0-1``).
    a_checksums: Mapping of asset filename to SHA-256 digest.
    a_repo: GitHub ``owner/repo`` slug.

  Returns:
    Updated ``MODULE.bazel`` text.

  Raises:
    ValueError: If the tag is invalid, any checksum is missing, or any
      ``ffmpeg_*`` ``http_archive`` block cannot be found.
  """
  tmp_version = parse_release_tag(a_tag)
  tmp_updated = re.sub(
    r"(# Minimal LGPL FFmpeg )\d+\.\d+\.\d+( builds\b)",
    rf"\g<1>{tmp_version}\g<2>",
    a_text,
    count=1,
  )
  tmp_updated = re.sub(
    r"(# published under tag )ffmpeg-\d+\.\d+\.\d+-\d+\b",
    rf"\g<1>{a_tag}",
    tmp_updated,
    count=1,
  )
  for tmp_repo_suffix, tmp_asset_suffix in PLATFORMS:
    tmp_filename = f"{a_tag}-{tmp_asset_suffix}"
    if tmp_filename not in a_checksums:
      raise ValueError(f"Missing checksum for {tmp_filename!r}.")
    tmp_sha256 = a_checksums[tmp_filename]
    tmp_url = (
      f"https://github.com/{a_repo}/releases/download/{a_tag}/{tmp_filename}"
    )
    tmp_block_re = re.compile(
      rf'(http_archive\(\s*name = "ffmpeg_{re.escape(tmp_repo_suffix)}",'
      rf'[^)]*?sha256 = ")[0-9a-f]{{64}}(",\s*urls = \[")[^"]+("\],)',
      re.DOTALL,
    )
    tmp_updated, tmp_count = tmp_block_re.subn(
      rf"\g<1>{tmp_sha256}\g<2>{tmp_url}\g<3>",
      tmp_updated,
      count=1,
    )
    if tmp_count != 1:
      raise ValueError(
        f'Could not find http_archive block for "ffmpeg_{tmp_repo_suffix}".'
      )
  return tmp_updated


def update_notices_text(
  a_text: str,
  a_tag: str,
  a_repo: str = DEFAULT_REPO,
) -> str:
  """Updates the FFmpeg version and release tag in THIRD-PARTY-NOTICES.txt.

  Args:
    a_text: Existing notices text.
    a_tag: Target release tag (e.g., ``ffmpeg-7.2.0-1``).
    a_repo: GitHub ``owner/repo`` slug.

  Returns:
    Updated notices text.

  Raises:
    ValueError: If expected FFmpeg version or release URL markers are missing.
  """
  tmp_version = parse_release_tag(a_tag)
  tmp_updated, tmp_ver_count = re.subn(
    r"(FFmpeg )\d+\.\d+\.\d+( \(LGPL)",
    rf"\g<1>{tmp_version}\g<2>",
    a_text,
    count=1,
  )
  if tmp_ver_count != 1:
    raise ValueError("Could not find 'FFmpeg <ver> (LGPL' in notices text.")
  tmp_url_re = re.compile(
    rf"(https://github\.com/{re.escape(a_repo)}/releases/tag/)"
    r"ffmpeg-\d+\.\d+\.\d+-\d+"
  )
  tmp_updated, tmp_url_count = tmp_url_re.subn(
    rf"\g<1>{a_tag}", tmp_updated, count=1
  )
  if tmp_url_count != 1:
    raise ValueError("Could not find FFmpeg release tag URL in notices text.")
  return tmp_updated


def _default_workspace_root() -> pathlib.Path:
  """Returns the repository root for both direct runs and ``bazel run``.

  Returns:
    Resolved repository root directory path.
  """
  tmp_workspace = os.environ.get("BUILD_WORKSPACE_DIRECTORY")
  if tmp_workspace:
    return pathlib.Path(tmp_workspace).resolve()
  return pathlib.Path(__file__).resolve().parents[2]


def main(a_argv: list[str] | None = None) -> int:
  """CLI entry point to update FFmpeg release pins in the repository.

  Args:
    a_argv: Optional argument list; defaults to ``sys.argv[1:]``.

  Returns:
    Process exit code (0 on success).
  """
  tmp_root = _default_workspace_root()
  tmp_parser = argparse.ArgumentParser(description=__doc__)
  tmp_parser.add_argument("tag", help="Release tag, e.g. ffmpeg-7.1.3-1.")
  tmp_parser.add_argument(
    "--checksums",
    type=pathlib.Path,
    default=None,
    help="Local SHA256SUMS.txt file (default: fetch from GitHub release).",
  )
  tmp_parser.add_argument(
    "--module-bazel",
    type=pathlib.Path,
    default=tmp_root / "MODULE.bazel",
    help="Path to MODULE.bazel.",
  )
  tmp_parser.add_argument(
    "--notices",
    type=pathlib.Path,
    default=tmp_root / "distribution" / "licenses" / "THIRD-PARTY-NOTICES.txt",
    help="Path to THIRD-PARTY-NOTICES.txt.",
  )
  tmp_parser.add_argument(
    "--no-notices",
    action="store_true",
    help="Skip updating THIRD-PARTY-NOTICES.txt.",
  )
  tmp_parser.add_argument(
    "--repo",
    default=DEFAULT_REPO,
    help="GitHub owner/repo hosting the FFmpeg release.",
  )
  tmp_options = tmp_parser.parse_args(a_argv)

  if tmp_options.checksums is not None:
    tmp_sums_text = tmp_options.checksums.read_text(encoding="utf-8")
  else:
    tmp_sums_text = fetch_checksums_text(tmp_options.tag, tmp_options.repo)
  tmp_checksums = parse_checksums(tmp_sums_text)

  tmp_module_text = tmp_options.module_bazel.read_text(encoding="utf-8")
  tmp_new_module = update_module_bazel_text(
    tmp_module_text, tmp_options.tag, tmp_checksums, tmp_options.repo
  )
  tmp_options.module_bazel.write_text(tmp_new_module, encoding="utf-8")
  print(f"Updated {tmp_options.module_bazel}")

  if not tmp_options.no_notices:
    tmp_notices_text = tmp_options.notices.read_text(encoding="utf-8")
    tmp_new_notices = update_notices_text(
      tmp_notices_text, tmp_options.tag, tmp_options.repo
    )
    tmp_options.notices.write_text(tmp_new_notices, encoding="utf-8")
    print(f"Updated {tmp_options.notices}")

  return 0


if __name__ == "__main__":
  sys.exit(main())
