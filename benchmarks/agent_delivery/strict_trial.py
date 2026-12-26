"""Replay strict checks on the pinned GLB review copies. Never publish GLBs."""

import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from .whole_trial import LEDGER, edits
from .review_trial import RECORD, require


def face_rows(changes, directory):
    sample = changes["rows"]
    if not changes["truncated"]:
        require(changes["csv_path"] is None, "Unexpected sidecar")
        yield from sample
        return
    path = directory / "face_changes.csv"
    require(path == Path(changes["csv_path"]) and not path.is_symlink(), "Wrong sidecar")
    require(sha256(path.read_bytes()).hexdigest() == changes["csv_sha256"], "CSV hash")
    with path.open(newline="", encoding="ascii") as stream:
        for i, record in enumerate(csv.DictReader(stream)):
            row = dict(source_face_id=int(record["source_face_id"]),
                       vertex_ids=[int(record[f"v{k}"]) for k in range(3)],
                       reason=record["reason"])
            for key in ("retained_source_face_id", "retained_candidate_face_id"):
                row[key] = int(record[key]) if record[key] else None
            if i < len(sample):
                require(sample[i] == row, "Inline and CSV disagree")
            yield row


def verify_changes(changes, directory, source, copy, spec):
    """Replay deletions with the independent reader and check every face ID."""
    import numpy as np
    from .oracle import glb_contents

    _, _, vertices, faces = glb_contents(source)
    target = glb_contents(copy)[3]
    require(changes["index_base"] == 0 and changes["coverage"] == "complete"
            and changes["source_sha256"] == spec["source_sha256"]
            and changes["candidate_sha256"] == spec["candidate_sha256"]
            and changes["source_faces"] == len(faces)
            and changes["candidate_faces"] == len(target), "Report identity")
    keep = np.ones(len(faces), dtype=bool)
    counts = Counter()
    previous = -1
    for row in face_rows(changes, directory):
        i = row["source_face_id"]
        require(previous < i < len(faces) and row["vertex_ids"] == faces[i].tolist(),
                "Invalid source face")
        keep[i] = False
        previous = i
        parent = row["retained_source_face_id"]
        dest = row["retained_candidate_face_id"]
        if row["reason"] == "duplicate":
            require(0 <= parent < i and keep[parent] and 0 <= dest < len(target)
                    and faces[parent].tolist() == target[dest].tolist()
                    and any(np.array_equal(faces[i], np.roll(faces[parent], k)) for k in range(3)),
                    "Invalid retained duplicate")
        else:
            a, b, c = vertices[faces[i]].astype(float)
            require(row["reason"] == "zero_area" and parent is None and dest is None
                    and not np.cross(b - a, c - a).any(), "Invalid zero area removal")
        counts[row["reason"]] += 1
    require(np.array_equal(faces[keep], target) and changes["removed_faces"] == sum(counts.values())
            and counts == Counter(changes["removed_by_reason"]), "Face replay mismatch")
    return sum(counts.values())


def evaluate(originals, spec, folder):
    from mesh_repair_advanced.glb import run_glb

    source = (originals / f'{spec["id"]:03d}.glb').read_bytes()
    require(sha256(source).hexdigest() == spec["source_sha256"], "Source drift")
    local = folder / "input.glb"
    local.write_bytes(source)
    report = run_glb(local, folder / "review", review=True)
    candidate = report["candidate"]
    path = folder / "review" / "candidate.glb"
    require(path == Path(candidate["path"]) and not path.is_symlink(), "Candidate path")
    copy = path.read_bytes()
    require(candidate["sha256"] == spec["candidate_sha256"] == sha256(copy).hexdigest()
            and report["source_sha256"] == spec["source_sha256"], "Candidate drift")
    changes = candidate["face_changes"]
    checked = verify_changes(changes, path.parent, source, copy, spec)
    result = run_glb(path, folder / "strict", strict=True)
    require(result["source_sha256"] == candidate["sha256"] and copy == path.read_bytes()
            and local.read_bytes() == source, "Strict readback mismatch")
    verification = result["verification"] or {}
    if verification:
        require(verification["sha256"] == candidate["sha256"]
                and verification["target"] == "source", "Wrong verification target")
    check = verification.get("self_intersections", {})
    return dict(id=spec["id"], source_sha256=spec["source_sha256"],
                candidate_sha256=candidate["sha256"], faces_checked=checked,
                sidecar=changes["truncated"], flags=candidate["residual_risks"],
                strict=result["delivery_status"], links=verification.get("vertex_links", {}).get("status"),
                intersections=check.get("status"), coverage_reasons=check.get("coverage_reasons"),
                broadphase_pairs_examined=check.get("broadphase_pairs_examined"),
                tested_pairs=check.get("tested_pairs"))


