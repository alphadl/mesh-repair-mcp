"""Audit the complete matched cohort offline or combine local results with independent replays."""
import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
if __package__:
    from .run import MANIFEST, VALIDATOR, VERSION, require
    from .select_inputs import REPO, REV, MODELS
else:
    sys.path.insert(0, str(HERE))
    from run import MANIFEST, VALIDATOR, VERSION, require
    from select_inputs import REPO, REV, MODELS

PIN = "638c6eda930632f3e29f6a680203f0b1d15fbc4db1ff46cf48e5c07bd2ee8b14"


def sha(s):
    return bool(re.fullmatch("[0-9a-f]{64}", s))


def audit_one(r, check):
    i = r["id"]
    def test(ok, message):
        require(ok, f"{i:03} {message}")

    status, raw = r["status"], r["mcp_status"]
    test(raw in ("ready", "needs_review", "failed"), "missing engine outcome")
    test(isinstance(r["faces"], int) and r["faces"] > 0, "missing faces")
    test(set(r["validation"]) == set(r["assets"]), "unvalidated file")
    test(all(sha(h) for h in r["assets"].values()), "output digest")
    issues = list(r["validation"].values())
    test(all(x["errors"] >= 0 and x["warnings"] >= 0 for x in issues), "invalid format count")
    fmt = any(x["errors"] or x["truncated"] for x in issues)
    test(status == ("format_review" if fmt and raw == "ready" else raw), "wrong format decision")
    test(bool(r["blockers"]) == (status != "ready"), "blocker mismatch")
    if raw == "ready":
        test(set(r["assets"]) == {"render.glb", "geometry.glb"}, "missing pair")
        test(not r["grouped_boundary"], "open boundary on ready pair")
        test(r["indexed_boundary"] == 2 * r["seam_pairs"], "unexplained seam")
        moved = r["untangle"] == "repaired"
        test(moved or r["untangle"] == "not_needed", "unexpected untangle state")
        if moved:
            f = r["fidelity"]
            test(0 < r["before_pairs"] <= 128 and r["after_pairs"] == 0 and r["faces"] <= 100000,
                 "solver budget or residual intersections")
            test(f["passes"] and f["normal_flips"] == f["over_limit_faces"] == 0
                 and 0 < f["max_displacement_relative"] <= 0.001 and 0 <= f["max_normal_angle"] <= 30
                 and 0.8 <= f["stretch_min"] <= f["stretch_max"] <= 1.25, "local shape limits")
        else:
            test(r["before_pairs"] == 0, "unexpected crossings")
        route = "untangle" if moved else ("seam" if r["seam_pairs"] else "closed")
        test(r["route"] == (None if fmt else route), "route mismatch")
    else:
        test(r["route"] is None and "geometry.glb" not in r["assets"], "invalid handoff")
        if r["untangle"] == "needs_review":
            test(status == "needs_review" and r["after_pairs"] == 0 and not r["fidelity"]["passes"]
                 and "fidelity_limit_exceeded" in r["blockers"]
                 and set(r["assets"]) == {"review-geometry.glb", "review-render.glb"}, "bad review")
    extra = r["untangle"] in ("repaired", "needs_review") or status == "format_review"
    test(extra == (check is not None), "wrong replay subset")
    if extra:
        test(all(check[k] == r[k] for k in ("sha256", "id", "assets")), "replay hash drift")
        if status == "format_review":
            src, geom = check["source_validation"], r["validation"]["geometry.glb"]
            test(not geom["errors"] and not geom["truncated"], "unexpected geometry format error")
            test(not src["truncated"] and src == r["validation"]["render.glb"],
                 "source and render validation summaries differ")
        if r["untangle"] in ("repaired", "needs_review"):
            test(check["cgal_after"] == 0 and check["cgal_before"] == r["before_pairs"]
                 and check["images_checked"] == r["images"] and check["limits_pass"] == r["fidelity"]["passes"]
                 and math.isclose(check["max_normal_angle"], r["fidelity"]["max_normal_angle"],
                                  rel_tol=1e-6, abs_tol=1e-7), "independent move check failed")


