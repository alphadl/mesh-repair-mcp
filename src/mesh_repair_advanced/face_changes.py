"""Compare indexed triangles in model units without inferring nearest neighbors."""

from __future__ import annotations

import csv
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from .backends.numpy_backend import _valid_faces

PAGE_SIZE = 24


def _odd(f):
    a, b, c = f.T
    return (a > b) ^ (a > c) ^ (b > c)


def _positions(source, target):
    """Pair equal triangle multisets by occurrence, respecting cleanup's first survivor."""
    _, position = np.unique(
        np.vstack((source.vertices, target.vertices)), axis=0, return_inverse=True
    )
    left, right = np.split(position.ravel(), [len(source.vertices)])
    a, b = left[source.faces], right[target.faces]
    # A sorted position triple ignores vertex renumbering, rotation and winding.
    keys = np.sort(np.vstack((a, b)), axis=1)
    _, first, groups = np.unique(
        keys.view(f"V{keys.dtype.itemsize * 3}").ravel(),
        return_index=True,
        return_inverse=True,
    )
    old, new = np.split(groups.ravel(), [len(a)])
    old_order = old.argsort(kind="stable")
    new_order = new.argsort(kind="stable")
    old_sorted = old[old_order]
    rank = np.arange(len(old)) - np.searchsorted(old_sorted, old_sorted)
    index = np.searchsorted(new[new_order], old_sorted) + rank
    within = index < len(new)
    valid = np.flatnonzero(within)
    matches = valid[new[new_order[index[valid]]] == old_sorted[valid]]
    mapping = np.full(len(a), -1, dtype=np.int64)
    mapping[old_order[matches]] = new_order[index[matches]]
    return mapping, first[old], a, b


