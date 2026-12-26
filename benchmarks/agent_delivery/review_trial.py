"""Measure GLB index-cleanup coverage through a real single-tool MCP connection.

Each run uses the same immutable inputs and independent grader as whole_trial.
No agent makes decisions here. A verified review copy is never a strict release.
"""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import tempfile

from . import whole_trial as trial

RECORD = Path(__file__).with_name("review-0.9.0.json")
REFERENCE = RECORD.with_name("repair-0.8.1.json")
PILOT = RECORD.with_name("review-pilot.json")
ARMS = ("python", "0.8.1", "0.9.0", "0.9.0-guide")


def require(condition, label):
    if not condition:
        raise ValueError(label)


def summarize(rows):
    return {
        "repairs": sum(r["eligible"] for r in rows),
        "verified": sum(r["verdict"] == "repaired" for r in rows),
        "controls": sum(not r["eligible"] for r in rows),
        "unchanged_controls": sum(r["verdict"] == "preserved" for r in rows),
        "with_residual_flags": sum(bool(r["residual_risks"]) for r in rows),
        "ready": sum(r["delivery_status"] == "ready" for r in rows),
        "unchanged_inputs": sum(r["unchanged"] for r in rows),
    }


def evaluate(client, source, row, folder, mode):
    original = source.read_bytes()
    require(sha256(original).hexdigest() == row["input_sha256"], "Input hash mismatch")
    target = trial.profile(original)
    require(target == row["target"], "Independent target mismatch")
    eligible = bool(trial.edits(target))
    # The server never receives the original path. Each call gets a disposable copy.
    folder.mkdir()
    local = folder / "input.glb"
    local.write_bytes(original)
    call = client.call("mesh_glb_audit", input_path=str(local),
                       out_dir=str(folder / "out"), **{mode: True})
    require(not call["error"], f'MCP call failed on {row["id"]}: {call["result"]}')
    result = call["result"]
    require(result["source_sha256"] == row["input_sha256"], "Wrong input")
    candidate = result["candidate"]
    digest = None
    flags = []
    if candidate:
        path = Path(candidate["path"])
        require(path == folder / "out" / "candidate.glb" and not path.is_symlink()
                and not path.samefile(local), "Unexpected candidate path")
        payload = path.read_bytes()
        digest = sha256(payload).hexdigest()
        require(candidate["sha256"] == digest and candidate["review_required"], "Copy evidence")
        verdict = trial.grade(original, payload, target)
        flags = candidate.get("residual_risks", [])
        if mode == "review":
            require(candidate["removed_zero_area"] == target["zero_area"]
                    and candidate["removed_duplicates"] == target["cyclic"], "Removal counts")
            require(candidate["readback"]["index_order_verified"]
                    and candidate["readback"]["topology_nonregression"], "Readback")
    else:
        require(not (folder / "out" / "candidate.glb").exists(), "Unreported file")
        verdict = "withheld" if eligible else trial.grade(original, local.read_bytes(), target)
    return dict(id=row["id"], source_sha256=row["input_sha256"], eligible=eligible,
                verdict=verdict, candidate_sha256=digest, residual_risks=flags,
                unchanged=local.read_bytes() == original, delivery_status=result["delivery_status"],
                withheld_reason=result["withheld_reason"], elapsed_ms=round(call["elapsed_seconds"] * 1000))


def measure(originals, mode, ledger):
    from benchmarks.tool_selection.recovery import StdioClient

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        with StdioClient(root, mode="glb", timeout=180) as client:
            require([t["name"] for t in client.tools] == ["mesh_glb_audit"], "GLB profile")
            version = client.server_info["serverInfo"]["version"]
            entries = []
            for row in ledger["rows"]:
                name = f'{row["id"]:03d}'
                entry = evaluate(client, originals / (name + ".glb"), row, root / name, mode)
                print(name, entry["verdict"], entry["withheld_reason"], entry["elapsed_ms"], flush=True)
                entries.append(entry)
                shutil.rmtree(root / name)
    return dict(protocol="glb-index-review-stdio-v1", revision=ledger["revision"],
                version=version, mode=mode, rows=entries, summary=summarize(entries))


