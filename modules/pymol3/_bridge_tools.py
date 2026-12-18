# SPDX-License-Identifier: BSD-3-Clause
"""The PyMOL operations behind the tools Claude calls.

Each tool is a function of PyMOL's ``cmd`` and the call's arguments and
returns a value for JSON and a PNG image or None. The bridge runs it on a
worker thread under PyMOL's API lock, so a tool calls ``cmd`` directly.
Nothing is restricted: ``run_pymol`` and ``run_python`` run anything,
Python and shell included. A tool raises ``ValueError`` with a message for
Claude when its arguments are wrong.
"""

from __future__ import annotations

import ast
import math
import pathlib
import tempfile
from collections.abc import Callable
from collections.abc import Mapping

from pymol3 import _bridge_exec

MAX_IMAGE_SIDE = 1600
"""The longest side of a rendered image, in pixels, to keep it light."""

_SESSION_SUFFIXES = (".pse", ".pze")
"""File name endings saved as a session."""

_IMAGE_SUFFIXES = (".png",)
"""File name endings saved as an image."""

_MEASURE_ATOMS = {"distance": 2, "angle": 3, "dihedral": 4}
"""How many single-atom selections each geometric measure needs."""


def _arguments(
    args: Mapping[str, object],
    defaults: Mapping[str, object],
    required: tuple[str, ...] = (),
) -> dict[str, object]:
  """Checks a call's arguments and fills in the defaults.

  Args:
    args: The arguments Claude gave.
    defaults: Every optional argument and its default.
    required: The arguments that have no default.

  Returns:
    Every argument by name.

  Raises:
    ValueError: An argument is unknown or a required one is missing.
  """
  tmp_unknown = sorted(set(args) - set(defaults) - set(required))
  if tmp_unknown:
    raise ValueError(f"unknown argument(s): {', '.join(tmp_unknown)}")
  tmp_missing = [tmp_name for tmp_name in required if tmp_name not in args]
  if tmp_missing:
    raise ValueError(f"missing argument(s): {', '.join(tmp_missing)}")
  return {**defaults, **args}


ECHO_PREFIX = "PyMOL>"
"""How an echoed command line starts, as PyMOL echoes typed ones."""

def _echo(cmd: object, line: str) -> None:
  """Shows a command as typed: ``PyMOL>line`` in the output, and the log.

  In the app the echoed line reaches the output panel and the command
  history, so the user sees what Claude changed. Tools that only read
  PyMOL echo nothing.

  Args:
    cmd: PyMOL's cmd module.
    line: The command line.
  """
  print(f"{ECHO_PREFIX}{line}")
  cmd.log(line + "\n")


def _command(
    name: str, positional: list, keywords: Mapping[str, object]
) -> str:
  """Writes a command line, leaving out empty arguments.

  Args:
    name: The command.
    positional: Its leading arguments; empty ones at the end are left out.
    keywords: Its keyword arguments; empty and zero ones are left out.

  Returns:
    The line, such as ``load /data/x.pdb, x, format=pdb``.
  """
  tmp_parts = [str(tmp_value) for tmp_value in positional]
  while tmp_parts and not tmp_parts[-1]:
    tmp_parts.pop()
  tmp_parts += [
      f"{tmp_key}={tmp_value}"
      for tmp_key, tmp_value in keywords.items()
      if tmp_value
  ]
  return f"{name} {', '.join(tmp_parts)}"


def _echoed(
    cmd: object,
    name: str,
    positional: list,
    keywords: Mapping[str, object] | None = None,
) -> object:
  """Echoes a command line, then runs that same command.

  The line and the call come from the same values, so the line in the
  output panel, the history and the log is what ran.

  Args:
    cmd: PyMOL's cmd module.
    name: The command, a function of ``cmd``.
    positional: Its leading arguments.
    keywords: Its keyword arguments, if any.

  Returns:
    What the command returned.
  """
  tmp_keywords = dict(keywords or {})
  _echo(cmd, _command(name, positional, tmp_keywords))
  return getattr(cmd, name)(*positional, **tmp_keywords)


