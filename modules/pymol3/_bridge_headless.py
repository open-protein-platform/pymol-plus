# SPDX-License-Identifier: BSD-3-Clause
"""The headless PyMOL that Claude's MCP server starts as its child.

Run as ``python -m pymol3._bridge_headless``. The child starts PyMOL in
library mode, without a window, opens a bridge, and writes the bridge's
instance information as one line of JSON to its standard output, the only
place its parent reads it from: the child writes no discovery file and
asks no question, since only its parent can reach it. It then waits on its
standard input and ends when that closes, which happens when the parent
ends for any reason, so the child is never left running.
"""

from __future__ import annotations

import ctypes
import importlib
import json
import os
import sys
from collections.abc import Sequence

from pymol3 import bridge

MODULE = "pymol3._bridge_headless"
"""This module's name, as the child is started with ``-m``."""


def command() -> list[str]:
  """Gives the command line that starts a headless child.

  The child runs on this Python and is isolated (``-I``) when this
  process is, as the app's launcher makes it. It writes bytecode where
  this process does: the app's launchers move it out of the app, which
  users may not write (Linux) and whose signature it would break (macOS).

  Returns:
    The command line.
  """
  tmp_command = [sys.executable]
  if sys.flags.isolated:
    tmp_command.append("-I")
  if sys.pycache_prefix:
    tmp_command += ["-X", f"pycache_prefix={sys.pycache_prefix}"]
  return tmp_command + ["-m", MODULE]


def _load_bundled_openmp() -> None:
  """Loads the app's own libgomp first on Linux, if the app ships one.

  PyMOL's extension links libgomp, which a minimal Linux lacks; the app
  ships it in its runtime, as its own start module loads it.
  """
  tmp_library = os.path.join(sys.prefix, "lib", "libgomp.so.1")
  if sys.platform.startswith("linux") and os.path.isfile(tmp_library):
    ctypes.CDLL(tmp_library, mode=ctypes.RTLD_GLOBAL)


def main(argv: Sequence[str] | None = None) -> int:
  """Runs the child until its standard input closes.

  Args:
    argv: Unused; the child takes no arguments.

  Returns:
    The exit code, 0.
  """
  del argv
  _load_bundled_openmp()
  # Importing PyMOL starts it in library mode, without a window; it must
  # come after the OpenMP load.
  tmp_cmd = importlib.import_module("pymol.cmd")
  # Library mode finishes starting, its command parser included, at the
  # first call that takes the API lock.
  tmp_cmd.get_names("all")
  tmp_server = bridge.BridgeServer(
      tmp_cmd, mode="headless", confirm=None, feedback="fd"
  )
  tmp_instance = tmp_server.start()
  sys.stdout.write(json.dumps(tmp_instance) + "\n")
  sys.stdout.flush()
  # From now on PyMOL's output goes to the requests' captures only; the
  # parent reads nothing more from this stream.
  tmp_null = os.open(os.devnull, os.O_WRONLY)
  os.dup2(tmp_null, 1)
  os.close(tmp_null)
  try:
    while sys.stdin.buffer.read(65536):
      pass
  finally:
    tmp_server.stop()
  return 0


if __name__ == "__main__":
  sys.exit(main())