def measure(originals):
    from mesh_repair_advanced import __version__

    reference = json.loads(RECORD.read_bytes())
    cohort = [r for r in reference["rows"] if r["candidate_sha256"]]
    require(len(cohort) == 33, "Expected the 33 pinned review copies")
    rows = []
    for spec in cohort:
        with tempfile.TemporaryDirectory() as directory:
            row = evaluate(originals, spec, Path(directory).resolve())
        rows.append(row)
        print(row["id"], row["faces_checked"], row["strict"], row["intersections"], flush=True)
    return dict(protocol="glb-strict-replay-v1", revision=reference["revision"],
                version=__version__, rows=rows, summary=summarize(rows))


def summarize(rows):
    return dict(copies=len(rows), faces_checked=sum(r["faces_checked"] for r in rows),
                sidecars=sum(r["sidecar"] for r in rows),
                strict=dict(Counter(r["strict"] for r in rows)),
                intersections=dict(Counter(r["intersections"] or "not_run" for r in rows)))


def validate(data):
    """Recount the ledger offline. Geometric regrading still requires originals."""
    reference = json.loads(RECORD.read_bytes())
    cohort = [r for r in reference["rows"] if r["candidate_sha256"]]
    targets = {r["id"]: r["target"] for r in json.loads(LEDGER.read_bytes())["rows"]}
    require(data["protocol"] == "glb-strict-replay-v1"
            and data["revision"] == reference["revision"]
            and len(data["rows"]) == len(cohort) == 33, "Unexpected trial")
    for row, spec in zip(data["rows"], cohort):
        require(all(row[k] == spec[k] for k in ("id", "source_sha256", "candidate_sha256"))
                and row["flags"] == spec["residual_risks"], "Cohort mismatch")
        count = edits(targets[spec["id"]])
        require(row["faces_checked"] == count and row["sidecar"] == (count > 24),
                "Face evidence mismatch")
        status = row["intersections"]
        require(status in (None, "pass", "fail", "unknown"), "Invalid check status")
        require(row["strict"] in ("ready", "failed", "needs_review"), "Invalid delivery")
        if status is None:
            require(row["flags"] and all(row[k] is None for k in (
                "links", "tested_pairs", "broadphase_pairs_examined", "coverage_reasons"
            )), "Missing verification")
        else:
            require(row["links"] in ("pass", "fail") and row["tested_pairs"] >= 0
                    and row["broadphase_pairs_examined"] >= row["tested_pairs"]
                    and isinstance(row["coverage_reasons"], list), "Invalid verification")
            if status != "fail":
                require(bool(row["coverage_reasons"]) == (status == "unknown"), "Coverage")
        ready = status == "pass" and row["links"] == "pass" and not row["flags"]
        require((row["strict"] == "ready") == ready, "Readiness mismatch")
    require(data["summary"] == summarize(data["rows"]), "Summary mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path)
    parser.add_argument("--check", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.check and not (args.output or args.originals):
        result = json.loads(args.check.read_bytes())
        validate(result)
        print(result["summary"])
        return
    if args.check or not (args.originals and args.output):
        parser.error("Specify --check FILE or both --originals DIR and --output FILE")
    result = measure(args.originals)
    validate(result)
    print(result["summary"])
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
