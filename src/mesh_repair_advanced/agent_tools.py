"""Provider-neutral persistent mesh/Blender toolset used directly or over MCP."""

from __future__ import annotations
import dataclasses
from copy import deepcopy
import json
import os
from pathlib import Path
import uuid
from .workspace import WorkspaceManager, _json_write, _identifier
from .models import RepairPolicy, ExecutionError
from .arguments import validate_arguments as _validate
from .tools import list_repair_tools, dispatch_tool
from .errors import RecoveryError, recovery_fields


def _schema(properties, required=()):
    return {
        "type": "object",
        "properties": properties,
        "required": list(required),
        "additionalProperties": False,
    }


def list_agent_tools(*, allow_code_execution=False):
    if type(allow_code_execution) is not bool:
        raise ValueError("allow_code_execution must be boolean")
    from .verification import verification_schema
    from .acceptance import contract_schema

    text = {"type": "string", "minLength": 1}
    sid = {"type": "string", "pattern": "^[0-9a-f]{32}$"}
    boolean = {"type": "boolean"}
    integer = {"type": "integer", "minimum": 0}
    region = {"type": "object"}
    backend = {"type": "string", "enum": ["auto", "numpy", "blender", "native"]}
    profile = {"type": "string", "enum": ["surface", "solid", "aigc"]}
    intent = {
        "acceptance": contract_schema(),
        "task_description": {"type": "string", "maxLength": 16384},
        "protected_regions": {"type": "array", "items": region, "maxItems": 64},
        "reference_images": {"type": "array", "items": text, "maxItems": 6},
    }
    policy_properties = {}
    for item in dataclasses.fields(RepairPolicy):
        if isinstance(item.default, bool):
            value = {"type": "boolean"}
        elif item.name == "protected_vertices":
            value = {"type": "array", "items": integer, "maxItems": 100000}
        elif isinstance(item.default, int):
            value = {"type": "integer", "minimum": 1}
        else:
            value = {"type": "number", "minimum": 0}
        policy_properties[item.name] = value
    policy_properties["max_steps"]["maximum"] = 100
    policy_properties["max_faces_ratio"]["minimum"] = 1
    policy = _schema(policy_properties)

    def tool(name, description, properties, required=()):
        return {
            "name": name,
            "description": description,
            "parameters": _schema(properties, required),
        }

    result = list_repair_tools()
    cad_input = {
        "input_path": {
            **text,
            "description": "Existing local mesh path. Prefer an absolute path. No URLs. Omit only when planning with mesh_check.",
        },
        "acceptance": {
            **contract_schema(),
            "description": "Fixed drawing constraints as a JSON object in mesh coordinates, not a filename. Do not derive tolerances from the mesh or combine with requirements or plan.",
        },
        "profile": {
            "type": "string",
            "enum": ["solid", "surface"],
            "default": "solid",
            "description": "solid requires closure. Choose surface for deliberately open geometry. Plate planning requires solid.",
        },
    }
    drawing = {
        "requirements": {
            "type": "string",
            "minLength": 1,
            "maxLength": 4096,
            "description": "Original English or Chinese plate specification in mm, with explicit tolerances. Never infer it from geometry.",
        },
        "plan": {
            "type": "object",
            "description": "Unchanged plan object returned by mesh_check before modeling.",
        },
        "expected_plan_id": {
            "type": "string",
            "pattern": "^[0-9a-f]{64}$",
            "description": "Keep the original plan.id across every revision.",
        },
    }
    result += [
        tool(
            "mesh_check",
            "Read-only. Check an exported file against a drawing, returning status, checks and next_step without creating a report or session. "
            "Before modeling, pass only requirements to prepare a plate drawing without a mesh. "
            "If planned, retain plan and plan.id. For read-only checks pass input_path with one of plan, requirements or acceptance. "
            "Use expected_plan_id to reject changes. Ask any returned questions before proceeding. "
            "Without a drawing, acceptance or reference, ready covers geometry only. Use reference_path for deviation checks.",
            {
                **cad_input,
                **drawing,
                "reference_path": {
                    **text,
                    "description": "Independent local file. Without either deviation limit, surface distance and normal angle both default to zero. Omit if unavailable.",
                },
            },
        ),
        tool(
            "mesh_glb_audit",
            "Inspect a local static GLB or clean its indices on a copy. Writes JSON and HTML. "
            "By default only reports are written. For requested index cleanup, review=true "
            "removes faces with a zero float64 cross product on stored local POSITION values "
            "and later cyclic repeats of oriented index triples. Keeps opposite winding, order, "
            "vertex IDs, attributes, seams and texture bytes. Reopens candidate.path to verify "
            "the exact sequence and non-index payload. Inspect candidate.residual_risks. "
            "See candidate.face_changes for zero-based removals and a full CSV path when truncated. "
            "For closed geometry require strict=true and delivery_status=ready. "
            "For an authorized seam reconstruction use geometry_copy=true. Add untangle=true only for requested local crossing repair. Then "
            "require geometry_copy.status=ready and geometry_copy.geometry_path for the closed copy. "
            "Check appearance and printability separately.",
            {
                "input_path": {**text, "description": "Absolute local GLB path."},
                "out_dir": {**text, "description": "New absolute report directory."},
                "geometry_copy": {
                    **boolean, "default": False,
                    "description": "For one static primitive, verify exact UV or normal seams. Write a render GLB and separately verified geometry GLB. Excludes strict, review and repair.",
                },
                "untangle": {
                    **boolean, "default": False,
                    "description": "Only with geometry_copy and the untangle extra. Move local positions on a static copy, preserve UVs and texture bytes, and recheck the whole mesh. Never deliver review-only paths.",
                },
                "fix_image_types": {
                    **boolean, "default": False,
                    "description": "Only with geometry_copy. Verify JPEG/PNG decoding with Pillow and correct declarations on a render copy, even if geometry is withheld.",
                },
                "review": {
                    **boolean, "default": False,
                    "description": "Write a checked copy for human review if eligible. The original stays intact. Other issues may remain. Never grants delivery. Incompatible with strict.",
                },
                "repair": {
                    **boolean, "default": False,
                    "description": "Request conservative cleanup on a copy. Combine with strict for closed geometry.",
                },
                "strict": {
                    **boolean, "default": False,
                    "description": "Check closed geometry, vertex links and scene intersections. Incompatible with review.",
                },
                "lang": {"type": "string", "enum": ["en", "zh"], "default": "en"},
            },
            ["input_path", "out_dir"],
        ),
        tool(
            "mesh_auto_repair",
            "For authorized repair of one local static GLB, STL, NPZ or plain triangle OBJ. "
            "For GLB use untangle=true only for authorized crossing repair. It implies geometry_copy, "
            "preserves textures and requires the untangle extra for crossings. Return both output_path "
            "(closed geometry) and render_path (textured view) only for verified ready pairs. "
            "GLB excludes drawing constraints and references. For STL, NPZ or OBJ removes duplicate and degenerate "
            "faces and corrects winding. Never adds faces unless restore_missing is explicitly authorized against an approved reference. Preserves the source. "
            "Use output_path only when status=ready and export_verified=true after readback. "
            "For already_ready keep the original bytes. Writes report.html and report.json in a unique "
            "folder beside the input or a new output_dir. Inspect face_changes for source IDs and the CSV path. "
            "Use the unchanged plan and expected_plan_id from mesh_check or submit requirements or acceptance. "
            "For incomplete requirements ask the returned questions. Without requirements, ready covers geometry only. "
            "Use mode='inspect' for reports without repair. Use mesh_check for read-only checks with no reports. "
            "Use absolute paths and language='zh' for Chinese. Return report_path and any output_path to the user.",
            {
                **cad_input,
                **drawing,
                "reference_path": {
                    **text,
                    "description": "Independent approved local STL, geometry NPZ or plain triangle OBJ. Defaults to zero surface and normal deviation when no limits are supplied. Never use the input itself.",
                },
                "geometry_copy": {
                    **boolean, "default": False,
                    "description": "GLB repair only. Verify exact seams and write separate geometry and render copies.",
                },
                "untangle": {
                    **boolean, "default": False,
                    "description": "GLB repair only. Allow local movement to resolve crossings. Implies geometry_copy. Never deliver review files.",
                },
                "fix_image_types": {
                    **boolean, "default": False,
                    "description": "With geometry_copy or untangle. Verify embedded PNG/JPEG declarations and correct them without re-encoding.",
                },
                "restore_missing": {
                    **boolean, "default": False,
                    "description": "Only with explicit permission to recover missing triangles from a matching closed reference. Requires solid, repair and reference_path. Never infer this from open boundaries.",
                },
                "output_dir": {
                    **text,
                    "description": "New local directory for reports and any verified copy. Omit for a unique folder beside the input.",
                },
                "mode": {
                    "description": "inspect writes reports only. repair also attempts to save a verified copy.",
                    "type": "string",
                    "enum": ["repair", "inspect"],
                    "default": "repair",
                },
                "language": {
                    "type": "string",
                    "enum": ["en", "zh"],
                    "default": "en",
                    "description": "Report language, English (en) or Chinese (zh).",
                },
            },
            ["input_path"],
        ),
        tool(
            "mesh_fix",
            "Stage a repair for comparison or later delivery. Writes a baseline and candidate in the workspace, leaving the input unchanged. "
            "Cleans and orients triangles under fixed acceptance criteria without filling holes or moving features. "
            "Pass session_ids to mesh_compare. Keep candidate session_id and version for mesh_deliver only if ready.",
            cad_input,
            ["input_path"],
        ),
        tool(
            "mesh_deliver",
            "Publish a ready mesh_fix candidate to a new local file. Refuses the original branch, stale versions, "
            "existing destinations and failed or unreviewed geometry. Rechecks STL before publication. "
            "Returns output_path, version and status. Does not run a repair.",
            {
                "session_id": {
                    **sid,
                    "description": "Candidate session_id returned by mesh_fix, never original_session_id.",
                },
                "expected_version": {
                    **integer,
                    "description": "Exact reviewed candidate version from mesh_fix or mesh_compare. Reinspect on mismatch.",
                },
                "output_path": {
                    **text,
                    "description": "New writable local .stl or .npz path. Existing files are never replaced.",
                },
            },
            ["session_id", "expected_version", "output_path"],
        ),
        tool(
            "mesh_session_open",
            "Start a persistent editing session for mesh_apply and mesh_session_inspect. Auto reads STL by exact position. Use backend='blender' with object selection for scenes.",
            {
                "input_path": text,
                "backend": backend,
                "profile": profile,
                "policy": policy,
                "geometry_only": boolean,
                "normalize_seams": boolean,
                "object_name": text,
                "label": text,
                **intent,
            },
            ["input_path"],
        ),
        tool(
            "mesh_session_inspect",
            "Inspect a persistent session from mesh_session_open or mesh_fix. Returns diagnostics, capabilities, bounded defect regions, face changes since opening and remaining action budget. Pass face_offset=face_changes.next_offset for another page.",
            {
                "session_id": sid,
                "locate": boolean,
                "face_offset": {"type": "integer", "minimum": 0},
                "limit": {"type": "integer", "minimum": 1, "maximum": 1000},
            },
            ["session_id"],
        ),
        tool(
            "mesh_apply",
            "Apply one named operation to an advanced session, updating its history and rolling back regressions. Region indices must match its current fingerprint.",
            {
                "session_id": sid,
                "operation": text,
                "parameters": {"type": "object"},
                "region": region,
                "expected_version": integer,
                "operation_id": sid,
            },
            ["session_id", "operation"],
        ),
        tool(
            "mesh_apply_batch",
            "Execute a bounded repair transaction: allow temporary geometric defects, enforce permissions/resources per child, validate final state and atomically commit or rollback. All child actions consume shared budget.",
            {
                "session_id": sid,
                "operations": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": 100,
                    "items": _schema(
                        {
                            "operation": text,
                            "parameters": {"type": "object"},
                            "region": region,
                        },
                        ["operation"],
                    ),
                },
                "expected_version": integer,
                "operation_id": sid,
            },
            ["session_id", "operations"],
        ),
        tool(
            "mesh_operation_status",
            "Read the durable status and original result of a keyed mesh_apply or mesh_apply_batch request.",
            {"operation_id": sid},
            ["operation_id"],
        ),
        tool(
            "mesh_elements",
            "Read bounded current vertices, lexicographically indexed edges, triangle faces or ordered closed boundary loops for explicit editing. Return fingerprint/version for stale selection checks.",
            {
                "session_id": sid,
                "kind": {
                    "type": "string",
                    "enum": ["vertices", "edges", "faces", "boundary_loops"],
                },
                "region": region,
                "offset": integer,
                "limit": {"type": "integer", "minimum": 1, "maximum": 1000},
                "expected_version": integer,
            },
            ["session_id"],
        ),
        tool(
            "mesh_finalize",
            "Check the session against its fixed geometry contract and store version-bound delivery evidence.",
            {"session_id": sid, "expected_version": integer},
            ["session_id"],
        ),
        tool(
            "mesh_verify",
            "Independently inspect floating-point shared-face intersections and sampled surface/normal fidelity, plus explicit task constraints. Reports finite coverage; does not override session status.",
            {
                "session_id": sid,
                "options": verification_schema(),
                "reference": {"type": "string", "enum": ["initial", "none"]},
                "expected_version": integer,
            },
            ["session_id"],
        ),
        tool(
            "mesh_branch",
            "Fork an immutable candidate version; branches share the original task action budget.",
            {"session_id": sid, "version": integer, "label": text},
            ["session_id"],
        ),
        tool(
            "mesh_restore",
            "Restore a prior candidate without resetting action budget or deleting history.",
            {"session_id": sid, "version": integer, "expected_version": integer},
            ["session_id", "version"],
        ),
        tool(
            "mesh_set_backend",
            "Reinspect the same candidate with another available kernel; preserve original reference, policy and shared budget.",
            {"session_id": sid, "backend": backend, "expected_version": integer},
            ["session_id", "backend"],
        ),
        tool(
            "mesh_compare",
            "Rank 2–16 distinct branches of the same task by geometry. Returns sorted candidates and geometric_preference. "
            "For mesh_fix branches this also records delivery evidence. Check delivery_status separately from rank. "
            "Does not edit or export geometry. Unrelated or repeated sessions are rejected.",
            {
                "session_ids": {
                    "type": "array",
                    "items": sid,
                    "minItems": 2,
                    "maxItems": 16,
                    "uniqueItems": True,
                    "description": "Distinct related session IDs with one original reference. Pass the session_ids array from one mesh_fix call.",
                }
            },
            ["session_ids"],
        ),
        tool(
            "mesh_observe",
            "Render calibrated CPU multi-view PNGs of the current candidate, optionally highlighting defects. Does not edit the source scene.",
            {
                "session_id": sid,
                "views": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": [
                            "front",
                            "back",
                            "left",
                            "right",
                            "top",
                            "three_quarter",
                        ],
                    },
                    "minItems": 1,
                    "maxItems": 6,
                },
                "resolution": {"type": "integer", "minimum": 32, "maximum": 1024},
                "overlays": boolean,
                "samples": {"type": "integer", "minimum": 1, "maximum": 64},
                "reference_bounds": {"type": "object"},
                "expected_version": integer,
            },
            ["session_id"],
        ),
        tool(
            "mesh_explore",
            "Run bounded transparent rule or explicitly supplied JSON-plan exploration; an external LLM can instead call tools step by step.",
            {
                "session_id": sid,
                "max_iterations": {"type": "integer", "minimum": 1, "maximum": 100},
                "auto_observe": boolean,
                "decisions": {
                    "type": "array",
                    "items": {"type": "object"},
                    "maxItems": 100,
                },
            },
            ["session_id"],
        ),
        tool(
            "mesh_export",
            "Save an advanced editing session to a distinct asset path. STL is rechecked before publication. A needs_review export requires explicit approval. Use mesh_deliver for strict CAD delivery.",
            {
                "session_id": sid,
                "output_path": text,
                "overwrite": boolean,
                "accept_needs_review": boolean,
                "expected_version": integer,
            },
            ["session_id", "output_path"],
        ),
        tool(
            "mesh_sessions_list",
            "List persistent candidates and branch relationships in the configured workspace.",
            {},
        ),
        tool(
            "mesh_export_trajectory",
            "Export replay events/branches and optional ZIP geometry snapshots. Does not invent RL reward labels or train a model.",
            {
                "session_id": sid,
                "output_path": text,
                "include_branches": boolean,
                "overwrite": boolean,
            },
            ["session_id", "output_path"],
        ),
        tool(
            "mesh_review",
            "Record caller-supplied appearance/design review at a specific version. Does not override geometric checks or authenticate a human.",
            {
                "session_id": sid,
                "accepted": boolean,
                "note": text,
                "reviewer": {"type": "string", "enum": ["human", "model"]},
                "expected_version": integer,
            },
            ["session_id", "accepted", "note"],
        ),
        tool(
            "blender_audit_attributes",
            "Inspect UV charts and discontinuities, UV triangle winding, material slots and attribute domains of an authored Blender mesh.",
            {
                "blend_path": text,
                "object_name": text,
                "live": boolean,
                "uv_tolerance": {"type": "number", "minimum": 0, "maximum": 0.01},
                "max_charts": {"type": "integer", "minimum": 1, "maximum": 256},
            },
        ),
        tool(
            "blender_scene_info",
            "Inspect a .blend or the explicitly configured live scene; list objects/materials/modifiers before choosing an object.",
            {"blend_path": text, "live": boolean},
        ),
        tool(
            "blender_live_result",
            "Recover a completed or still-pending live operation by request ID after a timeout; avoids blindly repeating a modeling edit.",
            {"request_id": sid},
            ["request_id"],
        ),
        tool(
            "blender_open_object",
            "Snapshot a saved or live Blender object for attribute-aware edits. Use its advanced session with blender_apply_candidate for duplicate writeback.",
            {
                "blend_path": text,
                "object_name": text,
                "live": boolean,
                "evaluated": boolean,
                "profile": profile,
                "policy": policy,
                "label": text,
                **intent,
            },
        ),
        tool(
            "blender_import_asset",
            "Import a DiT/other GLB, glTF, OBJ, PLY or STL using Blender into a new .blend with attributes retained by its importer.",
            {"input_path": text, "output_blend": text, "normalize_seams": boolean},
            ["input_path"],
        ),
        tool(
            "blender_apply_candidate",
            "Write the session candidate as a new object in a new .blend, or also add it to an explicitly enabled live scene. Original retained.",
            {
                "session_id": sid,
                "output_blend": text,
                "accept_needs_review": boolean,
                "hide_original": boolean,
                "name": text,
                "expected_version": integer,
            },
            ["session_id", "output_blend"],
        ),
        tool(
            "blender_inspect_interactions",
            "Locate cross-object surface intersection candidates in world coordinates; contacts and assembly intent need interpretation.",
            {
                "blend_path": text,
                "live": boolean,
                "object_names": {
                    "type": "array",
                    "items": text,
                    "minItems": 1,
                    "maxItems": 32,
                },
                "limit": {"type": "integer", "minimum": 1, "maximum": 1000},
            },
        ),
        tool(
            "blender_combine_objects",
            "Combine explicit operands on copies: join preserves separate shells; exact union/difference/intersection require geometry_only acknowledgement.",
            {
                "blend_path": text,
                "live": boolean,
                "object_names": {
                    "type": "array",
                    "items": text,
                    "minItems": 2,
                    "maxItems": 32,
                },
                "mode": {
                    "type": "string",
                    "enum": ["join", "union", "difference", "intersection"],
                },
                "output_blend": text,
                "name": text,
                "geometry_only": boolean,
            },
            ["object_names", "output_blend"],
        ),
        tool(
            "blender_transfer_attributes",
            "Transfer explicitly requested UV/material/normal/skin/shape-key channels by bounded surface correspondence onto a NEW target copy. Originals preserved; ambiguous or distant mappings need review.",
            {
                "blend_path": text,
                "live": boolean,
                "source_object": text,
                "target_object": text,
                "output_blend": text,
                "options": _schema(
                    {
                        "channels": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 6,
                            "items": {
                                "type": "string",
                                "enum": [
                                    "uv",
                                    "UV",
                                    "materials",
                                    "normals",
                                    "vertex_groups",
                                    "shape_keys",
                                    "colors",
                                ],
                            },
                        },
                        "max_distance": {"type": "number", "minimum": 0},
                        "ambiguity_distance": {"type": "number", "minimum": 0},
                        "missing_source": {
                            "type": "string",
                            "enum": ["preserve", "error"],
                        },
                        "named_layer_mode": {
                            "type": "string",
                            "enum": ["legacy", "merge", "replace"],
                        },
                    }
                ),
            },
            ["source_object", "target_object", "output_blend"],
        ),
        tool(
            "mesh_benchmark",
            "Run bounded deterministic synthetic repair/preserve/detect cases; reports invariants separately from verified completion.",
            {
                "backend": backend,
                "case_ids": {"type": "array", "items": text, "maxItems": 32},
                "output_dir": text,
            },
        ),
        tool(
            "mesh_read_build",
            "Read the audited source of a workspace build/revision in bounded Unicode-character pages for an LLM to edit.",
            {
                "build_id": sid,
                "offset": {"type": "integer", "minimum": 0, "default": 0},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 65536,
                    "default": 65536,
                },
            },
            ["build_id"],
        ),
        tool(
            "mesh_builds_list",
            "List audited code builds/revisions, including failed or interrupted builds for recovery.",
            {},
        ),
    ]
    if allow_code_execution:
        result.append(
            tool(
                "mesh_build_from_code",
                "Execute explicitly enabled trusted Blender Python in a child process and save an audited new build/revision. Process isolation is NOT an OS sandbox.",
                {
                    "code": {"type": "string", "minLength": 1, "maxLength": 262144},
                    "parent_build_id": sid,
                    "label": text,
                },
                ["code"],
            )
        )
    return result


