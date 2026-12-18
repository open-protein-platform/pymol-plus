# SPDX-License-Identifier: BSD-3-Clause
"""pymol-mcp: the MCP server through which Claude works in PyMOL.

Claude starts it over stdio (``pymol-mcp``, or ``python -m pymol3.mcp``).
Its tools run in the open PyMOL+ when live mode is on there, else in a
headless PyMOL it starts as its child and ends with the session (see
``pymol3._mcp_session``). Every result ends by naming the PyMOL that
answered.

How the pieces connect, from Claude to PyMOL:

- ``pymol3.mcp``: the MCP tools; each one is a bridge request.
- ``pymol3._mcp_session``: chooses the PyMOL, a live PyMOL+ found
  through ``pymol3._bridge_discovery`` or a headless child that
  ``pymol3._bridge_headless`` runs, and keeps it for the session.
- ``pymol3._mcp_client``: one connection to a bridge.
- ``pymol3._bridge_protocol``: the frames both sides send.
- ``pymol3.bridge``: the bridge inside PyMOL; it admits one client and
  runs each request through ``pymol3._bridge_exec`` (lock, output,
  timeout) and ``pymol3._bridge_tools`` (the operations).

To watch a session, run ``pymol-mcp --debug`` (or set
``PYMOL_MCP_DEBUG=1``): every module logs to standard error, which
Claude Code keeps in its MCP log. ``pymol-mcp --help`` lists the options.

The MCP SDK comes with the wheel's ``mcp`` extra and with the app; this
module imports it only in ``main``, so a missing extra gives a clear
message instead of a traceback.
"""

from __future__ import annotations

import argparse
import importlib
import json
import math
import os
import sys
from collections.abc import Callable
from collections.abc import Mapping
from collections.abc import Sequence
from typing import Literal

from pymol3 import _bridge_exec
from pymol3 import _bridge_protocol
from pymol3 import _mcp_install
from pymol3 import _mcp_log
from pymol3 import _mcp_session

SERVER_NAME = _mcp_install.SERVER_NAME
"""The server's name, as Claude's MCP configuration lists it."""

DEFAULT_TIMEOUT = _bridge_protocol.DEFAULT_TIMEOUT
"""Seconds a tool call may run unless it names another timeout."""

INSTRUCTIONS = (
    "Tools for PyMOL, the molecular viewer. They run in the user's open"
    " PyMOL+ when its live mode is on (the user sees each command), else in"
    " a headless PyMOL of this session; every result ends by naming which"
    " PyMOL answered. Use render_image to see the current view. Give"
    " absolute file paths. connect and list_instances choose the PyMOL"
    " explicitly."
)
"""What the server tells Claude about itself."""

MISSING_SDK_MESSAGE = (
    "pymol-mcp needs the MCP SDK, which comes with the 'mcp' extra:\n"
    '  pip install "pymol-open-source-whl[mcp]"\n'
)
"""What ``main`` prints when the SDK is not installed."""

_session_holder: list[_mcp_session.Session] = []
"""The server's one session, made on first use."""


def _session() -> _mcp_session.Session:
  """Gives the server's session, making it on first use.

  Returns:
    The session.
  """
  if not _session_holder:
    _session_holder.append(_mcp_session.Session())
  return _session_holder[0]


def _tool_error(message: str) -> Exception:
  """Makes the SDK's error for a failed tool call, which Claude reads.

  Args:
    message: The explanation.

  Returns:
    The exception to raise.
  """
  tmp_exceptions = importlib.import_module("mcp.server.mcpserver.exceptions")
  return tmp_exceptions.ToolError(message)


