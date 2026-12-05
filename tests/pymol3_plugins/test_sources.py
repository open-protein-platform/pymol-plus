# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Tests for plugin source resolution, PyMOLWiki/GitHub fetching, and safety."""

from __future__ import annotations

import hashlib
import io
import json
import pathlib
import stat
import tarfile
import urllib.error
import zipfile

import pytest

from pymol3._plugins import sources


class _FakeResponse:
  """Minimal urllib response context manager for offline tests."""

  def __init__(self, payload: bytes, url: str = "") -> None:
    """Stores response bytes and resolved URL.

    Args:
      payload: Raw response body bytes.
      url: Effective URL reported by the response.
    """
    self._payload = payload
    """Response body bytes."""
    self.url = url
    """Effective response URL."""

  def read(self) -> bytes:
    """Returns the full response body.

    Returns:
      Payload bytes.
    """
    return self._payload

  def __enter__(self) -> _FakeResponse:
    """Enters the context manager.

    Returns:
      Self.
    """
    return self

  def __exit__(self, *_args: object) -> None:
    """Exits the context manager without suppressing errors.

    Args:
      *_args: Exception details, unused.
    """


def _make_opener(routes: dict[str, bytes | Exception]):
  """Builds a mock urllib opener mapping URLs to bytes or exceptions.

  Args:
    routes: Mapping from URL to raw bytes or an exception to raise.

  Returns:
    Callable accepting (request_or_url, timeout=...).
  """

  def _open(request_or_url: object, timeout: float = 15.0) -> _FakeResponse:
    """Resolves a mock HTTP request from routes.

    Args:
      request_or_url: URL string or urllib.request.Request.
      timeout: Request timeout in seconds (unused).

    Returns:
      _FakeResponse for the requested URL.

    Raises:
      urllib.error.HTTPError: When url is missing from routes.
    """
    del timeout
    tmp_url = getattr(request_or_url, "full_url", str(request_or_url))
    if tmp_url not in routes:
      raise urllib.error.HTTPError(
          tmp_url, 404, "Not Found", {}, io.BytesIO(b"")
      )
    tmp_target = routes[tmp_url]
    if isinstance(tmp_target, Exception):
      raise tmp_target
    return _FakeResponse(tmp_target, url=tmp_url)

  return _open


def _zip_bytes(entries: dict[str, bytes]) -> bytes:
  """Builds an in-memory ZIP archive from path -> content pairs.

  Args:
    entries: Mapping from archive member path to file bytes.

  Returns:
    Raw ZIP archive bytes.
  """
  tmp_buffer = io.BytesIO()
  with zipfile.ZipFile(tmp_buffer, "w") as tmp_zf:
    for tmp_name, tmp_data in entries.items():
      tmp_zf.writestr(tmp_name, tmp_data)
  return tmp_buffer.getvalue()


def test_resolve_local_py_with_metadata_and_ast_version(
    tmp_path: pathlib.Path,
) -> None:
  """Resolves a single .py plugin and parses metadata without executing it.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_file = tmp_path / "my_tool-2.0.py"
  tmp_file.write_text(
      "# Author: Ada\n"
      "# Citation-Required: Yes\n"
      '__version__ = "2.1.0"\n'
      'raise RuntimeError("must not execute during resolve")\n',
      encoding="utf-8",
  )
  tmp_resolved = sources.resolve_source(tmp_file, tmp_path / "stage")
  assert tmp_resolved.name == "my_tool"
  assert tmp_resolved.is_package is False
  assert tmp_resolved.version == "2.1.0"
  assert tmp_resolved.citation_required is True
  assert tmp_resolved.metadata["Author"] == "Ada"
  assert tmp_resolved.source_kind == "local"
  assert tmp_resolved.staged_path.is_file()


def test_resolve_local_folder_with_requirements(tmp_path: pathlib.Path) -> None:
  """Resolves a plugin directory and reads requirements.txt lines.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_dir = tmp_path / "cool_pkg"
  tmp_dir.mkdir()
  (tmp_dir / "__init__.py").write_text(
      "# Version: 0.4.0\ndef __init_plugin__(app=None):\n  pass\n",
      encoding="utf-8",
  )
  (tmp_dir / "requirements.txt").write_text(
      "# comment\n\nrequests>=2.31\npackaging==24.0  # inline\n",
      encoding="utf-8",
  )
  tmp_resolved = sources.resolve_source(tmp_dir, tmp_path / "stage")
  assert tmp_resolved.name == "cool_pkg"
  assert tmp_resolved.is_package is True
  assert tmp_resolved.version == "0.4.0"
  assert tmp_resolved.requirements == ("requests>=2.31", "packaging==24.0")


