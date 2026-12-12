# SPDX-License-Identifier: BSD-3-Clause
"""Cross-platform safe naming for project folders, chats, and assets."""

from __future__ import annotations

import re
from collections.abc import Iterable

MAX_NAME_LENGTH = 80
"""Maximum character length for generated folder and file stems."""

_INVALID_CHARS_PATTERN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
"""Characters disallowed on Windows or unsafe across filesystems."""

_WHITESPACE_PATTERN = re.compile(r"\s+")
"""Runs of whitespace collapsed to a single space."""

_RESERVED_WINDOWS_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{tmp_number}" for tmp_number in range(1, 10)),
        *(f"LPT{tmp_number}" for tmp_number in range(1, 10)),
    }
)
"""Reserved Windows device names rejected as bare stems."""


def sanitize_name(
    raw_name: str,
    fallback: str = "Untitled",
    max_length: int = MAX_NAME_LENGTH,
) -> str:
  """Turns an arbitrary title into a cross-platform safe folder or file stem.

  Args:
    raw_name: User-supplied or derived project, chat, or asset title.
    fallback: Name returned when sanitization leaves nothing usable.
    max_length: Maximum stem length allowed.

  Returns:
    Sanitized name safe on Linux, macOS, and Windows.
  """
  tmp_cleaned = _INVALID_CHARS_PATTERN.sub("_", str(raw_name))
  tmp_cleaned = _WHITESPACE_PATTERN.sub(" ", tmp_cleaned).strip()
  tmp_cleaned = tmp_cleaned.rstrip(". ")
  tmp_cleaned = tmp_cleaned[:max_length].rstrip(". ")
  if not tmp_cleaned:
    return fallback[:max_length].rstrip(". ") or "Untitled"
  if tmp_cleaned.upper() in _RESERVED_WINDOWS_NAMES:
    if len(tmp_cleaned) >= max_length:
      tmp_cleaned = tmp_cleaned[: max_length - 1]
    tmp_cleaned = f"{tmp_cleaned}_"
  return tmp_cleaned


def unique_name(
    desired: str,
    existing: Iterable[str],
    separator: str = " ",
) -> str:
  """Returns ``desired`` or a numbered variant unused in ``existing``.

  Comparison uses ``casefold()`` so macOS and Windows case-insensitive
  filesystems never collide.

  Args:
    desired: Preferred name.
    existing: Existing names in the same namespace.
    separator: Separator placed before the numeric suffix.

  Returns:
    A name not present in ``existing`` ignoring case.
  """
  tmp_taken = {tmp_item.casefold() for tmp_item in existing}
  if desired.casefold() not in tmp_taken:
    return desired
  tmp_counter = 2
  while True:
    tmp_candidate = f"{desired}{separator}{tmp_counter}"
    if tmp_candidate.casefold() not in tmp_taken:
      return tmp_candidate
    tmp_counter += 1


def unique_filename(
    desired_stem: str,
    suffix: str,
    existing_filenames: Iterable[str],
) -> str:
  """Builds a unique cross-platform filename keeping ``suffix``.

  Args:
    desired_stem: Desired filename stem before ``suffix``.
    suffix: Extension including leading dot (for example ``".pse"``).
    existing_filenames: Filenames already present in the target directory.

  Returns:
    Unique filename such as ``"4HHB.cif"`` or ``"4HHB (2).cif"``.
  """
  tmp_stem = sanitize_name(desired_stem)
  tmp_taken = {tmp_name.casefold() for tmp_name in existing_filenames}
  tmp_first = f"{tmp_stem}{suffix}"
  if tmp_first.casefold() not in tmp_taken:
    return tmp_first
  tmp_counter = 2
  while True:
    tmp_tag = f" ({tmp_counter})"
    tmp_budget = max(1, MAX_NAME_LENGTH - len(tmp_tag))
    tmp_base = tmp_stem[:tmp_budget].rstrip(". ") or "file"
    tmp_candidate = f"{tmp_base}{tmp_tag}{suffix}"
    if tmp_candidate.casefold() not in tmp_taken:
      return tmp_candidate
    tmp_counter += 1
