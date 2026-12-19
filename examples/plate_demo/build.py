"""Build an offline plate explorer and a Hugging Face dataset from checked STL files."""

import argparse
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

import numpy as np

from agentic_mesh import plate_demo as cad_plate
from mesh_repair_advanced.io import load_mesh

HERE = Path(__file__).resolve().parent


def rim_outlines(mesh, contract):
    """Order actual top-rim vertices for this fixed, axis-aligned four-case fixture."""
    # Exclude interior triangulation vertices such as the fan centre on the
    # right half of the one-hole plate. Only walls span both Z planes.
    walls = mesh.faces[np.ptp(mesh.vertices[mesh.faces, 2], axis=1) > 0]
    vertices = mesh.vertices[np.unique(walls)]
    top = vertices[vertices[:, 2] == vertices[:, 2].max(), :2]
    outlines = []
    for target in contract["expected_holes"]:
        # The rim fits inside a 5 mm radius around its expected center. The
        # plate perimeter and the center seam lie outside both neighborhoods.
        delta = top - target["center"]
        rim = top[np.linalg.norm(delta, axis=1) < 5]
        if len(rim) == 0:
            outlines.append([])
            continue
        x, y = (rim - rim.mean(axis=0)).T
        outlines.append(rim[np.argsort(np.arctan2(y, x))].tolist())
    return outlines


def record(folder, case):
    path = folder / case["file"]
    checks = case["checks"]
    holes = checks["holes"]
    right = next(
        (m for m in holes.get("measurements", []) if m["expected_index"] == 1), {}
    )
    return {
        "id": path.stem,
        "stl": path.name,
        "sha256": sha256(path.read_bytes()).hexdigest(),
        "expected": case["expected"],
        "status": case["status"],
        "closed": checks["closed"]["status"],
        "genus": checks["genus"]["actual"],
        "hole_check": holes["status"],
        "hole_count": holes["actual_count"],
        "right_x_mm": right.get("center", [None])[0],
        "right_diameter_mm": right.get("diameter"),
        "spacing_mm": holes.get("measured_spacing"),
    }


def build(folder):
    dataset = folder / "dataset"
    space = folder / "space"
    # Use the same runner as examples/cad_plate.py and mesh-repair cad-demo.
    if cad_plate.run(dataset):
        raise ValueError("Unexpected delivery verdict. Check the installed verifier.")
    report = json.loads((dataset / "report.json").read_text(encoding="utf-8"))
    contract = report["contract"]
    space.mkdir()
    for target in (space, dataset):
        shutil.copyfile(HERE / f"{target.name}.md", target / "README.md")
        shutil.copyfile(HERE.parents[1] / "LICENSE", target / "LICENSE")

    samples = {}
    with (dataset / "cases.jsonl").open("x", encoding="utf-8") as output:
        for case in report["cases"]:
            row = record(dataset, case)
            expected_check = "pass" if row["expected"] == "ready" else "fail"
            if row["closed"] != "pass" or row["hole_check"] != expected_check:
                raise ValueError(f"Unexpected closure or bore check for {row['id']}")
            output.write(json.dumps(row, allow_nan=False) + "\n")
            path = dataset / row["stl"]
            rims = rim_outlines(load_mesh(path), contract)
            if sum(bool(rim) for rim in rims) != row["hole_count"]:
                raise ValueError("Outline disagrees with the measured hole count")
            samples[row["id"]] = {
                "report": case,
                "rims": rims,
                "stl": b64encode(path.read_bytes()).decode("ascii"),
            }

    template = (HERE / "template.html").read_text(encoding="utf-8")
    payload = json.dumps({"contract": contract, "samples": samples}, allow_nan=False)
    html = template.replace("<!--PLATE_DATA-->", payload.replace("<", r"\u003c"))
    (space / "index.html").write_text(html, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Choose a new output directory.")
    with TemporaryDirectory() as scratch:
        build(Path(scratch))
        shutil.copytree(scratch, args.out)
    print(f"Open {args.out / 'space' / 'index.html'} or inspect {args.out / 'dataset'}")
