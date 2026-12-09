# SPDX-License-Identifier: BSD-3-Clause
"""The debug log of pymol-mcp and of the headless PyMOL it starts.

``pymol-mcp --debug``, or ``PYMOL_MCP_DEBUG=1`` in its environment, sends
every pymol3 module's log to standard error; the headless child inherits
the variable and its standard error, so its bridge logs there too.
"""

from __future__ import annotations

import logging
import os
import sys

DEBUG_VARIABLE = "PYMOL_MCP_DEBUG"
"""The environment variable that turns on the debug log."""


def debug_requested() -> bool:
  """Tells whether the environment asks for the debug log.

  Returns:
    Whether ``PYMOL_MCP_DEBUG`` is set to anything but empty or 0.
  """
  return os.environ.get(DEBUG_VARIABLE, "") not in ("", "0")


def start_debug_log(program: str) -> None:
  """Sends the debug log of every pymol3 module to standard error.

  Args:
    program: The name each line starts with.
  """
  tmp_handler = logging.StreamHandler(sys.stderr)
  tmp_handler.setFormatter(
      logging.Formatter(f"{program} %(levelname)s %(name)s: %(message)s")
  )
  logging.getLogger("pymol3").addHandler(tmp_handler)
  logging.getLogger("pymol3").setLevel(logging.DEBUG)
