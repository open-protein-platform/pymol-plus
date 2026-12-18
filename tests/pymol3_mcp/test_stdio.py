# SPDX-License-Identifier: BSD-3-Clause
"""End-to-end tests: an MCP client drives ``python -m pymol3.mcp``."""

from __future__ import annotations

import asyncio
import importlib
import os
import pathlib
import sys

import pytest

from pymol3 import _bridge_discovery
from pymol3 import _mcp_session

if os.environ.get("PYMOL3_TESTS_REQUIRE_MCP") != "1":
  pytest.importorskip("mcp", exc_type=ImportError)

mcp_client = importlib.import_module("mcp.client.client")
"""MCP client module loaded once mcp availability is confirmed."""

stdio = importlib.import_module("mcp.client.stdio")
"""MCP stdio transport module loaded once mcp availability is confirmed."""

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


def _server(discovery: pathlib.Path) -> stdio.StdioServerParameters:
  """Describes the server as Claude starts it, in headless mode.

  Args:
    discovery: The private folder for discovery files.

  Returns:
    The parameters.
  """
  return stdio.StdioServerParameters(
      command=sys.executable,
      args=["-m", "pymol3.mcp"],
      env={
          "PYTHONPATH": os.pathsep.join(sys.path),
          _bridge_discovery.ENVIRONMENT_VARIABLE: str(discovery),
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


def _run(scenario, discovery: pathlib.Path) -> object:
  """Runs a scenario against a fresh server.

  Args:
    scenario: An async function of the connected client.
    discovery: The private folder for discovery files.

  Returns:
    What the scenario returns.
  """

  async def tmp_main():
    """Connects, runs the scenario and disconnects.

    Returns:
      What the scenario returns.
    """
    async with mcp_client.Client(_server(discovery)) as tmp_client:
      return await scenario(tmp_client)

  return asyncio.run(tmp_main())


@pytest.fixture(scope="module")
def results(tmp_path_factory) -> dict:
  """Runs one stdio session with every call the tests below look at.

  One server and one headless PyMOL serve all of them; starting each
  takes a second or two.

  Args:
    tmp_path_factory: Makes the private discovery folder.

  Returns:
    Each call's result by name, and the listed tool names.
  """

  async def tmp_scenario(client):
    """Lists the tools, then runs a short analysis and a failing call.

    Args:
      client: The connected client.

    Returns:
      The results by name.
    """
    tmp_listed = await client.list_tools()
    return {
        "tools": {tmp_tool.name for tmp_tool in tmp_listed.tools},
        "ran": await client.call_tool("run_pymol", {"lines": "fragment ala"}),
        "listed": await client.call_tool("list_objects", {}),
        "measured": await client.call_tool(
            "measure",
            {"kind": "distance", "selections": ["name CA", "name CB"]},
        ),
        "image": await client.call_tool(
            "render_image", {"width": 120, "height": 90}
        ),
        "failed": await client.call_tool(
            "measure", {"kind": "angle", "selections": ["name CA"]}
        ),
        "python": await client.call_tool("run_python", {"code": "6 * 7"}),
    }

  return _run(tmp_scenario, tmp_path_factory.mktemp("discovery"))


def test_stdio_lists_every_tool(results):
  """The server offers exactly the planned tools.

  Args:
    results: The session's results.
  """
  assert results["tools"] == _EXPECTED_TOOLS


def test_stdio_tools_headless(results):
  """Commands, listing, measuring and rendering work end to end.

  Args:
    results: The session's results.
  """
  assert not results["ran"].is_error, _texts(results["ran"])
  assert "PyMOL>fragment ala" in _texts(results["ran"])
  assert '"ala"' in _texts(results["listed"])
  assert "1.5" in _texts(results["measured"])
  tmp_images = [
      tmp_block
      for tmp_block in results["image"].content
      if tmp_block.type == "image"
  ]
  assert len(tmp_images) == 1
  assert tmp_images[0].mime_type == "image/png"


def test_stdio_tool_error_is_reported(results):
  """A failing call is a tool error with PyMOL's message.

  Args:
    results: The session's results.
  """
  assert results["failed"].is_error
  assert "angle needs 3 selections" in _texts(results["failed"])


def test_stdio_result_names_pymol(results):
  """Every result says which PyMOL answered.

  Args:
    results: The session's results.
  """
  tmp_text = _texts(results["python"])
  assert "42" in tmp_text
  assert tmp_text.endswith("[answered by: headless PyMOL]")
