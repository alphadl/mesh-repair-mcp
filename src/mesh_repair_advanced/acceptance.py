"""Version-bound delivery evidence for an explicitly specified geometry task."""

from copy import deepcopy
import hashlib
import json

import numpy as np

from .arguments import validate_arguments
from .io import AssetIOError
from .verification import verification_schema, verify_mesh


def contract_schema():
    schema = verification_schema()
    schema["properties"].update(
        {
            "expected_dimensions": {
                "type": "array",
                "minItems": 3,
                "maxItems": 3,
                "items": {"type": "number", "minimum": 0},
            },
            "dimension_tolerance": {"type": "number", "minimum": 0},
        }
    )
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
    if "dimension_tolerance" in frozen and "expected_dimensions" not in frozen:
        raise ValueError("dimension_tolerance requires expected_dimensions")
    if "expected_dimensions" in frozen:
        frozen.setdefault("dimension_tolerance", 1e-8)
    if "bounds" in frozen:
        from .localization import _bounds

        _bounds(frozen["bounds"])
    return frozen


def _verify_contract(mesh, reference, contract):
    options = {
        name: value
        for name, value in contract.items()
        if name not in {"expected_dimensions", "dimension_tolerance"}
    }
    report = verify_mesh(mesh, reference=reference, options=options)
    if "expected_dimensions" in contract:
        expected = np.array(contract["expected_dimensions"])
        actual = np.ptp(mesh.vertices[np.unique(mesh.faces)], axis=0)
        tolerance = contract["dimension_tolerance"]
        passed = bool(np.all(np.abs(actual - expected) <= tolerance))
        report["checks"]["dimensions"] = {
            "status": "pass" if passed else "fail",
            "coverage": "vertices_referenced_by_faces",
            "expected": expected.tolist(),
            "actual": actual.tolist(),
            "absolute_tolerance": tolerance,
        }
        if not passed:
            report["status"] = "fail"
    return report


def verify_stl_readback(mesh, status, contract, reference=None):
    """Recheck the staged STL without replacing the snapshot's evidence or verdict."""
    report = _verify_contract(mesh, reference, contract)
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
        "checks": checks,
        "num_components": topology["num_components"],
        "boundary_edges": topology["boundary_edges"],
        "euler_characteristic": topology["euler_characteristic"],
        "genus": topology["genus"],
    }


def evaluate(session_id, version, session, reference, contract):
    mesh = session.mesh
    report = _verify_contract(mesh, reference, contract)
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