def _runner(manager, live=False):
    from .runtime import BlenderRunner

    if type(live) is not bool:
        raise ValueError("live must be boolean")
    if live and not manager.live_directory:
        raise ValueError(
            "configure a live bridge directory explicitly before using live=True"
        )
    return BlenderRunner(
        manager.blender_executable,
        timeout=manager.timeout,
        allow_code_execution=manager.allow_code_execution,
        live_directory=manager.live_directory if live else None,
    )


def _call(manager, command, arguments, live=False):
    reply = _runner(manager, live).call(command, arguments)
    if not reply.get("ok"):
        raise ExecutionError(reply.get("error", {}))
    return reply["result"]


def _scene_info(manager, blend_path=None, live=False):
    if not live and not blend_path:
        raise ValueError("provide blend_path or explicitly configure live=True")
    args = {"blend_path": str(blend_path)} if blend_path else {}
    return _call(manager, "scene_info", args, live)


def _open_object(
    manager,
    blend_path=None,
    object_name=None,
    live=False,
    evaluated=False,
    profile="surface",
    policy=None,
    label=None,
    original_input=None,
    **intent,
):
    if type(evaluated) is not bool:
        raise ValueError("evaluated must be boolean")
    if not live and not blend_path:
        raise ValueError("provide blend_path or live=True")
    target = manager.root / "imports" / uuid.uuid4().hex / "object.npz"
    args = {"output_path": str(target), "evaluated": evaluated}
    if blend_path:
        args["blend_path"] = str(Path(blend_path).expanduser().resolve())
    if object_name:
        args["object_name"] = object_name
    snapshot = _call(manager, "snapshot", args, live)
    origin = {
        "input_path": str(original_input or blend_path or target),
        "blend_path": snapshot["metadata"].get("source_blend_path"),
        "object_name": snapshot["object_name"],
        "live": live,
        "evaluated": evaluated,
    }
    opened = manager.open(
        str(target),
        backend="blender",
        profile=profile,
        policy=policy,
        origin=origin,
        label=label,
        **intent,
    )
    return opened


