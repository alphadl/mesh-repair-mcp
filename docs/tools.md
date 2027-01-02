# MCP tool reference

Use `mesh-repair tools --list` for names by family and `mesh-repair tools` for the full JSON schemas. In a connected client, use MCP `tools/list`. Select a tool name below to open its [illustrated example](tool-examples.md).

For file checks, reports and staged delivery, this checkout offers [five tools in one project](clients.md#five-tools-in-one-project). Inspect their exact JSON schemas with `mesh-repair tools --core`. `mesh_check` is read-only. `mesh_auto_repair` writes a report even in inspect mode. Use `mesh_fix` to stage a candidate, `mesh_compare` to record current evidence and `mesh_deliver` only for a ready candidate and a new destination.

| If you want to… | Start with | Then use |
| --- | --- | --- |
| Inspect a generated GLB or request index cleanup | `mesh_glb_audit` | [Check closed geometry](glb.md#require-closed-geometry-in-automation) |
| Repair a copy and get an offline report | `mesh_auto_repair` | [Read the report and check delivery](auto.md#try-one-request) |
| Preview cleanup or winding changes before accepting them | `mesh_open` for a file or `blender_open` for a scene object | [Preview and decide](#preview-and-decide) |
| Fill a particular hole, measure a candidate or compare alternatives | `mesh_session_open` for a file or `blender_open_object` for a scene object | [Advanced repair](#advanced-repair-and-measurement) or the [hole repair walkthrough](#cap-one-opening) |
| Inspect an assembly, transfer UVs or combine objects | `blender_scene_info` on a saved scene or live bridge | [Blender scene and build tools](#blender-scene-and-build-tools) |

The preview and advanced workflows store their sessions separately. Keep using the tools for the workflow that opened the session. To move geometry between them, export a reviewed copy and open that file in the other workflow. [Connect a client](../README.md#connect-an-mcp-client) · [Session migration](migration.md)

## Auto repair

For [English or Chinese plate requirements](intent.md), call `mesh_check` with only `requirements` to create a plan. A `planned` result has no mesh verdict. Resolve `needs_review` first. Supply the original `plan` and `expected_plan_id` alongside the export path for either check or Auto. Use only one of `acceptance`, `plan` and `requirements`.

Use `--auto` for just `mesh_check` and `mesh_auto_repair`. The full server includes both tools. Use `mesh_check` for a read-only answer. `mesh_auto_repair` writes reports even in inspection mode. [Try the samples](auto.md).

| Tool | Required arguments | Result |
| --- | --- | --- |
| [`mesh_auto_repair`](tool-examples.md#user-content-demo-mesh-auto-repair) | `input_path` | Accepts a local static GLB, STL, geometry NPZ or plain triangle OBJ. For [GLB Auto](auto.md#static-glb-files), `untangle=true` includes a geometry copy. Use both top-level paths only when ready and verified. Drawing and reference options apply to non-GLB inputs. Set `mode` to `repair` (default) or `inspect`. Use `reference_path` for comparison. Only explicit `restore_missing=true` can [restore verified missing faces](auto.md#restore-known-missing-faces). Optional `acceptance`, `profile`, new `output_dir` and `language` (`en` or `zh`). Writes HTML and JSON. A changed mesh is published only after verification on readback. |

## Static GLB inspection

Use `mesh-repair setup codex --mode glb` for this one tool, or use Full. Auto, Core and Full can also use `mesh_auto_repair` for static GLB. For GLBs through the command line, `mesh-repair auto model.glb` runs strict checks and requests cleanup on a copy. The [GLB guide](glb.md) explains which assets support an optional cleanup copy and what the readback proves.

| Tool | Required arguments | Result |
| --- | --- | --- |
| [`mesh_glb_audit`](tool-examples.md#user-content-demo-mesh-glb-audit) | `input_path`, `out_dir` | Compare indexed and position-grouped topology without welding. Use absolute paths and a fresh directory. `review`, `repair` and `strict` default to false. For authorized [index cleanup](glb.md#make-an-index-cleanup-copy-for-review), use `review: true` and inspect `candidate.residual_risks` or `withheld_reason`. Never combine it with strict verification. Use `strict: true` to check vertex links and intersections across instances. For closed geometry require `delivery_status: ready`. `status` covers scoped index checks only. Set `lang` to `en` or `zh`. Review appearance separately. |

For a [separate textured and closed pair](glb.md#recover-a-closed-geometry-copy), set `geometry_copy=true`. Require `geometry_copy.status=ready` and use `geometry_copy.geometry_path`. Optional `fix_image_types=true` requires Pillow and can return a render-only copy. Add [`untangle=true`](glb.md#repair-local-crossings) with the untangle extra only for authorized local position edits. Treat `review_geometry_path` and `review_render_path` as inspection files. All three flags default to false.

## CAD checks

Use `--cad` for this group and [mesh_compare](tool-examples.md#user-content-demo-mesh-compare). The full server includes all four. [Try a complete example](cad.md).

| Tool | Required arguments | Result |
| --- | --- | --- |
| [`mesh_check`](tool-examples.md#user-content-demo-mesh-check) | `input_path` for inspection or `requirements` for planning | Read-only check of an export. Use an independent `reference_path` for deviation checks. If `acceptance` specifies neither deviation limit, both default to zero. Defaults to the solid profile. |
| [`mesh_fix`](tool-examples.md#user-content-demo-mesh-fix) | `input_path` | Try cleanup and orientation under the chosen requirements. Return the baseline and candidate IDs for `mesh_compare`. |
| [`mesh_deliver`](tool-examples.md#user-content-demo-mesh-deliver) | `session_id`, `expected_version`, `output_path` | Publish a ready candidate to a new STL or NPZ. Recheck staged STL geometry. |

## Preview and decide

Start here when you want a small edit that a person or another agent can approve. Each candidate is bound to the base revision that produced it.

| Tool | Required arguments | Result |
| --- | --- | --- |
| [`mesh_open`](tool-examples.md#user-content-demo-mesh-open) | `path` | Session ID and initial inspection for STL, triangle OBJ, geometry NPZ or mesh JSON. |
| [`blender_open`](tool-examples.md#user-content-demo-blender-open) | `blend_file`, `object_name` | Session for the selected mesh in an on-disk scene. |
| [`mesh_inspect`](tool-examples.md#user-content-demo-mesh-inspect) | `session_id` | Version, digest, original and current diagnostics and review reasons. |
| [`mesh_propose`](tool-examples.md#user-content-demo-mesh-propose) | `session_id`, `action` | Candidate, preview and admissibility for `compact`, `clean` or `orient`. |
| [`mesh_accept`](tool-examples.md#user-content-demo-mesh-accept) | `session_id`, `candidate_id` | Commits an admissible candidate if the base revision is still current. |
| [`mesh_reject`](tool-examples.md#user-content-demo-mesh-reject) | `session_id`, `candidate_id` | Records the decision and retains the current revision. |
| [`mesh_trace`](tool-examples.md#user-content-demo-mesh-trace) | `session_id` | Chronological events and decisions. |
| [`mesh_undo`](tool-examples.md#user-content-demo-mesh-undo) | `session_id`, `expected_version` | Restores the previous geometry as a new revision. |
| [`mesh_export`](tool-examples.md#user-content-demo-mesh-export) | `session_id`, `output` | Writes the committed geometry to a new OBJ, NPZ or mesh JSON file. |
| [`blender_copy`](tool-examples.md#user-content-demo-blender-copy) | `session_id`, `output` | Writes a separate .blend with both the original and the candidate from `blender_open`. |

To export a review copy, pass `accept_review: true` and the inspected `expected_version` to the export tool. A stale-version error means the session changed after inspection. Reinspect before deciding again. Geometry-only Blender writeback requires explicit acknowledgment when correspondence for attributes is lost.

## Advanced repair and measurement

Use `mesh_file_inspect` or `mesh_repair` for a single file. For several edits, open a session and keep its ID. Branch before trying a repair you want to compare with the original.

| Tool | Required arguments | Result |
| --- | --- | --- |
| [`mesh_file_inspect`](tool-examples.md#user-content-demo-mesh-file-inspect) | `input_path` | One-shot inspection of the geometry view of an asset. |
| [`mesh_capabilities`](tool-examples.md#user-content-demo-mesh-capabilities) | None | Lists operations and availability for the selected `backend`. |
| [`mesh_repair`](tool-examples.md#user-content-demo-mesh-repair) | `input_path`, `output_path` | One-shot repair and report under a profile or explicit operation list. Can write a review candidate. |
| [`mesh_session_open`](tool-examples.md#user-content-demo-mesh-session-open) | `input_path` | Persistent session, initial result and version. A multi-object Blender import can return `selection_required` and object names. |
| [`mesh_session_inspect`](tool-examples.md#user-content-demo-mesh-session-inspect) | `session_id` | Diagnostics, localized defects, fingerprint, policy, backend capabilities and remaining actions. |
| [`mesh_elements`](tool-examples.md#user-content-demo-mesh-elements) | `session_id` | Paged vertex, edge, face or boundary-loop records. Use the returned fingerprint with region selections. |
| [`mesh_apply`](tool-examples.md#user-content-demo-mesh-apply) | `session_id`, `operation` | Runs a permitted edit on a copy, reinspects it and returns the event and result. |
| [`mesh_apply_batch`](tool-examples.md#user-content-demo-mesh-apply-batch) | `session_id`, `operations` | Commits or rolls back the whole sequence after checking the final geometry. Child attempts consume budget. |
| [`mesh_explore`](tool-examples.md#user-content-demo-mesh-explore) | `session_id` | Runs bounded rule-based exploration or a caller-supplied sequence of [structured decisions](planner-decisions.md). |

### Versions and recovery

| Tool | Required arguments | Result |
| --- | --- | --- |
| [`mesh_set_backend`](tool-examples.md#user-content-demo-mesh-set-backend) | `session_id`, `backend` | Reinspects the candidate using another installed kernel. |
| [`mesh_branch`](tool-examples.md#user-content-demo-mesh-branch) | `session_id` | Forks a version and returns the child session ID. Branches share the task's action budget. |
| [`mesh_compare`](tool-examples.md#user-content-demo-mesh-compare) | `session_ids` | Compares measured defects across two to sixteen distinct session IDs from one task. Repeated IDs are rejected before recording delivery evidence. |
| [`mesh_restore`](tool-examples.md#user-content-demo-mesh-restore) | `session_id`, `version` | Restores the selected version as the latest candidate and retains history. |
| [`mesh_sessions_list`](tool-examples.md#user-content-demo-mesh-sessions-list) | None | Lists sessions, current versions and parent relationships. |
| [`mesh_operation_status`](tool-examples.md#user-content-demo-mesh-operation-status) | `operation_id` | Recovers the original result of a keyed advanced edit or reports a pending or unknown operation. See [edit recovery](operation-recovery.md). |

### Observation, checks and export

| Tool | Required arguments | Result |
| --- | --- | --- |
| [`mesh_finalize`](tool-examples.md#user-content-demo-mesh-finalize) | `session_id` | Evaluates the original task, saves revision-bound evidence and returns a [delivery verdict](delivery.md). |
| [`mesh_verify`](tool-examples.md#user-content-demo-mesh-verify) | `session_id` | Use `options.expected_euler_characteristic` or `options.expected_genus` for [topology checks](delivery.md#check-the-surface-topology). For surface comparisons set `reference` to `initial` and adjust `options.surface_samples` per direction. Use the same constraints in the session's `acceptance` to enforce them at export. |
| [`mesh_observe`](tool-examples.md#user-content-demo-mesh-observe) | `session_id` | Renders calibrated PNG views with optional defect overlays through Blender. |
| [`mesh_review`](tool-examples.md#user-content-demo-mesh-review) | `session_id`, `accepted`, `note` | Records the caller's appearance or design judgment at the current version. |
| [`mesh_benchmark`](tool-examples.md#user-content-demo-mesh-benchmark) | None | Runs synthetic cases on a selected backend. Each case has a goal and explicit invariants. |
| [`mesh_session_export`](tool-examples.md#user-content-demo-mesh-session-export) | `session_id`, `output_path` | Exports an advanced candidate. [STL readback](delivery.md#stl-import-and-export) checks the staged file. A review verdict requires `accept_needs_review: true`. |
| [`mesh_export_trajectory`](tool-examples.md#user-content-demo-mesh-export-trajectory) | `session_id`, `output_path` | Exports events and lineage as JSON or a ZIP with snapshots. |

## Cap one opening

This walkthrough selects one boundary to patch, so other openings can stay open. The [runnable example](../examples/repair_triangular_hole.py) uses `fill_holes` on a fixture with a single opening and reopens the exported candidate.

1. Call `mesh_session_open` with your input path, `backend: "blender"` and `policy: {"allow_topology_change": true, "allow_fill_holes": true}`. Use `blender_open_object` with the same policy for a named object in a .blend file.
2. Call `mesh_branch` on the session. On the returned branch ID, call `mesh_elements` with `kind: "boundary_loops"` and inspect the ordered vertices. Choose only the intended opening.
3. Call `mesh_apply` on the branch with `operation: "fill_patch"`, `parameters: {"loop": [i, j, k]}` and `expected_version` from the element read. Replace the example indices with the actual complete ordered loop.
4. Read the returned event and revision. Call `mesh_session_inspect` and `mesh_verify`. Include `options: {"require_closed": true}` when closing the entire part is the objective. Use `mesh_observe` to review shape. If the edit was rejected or the result is undesirable, retain the baseline or use `mesh_restore`.
5. Record the decision with `mesh_review`. Export the reviewed branch with `mesh_session_export`, or use `blender_apply_candidate` for supported scene writeback. Pass the inspected `expected_version`. Changes to topology on attributed geometry can require a separate transfer or an explicitly geometry-only session.

## Blender scene and build tools

| Tool | Required arguments | Result |
| --- | --- | --- |
| [`blender_scene_info`](tool-examples.md#user-content-demo-blender-scene-info) | A `blend_path` or configured `live: true` | Lists scene objects, materials and modifiers. |
| [`blender_open_object`](tool-examples.md#user-content-demo-blender-open-object) | A `blend_path` or configured `live: true` and an unambiguous object selection | Starts an advanced session from a snapshot and records the source for writeback. |
| [`blender_import_asset`](tool-examples.md#user-content-demo-blender-import-asset) | `input_path` | Imports GLB/glTF, OBJ, PLY or STL to a new .blend using Blender's importer. |
| [`blender_apply_candidate`](tool-examples.md#user-content-demo-blender-apply-candidate) | `session_id`, `output_blend` | Writes a new object alongside its source. A session opened from the configured live scene can also add the copy there. |
| [`blender_inspect_interactions`](tool-examples.md#user-content-demo-blender-inspect-interactions) | A scene source | Locates possible cross-object intersections in world coordinates. |
| [`blender_combine_objects`](tool-examples.md#user-content-demo-blender-combine-objects) | A scene source, `object_names`, `output_blend` | Joins copies or runs boolean union, difference or intersection on explicit operands. Boolean modes require `geometry_only: true`. |
| [`blender_audit_attributes`](tool-examples.md#user-content-demo-blender-audit-attributes) | A scene source and mesh object | Inspects UV charts, materials and object attribute channels. See the [attribute audit](attribute-audit.md). |
| [`blender_transfer_attributes`](tool-examples.md#user-content-demo-blender-transfer-attributes) | A scene source, `source_object`, `target_object`, `output_blend` | Transfers chosen UV, material, normal, color, vertex group or shape-key channels onto a target copy. Inspect the mapping diagnostics. |
| [`blender_live_result`](tool-examples.md#user-content-demo-blender-live-result) | `request_id` and a configured live bridge | Retrieves or checks a pending live result after timeout. |
| [`mesh_builds_list`](tool-examples.md#user-content-demo-mesh-builds-list) | None | Lists audited modeling builds and parent revisions, including failed builds. |
| [`mesh_read_build`](tool-examples.md#user-content-demo-mesh-read-build) | `build_id` | Reads the recorded build source in pages. |
| [`mesh_build_from_code`](tool-examples.md#user-content-demo-mesh-build-from-code) | `code` and server option `--allow-code-execution` | Executes trusted Blender Python and records a new build or revision. The child process has the local user's access. |

A scene source is a local `blend_path` or `live: true` with a live bridge. For live mode, run the [bridge setup](../examples/advanced/start_live_bridge.py) inside Blender and set the same `--live-directory` in the server configuration. Offline operations on saved scenes can use a background Blender process.

Check MCP `isError` before reading the payload. Tool execution can succeed while a geometry verdict is `failed` or an edit is rejected. Inspect the operation event, candidate status and independent verification coverage before deciding to export. The [geometry catalog](advanced-operations.md) describes the underlying operations and backend limits.