def _call(
    tool: str, args: Mapping[str, object], timeout: float
) -> tuple[_bridge_exec.Outcome, str]:
  """Runs a bridge tool; a failure becomes a tool error.

  Args:
    tool: The bridge tool's name.
    args: Its arguments.
    timeout: Seconds it may run.

  Returns:
    The outcome, ok, and the name of the PyMOL that answered.

  Raises:
    ToolError: The call failed, timed out, or no PyMOL can be used.
  """
  if not math.isfinite(timeout) or timeout <= 0:
    raise _tool_error("timeout must be a positive finite number.")
  try:
    tmp_outcome, tmp_label = _session().call(tool, args, timeout)
  except _mcp_session.BridgeUnavailable as exception:
    raise _tool_error(str(exception)) from exception
  if not tmp_outcome.ok:
    tmp_parts = [tmp_outcome.error or "the call failed"]
    if tmp_outcome.output:
      tmp_parts.append(tmp_outcome.output.rstrip())
    tmp_parts.append(f"[answered by: {tmp_label}]")
    raise _tool_error("\n".join(tmp_parts))
  return tmp_outcome, tmp_label


def _text(outcome: _bridge_exec.Outcome, label: str) -> str:
  """Writes an outcome as the text Claude reads.

  Args:
    outcome: The successful outcome.
    label: The name of the PyMOL that answered.

  Returns:
    The output, then the value as JSON when there is one, then the name.
  """
  tmp_parts = []
  if outcome.output:
    tmp_parts.append(outcome.output.rstrip())
  if outcome.value is not None:
    tmp_parts.append(
        outcome.value
        if isinstance(outcome.value, str)
        else json.dumps(outcome.value, indent=1)
    )
  tmp_parts.append(f"[answered by: {label}]")
  return "\n".join(tmp_parts)


def run_pymol(lines: str, timeout: float = DEFAULT_TIMEOUT) -> str:
  """Runs PyMOL command-language lines, as if typed at PyMOL's prompt.

  Anything PyMOL's command line accepts runs, including python ... python
  end blocks and shell commands. Returns everything PyMOL printed.

  Args:
    lines: One or more command lines, such as "fetch 1ubq" or
      "color red, chain A".
    timeout: Seconds the commands may run before they are stopped.

  Returns:
    PyMOL's output and the name of the PyMOL that answered.
  """
  return _text(*_call("run_pymol", {"lines": lines}, timeout))


def run_python(code: str, timeout: float = DEFAULT_TIMEOUT) -> str:
  """Runs Python inside PyMOL, where ``cmd`` is PyMOL's API.

  Names defined stay for later calls. Returns the printed output and the
  repr of the last expression's value.

  Args:
    code: Python source; its last line may be an expression to return.
    timeout: Seconds the code may run before it is stopped.

  Returns:
    The output, the value and the name of the PyMOL that answered.
  """
  return _text(*_call("run_python", {"code": code}, timeout))


def load(
    path: str,
    name: str = "",
    state: int = 0,
    format: str = "",
    timeout: float = DEFAULT_TIMEOUT,
) -> str:
  """Loads a structure, map, trajectory or session file.

  Args:
    path: The file's absolute path.
    name: The object's name; empty for the file's name.
    state: The state to load into; 0 appends a new state.
    format: The file format when the ending does not tell it.
    timeout: Seconds loading may take.

  Returns:
    The objects afterwards and the name of the PyMOL that answered.
  """
  return _text(
      *_call(
          "load",
          {"path": path, "name": name, "state": state, "format": format},
          timeout,
      )
  )


def fetch(
    code: str,
    name: str = "",
    file_type: str = "cif",
    timeout: float = DEFAULT_TIMEOUT,
) -> str:
  """Fetches a structure from the PDB by its code.

  Args:
    code: The PDB code, such as "1ubq".
    name: The object's name; empty for the code.
    file_type: The file type, such as "cif" or "pdb".
    timeout: Seconds the download may take.

  Returns:
    The objects afterwards and the name of the PyMOL that answered.
  """
  return _text(
      *_call(
          "fetch", {"code": code, "name": name, "type": file_type}, timeout
      )
  )


