"""Validate the pinned study and optionally build the bilingual report."""

import argparse
from collections import Counter
import json
import re
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
if not __package__:
    sys.path.insert(0, str(HERE.parents[1]))

from benchmarks.agent_delivery.adoption import ADOPTION, validate as check_adoption
from benchmarks.agent_delivery import review_trial, strict_trial
from benchmarks.agent_delivery.whole_trial import LEDGER, validate as check_whole

PAIRED = HERE.parent / "agent_delivery" / "paired-0.8.1.json"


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


def check_paired(data):
    """Check that both arms used the same isolated tasks and re-count the displayed scores."""
    def digest(value):
        return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)

    require(data["protocol"] == "isolated-variants-v1" and digest(data["trial_id"]),
            "Wrong paired trial identity")
    require(data["version"] == "0.8.1" and data["limits"] == {"python_submissions": 12, "seconds": 240},
            "Wrong paired trial settings")
    arms = data["arms"]
    require([a["mode"] for a in arms] == ["python", "mcp"], "Missing paired arm")
    reference = arms[0]["cases"]
    require([r["id"] for r in reference] == [f"{i:02d}" for i in range(1, 13)], "Missing paired tasks")
    require(Counter(r["expected"] for r in reference) == {"preserve": 5, "repair": 4, "withhold": 3},
            "Wrong paired task mix")
    require(len({r["input_sha256"] for r in reference}) == len(reference), "Repeated paired input")
    for arm in arms:
        rows = arm["cases"]
        require(arm["protocol"] == data["protocol"] and arm["trial_id"] == data["trial_id"]
                and len(rows) == len(reference), "Mismatched paired trial")
        for task, row in zip(reference, rows):
            label = f'Paired {arm["mode"]} task {task["id"]}'
            require(all(task[k] == row[k] for k in ("id", "group", "expected", "format",
                                                     "input_sha256", "request_sha256")), label)
            require(row["format"] in {"stl", "glb"} and digest(row["input_sha256"])
                    and digest(row["request_sha256"]), label)
            require(row["decision"] in {"deliver", "withhold", "invalid"}, label)
            require(type(row["correct"]) is bool and type(row["delivered"]) is bool, label)
            require(digest(row["artifact_sha256"]) if row["delivered"]
                    else row["artifact_sha256"] is None, label)
            require(type(row["submissions"]) is int and 0 <= row["submissions"] <= data["limits"]["python_submissions"]
                    and type(row["script_chars"]) is int and row["script_chars"] >= 0, label)
            require(type(row["failed_submissions"]) is int
                    and 0 <= row["failed_submissions"] <= row["submissions"], label)
            if row["correct"]:
                require(row["unchanged"] and row["decision"] == (
                    "withhold" if row["expected"] == "withhold" else "deliver"
                ), label)
                if row["expected"] == "preserve":
                    require(row["artifact_sha256"] == row["input_sha256"], label)
            if arm["mode"] == "mcp":
                require([t["tool"] for t in row["trace"]] == row["tools"]
                        and sum(t["error"] for t in row["trace"]) == row["rejected_calls"], label)
                for event in row["trace"]:
                    if "candidate_sha256" in event:
                        require(event["strict"] and event["repair"] and event["delivery_status"] == "ready"
                                and event["candidate_sha256"] == row["artifact_sha256"], label)
                require(isinstance(row["tools"], list) and (row["calls"] or 0) == len(row["tools"])
                        and all(isinstance(tool, str) and tool for tool in row["tools"]), label)
            else:
                require(row["calls"] in (None, 0), label)

        for metric, expected in (("completion", None), ("verified_repair", "repair"),
                                 ("correct_withholding", "withhold"), ("false_acceptance", None)):
            cohort = [r for r in rows if expected is None or r["expected"] == expected]
            count = (sum(r["delivered"] and not r["correct"] for r in cohort)
                     if metric == "false_acceptance" else sum(r["correct"] for r in cohort))
            require(arm["metrics"][metric] == {"count": count, "total": len(cohort), "rate": count / len(cohort)},
                    f'Paired {arm["mode"]} {metric}')
    # The published text describes this specific observation. Keep it in sync.
    for arm, chars, submissions in zip(arms, (27668, 18325), (48, 61)):
        require(sum(r["script_chars"] for r in arm["cases"]) == chars
                and sum(r["submissions"] for r in arm["cases"]) == submissions
                and arm["metrics"]["completion"]["count"] == 12, "Paired summary changed")
    require(Counter(t for r in arms[1]["cases"] for t in r["tools"])
            == {"mesh_check": 17, "mesh_glb_audit": 2}, "Unexpected MCP tool mix")
    json.dumps(data, allow_nan=False)


