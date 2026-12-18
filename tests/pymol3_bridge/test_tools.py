# SPDX-License-Identifier: BSD-3-Clause
"""Tests of the PyMOL operations behind Claude's tools."""

import struct

import pytest

from pymol import cmd
from pymol3 import _bridge_exec
from pymol3 import _bridge_tools


@pytest.fixture(autouse=True)
def fresh_pymol():
  """Gives each test an empty PyMOL with one alanine fragment."""
  cmd.reinitialize()
  cmd.fragment("ala")


def _call(tool: str, args: dict):
  """Calls one tool on the test's PyMOL.

  Args:
    tool: The tool's name.
    args: Its arguments.

  Returns:
    The tool's value and image.
  """
  return _bridge_tools.TOOLS[tool](cmd, args)


def _png_size(data: bytes) -> tuple:
  """Reads a PNG's width and height from its header.

  Args:
    data: The PNG file's bytes.

  Returns:
    The width and height in pixels.
  """
  assert data[:8] == b"\x89PNG\r\n\x1a\n"
  return struct.unpack(">II", data[16:24])


def test_tool_names():
  """Every tool the MCP server offers exists."""
  assert set(_bridge_tools.TOOLS) == {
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
  }


def test_run_pymol_echoes_and_runs(capsys):
  """Command lines run in order and are echoed as typed ones are.

  Args:
    capsys: Captures what the tool prints.
  """
  _call("run_pymol", {"lines": "color red\nset_name ala, peptide"})
  assert cmd.get_names("objects") == ["peptide"]
  tmp_colors = set()
  cmd.iterate(
      "peptide", "colors.add(color)", space={"colors": tmp_colors}
  )
  assert tmp_colors == {cmd.get_color_index("red")}
  tmp_output = capsys.readouterr().out
  assert "PyMOL>color red" in tmp_output
  assert "PyMOL>set_name ala, peptide" in tmp_output


def test_run_pymol_python_block_echoed_once(capsys):
  """A python block runs, its lines echoed once by PyMOL's parser.

  Args:
    capsys: Captures what the tool prints.
  """
  _call("run_pymol", {"lines": "python\nprint(6 * 7)\npython end"})
  tmp_output = capsys.readouterr().out
  assert "42" in tmp_output
  assert tmp_output.count("print(6 * 7)") == 1


def test_run_python_returns_last_expression():
  """The value of the last expression comes back as its repr."""
  assert _call("run_python", {"code": "x = 1\nx + 1"}) == ("2", None)


def test_run_python_has_cmd():
  """Python code finds PyMOL's cmd."""
  assert _call("run_python", {"code": "cmd.count_atoms('all')"}) == (
      "10",
      None,
  )


def test_run_python_statement_returns_none():
  """Code that ends in a statement has no value."""
  assert _call("run_python", {"code": "y = 3"}) == (None, None)


def test_run_python_shell_allowed():
  """Python may run other programs; nothing is restricted."""
  tmp_value, _ = _call(
      "run_python",
      {"code": "import subprocess\nsubprocess.run(['true']).returncode"},
  )
  assert tmp_value == "0"


def test_list_objects_reports_groups_and_states():
  """Objects, selections, groups and state counts are listed."""
  cmd.select("backbone_atoms", "name N+CA+C")
  cmd.group("peptides", "ala")
  tmp_value, _ = _call("list_objects", {})
  assert tmp_value["objects"] == ["ala"]
  assert tmp_value["selections"] == ["backbone_atoms"]
  assert tmp_value["groups"] == ["peptides"]
  assert tmp_value["states"] == {"ala": 1}


def test_view_round_trip():
  """A view read with get_view is set again with set_view."""
  tmp_view, _ = _call("get_view", {})
  assert len(tmp_view) == 18
  cmd.turn("y", 90)
  _call("set_view", {"view": tmp_view})
  assert _call("get_view", {})[0] == pytest.approx(tmp_view, abs=1e-3)


def test_set_view_rejects_wrong_length():
  """A view needs 18 numbers."""
  with pytest.raises(ValueError, match="18"):
    _call("set_view", {"view": [1.0, 2.0]})


def test_measure_distance_two_atoms():
  """A distance needs two atoms and comes back in Ångström."""
  tmp_value, _ = _call(
      "measure",
      {"kind": "distance", "selections": ["name CA", "name CB"]},
  )
  assert tmp_value == pytest.approx(1.53, abs=0.05)


def test_measure_rejects_wrong_count():
  """An angle needs three selections."""
  with pytest.raises(ValueError, match="3"):
    _call("measure", {"kind": "angle", "selections": ["name CA"]})