def compare_faces(source, target, *, offset=0, csv_dir=None, match_indices=True):
    """Return bounded, stable rows and optional complete CSV in a fresh review directory.

    Only an index-preserving operation with matching connectivity can measure
    displacement by ID. For remeshed regions we report both unmatched sets.
    """
    if type(offset) is not int or offset < 0:
        raise ValueError("face_offset must be a non-negative integer")
    n, m = len(source.faces), len(target.faces)
    source_id, target_id = source.fingerprint(), target.fingerprint()
    report = dict(
        coverage="complete",
        index_base=0,
        source_fingerprint=source_id,
        candidate_fingerprint=target_id,
        source_faces=n,
        candidate_faces=m,
        added_faces=0,
        removed_faces=0,
        moved_faces=0,
        reversed_faces=0,
        unchanged_faces=n,
        moved_vertices=0,
        max_displacement=0.0,
        units=source.metadata.get("units", "input_units"),
        rows=[],
        offset=offset,
        changed_faces=0,
        next_offset=None,
        truncated=False,
        csv_path=None,
        csv_sha256=None,
        correspondence="identity",
        motion_scope="original_vertices",
    )
    if source_id == target_id:
        return report

    a, b = source.faces, target.faces
    indexed = (
        match_indices
        and (
            target.metadata.get("topology_preserved") is True
            or target.metadata.get("face_prefix_preserved") is True
        )
        and len(source.vertices) <= len(target.vertices)
        and n <= m
        and np.array_equal(np.sort(a, axis=1), np.sort(b[:n], axis=1))
    )
    if indexed:
        report["correspondence"] = "preserved_indices"
        mapping = first = np.arange(n)
        with np.errstate(over="ignore"):
            delta = target.vertices[: len(source.vertices)] - source.vertices
            distances = np.hypot(np.hypot(*delta[:, :2].T), delta[:, 2])
        if not np.isfinite(distances).all():
            return compare_faces(
                source, target, offset=offset, csv_dir=csv_dir, match_indices=False
            )
        moved = (distances > 0)[a].any(axis=1)
        report.update(
            moved_vertices=int(np.count_nonzero(distances)),
            max_displacement=float(distances.max()),
            moved_faces=int(moved.sum()),
        )
    else:
        report["correspondence"] = "exact_positions"
        report["motion_scope"] = "retained_triangles"
        mapping, first, a, b = _positions(source, target)
        moved = np.zeros(n, dtype=bool)

    retained = mapping >= 0
    removed = ~retained
    degenerate = removed & ~_valid_faces(source)
    duplicates = removed & ~degenerate & retained[first]
    unmatched = removed & ~degenerate & ~duplicates
    added = np.ones(m, dtype=bool)
    added[mapping[retained]] = False
    added_ids = np.flatnonzero(added)
    if unmatched.any() or (len(added_ids) and not indexed):
        report.update(
            moved_vertices=None,
            moved_faces=None,
            max_displacement=None,
            correspondence="unmatched_geometry",
            coverage="partial_motion",
        )
    reversed_mask = retained & (_odd(a) != _odd(b)[mapping])
    changed = np.flatnonzero(removed | moved | reversed_mask)
    count = len(changed) + len(added_ids)
    report.update(
        added_faces=len(added_ids),
        removed_faces=int(removed.sum()),
        reversed_faces=int(reversed_mask.sum()),
        unchanged_faces=n - len(changed),
        changed_faces=count,
        truncated=count > PAGE_SIZE,
        next_offset=offset + PAGE_SIZE if count > offset + PAGE_SIZE else None,
    )

    def row(i):
        if i >= len(changed):
            j = int(added_ids[i - len(changed)])
            return dict(
                source_face_id=None,
                candidate_face_id=j,
                vertex_ids=None,
                candidate_vertex_ids=target.faces[j].tolist(),
                reason="added",
                max_displacement=None,
            )
        k = int(changed[i])
        j = int(mapping[k]) if retained[k] else None
        record = dict(
            source_face_id=k,
            vertex_ids=source.faces[k].tolist(),
            candidate_face_id=j,
            candidate_vertex_ids=target.faces[j].tolist() if j is not None else None,
            max_displacement=None if j is None else 0.0,
        )
        if degenerate[k]:
            record["reason"] = "degenerate"
        elif duplicates[k]:
            record.update(
                reason="duplicate",
                retained_source_face_id=int(first[k]),
                retained_candidate_face_id=int(mapping[first[k]]),
            )
        elif removed[k]:
            record["reason"] = "removed"
        elif moved[k]:
            ids = [int(v) for v in source.faces[k] if distances[v] > 0]
            record.update(
                reason="moved",
                winding_reversed=bool(reversed_mask[k]),
                max_displacement=float(distances[ids].max()),
                moved_vertices=[
                    dict(
                        vertex_id=v,
                        before=source.vertices[v].tolist(),
                        after=target.vertices[v].tolist(),
                        displacement=float(distances[v]),
                    )
                    for v in ids
                ],
            )
        else:
            record["reason"] = "winding_reversed"
        return record

    report["rows"] = [row(i) for i in range(offset, min(count, offset + PAGE_SIZE))]
    if csv_dir is not None and count > PAGE_SIZE:
        path = csv_dir / "face_changes.csv"
        with TemporaryDirectory(dir=csv_dir) as temp:
            staged = Path(temp) / path.name
            with staged.open("x", newline="", encoding="ascii") as stream:
                fields = (
                    "source_face_id",
                    "candidate_face_id",
                    "reason",
                    "vertex_ids",
                    "candidate_vertex_ids",
                    "retained_source_face_id",
                    "retained_candidate_face_id",
                    "max_displacement",
                    "winding_reversed",
                    "moved_vertices",
                )
                writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
                writer.writeheader()
                for i in range(count):
                    writer.writerow(
                        {
                            k: json.dumps(v, allow_nan=False)
                            if isinstance(v, list)
                            else v
                            for k, v in row(i).items()
                        }
                    )
            digest = sha256()
            with staged.open("rb") as stream:
                for block in iter(lambda: stream.read(1 << 20), b""):
                    digest.update(block)
            os.link(staged, path)
        report.update(csv_path=str(path), csv_sha256=digest.hexdigest())
    return report