def run_pymol(cmd: object, args: Mapping[str, object]) -> tuple:
  """Runs PyMOL command-language lines as if they were typed.

  The lines go to PyMOL's parser in this thread, as the command queue's
  flush does; ``cmd.do`` would only queue them from a worker thread. Each
  line outside a ``python`` block is echoed as ``PyMOL>line`` and logged;
  PyMOL's parser echoes the block's own lines.

  Args:
    cmd: PyMOL's cmd module.
    args: ``lines``, the command lines.

  Returns:
    No value and no image.
  """
  tmp_arguments = _arguments(args, {}, ("lines",))
  tmp_parser = cmd._parser
  tmp_layer = tmp_parser.layer[tmp_parser.nest + 1]
  tmp_had_sentinel = tmp_layer.embed_sentinel is not None
  tmp_prev_cont = tmp_layer.cont
  try:
    for tmp_line in str(tmp_arguments["lines"]).splitlines():
      if _bridge_exec.is_timed_out():
        raise TimeoutError("timed out")
      tmp_in_block = tmp_layer.embed_sentinel is not None
      if not tmp_in_block:
        _echo(cmd, tmp_line)
      tmp_parser.parse(tmp_line, 0)
  finally:
    if not tmp_had_sentinel:
      tmp_layer.embed_sentinel = None
      tmp_layer.cont = tmp_prev_cont
      if hasattr(tmp_layer, "embed_list"):
        del tmp_layer.embed_list
  return None, None


def run_python(cmd: object, args: Mapping[str, object]) -> tuple:
  """Runs Python in PyMOL's own namespace, where ``cmd`` is defined.

  Names it defines stay for later calls and for the user's typed Python.
  Each line of the code is echoed as a ``/`` line, PyMOL's prefix for
  Python at its prompt.

  Args:
    cmd: PyMOL's cmd module.
    args: ``code``, the Python source.

  Returns:
    The repr of the last statement's value if it is an expression, else
    None; and no image.
  """
  tmp_arguments = _arguments(args, {}, ("code",))
  for tmp_line in str(tmp_arguments["code"]).splitlines():
    _echo(cmd, f"/{tmp_line}")
  tmp_namespace = getattr(getattr(cmd, "_parser", None), "pymol_names", None)
  if tmp_namespace is None:
    tmp_namespace = {}
  tmp_namespace.setdefault("cmd", cmd)
  tmp_tree = ast.parse(str(tmp_arguments["code"]), "<claude>", "exec")
  tmp_last = None
  if tmp_tree.body and isinstance(tmp_tree.body[-1], ast.Expr):
    tmp_last = ast.Expression(tmp_tree.body.pop().value)
  exec(compile(tmp_tree, "<claude>", "exec"), tmp_namespace)
  if tmp_last is None:
    return None, None
  tmp_value = eval(compile(tmp_last, "<claude>", "eval"), tmp_namespace)
  return (None if tmp_value is None else repr(tmp_value)), None


def load(cmd: object, args: Mapping[str, object]) -> tuple:
  """Loads a file.

  Args:
    cmd: PyMOL's cmd module.
    args: ``path``; optional ``name``, ``state`` and ``format``.

  Returns:
    The names of the objects afterwards, and no image.
  """
  tmp_arguments = _arguments(
      args, {"name": "", "state": 0, "format": ""}, ("path",)
  )
  _echoed(
      cmd,
      "load",
      [str(tmp_arguments["path"]), str(tmp_arguments["name"])],
      {
          "state": int(tmp_arguments["state"]),
          "format": str(tmp_arguments["format"]),
      },
  )
  return cmd.get_names("objects"), None


def fetch(cmd: object, args: Mapping[str, object]) -> tuple:
  """Fetches a structure from the PDB.

  Args:
    cmd: PyMOL's cmd module.
    args: ``code``; optional ``name`` and ``type``.

  Returns:
    The names of the objects afterwards, and no image.
  """
  tmp_arguments = _arguments(args, {"name": "", "type": "cif"}, ("code",))
  _echoed(
      cmd,
      "fetch",
      [str(tmp_arguments["code"]), str(tmp_arguments["name"])],
      {"type": str(tmp_arguments["type"])},
  )
  return cmd.get_names("objects"), None


def list_objects(cmd: object, args: Mapping[str, object]) -> tuple:
  """Lists objects, selections, groups and each object's states.

  Args:
    cmd: PyMOL's cmd module.
    args: None.

  Returns:
    The lists by kind, and no image.
  """
  _arguments(args, {})
  tmp_groups = list(cmd.get_names_of_type("object:group"))
  tmp_group_names = set(tmp_groups)
  tmp_objects = [
      tmp_name
      for tmp_name in cmd.get_names("objects")
      if tmp_name not in tmp_group_names
  ]
  return {
      "objects": tmp_objects,
      "selections": list(cmd.get_names("selections")),
      "groups": tmp_groups,
      "states": {
          tmp_name: cmd.count_states(tmp_name) for tmp_name in tmp_objects
      },
  }, None


def get_view(cmd: object, args: Mapping[str, object]) -> tuple:
  """Reads the camera view.

  Args:
    cmd: PyMOL's cmd module.
    args: None.

  Returns:
    The view's 18 numbers, and no image.
  """
  _arguments(args, {})
  return [float(tmp_number) for tmp_number in cmd.get_view()], None


