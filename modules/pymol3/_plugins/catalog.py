# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Curated plugin catalog parser, cache manager, and version helpers."""

from __future__ import annotations

import dataclasses
import json
import keyword
import os
import pathlib
import re
import tempfile
import time
import urllib.request
from collections.abc import Callable

from pymol3._plugins import paths

CATALOG_SCHEMA_VERSION = 1
"""Supported curated plugin catalog JSON schema version."""

CACHE_TTL_SECONDS = 86400.0
"""Cache lifetime in seconds (24 hours) before refreshing remote catalog."""

_USER_AGENT = "PyMOL-Open-Source"
"""User-Agent sent when downloading the curated catalog JSON."""

_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
"""Regex validating lowercase hexadecimal SHA-256 checksum strings."""

_VERSION_PARTS_RE = re.compile(r"\d+")
"""Regex extracting integer components from dotted version strings."""

_REQUIRED_FIELDS = frozenset(
    {
        "name",
        "title",
        "description",
        "version",
        "licence",
        "homepage",
        "url",
        "sha256",
        "requirements",
        "tested_with",
    }
)
"""Exact keys required on every catalog plugin entry."""


class CatalogError(Exception):
  """Raised when a plugin catalog JSON payload is invalid or unavailable."""


@dataclasses.dataclass(frozen=True)
class CatalogEntry:
  """One validated plugin entry from the curated PyMOL+ catalog.

  Attributes:
    name: Unique Python module name under pmg_tk.startup.
    title: Human-readable display title.
    description: Short description shown in the Catalog tab.
    version: Catalog version string.
    licence: SPDX identifier or human-readable licence name.
    homepage: HTTPS documentation or repository homepage URL.
    url: HTTPS download URL (.py or archive).
    sha256: Lowercase 64-char SHA-256 hex digest of the payload at url.
    requirements: Pip requirement specifier strings.
    tested_with: PyMOL+ application version string verified against.
  """

  name: str
  title: str
  description: str
  version: str
  licence: str
  homepage: str
  url: str
  sha256: str
  requirements: tuple[str, ...]
  tested_with: str


@dataclasses.dataclass(frozen=True)
class CatalogSnapshot:
  """Loaded catalog state returned to services and GUI controllers.

  Attributes:
    entries: Validated tuple of CatalogEntry items.
    is_offline_fallback: True when displaying the shipped offline copy.
    from_cache: True when served from the local user cache without network.
    error: Optional network or fetch warning explaining why fallback ran.
  """

  entries: tuple[CatalogEntry, ...]
  is_offline_fallback: bool = False
  from_cache: bool = False
  error: str | None = None


def _parse_version_tuple(version: str) -> tuple[int, ...]:
  """Extracts leading integer components from version strings for comparison.

  Args:
    version: Version string (e.g. "3.2.0.3+2" or "1.4.2").

  Returns:
    Tuple of parsed integer components; empty tuple when absent.
  """
  tmp_base = version.strip().split("+", 1)[0]
  return tuple(
      int(tmp_part) for tmp_part in _VERSION_PARTS_RE.findall(tmp_base)
  )


def is_update_available(
    installed_version: str, catalog_version: str
) -> bool:
  """Returns True when catalog_version is strictly newer than installed_version.

  Args:
    installed_version: Currently installed plugin version string.
    catalog_version: Version published in the catalog.

  Returns:
    True when catalog_version compares newer than installed_version.
  """
  if not catalog_version.strip():
    return False
  if not installed_version.strip():
    return False
  if installed_version.strip() == catalog_version.strip():
    return False
  tmp_inst = _parse_version_tuple(installed_version)
  tmp_cat = _parse_version_tuple(catalog_version)
  if tmp_inst and tmp_cat:
    return tmp_cat > tmp_inst
  return catalog_version.strip() != installed_version.strip()


