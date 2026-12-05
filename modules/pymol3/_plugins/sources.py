# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Source resolution, safe archive extraction, and remote plugin fetchers."""

from __future__ import annotations

import ast
import dataclasses
import hashlib
import json
import keyword
import pathlib
import re
import shutil
import stat
import tarfile
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections.abc import Callable

_USER_AGENT = "PyMOL-Open-Source"
"""User-Agent header sent to GitHub API and plugin download endpoints."""

_ARCHIVE_SUFFIXES = (".zip", ".tar.gz", ".tgz")
"""Archive file suffixes accepted by the plugin installer."""

_IGNORED_SINGLE_FILES = frozenset({"setup.py", "conftest.py"})
"""Top-level Python files ignored when scanning a repo for a single .py."""

_IGNORED_PACKAGE_DIRS = frozenset({"tests", "test", "docs", "__pycache__"})
"""Package directory names skipped when scanning an archive for a plugin."""

_PYMOLWIKI_INFOBOX_RE = re.compile(
    r"\{\{Infobox\s+script-repo.*?\|\s*filename\s*=\s*([^|\s\}]+).*?\}\}",
    re.DOTALL | re.IGNORECASE,
)
"""Regex matching PyMOLWiki Infobox script-repo filename fields."""

_PYMOLWIKI_SOURCE_RE = re.compile(
    r"<(?:source|syntaxhighlight)\b[^>]*>(.*?)</(?:source|syntaxhighlight)>",
    re.DOTALL | re.IGNORECASE,
)
"""Regex matching code blocks on PyMOLWiki raw pages."""

_PYMOLWIKI_REDIRECT_RE = re.compile(
    r"^\s*#REDIRECT\s*\[\[(.*?)\]\]", re.IGNORECASE
)
"""Regex matching MediaWiki redirect directives."""

_NAME_PREFIX_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)")
"""Regex extracting a leading Python identifier from a versioned filename."""

_ARCHIVE_SUFFIX_RE = re.compile(
    r"(?:-[0-9a-f]{7,40}|-v?\d+(?:\.\d+)*|-(?:main|master))$",
    re.IGNORECASE,
)
"""Regex stripping trailing GitHub archive commit, tag, or branch suffixes."""


class SourceResolutionError(Exception):
  """Raised when a plugin source cannot be fetched, unpacked, or validated."""


@dataclasses.dataclass(frozen=True)
class ResolvedPlugin:
  """Staged plugin ready for confirmation and installation.

  Attributes:
    name: Validated Python module name for the plugin.
    staged_path: Staged .py file or package folder inside staging_root.
    is_package: True when staged_path is a directory with __init__.py.
    source_kind: Origin kind (catalog, url, github, pymolwiki,
      or local).
    source_ref: Canonical source string (URL, catalog name, or file path).
    version: Parsed plugin version string, or empty string when absent.
    metadata: Parsed hash-comment metadata headers.
    citation_required: True when Citation-Required: Yes is present.
    requirements: Pip requirement lines parsed from requirements.txt.
    staging_root: Temporary staging folder owning staged_path.
    sha256: Hexadecimal SHA-256 of the downloaded payload when fetched remotely.
    catalog_name: Matching catalog entry name when resolved from catalog.
  """

  name: str
  staged_path: pathlib.Path
  is_package: bool
  source_kind: str
  source_ref: str
  version: str
  metadata: dict[str, str]
  citation_required: bool
  requirements: tuple[str, ...]
  staging_root: pathlib.Path | None
  sha256: str = ""
  catalog_name: str = ""


def validate_plugin_name(name: str) -> str:
  """Validates that name is a safe, importable Python module identifier.

  Args:
    name: Candidate plugin module name.

  Returns:
    The validated name.

  Raises:
    SourceResolutionError: name is empty, reserved, starts with _ or
      ., or is not a Python identifier.
  """
  tmp_name = name.strip()
  if (
      not tmp_name
      or tmp_name.startswith(("_", "."))
      or keyword.iskeyword(tmp_name)
      or not tmp_name.isidentifier()
  ):
    raise SourceResolutionError(
        f"Invalid plugin module name: {name!r}."
    )
  return tmp_name


def _derive_name_from_stem(stem: str) -> str:
  """Extracts and validates a module name from a possibly versioned filename.

  Args:
    stem: Filename without extension (e.g. foo-1.0 or my_tool).

  Returns:
    Validated module name.

  Raises:
    SourceResolutionError: No valid Python identifier prefix exists.
  """
  tmp_match = _NAME_PREFIX_RE.match(stem)
  if tmp_match is None:
    raise SourceResolutionError(
        f"Invalid plugin module name derived from {stem!r}."
    )
  return validate_plugin_name(tmp_match.group(1))


