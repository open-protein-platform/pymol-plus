# SPDX-License-Identifier: BSD-3-Clause
"""Tests for ``pymol3.mcp.main`` without the MCP SDK."""

import sys

import pytest

from pymol3 import mcp


def test_main_explains_missing_extra(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
  """Without the SDK, main names the extra to install and exits with 1.

  Args:
    monkeypatch: Hides the SDK.
    capsys: Captures what main prints.
  """
  monkeypatch.setitem(sys.modules, "mcp.server.mcpserver", None)

  tmp_code = mcp.main()

  assert tmp_code == 1
  assert 'pip install "pymol-open-source-whl[mcp]"' in capsys.readouterr().err