def is_older_tested_version(tested_with: str, running_version: str) -> bool:
  """Returns True when tested_with is older than running_version.

  Args:
    tested_with: Catalog entry tested_with version string.
    running_version: Running PyMOL+ application version string.

  Returns:
    True when both parse and tested_with < running_version.
  """
  tmp_tested = _parse_version_tuple(tested_with)
  tmp_running = _parse_version_tuple(running_version)
  if not tmp_tested or not tmp_running:
    return False
  return tmp_tested < tmp_running


def parse_catalog_json(payload: bytes | str) -> tuple[CatalogEntry, ...]:
  """Parses and validates curated catalog JSON payload.

  Args:
    payload: Raw UTF-8 JSON bytes or string.

  Returns:
    Tuple of validated CatalogEntry objects.

  Raises:
    CatalogError: Payload violates catalog schema rules.
  """
  try:
    tmp_text = (
        payload.decode("utf-8") if isinstance(payload, bytes) else payload
    )
    tmp_raw = json.loads(tmp_text)
  except (UnicodeDecodeError, ValueError) as exception:
    raise CatalogError(f"Invalid catalog JSON: {exception}") from exception

  if not isinstance(tmp_raw, dict):
    raise CatalogError("Catalog JSON root must be an object.")
  if tmp_raw.get("schema_version") != CATALOG_SCHEMA_VERSION:
    raise CatalogError("Unsupported catalog schema_version.")

  tmp_plugins = tmp_raw.get("plugins")
  if not isinstance(tmp_plugins, list) or not tmp_plugins:
    raise CatalogError("Catalog JSON must contain a non-empty plugins array.")

  tmp_entries: list[CatalogEntry] = []
  tmp_seen: set[str] = set()
  for tmp_item in tmp_plugins:
    if not isinstance(tmp_item, dict):
      raise CatalogError("Every catalog plugin entry must be an object.")
    if set(tmp_item.keys()) != _REQUIRED_FIELDS:
      raise CatalogError("Catalog plugin entry has unexpected or missing keys.")

    tmp_name = str(tmp_item["name"]).strip()
    if (
        not tmp_name.isidentifier()
        or tmp_name.startswith("_")
        or keyword.iskeyword(tmp_name)
    ):
      raise CatalogError(f"Invalid catalog plugin name: {tmp_name!r}.")
    if tmp_name in tmp_seen:
      raise CatalogError(f"Duplicate catalog plugin name: {tmp_name!r}.")
    tmp_seen.add(tmp_name)

    for tmp_key in (
        "title",
        "description",
        "version",
        "licence",
        "tested_with",
    ):
      if (
          not isinstance(tmp_item[tmp_key], str)
          or not tmp_item[tmp_key].strip()
      ):
        raise CatalogError(
            f"Catalog entry {tmp_name!r} has empty {tmp_key!r}."
        )

    for tmp_url_key in ("homepage", "url"):
      tmp_url_val = tmp_item[tmp_url_key]
      if not isinstance(tmp_url_val, str) or not tmp_url_val.startswith(
          "https://"
      ):
        raise CatalogError(
            f"Catalog entry {tmp_name!r} {tmp_url_key!r} must use HTTPS."
        )

    tmp_sha = tmp_item["sha256"]
    if not isinstance(tmp_sha, str) or not _SHA256_RE.match(tmp_sha):
      raise CatalogError(
          f"Catalog entry {tmp_name!r} has invalid SHA-256 digest."
      )

    tmp_reqs = tmp_item["requirements"]
    if not isinstance(tmp_reqs, list) or any(
        not isinstance(tmp_req, str) or not tmp_req.strip()
        for tmp_req in tmp_reqs
    ):
      raise CatalogError(
          f"Catalog entry {tmp_name!r} has invalid requirements list."
      )

    tmp_entries.append(
        CatalogEntry(
            name=tmp_name,
            title=tmp_item["title"].strip(),
            description=tmp_item["description"].strip(),
            version=tmp_item["version"].strip(),
            licence=tmp_item["licence"].strip(),
            homepage=tmp_item["homepage"].strip(),
            url=tmp_item["url"].strip(),
            sha256=tmp_sha,
            requirements=tuple(tmp_req.strip() for tmp_req in tmp_reqs),
            tested_with=tmp_item["tested_with"].strip(),
        )
    )
  return tuple(tmp_entries)