def _sanitize_package_name(raw_name: str, fallback_name: str = "") -> str:
  """Derives a valid Python package name from an archive directory name.

  Args:
    raw_name: Extracted directory name (for example repo-name-abcdef1234).
    fallback_name: Optional explicit module name override.

  Returns:
    Validated Python identifier module name.

  Raises:
    SourceResolutionError: Derived name is not a valid Python identifier.
  """
  if fallback_name.strip():
    return validate_plugin_name(fallback_name)
  tmp_stripped = _ARCHIVE_SUFFIX_RE.sub("", raw_name.strip())
  tmp_normalized = re.sub(r"[-.\s]+", "_", tmp_stripped).strip("_")
  return validate_plugin_name(tmp_normalized)


def _ensure_within_root(
    root: pathlib.Path, member_path: str
) -> pathlib.Path:
  """Resolves an archive member path inside root and blocks traversal.

  Args:
    root: Resolved extraction root directory.
    member_path: Raw member path from the archive.

  Returns:
    Resolved destination path guaranteed to lie inside root.

  Raises:
    SourceResolutionError: The member path is absolute or escapes root.
  """
  tmp_pure = pathlib.PurePosixPath(member_path.replace("\\", "/"))
  if tmp_pure.is_absolute() or member_path.startswith(("/", "\\")):
    raise SourceResolutionError(
        f"Archive contains an absolute path: {member_path!r}."
    )
  if any(tmp_part == ".." for tmp_part in tmp_pure.parts):
    raise SourceResolutionError(
        f"Archive contains path traversal: {member_path!r}."
    )
  tmp_target = (root / pathlib.Path(*tmp_pure.parts)).resolve()
  if tmp_target != root and not tmp_target.is_relative_to(root):
    raise SourceResolutionError(
        f"Archive member escapes destination folder: {member_path!r}."
    )
  return tmp_target


def safe_extract_archive(
    archive_path: pathlib.Path, dest_dir: pathlib.Path
) -> pathlib.Path:
  """Extracts a .zip, .tar.gz, or .tgz safely into dest_dir.

  Rejects absolute paths, .. traversal, symlinks, hardlinks, and empty
  archives.

  Args:
    archive_path: Local archive file path.
    dest_dir: Target extraction directory (created if missing).

  Returns:
    Resolved dest_dir.

  Raises:
    SourceResolutionError: Archive is corrupt, empty, unsupported, or unsafe.
  """
  dest_dir.mkdir(parents=True, exist_ok=True)
  tmp_root = dest_dir.resolve()
  tmp_lower = archive_path.name.lower()
  if tmp_lower.endswith(".zip"):
    return _extract_zip(archive_path, tmp_root)
  if tmp_lower.endswith((".tar.gz", ".tgz")):
    return _extract_tar(archive_path, tmp_root)
  raise SourceResolutionError(
      f"Unsupported archive format: {archive_path.name}."
  )


def _extract_zip(
    archive_path: pathlib.Path, root: pathlib.Path
) -> pathlib.Path:
  """Safely extracts a ZIP archive into root.

  Args:
    archive_path: Local .zip path.
    root: Resolved destination directory.

  Returns:
    root.

  Raises:
    SourceResolutionError: Archive is invalid, empty, or contains unsafe items.
  """
  try:
    with zipfile.ZipFile(archive_path, "r") as tmp_zf:
      tmp_infos = tmp_zf.infolist()
      if not tmp_infos:
        raise SourceResolutionError("ZIP archive is empty.")
      for tmp_entry in tmp_infos:
        if stat.S_ISLNK(tmp_entry.external_attr >> 16):
          raise SourceResolutionError(
              f"ZIP archive contains a symlink: {tmp_entry.filename!r}."
          )
        tmp_target = _ensure_within_root(root, tmp_entry.filename)
        if tmp_entry.is_dir():
          tmp_target.mkdir(parents=True, exist_ok=True)
          continue
        tmp_target.parent.mkdir(parents=True, exist_ok=True)
        with tmp_zf.open(tmp_entry, "r") as tmp_source:
          with open(tmp_target, "wb") as tmp_destination:
            shutil.copyfileobj(tmp_source, tmp_destination)
  except zipfile.BadZipFile as exception:
    raise SourceResolutionError(
        f"Invalid ZIP archive {archive_path.name}: {exception}"
    ) from exception
  return root


