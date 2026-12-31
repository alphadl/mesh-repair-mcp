"""File checks and a conservative CAD workflow built on existing delivery gates."""

from copy import deepcopy
from pathlib import Path

from .acceptance import evaluate, freeze_contract
from .core import RepairSession
from .cleanup import cleanup_operations
from .io import AssetIOError, load_mesh
from .models import RepairPolicy
from .errors import RecoveryError, StaleVersionError


GLB_GUIDANCE = (
    "For a read-only GLB audit, run mesh-repair glb model.glb --out-dir review "
    "or use mesh_glb_audit in the Full MCP catalog."
)


def _summary(input_path, evidence):
    report = evidence["verification"]
    delivery = evidence["delivery"]
    checks = report["checks"]
    topology = report["metrics"]["topology"]
    failed = [key for key, check in checks.items() if check["status"] == "fail"]
    unknown = [key for key, check in checks.items() if check["status"] == "unknown"]
    if delivery["status"] == "ready":
        next_step = "Declared geometry checks passed. Review any unmeasured design requirements."
    elif failed:
        next_step = "Inspect the failed checks. Correct design errors in the CAD source and re-export."
    else:
        next_step = (
            "Inspect the review reasons and any incomplete checks before delivery."
        )
    # Keep the verifier's own coverage and face witnesses next to its verdict.
    from .backends.numpy_backend import intersection_fields

    intersections = intersection_fields(report["metrics"]["intersections"])
    return {
        "input_path": str(Path(input_path).expanduser().resolve()),
        "status": delivery["status"],
        "fingerprint": evidence["fingerprint"],
        "checks": checks,
        "intersections": intersections["self_intersection_details"],
        "failed_checks": failed,
        "unknown_checks": unknown,
        "review_reasons": delivery["review_reasons"],
        "topology": {
            key: topology[key]
            for key in (
                "num_vertices",
                "num_faces",
                "num_components",
                "is_closed",
                "boundary_edges",
                "non_manifold_edges",
                "non_manifold_vertices",
                "inward_components",
                "degenerate_faces",
                "duplicate_faces",
                "winding_consistent",
                "genus",
                "euler_characteristic",
            )
        },
        "coverage": report["coverage"],
        "next_step": next_step,
    }


def _scope(options):
    # Search budgets, numeric tolerances and profile options alone do not
    # describe the part the user intended to design.
    design = {
        "bounds",
        "min_thickness",
        "max_surface_distance",
        "max_normal_angle_degrees",
    }
    if design.intersection(options) or any(k.startswith("expected_") for k in options):
        return "declared_geometry"
    return "geometry_only"


def _file_acceptance(acceptance, source, reference):
    """Bind an independent reference to actual checks for both file entry points."""
    options = {} if acceptance is None else deepcopy(acceptance)
    if reference is None:
        return options
    if not isinstance(options, dict):
        raise ValueError("acceptance must be an object")
    try:
        same = Path(reference).expanduser().samefile(Path(source).expanduser())
    except FileNotFoundError:
        # Let the format reader produce its normal missing-input diagnostic.
        same = False
    if same:
        raise ValueError("Use an independent reference file, never the input itself")
    # An explicit distance-only or normal-only request stays single-purpose.
    if not {"max_surface_distance", "max_normal_angle_degrees"}.intersection(options):
        options.update(max_surface_distance=0, max_normal_angle_degrees=0)
    return options


def _check_input(path):
    # Support the same plain triangles as auto repair in the NumPy-only install.
    # Attribute-bearing or polygonal files retain the existing advanced checks.
    if (
        isinstance(path, (str, Path))
        and "://" not in str(path)
        and Path(path).suffix.lower() == ".obj"
    ):
        from agentic_mesh.io import load_mesh as read_plain
        from .models import MeshData

        try:
            surface = read_plain(path)
        except FileNotFoundError as exc:
            raise RecoveryError(
                f"Input asset does not exist: {path}", code="input_not_found",
                next_step="Confirm the local file exists and correct input_path before retrying. Do not create a placeholder mesh.",
                details={"input_path": str(Path(path).expanduser().resolve())},
            ) from exc
        except ValueError:
            try:
                return load_mesh(path)
            except AssetIOError as exc:
                if "geometry_only=True" not in str(exc):
                    raise
                guidance = ("Use mesh_file_inspect for a geometry-only view, or open a "
                            "Blender session to preserve supported scene attributes.")
                raise AssetIOError(
                    "This OBJ contains attributes outside the mesh_check geometry scope. " + guidance,
                    code=exc.code, next_step=guidance, details=exc.details,
                ) from exc
        return MeshData(surface.points, surface.triangles)
    try:
        return load_mesh(path)
    except AssetIOError as exc:
        if (
            exc.code == "input_not_found"
            or not isinstance(path, (str, Path))
            or Path(path).suffix.lower() != ".glb"
        ):
            raise
        raise AssetIOError(
            f"{exc} {GLB_GUIDANCE}", code=exc.code, next_step=GLB_GUIDANCE,
            details=exc.details,
        ) from exc