def test_measure_contacts_cutoff():
  """Contacts list atom pairs within the cutoff between two selections."""
  cmd.fragment("ala", "other")
  cmd.translate([0.0, 0.0, 20.0], "other", camera=0)
  tmp_near, _ = _call(
      "measure",
      {"kind": "contacts", "selections": ["ala", "other"], "cutoff": 25.0},
  )
  tmp_far, _ = _call(
      "measure",
      {"kind": "contacts", "selections": ["ala", "other"], "cutoff": 4.0},
  )
  assert tmp_near
  assert all(tmp_pair["distance"] <= 25.0 for tmp_pair in tmp_near)
  assert [tmp_pair["distance"] for tmp_pair in tmp_near] == sorted(
      tmp_pair["distance"] for tmp_pair in tmp_near
  )
  assert tmp_near[0]["a"].startswith("ala/")
  assert tmp_far == []


def test_align_returns_rmsd():
  """Aligning a moved copy gives its RMSD and atom count."""
  cmd.fragment("ala", "copy")
  cmd.translate([5.0, 0.0, 0.0], "copy", camera=0)
  tmp_value, _ = _call("align", {"mobile": "copy", "target": "ala"})
  assert tmp_value["rmsd"] == pytest.approx(0.0, abs=1e-3)
  assert tmp_value["atoms"] > 0


def test_render_image_caps_long_side():
  """A large request is scaled so its long side is 1600 pixels."""
  _, tmp_image = _call("render_image", {"width": 4000, "height": 1000})
  assert _png_size(tmp_image) == (1600, 400)


def test_render_image_default_size():
  """Without a size the image's long side is 1600 pixels at most."""
  _, tmp_image = _call("render_image", {"ray": False})
  assert max(_png_size(tmp_image)) <= _bridge_tools.MAX_IMAGE_SIDE


def test_save_session_by_extension(tmp_path):
  """A .pse path saves a session that loads again.

  Args:
    tmp_path: The test's temporary folder.
  """
  tmp_target = tmp_path / "work.pse"
  _call("save", {"path": str(tmp_target)})
  cmd.reinitialize()
  cmd.load(str(tmp_target))
  assert cmd.get_names("objects") == ["ala"]


def test_save_structure_selection(tmp_path):
  """A structure file holds only the selection.

  Args:
    tmp_path: The test's temporary folder.
  """
  tmp_target = tmp_path / "ca.pdb"
  _call("save", {"path": str(tmp_target), "selection": "name CA"})
  assert tmp_target.read_text().count("ATOM") == 1


def test_load_names_object(tmp_path):
  """A file loads under the given name.

  Args:
    tmp_path: The test's temporary folder.
  """
  tmp_source = tmp_path / "ala.pdb"
  cmd.save(str(tmp_source), "ala")
  _call("load", {"path": str(tmp_source), "name": "loaded"})
  assert "loaded" in cmd.get_names("objects")


def test_unknown_argument_rejected():
  """An argument a tool does not know is an error, not ignored."""
  with pytest.raises(ValueError, match="colour"):
    _call("list_objects", {"colour": "red"})


@pytest.mark.parametrize(
    ("tool", "args", "echo"),
    [
        ("run_python", {"code": "x = 1\nx"}, ["PyMOL>/x = 1", "PyMOL>/x"]),
        (
            "set_view",
            {"view": [1.0] * 18},
            ["PyMOL>set_view (" + ", ".join(["1.0"] * 18) + ")"],
        ),
        (
            "align",
            {"mobile": "copy", "target": "ala", "method": "align"},
            ["PyMOL>align copy, ala"],
        ),
    ],
)
def test_changing_tools_echo_their_command(capsys, tool, args, echo):
  """Each tool that changes PyMOL shows its command as a typed one would.

  Args:
    capsys: Captures what the tool prints.
    tool: The tool.
    args: Its arguments.
    echo: The echoed lines expected.
  """
  cmd.create("copy", "ala")
  cmd.translate([1.0, 0.0, 0.0], "copy", camera=0)
  capsys.readouterr()

  _call(tool, args)

  tmp_lines = capsys.readouterr().out.splitlines()
  assert [
      tmp_line for tmp_line in tmp_lines if tmp_line.startswith("PyMOL>")
  ] == echo


def test_load_and_save_echo_their_command(capsys, tmp_path):
  """load and save show the command with the absolute path.

  Args:
    capsys: Captures what the tools print.
    tmp_path: Holds the saved and loaded file.
  """
  tmp_file = tmp_path / "ala.pdb"

  _call("save", {"path": str(tmp_file)})
  _call("load", {"path": str(tmp_file), "name": "copy"})

  tmp_echo = [
      tmp_line
      for tmp_line in capsys.readouterr().out.splitlines()
      if tmp_line.startswith("PyMOL>")
  ]
  assert tmp_echo == [
      f"PyMOL>save {tmp_file}, all",
      f"PyMOL>load {tmp_file}, copy",
  ]