def _extract_tar(
    archive_path: pathlib.Path, root: pathlib.Path
) -> pathlib.Path:
  """Safely extracts a gzip-compressed tar archive into root.

  Args:
    archive_path: Local .tar.gz or .tgz path.
    root: Resolved destination directory.

  Returns:
    root.

  Raises:
    SourceResolutionError: Archive is invalid, empty, or contains unsafe items.
  """
  try:
    with tarfile.open(archive_path, "r:gz") as tmp_tf:
      tmp_members = tmp_tf.getmembers()
      if not tmp_members:
        raise SourceResolutionError("Archive is empty.")
      for tmp_member in tmp_members:
        if tmp_member.issym() or tmp_member.islnk():
          raise SourceResolutionError(
              f"Archive contains a link entry: {tmp_member.name!r}."
          )
        tmp_target = _ensure_within_root(root, tmp_member.name)
        if tmp_member.isdir():
          tmp_target.mkdir(parents=True, exist_ok=True)
          continue
        if not tmp_member.isfile():
          continue
        tmp_source = tmp_tf.extractfile(tmp_member)
        if tmp_source is None:
          continue
        tmp_target.parent.mkdir(parents=True, exist_ok=True)
        with tmp_source, open(tmp_target, "wb") as tmp_destination:
          shutil.copyfileobj(tmp_source, tmp_destination)
  except (tarfile.TarError, OSError) as exception:
    raise SourceResolutionError(
        f"Invalid tar archive {archive_path.name}: {exception}"
    ) from exception
  return root


def _parse_requirements_file(req_path: pathlib.Path) -> tuple[str, ...]:
  """Reads pip requirement lines from req_path, stripping comments.

  Args:
    req_path: Path to a requirements.txt file.

  Returns:
    Tuple of cleaned requirement lines.
  """
  if not req_path.is_file():
    return ()
  tmp_lines: list[str] = []
  for tmp_raw in req_path.read_text(
      encoding="utf-8", errors="replace"
  ).splitlines():
    tmp_stripped = tmp_raw.split("#", 1)[0].strip()
    if tmp_stripped:
      tmp_lines.append(tmp_stripped)
  return tuple(tmp_lines)


def _gather_requirements(
    root_dir: pathlib.Path, payload_path: pathlib.Path
) -> tuple[str, ...]:
  """Collects requirements from payload_path or enclosing archive root.

  Args:
    root_dir: Extraction root or plugin parent directory.
    payload_path: Located plugin package directory or .py file.

  Returns:
    Deduplicated tuple of requirement strings.
  """
  tmp_candidates: list[pathlib.Path] = []
  if payload_path.is_dir():
    tmp_candidates.append(payload_path / "requirements.txt")
  if payload_path.parent != root_dir:
    tmp_candidates.append(payload_path.parent / "requirements.txt")
  tmp_candidates.append(root_dir / "requirements.txt")
  tmp_seen: list[str] = []
  for tmp_req_file in tmp_candidates:
    for tmp_line in _parse_requirements_file(tmp_req_file):
      if tmp_line not in tmp_seen:
        tmp_seen.append(tmp_line)
  return tuple(tmp_seen)


def _visible_subdirs(folder: pathlib.Path) -> list[pathlib.Path]:
  """Returns non-hidden subdirectories excluding test/cache folders.

  Args:
    folder: Parent folder to inspect.

  Returns:
    Sorted list of candidate subdirectories.
  """
  return sorted(
      tmp_child
      for tmp_child in folder.iterdir()
      if tmp_child.is_dir()
      and not tmp_child.name.startswith((".", "_"))
      and tmp_child.name not in _IGNORED_PACKAGE_DIRS
  )


