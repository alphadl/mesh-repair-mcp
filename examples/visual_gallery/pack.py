"""Package the gallery as a static site and a self-contained offline archive."""

import argparse
import json
from pathlib import Path
import re
import shutil
import zipfile

HERE = Path(__file__).resolve().parent
FEATURED = (
    "missing-collar",
    "propeller-winding",
    "bell-reduction",
    "plate-spacing",
    "cap-opening",
    "detached-fragments",
    "rippled-dome",
    "gear-section",
    "plate-hole",
    "duplicated-fins",
    "dented-panel",
    "loose-vertices",
    "arch-thickness",
    "voxel-joint",
    "hose-seam",
    "repair-thin-walls",
)


def catalog(root):
    def priority(file):
        return (
            FEATURED.index(file.stem) if file.stem in FEATURED else len(FEATURED),
            file.stem,
        )

    for file in sorted(root.glob("*.json"), key=priority):
        item = json.loads(file.read_text(encoding="utf-8"))
        if file.stem != item["id"] or not file.stem.replace("-", "").isalnum():
            raise ValueError(f"Invalid case id in {file}")
        yield item


def obj(mesh):
    for point in mesh["vertices"]:
        yield "v " + " ".join(map(str, point)) + "\n"
    for face in mesh["faces"]:
        yield "f " + " ".join(str(i + 1) for i in face) + "\n"


def build(root, output, revision="main"):
    if revision != "main" and not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Expected main or a full Git commit SHA")
    output.mkdir(parents=True, exist_ok=False)
    for name in ("index.html", "viewer.css", "mesh.js", "viewer.js"):
        shutil.copyfile(HERE / "viewer" / name, output / name)
    index = output / "index.html"
    index.write_text(
        index.read_text(encoding="utf-8").replace("/tree/main/", f"/tree/{revision}/"),
        encoding="utf-8",
    )
    # Keep unmeasured native inputs separate from the interactive mesh pairs.
    for source in (HERE / "native-inputs").glob("*/*"):
        if source.name in {"before.obj", "recipe.json"}:
            target = output / source.relative_to(HERE)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    items = list(catalog(root))
    if not items:
        raise ValueError("No model pairs found")
    for case in items:
        folder = output / "cases" / case["id"]
        folder.mkdir(parents=True)
        for name in ("before", "after"):
            with (folder / (name + ".obj")).open(
                "w", encoding="ascii", newline="\n"
            ) as file:
                file.writelines(obj(case[name]))
        recipe = {key: v for key, v in case.items() if key not in ("before", "after")}
        (folder / "recipe.json").write_text(
            json.dumps(recipe, indent=2, allow_nan=False) + "\n", encoding="utf-8"
        )
        del case["recipe"]
    # Static script, rather than fetch(), so file:// works without a server.
    data = json.dumps(items, separators=(",", ":"), allow_nan=False)
    (output / "cases.js").write_text(
        "window.MESH_CASES = " + data + ";\n", encoding="utf-8"
    )
    shutil.copyfile(HERE.parents[1] / "LICENSE", output / "LICENSE")
    files = sorted(p for p in output.rglob("*") if p.is_file())
    with zipfile.ZipFile(output / "mesh-repair-gallery.zip", "x") as archive:
        for file in files:
            entry = zipfile.ZipInfo(file.relative_to(output).as_posix())
            archive.writestr(
                entry, file.read_bytes(), compress_type=zipfile.ZIP_DEFLATED
            )
        # Bundle the exact capture scripts, including the reference to the full checkout.
        for path in sorted(
            [*HERE.glob("*.py"), HERE / "README.md", HERE / "snapshots.cjs"]
        ):
            entry = zipfile.ZipInfo("source/" + path.name)
            archive.writestr(
                entry, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED
            )
    print(f"Packaged {len(items)} pairs in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--cases", type=Path, default=HERE / "cases")
    parser.add_argument(
        "--revision", default="main", help="Git commit for the reproduction link"
    )
    args = parser.parse_args()
    build(args.cases, args.output, args.revision)
