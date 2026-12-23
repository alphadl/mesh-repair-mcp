"""Recreate one shipped geometry JSON from its pinned, locally supplied GLB."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from mesh_repair_advanced.io import load_mesh


def extract(name, source, output):
    root = Path(__file__).resolve().parent
    entries = json.loads((root / "assets/sources.json").read_text())["assets"]
    item = next((entry for entry in entries if entry["id"] == name), None)
    if item is None:
        raise ValueError("Choose a declared public asset")
    if hashlib.sha256(Path(source).read_bytes()).hexdigest() != item["source_sha256"]:
        raise ValueError("Original GLB SHA-256 does not match the pinned source")
    mesh = load_mesh(source, geometry_only=True)
    vertices, inverse = np.unique(mesh.vertices, axis=0, return_inverse=True)
    geometry = {"vertices": vertices.tolist(), "faces": inverse[mesh.faces].tolist()}
    data = (json.dumps(geometry, separators=(",", ":"), allow_nan=False) + "\n").encode()
    if hashlib.sha256(data).hexdigest() != item["geometry_sha256"]:
        raise ValueError("Extracted geometry differs from the recorded derivation")
    with Path(output).open("xb") as handle:
        handle.write(data)
    return item["geometry_sha256"]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=["box", "avocado"])
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path, help="New JSON file")
    args = parser.parse_args()
    print(extract(args.name, args.source, args.output))
