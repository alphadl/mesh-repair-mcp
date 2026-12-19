"""File checks and a conservative CAD workflow built on existing delivery gates."""

from pathlib import Path

from .acceptance import evaluate, freeze_contract
from .core import RepairSession
from .io import load_mesh
from .models import RepairPolicy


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
    # Raw backend diagnostics include an unchecked self-intersection field.
    # Report the independent verifier's verdict once, in checks, instead.
    return {
        "input_path": str(Path(input_path).expanduser().resolve()),
        "status": delivery["status"],
        "fingerprint": evidence["fingerprint"],
        "checks": checks,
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


def mesh_check(input_path, *, acceptance=None, profile="solid", reference_path=None):
    """Check a local file in memory. Never use the input itself as a missing reference."""
    policy = RepairPolicy.for_profile(profile)
    contract = freeze_contract({} if acceptance is None else acceptance, policy)
    mesh = load_mesh(input_path)
    session = RepairSession(mesh, backend="numpy", policy=policy)
    reference = load_mesh(reference_path) if reference_path is not None else None
    evidence = evaluate(None, 0, session, reference, contract)
    return _summary(input_path, evidence)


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
        [{"operation": "clean"}, {"operation": "orient"}],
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
    return manager.export(session_id, output_path, expected_version=expected_version)
