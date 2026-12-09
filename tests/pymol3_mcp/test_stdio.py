# SPDX-License-Identifier: BSD-3-Clause
"""End-to-end tests: an MCP client drives ``python -m pymol3.mcp``."""

import asyncio
import os
import sys

from mcp.client import client as mcp_client
from mcp.client import stdio
from pymol3 import _bridge_discovery
from pymol3 import _mcp_session

_EXPECTED_TOOLS = {
    "run_pymol",
    "run_python",
    "load",
    "fetch",
    "list_objects",
    "get_view",
    "set_view",
    "measure",
    "align",
    "render_image",
    "save",
    "connect",
    "list_instances",
}
"""Every tool pymol-mcp offers."""


def _server() -> stdio.StdioServerParameters:
  """Describes the server as Claude starts it, in headless mode.

  Returns:
    The parameters.
  """
  return stdio.StdioServerParameters(
      command=sys.executable,
      args=["-m", "pymol3.mcp"],
      env={
          "PYTHONPATH": os.environ["PYTHONPATH"],
          _bridge_discovery.ENVIRONMENT_VARIABLE: os.environ[
              _bridge_discovery.ENVIRONMENT_VARIABLE
          ],
          _mcp_session.MODE_VARIABLE: "headless",
      },
  )


def _texts(result) -> str:
  """Joins a tool result's text blocks.

  Args:
    result: The tool call's result.

  Returns:
    The text.
  """
  return "\n".join(
      tmp_block.text
      for tmp_block in result.content
      if getattr(tmp_block, "type", "") == "text"
  )


def _run(scenario) -> object:
  """Runs a scenario against a fresh server.

  Args:
    scenario: An async function of the connected client.

  Returns:
    What the scenario returns.
  """

  async def tmp_main():
    """Connects, runs the scenario and disconnects.

    Returns:
      What the scenario returns.
    """
    async with mcp_client.Client(_server()) as tmp_client:
      return await scenario(tmp_client)

  return asyncio.run(tmp_main())


def test_stdio_lists_every_tool():
  """The server offers exactly the planned tools."""

  async def tmp_scenario(client):
    """Lists the tools.

    Args:
      client: The connected client.

    Returns:
      The tool names.
    """
    tmp_listed = await client.list_tools()
    return {tmp_tool.name for tmp_tool in tmp_listed.tools}

  assert _run(tmp_scenario) == _EXPECTED_TOOLS


def test_stdio_tools_headless():
  """Commands, listing, measuring and rendering work end to end."""

  async def tmp_scenario(client):
    """Runs a short analysis.

    Args:
      client: The connected client.

    Returns:
      The results of each call.
    """
    tmp_ran = await client.call_tool("run_pymol", {"lines": "fragment ala"})
    tmp_listed = await client.call_tool("list_objects", {})
    tmp_measured = await client.call_tool(
        "measure",
        {"kind": "distance", "selections": ["name CA", "name CB"]},
    )
    tmp_image = await client.call_tool(
        "render_image", {"width": 120, "height": 90}
    )
    return tmp_ran, tmp_listed, tmp_measured, tmp_image

  tmp_ran, tmp_listed, tmp_measured, tmp_image = _run(tmp_scenario)
  assert not tmp_ran.is_error, _texts(tmp_ran)
  assert "PyMOL>fragment ala" in _texts(tmp_ran)
  assert '"ala"' in _texts(tmp_listed)
  assert "1.5" in _texts(tmp_measured)
  tmp_images = [
      tmp_block for tmp_block in tmp_image.content if tmp_block.type == "image"
  ]
  assert len(tmp_images) == 1
  assert tmp_images[0].mime_type == "image/png"


def test_stdio_tool_error_is_reported():
  """A failing call is a tool error with PyMOL's message."""

  async def tmp_scenario(client):
    """Measures with a wrong number of selections.

    Args:
      client: The connected client.

    Returns:
      The result.
    """
    return await client.call_tool(
        "measure", {"kind": "angle", "selections": ["name CA"]}
    )

  tmp_result = _run(tmp_scenario)
  assert tmp_result.is_error
  assert "angle needs 3 selections" in _texts(tmp_result)


def test_stdio_result_names_pymol():
  """Every result says which PyMOL answered."""

  async def tmp_scenario(client):
    """Runs Python.

    Args:
      client: The connected client.

    Returns:
      The result.
    """
    return await client.call_tool("run_python", {"code": "6 * 7"})

  tmp_text = _texts(_run(tmp_scenario))
  assert "42" in tmp_text
  assert tmp_text.endswith("[answered by: headless PyMOL]")
