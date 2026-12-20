# Explore and reproduce the 3D gallery

[Open the viewer](https://liamding.cc/mesh-repair-mcp/gallery/) · [Download all examples](https://liamding.cc/mesh-repair-mcp/gallery/mesh-repair-gallery.zip) · [Source repository](https://github.com/alphadl/mesh-repair-mcp)

Start with the [hollow collar](https://liamding.cc/mesh-repair-mcp/gallery/#missing-collar). Drag either view to rotate both meshes, scroll or pinch to zoom, then turn on **Section** to check that the bore stays open. Toggle **Wireframe** and **Changes** to inspect selections and geometric differences. Orange marks input regions and teal marks output regions. Open **Recipe JSON** for measurements.

To browse offline, extract the entire ZIP and open `index.html`. Each `cases/<id>/` folder contains `before.obj`, `after.obj` and `recipe.json`. The OBJ files contain complete triangle geometry even when **Section** is on. The viewer needs no account, server or model upload.

## Build from recorded examples

Use a full repository checkout. The scripts bundled in the ZIP under `source/` depend on the repository layout, fixtures and Python modules. Run all commands from the repository root with Python 3.10+ and fresh output directories.

```sh
python examples/visual_gallery/pack.py gallery-out
```

Open `gallery-out/index.html` or share `gallery-out/mesh-repair-gallery.zip`. This step uses only the Python standard library and the checked-in `cases/*.json` snapshots. To pin the viewer's **Reproduce** link to a published commit, append `--revision "$(git rev-parse HEAD)"` in a clean checkout. The default is `main`.

## Recompute the measurements

Install the checkout in a virtual environment with `python -m pip install .`. Choose one capture method. Replace the Blender path with the absolute path to your executable.

```sh
python examples/visual_gallery/collect.py portable-pairs --portable-only
python examples/visual_gallery/collect.py full-pairs --blender /path/to/blender
python examples/visual_gallery/collect.py ci-pairs --evidence visual-evidence/visual-gallery
```

- **Portable** collects 11 pairs. It runs CAD, NumPy and preview examples and checks the hashes of three previously measured OBJ pairs. To rerun those three repairs, use `python examples/repair_gallery.py original-pairs --blender /path/to/blender`.
- **Full** collects 32 pairs, adding the Blender operations, local edits and Boolean difference from `blender_cases.py`, `local_edits.py` and `scene_cases.py`.
- **CI** uses the three JSON files from the extracted `visual-evidence` artifact in place of a local Blender run. Use the artifact for the same commit as your checkout.

Pass the resulting directory to `pack.py` or `illustrate.py` with `--cases full-pairs`, substituting your chosen directory. Compare measured counts and dimensions when Blender versions change. Triangle order and floating-point coordinates can vary.

## Render the README figures

Install Node.js 20+ on your PATH and Pillow for the PNG sheets and GIF slideshow. The renderer shares the viewer's projection and fits each pair at one scale. The tool SVGs are explanatory diagrams that can be checked with Python alone.

```sh
python -m pip install "Pillow>=10.1"
python examples/visual_gallery/illustrate.py gallery-images
python examples/visual_gallery/tool_cards.py --check
```

Review the sheets and `repairs.gif` in `gallery-images/` before copying them to `docs/images/comparisons/`. To regenerate the tool SVGs in `docs/images/tool-examples/`, run `tool_cards.py` without `--check`.

The boundary overlays and material transfer are separate Blender renders. With Blender on your PATH, run the following in a POSIX shell.

```sh
python -m pip install "mcp>=1.12,<2"
python examples/repair_triangular_hole.py hole-review --blender "$(command -v blender)"
blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python examples/visual_gallery/scene_cases.py -- scene-pairs.json transfer-scene.png
```

`hole-review/` contains both overlay PNGs and `report.json`. Blender records the corner cut in `scene-pairs.json` and renders UV and material transfer on matching geometry in `transfer-scene.png`. The three PNGs belong in `docs/images/tool-examples/`.

## Optional native operations

The ZIP also includes the two input meshes and recipes under `native-inputs/`.

The nested-shell and short-edge diagrams are separate from the 32 recorded model pairs. The base install can generate inputs and recipes. To measure both edits, install MeshLib with `python -m pip install ".[native]"` and supply a compatible `pymeshutils` build for the same interpreter.

```sh
python examples/visual_gallery/native_cases.py native-inputs --inputs-only
python examples/visual_gallery/native_cases.py native-results
```
