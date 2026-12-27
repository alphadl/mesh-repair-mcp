# Reopen a repaired part in Blender

Use [this local example](../examples/blender_user_asset.py) to check what Blender actually imports from a file you supply. It takes a local STL, plain triangle OBJ or geometry NPZ. You can keep your current scene open. All Blender work runs in a separate background process with factory settings and script auto-execution disabled.

## Run on your file

From a source checkout with Python 3.10+ and Blender 4.3.2 on your path, install the checkout and choose a **new** output folder.

```sh
python -m pip install .
python examples/blender_user_asset.py "parts/hinge.stl" hinge-review --contract drawing.json
```

Omit `--contract drawing.json` for geometry alone. The [drawing checks](cad.md) use model units. Add `--blender /path/to/blender` to select the executable, or set `AGENTIC_MESH_BLENDER`. Use `--lang zh` for the Chinese HTML report. Choose `--profile surface` only when open boundaries are part of the design.

For a local trial with no downloads after installation, try the included example.

```sh
python examples/blender_user_asset.py examples/meshes/inverted-tetrahedron.obj tetra-review
```

## Restore a known missing patch

If you have an intact export of the same solid with the same vertex positions and matching triangulation, pass it explicitly. Use a reference you trust to include only the intended geometry.

```sh
python examples/blender_user_asset.py damaged.stl patch-review --reference intact.stl --restore-missing
```

The reference alone requests comparison. Restoring missing triangles requires `--restore-missing`. This workflow cannot infer whether a boundary is an intentional opening. A rescaled or retessellated design is unsuitable as a restoration template.

### What precision changes

The [collar test](../tests/test_blender_user_asset.py) starts with two binary STL files derived from the gallery. It restores 96 missing triangles, closes the wall and keeps the through-bore. The Blender readback matches the intact STL's oriented triangles exactly.

A higher-precision OBJ can pass Auto and still fail Blender import verification. Blender stores vertex positions as float32. With the original gallery OBJ pair, the imported positions move slightly and fail the default zero-deviation comparison. Keep the higher-precision export outside Blender when exact coordinates matter. Rounding the reference to clear a failed check would change the acceptance criteria.

## Read the decision

Open `report.html` for the geometry comparison and `report.json` for the final verdict. Auto stages its result privately. A failed check or unresolved review stops there. If Auto approves the repair, Blender imports the saved copy via its native STL or OBJ reader. NPZ uses NumPy and Blender's mesh API. An already healthy part goes through the same Blender check without creating another mesh.

The host checks triangle coordinates and winding at Blender's float32 precision, then repeats the geometry and supplied acceptance checks on the data retrieved from Blender. For example, a dimension within tolerance in float64 can move outside tolerance in Blender. That blocks delivery. The JSON records the Auto decision in `auto_status`, the Blender import route and checks under `blender`, and file hashes for the input and any delivered copy.

Use a repaired file only when `status` is `ready`, `export_verified` is true and `output_path` names the new copy. Exit codes are 0 for ready, 1 for a failed check or Blender import, 2 for input or execution errors, and 3 for unresolved review. Existing output folders are refused.

This checks static triangle geometry. Blender may round vertices to float32. The workflow neither opens nor writes a `.blend` scene and makes no preservation claim for UVs, rigging, materials, animation or modifiers. Keep authored assets in their original workflow. An isolated process still has access to local files, so use trusted files and a trusted Blender executable.
