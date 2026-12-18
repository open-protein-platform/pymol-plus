---
name: pymol-recipes
description: Step-by-step recipes for common PyMOL tasks through the pymol-plus MCP tools - publication-quality figures, binding pockets, contacts and hydrogen bonds, structural alignment with RMSD, and batch analysis over many structure files. Use when a user asks for a figure, a pocket view, interactions, a superposition or a comparison across files.
---

# PyMOL recipes

Each recipe runs its lines with `run_pymol` unless it names another tool.
Check the selections with `count_atoms` and the result with `render_image`
as you go. Replace the example entries (1hsg, 1ubq) with the user's.

## Publication figure

```
bg_color white
hide everything
show cartoon
util.cbc
set cartoon_fancy_helices, 1
set ray_trace_mode, 1
set antialias, 2
set ray_shadows, 0
orient
```

- `ray_trace_mode`: 0 plain, 1 with black outlines, 2 outlines only,
  3 flat colors with outlines.
- `set ray_opaque_background, 0` gives a transparent background.
- Preview with `render_image` (at most 1600 pixels). Write the final file
  at print size with `png /absolute/path/figure.png, width=10cm,
  height=8cm, dpi=300, ray=1`.

## Binding pocket

```
fetch 1hsg
select ligand, organic
select pocket, byres (polymer.protein within 5 of ligand)
hide everything
show cartoon
set cartoon_transparency, 0.6
show sticks, ligand or pocket
util.cbay ligand
util.cbag pocket
distance polar, ligand, pocket, mode=2
label pocket and name CA, "%s%s" % (resn, resi)
orient ligand
```

`show surface, pocket` with `set transparency, 0.5` adds the pocket's
surface; `hide labels` removes the labels if they crowd the figure.

## Contacts and hydrogen bonds

- `measure` with `kind="contacts"`, `selections=["ligand", "pocket"]` and a
  `cutoff` lists the atom pairs within the cutoff, closest first.
- Hydrogen bonds by geometry, in `run_python`:

  ```python
  pairs = cmd.find_pairs("ligand", "pocket", mode=1, cutoff=3.5)
  [(cmd.get_distance(a, b), a, b) for a, b in
   ([f"{m1} and index {i1}", f"{m2} and index {i2}"]
    for (m1, i1), (m2, i2) in pairs)]
  ```

- `distance hbonds, ligand, pocket, mode=2` draws the polar contacts.

## Alignment and RMSD

- `align` tool: `method="align"` for similar sequences, `"super"` for
  similar structures with low sequence identity, `"cealign"` for distant
  folds. `mobile` moves onto `target`; the result gives the RMSD in
  Ångström after outlier rejection and the atom count.
- Restrict to backbone atoms for a CA RMSD:
  `mobile="model_a and name CA"`, `target="model_b and name CA"`.
- `rms_cur model_a and name CA, model_b and name CA` measures without
  moving (atoms must match by name and residue).
- Color the two models differently and `orient` both before
  `render_image`.

## Batch analysis over many files

Switch to a headless PyMOL first (`connect` with `mode="headless"`) so the
user's session stays untouched, then run with a larger `timeout`:

```python
import csv, glob, os
rows = []
for path in sorted(glob.glob("/data/structures/*.pdb")):
    name = os.path.splitext(os.path.basename(path))[0]
    cmd.load(path, name)
    rows.append({
        "name": name,
        "residues": cmd.count_atoms(f"{name} and polymer.protein and name CA"),
        "ligand_atoms": cmd.count_atoms(f"{name} and organic"),
        "rmsd_to_ref": cmd.align(f"{name} and name CA",
                                 "ref and name CA")[0],
    })
    cmd.delete(name)
with open("/data/summary.csv", "w", newline="") as handle:
    writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
len(rows)
```

Load the reference once beforehand (`load /data/reference.pdb, ref`).
Tell the user where the summary was written, and switch back with
`connect` (`mode="auto"`) when they want their live PyMOL+ again.