def _import_asset(manager, input_path, output_blend=None, normalize_seams=False):
    if output_blend is not None:
        manager.check_output_path(output_blend)
    target = (
        Path(output_blend).expanduser().resolve()
        if output_blend
        else manager.root / "imports" / uuid.uuid4().hex / "asset.blend"
    )
    return _call(
        manager,
        "import_asset",
        {
            "asset_path": str(Path(input_path).expanduser().resolve()),
            "output_blend": str(target),
            "normalize_seams": normalize_seams,
        },
    )


def _open_asset(
    manager,
    input_path,
    backend="auto",
    profile="surface",
    policy=None,
    geometry_only=False,
    normalize_seams=False,
    object_name=None,
    label=None,
    **intent,
):
    if type(geometry_only) is not bool:
        raise ValueError("geometry_only must be boolean")
    source = Path(input_path).expanduser().resolve()
    if source.suffix.lower() == ".blend":
        if normalize_seams:
            raise ValueError(
                "normalize_seams applies to exchange imports; for .blend use explicit welding with its task constraints"
            )
        overrides = dict(policy or {})
        if geometry_only:
            overrides["geometry_only"] = True
        return _open_object(
            manager,
            str(source),
            object_name,
            profile=profile,
            policy=overrides,
            label=label,
            **intent,
        )
    # Read ordinary STL with the same exact indexing on every host. Blender
    # can still run repairs without first importing the file into a scene.
    direct_stl = (
        source.suffix.lower() == ".stl"
        and backend == "auto"
        and object_name is None
        and not normalize_seams
    )
    if direct_stl:
        if _runner(manager).executable:
            backend = "blender"
    elif source.suffix.lower() != ".npz" and backend in ("auto", "blender"):
        runtime = _runner(manager)
        if runtime.executable:
            imported = _import_asset(
                manager, str(source), normalize_seams=normalize_seams
            )
            scene = _scene_info(manager, imported["output_blend"])
            meshes = [o["name"] for o in scene["objects"] if o["type"] == "MESH"]
            if object_name is None and len(meshes) != 1:
                return {
                    "selection_required": True,
                    "blend_path": imported["output_blend"],
                    "objects": meshes,
                    "next_tool": "blender_open_object",
                    "reason": "Multiple mesh objects retained; choose one or combine explicit operands",
                }
            overrides = dict(policy or {})
            if geometry_only:
                overrides["geometry_only"] = True
            return _open_object(
                manager,
                imported["output_blend"],
                object_name or meshes[0],
                profile=profile,
                policy=overrides,
                label=label,
                original_input=str(source),
                **intent,
            )
    if object_name is not None:
        raise ValueError("object_name requires a Blender scene/object import")
    if normalize_seams:
        raise ValueError("normalize_seams requires a Blender exchange import")
    return manager.open(
        str(source),
        backend=backend,
        profile=profile,
        policy=policy,
        geometry_only=geometry_only,
        label=label,
        **intent,
    )