def test_resolve_zip_and_tar_gz_packages_and_single_py(
    tmp_path: pathlib.Path,
) -> None:
  """Extracts package ZIPs, GitHub zipballs, single-.py ZIPs, and .tar.gz.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_gh_zip = tmp_path / "repo.zip"
  tmp_gh_zip.write_bytes(
      _zip_bytes(
          {
              "repo-main/my_pkg/__init__.py": b"# Version: 1.0\n",
              "repo-main/requirements.txt": b"scipy>=1.12\n",
          }
      )
  )
  tmp_res_gh = sources.resolve_source(tmp_gh_zip, tmp_path / "stage1")
  assert tmp_res_gh.name == "my_pkg"
  assert tmp_res_gh.is_package is True
  assert tmp_res_gh.requirements == ("scipy>=1.12",)

  tmp_single_zip = tmp_path / "single.zip"
  tmp_single_zip.write_bytes(
      _zip_bytes(
          {
              "repo-main/hello_plugin.py": b"# Version: 3.0\n",
              "repo-main/setup.py": b"# ignored\n",
          }
      )
  )
  tmp_res_single = sources.resolve_source(tmp_single_zip, tmp_path / "stage2")
  assert tmp_res_single.name == "hello_plugin"
  assert tmp_res_single.is_package is False
  assert tmp_res_single.version == "3.0"

  tmp_tar = tmp_path / "tar_pkg.tar.gz"
  with tarfile.open(tmp_tar, "w:gz") as tmp_tf:
    tmp_bytes = b"# Version: 2.0\n"
    tmp_entry = tarfile.TarInfo("tar_pkg/__init__.py")
    tmp_entry.size = len(tmp_bytes)
    tmp_tf.addfile(tmp_entry, io.BytesIO(tmp_bytes))
  tmp_res_tar = sources.resolve_source(tmp_tar, tmp_path / "stage3")
  assert tmp_res_tar.name == "tar_pkg"
  assert tmp_res_tar.is_package is True


def test_safe_extract_rejects_zip_slip_and_symlinks(
    tmp_path: pathlib.Path,
) -> None:
  """Rejects path traversal and symlink entries in ZIP and tar archives.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_slip_zip = tmp_path / "slip.zip"
  tmp_slip_zip.write_bytes(_zip_bytes({"../escape.py": b"print(1)\n"}))
  with pytest.raises(sources.SourceResolutionError):
    sources.resolve_source(tmp_slip_zip, tmp_path / "stage_slip")

  tmp_sym_zip = tmp_path / "sym.zip"
  tmp_buffer = io.BytesIO()
  with zipfile.ZipFile(tmp_buffer, "w") as tmp_zf:
    tmp_zi = zipfile.ZipInfo("pkg/__init__.py")
    tmp_zi.external_attr = (stat.S_IFLNK | 0o777) << 16
    tmp_zf.writestr(tmp_zi, "/etc/passwd")
  tmp_sym_zip.write_bytes(tmp_buffer.getvalue())
  with pytest.raises(sources.SourceResolutionError):
    sources.resolve_source(tmp_sym_zip, tmp_path / "stage_sym")

  tmp_bad_name = tmp_path / "123invalid.py"
  tmp_bad_name.write_text("", encoding="utf-8")
  with pytest.raises(sources.SourceResolutionError):
    sources.resolve_source(tmp_bad_name, tmp_path / "stage_bad")


