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

The server advertises **43 tools** by default. The tables show one example per tool, including the optional 44th tool for trusted Blender Python. For read-only tools, **After** shows what the caller can now see or verify. Run `mesh-repair tools` for the JSON schemas or see the [argument reference](docs/tools.md).

### Preview and approve an edit

The mesh rows follow the [duplicate-face fixture](examples/meshes/inverted-tetrahedron.obj). The Blender rows use a saved part with UVs and two materials. [Reproduce the fixtures](examples/cases.py)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_open`<a name="demo-mesh-open"></a> | A local OBJ contains 5 vertices and 5 triangles. | The caller receives a session ID and the baseline at revision 0. |
| `mesh_inspect`<a name="demo-mesh-inspect"></a> | The mesh looks like a closed tetrahedron. | The report identifies 1 duplicate triangle and 3 non-manifold edges. |
| `mesh_propose`<a name="demo-mesh-propose"></a> | The committed mesh has 5 triangles. Preview `clean`. | The candidate has 4 vertices and 4 triangles. Revision 0 still has all 5 triangles. [See the edit](docs/images/first-repair.svg) |
| `mesh_reject`<a name="demo-mesh-reject"></a> | A cleanup proposal is pending. | The rejection is recorded. Revision 0 retains its original geometry fingerprint. |
| `mesh_accept`<a name="demo-mesh-accept"></a> | A fresh cleanup proposal is pending on revision 0. | Revision 1 contains 4 triangles and 0 duplicates. |
| `mesh_export`<a name="demo-mesh-export"></a> | The accepted revision is in the workspace. Approve a review copy. | Reopening the new OBJ yields the same geometry fingerprint as revision 1. |
| `mesh_undo`<a name="demo-mesh-undo"></a> | Revision 1 contains the cleaned mesh. | Revision 2 restores all 5 original triangles and their original fingerprint. |
| `mesh_trace`<a name="demo-mesh-trace"></a> | A second client opens the session after undo. | The history shows `open → propose → reject → propose → accept → undo`. |
| `blender_open`<a name="demo-blender-open"></a> | A saved scene contains a mesh named `Inspection part`. | The selected object has a preview session at revision 0. Inspection finds 1 inward-facing shell. |
| `blender_copy`<a name="demo-blender-copy"></a> | The original part faces inward. Its reviewed candidate faces outward. | The new .blend contains both objects, with 1 and 0 inward-facing shells respectively. The copy keeps the UV layer and both material slots. |

### Inspect and repair a mesh

The one-shot examples use a mesh with a duplicate face. The session examples follow a three-sided tetrahedral shell through branching, patching and review.

| Tool | Before | After |
| --- | --- | --- |
| `mesh_file_inspect`<a name="demo-mesh-file-inspect"></a> | A NumPy input has 5 triangle rows, including one repeated row. | The file report identifies 1 duplicate face and 3 non-manifold edges. |
| `mesh_capabilities`<a name="demo-mesh-capabilities"></a> | An agent needs to know which edits NumPy can run. | The catalog gives parameter definitions for its three edits, `clean`, `orient` and `remove_loose_geometry`. |
| `mesh_repair`<a name="demo-mesh-repair"></a> | A geometry file has 5 faces including a duplicate. Request cleanup. | The output file contains 4 faces and 0 duplicates. Its status is `needs_review`. |
| `mesh_session_open`<a name="demo-mesh-session-open"></a> | An NPZ file holds a tetrahedron with one face missing. | A new session starts at revision 0 with 3 faces and 3 open boundary edges. |
| `mesh_session_inspect`<a name="demo-mesh-session-inspect"></a> | The agent has the parent session ID and needs an edit budget. | The report shows revision 0, 3 open boundary edges and 8 attempts remaining. |
| `mesh_elements`<a name="demo-mesh-elements"></a> | The opening is visible, but the agent needs its vertex indices. | The boundary query returns one complete loop, ordered `[0, 2, 3]` for this fixture. |
| `mesh_apply`<a name="demo-mesh-apply"></a> | The Blender branch has 3 faces and 3 open edges. Run `fill_holes`. | The candidate has 4 faces and 0 open edges. [Run the MCP example](examples/repair_triangular_hole.py) |
| `mesh_apply_batch`<a name="demo-mesh-apply-batch"></a> | The restored shell is open at revision 4. Submit `fill_holes` and `orient` together. | Both edits commit in one revision (4 → 5). The open-edge count drops from 3 to 0. [See another batch on a hollow collar](#reconnect-a-hollow-collar) |
| `mesh_explore`<a name="demo-mesh-explore"></a> | The shell has been patched. Give the planner two decisions, `verify` and `request_review`. | The recorded run stops after 2 iterations with reason `request_review`. |

### Track versions and recover edits

| Tool | Before | After |
| --- | --- | --- |
| `mesh_branch`<a name="demo-mesh-branch"></a> | Only the parent holds the open shell at revision 0. | A child starts at revision 0 with the same geometry and a shared action budget. The parent remains available. |
| `mesh_compare`<a name="demo-mesh-compare"></a> | The parent and the patched branch each have their own inspection. | One comparison shows 3 open edges on the parent and 0 on the branch. Its geometric ranking favors the branch. |
| `mesh_restore`<a name="demo-mesh-restore"></a> | The child is closed at revision 2. Select its open revision 0. | Revision 3 restores the opening. The history retains the intervening repair. |
| `mesh_set_backend`<a name="demo-mesh-set-backend"></a> | The child uses NumPy at revision 0. Select Blender. | Blender reinspects the mesh at revision 1. The shared edit budget carries over. |
| `mesh_sessions_list`<a name="demo-mesh-sessions-list"></a> | A new client connects to the workspace after the fork. | Two entries identify the parent and child, their relationship and their current revisions. |
| `mesh_operation_status`<a name="demo-mesh-operation-status"></a> | Lookup of a fresh operation ID returns `unknown`. Submit a keyed edit. | Looking up the same ID now returns `completed` and the stored revision-2 response. [Recovery example](docs/operation-recovery.md) |

### Observe, verify and deliver

| Tool | Before | After |
| --- | --- | --- |
| `mesh_observe`<a name="demo-mesh-observe"></a> | The open shell has 3 boundary edges. Request a three-quarter view with defect overlays. | The 384 × 384 render highlights 3 polygons on the open shell. The same view after patching highlights 0. [Open shell](docs/images/tool-examples/open-shell-overlay.png) · [Patched shell](docs/images/tool-examples/patched-shell-overlay.png) |
| `mesh_verify`<a name="demo-mesh-verify"></a> | Closure is required. The parent is open and the patched branch looks closed. | The independent closure check fails on the parent (3 boundary edges) and passes on the branch (0). |
| `mesh_review`<a name="demo-mesh-review"></a> | Revision 2 has no recorded reviewer judgment. Submit approval with a note. | The decision is attached to revision 2. The geometry verdict keeps its previous value. |
| `mesh_finalize`<a name="demo-mesh-finalize"></a> | The fixed task requires a closed shell with 1 component. Finalize the patched branch. | Geometric verification passes. The delivery evidence still says `needs_review` because shape preservation was sampled. [How to read the verdict](docs/delivery.md) |
| `mesh_session_export`<a name="demo-mesh-session-export"></a> | The 4-face candidate is at revision 2. Approve a review export. | The new NPZ reopens with the same fingerprint. The export is marked `candidate_only`. |
| `mesh_export_trajectory`<a name="demo-mesh-export-trajectory"></a> | The parent, branch, edits and observation exist inside the workspace. | The ZIP contains 2 sessions, 10 events, 2 geometry snapshots and the observation PNG. |
| `mesh_benchmark`<a name="demo-mesh-benchmark"></a> | Run the `healthy_tetra` fixture on NumPy to check that valid geometry is preserved. | The fixture meets its expected behavior (1/1). The geometry verdict is `needs_review`. |

### Work with Blender scenes and builds

These examples use Blender 4.3.2 with a small test assembly, a pair of objects for attribute transfer and a temporary live bridge.

| Tool | Before | After |
| --- | --- | --- |
| `blender_import_asset`<a name="demo-blender-import-asset"></a> | The repaired hollow collar is a stand-alone OBJ. | A new .blend contains one mesh with 576 polygons. [Inspect the source OBJ](examples/meshes/repair-gallery/missing-collar/after.obj) |
| `blender_scene_info`<a name="demo-blender-scene-info"></a> | An assembly file is available, but the agent needs to identify its objects. | The report lists 5 mesh objects, including `ClosedCube` and `Cutter`. |
| `blender_open_object`<a name="demo-blender-open-object"></a> | In the assembly, select `ClosedCube`, a Blender mesh with 6 quad faces. | Its advanced session starts at revision 0 with 8 vertices and 12 triangles. |
| `blender_apply_candidate`<a name="demo-blender-apply-candidate"></a> | The assembly has 5 mesh objects. Write back a reviewed cube snapshot. | The new scene has 6 mesh objects, including both `ClosedCube` and `ClosedCube_Repaired`. |
| `blender_inspect_interactions`<a name="demo-blender-inspect-interactions"></a> | Two cube objects appear to overlap. Check the selected pair. | The report flags 1 object pair and 15 candidate triangle pairs for inspection. The intersections remain unverified. |
| `blender_combine_objects`<a name="demo-blender-combine-objects"></a> | Select the overlapping cubes as operands for a geometry-only boolean difference. | A new scene contains the cut mesh `Notched` with 9 polygons, alongside the original objects. |
| `blender_audit_attributes`<a name="demo-blender-audit-attributes"></a> | The caller needs the UV and material layout of `AttributeSource`. | The audit counts 6 UV charts on `SourceUV`, 12 UV-discontinuous manifold edges and 2 material slots. |
| `blender_transfer_attributes`<a name="demo-blender-transfer-attributes"></a> | The target has 0 UV layers and 0 material slots. Transfer them from the source. | The copy gains `SourceUV` and 2 material slots. All 96 corners map, the geometry is preserved and the result requests review. [Attribute guide](docs/attribute-audit.md) |
| `blender_live_result`<a name="demo-blender-live-result"></a> | The client has the request ID of a scene query submitted to a live bridge. | Looking up that ID recovers the original five-object scene result. |
| `mesh_build_from_code` (opt-in)<a name="demo-mesh-build-from-code"></a> | Enable `--allow-code-execution` and submit a trusted script that creates an assembly. | The build completes with a five-mesh .blend, a build ID and a source-code hash. |
| `mesh_builds_list`<a name="demo-mesh-builds-list"></a> | A fresh workspace lists 0 builds. Run the assembly build. | Listing again shows 1 completed build and its ID. |
| `mesh_read_build`<a name="demo-mesh-read-build"></a> | The caller knows the assembly build ID and needs the script that produced it. | The returned source matches all 1,886 characters of the submitted script. |

The advanced registry defines **28 geometry operations**. Agents pass an operation name such as `fill_patch` to `mesh_apply`. Backend support overlaps across NumPy (3), Blender (26) and the optional native runtime (8). Ask `mesh_capabilities` for the backend on your machine. [Geometry operation reference](docs/advanced-operations.md)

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