def list_objects(timeout: float = DEFAULT_TIMEOUT) -> str:
  """Lists objects, selections, groups and each object's state count.

  Args:
    timeout: Seconds the call may take.

  Returns:
    The lists as JSON and the name of the PyMOL that answered.
  """
  return _text(*_call("list_objects", {}, timeout))


def get_view(timeout: float = DEFAULT_TIMEOUT) -> str:
  """Reads the camera view as PyMOL's 18 numbers.

  Args:
    timeout: Seconds the call may take.

  Returns:
    The view as JSON and the name of the PyMOL that answered.
  """
  return _text(*_call("get_view", {}, timeout))


def set_view(view: list[float], timeout: float = DEFAULT_TIMEOUT) -> str:
  """Sets the camera view from 18 numbers, as get_view gives them.

  Args:
    view: The 18 numbers.
    timeout: Seconds the call may take.

  Returns:
    The name of the PyMOL that answered.
  """
  return _text(*_call("set_view", {"view": view}, timeout))


def measure(
    kind: Literal["distance", "angle", "dihedral", "contacts"],
    selections: list[str],
    cutoff: float = 4.0,
    timeout: float = DEFAULT_TIMEOUT,
) -> str:
  """Measures a distance, angle or dihedral, or lists contacts.

  Distance, angle and dihedral take 2, 3 and 4 selections of one atom
  each. Contacts take 2 selections and list the atom pairs within the
  cutoff, closest first.

  Args:
    kind: What to measure.
    selections: PyMOL selections, such as "/1ubq//A/48/CA".
    cutoff: The contact distance in Ångström.
    timeout: Seconds the call may take.

  Returns:
    The measure in Ångström or degrees, or the contacts as JSON, and the
    name of the PyMOL that answered.
  """
  return _text(
      *_call(
          "measure",
          {"kind": kind, "selections": selections, "cutoff": cutoff},
          timeout,
      )
  )


def align(
    mobile: str,
    target: str,
    method: Literal["align", "super", "cealign"] = "align",
    timeout: float = DEFAULT_TIMEOUT,
) -> str:
  """Superposes one selection onto another and reports the RMSD.

  Args:
    mobile: The selection that moves.
    target: The selection it moves onto.
    method: align (sequence-based), super (structure-based) or cealign.
    timeout: Seconds the call may take.

  Returns:
    The RMSD and the number of aligned atoms, and the name of the PyMOL
    that answered.
  """
  return _text(
      *_call(
          "align",
          {"mobile": mobile, "target": target, "method": method},
          timeout,
      )
  )


def render_image(
    width: int = 0,
    height: int = 0,
    ray: bool = True,
    timeout: float = DEFAULT_TIMEOUT,
) -> list:
  """Renders the current view as a PNG image, to see what was done.

  The long side is at most 1600 pixels; a missing side follows the
  window's aspect ratio.

  Args:
    width: The width in pixels; 0 for the window's.
    height: The height in pixels; 0 for the window's.
    ray: Whether to ray-trace, which looks better and takes longer.
    timeout: Seconds rendering may take.

  Returns:
    The image and the name of the PyMOL that answered.
  """
  tmp_outcome, tmp_label = _call(
      "render_image",
      {"width": width, "height": height, "ray": ray},
      timeout,
  )
  if not tmp_outcome.image_png:
    raise _tool_error("PyMOL did not return an image.")
  tmp_types = importlib.import_module("mcp.server.mcpserver.utilities.types")
  return [
      tmp_types.Image(data=tmp_outcome.image_png, format="png"),
      f"[answered by: {tmp_label}]",
  ]


def save(
    path: str,
    kind: Literal["", "session", "structure", "image"] = "",
    selection: str = "all",
    timeout: float = DEFAULT_TIMEOUT,
) -> str:
  """Saves a session, a structure or an image to a file.

  Args:
    path: The file's absolute path; its ending picks the kind when kind
      is empty (.pse a session, .png an image, else a structure).
    kind: What to save.
    selection: The atoms of a structure.
    timeout: Seconds saving may take.

  Returns:
    The saved path and the name of the PyMOL that answered.
  """
  return _text(
      *_call(
          "save",
          {"path": path, "kind": kind, "selection": selection},
          timeout,
      )
  )


