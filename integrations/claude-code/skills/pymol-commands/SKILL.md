---
name: pymol-commands
description: PyMOL's command language and selection syntax for the pymol-plus MCP tools. Use when running PyMOL commands with run_pymol, writing atom selections, changing representations, colors, settings or the view, or when a PyMOL command's name or arguments are needed.
---

# PyMOL commands

## The tools

| Tool | For |
|---|---|
| `run_pymol` | Any PyMOL command lines, as typed at PyMOL's prompt; returns PyMOL's output |
| `run_python` | Python inside PyMOL with `cmd`; returns the output and the last expression's value |
| `load`, `fetch` | A file by absolute path; a PDB entry by its code |
| `list_objects` | Objects, selections, groups and state counts |
| `measure` | Distance, angle, dihedral (2, 3, 4 one-atom selections) or contacts (2 selections, a cutoff) |
| `align` | Superposition with `align`, `super` or `cealign`; returns RMSD and atom count |
| `render_image` | A PNG of the current view, to see what you did |
| `get_view`, `set_view` | The camera as PyMOL's 18 numbers |
| `save` | A session (`.pse`), a structure (`.pdb`, `.cif`, ...) or an image (`.png`) |
| `connect`, `list_instances` | Choose the user's live PyMOL+ or a headless PyMOL |

Every result ends with `[answered by: ...]`. "live PyMOL+" is the user's own
window: they see each command that changes it, and their session is what
you change.
"headless PyMOL" is a private PyMOL of this conversation. Look at the result
with `render_image` after visual changes, and say which PyMOL you worked in.

## Command syntax

```
command argument1, argument2, keyword=value
```

- Arguments are separated by commas; keyword arguments take the names in
  the command's `help`. Several commands go on separate lines.
- Selections are written bare: `color red, chain A and resi 10-20`.
- `help <command>` prints a command's full description, arguments and
  examples. [reference.md](reference.md) lists every command with its usage
  line: search it for the command's name.
- Give files by absolute path. `fetch` needs the network.
- A long command, such as a large ray trace, may need a `timeout` argument
  on the tool.

## Selections

| Selects | Expression |
|---|---|
| Everything, an object | `all`, `1ubq` |
| Chain, residues, residue names | `chain A`, `resi 10-20+25`, `resn HIS+HIE` |
| Atom names, elements | `name CA`, `elem C+N` |
| Kinds of molecule | `polymer.protein`, `polymer.nucleic`, `organic`, `inorganic`, `solvent`, `metals`, `hydrogens`, `hetatm` |
| Hierarchy macro | `/1ubq//A/48/CA` (object/segment/chain/residue/atom) |
| Logic | `and`, `or`, `not`, parentheses |
| Whole residues, chains, objects | `byres (...)`, `bychain (...)`, `byobject (...)` |
| Distance | `X within 4 of Y` (X near Y), `Y around 4` (atoms near Y, Y excluded), `Y expand 4` (Y and its neighbours) |
| Secondary structure | `ss H` (helix), `ss S` (sheet), `ss L+''` (loop) |

`select name, expression` stores a selection; `sele` is the default name.
`count_atoms selection` tells how many atoms an expression matches: check
a selection before you act on it.

## Representations and colors

- `show`, `hide`, `as` with `lines`, `sticks`, `spheres`, `cartoon`,
  `ribbon`, `surface`, `mesh`, `dots`, `labels`, `nonbonded`, `everything`.
  `as` shows only that representation.
- `color name, selection`; `util.cbc` colors by chain, `util.cbag` and
  `util.cbay` color by element with green or yellow carbons.
- `spectrum count, rainbow, polymer and name CA` colors N to C terminus;
  `spectrum b, blue_white_red` colors by B-factor.
- `label selection, expression` labels atoms, for example
  `label name CA, "%s%s" % (resn, resi)`.

## Settings

- `set name, value[, selection]` changes a setting globally or for an
  object; `get name` reads one; `unset name, selection` restores it.
- Often used: `bg_color white`, `cartoon_transparency`, `transparency`
  (surfaces), `stick_radius`, `sphere_scale`, `label_size`, `dash_color`,
  `ray_opaque_background`, `ray_trace_mode`, `antialias`.

## View and objects

- `orient selection`, `zoom selection[, buffer]`, `center selection`,
  `turn y, 90`, `reset`.
- `create name, selection` copies atoms into a new object; `extract` moves
  them; `delete name` removes objects or selections; `remove selection`
  deletes atoms.
- `h_add selection` adds hydrogens, `remove hydrogens` deletes them.
- `distance name, selection1, selection2[, cutoff[, mode]]` draws
  distances; `mode=2` draws polar contacts.
- `scene key, store` and `scene key, recall` keep and restore views with
  their representations.
