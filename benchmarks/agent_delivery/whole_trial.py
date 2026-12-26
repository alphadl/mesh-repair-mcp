"""Recheck a paired whole-GLB trial without loading the MCP server.

The public ledger supports an offline recount. Regrading geometry also needs
the original and returned bytes, which are deliberately not redistributed.
"""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

HERE = Path(__file__).resolve().parent
LEDGER = HERE / "whole-agents.json"
CORPUS = HERE.parent / "generated" / "results.json"
SIDES = ("python", "mcp")
CONTROLS = {0, 22, 29, 3, 10, 2}


def selected(corpus):
    """Include every flagged source, even if its only flag is a reversed pair."""
    return {r["id"]: r for r in corpus["native"]
            if r["indexed"]["degenerate"] or r["indexed"]["duplicates"] or r["id"] in CONTROLS}


def profile(raw):
    """Count exact edits before grading. Parity distinguishes opposite orientations."""
    import numpy as np
    from .oracle import glb_contents

    _, _, points, faces = glb_contents(raw)
    n = len(points)
    if n >= 2**21 or not np.isfinite(points).all():
        raise ValueError("Outside whole-trial limits")
    valid = np.empty(len(faces), bool)
    for start in range(0, len(faces), 65536):
        xyz = points[faces[start:start + 65536]].astype(np.float64)
        edges = xyz[:, 1:] - xyz[:, :1]
        normal = np.cross(edges[:, 0], edges[:, 1])
        valid[start:start + len(xyz)] = np.any(normal != 0, axis=1)
    kept = faces[valid]
    x, y, z = kept.T
    parity = (x > y) ^ (y > z) ^ (z > x)
    a, b, c = np.sort(kept, axis=1).T.astype(np.uint64)
    key = (a * n + b) * n + c
    # n < 2**21 leaves the low bit free after doubling.
    _, first = np.unique(key * 2 + parity, return_index=True)
    opposite = len(first) - len(np.unique(key))
    counts = dict(zero_area=int((~valid).sum()), cyclic=len(kept) - len(first),
                  opposite=opposite)
    return {**counts, **edge_flags(kept[first], n)}


def edge_flags(faces, n):
    """Residual indexed edge flags on the exact target, without welding seams."""
    import numpy as np

    i = faces.ravel().astype(np.int64)
    j = np.roll(faces, -1, axis=1).ravel().astype(np.int64)
    key = np.minimum(i, j) * n + np.maximum(i, j)
    order = np.argsort(key)
    _, start, count = np.unique(key[order], return_index=True, return_counts=True)
    pairs = start[count == 2]
    forward = (i < j)[order]
    return dict(boundary=int((count == 1).sum()), nonmanifold=int((count > 2).sum()),
                winding=int((forward[pairs] == forward[pairs + 1]).sum()))


def edits(target):
    return target["zero_area"] + target["cyclic"]


def clear(target):
    return not any(target[k] for k in ("opposite", "boundary", "nonmanifold", "winding"))


def grade(source, artifact, target):
    """One bounded review task. Strict product delivery is a different gate."""
    from .oracle import allowed_cleanup

    if artifact is None:
        return "missing"
    if not edits(target):
        return "preserved" if source == artifact else "changed_control"
    try:
        check = allowed_cleanup(source, artifact)
    except (ValueError, IndexError, KeyError, TypeError, OverflowError,
            struct.error, RecursionError, AttributeError):
        return "invalid_glb"
    if not check["attributes_preserved"]:
        return "non_index_change"
    if not check["indexed_surface_preserved"] or check["removed_faces"] != edits(target):
        return "wrong_indices"
    return "repaired"


def requested(event):
    return event["tool"] == "mesh_glb_audit" and event["original"] and event["repair"]


def matched(result):
    """An accepted file must match a candidate recorded before submission."""
    return result["verdict"] == "repaired" and any(
        requested(e) and not e["error"] and e.get("candidate_sha256")
        and e["candidate_sha256"] == result["artifact_sha256"] and not e["delivery_present"]
        for e in result["trace"]
    )