def locate_plugin_in_tree(
    root_dir: pathlib.Path, fallback_name: str = ""
) -> tuple[str, pathlib.Path, bool, tuple[str, ...]]:
  """Finds a single plugin package or .py file inside root_dir.

  Args:
    root_dir: Extracted archive root or local directory.
    fallback_name: Fallback module name when root_dir itself is a package.

  Returns:
    (plugin_name, payload_path, is_package, requirements).

  Raises:
    SourceResolutionError: No unambiguous plugin payload is found.
  """
  if (root_dir / "__init__.py").is_file():
    tmp_name = _sanitize_package_name(root_dir.name, fallback_name)
    return (
        tmp_name,
        root_dir,
        True,
        _gather_requirements(root_dir, root_dir),
    )

  tmp_direct_pkgs = [
      tmp_dir
      for tmp_dir in _visible_subdirs(root_dir)
      if (tmp_dir / "__init__.py").is_file()
  ]
  if len(tmp_direct_pkgs) == 1:
    tmp_pkg = tmp_direct_pkgs[0]
    tmp_name = _sanitize_package_name(tmp_pkg.name)
    return tmp_name, tmp_pkg, True, _gather_requirements(root_dir, tmp_pkg)
  if len(tmp_direct_pkgs) > 1:
    raise SourceResolutionError(
        "Archive contains multiple plugin packages."
    )

  tmp_subdirs = _visible_subdirs(root_dir)
  tmp_nested_pkgs = [
      tmp_child
      for tmp_parent in tmp_subdirs
      for tmp_child in _visible_subdirs(tmp_parent)
      if (tmp_child / "__init__.py").is_file()
  ]
  if len(tmp_nested_pkgs) == 1:
    tmp_pkg = tmp_nested_pkgs[0]
    tmp_name = validate_plugin_name(tmp_pkg.name)
    return tmp_name, tmp_pkg, True, _gather_requirements(root_dir, tmp_pkg)
  if len(tmp_nested_pkgs) > 1:
    raise SourceResolutionError(
        "Archive contains multiple plugin packages."
    )

  tmp_py_candidates = _find_single_py_candidates(root_dir, tmp_subdirs)
  if len(tmp_py_candidates) == 1:
    tmp_py = tmp_py_candidates[0]
    tmp_name = _derive_name_from_stem(tmp_py.stem)
    return tmp_name, tmp_py, False, _gather_requirements(root_dir, tmp_py)
  if len(tmp_py_candidates) > 1:
    raise SourceResolutionError(
        "Archive contains multiple top-level Python scripts."
    )
  raise SourceResolutionError(
      "No plugin package (__init__.py) or Python plugin file (.py) found."
  )


def _find_single_py_candidates(
    root_dir: pathlib.Path, subdirs: list[pathlib.Path]
) -> list[pathlib.Path]:
  """Finds candidate single-file plugins at root or inside one wrapper dir.

  Args:
    root_dir: Extraction root directory.
    subdirs: Non-ignored subdirectories of root_dir.

  Returns:
    Sorted list of candidate .py files.
  """

  def _py_in(folder: pathlib.Path) -> list[pathlib.Path]:
    """Lists non-ignored top-level Python files inside folder.

    Args:
      folder: Directory to scan.

    Returns:
      Sorted list of candidate .py paths.
    """
    return sorted(
        tmp_file
        for tmp_file in folder.iterdir()
        if tmp_file.is_file()
        and tmp_file.suffix.lower() == ".py"
        and not tmp_file.name.startswith((".", "_", "test_"))
        and tmp_file.name not in _IGNORED_SINGLE_FILES
    )

  tmp_direct = _py_in(root_dir)
  if tmp_direct:
    return tmp_direct
  if len(subdirs) == 1:
    return _py_in(subdirs[0])
  return []


def _ast_version_literal(source_text: str) -> str:
  """Extracts a string literal assigned to __version__ without exec.

  Args:
    source_text: Python source text.

  Returns:
    Version string or empty string.
  """
  try:
    tmp_tree = ast.parse(source_text)
  except SyntaxError:
    return ""
  for tmp_node in tmp_tree.body:
    if isinstance(tmp_node, ast.Assign):
      for tmp_target in tmp_node.targets:
        if (
            isinstance(tmp_target, ast.Name)
            and tmp_target.id == "__version__"
            and isinstance(tmp_node.value, ast.Constant)
            and isinstance(tmp_node.value.value, str)
        ):
          return tmp_node.value.value.strip()
  return ""


def parse_plugin_metadata(
    entry_file: pathlib.Path,
) -> tuple[dict[str, str], str, bool]:
  """Parses PyMOL header metadata, version, and citation flag from a file.

  Args:
    entry_file: Plugin .py or __init__.py path.

  Returns:
    (metadata_dict, version, citation_required).
  """
  tmp_text = entry_file.read_text(encoding="utf-8", errors="replace")
  tmp_metadata: dict[str, str] = {}
  for tmp_line in tmp_text.splitlines():
    if not tmp_line.strip():
      continue
    if not tmp_line.startswith("#"):
      break
    if ":" in tmp_line:
      tmp_key, tmp_value = tmp_line[1:].split(":", 1)
      tmp_metadata[tmp_key.strip()] = tmp_value.strip()
  tmp_version = tmp_metadata.get("Version", "")
  if not tmp_version:
    tmp_version = _ast_version_literal(tmp_text)
  tmp_citation = (
      tmp_metadata.get("Citation-Required", "No").strip().lower() == "yes"
  )
  return tmp_metadata, str(tmp_version), tmp_citation