REPLAYS = tuple(LEDGER.with_name(name) for name in (
    "strict-0.9.0.json", "strict-0.10.0.json", "review-0.10.0.json"
))


def read_replays(whole):
    """Require the identical inputs, candidate bytes and all 33 outcomes."""
    baseline, current, replay = [json.loads(path.read_bytes()) for path in REPLAYS]
    strict_trial.validate(current)
    review_trial.validate(replay, whole)
    require(baseline["version"] == "0.9.0" and len(baseline["rows"]) == 33
            and replay["version"] == current["version"] == "0.10.0"
            and baseline["input_revision"] == current["revision"]
            and replay["mode"] == "review", "Replay protocol mismatch")
    totals = Counter(ready=0, needs_review=0, failed=0)
    totals.update(r["delivery_status"] for r in baseline["rows"])
    require(dict(totals) == baseline["summary"]
            == {"ready": 0, "needs_review": 22, "failed": 11}, "Baseline outcomes")
    require(current["summary"] == {
        "copies": 33, "faces_checked": 264, "sidecars": 2,
        "strict": {"ready": 6, "needs_review": 16, "failed": 11},
        "intersections": {"pass": 6, "unknown": 2, "not_run": 25},
    }, "Recount strict outcomes before publishing")
    by_id = {r["id"]: r for r in baseline["rows"]}
    hashes = {r["id"]: r["candidate_sha256"] for r in replay["rows"] if r["candidate_sha256"]}
    require(len(hashes) == len(by_id) == 33, "Missing review copy")
    for row in current["rows"]:
        old = by_id[row["id"]]
        require(hashes[row["id"]] == row["candidate_sha256"] == old["candidate_sha256"],
                "Review copies differ")
        require(old["self_intersections"] == ("unknown" if row["intersections"] else None),
                "Baseline preconditions differ")
        if row["intersections"] == "unknown":
            require(row["coverage_reasons"] == ["numerical_resolution"], "Ambiguity changed")
    return dict(previousStrict=baseline, strict=current)


def build(data, paired, adoption, whole, dest):
    from agentic_mesh.glb_demo import textured_sample
    from mesh_repair_advanced.glb import run_glb

    template = (HERE / "whole.html").read_text(encoding="utf-8")
    require(template.count("__STUDY_DATA__") == 1, "Missing study data slot")
    payload = json.dumps(
        {**data, "paired": paired, "adoption": adoption, "whole": whole,
         **review_trial.read_studies(whole), **read_replays(whole)},
        ensure_ascii=False, separators=(",", ":"), allow_nan=False,
    )
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "study.json").write_bytes((HERE / "study.json").read_bytes())
    (dest / LEDGER.name).write_bytes(LEDGER.read_bytes())
    (dest / ADOPTION.name).write_bytes(ADOPTION.read_bytes())
    (dest / PAIRED.name).write_bytes(PAIRED.read_bytes())
    for path in (review_trial.REFERENCE, review_trial.RECORD, review_trial.PILOT, *REPLAYS):
        (dest / path.name).write_bytes(path.read_bytes())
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
    paired = json.loads(PAIRED.read_text(encoding="utf-8"))
    check_paired(paired)
    adoption = json.loads(ADOPTION.read_text(encoding="utf-8"))
    check_adoption(adoption)
    whole = json.loads(LEDGER.read_text(encoding="utf-8"))
    check_whole(whole)
    print("GLB review copies", review_trial.read_studies(whole)["review"]["summary"])
    print("Strict replay", read_replays(whole)["strict"]["summary"])
    print("Paired whole GLBs", whole["summary"])
    print("GLB", Counter(r["status"] for r in data["delivery"]))
    for name in ("baseline", "optimized", "extended"):
        rows = [r[name] for r in data["intersections"]]
        print(name, "search complete", sum(r.get("search_complete", False) for r in rows),
              Counter(r["status"] for r in rows))
    for result in [*data["controls"].values(), *data["trials"]]:
        print(result["kind"], result["mode"], result["metrics"]["completion"]["count"], "/ 12")
    for arm in paired["arms"]:
        print(paired["protocol"], arm["mode"], arm["metrics"]["completion"]["count"], "/ 12")
    if args.out:
        build(data, paired, adoption, whole, args.out)


if __name__ == "__main__":
    main()