def _build(manager, code, parent_build_id=None, label=None):
    if not manager.allow_code_execution:
        raise ValueError("trusted code execution is disabled")
    if parent_build_id is not None:
        _identifier(parent_build_id)
        if not (manager.root / "builds" / parent_build_id / "build.json").is_file():
            raise ValueError("unknown parent build")
    build_id = uuid.uuid4().hex
    folder = manager.root / "builds" / build_id
    import hashlib
    import time

    digest = hashlib.sha256(code.encode()).hexdigest()
    folder.mkdir(parents=True, exist_ok=False)
    source = folder / f"build_{digest}.py"
    source.write_text(code, encoding="utf8")
    result = {
        "build_id": build_id,
        "parent_build_id": parent_build_id,
        "label": label,
        "status": "running",
        "source_code_path": str(source),
        "source_code_sha256": digest,
        "output_blend": str(folder / "scene.blend"),
        "created_unix": time.time(),
    }
    _json_write(folder / "build.json", result)
    try:
        result.update(
            _call(
                manager,
                "build_from_code",
                {
                    "code": code,
                    "working_dir": str(folder),
                    "output_blend": str(folder / "scene.blend"),
                },
            )
        )
        result["status"] = "completed"
    except BaseException as exc:
        result["status"] = "failed"
        result["error"] = {"type": type(exc).__name__, "message": str(exc)}
        _json_write(folder / "build.json", result)
        if isinstance(exc, ExecutionError):
            exc.details["build_id"] = build_id
        raise
    _json_write(folder / "build.json", result)
    return result


