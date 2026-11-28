# Mesh Repair MCP

Give your AI agent a local 3D model and ask it to **show the defect, try a repair and save a candidate you can inspect in Blender**. Mesh Repair MCP exposes geometry diagnostics, triangle editing, multi-view observation and versioned repair sessions through the Model Context Protocol (MCP). You can run the same workflows from Python or the command line.

[See before and after](#before-and-after) · [Try the demo](#run-your-first-repair) · [Browse the MCP tools](#mcp-tools) · [Choose a geometry operation](docs/advanced-operations.md) · [Connect Blender](#connect-a-blender-or-mesh-agent)

![A duplicate triangle and an unused vertex on the input tetrahedron disappear in the candidate.](docs/images/first-repair.svg)

**One extra triangle made three edges look non-manifold.** The demo removes the duplicate, discovers that the closed shell points inward, turns it outward and reopens the exported OBJ. The output has four triangles and zero non-manifold edges. Its report still says `needs_review` because the preview kernel leaves self-intersection unchecked.

## Run your first repair

From a fresh checkout, use Python 3.10 or newer. These commands work in a macOS or Linux shell.

```sh
git clone https://github.com/alphadl/mesh-repair-mcp.git
cd mesh-repair-mcp
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
mesh-repair demo --out-dir first-repair
```

On Windows PowerShell, create the environment with `py -m venv .venv` and run `.\.venv\Scripts\Activate.ps1` before the install. The demo runs locally with NumPy. Open `first-repair/candidate.obj` in a viewer and `first-repair/report.json` to see the decisions and outstanding checks.

For your own STL or geometry-only triangle OBJ, choose a new output directory. Add `--save-candidate` to write a review copy alongside the report.

```sh
mesh-repair run part.stl --out-dir part-review --save-candidate
```

## Before and after

### Recover a missing-looking patch on a textured avocado

![With back-facing triangles hidden, a horizontal band around the pit appears missing. After winding repair the painted flesh and pit are visible again.](docs/images/repair-gallery/asset-winding.png)

We deliberately reversed 88 of the 682 triangles on Microsoft's **Avocado** model. With back-face culling enabled, part of the cut surface disappeared. The `orient` operation brought winding conflicts from **29 to 0**. The example writes only the repaired triangle indices back into this GLB. The reopened file matched the pristine GLB byte for byte, including its textures and materials. [Source model and CC0 credit](https://github.com/KhronosGroup/glTF-Sample-Assets/blob/0b4f3a5862f3037c7092206e75c6f2a31a504ca5/Models/Avocado/README.md) · [Measured result](examples/meshes/repair-gallery/avocado.json) · [Rendering script](scripts/draw_avocado_case.py)

Download the [pinned Avocado.glb](https://raw.githubusercontent.com/KhronosGroup/glTF-Sample-Assets/0b4f3a5862f3037c7092206e75c6f2a31a504ca5/Models/Avocado/glTF-Binary/Avocado.glb), then run the example from the checkout. It writes `before.glb`, `after.glb` and a JSON report to a new folder.

```sh
python examples/repair_asset_case.py Avocado.glb avocado-review
```

### Reconnect a hollow collar

![Side-by-side views of the collar. A gap separates the two halves in the input. New triangles join both walls in the candidate, leaving the bore open.](docs/images/repair-gallery/missing-collar.png)

A missing band split this hollow collar in two. Two `bridge_boundaries` edits added 96 triangles across the inner and outer walls. Open boundary edges fell from **96 to 0**. All 480 original triangles and the through-bore were preserved. [Before OBJ](examples/meshes/repair-gallery/missing-collar/before.obj) · [After OBJ](examples/meshes/repair-gallery/missing-collar/after.obj)

### Remove three loose fragments beside a mounting tab

![A mounting tab has three detached fragments before repair. The candidate keeps the tab and its mounting hole.](docs/images/repair-gallery/detached-fragments.png)

The fixture marks three detached pieces as debris. `remove_components` removed their 12 triangles, taking the mesh from **4 connected components to 1**. All 192 triangles of the mounting tab, including the wall of its hole, stayed in place. [Before OBJ](examples/meshes/repair-gallery/detached-fragments/before.obj) · [After OBJ](examples/meshes/repair-gallery/detached-fragments/after.obj)

### Restore a dented panel to its reference surface

![A dent is visible in the input panel. The repaired mesh follows the flat reference surface with the same triangle layout.](docs/images/repair-gallery/dented-panel.png)

Given the undamaged panel as a flat reference, `project_to_reference` moved 47 vertices. The deepest dent went from **0.42 to 0 model units**. The other 70 vertices and all 192 triangle indices stayed the same. [Before OBJ](examples/meshes/repair-gallery/dented-panel/before.obj) · [After OBJ](examples/meshes/repair-gallery/dented-panel/after.obj)

These three synthetic repairs produced review candidates. Independent checks confirmed closure and connectedness for the collar and tab, while self-intersection remained undetermined for both. The panel passed its requested geometric checks. To regenerate the mesh pairs and measurements with Blender, use a fresh output directory.

```sh
python examples/repair_gallery.py gallery-run --blender /absolute/path/to/blender
```

[Measured results](examples/meshes/repair-gallery/manifest.json) · [Case generator](examples/repair_gallery.py) · [Image renderer](scripts/draw_repair_gallery.py)

## Connect a Blender or mesh agent

Print the configuration for your MCP client and copy the server entry into its existing settings. Reconnect the client and give it the session ID from the demo report.

```sh
mesh-repair mcp-config --workspace first-repair/workspace
```

> Inspect this session. Which defects changed between the input and the accepted revision? Show me the counts and the remaining checks.

To edit boundaries, transfer attributes or compare Blender objects, configure a local Blender executable and use the advanced session tools on the same server.

```sh
mesh-repair mcp-config --workspace mesh-work --blender /absolute/path/to/blender
```

> Open Housing in my saved housing.blend. Show me its boundary loops. The triangular opening on top should be capped. Work on a branch, fill that loop, verify the result, and show me a view before writing a separate .blend file.

Supply your actual path and object name. For an intentional repair such as filling a hole, the advanced session needs the corresponding policy permissions at creation. The [tool guide](docs/tools.md) shows the calls and the distinction between a preview session and an advanced session.

## MCP tools

The default server advertises **43 tools**. Ten support explicit previews and approval. The other 33 cover advanced repairs, revision-bound delivery checks, edit recovery and Blender scenes. Enabling trusted Blender Python adds a 44th tool. `mesh-repair tools` prints the names, descriptions and JSON argument schemas available to an agent.

| Task | Tools to call |
| --- | --- |
| Preview a simple repair, inspect it and deliver a revision | `mesh_open`, `mesh_inspect`, `mesh_propose`, `mesh_accept`, `mesh_reject`, `mesh_trace`, `mesh_undo`, `mesh_export` |
| Preview a named Blender object and save a scene copy | `blender_open`, `blender_copy` |
| Inspect a file, discover operations or run a one-shot repair | `mesh_file_inspect`, `mesh_capabilities`, `mesh_repair` |
| Open advanced sessions, inspect elements and manage versions | `mesh_session_open`, `mesh_session_inspect`, `mesh_elements`, `mesh_sessions_list`, `mesh_branch`, `mesh_restore`, `mesh_set_backend`, `mesh_operation_status` |
| Apply one edit, transact several edits or run a bounded plan | `mesh_apply`, `mesh_apply_batch`, `mesh_explore` |
| Verify constraints, compare candidates and record a review | `mesh_verify`, `mesh_finalize`, `mesh_compare`, `mesh_observe`, `mesh_review`, `mesh_benchmark` |
| Export a session candidate or its decision history | `mesh_session_export`, `mesh_export_trajectory` |
| Inspect a scene, import an asset, edit a copy or recover a live request | `blender_scene_info`, `blender_import_asset`, `blender_open_object`, `blender_apply_candidate`, `blender_live_result` |
| Check contacts, join or boolean objects, transfer surface attributes | `blender_inspect_interactions`, `blender_combine_objects`, `blender_audit_attributes`, `blender_transfer_attributes` |
| Read audited modeling builds and their revisions | `mesh_builds_list`, `mesh_read_build`, opt-in `mesh_build_from_code` |

The advanced registry defines **28 geometry operations**. Agents pass an operation name such as `fill_patch` to `mesh_apply`. Backend support overlaps across NumPy (3), Blender (26) and the optional native runtime (8). Ask `mesh_capabilities` for the backend on your machine. For each tool's purpose and required arguments, see the [tool reference](docs/tools.md).

For tasks with fixed dimensions, component counts or other geometric requirements, bind those checks when opening the session. The final evidence identifies the exact revision the agent can deliver. [Delivery checks](docs/delivery.md) · [Recovering a timed-out edit](docs/operation-recovery.md)

## Repair coverage

| What you want to do | Where to start | What to check |
| --- | --- | --- |
| Remove duplicate triangles or unused vertices, correct winding | The preview workflow offers `clean`, `compact` and `orient` | Check the preview before acceptance. Overlapping shell bounds can make cavity orientation ambiguous. |
| Close a missing cap or stitch a seam | Open an advanced Blender session and inspect `boundary_loops` with `mesh_elements` | A legitimate opening should stay open. Patch one selected loop, or align two complete equal-length loops for stitching. |
| Repair connectedness, local shape or triangle density | Choose a region, then use `repair_non_manifold`, `smooth_region` or `remesh_region` as appropriate | Splitting non-manifold connectivity may introduce boundaries. Refinement, decimation and voxel remeshing can change details. |
| Investigate crossing faces or thin walls | Run independent `mesh_verify` checks, then inspect the affected region | The current intersection cut accepts independent non-coplanar primitives. Sampled wall thickness and surface deviation have finite coverage. |
| Keep materials and UVs or recover them on a new mesh | Import through Blender and attempt an attribute-preserving copy or explicit `blender_transfer_attributes` | Inspect seams and ambiguous correspondence. Major topology changes can require a geometry-only copy or separate transfer. |

Use the preview workflow for STL, geometry-only indexed triangle OBJ, geometry NPZ or mesh JSON. Use Blender for saved scenes and for supported attributes in GLB/glTF, OBJ, PLY or STL imports. For advanced exchange-file I/O via Python, install `python -m pip install '.[assets]'`. Read the [backend and operation reference](docs/advanced-operations.md) before choosing a destructive edit.

## Reproducible cases

| Synthetic fixture | Observed result |
| --- | --- |
| [Inside-out tetrahedron with a duplicate triangle](examples/meshes/inverted-tetrahedron.obj) | Five vertices and five triangle rows became four of each. The exported OBJ reopened with the accepted geometry digest. |
| Nested shells around a cavity | The preview refused an ambiguous orientation. The input's eight triangles, revision and digest were preserved. |
| [Blender part with two materials and a UV layer](examples/blender_fixture.py) | The copy corrected one inward shell. Reopening the scene verified both objects, their material assignments and per-corner UVs. The source file hash stayed the same. |
| [Missing cap repaired over MCP](examples/repair_triangular_hole.py) | Blender closed all three boundary edges and increased the face count from three to four. Independent verification passed. The exported review candidate reopened with the inspected fingerprint. |
| Open sheet with an explicit solidification goal | Blender's candidate went from two triangles and four boundary edges to twelve triangles and zero boundary edges. |

Reproduce the first two with `python examples/cases.py case-results`. Add the Blender case with `AGENTIC_MESH_BLENDER=/path/to/blender python examples/cases.py case-results-blender --blender`. The [recorded preview results](docs/cases.json) include the before-and-after diagnostics.

To run the missing-cap case with the official Python MCP client and your Blender executable, choose a fresh output directory.

```sh
python -m pip install 'mcp>=1.12,<2'
python examples/repair_triangular_hole.py hole-review --blender /absolute/path/to/blender
```

The Blender 4.3.2 benchmark met the expected behavior for **17 of 17 synthetic fixtures**. The actual geometry verdicts were **0 ready, 14 needs_review and 3 failed**. The three failed fixtures exercised a pinched vertex, a non-manifold edge and crossing triangles. These cases test repair, preservation and defect detection. Real-asset success rates and model-specific planning quality remain unmeasured. To evaluate your own collection, use the [local asset manifest](docs/asset-evaluation.md). [Fixture definitions](examples/advanced/benchmark_cases.json) · [Release checks](docs/release.md)

[Architecture](docs/architecture.md) · [Python API](docs/api.md) · [Migrating clients and workspaces](docs/migration.md) · [MIT license](LICENSE) · [Project lineage](PROVENANCE.md)
