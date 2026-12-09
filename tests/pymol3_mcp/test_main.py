# SPDX-License-Identifier: BSD-3-Clause
"""Tests for ``pymol3.mcp.main``: its options and a missing MCP SDK."""

import logging
import os
import sys

import pytest

from pymol3 import _mcp_log
from pymol3 import _mcp_session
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

  tmp_code = mcp.main([])

  assert tmp_code == 1
  assert 'pip install "pymol-open-source-whl[mcp]"' in capsys.readouterr().err


def test_help_explains_options_without_serving(
    capsys: pytest.CaptureFixture[str],
) -> None:
  """--help describes the options and exits instead of waiting on stdin.

  Args:
    capsys: Captures the help.
  """
  with pytest.raises(SystemExit) as tmp_exit:
    mcp.main(["--help"])

  assert tmp_exit.value.code == 0
  tmp_help = capsys.readouterr().out
  assert "--mode" in tmp_help
  assert "--debug" in tmp_help


def test_mode_option_sets_the_session_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
  """--mode fixes the mode as PYMOL_MCP_MODE does.

  Args:
    monkeypatch: Hides the SDK, so main stops after the options.
  """
  monkeypatch.delenv(_mcp_session.MODE_VARIABLE, raising=False)
  monkeypatch.setitem(sys.modules, "mcp.server.mcpserver", None)

  mcp.main(["--mode", "headless"])

  assert os.environ[_mcp_session.MODE_VARIABLE] == "headless"


def test_debug_option_logs_to_stderr(monkeypatch: pytest.MonkeyPatch) -> None:
  """--debug turns on pymol-mcp's debug log.

  Args:
    monkeypatch: Hides the SDK and keeps the logging setup to this test.
  """
  monkeypatch.setitem(sys.modules, "mcp.server.mcpserver", None)
  monkeypatch.delenv(_mcp_log.DEBUG_VARIABLE, raising=False)
  monkeypatch.setattr(logging.getLogger("pymol3"), "handlers", [])
  monkeypatch.setattr(logging.getLogger("pymol3"), "level", logging.NOTSET)

  mcp.main(["--debug"])

  assert logging.getLogger("pymol3").isEnabledFor(logging.DEBUG)
  assert logging.getLogger("pymol3").handlers
