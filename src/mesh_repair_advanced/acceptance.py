"""Version-bound delivery evidence for an explicitly specified geometry task."""

from copy import deepcopy
import hashlib
import json

from .arguments import validate_arguments
from .io import AssetIOError
from .verification import validate_design_constraints, verification_schema, verify_mesh


def contract_schema():
    schema = verification_schema()
    schema["description"] = (
        "Fixed checks and budgets in the input mesh coordinate system, bound at session creation."
    )
    return schema


def freeze_contract(options, policy):
    schema = contract_schema()
    validate_arguments(options, schema, "acceptance")
    frozen = {
        name: spec["default"]
        for name, spec in schema["properties"].items()
        if "default" in spec
    }
    frozen.update(deepcopy(options))
    if policy.require_closed:
        if options.get("require_closed") is False:
            raise ValueError(
                "The acceptance contract must preserve the closed-solid policy"
            )
        frozen["require_closed"] = True
    if frozen["tolerance"] <= 0 or frozen.get("min_thickness", 1) <= 0:
        raise ValueError("tolerance and any minimum thickness must be positive")
    validate_design_constraints(frozen)
    if "expected_dimensions" in frozen:
        frozen.setdefault("dimension_tolerance", 1e-8)
    if "bounds" in frozen:
        from .localization import _bounds

        _bounds(frozen["bounds"])
    return frozen


def verify_stl_readback(mesh, status, contract, reference=None):
    """Recheck the staged STL without replacing the snapshot's evidence or verdict."""
    report = verify_mesh(mesh, reference=reference, options=contract)
    checks = {key: item["status"] for key, item in report["checks"].items()}
    if report["status"] == "fail":
        failed = ", ".join(k for k, v in checks.items() if v == "fail")
        raise AssetIOError(f"STL readback failed checks: {failed}")
    topology = report["metrics"]["topology"]
    # Quantization or a limited search can require further review. A clean
    # readback cannot clear an existing review requirement on the source.
    if report["status"] == "unknown" or topology["inward_components"]:
        status = "needs_review"
    return {
        "status": status,
        "fingerprint": report["fingerprint"],
        "stl_readback": mesh.metadata.get("stl_readback"),
        "checks": checks,
        "num_components": topology["num_components"],
        "boundary_edges": topology["boundary_edges"],
        "euler_characteristic": topology["euler_characteristic"],
        "genus": topology["genus"],
    }


def evaluate(session_id, version, session, reference, contract):
    mesh = session.mesh
    report = verify_mesh(mesh, reference=reference, options=contract)
    geometry, _ = session.review_status()
    _, reasons = session.review_status(
        independent_intersection_pass=report["checks"]["self_intersections"]["status"]
        == "pass"
    )
    if geometry == "failed" or report["status"] == "fail":
        delivery = "failed"
    elif reasons or report["status"] == "unknown":
        delivery = "needs_review"
    else:
        delivery = "ready"
    source = mesh.metadata.get("blender_source", {})
    space = source.get(
        "coordinate_space", mesh.metadata.get("coordinate_space", "input_coordinates")
    )
    evidence = {
        "coordinate_context": {
            "space": space,
            "matrix_world": source.get("matrix_world"),
            "scene_scale_length": source.get("scene_scale_length"),
        },
        "session_id": session_id,
        "version": version,
        "backend": session.backend.name,
        "fingerprint": report["fingerprint"],
        "reference_fingerprint": report["reference_fingerprint"],
        "coordinate_space": space,
        "contract": contract,
        "geometry_status": geometry,
        "verification": report,
        "delivery": {
            "status": delivery,
            "review_reasons": reasons,
            "scope": "declared geometry checks",
        },
    }
    data = json.dumps(
        evidence, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()
    evidence["evidence_id"] = hashlib.sha256(data).hexdigest()
    return evidence