def find_bundled_catalog() -> pathlib.Path | None:
  """Locates the bundled offline catalog.json shipped with PyMOL+ or checkout.

  Returns:
    Path to catalog.json when found, else None.
  """
  tmp_here = pathlib.Path(__file__).resolve()
  tmp_beside = tmp_here.with_name("catalog.json")
  if tmp_beside.is_file():
    return tmp_beside
  for tmp_parent in tmp_here.parents:
    tmp_repo_file = (
        tmp_parent / "distribution" / "plugin_catalog" / "catalog.json"
    )
    if tmp_repo_file.is_file():
      return tmp_repo_file
  return None


class CatalogClient:
  """Fetches, validates, caches, and falls back for the curated catalog."""

  def __init__(
      self,
      cache_path: pathlib.Path | None = None,
      bundled_path: pathlib.Path | None = None,
      opener: Callable[..., object] | None = None,
      clock: Callable[[], float] | None = None,
      ttl_seconds: float = CACHE_TTL_SECONDS,
  ) -> None:
    """Initializes catalog client storage and network hooks.

    Args:
      cache_path: Path to user catalog cache file; defaults to
        paths.catalog_cache_file().
      bundled_path: Path to offline catalog JSON; defaults to
        find_bundled_catalog().
      opener: Optional mockable urlopen callable.
      clock: Optional time.time replacement for TTL tests.
      ttl_seconds: Cache freshness window in seconds.
    """
    self._cache_path = (
        paths.catalog_cache_file() if cache_path is None else cache_path
    )
    """Cache JSON path in user cache directory."""
    self._bundled_path = (
        find_bundled_catalog() if bundled_path is None else bundled_path
    )
    """Shipped offline catalog JSON path, if available."""
    self._opener = opener
    """Optional custom URL opener."""
    self._clock = time.time if clock is None else clock
    """Wall-clock callable returning epoch seconds."""
    self._ttl_seconds = float(ttl_seconds)
    """Cache TTL in seconds."""

  def _read_cache_if_valid(
      self, catalog_url: str, require_fresh: bool
  ) -> CatalogSnapshot | None:
    """Reads cached catalog JSON matching catalog_url when valid.

    Args:
      catalog_url: Expected catalog URL key.
      require_fresh: When True, reject caches older than _ttl_seconds.

    Returns:
      CatalogSnapshot from cache or None when missing/stale/invalid.
    """
    if not self._cache_path.is_file():
      return None
    try:
      tmp_envelope = json.loads(
          self._cache_path.read_text(encoding="utf-8")
      )
      if not isinstance(tmp_envelope, dict):
        return None
      if tmp_envelope.get("url") != catalog_url:
        return None
      tmp_fetched_at = float(tmp_envelope.get("fetched_at", 0.0))
      if require_fresh and (
          self._clock() - tmp_fetched_at > self._ttl_seconds
      ):
        return None
      tmp_payload = tmp_envelope.get("payload")
      if not isinstance(tmp_payload, dict):
        return None
      tmp_entries = parse_catalog_json(json.dumps(tmp_payload))
      return CatalogSnapshot(entries=tmp_entries, from_cache=True)
    except Exception:
      return None

  def _write_cache(self, catalog_url: str, raw_bytes: bytes) -> None:
    """Atomically stores a verified remote catalog JSON into cache.

    Args:
      catalog_url: Source catalog URL.
      raw_bytes: Verified JSON payload bytes.
    """
    try:
      tmp_payload = json.loads(raw_bytes.decode("utf-8"))
      self._cache_path.parent.mkdir(parents=True, exist_ok=True)
      tmp_fd, tmp_name = tempfile.mkstemp(
          dir=str(self._cache_path.parent),
          prefix=".tmp_catalog_",
          suffix=".json",
      )
      tmp_path = pathlib.Path(tmp_name)
      try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8") as tmp_handle:
          json.dump(
              {
                  "url": catalog_url,
                  "fetched_at": self._clock(),
                  "payload": tmp_payload,
              },
              tmp_handle,
              indent=2,
          )
        os.replace(tmp_path, self._cache_path)
      finally:
        if tmp_path.exists():
          tmp_path.unlink(missing_ok=True)
    except OSError:
      pass

  def _load_bundled(self, error: str | None = None) -> CatalogSnapshot:
    """Loads the shipped offline catalog JSON as fallback.

    Args:
      error: Optional reason remote fetch could not complete.

    Returns:
      CatalogSnapshot marked is_offline_fallback=True.
    """
    tmp_path = self._bundled_path or find_bundled_catalog()
    if tmp_path is None or not tmp_path.is_file():
      return CatalogSnapshot(
          entries=(), is_offline_fallback=True, error=error
      )
    try:
      tmp_entries = parse_catalog_json(tmp_path.read_bytes())
      return CatalogSnapshot(
          entries=tmp_entries, is_offline_fallback=True, error=error
      )
    except CatalogError as exception:
      return CatalogSnapshot(
          entries=(), is_offline_fallback=True, error=str(exception)
      )

  def _fetch_remote(self, catalog_url: str, timeout: float = 15.0) -> bytes:
    """Downloads catalog JSON bytes from an HTTPS catalog URL.

    Args:
      catalog_url: HTTPS URL of catalog.json.
      timeout: Request timeout in seconds.

    Returns:
      Downloaded payload bytes.

    Raises:
      CatalogError: Non-HTTPS URL was supplied.
    """
    if not catalog_url.strip().lower().startswith("https://"):
      raise CatalogError("Catalog URL must use HTTPS.")
    tmp_open = self._opener or urllib.request.urlopen
    tmp_req = urllib.request.Request(
        catalog_url.strip(), headers={"User-Agent": _USER_AGENT}
    )
    with tmp_open(tmp_req, timeout=timeout) as tmp_resp:
      return tmp_resp.read()

  def load_cached_or_bundled(self, catalog_url: str) -> CatalogSnapshot:
    """Returns a cached catalog or offline bundled copy without hitting network.

    Args:
      catalog_url: Configured catalog JSON URL.

    Returns:
      CatalogSnapshot from cache or bundled offline file.
    """
    tmp_cached = self._read_cache_if_valid(catalog_url, require_fresh=False)
    if tmp_cached is not None:
      return tmp_cached
    return self._load_bundled()

  def load(
      self,
      catalog_url: str,
      *,
      force_refresh: bool = False,
      allow_network: bool = True,
      timeout: float = 15.0,
  ) -> CatalogSnapshot:
    """Loads the catalog from cache, HTTPS remote, or bundled offline copy.

    Args:
      catalog_url: Configured catalog JSON URL.
      force_refresh: Bypass fresh TTL cache when True.
      allow_network: Permit remote HTTPS fetch when cache is absent or stale.
      timeout: Network request timeout in seconds.

    Returns:
      CatalogSnapshot describing entries and offline/cache provenance.
    """
    if not force_refresh:
      tmp_fresh = self._read_cache_if_valid(catalog_url, require_fresh=True)
      if tmp_fresh is not None:
        return tmp_fresh

    if allow_network:
      try:
        tmp_bytes = self._fetch_remote(catalog_url, timeout=timeout)
        tmp_entries = parse_catalog_json(tmp_bytes)
        self._write_cache(catalog_url, tmp_bytes)
        return CatalogSnapshot(entries=tmp_entries)
      except Exception as exception:
        tmp_error = str(exception) or type(exception).__name__
        tmp_stale = self._read_cache_if_valid(catalog_url, require_fresh=False)
        if tmp_stale is not None:
          return dataclasses.replace(
              tmp_stale, is_offline_fallback=True, error=tmp_error
          )
        return self._load_bundled(error=tmp_error)

    return self.load_cached_or_bundled(catalog_url)
