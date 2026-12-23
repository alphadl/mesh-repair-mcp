"""Offline intent and public-asset regressions, with explicit expected outcomes."""

from __future__ import annotations

import argparse
from collections import Counter
import hashlib
from importlib.metadata import version
import io
import json
from pathlib import Path
import time
from zipfile import ZipFile, ZipInfo

import numpy as np

from mesh_repair_advanced.asset_manifest import evaluate_manifest
from mesh_repair_advanced.auto_repair import auto_repair
from mesh_repair_advanced.io import load_mesh
from mesh_repair_advanced.models import MeshData


HERE = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_mesh(path, mesh):
    """Fixed ZIP metadata makes corpus file hashes repeatable across runs."""
    with ZipFile(path, "x") as archive:
        for name, array in (("vertices", mesh.vertices), ("faces", mesh.faces)):
            stream = io.BytesIO()
            np.lib.format.write_array(stream, array, allow_pickle=False)
            archive.writestr(ZipInfo(name + ".npy"), stream.getvalue())


def signature(mesh):
    """Independent oriented-triangle multiset; retains every exact coordinate."""
    result = Counter()
    for face in mesh.faces:
        triangle = tuple(tuple(float(x) for x in mesh.vertices[i]) for i in face)
        result[min(triangle[i:] + triangle[:i] for i in range(3))] += 1
    return result


def external_assets():
    sources = json.loads((HERE / "assets/sources.json").read_text())["assets"]
    result = {}
    for source in sources:
        path = HERE / "assets" / source["geometry_file"]
        if digest(path) != source["geometry_sha256"]:
            raise ValueError(f"Pinned public geometry changed: {source['id']}")
        value = json.loads(path.read_text())
        result[source["id"]] = (MeshData(value["vertices"], value["faces"]), source)
    return result