def test_reading_tools_echo_nothing(capsys):
  """Tools that only read PyMOL add nothing to the history.

  Args:
    capsys: Captures what the tools print.
  """
  _call("list_objects", {})
  _call("get_view", {})
  _call(
      "measure",
      {"kind": "distance", "selections": ["ala and name N", "ala and name CA"]},
  )

  assert "PyMOL>" not in capsys.readouterr().out


def test_compressed_session_is_what_its_echo_says(capsys, tmp_path):
  """A .pze session is written compressed, as its echoed save says.

  Args:
    capsys: Captures what the tools print.
    tmp_path: Holds the saved session.
  """
  tmp_file = tmp_path / "work.pze"

  _call("save", {"path": str(tmp_file), "kind": "session"})

  assert f"PyMOL>save {tmp_file}" in capsys.readouterr().out.splitlines()
  assert tmp_file.read_bytes()[:2] == b"\x1f\x8b"


def test_render_image_writes_named_png_file_for_opengl_mode(monkeypatch):
  """render_image passes a .png path to cmd.png so HaveGUI ray=0 works.

  Args:
    monkeypatch: Wraps ``cmd.png`` to verify its filename argument.
  """
  tmp_seen = []
  tmp_real_png = cmd.png

  def _recording_png(filename, *args, **kwargs):
    """Records filename passed to ``cmd.png`` and delegates to real ``png``.

    Args:
      filename: PNG target path.
      *args: Extra positional arguments.
      **kwargs: Extra keyword arguments.

    Returns:
      Underlying ``cmd.png`` result.
    """
    tmp_seen.append(filename)
    return tmp_real_png(filename, *args, **kwargs)

  monkeypatch.setattr(cmd, "png", _recording_png)
  _, tmp_image = _call("render_image", {"ray": False, "width": 64})
  assert len(tmp_seen) == 1
  assert isinstance(tmp_seen[0], str) and tmp_seen[0].endswith(".png")
  assert tmp_image[:8] == b"\x89PNG\r\n\x1a\n"


def test_render_image_zero_viewport_falls_back_safely(monkeypatch):
  """Zero viewport dimensions do not cause ZeroDivisionError.

  Args:
    monkeypatch: Patches ``cmd.get_viewport``.
  """
  monkeypatch.setattr(cmd, "get_viewport", lambda: (0, 0))
  assert _bridge_tools._image_size(cmd, 320, 0) == (320, 240)
  assert _bridge_tools._image_size(cmd, 0, 240) == (320, 240)


def test_measure_contacts_uses_current_state_consistently():
  """measure(kind='contacts') compares pairs and coordinates in active state."""
  cmd.reinitialize()
  cmd.pseudoatom("obj_a", pos=[0.0, 0.0, 0.0], state=1)
  cmd.pseudoatom("obj_b", pos=[10.0, 0.0, 0.0], state=1)
  cmd.pseudoatom("obj_a", pos=[0.0, 0.0, 0.0], state=2)
  cmd.pseudoatom("obj_b", pos=[2.0, 0.0, 0.0], state=2)
  cmd.set("state", 2)

  tmp_contacts, _ = _call(
      "measure",
      {"kind": "contacts", "selections": ["obj_a", "obj_b"], "cutoff": 3.0},
  )
  assert len(tmp_contacts) == 1
  assert tmp_contacts[0]["distance"] == pytest.approx(2.0, abs=1e-3)


def test_run_pymol_clears_unclosed_block_and_continuation():
  """An unclosed python block or trailing backslash does not wedge parser."""
  _call("run_pymol", {"lines": "python\nx = 1"})
  _call("run_pymol", {"lines": "fragment gly\\"})
  _call("run_pymol", {"lines": "pseudoatom after_unclosed"})
  assert "after_unclosed" in cmd.get_names("objects")


def test_run_pymol_stops_lines_when_timed_out(monkeypatch):
  """run_pymol checks _bridge_exec.is_timed_out before each line.

  Args:
    monkeypatch: Forces ``_bridge_exec.is_timed_out`` to return True.
  """
  monkeypatch.setattr(_bridge_exec, "is_timed_out", lambda: True)
  with pytest.raises(TimeoutError):
    _call("run_pymol", {"lines": "pseudoatom never_created"})
  assert "never_created" not in cmd.get_names("objects")
