# SPDX-License-Identifier: BSD-3-Clause
# Author: Hannah Kullik
"""Validates catalog.json against catalog.schema.json with stdlib checks."""

import json
import keyword
import pathlib
import re
import unittest


_HERE = pathlib.Path(__file__).resolve().parent
"""Directory holding catalog.json and catalog.schema.json."""


class CatalogSchemaTest(unittest.TestCase):
  """Checks schema structure, uniqueness, HTTPS URLs, and SHA-256 digests."""

  def test_catalog_matches_schema_and_invariants(self) -> None:
    """Validates every entry in catalog.json against catalog.schema.json."""
    tmp_schema = json.loads(
        (_HERE / "catalog.schema.json").read_text(encoding="utf-8")
    )
    tmp_data = json.loads((_HERE / "catalog.json").read_text(encoding="utf-8"))

    self.assertIsInstance(tmp_data, dict)
    tmp_required_root = set(tmp_schema["required"])
    self.assertEqual(set(tmp_data.keys()), tmp_required_root)
    self.assertEqual(
        tmp_data["schema_version"],
        tmp_schema["properties"]["schema_version"]["const"],
    )

    tmp_plugins = tmp_data["plugins"]
    self.assertIsInstance(tmp_plugins, list)
    self.assertGreaterEqual(len(tmp_plugins), 1)

    tmp_item_schema = tmp_schema["properties"]["plugins"]["items"]
    tmp_required_fields = set(tmp_item_schema["required"])
    tmp_props = tmp_item_schema["properties"]
    tmp_seen_names: set[str] = set()

    for tmp_entry in tmp_plugins:
      self.assertIsInstance(tmp_entry, dict)
      self.assertEqual(set(tmp_entry.keys()), tmp_required_fields)
      for tmp_field, tmp_spec in tmp_props.items():
        tmp_value = tmp_entry[tmp_field]
        if tmp_spec["type"] == "array":
          self.assertIsInstance(tmp_value, list)
          for tmp_req in tmp_value:
            self.assertIsInstance(tmp_req, str)
            self.assertTrue(tmp_req.strip())
          continue
        self.assertIsInstance(tmp_value, str)
        if "minLength" in tmp_spec:
          self.assertGreaterEqual(len(tmp_value), tmp_spec["minLength"])
        if "pattern" in tmp_spec:
          self.assertRegex(
              tmp_value, re.compile(tmp_spec["pattern"]), tmp_field
          )

      tmp_name = tmp_entry["name"]
      self.assertTrue(tmp_name.isidentifier(), tmp_name)
      self.assertFalse(keyword.iskeyword(tmp_name), tmp_name)
      self.assertNotIn(tmp_name, tmp_seen_names)
      tmp_seen_names.add(tmp_name)


if __name__ == "__main__":
  unittest.main()
