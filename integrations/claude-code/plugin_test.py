# SPDX-License-Identifier: BSD-3-Clause
"""Checks the pymol-plus Claude Code plugin and its marketplace entry.

The arguments are the marketplace, the plugin's manifest, its .mcp.json,
the app's pyproject.toml, the checked-in command reference and every
SKILL.md, in that order.
"""

import json
import pathlib
import sys
import tomllib
import unittest

import generate_reference

_MARKETPLACE = pathlib.Path(sys.argv[1])
"""The repository's marketplace, .claude-plugin/marketplace.json."""

_PLUGIN = pathlib.Path(sys.argv[2])
"""The plugin's manifest, .claude-plugin/plugin.json."""

_MCP = pathlib.Path(sys.argv[3])
"""The plugin's MCP server configuration, .mcp.json."""

_APP_PYPROJECT = pathlib.Path(sys.argv[4])
"""distribution/pyproject.toml, which holds the app's version."""

_REFERENCE = pathlib.Path(sys.argv[5])
"""The checked-in skills/pymol-commands/reference.md."""

_SKILLS = [pathlib.Path(tmp_path) for tmp_path in sys.argv[6:]]
"""Every skill's SKILL.md."""


def _frontmatter(path: pathlib.Path) -> dict[str, str]:
  """Reads a SKILL.md's frontmatter of plain ``key: value`` lines.

  Args:
    path: The SKILL.md.

  Returns:
    The keys and values; empty without frontmatter.
  """
  tmp_lines = path.read_text(encoding="utf-8").splitlines()
  if not tmp_lines or tmp_lines[0] != "---":
    return {}
  tmp_values = {}
  for tmp_line in tmp_lines[1:]:
    if tmp_line == "---":
      return tmp_values
    tmp_key, _colon, tmp_value = tmp_line.partition(":")
    tmp_values[tmp_key.strip()] = tmp_value.strip()
  return {}


class PluginTest(unittest.TestCase):
  """The plugin installs from this repository and starts pymol-mcp."""

  def test_marketplace_points_at_plugin(self) -> None:
    """The marketplace pymol-plus lists the plugin at its folder."""
    tmp_marketplace = json.loads(_MARKETPLACE.read_text(encoding="utf-8"))

    self.assertEqual(tmp_marketplace["name"], "pymol-plus")
    self.assertEqual(
        [
            (tmp_entry["name"], tmp_entry["source"])
            for tmp_entry in tmp_marketplace["plugins"]
        ],
        [("pymol-plus", "./integrations/claude-code")],
    )

  def test_plugin_version_matches_app(self) -> None:
    """The plugin's version is the app's, so both are released together."""
    tmp_plugin = json.loads(_PLUGIN.read_text(encoding="utf-8"))
    with _APP_PYPROJECT.open("rb") as tmp_handle:
      tmp_version = tomllib.load(tmp_handle)["project"]["version"]

    self.assertEqual(tmp_plugin["name"], "pymol-plus")
    self.assertEqual(tmp_plugin["version"], tmp_version)

  def test_mcp_json_runs_pymol_mcp(self) -> None:
    """The plugin starts the pymol-mcp command as its only server."""
    tmp_config = json.loads(_MCP.read_text(encoding="utf-8"))

    self.assertEqual(
        tmp_config, {"mcpServers": {"pymol-plus": {"command": "pymol-mcp"}}}
    )

  def test_every_skill_has_frontmatter(self) -> None:
    """Each skill names itself after its folder and says when it applies."""
    self.assertEqual(len(_SKILLS), 3)
    for tmp_skill in _SKILLS:
      with self.subTest(skill=tmp_skill.parent.name):
        tmp_values = _frontmatter(tmp_skill)
        self.assertEqual(tmp_values.get("name"), tmp_skill.parent.name)
        self.assertGreater(len(tmp_values.get("description", "")), 40)

  def test_reference_up_to_date(self) -> None:
    """The checked-in command reference is what PyMOL's commands give."""
    tmp_expected = generate_reference.render()

    self.assertEqual(
        _REFERENCE.read_text(encoding="utf-8"),
        tmp_expected,
        "reference.md is stale: run "
        "bazel run //integrations/claude-code:generate_reference",
    )


if __name__ == "__main__":
  unittest.main(argv=sys.argv[:1])