def _open_url(
    url: str,
    opener: Callable[..., object] | None = None,
    timeout: float = 15.0,
) -> tuple[bytes, str]:
  """Downloads url via opener or urllib.request.urlopen.

  Args:
    url: HTTP or HTTPS URL to fetch.
    opener: Optional mockable urlopen callable.
    timeout: Socket timeout in seconds.

  Returns:
    (body_bytes, effective_url).

  Raises:
    SourceResolutionError: Network or HTTP failure occurs.
  """
  tmp_opener = urllib.request.urlopen if opener is None else opener
  tmp_request = urllib.request.Request(
      url, headers={"User-Agent": _USER_AGENT}
  )
  try:
    with tmp_opener(tmp_request, timeout=timeout) as tmp_response:
      tmp_data = tmp_response.read()
      tmp_final_url = getattr(tmp_response, "url", url) or url
      return bytes(tmp_data), str(tmp_final_url)
  except (
      urllib.error.URLError,
      urllib.error.HTTPError,
      OSError,
  ) as exception:
    raise SourceResolutionError(
        f"Download failed for {url}: {exception}"
    ) from exception


def _verify_sha256(payload: bytes, expected_sha256: str) -> str:
  """Computes SHA-256 and verifies it against expected_sha256 if given.

  Args:
    payload: Downloaded bytes.
    expected_sha256: Expected hex digest or empty string to skip checking.

  Returns:
    Lowercase hexadecimal SHA-256 of payload.

  Raises:
    SourceResolutionError: Digest does not match expected_sha256.
  """
  tmp_actual = hashlib.sha256(payload).hexdigest().lower()
  tmp_expected = expected_sha256.strip().lower()
  if tmp_expected and tmp_actual != tmp_expected:
    raise SourceResolutionError(
        f"SHA-256 mismatch: expected {tmp_expected}, got {tmp_actual}."
    )
  return tmp_actual


def _parse_pymolwiki_title(url_or_title: str) -> str:
  """Extracts a normalized PyMOLWiki page title from a URL or title string.

  Args:
    url_or_title: PyMOLWiki URL or page title.

  Returns:
    Normalized MediaWiki page title.

  Raises:
    SourceResolutionError: URL cannot be parsed into a page title.
  """
  tmp_raw = url_or_title.strip().split("#", 1)[0]
  if "://" in tmp_raw:
    tmp_parsed = urllib.parse.urlparse(tmp_raw)
    tmp_query = urllib.parse.parse_qs(tmp_parsed.query)
    if "title" in tmp_query and tmp_query["title"]:
      tmp_title = tmp_query["title"][0]
    elif "/index.php/" in tmp_parsed.path:
      tmp_title = urllib.parse.unquote(
          tmp_parsed.path.split("/index.php/", 1)[1]
      )
    elif tmp_parsed.path.strip("/"):
      tmp_title = urllib.parse.unquote(
          tmp_parsed.path.strip("/").rsplit("/", 1)[-1]
      )
    else:
      raise SourceResolutionError(
          f"Could not parse PyMOLWiki URL: {url_or_title}"
      )
  else:
    tmp_title = tmp_raw
  if not tmp_title:
    raise SourceResolutionError(
        f"Could not parse PyMOLWiki URL: {url_or_title}"
    )
  return tmp_title[0].upper() + tmp_title[1:].replace(" ", "_")


def fetch_pymolwiki_script(
    url_or_title: str,
    dest_dir: pathlib.Path,
    opener: Callable[..., object] | None = None,
    timeout: float = 15.0,
    _depth: int = 0,
) -> pathlib.Path:
  """Downloads a PyMOLWiki script over HTTPS into dest_dir.

  Args:
    url_or_title: PyMOLWiki page URL or title.
    dest_dir: Staging folder for the downloaded .py file.
    opener: Optional mockable urlopen callable.
    timeout: Network timeout in seconds.
    _depth: Internal redirect recursion counter.

  Returns:
    Path to the saved .py file inside dest_dir.

  Raises:
    SourceResolutionError: Redirect loops, missing script blocks, or HTTP error.
  """
  if _depth > 5:
    raise SourceResolutionError("Too many PyMOLWiki redirects.")
  tmp_title = _parse_pymolwiki_title(url_or_title)
  tmp_encoded = urllib.parse.quote(tmp_title, safe="/:")
  tmp_raw_url = (
      f"https://pymolwiki.org/index.php?title={tmp_encoded}&action=raw"
  )
  tmp_bytes, _ = _open_url(tmp_raw_url, opener=opener, timeout=timeout)
  tmp_text = tmp_bytes.decode("utf-8", errors="replace")

  tmp_redirect = _PYMOLWIKI_REDIRECT_RE.match(tmp_text)
  if tmp_redirect is not None:
    return fetch_pymolwiki_script(
        tmp_redirect.group(1),
        dest_dir,
        opener=opener,
        timeout=timeout,
        _depth=_depth + 1,
    )

  tmp_infobox = _PYMOLWIKI_INFOBOX_RE.findall(tmp_text)
  if tmp_infobox:
    tmp_repo_file = tmp_infobox[0].lstrip("/")
    tmp_repo_url = (
        "https://raw.githubusercontent.com/"
        f"Pymol-Scripts/Pymol-script-repo/master/{tmp_repo_file}"
    )
    tmp_script_bytes, _ = _open_url(
        tmp_repo_url, opener=opener, timeout=timeout
    )
    tmp_filename = pathlib.PurePosixPath(tmp_repo_file).name
    tmp_stem = _derive_name_from_stem(pathlib.Path(tmp_filename).stem)
    tmp_out = dest_dir / f"{tmp_stem}.py"
    tmp_out.write_bytes(tmp_script_bytes)
    return tmp_out

  tmp_chunks = _PYMOLWIKI_SOURCE_RE.findall(tmp_text)
  tmp_extend_chunks = [
      tmp_chunk for tmp_chunk in tmp_chunks if "cmd.extend" in tmp_chunk
  ]
  tmp_chosen = tmp_extend_chunks or tmp_chunks
  if not tmp_chosen:
    raise SourceResolutionError(
        f"No Python script block found on PyMOLWiki page {tmp_title!r}."
    )
  tmp_stem = _derive_name_from_stem(tmp_title)
  tmp_out = dest_dir / f"{tmp_stem}.py"
  tmp_out.write_text(tmp_chosen[0].lstrip("\r\n"), encoding="utf-8")
  return tmp_out


