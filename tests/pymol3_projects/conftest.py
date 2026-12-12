# SPDX-License-Identifier: BSD-3-Clause
"""Fixtures for testing the PyMOL+ project library against a real PyMOL."""

from __future__ import annotations

import os

import pytest

from pymol2 import PyMOL


@pytest.fixture
def pymol_cmd():
  """Provides an isolated headless ``pymol2.PyMOL`` command instance.

  Yields:
    Active ``Cmd`` instance backed by a real PyMOL C++ engine.
  """
  os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
  with PyMOL() as tmp_session:
    yield tmp_session.cmd