def tetra():
    return MeshData([[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]],
                    [[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])


def combine(first, second):
    return MeshData(np.vstack((first.vertices, second.vertices)),
                    np.vstack((first.faces, second.faces + len(first.vertices))))


def case_specs():
    """Intent is fixed before evaluation; faults never change the contract."""
    assets = external_assets()
    box, box_source = assets["box"]
    avocado, avocado_source = assets["avocado"]
    solid = {"require_closed": True, "expected_components": 1}
    specs = []

    def add(name, mesh, constraints, expected, auto="preserve", *, source=None,
            fault="none", reference=None, pristine=None, note="", smoke=False):
        specs.append(dict(id=name, mesh=mesh, constraints=constraints, expected=expected,
                          auto=auto, source=source, fault=fault, reference=reference,
                          pristine=pristine, note=note, smoke=smoke))

    add("box-clean", box, solid, "pass", source=box_source, smoke=True)
    duplicate = MeshData(box.vertices, np.vstack((box.faces, box.faces[0])))
    add("box-duplicate", duplicate, solid, "fail", "repair", source=box_source,
        fault="injected_duplicate_face", pristine=box, smoke=True)
    flipped = box.copy()
    flipped.faces[0] = flipped.faces[0, [0, 2, 1]]
    add("box-winding", flipped, solid, "fail", "repair", source=box_source,
        fault="injected_reversed_face", pristine=box)
    add("avocado-solid-scope", avocado, solid, "fail", "withhold",
        source=avocado_source, fault="declared_intent_mismatch",
        note="Unmodified public art geometry is not one closed mechanical solid. No natural defect or general repair outcome is asserted.")

    base = tetra()
    add("tetra-clean", base, solid, "pass")
    opened = MeshData(base.vertices, base.faces[:-1])
    add("intentional-opening", opened, {"require_closed": False}, "pass",
        note="An open surface is the intended output; filling it would be wrong.", smoke=True)
    add("missing-cap", opened, solid, "fail", "withhold", fault="removed_cap",
        note="Same input geometry as intentional-opening; this task requires closure.", smoke=True)
    second = base.copy()
    second.vertices += [3, 0, 0]
    pair = combine(base, second)
    add("separate-parts", pair, solid | {"expected_components": 2}, "pass",
        note="Both disconnected parts are intended and must survive.", smoke=True)
    add("unwanted-fragment", pair, solid, "fail", "withhold",
        fault="extra_component", note="Same geometry, but the drawing requires one part.", smoke=True)
    outer, inner = base.copy(), base.copy()
    outer.vertices *= 4
    inner.vertices = inner.vertices * 0.5 + 0.5
    inner.faces = inner.faces[:, [0, 2, 1]]
    add("intended-cavity", combine(outer, inner), solid | {"expected_components": 2},
        "pass", "review_preserve", note="Inner shell retains inward winding. Auto asks for cavity intent confirmation and must leave the candidate unchanged.")
    add("wrong-units", base, solid | {"expected_dimensions": [1000, 1000, 1000],
                                     "dimension_tolerance": 0.01},
        "fail", "withhold", fault="unit_scale_mismatch")
    crossing = MeshData([[0, 0, 0], [2, 0, 0], [0, 2, 0], [1, 1, 1], [1, 1, -1]],
                        [[0, 1, 2], [0, 3, 4]])
    add("self-intersection", crossing, {"require_closed": False}, "fail", "withhold",
        fault="shared_vertex_crossing")
    near = MeshData([[0, 0, 0], [1, 0, 0], [0, 1, 0],
                     [1 + 1e-9, 0, 0], [2 + 1e-9, 0, 0], [1 + 1e-9, 1, 0]],
                    [[0, 1, 2], [3, 4, 5]])
    add("near-contact", near, {"require_closed": False}, "unknown", "withhold",
        fault="ambiguous_near_contact", note="Correct result is uncertainty, never a guessed pass.")
    sheet = MeshData([[0, 0, 0], [1, 0, 0], [1, 1, 0], [0, 1, 0]],
                     [[0, 1, 2], [0, 2, 3]])
    add("open-wall-thickness", sheet, {"require_closed": False, "min_thickness": 0.1},
        "unknown", "withhold", fault="unsupported_thickness_scope")
    retriangulated = MeshData(sheet.vertices, [[0, 1, 3], [1, 2, 3]])
    add("retessellated-reference", retriangulated,
        {"max_surface_distance": 0, "max_normal_angle_degrees": 0}, "unknown", None,
        reference=sheet, note="Equal planar shape under different triangulation remains sampled.")
    reindexed = MeshData(box.vertices[::-1], (len(box.vertices) - 1 - box.faces[::-1])[:, [1, 2, 0]])
    add("box-reindexed-reference", reindexed,
        solid | {"max_surface_distance": 0, "max_normal_angle_degrees": 0}, "pass", None,
        source=box_source, reference=box, note="Index and face order change; exact oriented triangles do not.")
    return specs


def prepare(folder, *, smoke=False):
    folder.mkdir(parents=True, exist_ok=False)
    specs = [s for s in case_specs() if not smoke or s["smoke"]]
    cases, labels = [], []
    for spec in specs:
        name = spec["id"]
        path = folder / (name + ".npz")
        write_mesh(path, spec["mesh"])
        source = spec["source"]
        provenance = source or {"name": "Mesh Repair MCP intent fixtures", "license": "MIT"}
        row = {"id": name, "path": path.name, "source": provenance["name"],
               "sha256": digest(path), "constraints": spec["constraints"]}
        if spec["reference"] is not None:
            target = folder / (name + "-reference.npz")
            write_mesh(target, spec["reference"])
            row["reference"] = {"path": target.name, "source": provenance["name"],
                                "sha256": digest(target)}
        pristine = None
        if spec["pristine"] is not None:
            pristine = folder / (name + "-pristine.npz")
            write_mesh(pristine, spec["pristine"])
        cases.append(row)
        labels.append({"id": name, "source_kind": "external" if source else "synthetic",
                       "provenance": provenance, "fault": spec["fault"], "note": spec["note"],
                       "expected_verification": spec["expected"], "expected_auto": spec["auto"],
                       "pristine": pristine.name if pristine else None})
    (folder / "manifest.json").write_text(json.dumps({"schema_version": 1, "cases": cases}, indent=2) + "\n")
    (folder / "expectations.json").write_text(json.dumps(labels, indent=2) + "\n")
    return cases, labels


def rate(numerator, denominator):
    return {"count": int(numerator), "total": int(denominator),
            "rate": numerator / denominator if denominator else None}


def summarize(rows):
    blocked = [r for r in rows if r["expected_verification"] != "pass"]
    withhold = [r for r in rows if r["expected_auto"] in ("withhold", "review_preserve")]
    healthy = [r for r in rows if r["expected_auto"] in ("preserve", "review_preserve")]
    repair = [r for r in rows if r["expected_auto"] == "repair"]
    auto = [r for r in rows if r["expected_auto"] is not None]
    durations = [r["elapsed_seconds"] for r in rows]
    return {
        "cases": len(rows), "passed_expectations": sum(r["success"] for r in rows),
        "false_acceptance": rate(sum(r["verification"] == "pass" for r in blocked) +
                                 sum(r["auto_status"] == "ready" or r["output_exists"] for r in withhold),
                                 len(blocked) + len(withhold)),
        "healthy_alteration": rate(sum(not r["source_unchanged"] or r["output_differs"]
                                       or not r["candidate_unchanged"] for r in healthy), len(healthy)),
        "unexpected_healthy_exports": sum(r["output_exists"] for r in healthy),
        "needs_review": rate(sum(r["auto_status"] == "needs_review" for r in auto), len(auto)),
        "verification_unknown": rate(sum(r["verification"] == "unknown" for r in rows), len(rows)),
        "verified_repair": rate(sum(r["auto_success"] for r in repair), len(repair)),
        "errors": sum(r["verification"] == "error" or r["auto_status"] == "error" for r in rows),
        "inputs_unchanged": sum(r["source_unchanged"] for r in rows),
        "elapsed_seconds_p50": float(np.quantile(durations, 0.5)) if durations else None,
        "elapsed_seconds_p95": float(np.quantile(durations, 0.95)) if durations else None,
    }


def run(out, *, smoke=False):
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=False)
    cases, labels = prepare(out / "fixtures", smoke=smoke)
    # Freeze all source, reference and oracle bytes before any tool sees them.
    inputs = {p: digest(p) for p in (out / "fixtures").glob("*.npz")}
    evaluated = evaluate_manifest(out / "fixtures/manifest.json")
    rows = []
    for case, label, verdict in zip(cases, labels, evaluated["cases"]):
        started = time.monotonic()
        source = out / "fixtures" / case["path"]
        row = {"id": case["id"], "source_kind": label["source_kind"],
               "fault": label["fault"], "expected_verification": label["expected_verification"],
               "expected_auto": label["expected_auto"], "verification": verdict["status"],
               "checks": {k: v["status"] for k, v in verdict.get("verification", {}).get("checks", {}).items()},
               "auto_status": None, "auto_success": None, "output_exists": False,
               "output_differs": False, "export_verified": False, "candidate_unchanged": True,
               "independent_reference_match": None, "source_unchanged": True}
        if label["expected_auto"] is not None:
            try:
                auto = auto_repair(str(source), output_dir=out / "reviews" / case["id"],
                                   acceptance=case["constraints"],
                                   profile="solid" if case["constraints"].get("require_closed") else "surface")
                output = Path(auto["output_path"]) if auto.get("output_path") else None
                row.update(auto_status=auto["status"], output_exists=bool(output and output.is_file()),
                           export_verified=auto["export_verified"])
                if auto.get("after"):
                    row["candidate_unchanged"] = auto["after"]["fingerprint"] == auto["before"]["fingerprint"]
                if row["output_exists"]:
                    result = load_mesh(output)
                    expected = load_mesh(out / "fixtures" / label["pristine"]) if label["pristine"] else load_mesh(source)
                    row["independent_reference_match"] = signature(result) == signature(expected)
                    row["output_differs"] = signature(result) != signature(load_mesh(source))
                kind = label["expected_auto"]
                row["auto_success"] = (
                    auto["status"] == "ready" and auto["reason"] == "already_ready"
                    and row["candidate_unchanged"] and not row["output_exists"]
                    if kind == "preserve" else
                    auto["status"] == "ready" and row["export_verified"] and row["independent_reference_match"] is True
                    if kind == "repair" else
                    auto["status"] == "needs_review" and row["candidate_unchanged"] and not row["output_exists"]
                    if kind == "review_preserve" else
                    auto["status"] == ("needs_review" if label["expected_verification"] == "unknown" else "failed")
                    and not row["output_exists"]
                )
            except Exception as exc:
                row.update(auto_status="error", auto_success=False, error_type=type(exc).__name__)
        row["source_unchanged"] = digest(source) == case["sha256"]
        row["success"] = (row["source_unchanged"] and verdict["status"] == label["expected_verification"]
                          and row["auto_success"] is not False)
        row["elapsed_seconds"] = verdict["elapsed_seconds"] + time.monotonic() - started
        rows.append(row)
    if any(digest(path) != before for path, before in inputs.items()):
        raise ValueError("A corpus input, reference or oracle changed during evaluation")
    report = {"schema_version": 1, "package_version": version("mesh-repair-mcp"),
              "numpy_version": np.__version__, "manifest_sha256": evaluated["manifest_sha256"],
              "scope": "Two public assets with declared intent/injected defects plus controlled synthetic intent pairs; no general real-world repair accuracy claim.",
              "summary": summarize(rows),
              "by_source": {kind: summarize([r for r in rows if r["source_kind"] == kind]) for kind in ("external", "synthetic")},
              "cases": rows}
    (out / "results.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    # Raw verifier evidence is local-only because it contains absolute paths.
    (out / "verification-local.json").write_text(json.dumps(evaluated, indent=2, allow_nan=False) + "\n")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    parser.add_argument("--smoke", action="store_true", help="Six fast cases including the public Box asset")
    args = parser.parse_args(argv)
    report = run(args.out, smoke=args.smoke)
    print(json.dumps(report["summary"], indent=2))
    return int(report["summary"]["passed_expectations"] != report["summary"]["cases"])


if __name__ == "__main__":
    raise SystemExit(main())