def _github_release_zip_url(
    owner: str,
    repo: str,
    opener: Callable[..., object] | None,
    timeout: float,
) -> str | None:
  """Returns the latest release .zip asset or zipball URL, if one exists.

  Args:
    owner: GitHub owner/org.
    repo: GitHub repository name.
    opener: Optional mockable urlopen callable.
    timeout: Network timeout in seconds.

  Returns:
    ZIP download URL or None when no release is published.
  """
  tmp_api = f"https://api.github.com/repos/{owner}/{repo}/releases/latest"
  try:
    tmp_data, _ = _open_url(tmp_api, opener=opener, timeout=timeout)
    tmp_release = json.loads(tmp_data.decode("utf-8"))
  except (SourceResolutionError, ValueError):
    return None
  if not isinstance(tmp_release, dict):
    return None
  for tmp_asset in tmp_release.get("assets") or ():
    if isinstance(tmp_asset, dict):
      tmp_name = str(tmp_asset.get("name", "")).lower()
      tmp_dl = str(tmp_asset.get("browser_download_url", ""))
      if tmp_name.endswith(".zip") and tmp_dl:
        return tmp_dl
  tmp_zipball = tmp_release.get("zipball_url")
  return str(tmp_zipball) if tmp_zipball else None


def _github_default_branch_zip_url(
    owner: str,
    repo: str,
    opener: Callable[..., object] | None,
    timeout: float,
) -> str:
  """Determines a GitHub repo's default branch archive ZIP URL.

  Args:
    owner: GitHub owner/org.
    repo: GitHub repository name.
    opener: Optional mockable urlopen callable.
    timeout: Network timeout in seconds.

  Returns:
    HTTPS archive ZIP URL.
  """
  tmp_api = f"https://api.github.com/repos/{owner}/{repo}"
  try:
    tmp_data, _ = _open_url(tmp_api, opener=opener, timeout=timeout)
    tmp_meta = json.loads(tmp_data.decode("utf-8"))
    tmp_branch = str(tmp_meta.get("default_branch", "")).strip() or "main"
  except (SourceResolutionError, ValueError):
    tmp_branch = "main"
  return (
      f"https://github.com/{owner}/{repo}/archive/refs/heads/{tmp_branch}.zip"
  )


