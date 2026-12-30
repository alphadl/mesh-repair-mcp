"""Recount pinned records offline or measure links from original GLBs with --inputs."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def recount():
    original = json.loads((ROOT / "results.json").read_text(encoding="utf-8"))
    audit = json.loads((ROOT / "study.json").read_text(encoding="utf-8"))
    rows = audit["delivery"]
    if original["revision"] != audit["revision"] or len(rows) != 100:
        raise ValueError("Unexpected cohort")
    for i, (a, b) in enumerate(zip(original["native"], rows, strict=True)):
        if b["id"] != i or not b["unchanged"] or any(
            a[k] != b[k] for k in ("id", "sha256", "model", "prompt", "indexed", "positions")
        ):
            raise ValueError(f"Readers disagree on file {i}")
    lost = [x for x in rows if x["indexed"]["boundary"] and not x["positions"]["boundary"]]
    if any(not original["native"][x["id"]]["uv_declared"] or x["seams"]["uv_split"] < 1 for x in lost):
        raise ValueError("Missing sampled seam evidence")
    print("Triangles", sum(x["indexed"]["faces"] for x in rows))
    print("All boundaries disappear", len(lost))
    print("Of these, newly >2", sum(x["indexed"]["nonmanifold"] == 0
                                   and x["positions"]["nonmanifold"] > 0 for x in lost))
    print("Of these, already >2", sum(x["indexed"]["nonmanifold"] > 0 for x in lost))
    print("Files / boundary (indexed, grouped) / >2 (indexed, grouped)")
    for name in [*Counter(x["model"] for x in rows), "All"]:
        group = [x for x in rows if name == "All" or x["model"] == name]
        print(name, len(group), *(sum(x[v][k] > 0 for x in group)
              for k in ("boundary", "nonmanifold") for v in ("indexed", "positions")))
    for i in (0, 1, 2, 23, 76):
        x = rows[i]
        print(i, x["prompt"], x["indexed"], x["positions"], x["seams"]["uv_split"])
    return rows


VIEWS = ("indexed", "positions")


def measure(inputs, spec):
    """Audit one immutable original. Never infer links from edge summaries."""
    from mesh_repair_advanced.glb_audit import audit
    from mesh_repair_advanced.glb_io import parse

    path = inputs / f"{spec['id']:03}.glb"
    if path.stat().st_size != spec["size"]:
        raise ValueError(f"Length mismatch: {path}")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != spec["sha256"]:
        raise ValueError(f"Digest mismatch: {path}")
    report, _ = audit(parse(raw))
    if sha256(path.read_bytes()).hexdigest() != spec["sha256"]:
        raise ValueError(f"Source changed: {path}")
    item = dict(id=spec["id"], sha256=spec["sha256"], unchanged=True)
    for view in VIEWS:
        data = report[view]
        if any(data[k] != value for k, value in spec[view].items()):
            raise ValueError(f"Historical metrics mismatch: {path} {view}")
        if data["vertex_links"]["status"] != "complete":
            raise ValueError(f"Incomplete vertex links: {path} {view}")
        item[view] = data["nonmanifold_vertices"]
    item["introduced"] = report["introduced_nonmanifold_vertices"]
    item["new_disconnected"] = report["introduced_without_overfull_edge"]
    delta = report["vertex_changes"]["grouping"]
    item["resolved"] = delta["resolved_defects"]
    item["persistent"] = delta["persistent_defects"]
    return item


def vertex_summary(original, evidence):
    """Join by pinned identity. Missing or incomplete views are never zeros."""
    rows = evidence["rows"]
    if evidence["revision"] != original["revision"] or len(rows) != 100:
        raise ValueError("Unexpected vertex cohort")
    lost, closed = [], []
    for i, (spec, row) in enumerate(zip(original["native"], rows, strict=True)):
        if (spec["id"] != i or row["id"] != i or row["sha256"] != spec["sha256"]
                or row["unchanged"] is not True):
            raise ValueError(f"Vertex identity mismatch: {i}")
        for k in (*VIEWS, "introduced", "new_disconnected", "resolved", "persistent"):
            if type(row.get(k)) is not int or row[k] < 0:
                raise ValueError(f"Invalid vertex count: {i} {k}")
        if (any(row[v] > spec[v]["vertices"] for v in VIEWS)
                or not row["new_disconnected"] <= row["introduced"] <= row["positions"]
                or row["persistent"] + row["introduced"] != row["positions"]
                or row["persistent"] + row["resolved"] > row["indexed"]
                or bool(row["persistent"] + row["resolved"]) != bool(row["indexed"])):
            raise ValueError(f"Inconsistent vertex counts: {i}")
        if spec["indexed"]["boundary"] and not spec["positions"]["boundary"]:
            lost.append(row)
            if not spec["positions"]["nonmanifold"]:
                closed.append(row)

    def counts(group):
        return dict(
            files=len(group),
            indexed=sum(x["indexed"] > 0 for x in group),
            positions=sum(x["positions"] > 0 for x in group),
            first=sum(x["indexed"] == 0 < x["positions"] for x in group),
            increase=sum(x["positions"] > x["indexed"] for x in group),
            introduced=sum(x["introduced"] > 0 for x in group),
            new_disconnected=sum(x["new_disconnected"] > 0 for x in group),
            fewer_with_new=sum(
                x["positions"] < x["indexed"] and x["introduced"] > 0 for x in group
            ),
        )

    return dict(all_files=counts(rows), boundaries_disappeared=counts(lost),
                disappeared_without_overfull_edges=counts(closed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, help="Originals 000.glb through 099.glb")
    parser.add_argument("--out", type=Path, help="New vertex JSON for --inputs")
    args = parser.parse_args()
    if bool(args.inputs) != bool(args.out):
        parser.error("--inputs and --out must be used together")
    recount()
    original = json.loads((ROOT / "results.json").read_text(encoding="utf-8"))
    if args.inputs:
        evidence = dict(revision=original["revision"],
                        rows=[measure(args.inputs, spec) for spec in original["native"]])
        summary = vertex_summary(original, evidence)
        with args.out.open("x", encoding="utf-8") as out:
            json.dump(evidence, out, indent=2)
            out.write("\n")
    else:
        evidence = json.loads((ROOT / "vertex-links.json").read_text(encoding="utf-8"))
        summary = vertex_summary(original, evidence)
    print("Files with non-manifold vertices")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
