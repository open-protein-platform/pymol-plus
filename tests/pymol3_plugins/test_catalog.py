# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Tests for catalog client, caching, offline fallback, and updates."""

from __future__ import annotations

import hashlib
import json
import pathlib
import time
import urllib.error

import pytest

from pymol3._plugins import catalog
from pymol3._plugins import paths
from pymol3._plugins import registry
from pymol3._plugins import service
from pymol3._plugins import tracker


def _make_catalog_payload(entries: list[dict[str, object]]) -> bytes:
  """Serializes a schema-valid catalog dictionary to UTF-8 JSON bytes.

  Args:
    entries: Plugin entry mappings.

  Returns:
    Encoded JSON bytes.
  """
  return json.dumps({"schema_version": 1, "plugins": entries}).encode("utf-8")


def _sample_entry(
    name: str = "alpha_tool",
    version: str = "1.0.0",
    url: str = "https://example.com/alpha_tool.py",
    sha256: str = "",
    requirements: list[str] | None = None,
    tested_with: str = "3.2.0.3+2",
) -> dict[str, object]:
  """Builds a valid catalog JSON entry dictionary for tests.

  Args:
    name: Plugin identifier.
    version: Catalog version string.
    url: HTTPS download URL.
    sha256: Expected SHA-256 hex digest.
    requirements: Optional pip dependency list.
    tested_with: App version string.

  Returns:
    Dictionary matching catalog.schema.json.
  """
  return {
      "name": name,
      "title": f"Title {name}",
      "description": f"Description for {name}",
      "version": version,
      "licence": "MIT",
      "homepage": f"https://example.com/{name}",
      "url": url,
      "sha256": sha256 or ("a" * 64),
      "requirements": [] if requirements is None else list(requirements),
      "tested_with": tested_with,
  }


def _make_opener(routes: dict[str, bytes]):
  """Builds a mock urlopen callable serving routes by exact URL.

  Args:
    routes: Mapping from URL to raw response bytes.

  Returns:
    Opener callable tracking call count on opener.calls.
  """

  class _Resp:
    """Minimal context-managed byte response."""

    def __init__(self, body: bytes, url: str) -> None:
      """Stores response body and final URL.

      Args:
        body: Response payload bytes.
        url: Request URL.
      """
      self._body = body
      """Payload bytes."""
      self.url = url
      """Final response URL."""

    def read(self) -> bytes:
      """Returns payload bytes.

      Returns:
        Raw bytes.
      """
      return self._body

    def __enter__(self) -> _Resp:
      """Enters context manager.

      Returns:
        Self.
      """
      return self

    def __exit__(self, *_args: object) -> None:
      """Exits context manager.

      Args:
        *_args: Unused exception context.
      """

  def _open(request: object, timeout: float = 15.0) -> _Resp:
    """Serves a mocked HTTP response or raises URLError.

    Args:
      request: URL string or urllib.request.Request.
      timeout: Request timeout in seconds (unused).

    Returns:
      _Resp instance.

    Raises:
      urllib.error.URLError: When URL is not registered.
    """
    _open.calls += 1
    tmp_url = getattr(request, "full_url", str(request))
    if tmp_url not in routes:
      raise urllib.error.URLError(f"Not found: {tmp_url}")
    return _Resp(routes[tmp_url], tmp_url)

  _open.calls = 0
  return _open


def test_parse_catalog_json_validation_and_bundled_catalog() -> None:
  """Validates catalog rules and parses the bundled repository catalog."""
  tmp_valid = _make_catalog_payload([_sample_entry()])
  tmp_parsed = catalog.parse_catalog_json(tmp_valid)
  assert len(tmp_parsed) == 1
  assert tmp_parsed[0].name == "alpha_tool"

  tmp_bad_cases = [
      _make_catalog_payload(
          [_sample_entry(url="http://insecure.example/x.py")]
      ),
      _make_catalog_payload(
          [_sample_entry(name="dup"), _sample_entry(name="dup")]
      ),
      _make_catalog_payload([_sample_entry(sha256="not_hex")]),
      json.dumps({"schema_version": 2, "plugins": [_sample_entry()]}).encode(
          "utf-8"
      ),
      _make_catalog_payload([_sample_entry(name="123bad")]),
  ]
  for tmp_bad in tmp_bad_cases:
    with pytest.raises(catalog.CatalogError):
      catalog.parse_catalog_json(tmp_bad)

  tmp_bundled = catalog.find_bundled_catalog()
  assert tmp_bundled is not None
  assert tmp_bundled.is_file()
  tmp_bundled_entries = catalog.parse_catalog_json(tmp_bundled.read_bytes())
  assert len(tmp_bundled_entries) == 7
  assert any(
      tmp_entry.name == "pymol2_demo_plugin"
      for tmp_entry in tmp_bundled_entries
  )
  assert any(tmp_entry.requirements for tmp_entry in tmp_bundled_entries)