def resolve_github_url(
    url: str,
    dest_dir: pathlib.Path,
    expected_sha256: str = "",
    opener: Callable[..., object] | None = None,
    timeout: float = 15.0,
) -> tuple[pathlib.Path, str]:
  """Downloads a GitHub repository, release, or /blob/ file.

  Args:
    url: GitHub HTTPS URL.
    dest_dir: Staging folder for the downloaded file.
    expected_sha256: Optional SHA-256 digest to enforce.
    opener: Optional mockable urlopen callable.
    timeout: Network timeout in seconds.

  Returns:
    (downloaded_file_path, actual_sha256).

  Raises:
    SourceResolutionError: URL cannot be parsed, download fails, or checksum
      mismatches.
  """
  tmp_parsed = urllib.parse.urlparse(url.strip())
  tmp_parts = [tmp_part for tmp_part in tmp_parsed.path.split("/") if tmp_part]
  if len(tmp_parts) < 2:
    raise SourceResolutionError(f"Invalid GitHub URL: {url}")
  tmp_owner = tmp_parts[0]
  tmp_repo = (
      tmp_parts[1][:-4] if tmp_parts[1].endswith(".git") else tmp_parts[1]
  )

  if len(tmp_parts) >= 4 and tmp_parts[2] == "blob":
    tmp_rest = "/".join(tmp_parts[3:])
    tmp_dl_url = (
        f"https://raw.githubusercontent.com/{tmp_owner}/{tmp_repo}/{tmp_rest}"
    )
    tmp_filename = pathlib.PurePosixPath(tmp_parts[-1]).name
  elif len(tmp_parts) >= 4 and (
      "/releases/download/" in tmp_parsed.path
      or tmp_parsed.path.lower().endswith(_ARCHIVE_SUFFIXES)
  ):
    tmp_dl_url = url.strip()
    tmp_filename = pathlib.PurePosixPath(tmp_parts[-1]).name
  elif (
      len(tmp_parts) >= 4
      and tmp_parts[2] == "releases"
      and tmp_parts[3] == "tag"
  ):
    if len(tmp_parts) < 5:
      raise SourceResolutionError(f"Missing release tag in GitHub URL: {url}")
    tmp_tag = tmp_parts[4]
    tmp_dl_url = (
        f"https://github.com/{tmp_owner}/{tmp_repo}/archive/"
        f"refs/tags/{tmp_tag}.zip"
    )
    tmp_filename = f"{tmp_repo}-{tmp_tag}.zip"
  else:
    tmp_dl_url = _github_release_zip_url(
        tmp_owner, tmp_repo, opener=opener, timeout=timeout
    )
    if not tmp_dl_url:
      tmp_dl_url = _github_default_branch_zip_url(
          tmp_owner, tmp_repo, opener=opener, timeout=timeout
      )
    tmp_filename = f"{tmp_repo}.zip"

  tmp_bytes, _ = _open_url(tmp_dl_url, opener=opener, timeout=timeout)
  tmp_sha = _verify_sha256(tmp_bytes, expected_sha256)
  tmp_out = dest_dir / tmp_filename
  tmp_out.write_bytes(tmp_bytes)
  return tmp_out, tmp_sha


def _classify_source(source: str, source_kind_hint: str) -> str:
  """Determines the canonical source_kind for source.

  Args:
    source: Raw URL or filesystem path string.
    source_kind_hint: Explicit caller hint (such as "catalog").

  Returns:
    One of catalog, pymolwiki, github, url, or local.
  """
  if source_kind_hint:
    return source_kind_hint
  tmp_lower = source.strip().lower()
  if tmp_lower.startswith(("http://", "https://")):
    tmp_host = urllib.parse.urlparse(tmp_lower).netloc
    if "pymolwiki.org" in tmp_host:
      return "pymolwiki"
    if tmp_host in ("github.com", "www.github.com"):
      return "github"
    return "url"
  return "local"


def _copy_local_payload(
    local_path: pathlib.Path,
    staging_root: pathlib.Path,
    expected_sha256: str,
) -> tuple[pathlib.Path, str]:
  """Copies a local file or extracts a local archive into staging_root.

  Args:
    local_path: Existing local .py, folder, or archive path.
    staging_root: Temporary staging directory.
    expected_sha256: Optional SHA-256 digest for local files/archives.

  Returns:
    (scan_root_or_file, sha256).

  Raises:
    SourceResolutionError: Path does not exist or has an unsupported type.
  """
  if not local_path.exists():
    raise SourceResolutionError(f"Source does not exist: {local_path}")
  if local_path.is_dir():
    tmp_copied = staging_root / local_path.name
    shutil.copytree(
        local_path,
        tmp_copied,
        ignore=shutil.ignore_patterns(".git", "__pycache__"),
    )
    return tmp_copied, ""
  tmp_lower = local_path.name.lower()
  if expected_sha256:
    tmp_sha = _verify_sha256(local_path.read_bytes(), expected_sha256)
  else:
    tmp_sha = ""
  if tmp_lower.endswith(_ARCHIVE_SUFFIXES):
    tmp_extract = staging_root / "extracted"
    safe_extract_archive(local_path, tmp_extract)
    return tmp_extract, tmp_sha
  if tmp_lower.endswith(".py"):
    tmp_dest = staging_root / local_path.name
    shutil.copy2(local_path, tmp_dest)
    return tmp_dest, tmp_sha
  raise SourceResolutionError(
      f"Unsupported plugin source file: {local_path.name}"
  )