def mesh_check(
    input_path=None,
    *,
    acceptance=None,
    profile="solid",
    reference_path=None,
    requirements=None,
    plan=None,
    expected_plan_id=None,
):
    """Check a local file in memory. Never use the input itself as a missing reference."""
    from .plans import corrections, make_plan, resolve_drawing

    if input_path is None:
        if (
            requirements is None
            or profile != "solid"
            or any(
                v is not None
                for v in (acceptance, reference_path, plan, expected_plan_id)
            )
        ):
            raise ValueError(
                "Provide input_path or only requirements to prepare a drawing."
            )
        return make_plan(requirements)
    acceptance, binding = resolve_drawing(
        acceptance, profile, plan, requirements, expected_plan_id
    )
    if binding.get("status") == "needs_review":
        return binding
    policy = RepairPolicy.for_profile(profile)
    options = _file_acceptance(acceptance, input_path, reference_path)
    contract = freeze_contract(options, policy)
    mesh = _check_input(input_path)
    session = RepairSession(mesh, backend="numpy", policy=policy)
    reference = _check_input(reference_path) if reference_path is not None else None
    evidence = evaluate(None, 0, session, reference, contract)
    result = _summary(input_path, evidence)
    result["scope"] = _scope(options)
    result.update(binding)
    if binding:
        result["cad_corrections"] = corrections(result, acceptance)
    return result


def mesh_fix(manager, input_path, *, acceptance=None, profile="solid"):
    """Keep a baseline and one guarded candidate for comparison and delivery."""
    original = manager.open(
        input_path,
        backend="numpy",
        profile=profile,
        policy={"allow_fill_holes": False},
        origin={
            "input_path": str(Path(input_path).expanduser().resolve()),
            "workflow": "mesh_fix",
        },
        acceptance={} if acceptance is None else acceptance,
    )["session_id"]
    candidate = manager.fork(original, version=0)["session_id"]
    edit = manager.apply_batch(
        candidate,
        cleanup_operations(),
        expected_version=0,
    )
    evidence = manager.finalize(candidate, expected_version=edit["version"])
    return {
        **_summary(input_path, evidence),
        "session_id": candidate,
        "original_session_id": original,
        "session_ids": [original, candidate],
        "version": evidence["version"],
        "evidence_id": evidence["evidence_id"],
        "edit_status": edit["event"]["status"],
        "exact_indexed_surface": edit["event"].get("shape_change", {}).get(
            "exact_indexed_surface"
        ),
        "edit_reasons": edit["event"].get("reasons", []),
    }


def compare_candidates(manager, session_ids):
    """Keep ranking geometric and distinguish the independent CAD verdict."""
    comparison = manager.compare(session_ids)
    for item in comparison["candidates"]:
        sid = item["session_id"]
        if manager._read(sid)["origin"].get("workflow") == "mesh_fix":
            evidence = manager.finalize(sid, expected_version=item["version"])
            item["delivery_status"] = evidence["delivery"]["status"]
            item["evidence_id"] = evidence["evidence_id"]
    return comparison


def mesh_deliver(manager, session_id, output_path, *, expected_version):
    """Only publish a version-bound, contracted candidate to a fresh path."""
    if Path(output_path).expanduser().resolve().suffix.lower() not in {".stl", ".npz"}:
        raise ValueError("mesh_deliver requires a new STL or NPZ path")
    manifest = manager._read(session_id)
    if manifest["origin"].get("workflow") != "mesh_fix" or not manifest["parent"]:
        raise ValueError("Use the candidate session_id returned by mesh_fix")
    try:
        return manager.export(session_id, output_path, expected_version=expected_version)
    except StaleVersionError as exc:
        exc.next_step = "Call mesh_compare with these session_ids, inspect the candidate's delivery_status, and use its observed version only if ready."
        exc.details["session_ids"] = [manifest["parent"]["session_id"], session_id]
        raise
