# SPDX-License-Identifier: BSD-3-Clause
"""Fixtures for testing the PyMOL+ project library against a real PyMOL."""

from __future__ import annotations

import os

import pytest

import pymol.cmd


@pytest.fixture
def pymol_cmd():
  """Provides PyMOL's singleton ``cmd`` module cleanly reinitialized per test.

  Yields:
    Active ``pymol.cmd`` module.
  """
  os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
  if pymol.cmd.get_wizard() is not None:
    pymol.cmd.set_wizard()
  pymol.cmd.reinitialize()
  yield pymol.cmd
  if pymol.cmd.get_wizard() is not None:
    pymol.cmd.set_wizard()
  pymol.cmd.reinitialize()
