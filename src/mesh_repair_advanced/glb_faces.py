"""Exact GLB face provenance from the source and the reopened triangle stream."""

from __future__ import annotations

import csv
from hashlib import sha256

import numpy as np


CSV_NAME = "face_changes.csv"
INLINE_LIMIT = 24


def _valid(part, review):
    faces = part.faces
    if not review:
        # Conservative repair only drops repeated IDs and oriented duplicates.
        a, b, c = faces.T
        return (a != b) & (b != c) & (c != a)
    # Independently test local float32 POSITIONs in float64. World transforms
    # can round distinct positions together, so world-space areas are unsuitable.
    positions = part.attrs["POSITION"]
    valid = np.empty(len(faces), dtype=bool)
    for start in range(0, len(faces), 65536):
        xyz = positions[faces[start : start + 65536]].astype(np.float64)
        x, y, z = (xyz[:, 1] - xyz[:, 0]).T
        u, v, w = (xyz[:, 2] - xyz[:, 0]).T
        valid[start : start + len(xyz)] = (
            (x * v != y * u) | (x * w != z * u) | (y * w != z * v)
        )
    return valid


def verify_index_order(part, reopened, *, review):
    """Return each removed source ID and its retained source twin, if any.

    Recompute the legal subsequence without the writer's rotation-based key.
    Parity distinguishes opposite winding while preserving cyclic equivalence.
    GLB input limits keep all source ordinals well within signed int32.
    """
    faces = part.faces
    valid = np.flatnonzero(_valid(part, review)).astype(np.int32)
    triangles = faces[valid]
    a, b, c = triangles.T
    odd = (a > b) ^ (a > c) ^ (b > c)
    keys = np.sort(triangles, axis=1)
    keys[odd, :2] = keys[odd, 1::-1]
    del a, b, c, odd, triangles
    _, first, group = np.unique(
        keys.view("V12").ravel(), return_index=True, return_inverse=True
    )
    representatives = valid[first]
    del _, first, keys
    kept = np.sort(representatives)
    if not np.array_equal(faces[kept], reopened.faces):
        raise ValueError(
            "GLB readback violated the allowed index edits or source order"
        )
    twin = np.full(len(faces), -1, dtype=np.int32)
    twin[valid] = representatives[group]
    removed = np.flatnonzero(twin != np.arange(len(faces), dtype=np.int32)).astype(
        np.int32
    )
    return removed, twin[removed]


def face_changes(
    part, removed, twin, *, review, source_hash, copy_hash, stage, directory
):
    """Bound the protocol response even when millions of rows were removed."""
    invalid = "zero_area" if review else "repeated_index"
    duplicates = int(np.count_nonzero(twin >= 0))
    counts = {invalid: len(removed) - duplicates, "duplicate": duplicates}
    # Deletions alone shift a survivor's ordinal by the preceding removal count.
    candidate_ids = twin - np.searchsorted(removed, twin).astype(np.int32)
    rows = []
    sidecar = None
    checksum = None
    truncated = len(removed) > INLINE_LIMIT
    if truncated:
        sidecar = stage / CSV_NAME
        with sidecar.open("x", newline="", encoding="ascii") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(
                [
                    "source_face_id",
                    "v0",
                    "v1",
                    "v2",
                    "reason",
                    "retained_source_face_id",
                    "retained_candidate_face_id",
                ]
            )
            for src, parent, dst in zip(removed, twin, candidate_ids):
                duplicate = parent >= 0
                writer.writerow(
                    [
                        int(src),
                        *part.faces[src].tolist(),
                        "duplicate" if duplicate else invalid,
                        int(parent) if duplicate else None,
                        int(dst) if duplicate else None,
                    ]
                )
        digest = sha256()
        with sidecar.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1 << 20), b""):
                digest.update(chunk)
        checksum = digest.hexdigest()

    for src, parent, dst in zip(removed[:INLINE_LIMIT], twin, candidate_ids):
        rows.append(
            dict(
                source_face_id=int(src),
                vertex_ids=part.faces[src].tolist(),
                reason="duplicate" if parent >= 0 else invalid,
                retained_source_face_id=int(parent) if parent >= 0 else None,
                retained_candidate_face_id=int(dst) if parent >= 0 else None,
            )
        )

    return dict(
        coverage="complete",
        index_base=0,
        node_id=part.node,
        mesh_id=part.mesh,
        primitive_id=part.primitive,
        source_sha256=source_hash,
        candidate_sha256=copy_hash,
        source_faces=len(part.faces),
        candidate_faces=len(part.faces) - len(removed),
        removed_faces=len(removed),
        removed_by_reason=counts,
        added_faces=0,
        moved_vertices=0,
        max_displacement=0.0,
        rows=rows,
        truncated=truncated,
        csv_path=str(directory / CSV_NAME) if sidecar else None,
        csv_sha256=checksum,
    )