def set_view(cmd: object, args: Mapping[str, object]) -> tuple:
  """Sets the camera view.

  Args:
    cmd: PyMOL's cmd module.
    args: ``view``, 18 numbers as ``get_view`` gives them.

  Returns:
    No value and no image.

  Raises:
    ValueError: The view does not hold 18 numbers.
  """
  tmp_view = _arguments(args, {}, ("view",))["view"]
  if not isinstance(tmp_view, (list, tuple)) or len(tmp_view) != 18:
    raise ValueError("view must be the 18 numbers get_view gives")
  _echoed(
      cmd, "set_view", [tuple(float(tmp_number) for tmp_number in tmp_view)]
  )
  return None, None


def _atom_labels(cmd: object, selection: str, state: int = -1) -> dict:
  """Labels and places every atom of a selection.

  Args:
    cmd: PyMOL's cmd module.
    selection: The atoms.
    state: State number to query, or ``-1`` for the current state.

  Returns:
    For each ``(object, index)``, its label ``object/chain/resn`resi/name``
    and its coordinates.
  """
  tmp_atoms = {}
  cmd.iterate_state(
      state,
      selection,
      "atoms[(model, index)] = ("
      "f'{model}/{chain}/{resn}`{resi}/{name}', (x, y, z))",
      space={"atoms": tmp_atoms},
  )
  return tmp_atoms


def measure(cmd: object, args: Mapping[str, object]) -> tuple:
  """Measures a distance, angle or dihedral, or lists contacts.

  Args:
    cmd: PyMOL's cmd module.
    args: ``kind`` (``distance``, ``angle``, ``dihedral`` or
      ``contacts``) and ``selections``; optional ``cutoff`` in Ångström
      for contacts.

  Returns:
    The measure in Ångström or degrees, or for contacts the atom pairs
    within the cutoff, closest first; and no image.

  Raises:
    ValueError: The kind is unknown or the selections do not fit it.
  """
  tmp_arguments = _arguments(args, {"cutoff": 4.0}, ("kind", "selections"))
  tmp_kind = str(tmp_arguments["kind"])
  tmp_selections = [str(tmp_item) for tmp_item in tmp_arguments["selections"]]
  if tmp_kind in _MEASURE_ATOMS:
    tmp_count = _MEASURE_ATOMS[tmp_kind]
    if len(tmp_selections) != tmp_count:
      raise ValueError(
          f"{tmp_kind} needs {tmp_count} selections of one atom each"
      )
    tmp_function = getattr(cmd, f"get_{tmp_kind}")
    return float(tmp_function(*tmp_selections)), None
  if tmp_kind != "contacts":
    raise ValueError(
        "kind must be distance, angle, dihedral or contacts, not"
        f" {tmp_kind!r}"
    )
  if len(tmp_selections) != 2:
    raise ValueError("contacts needs 2 selections")
  tmp_cutoff = float(tmp_arguments["cutoff"])
  tmp_state = max(1, int(cmd.get_state()))
  tmp_pairs = cmd.find_pairs(
      tmp_selections[0],
      tmp_selections[1],
      state1=tmp_state,
      state2=tmp_state,
      cutoff=tmp_cutoff,
      mode=0,
  )
  if not tmp_pairs:
    return [], None
  tmp_atoms = _atom_labels(
      cmd,
      f"({tmp_selections[0]}) or ({tmp_selections[1]})",
      state=tmp_state,
  )
  tmp_contacts = []
  for tmp_first, tmp_second in tmp_pairs:
    tmp_label_a, tmp_xyz_a = tmp_atoms[tuple(tmp_first)]
    tmp_label_b, tmp_xyz_b = tmp_atoms[tuple(tmp_second)]
    tmp_contacts.append({
        "a": tmp_label_a,
        "b": tmp_label_b,
        "distance": round(math.dist(tmp_xyz_a, tmp_xyz_b), 3),
    })
  tmp_contacts.sort(key=lambda tmp_contact: tmp_contact["distance"])
  return tmp_contacts, None


def align(cmd: object, args: Mapping[str, object]) -> tuple:
  """Aligns one selection onto another.

  Args:
    cmd: PyMOL's cmd module.
    args: ``mobile`` and ``target``; optional ``method``, ``align``,
      ``super`` or ``cealign``.

  Returns:
    The RMSD in Ångström and the number of aligned atoms, and no image.

  Raises:
    ValueError: The method is unknown.
  """
  tmp_arguments = _arguments(args, {"method": "align"}, ("mobile", "target"))
  tmp_method = str(tmp_arguments["method"])
  tmp_mobile = str(tmp_arguments["mobile"])
  tmp_target = str(tmp_arguments["target"])
  if tmp_method in ("align", "super"):
    tmp_result = _echoed(cmd, tmp_method, [tmp_mobile, tmp_target])
    return {"rmsd": float(tmp_result[0]), "atoms": int(tmp_result[1])}, None
  if tmp_method == "cealign":
    # cealign takes the target first.
    tmp_result = _echoed(cmd, "cealign", [tmp_target, tmp_mobile])
    return {
        "rmsd": float(tmp_result["RMSD"]),
        "atoms": int(tmp_result["alignment_length"]),
    }, None
  raise ValueError(
      f"method must be align, super or cealign, not {tmp_method!r}"
  )


