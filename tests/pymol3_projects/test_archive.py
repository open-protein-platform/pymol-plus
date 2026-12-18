# SPDX-License-Identifier: BSD-3-Clause
"""Tests for project ZIP export and safe ZIP import."""

import json
import pathlib
import stat
import zipfile

import pytest

from pymol3._projects import archive
from pymol3._projects import locks
from pymol3._projects import manifest


def _build_sample_project(project_dir: pathlib.Path) -> manifest.ProjectRecord:
  """Creates a sample project on disk with assets, sessions, and a lock file.

  Args:
    project_dir: Target project folder to populate.

  Returns:
    Written ``ProjectRecord``.
  """
  tmp_assets = project_dir / manifest.ASSETS_DIR_NAME
  tmp_sessions = project_dir / manifest.SESSIONS_DIR_NAME
  tmp_assets.mkdir(parents=True, exist_ok=True)
  tmp_sessions.mkdir(parents=True, exist_ok=True)
  (tmp_assets / "4HHB.cif").write_text("data_4HHB", encoding="utf-8")
  (tmp_sessions / "Overview.pse").write_bytes(b"overview-pse")
  (tmp_sessions / "Overview (fork).pse").write_bytes(b"fork-pse")
  locks.acquire_lock(project_dir, "c1", "owner-1", now=100.0)
  tmp_record = manifest.ProjectRecord(
      project_id="orig-id",
      title="Kinase study",
      folder=project_dir.name,
      created="2026-11-01T10:00:00+00:00",
      modified="2026-11-02T12:00:00+00:00",
      last_opened_chat_id="c2",
      chats=[
          manifest.ChatRecord(
              chat_id="c1",
              title="Overview",
              file="Overview.pse",
              created="2026-11-01T10:00:00+00:00",
              modified="2026-11-01T10:00:00+00:00",
          ),
          manifest.ChatRecord(
              chat_id="c2",
              title="Overview (fork)",
              file="Overview (fork).pse",
              created="2026-11-02T12:00:00+00:00",
              modified="2026-11-02T12:00:00+00:00",
              forked_from="c1",
          ),
      ],
  )
  return manifest.write_project_manifest(project_dir, tmp_record)


def test_export_excludes_locks_and_round_trips_with_suffix_on_duplicate(
    tmp_path: pathlib.Path,
):
  """Export omits .locks/ and re-importing under an existing name suffixes 2.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_library = tmp_path / "library"
  tmp_project = tmp_library / "Kinase study"
  _build_sample_project(tmp_project)
  tmp_zip_path = tmp_path / "kinase.zip"
  archive.export_project_zip(tmp_project, tmp_zip_path)

  with zipfile.ZipFile(tmp_zip_path, "r") as tmp_zip:
    tmp_names = tmp_zip.namelist()
  assert not any(
      tmp_name.startswith(f"{locks.LOCKS_DIR_NAME}/")
      for tmp_name in tmp_names
  )
  assert "project.json" in tmp_names
  assert "assets/4HHB.cif" in tmp_names
  assert "sessions/Overview.pse" in tmp_names

  tmp_imported = archive.import_project_zip(
      tmp_zip_path,
      tmp_library,
      ["Unsorted", "Kinase study"],
  )
  assert tmp_imported.project_id != "orig-id"
  assert tmp_imported.title == "Kinase study 2"
  assert tmp_imported.folder == "Kinase study 2"
  tmp_dest = tmp_library / tmp_imported.folder
  assert (tmp_dest / "assets" / "4HHB.cif").read_text(encoding="utf-8") == (
      "data_4HHB"
  )
  assert (tmp_dest / "sessions" / "Overview (fork).pse").read_bytes() == (
      b"fork-pse"
  )
  assert tmp_imported.chats[0].forked_from == "c1"


def test_import_accepts_wrapper_folder_and_synthesizes_missing_manifest(
    tmp_path: pathlib.Path,
):
  """ZIPs wrapped in one top folder or lacking project.json import cleanly.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_zip_path = tmp_path / "Ligand Study.zip"
  with zipfile.ZipFile(tmp_zip_path, "w") as tmp_zip:
    tmp_zip.writestr("Wrapped/sessions/Binding.pse", b"pse-bytes")
    tmp_zip.writestr("Wrapped/assets/ligand.sdf", b"sdf-bytes")

  tmp_library = tmp_path / "library"
  tmp_library.mkdir()
  tmp_imported = archive.import_project_zip(tmp_zip_path, tmp_library, [])
  assert tmp_imported.title == "Wrapped"
  assert len(tmp_imported.chats) == 1
  assert tmp_imported.chats[0].file == "Binding.pse"
  assert (tmp_library / tmp_imported.folder / "assets" / "ligand.sdf").is_file()


