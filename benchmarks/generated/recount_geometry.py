"""Recount the pinned evidence with the standard library. This does not rerun geometry or Blender."""

import argparse
from collections import Counter
import json
from pathlib import Path


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def recount(folder, trial):
    baseline = json.loads((folder / "study.json").read_text())
    links = json.loads((folder / "vertex-links.json").read_text())
    data = json.loads(trial.read_text())
    rows = data["rows"]
    require(data["protocol"] == "geometry-copy-v1" and data["revision"] == links["revision"]
            == baseline["revision"] == "7ccea51c54a516056d45e089d0436b39dd7d8dd0", "revision")
    require(len(rows) == len(baseline["delivery"]) == len(links["rows"]) == 100, "missing inputs")
    buckets, totals = Counter(), Counter()
    for i, (row, prev, link) in enumerate(zip(rows, baseline["delivery"], links["rows"])):
        require(row["id"] == prev["id"] == link["id"] == i
                and row["source_sha256"] == prev["sha256"] == link["sha256"]
                and row["model"] == prev["model"], f"source mismatch {i}")
        geo, render, check = row["geometry"], row["render"], row.get("intersections")
        status = row["status"]
        require(status in ("ready", "needs_review", "failed") and bool(geo) == (status == "ready")
                and bool(row["blockers"]) != bool(geo), f"unsafe verdict {i}")
        pos = prev["positions"]
        bucket = "other"
        if prev["indexed"]["boundary"] and not pos["boundary"]:
            ruled_out = link["positions"] != 0 or any(pos[k] for k in (
                "duplicates", "degenerate", "winding", "nonmanifold"))
            bucket = "residual" if ruled_out else "screened"
        require(bucket == row["bucket"], f"screening inconsistency {i}")
        buckets[(bucket, status)] += 1
        seams = row["seams"]
        if seams["coverage"] == "complete":
            require(seams["checked_pairs"] == prev["seams"]["paired_boundaries"]
                    and 2 * seams["checked_pairs"] == prev["indexed"]["boundary"], f"edge count {i}")
            totals["checked_pairs"] += seams["checked_pairs"]
            totals["uv_splits"] += seams["uv_split"]
            totals["sampled_before"] += prev["seams"]["sampled_pairs"]
            totals["fully_checked"] += 1
        if geo:
            require(bucket == "screened" and render and geo["faces"] == prev["indexed"]["faces"]
                    and seams["coverage"] == "complete" and not seams["unclassified"]
                    and check["status"] == "pass" and check["coverage"] == "complete_float"
                    and check["search_complete"] and check["violation_count_at_least"] == 0,
                    f"unverified geometry {i}")
            totals["geometry"] += 1
            totals["faces"] += geo["faces"]
            totals["ready_pairs"] += seams["checked_pairs"]
        if status == "failed" and "self_intersections_fail" in row["blockers"]:
            require(check["status"] == "fail" and check["violation_count_at_least"] > 0, f"missing hit {i}")
            totals["intersection_failures"] += 1
        if render:
            b = row["blender"]
            require(b["opaque_pixels"] > 100 and b["source_rgba"] == b["saved_rgba"]
                    and b["changed_pixels"] == 0, f"render mismatch {i}")
            require(len(render["textures"]) == prev["attributes"]["images"]
                    and row["corrections"] == prev["attributes"]["image_mime_mismatches"]
                    and "TEXCOORD_0" in render["attributes"], f"texture mismatch {i}")
            totals["renders"] += 1
            totals["textures"] += len(render["textures"])
            totals["corrections"] += row["corrections"]
    summary = dict(status=Counter(r["status"] for r in rows), changed_pixels=0,
                   **{k: totals[k] for k in ("geometry", "textures", "renders")})
    require(data["summary"] == summary, "summary mismatch")
    return {"groups": {" ".join(k): v for k, v in sorted(buckets.items())}, "counts": totals}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--inventory", type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    print(json.dumps(recount(args.inventory, args.trial), indent=2))