def test_fetch_pymolwiki_inline_redirect_and_infobox(
    tmp_path: pathlib.Path,
) -> None:
  """Fetches PyMOLWiki scripts via HTTPS with redirect and Infobox support.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_routes = {
      "https://pymolwiki.org/index.php?title=Old_Tool&action=raw": (
          b"#REDIRECT [[New_Tool]]"
      ),
      "https://pymolwiki.org/index.php?title=New_Tool&action=raw": (
          b"{{Infobox script-repo | filename = scripts/color_by_rmsd.py }}"
      ),
      "https://raw.githubusercontent.com/Pymol-Scripts/Pymol-script-repo/"
      "master/scripts/color_by_rmsd.py": (
          b"# Version: 1.5\nfrom pymol import cmd\ncmd.extend('c', lambda: 1)\n"
      ),
      "https://pymolwiki.org/index.php?title=Inline_Tool&action=raw": (
          b"<syntaxhighlight lang='python'>\n"
          b"# Version: 0.9\n"
          b"from pymol import cmd\n"
          b"cmd.extend('inline_cmd', lambda: None)\n"
          b"</syntaxhighlight>"
      ),
  }
  tmp_opener = _make_opener(tmp_routes)

  tmp_res1 = sources.resolve_source(
      "https://pymolwiki.org/index.php/Old_Tool",
      tmp_path / "stage1",
      opener=tmp_opener,
  )
  assert tmp_res1.name == "color_by_rmsd"
  assert tmp_res1.source_kind == "pymolwiki"
  assert tmp_res1.version == "1.5"

  tmp_res2 = sources.resolve_source(
      "https://pymolwiki.org/index.php?title=Inline_Tool",
      tmp_path / "stage2",
      opener=tmp_opener,
  )
  assert tmp_res2.name == "Inline_Tool"
  assert tmp_res2.version == "0.9"
  assert "cmd.extend" in tmp_res2.staged_path.read_text(encoding="utf-8")


def test_resolve_github_release_fallback_blob_and_sha256(
    tmp_path: pathlib.Path,
) -> None:
  """Resolves GitHub release zipball, default branch fallback, and SHA-256.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_release_zip = _zip_bytes(
      {"owner-tool-v2/my_gh/__init__.py": b"# Version: 2.0\n"}
  )
  tmp_branch_zip = _zip_bytes(
      {"tool2-dev/tool_two/__init__.py": b"# Version: 0.1\n"}
  )
  tmp_raw_py = b"# Version: 1.2\ndef __init_plugin__(app=None):\n  pass\n"
  tmp_sha = hashlib.sha256(tmp_raw_py).hexdigest()

  tmp_routes = {
      "https://api.github.com/repos/org/tool/releases/latest": json.dumps(
          {
              "tag_name": "v2.0",
              "assets": [
                  {
                      "name": "my_gh-2.0.zip",
                      "browser_download_url": (
                          "https://github.com/org/tool/releases/download/"
                          "v2.0/my_gh-2.0.zip"
                      ),
                  }
              ],
          }
      ).encode("utf-8"),
      "https://github.com/org/tool/releases/download/v2.0/my_gh-2.0.zip": (
          tmp_release_zip
      ),
      "https://api.github.com/repos/org/tool2": json.dumps(
          {"default_branch": "dev"}
      ).encode("utf-8"),
      "https://github.com/org/tool2/archive/refs/heads/dev.zip": tmp_branch_zip,
      "https://raw.githubusercontent.com/org/blobrepo/main/blob_plug.py": (
          tmp_raw_py
      ),
  }
  tmp_opener = _make_opener(tmp_routes)

  tmp_gh_rel = sources.resolve_source(
      "https://github.com/org/tool", tmp_path / "s1", opener=tmp_opener
  )
  assert tmp_gh_rel.name == "my_gh"
  assert tmp_gh_rel.source_kind == "github"
  assert tmp_gh_rel.version == "2.0"

  tmp_gh_branch = sources.resolve_source(
      "https://github.com/org/tool2", tmp_path / "s2", opener=tmp_opener
  )
  assert tmp_gh_branch.name == "tool_two"
  assert tmp_gh_branch.source_kind == "github"

  tmp_gh_blob = sources.resolve_source(
      "https://github.com/org/blobrepo/blob/main/blob_plug.py",
      tmp_path / "s3",
      expected_sha256=tmp_sha,
      opener=tmp_opener,
  )
  assert tmp_gh_blob.name == "blob_plug"
  assert tmp_gh_blob.sha256 == tmp_sha

  with pytest.raises(sources.SourceResolutionError, match="SHA-256"):
    sources.resolve_source(
        "https://raw.githubusercontent.com/org/blobrepo/main/blob_plug.py",
        tmp_path / "s4",
        expected_sha256="0" * 64,
        opener=tmp_opener,
    )


def test_resolve_github_archive_root_package_normalizes_name(
    tmp_path: pathlib.Path,
) -> None:
  """Normalizes hyphenated GitHub archive wrapper directory package names.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_demo_zip = _zip_bytes(
      {
          "my-demo-plugin-7ed305eab4c9381a/__init__.py": (
              b"# Version: 1.0\ndef __init_plugin__(app=None):\n  pass\n"
          ),
          "my-demo-plugin-7ed305eab4c9381a/widget.ui": b"<ui/>\n",
      }
  )
  tmp_sha = hashlib.sha256(tmp_demo_zip).hexdigest()
  tmp_url = (
      "https://github.com/org/my-demo-plugin/archive/"
      "7ed305eab4c9381a.zip"
  )
  tmp_opener = _make_opener({tmp_url: tmp_demo_zip})
  tmp_resolved = sources.resolve_source(
      tmp_url,
      tmp_path / "stage_norm",
      expected_sha256=tmp_sha,
      source_kind_hint="github",
      opener=tmp_opener,
  )
  assert tmp_resolved.name == "my_demo_plugin"
  assert tmp_resolved.is_package is True
  assert (tmp_resolved.staged_path / "widget.ui").is_file()


def test_duplicate_resolve_source_isolation_and_percent_pymolwiki_url(
    tmp_path: pathlib.Path,
) -> None:
  """Isolates repeated resolve_source staging and unquotes PyMOLWiki paths.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_local = tmp_path / "dup_plug.py"
  tmp_local.write_text("# Version: 1.0\n", encoding="utf-8")
  tmp_parent = tmp_path / "batch_stage"
  tmp_first = sources.resolve_source(tmp_local, tmp_parent)
  tmp_second = sources.resolve_source(tmp_local, tmp_parent)
  assert tmp_first.staged_path != tmp_second.staged_path
  assert tmp_first.staged_path.is_file()
  assert tmp_second.staged_path.is_file()

  tmp_routes = {
      "https://pymolwiki.org/index.php?title=My_Tool&action=raw": (
          b"<source lang='python'>\n# Version: 1.1\n</source>"
      ),
  }
  tmp_wiki = sources.resolve_source(
      "https://pymolwiki.org/index.php/My%20Tool",
      tmp_parent,
      opener=_make_opener(tmp_routes),
  )
  assert tmp_wiki.name == "My_Tool"
  assert tmp_wiki.version == "1.1"
