---
name: pymol-scripting
description: Writing Python for PyMOL and PyMOL+ - the cmd API in run_python, iterate and alter with stored, new commands with cmd.extend, PyMOL plugins with __init_plugin__, PyMOL+ dock panels (pymol3.ui) and features (pymol3.app), and stand-alone scripts run with python -m pymol -cq. Use when a task needs loops, extracted data, computed values, a reusable command, a plugin or a batch script.
---

# Scripting PyMOL

## Command language and Python API

Every command is also a function of `pymol.cmd` with the same arguments:
`color red, chain A` is `cmd.color("red", "chain A")`. Functions return
values that commands only print: `cmd.count_atoms(...)`,
`cmd.get_distance(...)`, `cmd.get_names("objects")`, `cmd.get_chains(...)`,
`cmd.get_fastastr(...)`, `cmd.get_coords(...)` (a NumPy array).

`run_python` runs Python inside PyMOL with `cmd` defined. Names you define
stay for later calls, and the last line's value comes back:

```python
chains = cmd.get_chains("1ubq")
{chain: cmd.count_atoms(f"1ubq and chain {chain}") for chain in chains}
```

A command-language line inside Python: `cmd.do("show sticks, organic")`
queues it; prefer the matching `cmd` function. Python inside `run_pymol`
goes between `python` and `python end` lines.

## Reading and changing atoms

`iterate` runs an expression per atom with the atom's properties as names
(`model`, `chain`, `resn`, `resi`, `name`, `elem`, `b`, `q`, `ss`,
`formal_charge`, ...); `alter` may assign them:

```python
from pymol import stored
stored.residues = []
cmd.iterate("1ubq and name CA", "stored.residues.append((chain, resi, resn))")
cmd.alter("1ubq and chain A", "b = 0.0")
cmd.rebuild()
stored.residues[:5]
```

`space={"out": my_list}` gives the expression names of your own instead of
`stored`. `alter_state` changes coordinates (`x`, `y`, `z`) per state;
`cmd.get_model(selection)` returns the atoms as objects.

## New commands

```python
from pymol import cmd

def color_by_chain_count(selection="all"):
    """Colors each chain of the selection in its own color."""
    for index, chain in enumerate(cmd.get_chains(selection)):
        cmd.color(f"{index + 2}", f"({selection}) and chain {chain}")

cmd.extend("color_by_chain_count", color_by_chain_count)
```

After `cmd.extend` the function is a command: `color_by_chain_count 1ubq`.
Arguments typed at the prompt arrive as strings; convert numbers yourself.
`run /path/script.py` runs a Python file in PyMOL, `@/path/script.pml` a
file of command lines.

## Plugins

A plugin is a Python file or package whose `__init_plugin__(app=None)` adds
its menu entry:

```python
from pymol.plugins import addmenuitemqt

def __init_plugin__(app=None):
    addmenuitemqt("My Plugin", open_dialog)

def open_dialog():
    from pymol.Qt import QtWidgets
    QtWidgets.QMessageBox.information(None, "My Plugin", "Hello")
```

Import Qt only through `pymol.Qt`, which follows the binding PyMOL runs on.
Users install plugins from PyMOL's Plugin menu.

## PyMOL+ additions

- `pymol3.ui.add_dock_panel(widget, title, area="right", panel_id=None)`
  docks a plugin's widget in the main window and returns a `DockPanel`
  (`show`, `hide`, `remove`, `is_visible`); `ui.get_dock_panel(panel_id)`
  finds it again. Display → Plugin Panels lists the panels.
- `pymol3.app` runs PyMOL+'s own features of the new GUI style: a
  `Feature(name, start, ready, menus, tick)` registered with
  `app.register`. Plugins use `pymol3.ui` instead.
- GUI code runs on the GUI thread only. `run_python` in a live PyMOL+ runs
  on a worker thread: it may call `cmd`, never a Qt widget.

## Stand-alone scripts

- With the wheel: `python -m pymol -cq script.py` runs a script without a
  window (`-c`) and quietly (`-q`); `-- arg1 arg2` after the script fills
  its `sys.argv`. `python -I -m pymol -cq script.py` also keeps the user's
  site-packages and `PYTHON*` variables out.
- In plain Python, `from pymol import cmd` starts a PyMOL in the process;
  `pymol2.PyMOL()` gives independent instances.
- With the app: `PyMOL-Open-Source -cq script.py`.
- For long batches through the tools, use the headless PyMOL
  (`connect` with `mode="headless"`) so the user's session stays untouched,
  and raise the tool's `timeout`.
