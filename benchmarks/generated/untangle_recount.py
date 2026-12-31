"""Check cohort membership, thresholds and totals offline. Does not rerun the solver."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def summarize(data):
    ledger = (HERE / "geometry-0.13.0.json").read_text(encoding="utf-8").encode("utf-8")
    baseline = json.loads(ledger)
    require(data["protocol"] == "untangle-v1" and data["revision"] == baseline["revision"]
            and sha256(ledger).hexdigest() == data["ledger_sha256"], "ledger changed")
    screen = [r for r in baseline["rows"] if r["bucket"] == "screened"]
    models = json.loads((HERE / "results.json").read_bytes())["native"]
    require(len(screen) == len(data["rows"]) == 37, "missing cases")
    views = []
    stats = Counter(eliminated_pairs=0, candidate_images=0, candidate_faces=0,
                    changed_positions=0, changed_triangles=0)
    for old, row in zip(screen, data["rows"]):
        i = old["id"]
        status = row["status"]
        require(i == row["id"] == models[i]["id"] and row["baseline"] == old["status"]
                and row["source_sha256"] == old["source_sha256"] == models[i]["sha256"]
                and row["faces"] == models[i]["indexed"]["faces"]
                and row["model"] == old["model"]
                and row["before_pairs"] == old["intersections"]["violation_count_at_least"],
                f"source mismatch {i}")
        if old["status"] == "ready":
            require(status == "unchanged" and row["before_pairs"] == row["after_pairs"] == 0
                    and row["metrics"] is None and not row.get("views")
                    and all(old[k]["sha256"] == row[k + "_sha256"] for k in ("render", "geometry")),
                    f"regressed control {i}")
            continue
        require(row["before_pairs"] > 0 and old["blockers"] == ["self_intersections_fail"],
                f"unexpected input {i}")
        if status == "withheld":
            require(row["after_pairs"] is None and row["metrics"] is None and not row.get("views")
                    and not row["render_sha256"] and not row["geometry_sha256"], f"missing pair {i}")
            continue
        require(row["after_pairs"] == 0 and row["images"] == len(old["render"]["textures"])
                and all(len(row[k + "_sha256"]) == 64 for k in ("render", "geometry")),
                f"invalid output {i}")
        m = row["metrics"]
        passed = (0 < m["max_displacement_relative"] <= 0.001 and 0 <= m["max_normal_angle"] <= 30
                  and 0.80 <= m["stretch_min"] <= m["stretch_max"] <= 1.25)
        require(status == ("verified" if passed else "review") and passed == (not m["over_limit_faces"])
                and all(0 <= face < row["faces"] for face in m["over_limit_faces"])
                and 0 < m["changed_triangles"] <= row["faces"] and m["changed_positions"] > 0,
                f"fidelity mismatch {i}")
        stats.update(dict(eliminated_pairs=row["before_pairs"], candidate_images=row["images"],
                          candidate_faces=row["faces"], changed_positions=m["changed_positions"],
                          changed_triangles=m["changed_triangles"]))
        require(set(row["views"]) == {"+A", "-A", "+B", "-B", "+C", "-C"}, f"missing view {i}")
        for v in row["views"].values():
            require(0 < v["foreground"] <= 512 * 512
                    and 0 <= v["rgb_gt8"] <= v["rgba_changed"] <= v["foreground"]
                    and 0 <= v["silhouette_128"] <= v["alpha_changed"] <= v["rgba_changed"]
                    and (v["source_rgba"] != v["saved_rgba"] or not v["rgba_changed"]),
                    f"inconsistent pixels {i}")
            views.append(v)
    if views:
        require(data["blender"]["resolution"] == [512, 512]
                and data["blender"]["exact_repeat_controls"] == len(views), "wrong camera setup")
    counts = Counter(r["status"] for r in data["rows"])
    require(counts["unchanged"] == 25, "missing controls")
    return dict(status={k: counts[k] for k in ("unchanged", "verified", "review", "withheld")},
                ready=counts["unchanged"] + counts["verified"],
                before_pairs=sum(r["before_pairs"] for r in data["rows"]), **stats,
                views=len(views), exact_views=sum(v["source_rgba"] == v["saved_rgba"] for v in views),
                **{k: sum(v[k] for v in views) for k in
                   ("foreground", "rgba_changed", "rgb_gt8", "alpha_changed", "silhouette_128")})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trial", type=Path, nargs="?", default=HERE / "untangle.json")
    evidence = json.loads(parser.parse_args().trial.read_text())
    summary = summarize(evidence)
    require(evidence["summary"] == summary, "summary mismatch")
    print(json.dumps(summary, indent=2))
