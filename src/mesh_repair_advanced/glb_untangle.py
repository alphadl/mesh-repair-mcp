"""Conservative position-only repair for small local crossings on a closed surface."""
from __future__ import annotations

from copy import deepcopy

import numpy as np

from .glb_io import MAX_BYTES, encode, parse

LIMITS = dict(max_displacement_relative=0.001, max_normal_angle=30.0,
              stretch_min=0.8, stretch_max=1.25)
MAX_PAIRS = 128
MAX_FACES = 100_000
MAX_EXAMPLES = 24


def _frames(triangles):
    edges = triangles[:, 1:] - triangles[:, :1]
    normal = np.cross(edges[:, 0], edges[:, 1])
    normal /= np.linalg.norm(normal, axis=1)[:, None]
    first = edges[:, 0] / np.linalg.norm(edges[:, 0], axis=1)[:, None]
    # Coordinates in the triangle's own orthonormal tangent basis.
    return normal, edges @ np.stack((first, np.cross(normal, first)), axis=2)


def fidelity(before, after, faces):
    """Measure the float32-deliverable surface, including every neighboring face."""
    distances = np.linalg.norm(after - before, axis=1)
    diagonal = np.linalg.norm(np.ptp(before, axis=0))
    moved = distances > 0
    affected = np.flatnonzero(moved[faces].any(axis=1))
    if not len(affected) or diagonal <= 0:
        raise ValueError("No measurable repair")
    local = faces[affected]
    with np.errstate(invalid="raise", divide="raise", over="raise"):
        old, x = _frames(before[local])
        new, y = _frames(after[local])
        angles = np.degrees(np.arccos(np.clip((old * new).sum(axis=1), -1, 1)))
        stretch = np.linalg.svd(np.linalg.solve(x, y), compute_uv=False)
        relative = distances / diagonal
    if not all(np.isfinite(a).all() for a in (angles, stretch, relative)):
        raise ValueError("Invalid local distortion")
    out = ((angles > LIMITS["max_normal_angle"])
           | (stretch[:, 0] > LIMITS["stretch_max"])
           | (stretch[:, 1] < LIMITS["stretch_min"])
           | (relative[local].max(axis=1) > LIMITS["max_displacement_relative"]))
    ids = affected[out]
    return dict(
        changed_positions=int(moved.sum()), changed_triangles=len(affected),
        max_displacement_relative=float(relative.max()),
        max_normal_angle=float(angles.max()), worst_normal_face=int(affected[angles.argmax()]),
        stretch_min=float(stretch.min()), stretch_max=float(stretch.max()),
        normal_flips=int((angles >= 90).sum()), face_index_base=0,
        over_limit_faces=len(ids), over_limit_examples=ids[:MAX_EXAMPLES].tolist(),
        passes=not len(ids),
    )


def _positions(asset, xyz):
    """Append positions so interleaved UVs, shared views and image bytes stay intact."""
    part = asset.parts[0]
    h = deepcopy(asset.header)
    primitive = h["meshes"][0]["primitives"][0]
    original = bytes(asset.binary)
    offset = (len(original) + 3) & ~3
    if offset + xyz.nbytes > MAX_BYTES:
        raise ValueError("Untangled positions exceed the GLB byte budget")
    binary = original + bytes(offset - len(original)) + xyz.tobytes()
    h["buffers"][0]["byteLength"] = len(binary)
    primitive["attributes"]["POSITION"] = len(h["accessors"])
    h["accessors"].append(dict(
        bufferView=len(h["bufferViews"]), componentType=5126,
        type="VEC3", count=len(xyz), min=xyz.min(axis=0).tolist(), max=xyz.max(axis=0).tolist(),
    ))
    h["bufferViews"].append(dict(buffer=0, byteOffset=offset, byteLength=xyz.nbytes, target=34962))
    payload = encode(h, binary)
    checked = parse(payload)
    new = checked.parts[0]
    if (checked.header != h or checked.binary != binary or not np.array_equal(xyz, new.vertices)
            or not np.array_equal(part.faces, new.faces) or part.attrs.keys() != new.attrs.keys()
            or any(not np.array_equal(values, new.attrs[k])
                   for k, values in part.attrs.items() if k != "POSITION")):
        raise ValueError("Unexpected change to the GLB while updating local positions")
    return checked, payload


def propose(asset, checks, evidence):
    """Build a proposal. The caller still has to verify both staged GLBs."""
    from .untangle_solver import solve

    def reject(reason):
        evidence.update(status="failed", reason=reason)
        return None

    part = asset.parts[0]
    evidence.update(before_pairs=checks["violation_count"], limits=dict(LIMITS))
    if (not checks["search_complete"] or checks["coverage"] != "complete_float"
            or checks["truncated"] or checks["uncertain_pairs"]
            or len(checks["pairs"]) != checks["violation_count"]
            or not 0 < len(checks["pairs"]) <= MAX_PAIRS or len(part.faces) > MAX_FACES):
        return reject("incomplete_or_over_budget")
    if not np.array_equal(part.transform, np.eye(4)):
        return reject("transformed_surface")
    if "NORMAL" in part.attrs or "TANGENT" in part.attrs:
        return reject("authored_normal_or_tangent")
    if any(p["relation"] not in ("triangle_crossing", "shared_vertex_crossing")
           for p in checks["pairs"]):
        return reject("unsupported_contact")
    try:
        from igl.copyleft.cgal import remesh_self_intersections
        from scipy.optimize import minimize  # noqa: F401
        from threadpoolctl import threadpool_limits  # noqa: F401
    except (ImportError, OSError, ValueError) as exc:
        raise ValueError("Local crossing repair requires a working mesh-repair-mcp[untangle] installation") from exc

    pairs = [p["faces"] for p in checks["pairs"]]
    # Exclude unreferenced POSITIONs from the bounding box and keep their
    # storage values unchanged. Exact duplicate seam vertices move together.
    used = np.unique(part.faces)
    original, groups = np.unique(part.vertices[used], axis=0, return_inverse=True)
    groups = groups.reshape(-1)
    faces = groups[np.searchsorted(used, part.faces)].astype(np.int64)
    try:
        candidate = solve(original.copy(), faces.copy(), pairs)
        if candidate is None:
            return reject("no_bounded_solution")
        with np.errstate(over="raise", invalid="raise"):
            after = np.asarray(candidate, dtype="<f4").astype(np.float64)
        if (after.shape != original.shape or not np.isfinite(after).all()
                or len(np.unique(after, axis=0)) != len(original)):
            return reject("invalid_or_merged_positions")
        metrics = fidelity(original, after, faces)
        evidence["metrics"] = metrics
        if metrics["normal_flips"]:
            return reject("flipped_faces")
        # An independent whole-surface test must agree with the native
        # detector that runs again on the serialized geometry copy.
        remaining = remesh_self_intersections(
            np.ascontiguousarray(after), np.ascontiguousarray(faces),
            detect_only=True, first_only=True, cutoff=1000,
        )[2]
        evidence["cgal_clear"] = not len(remaining)
        if len(remaining):
            return reject("cgal_remaining_intersection")
    except (ArithmeticError, np.linalg.LinAlgError, RuntimeError, TypeError, ValueError):
        return reject("inconclusive_solver_or_verification")
    xyz = part.attrs["POSITION"].astype("<f4", copy=True)
    xyz[used] = after[groups]
    evidence["changed_render_vertices"] = int(np.any(xyz != part.attrs["POSITION"], axis=1).sum())
    return _positions(asset, xyz)