def test_import_rejects_zip_slip_symlinks_and_empty_archives(
    tmp_path: pathlib.Path,
):
  """Unsafe ZIP entries (traversal, symlink, empty) raise ArchiveError.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_library = tmp_path / "library"
  tmp_library.mkdir()

  tmp_traversal = tmp_path / "traversal.zip"
  with zipfile.ZipFile(tmp_traversal, "w") as tmp_zip:
    tmp_zip.writestr("../escape.txt", b"bad")
  with pytest.raises(archive.ArchiveError):
    archive.import_project_zip(tmp_traversal, tmp_library, [])
  assert not (tmp_path / "escape.txt").exists()

  tmp_symlink_zip = tmp_path / "symlink.zip"
  with zipfile.ZipFile(tmp_symlink_zip, "w") as tmp_zip:
    tmp_entry = zipfile.ZipInfo("sessions/link.pse")
    tmp_entry.create_system = 3
    tmp_entry.external_attr = (stat.S_IFLNK | 0o777) << 16
    tmp_zip.writestr(tmp_entry, "/etc/passwd")
  with pytest.raises(archive.ArchiveError):
    archive.import_project_zip(tmp_symlink_zip, tmp_library, [])

  tmp_empty_zip = tmp_path / "empty.zip"
  with zipfile.ZipFile(tmp_empty_zip, "w") as tmp_zip:
    tmp_zip.writestr("notes.txt", b"not a project")
  with pytest.raises(archive.ArchiveError):
    archive.import_project_zip(tmp_empty_zip, tmp_library, [])


def test_import_ignores_macos_metadata_wrapper_entries(tmp_path: pathlib.Path):
  """ZIP import ignores __MACOSX, AppleDouble, and .DS_Store noise safely.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_zip_path = tmp_path / "KinaseArchive.zip"
  with zipfile.ZipFile(tmp_zip_path, "w") as tmp_zip:
    tmp_zip.writestr("Kinase/project.json", '{"title": "Kinase"}')
    tmp_zip.writestr("Kinase/sessions/Overview.pse", b"pse-bytes")
    tmp_zip.writestr("Kinase/assets/1ubq.pdb", b"pdb-bytes")
    tmp_zip.writestr("__MACOSX/Kinase/._project.json", b"appledouble")
    tmp_zip.writestr("__MACOSX/Kinase/sessions/._Overview.pse", b"appledouble")
    tmp_zip.writestr(".DS_Store", b"finder")
    tmp_zip.writestr("Kinase/.DS_Store", b"finder")

  tmp_library = tmp_path / "library"
  tmp_library.mkdir()
  tmp_imported = archive.import_project_zip(tmp_zip_path, tmp_library, [])
  tmp_imported_dir = tmp_library / tmp_imported.folder
  assert tmp_imported.title == "Kinase"
  assert len(tmp_imported.chats) == 1
  assert tmp_imported.chats[0].file == "Overview.pse"
  assert (tmp_imported_dir / "assets" / "1ubq.pdb").is_file()
  assert not (tmp_imported_dir / "__MACOSX").exists()
  assert not (tmp_imported_dir / ".DS_Store").exists()
  assert not list(tmp_imported_dir.rglob("._*"))

  tmp_malicious = tmp_path / "malicious_macosx.zip"
  with zipfile.ZipFile(tmp_malicious, "w") as tmp_zip:
    tmp_zip.writestr("__MACOSX/../../escape.txt", b"bad")
  with pytest.raises(archive.ArchiveError):
    archive.import_project_zip(tmp_malicious, tmp_library, [])
  assert not (tmp_path / "escape.txt").exists()


def test_import_rejects_traversal_inside_project_manifest(
    tmp_path: pathlib.Path,
):
  """Unsafe chat file or id values in project.json are ignored cleanly.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_bad_payload = {
      "version": 1,
      "id": "proj-1",
      "title": "Unsafe",
      "chats": [
          {"id": "c1", "title": "DotDot", "file": "../escape.pse"},
          {"id": "c2", "title": "Absolute", "file": "/tmp/evil.pse"},
          {"id": "../bad_lock", "title": "BadId", "file": "Safe.pse"},
          {"id": "c3", "title": "Valid", "file": "Safe.pse"},
      ],
  }
  tmp_zip_path = tmp_path / "UnsafeManifest.zip"
  with zipfile.ZipFile(tmp_zip_path, "w") as tmp_zip:
    tmp_zip.writestr("project.json", json.dumps(tmp_bad_payload))
    tmp_zip.writestr("sessions/Safe.pse", b"safe-pse")

  tmp_library = tmp_path / "library"
  tmp_library.mkdir()
  tmp_imported = archive.import_project_zip(tmp_zip_path, tmp_library, [])
  assert [
      (tmp_chat.chat_id, tmp_chat.file) for tmp_chat in tmp_imported.chats
  ] == [("c3", "Safe.pse")]
