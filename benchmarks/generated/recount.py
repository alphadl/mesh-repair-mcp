"""Reproduce the boundary article from two checked-in experiments (stdlib only)."""
from collections import Counter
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


if __name__ == "__main__":
    recount()
