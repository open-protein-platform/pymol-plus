# SPDX-License-Identifier: BSD-3-Clause
"""Fixtures: a private discovery folder and children that find pymol3."""

import os
import sys

import pytest

from pymol3 import _bridge_discovery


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
  monkeypatch.delenv("PYMOL_MCP_MODE", raising=False)