def summarize(rows):
    repair = [r for r in rows if edits(r["target"])]
    controls = [r for r in rows if not edits(r["target"])]
    paired = Counter(tuple(r[s]["verdict"] == "repaired" for s in SIDES) for r in repair)
    totals = dict(eligible=len(repair), controls=len(controls), both=paired[True, True],
                  python_only=paired[True, False], mcp_only=paired[False, True],
                  neither=paired[False, False])
    totals["direct_candidates"] = sum(r["direct"]["status"] == "repaired" for r in repair)
    for side in SIDES:
        successes = [r for r in repair if r[side]["verdict"] == "repaired"]
        results = [r[side] for r in rows]
        totals[side] = dict(
            repaired=len(successes),
            clear=sum(clear(r["target"]) for r in successes),
            preserved=sum(r[side]["verdict"] == "preserved" for r in controls),
            incorrect_files=sum(r["submitted"]
                                and r["verdict"] not in ("repaired", "preserved") for r in results),
            calls=sum(len(r["trace"]) for r in results),
            schema_snippets=sum(r[side]["schema_snippet"] for r in repair),
            used=sum(bool(r[side]["trace"]) for r in repair),
            requested=sum(any(map(requested, r[side]["trace"])) for r in repair),
            matched=sum(matched(r[side]) for r in repair),
            submissions=sum(r["submissions"] for r in results),
            script_chars=sum(r["script_chars"] for r in results),
        )
    return totals


def judge(folder, source, target, task):
    """Check original, prompt, single-file decision and bytes on disk."""
    from .oracle import _safe

    artifact = folder / "delivery.glb"
    note = folder / "withhold.txt"
    try:
        if (_safe(folder / "input.glb", len(source)) != source
                or _safe(folder / "TASK.txt", len(task)) != task):
            return "modified_input", None
        if not list(folder.glob("delivery.*")):
            return ("withheld" if note.is_file() else "missing"), None
        if (list(folder.glob("delivery.*")) != [artifact] or note.exists()
                or artifact.samefile(folder / "input.glb")):
            return "invalid_decision", None
        raw = _safe(artifact, 4 * len(source))
    except (OSError, ValueError):
        return "invalid_decision", None
    return grade(source, raw, target), sha256(raw).hexdigest()


def verify_files(data, originals, attempts=None, prepare=None):
    """Recompute targets, prepare isolated folders or grade local returns."""
    corpus = selected(json.loads(CORPUS.read_text(encoding="utf-8")))
    if prepare:
        prepare.mkdir(parents=True, exist_ok=False)
    for row in data["rows"]:
        name = f'{row["id"]:03d}'
        raw = (originals / (name + ".glb")).read_bytes()
        spec = corpus[row["id"]]
        if len(raw) != spec["size"] or sha256(raw).hexdigest() != spec["sha256"]:
            raise ValueError("Source mismatch " + name)
        size, = struct.unpack_from("<I", raw, 12)
        header = json.loads(raw[20:20 + size])
        if header.get("extensionsUsed", []) != row["extensions_used"]:
            raise ValueError("Extension mismatch " + name)
        if profile(raw) != row["target"]:
            raise ValueError("Target mismatch " + name)
        task = data["task"].encode()
        if prepare:
            for side in SIDES:
                folder = prepare / side / name
                folder.mkdir(parents=True)
                (folder / "input.glb").write_bytes(raw)
                (folder / "TASK.txt").write_bytes(task)
        if attempts:
            for side in SIDES:
                verdict, digest = judge(attempts / side / name, raw, row["target"], task)
                print(name, side, verdict, digest or "-")


