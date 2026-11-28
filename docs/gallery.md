# Repair gallery

The Avocado example uses a public textured asset with an introduced defect. The three mechanical parts are generated fixtures. Each image pairs the input and the candidate from the same viewpoint.

## Recover a missing-looking patch on a textured avocado

![With back-facing triangles hidden, a horizontal band around the pit appears missing. After winding repair the painted flesh and pit are visible again.](images/repair-gallery/asset-winding.png)

This example reverses 88 of the 682 triangles on Microsoft's **Avocado** model. With back-face culling enabled, part of the cut surface disappeared. The `orient` operation brought winding conflicts from **29 to 0**. The example writes only the repaired triangle indices back into this GLB. The reopened file matched the pristine GLB byte for byte, including its textures and materials. [Source model and CC0 credit](https://github.com/KhronosGroup/glTF-Sample-Assets/blob/0b4f3a5862f3037c7092206e75c6f2a31a504ca5/Models/Avocado/README.md) · [Measured result](../examples/meshes/repair-gallery/avocado.json) · [Rendering script](../scripts/draw_avocado_case.py)

From the repository root with the base package installed, download the [pinned Avocado.glb](https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/0b4f3a5862f3037c7092206e75c6f2a31a504ca5/Models/Avocado/glTF-Binary/Avocado.glb), then run the example from the checkout. It writes `before.glb`, `after.glb` and a JSON report to a new folder.

```sh
python examples/repair_asset_case.py Avocado.glb avocado-review
```

## Reconnect a hollow collar

![Side-by-side views of the collar. A gap separates the two halves in the input. New triangles join both walls in the candidate, leaving the bore open.](images/repair-gallery/missing-collar.png)

A missing band split this hollow collar in two. Two `bridge_boundaries` edits added 96 triangles across the inner and outer walls. Open boundary edges fell from **96 to 0**. All 480 original triangles and the through-bore were preserved. [Before OBJ](../examples/meshes/repair-gallery/missing-collar/before.obj) · [After OBJ](../examples/meshes/repair-gallery/missing-collar/after.obj)

## Remove three loose fragments beside a mounting tab

![A mounting tab has three detached fragments before repair. The candidate keeps the tab and its mounting hole.](images/repair-gallery/detached-fragments.png)

The fixture marks three detached pieces as debris. `remove_components` removed their 12 triangles, taking the mesh from **4 connected components to 1**. All 192 triangles of the mounting tab, including the wall of its hole, stayed in place. [Before OBJ](../examples/meshes/repair-gallery/detached-fragments/before.obj) · [After OBJ](../examples/meshes/repair-gallery/detached-fragments/after.obj)

## Restore a dented panel to its reference surface

![A dent is visible in the input panel. The repaired mesh follows the flat reference surface with the same triangle layout.](images/repair-gallery/dented-panel.png)

Given the undamaged panel as a flat reference, `project_to_reference` moved 47 vertices. The deepest dent went from **0.42 to 0 model units**. The other 70 vertices and all 192 triangle indices stayed the same. [Before OBJ](../examples/meshes/repair-gallery/dented-panel/before.obj) · [After OBJ](../examples/meshes/repair-gallery/dented-panel/after.obj)

These three synthetic repairs produced review candidates. Independent checks confirmed closure and connectedness for the collar and tab, while self-intersection remained undetermined for both. The panel passed its requested geometric checks. To regenerate the mesh pairs and measurements with Blender, use a fresh output directory.

```sh
python examples/repair_gallery.py gallery-run --blender /absolute/path/to/blender
```

[Measured results](../examples/meshes/repair-gallery/manifest.json) · [Case generator](../examples/repair_gallery.py) · [Image renderer](../scripts/draw_repair_gallery.py)

The previews in the [MCP tool list](../README.md#mcp-tools) show smaller edits and their session history. For the duplicate-face and Blender attribute fixtures, see the [runnable examples](../examples/README.md) and [diagnostic results](cases.json).