def connect(
    mode: Literal["auto", "live", "headless"] = "auto",
    instance: int | None = None,
) -> str:
  """Chooses the PyMOL to work in for the rest of the session.

  Args:
    mode: live for the user's open PyMOL+ (live mode must be on there),
      headless for a fresh windowless PyMOL, auto for live if found.
    instance: The process id of one live PyMOL+, from list_instances;
      empty for the newest.

  Returns:
    Which PyMOL the session now uses.

  Raises:
    ToolError: The PyMOL asked for cannot be used.
  """
  try:
    return _session().connect(mode, instance)
  except _mcp_session.BridgeUnavailable as exception:
    raise _tool_error(str(exception)) from exception


def list_instances() -> str:
  """Lists the open PyMOL+ apps whose live mode is on, newest first.

  Returns:
    Each one's process id, start time, mode and PyMOL version, as JSON.
  """
  return json.dumps(_session().instances(), indent=1)


TOOLS: Sequence[Callable[..., object]] = (
    run_pymol,
    run_python,
    load,
    fetch,
    list_objects,
    get_view,
    set_view,
    measure,
    align,
    render_image,
    save,
    connect,
    list_instances,
)
"""Every tool the server offers."""


def build_server() -> object:
  """Makes the MCP server with every tool.

  Returns:
    The SDK's ``MCPServer``.

  Raises:
    ImportError: The MCP SDK is not installed.
  """
  tmp_sdk = importlib.import_module("mcp.server.mcpserver")
  tmp_server = tmp_sdk.MCPServer(SERVER_NAME, instructions=INSTRUCTIONS)
  for tmp_tool in TOOLS:
    tmp_server.add_tool(tmp_tool, structured_output=False)
  return tmp_server


def _parse_arguments(argv: Sequence[str]) -> argparse.Namespace:
  """Reads the command line's options.

  Args:
    argv: The arguments after the program's name.

  Returns:
    The options.
  """
  tmp_parser = argparse.ArgumentParser(
      prog="pymol-mcp",
      description=(
          "Claude's MCP server for PyMOL, over stdio. Claude starts it;"
          " run by hand it waits for MCP messages on standard input."
      ),
  )
  tmp_parser.add_argument(
      "--mode",
      choices=("auto", "live", "headless"),
      help=(
          "which PyMOL to work in: auto (a live PyMOL+ if one is found,"
          " else headless), live or headless; the same as"
          f" {_mcp_session.MODE_VARIABLE}"
      ),
  )
  tmp_parser.add_argument(
      "--debug",
      action="store_true",
      help=(
          "log every step to standard error; the same as"
          f" {_mcp_log.DEBUG_VARIABLE}=1"
      ),
  )
  return tmp_parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
  """Serves MCP over stdio until Claude ends the session.

  Args:
    argv: The arguments after the program's name; the command line's
      when None.

  Returns:
    The exit code: 0, or 1 without the MCP SDK.
  """
  tmp_options = _parse_arguments(sys.argv[1:] if argv is None else argv)
  if tmp_options.mode:
    # The headless child and later sessions read the same variable.
    os.environ[_mcp_session.MODE_VARIABLE] = tmp_options.mode
  if tmp_options.debug or _mcp_log.debug_requested():
    # The headless child turns on its own log from the same variable.
    os.environ[_mcp_log.DEBUG_VARIABLE] = "1"
    _mcp_log.start_debug_log("pymol-mcp")
  try:
    tmp_server = build_server()
  except ImportError:
    sys.stderr.write(MISSING_SDK_MESSAGE)
    return 1
  try:
    tmp_server.run()
  finally:
    if _session_holder:
      _session_holder[0].close()
  return 0


if __name__ == "__main__":
  sys.exit(main())