def resolve_source(
    source: str | pathlib.Path,
    staging_parent: pathlib.Path,
    expected_sha256: str = "",
    source_kind_hint: str = "",
    catalog_name: str = "",
    opener: Callable[..., object] | None = None,
    timeout: float = 15.0,
) -> ResolvedPlugin:
  """Resolves any supported plugin source into a validated staged payload.

  Args:
    source: Local .py, directory, .zip/.tar.gz, PyMOLWiki URL,
      GitHub URL, or direct HTTP(S) file/archive URL.
    staging_parent: Parent folder where an isolated staging directory is made.
    expected_sha256: Optional SHA-256 digest to enforce on downloaded payloads.
    source_kind_hint: Optional provenance kind override (e.g. "catalog").
    catalog_name: Optional catalog entry identifier.
    opener: Optional mockable urlopen callable.
    timeout: Network timeout in seconds.

  Returns:
    Validated ResolvedPlugin ready for confirmation and installation.

  Raises:
    SourceResolutionError: Download, extraction, checksum, or validation fails.
  """
  staging_parent.mkdir(parents=True, exist_ok=True)
  tmp_staging = pathlib.Path(
      tempfile.mkdtemp(dir=str(staging_parent), prefix="stage_")
  )
  tmp_raw = str(source).strip()
  tmp_kind = _classify_source(tmp_raw, source_kind_hint)
  tmp_sha = ""

  try:
    if tmp_raw.lower().startswith(("http://", "https://")):
      tmp_host = urllib.parse.urlparse(tmp_raw.lower()).netloc
      if "pymolwiki.org" in tmp_host:
        tmp_downloaded = fetch_pymolwiki_script(
            tmp_raw, tmp_staging, opener=opener, timeout=timeout
        )
        if expected_sha256:
          tmp_sha = _verify_sha256(
              tmp_downloaded.read_bytes(), expected_sha256
          )
        tmp_scan_target = tmp_downloaded
      elif tmp_host in ("github.com", "www.github.com"):
        tmp_downloaded, tmp_sha = resolve_github_url(
            tmp_raw,
            tmp_staging,
            expected_sha256=expected_sha256,
            opener=opener,
            timeout=timeout,
        )
        tmp_scan_target = tmp_downloaded
      else:
        tmp_bytes, tmp_eff_url = _open_url(
            tmp_raw, opener=opener, timeout=timeout
        )
        tmp_sha = _verify_sha256(tmp_bytes, expected_sha256)
        tmp_url_name = pathlib.PurePosixPath(
            urllib.parse.urlparse(tmp_eff_url).path
        ).name
        if not tmp_url_name:
          tmp_url_name = "plugin.py"
        tmp_downloaded = tmp_staging / tmp_url_name
        tmp_downloaded.write_bytes(tmp_bytes)
        tmp_scan_target = tmp_downloaded

      if tmp_scan_target.name.lower().endswith(_ARCHIVE_SUFFIXES):
        tmp_extract = tmp_staging / "extracted"
        safe_extract_archive(tmp_scan_target, tmp_extract)
        tmp_scan_target = tmp_extract
    else:
      tmp_scan_target, tmp_sha = _copy_local_payload(
          pathlib.Path(tmp_raw), tmp_staging, expected_sha256
      )

    if tmp_scan_target.is_file() and tmp_scan_target.suffix.lower() == ".py":
      tmp_name = _derive_name_from_stem(tmp_scan_target.stem)
      tmp_staged_path = tmp_scan_target
      tmp_is_pkg = False
      tmp_reqs: tuple[str, ...] = ()
      tmp_entry = tmp_scan_target
    else:
      tmp_fallback = catalog_name or (
          pathlib.Path(tmp_raw).name if not tmp_raw.startswith("http") else ""
      )
      tmp_name, tmp_staged_path, tmp_is_pkg, tmp_reqs = locate_plugin_in_tree(
          tmp_scan_target, fallback_name=tmp_fallback
      )
      tmp_entry = (
          tmp_staged_path / "__init__.py" if tmp_is_pkg else tmp_staged_path
      )

    tmp_meta, tmp_version, tmp_citation = parse_plugin_metadata(tmp_entry)
    return ResolvedPlugin(
        name=tmp_name,
        staged_path=tmp_staged_path,
        is_package=tmp_is_pkg,
        source_kind=tmp_kind,
        source_ref=tmp_raw,
        version=tmp_version,
        metadata=tmp_meta,
        citation_required=tmp_citation,
        requirements=tmp_reqs,
        staging_root=tmp_staging,
        sha256=tmp_sha,
        catalog_name=catalog_name,
    )
  except Exception:
    shutil.rmtree(tmp_staging, ignore_errors=True)
    raise