def _glb_follow_up(result, arguments):
    """Offer an opt-in copy only after inspection. Never relax a strict request."""
    if arguments.get("geometry_copy"):
        result["next_step"] = (
            "Use geometry_copy.geometry_path only for closed geometry. Inspect the render copy separately."
            if result["geometry_copy"]["status"] == "ready" else
            "Inspect the review-only pair and geometry_copy.untangle.metrics. Do not deliver it."
            if result["geometry_copy"].get("review_geometry_path") else
            "Geometry was withheld. Inspect geometry_copy.blockers. A render copy alone cannot clear this check."
        )
        return
    if arguments.get("strict"):
        return
    if arguments.get("review"):
        if result["candidate"]:
            result["next_step"] = (
                "Review candidate.path and candidate.residual_risks. Keep the source. "
                "This index cleanup does not certify closed geometry or appearance."
            )
        else:
            result["next_step"] = (
                "Preserve the original bytes. Inspect withheld_reason and the report "
                "before considering other edits."
            )
    elif not arguments.get("repair") and result.get("review_eligible"):
        # Use a new child of this call's fresh report directory. The worker
        # revalidates the source and refuses any existing destination on use.
        destination = Path(result["report_json"]).parent / "index-review"
        result["review_option"] = {
            "name": "mesh_glb_audit",
            "arguments": dict(arguments, review=True, out_dir=str(destination)),
        }
        result["next_step"] = (
            "If index cleanup is authorized for review, try review_option.arguments. "
            "A copy may be withheld. Keep any strict delivery requirement separate."
        )