def validate(data, ledger):
    require(data["protocol"] == "glb-index-review-stdio-v1"
            and data["revision"] == ledger["revision"] and data["mode"] in ("repair", "review"),
            "Protocol mismatch")
    require(len(data["rows"]) == len(ledger["rows"]), "Incomplete cohort")
    for row, spec in zip(data["rows"], ledger["rows"]):
        eligible = bool(trial.edits(spec["target"]))
        require(row["id"] == spec["id"] and row["source_sha256"] == spec["input_sha256"]
                and row["eligible"] is eligible and row["unchanged"] is True, "Input mismatch")
        require(row["delivery_status"] in ("needs_review", "failed"), "Unexpected ready result")
        require(type(row["elapsed_ms"]) is int and row["elapsed_ms"] >= 0, "Duration")
        require(row["verdict"] in (("repaired", "withheld") if eligible else ("preserved",)),
                "Incorrect output")
        if row["verdict"] == "repaired":
            require(re.fullmatch("[a-f0-9]{64}", row["candidate_sha256"] or "")
                    and row["candidate_sha256"] != row["source_sha256"]
                    and row["withheld_reason"] is None and row["delivery_status"] == "needs_review",
                    "Candidate mismatch")
            if data["mode"] == "review":
                for flag, key in (("open_boundary", "boundary"), ("nonmanifold", "nonmanifold"),
                                  ("winding", "winding"), ("duplicates", "opposite")):
                    require(bool(spec["target"][key]) == (flag in row["residual_risks"]),
                            f"Incorrect residual risk for {row['id']} / {flag}")
        else:
            require(row["candidate_sha256"] is None and row["withheld_reason"]
                    and not row["residual_risks"], "Unexpected copy")
    require(data["summary"] == summarize(data["rows"]), "Count mismatch")


def check_pilot(data, ledger, review):
    """Check task cards, trace attribution and outcomes against the paired cohort."""
    require(data["protocol"] == "glb-optional-tool-pilot-v1"
            and data["revision"] == ledger["revision"] and data["task"] == ledger["task"]
            and set(data["cards"]) == set(ARMS), "Pilot protocol")
    specs = {r["id"]: r for r in review["rows"]}
    pending = {(arm, i) for arm in ARMS for i in (1, 4, 11, 90)}
    for n, row in enumerate(data["rows"], 1):
        key = row["arm"], row["id"]
        require(key in pending and n == row["case"], "Missing or repeated pilot case")
        pending.remove(key)
        spec = specs[row["id"]]
        message = data["task"] + data["cards"][row["arm"]]
        require(sha256(message.encode()).hexdigest() == row["task_sha256"], "Pilot task")
        digest = row["artifact_sha256"]
        require(re.fullmatch("[a-f0-9]{64}", digest or "") and
                (digest != spec["source_sha256"]) == spec["eligible"] and
                row["verdict"] == ("repaired" if spec["eligible"] else "preserved"),
                "Pilot artifact")
        match = False
        for call in row["trace"]:
            require(row["arm"] != "python" and call["name"] == "mesh_glb_audit"
                    and not call["error"] and call["original"] and call["review"]
                    and not call["strict"] and not call["delivery_present"]
                    and call["candidate"] == spec["candidate_sha256"], "Pilot call")
            match |= digest == call["candidate"]
        require(row["matched"] is match, "Pilot match")
    require(not pending, "Incomplete pilot")


def read_studies(ledger):
    reference, review, pilot = (json.loads(p.read_text(encoding="utf-8"))
                                for p in (REFERENCE, RECORD, PILOT))
    for data, version, mode in ((reference, "0.8.1", "repair"), (review, "0.9.0", "review")):
        require((data["version"], data["mode"]) == (version, mode), "Wrong wheel or mode")
        validate(data, ledger)
    check_pilot(pilot, ledger, review)
    return dict(reference=reference, review=review, pilot=pilot)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path)
    parser.add_argument("--mode", choices=["review", "repair"], default="review")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if bool(args.originals) != bool(args.out):
        parser.error("Specify both --originals and a new --out file to measure")
    ledger = json.loads(trial.LEDGER.read_text(encoding="utf-8"))
    trial.validate(ledger)
    if args.originals:
        report = measure(args.originals, args.mode, ledger)
        with args.out.open("x", encoding="utf-8") as output:
            json.dump(report, output, indent=2, allow_nan=False)
            output.write("\n")
    else:
        studies = read_studies(ledger)
        report = studies["review" if args.mode == "review" else "reference"]
    validate(report, ledger)
    print(report["version"], report["mode"], report["summary"])


if __name__ == "__main__":
    main()
