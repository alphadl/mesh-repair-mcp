# Illustrated MCP tool examples

The full server exposes **48 tools**. A 49th, `mesh_build_from_code`, runs trusted Blender Python when explicitly enabled. Expand any tool for an illustrated example and its before and after values. These diagrams explain the call. For measured model pairs and runnable recipes, see the [3D gallery guide](visual-guide.md).

Use `mesh-repair tools --list` to find a tool in the terminal, or `mesh-repair tools` for the full JSON schemas. A tool can accept several geometry operations. For example, `mesh_apply` can run `fill_patch` on Blender. The advanced backends register 28 distinct operations in total. [Tool arguments](tools.md) · [Geometry operations by backend](advanced-operations.md)

[Inspect a GLB](#inspect-a-static-glb) · [Check an export](#check-a-cad-export) · [Preview an edit](#preview-accept-and-undo-an-edit) · [Repair a mesh](#inspect-a-file-or-repair-a-mesh-in-a-session) · [Compare versions](#branch-compare-and-recover-work) · [Verify and export](#render-verify-and-export-a-candidate) · [Blender scenes](#work-with-blender-scenes-attributes-and-builds)

## Inspect a static GLB

For a review copy, a GLB or Full client can send the following request with actual absolute paths.

```json
{"name":"mesh_glb_audit","arguments":{"input_path":"/project/model.glb","out_dir":"/project/glb-review","review":true}}
```

When a candidate is available, open its report and check `candidate.removed_zero_area`, `candidate.removed_duplicates` and `candidate.residual_risks`. Preserve the source when there is no copy. For a closed-solid requirement, start a separate strict check in a new directory.

Use `mesh_glb_audit` in GLB mode or Full. For the closed geometry check, set `strict` to `true` and read `delivery_status`. A scoped index check can pass even when two shells intersect. [Verification scope](glb.md#require-closed-geometry-in-automation)

<details>
<summary><code>mesh_glb_audit</code> · Compare two views of the same GLB before welding</summary>

![An elephant mesh has 115,504 boundary edges. Grouping exact positions removes the apparent boundary and reveals 648 edges shared by more than two faces.](images/tool-examples/mesh_glb_audit.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_glb_audit`<a id="demo-mesh-glb-audit" name="user-content-demo-mesh-glb-audit"></a> | In the [TRELLIS.2 elephant](../benchmarks/generated/results.json#L5), 115,504 edges have a single incident face. | Grouping exact positions leaves no boundary edges but exposes 648 edges with more than two faces. Review these regions in the [offline report](glb.md) before considering any weld. |

</details>

## Check a CAD export

<details>
<summary><code>mesh_auto_repair</code> · Repair a copy, reopen it and write an offline report</summary>

![A five-face mesh with a repeated triangle becomes four faces. The copy is verified and the source stays intact.](images/tool-examples/mesh_auto_repair.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_auto_repair`<a id="demo-mesh-auto-repair" name="user-content-demo-mesh-auto-repair"></a> | The [test OBJ](../examples/meshes/inverted-tetrahedron.obj) has 5 triangles, an unused vertex and inward winding. | The reopened copy has 4 outward triangles. The HTML report distinguishes geometry checks from drawing requirements. |

</details>

<details open>
<summary><code>mesh_check</code> · Check the distance between two holes</summary>

![DRAWING 40.00 mm Required spacing → EXPORTED STL 40.50 mm 0.50 mm over target · check fails](images/tool-examples/mesh_check.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_check`<a id="demo-mesh-check" name="user-content-demo-mesh-check"></a> | A closed plate requires 40 mm spacing. | The exported STL measures 40.5 mm. The hole check fails and the file is unchanged. |

[Related 3D example · Correct the hole spacing](https://liamding.cc/mesh-repair-mcp/gallery/#plate-spacing)

</details>

<details>
<summary><code>mesh_fix</code> · Try a repair on a separate branch</summary>

![ORIGINAL SOLID Reversed face Winding conflict Keep the original session → CLEANUP AND ORIENTATION Original ID Candidate ID Compare both sessions](images/tool-examples/mesh_fix.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_fix`<a id="demo-mesh-fix" name="user-content-demo-mesh-fix"></a> | A solid has a reversed face. | A cleanup and orientation attempt creates a candidate branch with its own verdict. Keep both IDs for `mesh_compare`. |

[Related 3D example · Reorient the rotor blades](https://liamding.cc/mesh-repair-mcp/gallery/#propeller-winding)

</details>

<details>
<summary><code>mesh_deliver</code> · Write and recheck an approved STL</summary>

![READY CANDIDATE Reviewed Version selected Choose a fresh STL path → SAVED OUTPUT STL Read back Decoded fingerprint Check the stored geometry](images/tool-examples/mesh_deliver.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_deliver`<a id="demo-mesh-deliver" name="user-content-demo-mesh-deliver"></a> | A corrected candidate has a ready verdict. | Export the reviewed version to a fresh STL path and read the decoded fingerprint. |

</details>

<a name="preview-and-approve-an-edit"></a>

## Preview, accept and undo an edit

The mesh examples use the [duplicate-face fixture](../examples/meshes/inverted-tetrahedron.obj). The Blender example uses a saved part with UVs and two materials. [Reproduce the fixtures](../examples/cases.py)

<details>
<summary><code>mesh_open</code> · Start a session from an OBJ</summary>

![LOCAL MESH OBJ 5 vertices 5 triangles Read the original geometry → NEW SESSION r0 Baseline Session ID issued Inspect before editing](images/tool-examples/mesh_open.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_open`<a id="demo-mesh-open" name="user-content-demo-mesh-open"></a> | A local OBJ contains 5 vertices and 5 triangles. | The returned session ID opens the baseline at revision 0. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_inspect</code> · Find a repeated face and non-manifold edges</summary>

![CLOSED SILHOUETTE Tetrahedron → INDEXED TOPOLOGY 1 duplicate 3 non-manifold edges Hatching marks the repeated face](images/tool-examples/mesh_inspect.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_inspect`<a id="demo-mesh-inspect" name="user-content-demo-mesh-inspect"></a> | The mesh looks like a closed tetrahedron. | The report identifies 1 duplicate triangle and 3 non-manifold edges. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_propose</code> · Preview a cleanup without committing it</summary>

![COMMITTED · REVISION 0 5 vertices · 5 triangles → CLEANUP PREVIEW 4 vertices · 4 triangles](images/tool-examples/mesh_propose.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_propose`<a id="demo-mesh-propose" name="user-content-demo-mesh-propose"></a> | The committed mesh has 5 triangles. Preview `clean`. | The candidate has 4 vertices and 4 triangles. Revision 0 still has all 5 triangles. [See the edit](images/first-repair.svg) |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_reject</code> · Discard a pending change</summary>

![PENDING CLEANUP Baseline Preview No change committed → PREVIEW DISCARDED r0 Baseline Same fingerprint Original 5 triangles retained](images/tool-examples/mesh_reject.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_reject`<a id="demo-mesh-reject" name="user-content-demo-mesh-reject"></a> | A cleanup proposal is pending. | The rejection is recorded. Revision 0 retains its original geometry fingerprint. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_accept</code> · Commit a reviewed candidate</summary>

![FRESH PROPOSAL r0 Pending Clean up the mesh 5 committed triangles → ACCEPTED r1 4 triangles 0 duplicates Review still required](images/tool-examples/mesh_accept.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_accept`<a id="demo-mesh-accept" name="user-content-demo-mesh-accept"></a> | A fresh cleanup proposal is pending on revision 0. | Revision 1 contains 4 triangles and 0 duplicates. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_export</code> · Check the saved copy against the accepted revision</summary>

![APPROVED REVIEW COPY r1 Workspace 4 triangles Save to a new path → REOPENED OBJ OBJ Match Same fingerprint Review copy of revision 1](images/tool-examples/mesh_export.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_export`<a id="demo-mesh-export" name="user-content-demo-mesh-export"></a> | The accepted revision is in the workspace. Approve a review copy. | Reopening the new OBJ yields the same geometry fingerprint as revision 1. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_undo</code> · Recover the original triangles</summary>

![CLEANED · REVISION 1 4 triangles → RESTORED · REVISION 2 5 triangles · original fingerprint](images/tool-examples/mesh_undo.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_undo`<a id="demo-mesh-undo" name="user-content-demo-mesh-undo"></a> | Revision 1 contains the cleaned mesh. | Revision 2 restores all 5 original triangles and their original fingerprint. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>mesh_trace</code> · Read the edit history from another client</summary>

![ANOTHER CLIENT r2 Reconnected After undo Read the session history → RECORDED DECISIONS 1 Open 2 Propose 3 Reject 4 Propose 5 Accept 6 Undo 6 events in order](images/tool-examples/mesh_trace.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_trace`<a id="demo-mesh-trace" name="user-content-demo-mesh-trace"></a> | A second client opens the session after undo. | The history shows `open → propose → reject → propose → accept → undo`. |

[Related 3D example · Preview a cleanup](https://liamding.cc/mesh-repair-mcp/gallery/#preview-clean)

</details>

<details>
<summary><code>blender_open</code> · Select a mesh from a saved scene</summary>

![SAVED SCENE .blend Inspection part Selected object Read the named mesh → PREVIEW · REVISION 0 1 inward-facing shell](images/tool-examples/blender_open.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_open`<a id="demo-blender-open" name="user-content-demo-blender-open"></a> | A saved scene contains a mesh named `Inspection part`. | The selected object has a preview session at revision 0. Inspection finds 1 inward-facing shell. |

</details>

<details>
<summary><code>blender_copy</code> · Keep the original and add an edited copy</summary>

![ORIGINAL OBJECT 1 inward-facing shell → NEW BLENDER SCENE Original + corrected copy · UV kept](images/tool-examples/blender_copy.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_copy`<a id="demo-blender-copy" name="user-content-demo-blender-copy"></a> | The original part faces inward. Its reviewed candidate faces outward. | The new .blend contains both objects, with 1 and 0 inward-facing shells respectively. The copy keeps the UV layer and both material slots. |

</details>

<a name="inspect-and-repair-a-mesh"></a>

## Inspect a file or repair a mesh in a session

The one-shot examples use a mesh with a duplicate face. The session examples follow a three-sided tetrahedral shell through branching, patching and review.

<details>
<summary><code>mesh_file_inspect</code> · Inspect the triangle array on disk</summary>

![NUMPY TRIANGLE INDICES 0 1 2 0 3 1 0 2 3 1 3 2 0 1 2 5 rows · 1 repeated triangle → FILE REPORT 1 duplicate 3 non-manifold edges No input changes](images/tool-examples/mesh_file_inspect.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_file_inspect`<a id="demo-mesh-file-inspect" name="user-content-demo-mesh-file-inspect"></a> | A NumPy input has 5 triangle rows, including one repeated row. | The file report identifies 1 duplicate face and 3 non-manifold edges. |

</details>

<details>
<summary><code>mesh_capabilities</code> · List available edits for a backend</summary>

![SELECTED BACKEND NumPy Which edits can run? Request operation schemas → AVAILABLE OPERATIONS clean orient remove_loose_geometry 3 parameter definitions](images/tool-examples/mesh_capabilities.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_capabilities`<a id="demo-mesh-capabilities" name="user-content-demo-mesh-capabilities"></a> | An agent needs to know which edits NumPy can run. | The catalog gives parameter definitions for its three edits, `clean`, `orient` and `remove_loose_geometry`. |

</details>

<details>
<summary><code>mesh_repair</code> · Run cleanup in one call</summary>

![INPUT FILE 5 faces · 1 duplicate → CLEANUP OUTPUT 4 faces · 0 duplicates · needs_review](images/tool-examples/mesh_repair.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_repair`<a id="demo-mesh-repair" name="user-content-demo-mesh-repair"></a> | A geometry file has 5 faces including a duplicate. Request cleanup. | The output file contains 4 faces and 0 duplicates. Its status is `needs_review`. |

[Related 3D example · Deduplicate heat sink fins](https://liamding.cc/mesh-repair-mcp/gallery/#duplicated-fins)

</details>

<details>
<summary><code>mesh_session_open</code> · Open a shell with a missing face</summary>

![LOCAL NPZ NPZ 3 faces One triangle missing Open the tetrahedral shell → BASELINE · REVISION 0 3 boundary edges](images/tool-examples/mesh_session_open.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_session_open`<a id="demo-mesh-session-open" name="user-content-demo-mesh-session-open"></a> | An NPZ file holds a tetrahedron with one face missing. | A new session starts at revision 0 with 3 faces and 3 open boundary edges. |

</details>

<details>
<summary><code>mesh_session_inspect</code> · Check the current revision and policy</summary>

![PARENT SESSION Revision 0 3 open edges Check the remaining budget → AVAILABLE EDITS 8 attempts left No operation consumed](images/tool-examples/mesh_session_inspect.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_session_inspect`<a id="demo-mesh-session-inspect" name="user-content-demo-mesh-session-inspect"></a> | The agent has the parent session ID and needs an edit budget. | The report shows revision 0, 3 open boundary edges and 8 attempts remaining. |

</details>

<details>
<summary><code>mesh_elements</code> · Find the indices around an opening</summary>

![BOUNDARY QUERY One triangular opening → VERTEX INDICES 0 2 3 Ordered loop \[0, 2, 3\]](images/tool-examples/mesh_elements.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_elements`<a id="demo-mesh-elements" name="user-content-demo-mesh-elements"></a> | The opening is visible, but the agent needs its vertex indices. | The boundary query returns one complete loop, ordered `[0, 2, 3]` for this fixture. |

</details>

<details>
<summary><code>mesh_apply</code> · Patch a selected hole</summary>

![OPEN SHELL 3 faces · 3 open edges → FILL HOLES 4 faces · 0 open edges](images/tool-examples/mesh_apply.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_apply`<a id="demo-mesh-apply" name="user-content-demo-mesh-apply"></a> | The Blender branch has 3 faces and 3 open edges. Run `fill_holes`. | The candidate has 4 faces and 0 open edges. [Run the MCP example](../examples/repair_triangular_hole.py) |

[Related 3D example · Patch an octagonal rim](https://liamding.cc/mesh-repair-mcp/gallery/#fill-patch) · [All 28 operations](visual-guide.md)

</details>

<details>
<summary><code>mesh_apply_batch</code> · Apply two edits in one revision</summary>

![REVISION 4 Restored shell 3 open edges Batch two edits → REVISION 5 1 Fill holes 2 Orient 3 Commit 1 revision · 0 open edges](images/tool-examples/mesh_apply_batch.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_apply_batch`<a id="demo-mesh-apply-batch" name="user-content-demo-mesh-apply-batch"></a> | The restored shell is open at revision 4. Submit `fill_holes` and `orient` together. | Both edits commit in one revision (4 → 5). The open-edge count drops from 3 to 0. [See another batch on a hollow collar](../README.md#reconnect-a-hollow-collar) |

[Related 3D example · Reconnect a hollow collar](https://liamding.cc/mesh-repair-mcp/gallery/#missing-collar)

</details>

<details>
<summary><code>mesh_explore</code> · Stop a repair plan for review</summary>

![PATCHED SHELL Planner Two decisions Evaluate the candidate → RECORDED RUN 1 Verify 2 Review Stopped at request_review](images/tool-examples/mesh_explore.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_explore`<a id="demo-mesh-explore" name="user-content-demo-mesh-explore"></a> | The shell has been patched. Give the planner two decisions, `verify` and `request_review`. | The recorded run stops after 2 iterations with reason `request_review`. |

</details>

<a name="track-versions-and-recover-edits"></a>

## Branch, compare and recover work

<details>
<summary><code>mesh_branch</code> · Keep the parent intact while testing changes</summary>

![ONLY PARENT Revision 0 Open shell Preserve this state → FORKED SESSIONS Parent · r0 Child · r0 Same mesh · shared budget](images/tool-examples/mesh_branch.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_branch`<a id="demo-mesh-branch" name="user-content-demo-mesh-branch"></a> | Only the parent holds the open shell at revision 0. | A child starts at revision 0 with the same geometry and a shared action budget. The parent remains available. |

</details>

<details>
<summary><code>mesh_compare</code> · Compare a branch with its parent</summary>

![PARENT INSPECTION 3 open edges → PATCHED BRANCH 0 open edges · ranked higher](images/tool-examples/mesh_compare.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_compare`<a id="demo-mesh-compare" name="user-content-demo-mesh-compare"></a> | The parent and the patched branch each have their own inspection. | One comparison shows 3 open edges on the parent and 0 on the branch. Its geometric ranking favors the branch. |

Pass both the parent and the branch in `session_ids`. Each ID must be distinct, even if the two branches contain identical geometry. A repeated ID is rejected without recording new delivery evidence.

</details>

<details>
<summary><code>mesh_restore</code> · Return to an earlier revision</summary>

![CHILD · REVISION 2 Closed Select revision 0 Return to the earlier opening → CHILD · REVISION 3 Open again History retained Revision 2 is still recorded](images/tool-examples/mesh_restore.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_restore`<a id="demo-mesh-restore" name="user-content-demo-mesh-restore"></a> | The child is closed at revision 2. Select its open revision 0. | Revision 3 restores the opening. The history retains the intervening repair. |

</details>

<details>
<summary><code>mesh_set_backend</code> · Move the branch to Blender</summary>

![NUMPY r0 Child session Existing edit budget Switch the geometry backend → BLENDER r1 Reinspected Budget carried over Same session](images/tool-examples/mesh_set_backend.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_set_backend`<a id="demo-mesh-set-backend" name="user-content-demo-mesh-set-backend"></a> | The child uses NumPy at revision 0. Select Blender. | Blender reinspects the mesh at revision 1. The shared edit budget carries over. |

</details>

<details>
<summary><code>mesh_sessions_list</code> · Find saved sessions from another client</summary>

![RECONNECTED CLIENT ID Workspace Read session records Find the fork → SESSION LINEAGE Parent Child 2 entries · revisions included](images/tool-examples/mesh_sessions_list.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_sessions_list`<a id="demo-mesh-sessions-list" name="user-content-demo-mesh-sessions-list"></a> | A new client connects to the workspace after the fork. | Two entries identify the parent and child, their relationship and their current revisions. |

</details>

<details>
<summary><code>mesh_operation_status</code> · Look up an operation by ID</summary>

![NEW OPERATION ID ? Unknown No stored response Submit the keyed edit → SAME OPERATION ID r2 Completed Response recovered No duplicate edit](images/tool-examples/mesh_operation_status.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_operation_status`<a id="demo-mesh-operation-status" name="user-content-demo-mesh-operation-status"></a> | Lookup of a fresh operation ID returns `unknown`. Submit a keyed edit. | Looking up the same ID now returns `completed` and the stored revision-2 response. [Recovery example](operation-recovery.md) |

</details>

<a name="observe-verify-and-deliver"></a>

## Render, verify and export a candidate

<details>
<summary><code>mesh_observe</code> · See the open edges disappear in a real render</summary>

![BEFORE PATCHING 3 highlighted polygons → MATCHED CAMERA 0 highlighted polygons](images/tool-examples/mesh_observe.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_observe`<a id="demo-mesh-observe" name="user-content-demo-mesh-observe"></a> | The open shell has 3 boundary edges. A three-quarter view highlights 3 polygons.<br>[<img src="images/tool-examples/open-shell-overlay.png" width="135" alt="Open shell with three polygons highlighted">](images/tool-examples/open-shell-overlay.png) | After patching, the same camera and overlay highlight 0 polygons.<br>[<img src="images/tool-examples/patched-shell-overlay.png" width="135" alt="Patched shell with no highlighted polygons">](images/tool-examples/patched-shell-overlay.png) |

[Render the open and patched shell from the same camera](../examples/repair_triangular_hole.py)

</details>

<details>
<summary><code>mesh_verify</code> · Check that a through-bore survived</summary>

![INNER RIMS CAPPED Closed · genus 0 · fails → BOTH WALLS BRIDGED Closed · genus 1 · passes](images/tool-examples/mesh_verify.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_verify`<a id="demo-mesh-verify" name="user-content-demo-mesh-verify"></a> | A closed collar must retain one through-bore. Set `options: {"require_closed": true, "expected_components": 1, "expected_genus": 1}`. | Bridging both walls gives genus 1. Capping the inner rims separately gives genus 0 and fails the genus check despite having no open edges. |

[Related 3D example · Reconnect a hollow collar](https://liamding.cc/mesh-repair-mcp/gallery/#missing-collar)

</details>

<details>
<summary><code>mesh_review</code> · Record a reviewer’s decision</summary>

![REVISION 2 r2 Pending No reviewer judgment Await a human decision → DECISION ATTACHED Approved Reviewer note saved Geometry verdict unchanged](images/tool-examples/mesh_review.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_review`<a id="demo-mesh-review" name="user-content-demo-mesh-review"></a> | Revision 2 has no recorded reviewer judgment. Submit approval with a note. | The decision is attached to revision 2. The geometry verdict keeps its previous value. |

</details>

<details>
<summary><code>mesh_finalize</code> · Check the result against a fixed task</summary>

![REQUIREMENTS Closed shell 1 component Check the patched branch → DELIVERY EVIDENCE Geometry passes Shape sampled Review required Final verdict · needs_review](images/tool-examples/mesh_finalize.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_finalize`<a id="demo-mesh-finalize" name="user-content-demo-mesh-finalize"></a> | The fixed task requires a closed shell with 1 component. Finalize the patched branch. | Geometric verification passes. The delivery evidence still says `needs_review` because shape preservation was sampled. [How to read the verdict](delivery.md) |

</details>

<details>
<summary><code>mesh_session_export</code> · Export a candidate and reopen the NPZ</summary>

![REVISION 2 4 faces Review export allowed Write a new file → REOPENED NPZ NPZ Match Same fingerprint Export scope · candidate_only](images/tool-examples/mesh_session_export.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_session_export`<a id="demo-mesh-session-export" name="user-content-demo-mesh-session-export"></a> | The 4-face candidate is at revision 2. Approve a review export. | The new NPZ reopens with the same fingerprint. The export is marked `candidate_only`. |

</details>

<details>
<summary><code>mesh_export_trajectory</code> · Bundle the edit history and evidence</summary>

![WORKSPACE HISTORY Parent Branch 2 sessions · 10 events → PORTABLE ARCHIVE ZIP 2 snapshots Observation PNG Includes edits and lineage](images/tool-examples/mesh_export_trajectory.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_export_trajectory`<a id="demo-mesh-export-trajectory" name="user-content-demo-mesh-export-trajectory"></a> | The parent, branch, edits and observation exist inside the workspace. | The ZIP contains 2 sessions, 10 events, 2 geometry snapshots and the observation PNG. |

</details>

<details>
<summary><code>mesh_benchmark</code> · Separate fixture behavior from the geometry verdict</summary>

![NUMPY FIXTURE healthy_tetra → EXPECTED BEHAVIOR 1/1 Case passed Valid geometry kept Mesh verdict · needs_review](images/tool-examples/mesh_benchmark.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_benchmark`<a id="demo-mesh-benchmark" name="user-content-demo-mesh-benchmark"></a> | Run the `healthy_tetra` fixture on NumPy to check that valid geometry is preserved. | The fixture meets its expected behavior (1/1). The geometry verdict is `needs_review`. |

</details>

<a name="work-with-blender-scenes-and-builds"></a>

## Work with Blender scenes, attributes and builds

These examples use a small test assembly, a pair of objects for attribute transfer and a temporary live bridge. The extra material comparison was rendered with Blender 5.3.1.

<details>
<summary><code>blender_import_asset</code> · Bring a repaired OBJ into Blender</summary>

![STANDALONE OBJ Repaired hollow collar → NEW BLENDER SCENE .blend 1 mesh 576 polygons Bore preserved](images/tool-examples/blender_import_asset.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_import_asset`<a id="demo-blender-import-asset" name="user-content-demo-blender-import-asset"></a> | The repaired hollow collar is a stand-alone OBJ. | A new .blend contains one mesh with 576 polygons. [Inspect the source OBJ](../examples/meshes/repair-gallery/missing-collar/after.obj) |

[Related 3D example · Reconnect a hollow collar](https://liamding.cc/mesh-repair-mcp/gallery/#missing-collar)

</details>

<details>
<summary><code>blender_scene_info</code> · List the meshes in an assembly</summary>

![ASSEMBLY .blend Inspect saved objects → 5 MESH OBJECTS Includes ClosedCube and Cutter](images/tool-examples/blender_scene_info.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_scene_info`<a id="demo-blender-scene-info" name="user-content-demo-blender-scene-info"></a> | An assembly file is available, but the agent needs to identify its objects. | The report lists 5 mesh objects, including `ClosedCube` and `Cutter`. |

</details>

<details>
<summary><code>blender_open_object</code> · Start a session from one scene object</summary>

![CLOSEDCUBE 6 quad faces → ADVANCED SESSION · REVISION 0 8 vertices · 12 triangles](images/tool-examples/blender_open_object.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_open_object`<a id="demo-blender-open-object" name="user-content-demo-blender-open-object"></a> | In the assembly, select `ClosedCube`, a Blender mesh with 6 quad faces. | Its advanced session starts at revision 0 with 8 vertices and 12 triangles. |

</details>

<details>
<summary><code>blender_apply_candidate</code> · Write an edited copy into a scene</summary>

![ORIGINAL SCENE 5 mesh objects → NEW SCENE · 6 MESH OBJECTS ClosedCube_Repaired added](images/tool-examples/blender_apply_candidate.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_apply_candidate`<a id="demo-blender-apply-candidate" name="user-content-demo-blender-apply-candidate"></a> | The assembly has 5 mesh objects. Write back a reviewed cube snapshot. | The new scene has 6 mesh objects, including both `ClosedCube` and `ClosedCube_Repaired`. |

</details>

<details>
<summary><code>blender_inspect_interactions</code> · Locate possible overlaps</summary>

![TWO OBJECTS · SECTION Possible overlap → CANDIDATES FOR INSPECTION 1 object pair 15 triangle pairs Intersections remain unverified](images/tool-examples/blender_inspect_interactions.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_inspect_interactions`<a id="demo-blender-inspect-interactions" name="user-content-demo-blender-inspect-interactions"></a> | Two cube objects appear to overlap. Check the selected pair. | The report flags 1 object pair and 15 candidate triangle pairs for inspection. The intersections remain unverified. |

[Related 3D example · Cut a corner from a solid](https://liamding.cc/mesh-repair-mcp/gallery/#notched-cube)

</details>

<details>
<summary><code>blender_combine_objects</code> · Cut a notch with a Boolean difference</summary>

![OPERANDS · SECTION ClosedCube minus Cutter → BOOLEAN DIFFERENCE · SECTION Notched · 9 polygons](images/tool-examples/blender_combine_objects.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_combine_objects`<a id="demo-blender-combine-objects" name="user-content-demo-blender-combine-objects"></a> | Select the overlapping cubes as operands for a geometry-only boolean difference. | A new scene contains the cut mesh `Notched` with 9 polygons, alongside the original objects. |

[Related 3D example · Cut a corner from a solid](https://liamding.cc/mesh-repair-mcp/gallery/#notched-cube)

</details>

<details>
<summary><code>blender_audit_attributes</code> · Check UV seams and material slots</summary>

![ATTRIBUTESOURCE Inspect UVs and materials → SOURCEUV · CHART INVENTORY 6 charts · 12 UV seams · 2 slots](images/tool-examples/blender_audit_attributes.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_audit_attributes`<a id="demo-blender-audit-attributes" name="user-content-demo-blender-audit-attributes"></a> | Check the UV and material layout of `AttributeSource`. | The audit counts 6 UV charts on `SourceUV`, 12 UV-discontinuous manifold edges and 2 material slots. |

</details>

<details>
<summary><code>blender_transfer_attributes</code> · Transfer UVs and materials onto a copy</summary>

![RETOPOLOGY TARGET 0 UV layers · 0 material slots → COPY · 96 CORNERS MAPPED SourceUV · 2 slots · review needed](images/tool-examples/blender_transfer_attributes.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_transfer_attributes`<a id="demo-blender-transfer-attributes" name="user-content-demo-blender-transfer-attributes"></a> | The target has 0 UV layers and 0 material slots. Transfer them from the source. | The copy gains `SourceUV` and 2 material slots. All 96 corners map, the geometry is preserved and the result requests review. [Attribute guide](attribute-audit.md) |

![The same cube before and after transfer. The right copy has copper and teal checks.](images/tool-examples/transfer-scene.png)

[Reproduce this render](../examples/visual_gallery/scene_cases.py) · All 96 face corners mapped. The geometry stayed fixed. The result still needs review.

</details>

<details>
<summary><code>blender_live_result</code> · Recover a scene query by its request ID</summary>

![LIVE BRIDGE ID Request ID Scene query submitted Look up the response → RECOVERED RESULT Original 5-object scene](images/tool-examples/blender_live_result.svg)

| Tool | Before | After |
| --- | --- | --- |
| `blender_live_result`<a id="demo-blender-live-result" name="user-content-demo-blender-live-result"></a> | The client has the request ID of a scene query submitted to a live bridge. | Looking up that ID recovers the original five-object scene result. |

</details>

<details>
<summary><code>mesh_build_from_code</code> · Build a scene from trusted Python</summary>

![EXPLICIT OPT-IN PY Blender Python Trusted code only Code execution enabled → COMPLETED BUILD 5 meshes · build ID and source hash](images/tool-examples/mesh_build_from_code.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_build_from_code` (opt-in)<a id="demo-mesh-build-from-code" name="user-content-demo-mesh-build-from-code"></a> | Enable `--allow-code-execution` and submit a trusted script that creates an assembly. | The build completes with a five-mesh .blend, a build ID and a source-code hash. |

</details>

<details>
<summary><code>mesh_builds_list</code> · Find a completed build</summary>

![NEW WORKSPACE ID 0 builds Empty build history Run the assembly build → SAVED HISTORY .blend 1 build Completed · ID listed Ready for lookup](images/tool-examples/mesh_builds_list.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_builds_list`<a id="demo-mesh-builds-list" name="user-content-demo-mesh-builds-list"></a> | A fresh workspace lists 0 builds. Run the assembly build. | Listing again shows 1 completed build and its ID. |

</details>

<details>
<summary><code>mesh_read_build</code> · Retrieve the submitted source</summary>

![KNOWN BUILD ID Build ID Look up saved source Read the script → RETURNED PYTHON PY 1,886 characters Exact source match No code execution](images/tool-examples/mesh_read_build.svg)

| Tool | Before | After |
| --- | --- | --- |
| `mesh_read_build`<a id="demo-mesh-read-build" name="user-content-demo-mesh-read-build"></a> | Retrieve the script for a known assembly build ID. | The returned source matches all 1,886 characters of the submitted script. |

</details>