def dispatch_agent_tool(
    request,
    workspace_root=None,
    blender_executable=None,
    timeout=90,
    allow_code_execution=False,
    live_directory=None,
):
    request_id = request.get("id") if isinstance(request, dict) else None
    try:
        if not isinstance(request, dict) or set(request) - {"id", "name", "arguments"}:
            raise ValueError("request contains unknown fields")
        if request_id is not None and (type(request_id) not in (int, str)):
            raise ValueError("id must be string or integer")
        name = request.get("name")
        args = deepcopy(request.get("arguments", {}))
        if not isinstance(name, str) or not isinstance(args, dict):
            raise ValueError("tool name and arguments must be string/object")
        schemas = {
            t["name"]: t
            for t in list_agent_tools(allow_code_execution=allow_code_execution)
        }
        if name not in schemas:
            raise ValueError("unknown or disabled agent tool")
        schema = schemas[name]["parameters"]
        try:
            _validate(args, schema)
            json.dumps(args, allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise RecoveryError(
                str(exc), code="invalid_arguments",
                next_step="Read this tool's input schema and correct the arguments. Do not repeat the unchanged request.",
                details={"tool": name},
            ) from exc
        if name == "mesh_check":
            from .cad import mesh_check

            return {"id": request_id, "ok": True, "result": mesh_check(**args)}
        if name in {t["name"] for t in list_repair_tools()}:
            if name == "mesh_capabilities" and args.get("backend") == "blender":
                root = workspace_root or str(Path.cwd() / "outputs" / "agent_workspace")
                result = WorkspaceManager(
                    root, blender_executable=blender_executable, timeout=timeout
                ).capabilities("blender")
                from .dependencies import dependency_report

                result.update(dependency_report("blender"))
                return {"id": request_id, "ok": True, "result": result}
            if name == "mesh_repair":
                root = (
                    workspace_root
                    or os.getenv("MESH_REPAIR_WORKSPACE")
                    or str(Path.cwd() / "outputs" / "agent_workspace")
                )
                WorkspaceManager(root).check_output_path(args["output_path"])
            return dispatch_tool(request)
        root = (
            workspace_root
            or os.getenv("MESH_REPAIR_WORKSPACE")
            or str(Path.cwd() / "outputs" / "agent_workspace")
        )
        manager = WorkspaceManager(
            root,
            blender_executable=blender_executable,
            timeout=timeout,
            allow_code_execution=allow_code_execution,
            live_directory=live_directory,
        )
        handlers = {
            "mesh_session_open": lambda **kw: _open_asset(manager, **kw),
            "mesh_session_inspect": manager.inspect,
            "mesh_apply": manager.apply,
            "mesh_branch": manager.fork,
            "mesh_operation_status": manager.operation_status,
            "mesh_apply_batch": manager.apply_batch,
            "mesh_elements": manager.elements,
            "mesh_verify": manager.verify,
            "mesh_finalize": manager.finalize,
            "mesh_restore": manager.restore,
            "mesh_export": manager.export,
            "mesh_set_backend": manager.set_backend,
            "mesh_observe": manager.observe,
            "mesh_sessions_list": manager.list_sessions,
            "mesh_review": manager.record_review,
            "mesh_export_trajectory": manager.export_trajectory,
            "blender_scene_info": lambda **kw: _scene_info(manager, **kw),
            "blender_open_object": lambda **kw: _open_object(manager, **kw),
            "blender_import_asset": lambda **kw: _import_asset(manager, **kw),
            "blender_apply_candidate": manager.apply_to_blender,
            "mesh_build_from_code": lambda **kw: _build(manager, **kw),
        }
        if name == "mesh_glb_audit":
            from .glb import run_glb

            for key in ("input_path", "out_dir"):
                if not Path(args[key]).is_absolute():
                    raise ValueError(f"Use an absolute local path for {key}.")
            manager.check_output_path(args["out_dir"])
            report = run_glb(**args)
            # Keep region detail in the offline reports, outside model context.
            result = {
                key: report[key] for key in (
                    "status", "source_sha256", "indexed", "positions", "risks",
                    "introduced_nonmanifold_vertices", "introduced_without_overfull_edge",
                    "source_status", "attributes", "scope", "not_checked",
                    "review", "review_eligible", "strict", "repair_requested",
                    "delivery_scope", "delivery_status", "verification",
                    "withheld_reason", "candidate", "report_json", "report_html",
                )
            }
            def summary(delta):
                return {k: v for k, v in delta.items() if k != "examples"}

            changes = report["vertex_changes"]
            result["vertex_changes"] = {
                "grouping": summary(changes["grouping"]),
                "copy": {k: summary(v) for k, v in changes["copy"].items()}
                if changes["copy"] else None,
            }
            if "geometry_copy" in report:
                pair = result["geometry_copy"] = dict(report["geometry_copy"])
                if pair["verification"]:
                    verified = pair["verification"]
                    pair["verification"] = dict(verified, self_intersections={
                        k: v for k, v in verified["self_intersections"].items()
                        if k not in ("pairs", "limitations")
                    })
            _glb_follow_up(result, args)
            result["seams"] = {
                key: value for key, value in report["seams"].items() if key != "examples"
            }
            if result["verification"]:
                checks = result["verification"]["self_intersections"]
                result["verification"] = {
                    **report["verification"],
                    "self_intersections": {
                        key: value for key, value in checks.items()
                        if key not in ("pairs", "limitations")
                    },
                }
        elif name == "mesh_auto_repair":
            from .auto_repair import auto_repair

            source = Path(args["input_path"]).expanduser()
            destination = args.get("output_dir") or source.with_name(
                source.stem + "-review"
            )
            manager.check_output_path(destination)
            result = auto_repair(**args)
            if "glb_status" in result:
                # Regions, raw contacts and vertex samples stay in the offline report.
                result.pop("regions", None)
                result.pop("vertex_changes", None)
                result["seams"].pop("examples", None)
                for item in (result, result.get("geometry_copy", {})):
                    if item.get("verification"):
                        item["verification"]["self_intersections"].pop("pairs", None)
        elif name == "mesh_fix":
            from .cad import mesh_fix

            result = mesh_fix(manager, **args)
        elif name == "mesh_compare":
            from .cad import compare_candidates

            result = compare_candidates(manager, **args)
        elif name == "mesh_deliver":
            from .cad import mesh_deliver

            result = mesh_deliver(manager, **args)
        elif name == "mesh_explore":
            decisions = args.pop("decisions", None)
            planner = None
            if decisions is not None:
                from .planners import ScriptedPlanner

                planner = ScriptedPlanner(decisions)
            result = manager.explore(**args, planner=planner)
        elif name == "blender_audit_attributes":
            live = args.pop("live", False)
            if not live and not args.get("blend_path"):
                raise ValueError("provide blend_path or live=True")
            result = _call(manager, "audit_attributes", args, live)
        elif name == "blender_live_result":
            if not manager.live_directory:
                raise ValueError("configure --live-directory explicitly")
            from .runtime import LiveBlenderClient

            reply = LiveBlenderClient(manager.live_directory, timeout=timeout).result(
                args["request_id"]
            )
            if not reply.get("ok"):
                raise ExecutionError(reply["error"])
            result = reply["result"]
        elif name == "mesh_read_build":
            build_id = _identifier(args["build_id"])
            folder = manager.root / "builds" / build_id
            data = json.loads((folder / "build.json").read_text())
            codepath = Path(data["source_code_path"]).resolve()
            if not codepath.is_relative_to(folder):
                raise ValueError("build source outside its audit directory")
            # Character offsets are stable across UTF-8 multibyte characters;
            # newline='' also keeps audited CRLF/LF bytes from being normalized.
            with codepath.open("r", encoding="utf8", newline="") as stream:
                code = stream.read()
            offset = args.get("offset", 0)
            limit = args.get("limit", 65536)
            if offset > len(code):
                raise ValueError("offset exceeds audited source length")
            fragment = code[offset : offset + limit]
            next_offset = (
                offset + len(fragment) if offset + len(fragment) < len(code) else None
            )
            result = {
                "build": data,
                "code": fragment,
                "offset": offset,
                "total_length": len(code),
                "next_offset": next_offset,
                "truncated": next_offset is not None,
            }
        elif name == "mesh_builds_list":
            rows = []
            for path in sorted((manager.root / "builds").glob("*/build.json")):
                record = json.loads(path.read_text())
                rows.append(
                    {
                        k: record.get(k)
                        for k in (
                            "build_id",
                            "parent_build_id",
                            "status",
                            "label",
                            "source_code_sha256",
                            "output_blend",
                            "created_unix",
                        )
                    }
                )
            result = {"builds": rows, "running_may_mean_interrupted": True}
        elif name in (
            "blender_inspect_interactions",
            "blender_combine_objects",
            "blender_transfer_attributes",
        ):
            options = dict(args)
            live = options.pop("live", False)
            if not live and not options.get("blend_path"):
                raise ValueError("provide blend_path or live=True")
            command = {
                "blender_inspect_interactions": "inspect_interactions",
                "blender_combine_objects": "combine_objects",
                "blender_transfer_attributes": "transfer_attributes",
            }[name]
            if name in ("blender_transfer_attributes", "blender_combine_objects"):
                manager.check_output_path(options["output_blend"])
            result = _call(manager, command, options, live)
        elif name == "mesh_benchmark":
            result = manager.benchmark(**args)
        else:
            result = handlers[name](**args)
        return {"id": request_id, "ok": True, "result": result}
    except Exception as exc:
        return {
            "id": request_id if type(request_id) in (int, str) else None,
            "ok": False,
            "error": {
                "code": getattr(exc, "code", "agent_tool_error"),
                "message": str(exc),
                "error_type": type(exc).__name__,
                **recovery_fields(exc),
            },
        }
