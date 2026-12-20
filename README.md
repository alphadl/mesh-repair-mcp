# Mesh Repair MCP

<!-- mcp-name: io.github.alphadl/mesh-repair-mcp -->

[![PyPI](https://img.shields.io/pypi/v/mesh-repair-mcp?label=PyPI&logo=pypi&logoColor=white&color=2463A1)](https://pypi.org/project/mesh-repair-mcp/)
[![GitHub Releases](https://img.shields.io/github/v/release/alphadl/mesh-repair-mcp?label=GitHub&logo=github&color=334155)](https://github.com/alphadl/mesh-repair-mcp/releases/latest)
[![Official MCP Registry](https://img.shields.io/badge/MCP-Official%20Registry-16665B)](https://registry.modelcontextprotocol.io/?q=mesh-repair-mcp)
[![Glama](https://img.shields.io/badge/Glama-MCP%20server-6946B5)](https://glama.ai/mcp/servers/alphadl/mesh-repair-mcp)
[![MCPservers.org](https://img.shields.io/badge/MCPservers.org-374151)](https://mcpservers.org/servers/alphadl/mesh-repair-mcp)
[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-alphadl-mesh-repair-mcp-e6e7f68f/badge.svg)](https://www.tensorblock.co/mcp/servers/github-alphadl-mesh-repair-mcp-e6e7f68f)

**Would your CAD agent catch a hole 0.5 mm out of place?** All four sample plates are watertight. Only one matches the drawing. Check the exported STL locally, preview repairs on a copy and verify the saved file before delivery.

**[Try the browser demo](https://liamding.cc/mesh-repair-mcp/)** · **[Run in Google Colab](https://colab.research.google.com/github/alphadl/mesh-repair-mcp/blob/main/examples/plate_demo/quickstart.ipynb)** · [Hugging Face Space](https://huggingface.co/spaces/alphadl/mesh-repair-mcp) · [STL dataset](https://huggingface.co/datasets/alphadl/mesh-repair-plates) · [中文指南](docs/cad-zh.md) · [中文安装](https://liamding.cc/mesh-repair-mcp/install/?lang=zh)

| Use it in | Get started |
| --- | --- |
| Cursor or VS Code | **[Install in Cursor][cursor-install]** · **[Install in VS Code][vscode-install]** — review the command in your editor. |
| Codex | [Open Codex setup](https://liamding.cc/mesh-repair-mcp/install/#codex) to review a prefilled request or copy the terminal command. |
| Claude Code | [Copy the project command](https://liamding.cc/mesh-repair-mcp/install/#claude-code) and run it in your CAD folder. |
| Claude Desktop | [Download the .mcpb extension](https://liamding.cc/mesh-repair-mcp/install/mesh-repair-mcp.mcpb) and [choose your export folder](docs/desktop.md). |
| Python or terminal | [Install from PyPI](https://pypi.org/project/mesh-repair-mcp/) or [run the sample with uvx](#try-the-plate). |

[cursor-install]: https://cursor.com/install-mcp?name=mesh-repair-mcp&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyJtZXNoLXJlcGFpci1tY3BAMC4zLjEiLCItLWNhZCIsIi0td29ya3NwYWNlIiwifi8ubWVzaC1yZXBhaXItd29ya3NwYWNlIl19
[vscode-install]: https://vscode.dev/redirect/mcp/install?name=mesh-repair-mcp&config=%7B%22type%22%3A%22stdio%22%2C%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22mesh-repair-mcp%400.3.1%22%2C%22--cad%22%2C%22--workspace%22%2C%22~%2F.mesh-repair-workspace%22%5D%7D

Codex, Claude Code, Cursor and VS Code need [uv](https://docs.astral.sh/uv/getting-started/installation/) on your PATH. If an app link is blocked, [copy the settings](https://liamding.cc/mesh-repair-mcp/install/). For guided checks, choose the [Codex or Claude Code plugin](docs/plugins.md) instead.

![Illustrated CAD workflow. A plate has 40.50 mm hole spacing. Correcting the source parameter removes a 0.50 mm offset and the next STL check measures 40.00 mm.](docs/images/cad-plate.gif)

[15-second video](https://liamding.cc/mesh-repair-mcp/mesh-repair-cad.mp4) · [Offline demo and STLs](https://liamding.cc/mesh-repair-mcp/two-hole-plate-demo.zip) · [中文演示](https://liamding.cc/mesh-repair-mcp/?lang=zh) · [Client setup](docs/clients.md) · [build123d and OpenSCAD](examples/integrations/README.md) · [Blender gallery](#before-and-after) · [Tool reference](docs/tools.md)

## Try the plate

The browser demo and Hugging Face Space show recorded results. Switch from **Offset by 0.5 mm** to **As drawn** to see why the verdict changes. To run the actual checker without installing anything locally, open the [Colab notebook](https://colab.research.google.com/github/alphadl/mesh-repair-mcp/blob/main/examples/plate_demo/quickstart.ipynb) and choose **Runtime → Run all**. It generates the four plates in the cloud. No file upload is needed. You can also [build the demo offline](examples/plate_demo/README.md).

To run the same checks on your machine, use [uv](https://docs.astral.sh/uv/) and a fresh output directory.

```sh
uvx --from mesh-repair-mcp mesh-repair cad-demo --out plate-demo
```

The demo generates four local STLs and checks them against the same drawing. Expect one `ready` and three `failed` verdicts. Open `plate-demo/report.json` for the measurements. The illustration shows a source edit. The checker leaves CAD files unchanged.

| Export | What the checker finds |
| --- | --- |
| Nominal plate | Two Ø5 mm bores, 40 mm apart |
| Missing hole | One through-hole instead of two |
| Shifted hole | 40.5 mm spacing, 0.5 mm over target |
| Undersized hole | Ø4 mm on the right, 1 mm below target |

For your own file, install once in a Python 3.10+ environment. No Blender or API key is required for STL.

```sh
python -m pip install mesh-repair-mcp
mesh-repair doctor
mesh-repair check part.stl --json
```

For the demo drawing, run `mesh-repair check plate-demo/nominal.stl --contract plate-demo/plate.json --json`. For another part, change the requirements to match the drawing. The first bore check covers straight circular through-holes along Z on a single flat plate. Unsupported measurements can require review. [Limits and CI exit codes](docs/cad.md)

## Give an agent four CAD tools

Choose one [client setup](docs/clients.md) per project to avoid duplicate tools. For project-specific paths, use the [project installer from source](docs/clients.md#install-for-one-project-from-source).

Look for `mesh_check`, `mesh_fix`, `mesh_compare` and `mesh_deliver` in a new session. Try this prompt in the directory containing the demo.

> Resolve plate-demo/offset.stl and plate-demo/plate.json in this project to absolute paths. Read the JSON and pass it as acceptance to mesh_check with the absolute STL path. Report the actual spacing and identify which CAD parameter should change. Leave the file untouched.

For full editing, GLB or scene workflows, use the [complete MCP setup](#connect-an-mcp-client). The base CLI also previews plain triangle OBJ files. Advanced OBJ, PLY and GLB import use the optional `assets` extra.

## Run your first repair

With Python 3.10 or newer, install the published package and run the included demo. The geometry check uses NumPy and runs without Blender.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install mesh-repair-mcp
mesh-repair demo --out-dir first-repair
```

On Windows PowerShell, use `py -m venv .venv` and `.\.venv\Scripts\Activate.ps1` for the environment steps.

Open `first-repair/candidate.obj`. The tetrahedron looks much the same, but a duplicate triangle and an unused vertex are gone, and its four faces now point outward. In `first-repair/report.json`, non-manifold edges drop from **3 to 0**. The verdict is `needs_review` because this workflow leaves self-intersection unchecked. [Annotated before and after](docs/images/first-repair.svg)

To try your own STL or geometry-only triangle OBJ, give the run a fresh output directory. The input file stays in place.

```sh
mesh-repair run part.stl --out-dir part-review --save-candidate
```

**Need a checked STL for CAD?** Open a `solid` session with `mesh_session_open`, set your expected dimensions and tolerances in `acceptance`, then use `mesh_session_export` with a new `.stl` path. The server reloads the staged file and checks the actual rounded geometry before publishing it. [Read the STL checks and limits](docs/delivery.md#stl-import-and-export)

<a name="connect-a-blender-or-mesh-agent"></a>

## Connect an MCP client

Run this in the same environment as the demo. It prints the server command, arguments and absolute workspace path. For clients that use `mcpServers` JSON, copy the entry into your existing settings. For a client with a stdio setup form, enter the printed command and arguments there.

```sh
mesh-repair mcp-config --workspace first-repair/workspace
```

Reconnect your client and substitute the `session_id` from `first-repair/report.json` in this request.

> Inspect session `<session_id>`. Which defect counts changed? What still needs checking?

For a saved Blender scene, include the path to your Blender executable.

```sh
mesh-repair mcp-config --workspace mesh-work --blender /absolute/path/to/blender
```

If your client uses a setup form, copy the printed Blender environment setting as well. To repair one opening, select the object, inspect its boundary loops, patch the intended loop on a branch and compare with the original. The walkthrough includes the permissions and arguments for each call. [Cap one opening](docs/tools.md#cap-one-opening) · [Runnable MCP example](examples/repair_triangular_hole.py)

<a name="reproducible-cases"></a>

## Before and after

<a name="recover-a-missing-looking-patch-on-a-textured-avocado"></a>

![Two views of a textured avocado. A strip of the cut surface disappears when back faces are hidden. Correcting the triangle winding restores the strip.](docs/images/repair-gallery/asset-winding.png)

**A winding error on a textured mesh.** We reversed 88 triangles on Microsoft's Avocado model and rendered it with back-face culling. Correcting their winding brought the conflicting edges from 29 to 0. Writing the corrected indices back into this particular GLB reproduced the original file byte for byte. [Reproduce the case and see the model credit](docs/gallery.md#recover-a-missing-looking-patch-on-a-textured-avocado)

These three Blender fixtures isolate common repair decisions. Select an image for a closer look. The gallery includes the input and output OBJs, measurements and commands to reproduce them.

| Before / after | What changed |
| --- | --- |
| [<img src="docs/images/repair-gallery/missing-collar.png" width="420" alt="A missing band splits a hollow collar. Both walls are bridged and the bore stays open.">](docs/images/repair-gallery/missing-collar.png) | <a name="reconnect-a-hollow-collar"></a>**Bridge two walls.** On a hollow collar, joining the outer rim alone would leave the bore unfinished. Bridging both rims took the open-edge count from **96 to 0** and kept the through-hole. [Mesh pair](docs/gallery.md#reconnect-a-hollow-collar) |
| [<img src="docs/images/repair-gallery/detached-fragments.png" width="420" alt="Three small fragments sit beside a mounting tab. After repair only the tab remains.">](docs/images/repair-gallery/detached-fragments.png) | <a name="remove-three-loose-fragments-beside-a-mounting-tab"></a>**Remove loose pieces.** Dropping three known fragments left **1 of 4 components**. The mounting tab kept all 192 triangles, including its screw hole. [Mesh pair](docs/gallery.md#remove-three-loose-fragments-beside-a-mounting-tab) |
| [<img src="docs/images/repair-gallery/dented-panel.png" width="420" alt="A dented rectangular panel returns to the flat reference surface.">](docs/images/repair-gallery/dented-panel.png) | <a name="restore-a-dented-panel-to-its-reference-surface"></a>**Flatten a dent against a reference.** Projecting 47 vertices onto the undamaged panel reduced the deepest dent from **0.42 to 0 model units** and kept the triangle layout. [Mesh pair](docs/gallery.md#restore-a-dented-panel-to-its-reference-surface) |

[Reproduce the gallery](docs/gallery.md) · [Choose a runnable example](examples/README.md)

## Repair coverage

For a geometry-only STL or triangle OBJ with duplicate faces, unused vertices or inconsistent winding, start with the CLI demo workflow. For a cap, seam, boolean or local surface edit, use a Blender session and select the affected region. For textured assets, start from the scene object so you can inspect its materials, UV seams and the repaired copy together. [Operation guide](docs/advanced-operations.md) · [Blender attribute guide](docs/attribute-audit.md)

A closed mesh can still have the wrong shape. Set the checks you know, such as a target component count or [expected genus](docs/delivery.md#check-the-surface-topology). For supported plates, [declare the hole dimensions](docs/cad.md#express-the-design-requirements) in the contract. Check the coverage of each measurement before exporting. The Blender benchmark recorded the expected behavior on all 17 synthetic fixtures. Its actual geometry verdicts were **14 `needs_review` and 3 `failed`**. Success rates on real asset collections are unmeasured. [Fixture definitions](examples/advanced/benchmark_cases.json) · [Evaluate your own assets](docs/asset-evaluation.md)

## Project guide

Tried a real part? [Share an integration](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=integration.yml) or [report a failed check](https://github.com/alphadl/mesh-repair-mcp/issues/new/choose) with a synthetic example. Keep proprietary geometry and personal paths private.

- [Documentation](docs/README.md) covers the Python API, Blender integration, verification and migration.
- [Contributing](CONTRIBUTING.md) explains how to run the tests and report a reproducible mesh defect.
- [MIT license](LICENSE) and [project provenance](PROVENANCE.md) cover the code and the example asset credits.

## MCP tools

The server exposes **46 tools** by default. A 47th, `mesh_build_from_code`, runs trusted Blender Python when explicitly enabled. Each row gives a worked example and the resulting mesh, measurement, file or session record.

Use `mesh-repair tools --list` to find a tool in the terminal, or `mesh-repair tools` for the full JSON schemas. A tool can accept several geometry operations. For example, `mesh_apply` can run `fill_patch` on Blender. The advanced backends register 28 distinct operations in total. [Tool arguments](docs/tools.md) · [Geometry operations by backend](docs/advanced-operations.md)

[Preview an edit](#preview-accept-and-undo-an-edit) · [Repair a mesh](#inspect-a-file-or-repair-a-mesh-in-a-session) · [Compare versions](#branch-compare-and-recover-work) · [Verify and export](#render-verify-and-export-a-candidate) · [Blender scenes](#work-with-blender-scenes-attributes-and-builds)

### Check a CAD export

| Tool | Before | After |
| --- | --- | --- |
| `mesh_check`<a id="demo-mesh-check" name="user-content-demo-mesh-check"></a> | A closed plate requires 40 mm spacing. | The exported STL measures 40.5 mm. The hole check fails and the file is unchanged. |
| `mesh_fix`<a id="demo-mesh-fix" name="user-content-demo-mesh-fix"></a> | A solid has a reversed face. | A cleanup and orientation attempt creates a candidate branch with its own verdict. Keep both IDs for `mesh_compare`. |
| `mesh_deliver`<a id="demo-mesh-deliver" name="user-content-demo-mesh-deliver"></a> | A corrected candidate has a ready verdict. | Export the reviewed version to a fresh STL path and read the decoded fingerprint. |

<a name="preview-and-approve-an-edit"></a>

### Preview, accept and undo an edit

The mesh examples use the [duplicate-face fixture](examples/meshes/inverted-tetrahedron.obj). The Blender example uses a saved part with UVs and two materials. [Reproduce the fixtures](examples/cases.py)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_open`<a id="demo-mesh-open" name="user-content-demo-mesh-open"></a> | A local OBJ contains 5 vertices and 5 triangles. | The returned session ID opens the baseline at revision 0. |
| `mesh_inspect`<a id="demo-mesh-inspect" name="user-content-demo-mesh-inspect"></a> | The mesh looks like a closed tetrahedron. | The report identifies 1 duplicate triangle and 3 non-manifold edges. |
| `mesh_propose`<a id="demo-mesh-propose" name="user-content-demo-mesh-propose"></a> | The committed mesh has 5 triangles. Preview `clean`. | The candidate has 4 vertices and 4 triangles. Revision 0 still has all 5 triangles. [See the edit](docs/images/first-repair.svg) |
| `mesh_reject`<a id="demo-mesh-reject" name="user-content-demo-mesh-reject"></a> | A cleanup proposal is pending. | The rejection is recorded. Revision 0 retains its original geometry fingerprint. |
| `mesh_accept`<a id="demo-mesh-accept" name="user-content-demo-mesh-accept"></a> | A fresh cleanup proposal is pending on revision 0. | Revision 1 contains 4 triangles and 0 duplicates. |
| `mesh_export`<a id="demo-mesh-export" name="user-content-demo-mesh-export"></a> | The accepted revision is in the workspace. Approve a review copy. | Reopening the new OBJ yields the same geometry fingerprint as revision 1. |
| `mesh_undo`<a id="demo-mesh-undo" name="user-content-demo-mesh-undo"></a> | Revision 1 contains the cleaned mesh. | Revision 2 restores all 5 original triangles and their original fingerprint. |
| `mesh_trace`<a id="demo-mesh-trace" name="user-content-demo-mesh-trace"></a> | A second client opens the session after undo. | The history shows `open → propose → reject → propose → accept → undo`. |
| `blender_open`<a id="demo-blender-open" name="user-content-demo-blender-open"></a> | A saved scene contains a mesh named `Inspection part`. | The selected object has a preview session at revision 0. Inspection finds 1 inward-facing shell. |
| `blender_copy`<a id="demo-blender-copy" name="user-content-demo-blender-copy"></a> | The original part faces inward. Its reviewed candidate faces outward. | The new .blend contains both objects, with 1 and 0 inward-facing shells respectively. The copy keeps the UV layer and both material slots. |


<a name="inspect-and-repair-a-mesh"></a>

### Inspect a file or repair a mesh in a session

The one-shot examples use a mesh with a duplicate face. The session examples follow a three-sided tetrahedral shell through branching, patching and review.

| Tool | Before | After |
| --- | --- | --- |
| `mesh_file_inspect`<a id="demo-mesh-file-inspect" name="user-content-demo-mesh-file-inspect"></a> | A NumPy input has 5 triangle rows, including one repeated row. | The file report identifies 1 duplicate face and 3 non-manifold edges. |
| `mesh_capabilities`<a id="demo-mesh-capabilities" name="user-content-demo-mesh-capabilities"></a> | An agent needs to know which edits NumPy can run. | The catalog gives parameter definitions for its three edits, `clean`, `orient` and `remove_loose_geometry`. |
| `mesh_repair`<a id="demo-mesh-repair" name="user-content-demo-mesh-repair"></a> | A geometry file has 5 faces including a duplicate. Request cleanup. | The output file contains 4 faces and 0 duplicates. Its status is `needs_review`. |
| `mesh_session_open`<a id="demo-mesh-session-open" name="user-content-demo-mesh-session-open"></a> | An NPZ file holds a tetrahedron with one face missing. | A new session starts at revision 0 with 3 faces and 3 open boundary edges. |
| `mesh_session_inspect`<a id="demo-mesh-session-inspect" name="user-content-demo-mesh-session-inspect"></a> | The agent has the parent session ID and needs an edit budget. | The report shows revision 0, 3 open boundary edges and 8 attempts remaining. |
| `mesh_elements`<a id="demo-mesh-elements" name="user-content-demo-mesh-elements"></a> | The opening is visible, but the agent needs its vertex indices. | The boundary query returns one complete loop, ordered `[0, 2, 3]` for this fixture. |
| `mesh_apply`<a id="demo-mesh-apply" name="user-content-demo-mesh-apply"></a> | The Blender branch has 3 faces and 3 open edges. Run `fill_holes`. | The candidate has 4 faces and 0 open edges. [Run the MCP example](examples/repair_triangular_hole.py) |
| `mesh_apply_batch`<a id="demo-mesh-apply-batch" name="user-content-demo-mesh-apply-batch"></a> | The restored shell is open at revision 4. Submit `fill_holes` and `orient` together. | Both edits commit in one revision (4 → 5). The open-edge count drops from 3 to 0. [See another batch on a hollow collar](#reconnect-a-hollow-collar) |
| `mesh_explore`<a id="demo-mesh-explore" name="user-content-demo-mesh-explore"></a> | The shell has been patched. Give the planner two decisions, `verify` and `request_review`. | The recorded run stops after 2 iterations with reason `request_review`. |


<a name="track-versions-and-recover-edits"></a>

### Branch, compare and recover work

| Tool | Before | After |
| --- | --- | --- |
| `mesh_branch`<a id="demo-mesh-branch" name="user-content-demo-mesh-branch"></a> | Only the parent holds the open shell at revision 0. | A child starts at revision 0 with the same geometry and a shared action budget. The parent remains available. |
| `mesh_compare`<a id="demo-mesh-compare" name="user-content-demo-mesh-compare"></a> | The parent and the patched branch each have their own inspection. | One comparison shows 3 open edges on the parent and 0 on the branch. Its geometric ranking favors the branch. |
| `mesh_restore`<a id="demo-mesh-restore" name="user-content-demo-mesh-restore"></a> | The child is closed at revision 2. Select its open revision 0. | Revision 3 restores the opening. The history retains the intervening repair. |
| `mesh_set_backend`<a id="demo-mesh-set-backend" name="user-content-demo-mesh-set-backend"></a> | The child uses NumPy at revision 0. Select Blender. | Blender reinspects the mesh at revision 1. The shared edit budget carries over. |
| `mesh_sessions_list`<a id="demo-mesh-sessions-list" name="user-content-demo-mesh-sessions-list"></a> | A new client connects to the workspace after the fork. | Two entries identify the parent and child, their relationship and their current revisions. |
| `mesh_operation_status`<a id="demo-mesh-operation-status" name="user-content-demo-mesh-operation-status"></a> | Lookup of a fresh operation ID returns `unknown`. Submit a keyed edit. | Looking up the same ID now returns `completed` and the stored revision-2 response. [Recovery example](docs/operation-recovery.md) |


<a name="observe-verify-and-deliver"></a>

### Render, verify and export a candidate

| Tool | Before | After |
| --- | --- | --- |
| `mesh_observe`<a id="demo-mesh-observe" name="user-content-demo-mesh-observe"></a> | The open shell has 3 boundary edges. A three-quarter view highlights 3 polygons.<br>[<img src="docs/images/tool-examples/open-shell-overlay.png" width="135" alt="Open shell with three polygons highlighted">](docs/images/tool-examples/open-shell-overlay.png) | After patching, the same camera and overlay highlight 0 polygons.<br>[<img src="docs/images/tool-examples/patched-shell-overlay.png" width="135" alt="Patched shell with no highlighted polygons">](docs/images/tool-examples/patched-shell-overlay.png) |
| `mesh_verify`<a id="demo-mesh-verify" name="user-content-demo-mesh-verify"></a> | A closed collar must retain one through-bore. Set `options: {"require_closed": true, "expected_components": 1, "expected_genus": 1}`. | Bridging both walls gives genus 1. Capping the inner rims separately gives genus 0 and fails the genus check despite having no open edges. |
| `mesh_review`<a id="demo-mesh-review" name="user-content-demo-mesh-review"></a> | Revision 2 has no recorded reviewer judgment. Submit approval with a note. | The decision is attached to revision 2. The geometry verdict keeps its previous value. |
| `mesh_finalize`<a id="demo-mesh-finalize" name="user-content-demo-mesh-finalize"></a> | The fixed task requires a closed shell with 1 component. Finalize the patched branch. | Geometric verification passes. The delivery evidence still says `needs_review` because shape preservation was sampled. [How to read the verdict](docs/delivery.md) |
| `mesh_session_export`<a id="demo-mesh-session-export" name="user-content-demo-mesh-session-export"></a> | The 4-face candidate is at revision 2. Approve a review export. | The new NPZ reopens with the same fingerprint. The export is marked `candidate_only`. |
| `mesh_export_trajectory`<a id="demo-mesh-export-trajectory" name="user-content-demo-mesh-export-trajectory"></a> | The parent, branch, edits and observation exist inside the workspace. | The ZIP contains 2 sessions, 10 events, 2 geometry snapshots and the observation PNG. |
| `mesh_benchmark`<a id="demo-mesh-benchmark" name="user-content-demo-mesh-benchmark"></a> | Run the `healthy_tetra` fixture on NumPy to check that valid geometry is preserved. | The fixture meets its expected behavior (1/1). The geometry verdict is `needs_review`. |


<a name="work-with-blender-scenes-and-builds"></a>

### Work with Blender scenes, attributes and builds

These examples use Blender 4.3.2 with a small test assembly, a pair of objects for attribute transfer and a temporary live bridge.

| Tool | Before | After |
| --- | --- | --- |
| `blender_import_asset`<a id="demo-blender-import-asset" name="user-content-demo-blender-import-asset"></a> | The repaired hollow collar is a stand-alone OBJ. | A new .blend contains one mesh with 576 polygons. [Inspect the source OBJ](examples/meshes/repair-gallery/missing-collar/after.obj) |
| `blender_scene_info`<a id="demo-blender-scene-info" name="user-content-demo-blender-scene-info"></a> | An assembly file is available, but the agent needs to identify its objects. | The report lists 5 mesh objects, including `ClosedCube` and `Cutter`. |
| `blender_open_object`<a id="demo-blender-open-object" name="user-content-demo-blender-open-object"></a> | In the assembly, select `ClosedCube`, a Blender mesh with 6 quad faces. | Its advanced session starts at revision 0 with 8 vertices and 12 triangles. |
| `blender_apply_candidate`<a id="demo-blender-apply-candidate" name="user-content-demo-blender-apply-candidate"></a> | The assembly has 5 mesh objects. Write back a reviewed cube snapshot. | The new scene has 6 mesh objects, including both `ClosedCube` and `ClosedCube_Repaired`. |
| `blender_inspect_interactions`<a id="demo-blender-inspect-interactions" name="user-content-demo-blender-inspect-interactions"></a> | Two cube objects appear to overlap. Check the selected pair. | The report flags 1 object pair and 15 candidate triangle pairs for inspection. The intersections remain unverified. |
| `blender_combine_objects`<a id="demo-blender-combine-objects" name="user-content-demo-blender-combine-objects"></a> | Select the overlapping cubes as operands for a geometry-only boolean difference. | A new scene contains the cut mesh `Notched` with 9 polygons, alongside the original objects. |
| `blender_audit_attributes`<a id="demo-blender-audit-attributes" name="user-content-demo-blender-audit-attributes"></a> | Check the UV and material layout of `AttributeSource`. | The audit counts 6 UV charts on `SourceUV`, 12 UV-discontinuous manifold edges and 2 material slots. |
| `blender_transfer_attributes`<a id="demo-blender-transfer-attributes" name="user-content-demo-blender-transfer-attributes"></a> | The target has 0 UV layers and 0 material slots. Transfer them from the source. | The copy gains `SourceUV` and 2 material slots. All 96 corners map, the geometry is preserved and the result requests review. [Attribute guide](docs/attribute-audit.md) |
| `blender_live_result`<a id="demo-blender-live-result" name="user-content-demo-blender-live-result"></a> | The client has the request ID of a scene query submitted to a live bridge. | Looking up that ID recovers the original five-object scene result. |
| `mesh_build_from_code` (opt-in)<a id="demo-mesh-build-from-code" name="user-content-demo-mesh-build-from-code"></a> | Enable `--allow-code-execution` and submit a trusted script that creates an assembly. | The build completes with a five-mesh .blend, a build ID and a source-code hash. |
| `mesh_builds_list`<a id="demo-mesh-builds-list" name="user-content-demo-mesh-builds-list"></a> | A fresh workspace lists 0 builds. Run the assembly build. | Listing again shows 1 completed build and its ID. |
| `mesh_read_build`<a id="demo-mesh-read-build" name="user-content-demo-mesh-read-build"></a> | Retrieve the script for a known assembly build ID. | The returned source matches all 1,886 characters of the submitted script. |