def _image_size(cmd: object, width: int, height: int) -> tuple:
  """Gives an image's size with its long side at most ``MAX_IMAGE_SIDE``.

  A missing side follows the viewport's aspect ratio; with neither, the
  viewport's size is used.

  Args:
    cmd: PyMOL's cmd module.
    width: The width asked for, or 0.
    height: The height asked for, or 0.

  Returns:
    The width and height in pixels.
  """
  tmp_view_width, tmp_view_height = cmd.get_viewport()
  if tmp_view_width <= 0 or tmp_view_height <= 0:
    tmp_view_width, tmp_view_height = 640, 480
  if width <= 0 and height <= 0:
    width, height = tmp_view_width, tmp_view_height
  elif width <= 0:
    width = round(height * tmp_view_width / tmp_view_height)
  elif height <= 0:
    height = round(width * tmp_view_height / tmp_view_width)
  tmp_scale = min(1.0, MAX_IMAGE_SIDE / max(width, height))
  return max(1, round(width * tmp_scale)), max(1, round(height * tmp_scale))


def render_image(cmd: object, args: Mapping[str, object]) -> tuple:
  """Renders the current view as a PNG image.

  Args:
    cmd: PyMOL's cmd module.
    args: Optional ``width`` and ``height`` in pixels and ``ray``.

  Returns:
    No value, and the PNG image.

  Raises:
    RuntimeError: PyMOL did not write a PNG image.
  """
  tmp_arguments = _arguments(args, {"width": 0, "height": 0, "ray": True})
  tmp_width, tmp_height = _image_size(
      cmd, int(tmp_arguments["width"]), int(tmp_arguments["height"])
  )
  # Writing a temporary file works in both ray-traced and live OpenGL modes.
  with tempfile.TemporaryDirectory(prefix="pymol-mcp-") as tmp_folder:
    tmp_path = pathlib.Path(tmp_folder) / "render.png"
    cmd.png(
        str(tmp_path),
        width=tmp_width,
        height=tmp_height,
        ray=int(bool(tmp_arguments["ray"])),
        quiet=1,
    )
    if not tmp_path.is_file() or tmp_path.stat().st_size == 0:
      raise RuntimeError("PyMOL did not write a PNG image")
    return None, tmp_path.read_bytes()


def save(cmd: object, args: Mapping[str, object]) -> tuple:
  """Saves a session, a structure or an image to a file.

  Args:
    cmd: PyMOL's cmd module.
    args: ``path``; optional ``kind`` (``session``, ``structure`` or
      ``image``, else from the file name's ending) and ``selection`` for
      a structure.

  Returns:
    The absolute path saved, and no image.

  Raises:
    ValueError: The kind is unknown.
  """
  tmp_arguments = _arguments(
      args, {"kind": "", "selection": "all"}, ("path",)
  )
  tmp_path = pathlib.Path(str(tmp_arguments["path"])).expanduser().resolve()
  tmp_kind = str(tmp_arguments["kind"])
  if not tmp_kind:
    tmp_suffix = tmp_path.suffix.lower()
    if tmp_suffix in _SESSION_SUFFIXES:
      tmp_kind = "session"
    elif tmp_suffix in _IMAGE_SUFFIXES:
      tmp_kind = "image"
    else:
      tmp_kind = "structure"
  if tmp_kind == "session":
    # A session ending tells PyMOL the format, compressed or not;
    # another ending needs it named.
    tmp_format = "" if tmp_path.suffix.lower() in _SESSION_SUFFIXES else "pse"
    _echoed(cmd, "save", [str(tmp_path)], {"format": tmp_format})
  elif tmp_kind == "image":
    _echoed(cmd, "png", [str(tmp_path)], {"ray": 1, "quiet": 1})
  elif tmp_kind == "structure":
    _echoed(cmd, "save", [str(tmp_path), str(tmp_arguments["selection"])])
  else:
    raise ValueError(
        f"kind must be session, structure or image, not {tmp_kind!r}"
    )
  return str(tmp_path), None


TOOLS: Mapping[str, Callable[[object, Mapping[str, object]], tuple]] = {
    tmp_tool.__name__: tmp_tool
    for tmp_tool in (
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
    )
}
"""Every tool by the name Claude calls it."""
