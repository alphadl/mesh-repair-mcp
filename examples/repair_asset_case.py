"""Repair deliberately reversed triangles on Microsoft's CC0 Avocado sample.

Download the pinned GLB from docs/gallery.md, then run
python examples/repair_asset_case.py Avocado.glb avocado-review
"""

import argparse
import hashlib
import json
from pathlib import Path
import struct

import numpy as np

from agentic_mesh import Surface, Workspace

MODEL_DIRECTORY = (
    "https://github.com/KhronosGroup/glTF-Sample-Assets/tree/"
    "0b4f3a5862f3037c7092206e75c6f2a31a504ca5/Models/Avocado"
)
SOURCE_SHA256 = "ccc9c3ce56423720b09399c2351537207cd5a65f859f9e6e2f30922762f3abd4"


class Avocado:
    """Access the single tightly packed indexed primitive in this specific asset."""

    def __init__(self, path, *, expected_sha256=None):
        self.data = Path(path).read_bytes()
        if expected_sha256 and hashlib.sha256(self.data).hexdigest() != expected_sha256:
            raise ValueError("Use the pinned Avocado.glb linked in docs/gallery.md")
        json_length = struct.unpack_from("<I", self.data, 12)[0]
        self.model = json.loads(self.data[20 : 20 + json_length])
        self.binary_offset = 28 + json_length
        self.primitive = self.model["meshes"][0]["primitives"][0]
        self.vertices = self.attribute("POSITION")
        self.faces = self.accessor(self.primitive["indices"]).reshape(-1, 3)

    def accessor(self, index):
        accessor = self.model["accessors"][index]
        view = self.model["bufferViews"][accessor["bufferView"]]
        dtype = {5123: "<u2", 5126: "<f4"}[accessor["componentType"]]
        columns = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[accessor["type"]]
        offset = (
            self.binary_offset
            + view.get("byteOffset", 0)
            + accessor.get("byteOffset", 0)
        )
        return np.frombuffer(
            self.data, dtype, accessor["count"] * columns, offset
        ).reshape(-1, columns)

    def attribute(self, name):
        return self.accessor(self.primitive["attributes"][name])

    def write_winding(self, path, faces):
        original = self.faces
        updated = np.asarray(faces, dtype=original.dtype)
        if updated.shape != original.shape or not np.array_equal(
            np.sort(updated, axis=1), np.sort(original, axis=1)
        ):
            raise ValueError(
                "This fixture writer permits only reordering corners within each triangle"
            )
        view = self.model["bufferViews"][
            self.model["accessors"][self.primitive["indices"]]["bufferView"]
        ]
        start = self.binary_offset + view["byteOffset"]
        output = bytearray(self.data)
        output[start : start + updated.nbytes] = updated.tobytes()
        with path.open("xb") as handle:
            handle.write(output)


def run(source_path, directory):
    original = Avocado(source_path, expected_sha256=SOURCE_SHA256)
    directory.mkdir(parents=True, exist_ok=False)
    # Recreate a local winding defect on the cut face. The repair receives only
    # the resulting positions and triangle rows; it does not see this selector.
    centroids = original.vertices[original.faces].mean(axis=1)
    normals = original.attribute("NORMAL")[original.faces].mean(axis=1)
    selected = (
        (normals[:, 2] < -0.55)
        & (np.abs(centroids[:, 0]) < 0.011)
        & (centroids[:, 1] > 0.019)
        & (centroids[:, 1] < 0.039)
    )
    broken = original.faces.copy()
    broken[selected] = broken[selected][:, [0, 2, 1]]
    before_path = directory / "before.glb"
    original.write_winding(before_path, broken)

    before = Avocado(before_path)
    workspace = Workspace(directory / "workspace")
    sid = workspace.open(Surface(before.vertices, before.faces))
    diagnosis = workspace.inspect(sid)
    preview = workspace.propose(sid, "orient", expected_version=0)
    if not preview["admissible"]:
        raise RuntimeError(preview["reasons"])
    workspace.accept(sid, preview["candidate_id"], expected_version=0)
    repaired, result = workspace.snapshot(sid, expected_version=1)

    after_path = directory / "after.glb"
    before.write_winding(after_path, repaired.triangles)
    reopened = Avocado(after_path)
    digest = hashlib.sha256(reopened.data).hexdigest()
    if (
        Surface(reopened.vertices, reopened.faces).digest != repaired.digest
        or reopened.data != original.data
    ):
        raise RuntimeError(
            "Reopened candidate does not match the accepted geometry and pristine GLB"
        )
    evidence = {
        "asset": "Avocado",
        "credit": "Microsoft",
        "license": "CC0-1.0",
        "source": MODEL_DIRECTORY,
        "source_sha256": SOURCE_SHA256,
        "operation": "orient",
        "damage": "deliberately reversed triangle winding",
        "faces_reversed": int(selected.sum()),
        "triangles": len(before.faces),
        "winding_conflicts_before": diagnosis["current"]["winding_conflicts"],
        "winding_conflicts_after": result["current"]["winding_conflicts"],
        "status": result["status"],
        "reopened_sha256": digest,
        "byte_identical_to_source": True,
    }
    (directory / "report.json").write_text(
        json.dumps(evidence, indent=2) + "\n", encoding="utf-8"
    )
    return evidence


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("directory", type=Path, help="New output directory")
    args = parser.parse_args()
    print(json.dumps(run(args.source, args.directory), indent=2))
