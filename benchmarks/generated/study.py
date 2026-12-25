"""Validate the pinned study and optionally build the bilingual report."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
if not __package__:
    sys.path.insert(0, str(HERE.parents[1]))

from agentic_mesh.glb_demo import textured_sample
from mesh_repair_advanced.glb import run_glb


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check(data):
    corpus = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
    require(data["revision"] == corpus["revision"], "Wrong source revision")
    for name in ("delivery", "intersections"):
        require([r["id"] for r in data[name]] == list(range(100)), f"Incomplete {name} IDs")
        require(type(data["runs"][name]) is int and data["runs"][name] > 0, "Missing run ID")
    for spec, audit, search in zip(corpus["native"], data["delivery"], data["intersections"]):
        label = f'asset {spec["id"]}'
        require(audit["unchanged"] and audit["same_metrics"], label)
        require(all(audit[k] == spec[k] for k in ("model", "prompt", "sha256", "indexed", "positions")), label)
        item = audit["candidate"]
        require(audit["status"] in {"pass", "failed", "needs_review", "repaired"}, label)
        require((item is not None) == (audit["status"] == "repaired"), label)
        if item:
            require(item["attributes_preserved"] and item["indexed_surface_preserved"]
                    and item["removed_faces"] > 0 and item["sha256"] != spec["sha256"], label)
        else:
            require(audit["source_status"] == audit["status"], label)
        for profile, seconds in (("baseline", 20), ("optimized", 20), ("extended", 50)):
            row = search[profile]
            require(row["timeout_s"] == seconds and row["wall_s"] > 0, label)
            if row["status"] == "timeout":
                require(not row.get("search_complete"), label)
                continue
            require(row["faces"] == spec["indexed"]["faces"], label)
            complete = row["coverage"] == "complete_float"
            if complete:
                require(row["search_complete"] and not row["budget_exhausted"]
                        and not row["uncertain_pairs"] and not row["degenerate_faces"], label)
            expected = "fail" if row["violation_count"] else ("pass" if complete else "unknown")
            require(row["status"] == expected, label)
    controls = data["controls"]
    require(set(controls) == {"copy", "python", "mcp", "ungated", "trimesh", "blender", "pymeshlab"},
            "Missing comparison")
    require([r["mode"] for r in data["trials"]] == ["python", "mcp"], "Missing external run")
    reference = controls["copy"]["cases"]
    require([r["id"] for r in reference] == [f"{i:02d}" for i in range(1, 13)], "Incomplete tasks")
    for result in [*controls.values(), *data["trials"]]:
        rows = result["cases"]
        require(len(rows) == len(reference), "Wrong task count")
        for a, b in zip(reference, rows):
            require(all(a[k] == b[k] for k in ("id", "group", "expected", "input_sha256")),
                    "Mismatched trials")
            require(b["decision"] != "invalid", "Invalid adapter output")
        metrics = result["metrics"]
        for name, count in (
            ("completion", sum(r["correct"] for r in rows)),
            ("false_acceptance", sum(r["delivered"] and not r["correct"] for r in rows)),
        ):
            require(metrics[name]["total"] == 12 and metrics[name]["count"] == count, name)
    json.dumps(data, allow_nan=False)


def build(data, dest):
    template = (HERE / "whole.html").read_text(encoding="utf-8")
    require(template.count("__STUDY_DATA__") == 1, "Missing study data slot")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "study.json").write_bytes((HERE / "study.json").read_bytes())
    page = template.replace("__STUDY_DATA__", payload.replace("<", r"\u003c"))
    (dest / "index.html").write_text(page, encoding="utf-8")
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp).resolve()
        source = root / "textured.glb"
        source.write_bytes(textured_sample())
        (dest / source.name).write_bytes(source.read_bytes())
        for lang in ("en", "zh"):
            result = run_glb(source, root / lang, repair=True, strict=True, lang=lang)
            html = Path(result["report_html"]).read_text(encoding="utf-8")
            require(result["status"] == "repaired" and result["delivery_status"] == "ready"
                    and str(root) not in html, "Bad sample")
            (dest / f"sample-{lang}.html").write_text(html, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Write a fresh site directory after validation")
    args = parser.parse_args()
    data = json.loads((HERE / "study.json").read_text(encoding="utf-8"))
    check(data)
    print("GLB", Counter(r["status"] for r in data["delivery"]))
    for name in ("baseline", "optimized", "extended"):
        rows = [r[name] for r in data["intersections"]]
        print(name, "search complete", sum(r.get("search_complete", False) for r in rows),
              Counter(r["status"] for r in rows))
    for result in [*data["controls"].values(), *data["trials"]]:
        print(result["kind"], result["mode"], result["metrics"]["completion"]["count"], "/ 12")
    if args.out:
        build(data, args.out)


if __name__ == "__main__":
    main()