def test_catalog_client_fetch_cache_ttl_and_offline_fallback(
    tmp_path: pathlib.Path,
) -> None:
  """Tests remote fetch, 24h TTL cache, force refresh, and offline fallback.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_cache = tmp_path / "cache" / "plugin_catalog.json"
  tmp_bundled = tmp_path / "bundled.json"
  tmp_bundled.write_bytes(
      _make_catalog_payload([_sample_entry(name="offline_tool")])
  )
  tmp_url = "https://example.com/catalog.json"
  tmp_opener = _make_opener(
      {tmp_url: _make_catalog_payload([_sample_entry(name="remote_tool")])}
  )

  tmp_clock = [1000.0]
  tmp_client = catalog.CatalogClient(
      cache_path=tmp_cache,
      bundled_path=tmp_bundled,
      opener=tmp_opener,
      clock=lambda: tmp_clock[0],
  )

  tmp_snap1 = tmp_client.load(tmp_url, allow_network=False)
  assert tmp_snap1.is_offline_fallback is True
  assert tmp_snap1.entries[0].name == "offline_tool"
  assert tmp_opener.calls == 0

  tmp_snap2 = tmp_client.load(tmp_url, allow_network=True)
  assert tmp_snap2.is_offline_fallback is False
  assert tmp_snap2.from_cache is False
  assert tmp_snap2.entries[0].name == "remote_tool"
  assert tmp_opener.calls == 1
  assert tmp_cache.is_file()

  tmp_clock[0] += 3600.0
  tmp_snap3 = tmp_client.load(tmp_url, allow_network=True)
  assert tmp_snap3.from_cache is True
  assert tmp_snap3.is_offline_fallback is False
  assert tmp_opener.calls == 1

  tmp_snap4 = tmp_client.load(tmp_url, force_refresh=True, allow_network=True)
  assert tmp_snap4.from_cache is False
  assert tmp_opener.calls == 2

  tmp_failing_client = catalog.CatalogClient(
      cache_path=tmp_path / "missing_cache.json",
      bundled_path=tmp_bundled,
      opener=_make_opener({}),
  )
  tmp_snap5 = tmp_failing_client.load(tmp_url, allow_network=True)
  assert tmp_snap5.is_offline_fallback is True
  assert tmp_snap5.entries[0].name == "offline_tool"
  assert tmp_snap5.error is not None
  assert paths.catalog_cache_file().name == "plugin_catalog.json"
  assert isinstance(time.time(), float)


def test_service_catalog_checksum_updates_and_plugin_list_roundtrip(
    isolated_plugin_gui: dict[str, object], tmp_path: pathlib.Path
) -> None:
  """Verifies SHA-256 enforcement, catalog updates, and list re-import.

  Args:
    isolated_plugin_gui: Isolated Qt + PyMOL plugin test fixture.
    tmp_path: Pytest temporary directory.
  """
  tmp_code_v1 = (
      b"from pymol import cmd\n"
      b"def __init_plugin__(app=None):\n"
      b"  cmd.extend('cat_tool_cmd', lambda: 'v1')\n"
  )
  tmp_code_v2 = (
      b"from pymol import cmd\n"
      b"def __init_plugin__(app=None):\n"
      b"  cmd.extend('cat_tool_cmd', lambda: 'v2')\n"
  )
  tmp_sha_v1 = hashlib.sha256(tmp_code_v1).hexdigest()
  tmp_sha_v2 = hashlib.sha256(tmp_code_v2).hexdigest()
  tmp_url = "https://example.com/cat_tool.py"

  tmp_entry_v1 = catalog.CatalogEntry(
      name="cat_tool",
      title="Cat Tool",
      description="Sample catalog tool",
      version="1.0.0",
      licence="MIT",
      homepage="https://example.com/cat_tool",
      url=tmp_url,
      sha256=tmp_sha_v1,
      requirements=("scipy",),
      tested_with="3.2.0.3+2",
  )
  tmp_tampered = catalog.CatalogEntry(
      name="cat_tool",
      title="Cat Tool",
      description="Tampered tool",
      version="1.0.0",
      licence="MIT",
      homepage="https://example.com/cat_tool",
      url=tmp_url,
      sha256="0" * 64,
      requirements=(),
      tested_with="3.2.0.3+2",
  )

  tmp_reg = isolated_plugin_gui["registry"]
  assert isinstance(tmp_reg, registry.PluginRegistry)
  tmp_trk = isolated_plugin_gui["tracker"]
  assert isinstance(tmp_trk, tracker.PluginTracker)

  tmp_svc_bad = service.PluginService(
      plugin_registry=tmp_reg,
      plugin_tracker=tmp_trk,
      opener=_make_opener({tmp_url: tmp_code_v1}),
  )
  tmp_bad_plan = tmp_svc_bad.plan_catalog_install([tmp_tampered])
  assert tmp_bad_plan.items[0].error is not None
  assert "SHA-256" in tmp_bad_plan.items[0].error
  tmp_bad_plan.cleanup()

  tmp_svc = service.PluginService(
      plugin_registry=tmp_reg,
      plugin_tracker=tmp_trk,
      opener=_make_opener({tmp_url: tmp_code_v1}),
  )
  tmp_plan = tmp_svc.plan_catalog_install([tmp_entry_v1])
  assert tmp_plan.items[0].error is None
  assert tmp_plan.items[0].version == "1.0.0"
  assert tmp_plan.items[0].requirements == ("scipy",)

  # Verify execute_install succeeds even before installing external deps here
  # by testing a no-req catalog entry alongside update detection.
  tmp_plan.cleanup()
  tmp_entry_clean_v1 = catalog.CatalogEntry(
      name="cat_tool",
      title="Cat Tool",
      description="Sample catalog tool",
      version="1.0.0",
      licence="MIT",
      homepage="https://example.com/cat_tool",
      url=tmp_url,
      sha256=tmp_sha_v1,
      requirements=(),
      tested_with="3.2.0.3+2",
  )
  tmp_install_plan = tmp_svc.plan_catalog_install([tmp_entry_clean_v1])
  tmp_install_result = tmp_svc.execute_install(tmp_install_plan)
  assert tmp_install_result.results[0].ok is True

  tmp_entry_v2 = catalog.CatalogEntry(
      name="cat_tool",
      title="Cat Tool",
      description="Sample catalog tool",
      version="2.0.0",
      licence="MIT",
      homepage="https://example.com/cat_tool",
      url=tmp_url,
      sha256=tmp_sha_v2,
      requirements=(),
      tested_with="3.2.0.3+2",
  )
  tmp_updates = tmp_svc.find_updates([tmp_entry_v2])
  assert [tmp_item.name for tmp_item in tmp_updates] == ["cat_tool"]

  tmp_rows = tmp_svc.list_installed(catalog_entries=[tmp_entry_v2])
  assert len(tmp_rows) == 1
  assert tmp_rows[0].version == "1.0.0"
  assert tmp_rows[0].update_available_version == "2.0.0"

  tmp_export = tmp_path / "exported.json"
  tmp_svc.export_plugin_list(tmp_export)
  tmp_parsed = tmp_svc.parse_plugin_list(
      tmp_export, catalog_entries=[tmp_entry_v2]
  )
  assert tmp_parsed.installable_sources == (tmp_url,)
  assert len(tmp_parsed.catalog_entries) == 1
  assert tmp_parsed.catalog_entries[0].sha256 == tmp_sha_v2

  tmp_svc_v2 = service.PluginService(
      plugin_registry=tmp_reg,
      plugin_tracker=tmp_trk,
      opener=_make_opener({tmp_url: tmp_code_v2}),
  )
  tmp_up_plan = tmp_svc_v2.plan_catalog_install([tmp_entry_v2])
  tmp_up_res = tmp_svc_v2.execute_install(tmp_up_plan)
  assert tmp_up_res.results[0].ok is True
  assert tmp_svc_v2.find_updates([tmp_entry_v2]) == []