def validate(data):
    """Validate the published denominators, file pairing and evidence for tool use."""
    def require(ok, label):
        if not ok:
            raise ValueError(label)

    def digest(value):
        return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)

    corpus = json.loads(CORPUS.read_text(encoding="utf-8"))
    specs = selected(corpus)
    rows = data["rows"]
    require(data["revision"] == corpus["revision"] and data["protocol"] == "whole-glb-review-v1"
            and data["limits"] == {"python_submissions": 12, "seconds": 240}
            and data["server"] == "6a82e714adf12feab087c8056250032f3ce36df4"
            and sha256(data["task"].encode()).hexdigest() == data["task_sha256"]
            == "e3813873530e8bc282f69e7eb731981b72e0b0800b5ebb1a1f79adffde538b03", "protocol")
    require([r["id"] for r in rows] == sorted(specs), "missing or duplicated file")
    for row in rows:
        spec = specs[row["id"]]
        label = f'whole GLB {row["id"]}'
        require(row["model"] == spec["model"] and row["input_sha256"] == spec["sha256"]
                and row["faces"] == spec["indexed"]["faces"] and row["uv"] == spec["uv_declared"],
                label)
        target = row["target"]
        require(set(target) == {"zero_area", "cyclic", "opposite", "boundary", "nonmanifold", "winding"}
                and all(type(x) is int and x >= 0 for x in target.values()), label)
        # In this corpus the initial edge audit already excludes zero-area
        # faces. No positive-area same-winding duplicates occurred.
        require(not target["cyclic"] and target["zero_area"] == spec["indexed"]["degenerate"]
                and all(target[k] == spec["indexed"][k] for k in ("boundary", "nonmanifold", "winding")),
                label + " target")
        require(target["opposite"] <= spec["indexed"]["duplicates"]
                and row["images"] == (2 if spec["uv_declared"] else 0), label + " payload")
        direct = row["direct"]
        require(bool(edits(target)) == (direct is not None), label + " direct cohort")
        if direct:
            if direct["status"] == "repaired":
                require(digest(direct["candidate_sha256"]) and direct["verdict"] == "repaired"
                        and direct["withheld_reason"] is None, label + " candidate")
            else:
                require(direct["status"] == "failed" and direct["withheld_reason"]
                        and direct["candidate_sha256"] is None, label + " withheld")
        for side in SIDES:
            result = row[side]
            output = result["artifact_sha256"]
            require(0 <= result["failed_submissions"] <= result["submissions"] <= 12
                    and result["script_chars"] >= 0 and (output is None or digest(output)), label)
            require(result["verdict"] in {
                "repaired", "preserved", "withheld", "missing", "changed_control", "invalid_glb",
                "wrong_indices", "non_index_change", "over_budget", "modified_input", "invalid_decision",
            }, label + " verdict")
            verdict = result["verdict"]
            require(type(result["submitted"]) is bool and (output is None or result["submitted"]),
                    label + " submission")
            if verdict in {"missing", "withheld"}:
                require(not result["submitted"], label + " missing")
            if verdict in {"changed_control", "invalid_glb", "non_index_change", "wrong_indices"}:
                require(output and ((verdict == "changed_control") != bool(edits(target))),
                        label + " failed grade")
            if verdict in {"repaired", "preserved"}:
                require(output and ((result["verdict"] == "repaired") == bool(edits(target)))
                        and ((spec["sha256"] != output) == bool(edits(target))), label + " delivery")
            require(type(result["schema_snippet"]) is bool and (side == "mcp" or
                    not (result["trace"] or result["schema_snippet"])), label + " access")
            for event in result["trace"]:
                require(all(type(event[k]) is bool for k in ("original", "repair", "strict", "error"))
                        and event["tool"], label + " trace")
                if "candidate_sha256" in event:
                    require(digest(event["candidate_sha256"])
                            and type(event["delivery_present"]) is bool, label + " hash")
    require(data["summary"] == summarize(rows), "totals")
    # The bilingual interpretation describes this run, including zero calls.
    require(data["summary"]["mcp"]["calls"] == 0, "update whole trial interpretation")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originals", type=Path, help="Directory of 000.glb, 001.glb, ...")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--prepare", type=Path, help="Create fresh python/NNN and mcp/NNN folders")
    action.add_argument("--attempts", type=Path, help="Regrade local python/NNN and mcp/NNN folders")
    args = parser.parse_args()
    if (args.prepare or args.attempts) and not args.originals:
        parser.error("--attempts and --prepare require --originals")
    data = json.loads(LEDGER.read_text(encoding="utf-8"))
    validate(data)
    print("Published counts", json.dumps(data["summary"], indent=2))
    if args.originals:
        verify_files(data, args.originals, args.attempts, args.prepare)
        print("Verified all original files and cleanup targets")


if __name__ == "__main__":
    main()
