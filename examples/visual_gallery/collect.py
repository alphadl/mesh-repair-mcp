"""Capture gallery measurements and actual model pairs in a fresh directory."""

import argparse
import hashlib
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
LEGACY = HERE.parent / "meshes" / "repair-gallery"


def sample_obj(path, digest):
    """The three original gallery files use only v and triangular f records."""
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Unexpected input: {path}")
    vertices, faces = [], []
    for row in raw.decode().splitlines():
        if row.startswith("v "):
            vertices.append([float(n) for n in row.split()[1:]])
        elif row.startswith("f "):
            faces.append([int(n) - 1 for n in row.split()[1:]])
    return dict(vertices=vertices, faces=faces)


def originals():
    annotations = {
        "missing-collar": (
            "Reconnect a hollow collar",
            [1.2, -4, 1.35],
            "Bridge the inner and outer walls separately. The central bore stays open.",
            "96 open edges",
            "0 open edges",
        ),
        "detached-fragments": (
            "Remove loose fragments",
            [1.4, -4, 4],
            "Three pieces were identified as debris. The tab and its mounting hole remain intact.",
            "4 components",
            "1 component",
        ),
        "dented-panel": (
            "Restore a dented panel",
            [2, -5, 2.1],
            "Project the dent onto the original flat reference. The other 70 vertices stay fixed.",
            "0.42 max depth",
            "0 max depth",
        ),
    }
    for record in json.loads((LEGACY / "manifest.json").read_text())["cases"]:
        key = record["id"]
        title, view, summary, left, right = annotations[key]
        pair = {
            side: sample_obj(LEGACY / key / (side + ".obj"), digest)
            for side, digest in record["obj_sha256"].items()
        }
        yield dict(
            id=key,
            title=title,
            tool="mesh_apply_batch" if key == "missing-collar" else "mesh_apply",
            operation=record["operation"],
            view=view,
            summary=summary,
            beforeLabel=left,
            afterLabel=right,
            **pair,
            recipe=dict(generator="examples/repair_gallery.py", **record),
        )


def write(rows, directory):
    for item in rows:
        slug = item["id"]
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", slug):
            raise ValueError(slug)
        with (directory / (slug + ".json")).open(
            "x", encoding="utf-8", newline="\n"
        ) as file:
            json.dump(
                item, file, allow_nan=False, separators=(",", ":"), ensure_ascii=False
            )
            file.write("\n")
        print(slug, item["beforeLabel"], "→", item["afterLabel"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--blender", help="Blender executable for the full set")
    source.add_argument(
        "--evidence", type=Path, help="Directory with Blender pair JSON from CI"
    )
    source.add_argument(
        "--portable-only",
        action="store_true",
        help="Only NumPy and the existing three OBJ pairs",
    )
    args = parser.parse_args()
    import portable
    import preview

    args.output.mkdir(parents=True, exist_ok=False)
    write(originals(), args.output)
    write(portable.cases(), args.output)
    write(preview.cases(), args.output)
    if args.blender:
        import blender_cases
        import local_edits
        import scene_cases

        for suite in (blender_cases, local_edits, scene_cases):
            write(suite.cases(args.blender), args.output)
    if args.evidence:
        for name in ("blender_cases.json", "local_edits.json", "scene_cases.json"):
            write(
                json.loads((args.evidence / name).read_text(encoding="utf-8")),
                args.output,
            )


if __name__ == "__main__":
    main()
