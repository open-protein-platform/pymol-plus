# SPDX-License-Identifier: BSD-3-Clause
"""Tests for asset classification, deduplicating copies, and fetchscript."""

import pathlib

import pytest

from pymol.plugins import repository
from pymol3._projects import assets


@pytest.mark.parametrize(
    ("path_text", "expected"),
    [
        ("https://files.rcsb.org/download/4HHB.cif", "url"),
        ("http://example.com/structure.pdb", "url"),
        ("/tmp/4HHB.cif", "asset"),
        ("/tmp/protein.pdb.gz", "asset"),
        ("/tmp/ligand.sdf", "asset"),
        ("/tmp/density.ccp4", "asset"),
        ("/tmp/seq.fasta", "asset"),
        ("/tmp/aln.aln", "asset"),
        ("/tmp/traj.xtc", "asset"),
        ("/tmp/work.pse", "session"),
        ("/tmp/work.pze", "session"),
        ("/tmp/show.psw", "session"),
        ("/tmp/setup.pml", "script"),
        ("/tmp/analyze.py", "script"),
        ("/tmp/analyze.pym", "script"),
    ],
)
def test_classify_import_path(path_text: str, expected: str):
  """Imports classify into url, session, script, or asset cleanly.

  Args:
    path_text: Input file path or URL string.
    expected: Expected classification label.
  """
  assert assets.classify_import_path(path_text) == expected


def test_copy_asset_deduplicates_and_renames_on_conflict(
    tmp_path: pathlib.Path,
):
  """Identical files reuse existing asset; differing content gets numbered.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_assets_dir = tmp_path / "assets"
  tmp_assets_dir.mkdir()
  tmp_source_one = tmp_path / "src1" / "4HHB.cif"
  tmp_source_one.parent.mkdir()
  tmp_source_one.write_text("data_4HHB_v1", encoding="utf-8")

  tmp_copied_one = assets.copy_asset_into_project(
      tmp_source_one, tmp_assets_dir
  )
  assert tmp_copied_one == tmp_assets_dir / "4HHB.cif"
  assert tmp_copied_one.read_text(encoding="utf-8") == "data_4HHB_v1"

  assert (
      assets.copy_asset_into_project(tmp_copied_one, tmp_assets_dir)
      == tmp_copied_one
  )

  tmp_duplicate = tmp_path / "src2" / "4HHB.cif"
  tmp_duplicate.parent.mkdir()
  tmp_duplicate.write_text("data_4HHB_v1", encoding="utf-8")
  assert (
      assets.copy_asset_into_project(tmp_duplicate, tmp_assets_dir)
      == tmp_copied_one
  )

  tmp_different = tmp_path / "src3" / "4HHB.cif"
  tmp_different.parent.mkdir()
  tmp_different.write_text("data_4HHB_v2_edited", encoding="utf-8")
  tmp_copied_two = assets.copy_asset_into_project(
      tmp_different, tmp_assets_dir
  )
  assert tmp_copied_two == tmp_assets_dir / "4HHB (2).cif"
  assert tmp_copied_two.read_text(encoding="utf-8") == "data_4HHB_v2_edited"


def test_copy_directory_asset_preserves_dtr_suffix_on_collision(
    tmp_path: pathlib.Path,
):
  """Directory assets keep their .dtr extension before collision suffixes.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_assets_dir = tmp_path / "assets"
  tmp_assets_dir.mkdir()
  tmp_src_one = tmp_path / "src1" / "sim.dtr"
  tmp_src_one.mkdir(parents=True)
  (tmp_src_one / "metadata").write_text("run1", encoding="utf-8")
  tmp_src_two = tmp_path / "src2" / "sim.dtr"
  tmp_src_two.mkdir(parents=True)
  (tmp_src_two / "metadata").write_text("run2", encoding="utf-8")

  tmp_first = assets.copy_asset_into_project(tmp_src_one, tmp_assets_dir)
  tmp_second = assets.copy_asset_into_project(tmp_src_two, tmp_assets_dir)
  assert tmp_first == tmp_assets_dir / "sim.dtr"
  assert tmp_second == tmp_assets_dir / "sim (2).dtr"
  assert (tmp_second / "metadata").read_text(encoding="utf-8") == "run2"


def test_is_large_file_checks_threshold(tmp_path: pathlib.Path):
  """Files exceeding threshold report True alongside their byte size.

  Args:
    tmp_path: Pytest temporary directory.
  """
  tmp_small = tmp_path / "small.xtc"
  tmp_small.write_bytes(b"12345")
  tmp_is_large, tmp_size = assets.is_large_file(tmp_small, threshold=10)
  assert not tmp_is_large
  assert tmp_size == 5

  tmp_large = tmp_path / "big.xtc"
  tmp_large.write_bytes(b"0123456789ABCDEF")
  tmp_is_large, tmp_size = assets.is_large_file(tmp_large, threshold=10)
  assert tmp_is_large
  assert tmp_size == 16
  assert assets.LARGE_FILE_THRESHOLD_BYTES == 200 * 1024 * 1024


def test_fetchscript_hook_redirects_default_dest_only(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
):
  """fetchscript wrapper routes dest=None to plugin_downloads, preserving dest.

  Args:
    tmp_path: Pytest temporary directory.
    monkeypatch: Pytest monkeypatch helper.
  """
  tmp_calls: list[tuple[str, str | None, int, int]] = []

  def _fake_fetchscript(
      title: str,
      dest: str | None = None,
      run: int = 1,
      quiet: int = 1,
  ):
    """Records arguments passed to the underlying fetchscript function.

    Args:
      title: Wiki page title or script URL.
      dest: Destination folder or None.
      run: Whether to execute the script.
      quiet: Quiet flag.

    Returns:
      Fake downloaded script path.
    """
    tmp_calls.append((title, dest, run, quiet))
    return f"{dest}/{title}.py"

  monkeypatch.setattr(repository, "fetchscript", _fake_fetchscript)
  tmp_downloads = tmp_path / "plugin_downloads"
  try:
    assets.install_fetchscript_hook(lambda: tmp_downloads)
    assets.install_fetchscript_hook(lambda: tmp_downloads)
    repository.fetchscript("demo_script")
    repository.fetchscript("other_script", dest=str(tmp_path / "explicit"))
  finally:
    assets.uninstall_fetchscript_hook()

  assert tmp_downloads.is_dir()
  assert tmp_calls[0] == ("demo_script", str(tmp_downloads), 1, 1)
  assert tmp_calls[1] == ("other_script", str(tmp_path / "explicit"), 1, 1)
  assert repository.fetchscript is _fake_fetchscript
