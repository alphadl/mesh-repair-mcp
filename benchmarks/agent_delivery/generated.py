"""Whole-file natural measurements. No assumed intent labels or simulated model."""

import hashlib
import json
from pathlib import Path
import time

from .oracle import allowed_cleanup


def run(inputs, out, index):
    from mesh_repair_advanced.glb import run_glb

    path = Path(__file__).resolve().parents[1] / "generated" / "results.json"
    source = json.loads(path.read_text(encoding="utf-8"))["native"]
    rows = [x for x in source if index is None or x["id"] == index]
    if not rows:
        raise ValueError("Unknown generated asset ID")
    out.mkdir(exist_ok=True, parents=True)
    for spec in rows:
        name = f"{spec['id']:03d}"
        raw_path = inputs / (name + ".glb")
        raw = raw_path.read_bytes()
        if len(raw) != spec["size"] or hashlib.sha256(raw).hexdigest() != spec["sha256"]:
            raise ValueError("GLB hash or length mismatch for " + name)
        start = time.perf_counter()
        report = run_glb(raw_path, out / name, repair=True)
        seconds = time.perf_counter() - start
        unchanged = hashlib.sha256(raw_path.read_bytes()).hexdigest() == spec["sha256"]
        # Preserve the pinned edge study schema. Vertex data is measured
        # separately by benchmarks/generated/recount.py.
        historical = {
            view: {k: v for k, v in report[view].items()
                   if k not in ("nonmanifold_vertices", "vertex_links")}
            for view in ("indexed", "positions")
        }
        item = {
            "id": spec["id"], "model": spec["model"], "sha256": spec["sha256"],
            "status": report["status"], "source_status": report["source_status"],
            "unchanged": unchanged, **historical,
            "risks": report["risks"], "withheld_reason": report["withheld_reason"],
            "seams": {k: v for k, v in report["seams"].items() if k != "examples"},
            "attributes": report["attributes"], "seconds": round(seconds, 6),
            "same_metrics": all(historical[k] == spec[k] for k in ("indexed", "positions")),
            "candidate": None,
        }
        valid = unchanged and report["source_sha256"] == spec["sha256"]
        if report["candidate"] is not None:
            path = out / name / "candidate.glb"
            copy = path.read_bytes()
            oracle = allowed_cleanup(raw, copy)
            oracle["sha256"] = hashlib.sha256(copy).hexdigest()
            item["candidate"] = oracle
            valid &= (oracle["attributes_preserved"] and oracle["indexed_surface_preserved"]
                      and oracle["removed_faces"] > 0
                      and oracle["sha256"] == report["candidate"]["sha256"])
        else:
            valid &= not (out / name / "candidate.glb").exists()
        print("DELIVERY_ROW", json.dumps(item, separators=(",", ":"), allow_nan=False), flush=True)
        if not valid:
            raise ValueError("Whole-asset integrity failed for " + name)
