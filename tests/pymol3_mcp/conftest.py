# SPDX-License-Identifier: BSD-3-Clause
"""Fixtures: a private discovery folder and children that find pymol3.

On Windows the MCP SDK imports ``pywintypes``, which pywin32 keeps in
folders that only its ``pywin32.pth`` names. Bazel's Python puts each
wheel's site-packages on ``sys.path`` without reading ``.pth`` files, so
this module reads pywin32's before any test imports the SDK; the children
inherit the folders through ``PYTHONPATH``.
"""

import os
import site
import sys

import pytest

from pymol3 import _bridge_discovery
from pymol3 import _mcp_session


def _add_pywin32_folders() -> None:
  """Adds pywin32's folders to ``sys.path`` as its ``.pth`` file would."""
  if sys.platform != "win32":
    return
  for tmp_entry in list(sys.path):
    if os.path.isfile(os.path.join(tmp_entry, "pywin32.pth")):
      site.addsitedir(tmp_entry)


_add_pywin32_folders()


@pytest.fixture(autouse=True)
def private_environment(monkeypatch, tmp_path):
  """Keeps discovery files private to the test; children find pymol3.

  Args:
    monkeypatch: Sets the environment.
    tmp_path: The test's temporary folder.
  """
  monkeypatch.setenv(
      _bridge_discovery.ENVIRONMENT_VARIABLE, str(tmp_path / "discovery")
  )
  monkeypatch.setenv("PYTHONPATH", os.pathsep.join(sys.path))
  monkeypatch.delenv(_mcp_session.MODE_VARIABLE, raising=False)