def counts(rows):
    return dict(files=len(rows), triangles=sum(r["faces"] for r in rows),
                status=dict(Counter(r["status"] for r in rows)),
                mcp_status=dict(Counter(r["mcp_status"] for r in rows)),
                ready_routes=dict(Counter(r["route"] for r in rows if r["route"])),
                ready_triangles=sum(r["faces"] for r in rows if r["status"] == "ready"),
                ready_crossing_pairs_cleared=sum(r["before_pairs"] for r in rows if r["route"] == "untangle"))


def audit(rows, checks):
    require(hashlib.sha256((HERE / "inputs.json").read_bytes().replace(b"\r\n", b"\n")).hexdigest() == PIN,
            "manifest digest mismatch")
    require(MANIFEST["revision"] == REV and MANIFEST["repo"] == REPO, "unexpected corpus")
    old = json.loads((HERE.parent / "generated/results.json").read_bytes())["native"]
    require(len(rows) == 1000 and len(old) == 100, "incomplete result set")
    require([r["id"] for r in rows] == list(range(1000)), "unordered or missing ID")
    require(len({r["sha256"] for r in rows + old}) == 1100, "duplicate input")
    prompts = {r["prompt"] for r in rows}
    require(len(prompts) == 50 and not prompts.intersection(r["prompt"] for r in old), "prompt overlap")
    require({(r["model"], r["prompt"]) for r in rows} == {(m, p) for m in MODELS for p in prompts},
            "unmatched block")
    extra = {e["id"]: e for e in checks}
    require(len(extra) == len(checks) and set(extra) <= set(range(1000)), "invalid replay ID")
    for r, spec in zip(rows, MANIFEST["rows"], strict=True):
        require(all(r[k] == v for k, v in spec.items()), "source mismatch")
        audit_one(r, extra.get(r["id"]))
    fmt = [v for r in rows for v in r["validation"].values()]
    total = counts(rows)
    total["blockers"] = dict(Counter(b for r in rows for b in r["blockers"]).most_common())
    total["validation"] = dict(files=len(fmt), errors=sum(v["errors"] for v in fmt),
                               warnings=sum(v["warnings"] for v in fmt),
                               truncated=sum(v["truncated"] for v in fmt))
    return dict(repo=REPO, revision=REV, package=VERSION, validator=VALIDATOR, manifest_sha256=PIN,
                totals=total, generators={m: counts([r for r in rows if r["model"] == m]) for m in MODELS},
                checks=checks, rows=rows)


def read_dir(path):
    return [json.loads(p.read_bytes()) for p in sorted(path.glob("*.json"))]


def encode(report):
    # Keep one measured input per line so that a diff identifies changed cases.
    def line(item):
        return json.dumps(item, sort_keys=True, separators=(",", ":"), allow_nan=False)

    meta = {key: value for key, value in report.items() if key not in ("checks", "rows")}
    head = json.dumps(meta, indent=2, allow_nan=False).rstrip()[:-1].rstrip()
    parts = [head]
    for field in ("checks", "rows"):
        items = ",\n".join("    " + line(r) for r in report[field])
        parts.append(f'  "{field}": [\n{items}\n  ]')
    return ",\n".join(parts) + "\n}\n"


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--assemble", type=Path, nargs=2, metavar=("ROWS", "CHECKS"))
    p.add_argument("--report", type=Path, default=HERE / "report.json")
    args = p.parse_args()
    if args.assemble:
        report = audit(*map(read_dir, args.assemble))
        args.report.write_text(encode(report), encoding="utf-8")
    else:
        report = json.loads(args.report.read_bytes())
        require(report == audit(report["rows"], report["checks"]), "stored summary differs")
    print(json.dumps(report["totals"], indent=2))
