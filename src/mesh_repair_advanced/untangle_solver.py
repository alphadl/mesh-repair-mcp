"""Bounded local untangling by searching changes in tetrahedral orientation.

The routine proposes positions. Callers must validate the complete exported
surface and apply their own distortion gate before accepting a proposal.
"""
from __future__ import annotations

import heapq
from itertools import combinations

import numpy as np


_MAX_MOVABLE = 16
_MAX_FITS = 320
_MAX_LOCAL_FITS = 80
# For a crossing edge and face, each row omits one of their five vertices.
_FIVE = np.array([np.delete(np.arange(5), i) for i in range(5)])


def _norm(vectors):
    return np.linalg.norm(vectors, axis=-1)


def _volumes(points):
    """Six times each oriented tetrahedron's signed volume."""
    edges = points[..., 1:, :] - points[..., :1, :]
    return (np.cross(edges[..., 0, :], edges[..., 1, :]) * edges[..., 2, :]).sum(axis=-1)


def _patches(faces, pairs):
    # Treat both sides of a crossing as a unit, even for distinct shells.
    involved = np.unique(faces[pairs])
    if len(involved) > 256:
        return []
    links = {i: set() for i in involved}
    for group in faces[pairs].reshape(-1, 6):
        for i in group:
            links[i].update(group)
    for face in faces[np.isin(faces, involved).sum(axis=1) > 1]:
        neighbors = links.keys() & set(face)
        for i in neighbors:
            links[i].update(neighbors)
    out = []
    while links:
        pending, patch = {next(iter(links))}, set()
        while pending:
            node = pending.pop()
            patch.add(node)
            pending.update(links.pop(node) - patch)
        if len(patch) > _MAX_MOVABLE or len(out) >= 32:
            return []
        out.append(np.array(sorted(patch)))
    return out


def _crossing(triangles, points):
    """Return a crossing edge and face, or all vertices for boundary contacts."""
    for a, b in ((0, 1), (1, 0)):
        for edge in combinations(triangles[a], 2):
            cell = (*edge, *triangles[b])
            if len(set(cell)) != 5:
                continue
            coords = points[list(cell)]
            # An edge crosses the opposite triangle if its first endpoint
            # has a negative barycentric weight for its other endpoint
            # and positive weights for the three triangle vertices.
            sign = np.array([1, -1, 1, -1, 1])
            cofactors = sign * _volumes(coords[_FIVE])
            if cofactors[0] * cofactors[1] > 0 and (cofactors[0] * cofactors[2:] < 0).all():
                return sorted(cell)
    return sorted(set(triangles.ravel()))


class _Patch:
    """Local contact queries include stationary neighbors around the moving star."""
    def __init__(self, vertices, faces, affected, ids, unit, detector, indices):
        self.indices = indices
        self.best = {}
        self.attempts = 0
        self.faces = faces
        self.affected = affected
        self.detector = detector
        self.ids = ids
        self.unit = unit
        self.start = vertices
        self.points = (vertices - vertices[ids].mean(axis=0)) / unit
        self.local = faces[affected]
        tri = self.points[self.local]
        edges = tri[:, 1:] - tri[:, :1]
        normal = np.cross(edges[:, 0], edges[:, 1])
        self.normals = normal / _norm(normal)[:, None]
        axis = edges[:, 0] / _norm(edges[:, 0])[:, None]
        basis = np.stack((axis, np.cross(self.normals, axis)), axis=2)
        self.inverse = np.linalg.inv(edges @ basis)

    def _probe(self, change):
        points = self.start.copy()
        points[self.ids] = (points[self.ids] + self.unit * change[:-1].reshape(-1, 3)).astype(np.float32)
        # Even a valid continuous optimizer step can collapse a very small
        # triangle when rounded to float32. Don't pass it to a native kernel.
        tri = points[self.faces]
        area = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        if not np.isfinite(points).all() or np.any((area == 0).all(axis=1)):
            raise ValueError("Invalid or degenerate local patch")
        pairs = self.detector(points, self.faces, detect_only=True, first_only=False, cutoff=1000)[2]
        if (pairs.ndim != 2 or pairs.shape[1] != 2 or pairs.dtype.kind not in "iu"
                or np.any(pairs < 0) or np.any(pairs >= len(self.faces))):
            raise ValueError("Invalid intersection witnesses")
        # Native parallel traversal can change pair order. Stabilize the
        # tie-breaking order for the bounded search.
        local = np.sort(pairs[self.affected[pairs].any(axis=1)], axis=1)
        return points, local[np.lexsort(local.T[::-1])]

    def _branches(self, points, hits, active):
        # A crossing cannot vanish without changing the sign of at least
        # one of its oriented volumes. Branch at one contact at a time.
        groups = []
        for hit in hits:
            triangles = self.faces[hit]
            cell = _crossing(triangles, points)
            shared = set(triangles[0]) & set(triangles[1])
            choices = [c for c in combinations(cell, 4)
                       if c not in active and shared.issubset(c) and not set(c).isdisjoint(self.ids)]
            if not choices:
                return []
            groups.append(choices)
        group = min(groups, key=len)
        target = points[np.asarray(group)]
        signs = np.sign(_volumes(target))
        scales = _norm(target - target.mean(axis=1, keepdims=True)).max(axis=1)
        weights = [sum(c in g for g in groups) for c in group]
        order = np.argsort(np.abs(_volumes(target)) / scales**2 / np.square(weights))
        return [(group[k], s) for k in order for s in ([-signs[k]] if signs[k] else [-1, 1])]

    def _fit(self, start, active, focus=None):
        """Minimize the worst of displacement, log stretch and angular change.

        Unit cost is the strict fidelity target. A proposal outside this
        target is useful only as a review candidate and is never certified here.
        """
        from scipy.optimize import minimize

        cells = np.array(list(active))
        original = self.points[cells]
        radius = _norm(original - original.mean(axis=1, keepdims=True)).max(axis=1)
        signs = np.array(list(active.values())) / radius**2

        def constraints(batch):
            delta = batch[:, :-1].reshape(len(batch), -1, 3)
            bound = batch[:, -1:]
            angles = bound
            if focus is not None:
                angles = np.where(np.arange(len(self.local)) == focus, bound, .999)
                bound = .999
            points = np.broadcast_to(self.points, (len(batch), *self.points.shape)).copy()
            points[:, self.ids] += delta
            tri = points[:, self.local]
            gradient = self.inverse @ (tri[:, :, 1:] - tri[:, :, :1])
            normal = np.cross(gradient[:, :, 0], gradient[:, :, 1])
            area = _norm(normal)
            # The two singular values are the principal stretches. Their
            # product is the area ratio and squared sum the Frobenius norm squared.
            half = (gradient**2).sum(axis=(-2, -1)) * 0.5
            high = np.sqrt(half + np.sqrt(np.maximum(0, half**2 - area**2)))
            low = area / np.maximum(high, 1e-15)
            cosine = (normal * self.normals).sum(axis=-1) / np.maximum(area, 1e-15)
            return np.column_stack((
                _volumes(points[:, cells]) * signs - (.0004 if focus is not None else .002),
                bound**2 - (delta**2).sum(axis=-1),
                4 * (1.25**bound - high),
                4 * (low - 1.25**-bound),
                5 * (cosine - np.cos(angles * np.pi / 6)),
            ))

        def jacobian(x):
            changes = np.eye(len(x) + 1, len(x)) * 1e-6
            values = constraints(x + changes)
            return ((values[:-1] - values[-1]) * 1e6).T

        x = start.copy()
        x[-1] = max(1.1, x[-1])
        result = minimize(
            lambda z: z[-1] + 0.0005 * (z[:-1] @ z[:-1]), x,
            jac=lambda z: np.r_[0.001 * z[:-1], 1.0],
            bounds=[(-2, 2)] * (len(x) - 1) + [(1e-4, 2.0)],
            constraints={"type": "ineq", "fun": lambda z: constraints(z[None])[0], "jac": jacobian},
            method="SLSQP", options={"maxiter": 48, "ftol": 1e-7},
        )
        # This tolerance only prunes the search. A surviving step still
        # needs collision checks and a fresh measurement of the stored mesh.
        if np.isfinite(result.x).all() and np.min(constraints(result.x[None])) > -1e-3:
            return result.x
        return None

    def search(self, budget):
        initial = np.zeros(3 * len(self.ids) + 1)
        points, hits = self._probe(initial)
        if not len(hits):
            return points[self.ids]
        queue = [(0., 0, initial, {}, points, hits)]
        seen = set()
        best, score = None, 2.
        while queue and len(seen) < budget:
            _, _, state, active, points, hits = heapq.heappop(queue)
            for cell, sign in self._branches(points, hits, active):
                constraints = {**active, cell: sign}
                key = frozenset(constraints.items())
                if key in seen:
                    continue
                if len(seen) >= budget:
                    break
                seen.add(key)
                self.attempts += 1
                step = self._fit(state, constraints)
                if step is None or step[-1] >= score:
                    continue
                proposal, contacts = self._probe(step)
                if not len(contacts):
                    score, best = step[-1], proposal[self.ids]
                    self.best = constraints
                    if score < .999:
                        return best
                elif len(constraints) < 10 and len(contacts) < 48:
                    priority = step[-1] + .07 * len(contacts) + .015 * len(constraints)
                    heapq.heappush(queue, (priority, len(seen), step, constraints, proposal, contacts))
        return best


def _build(output, faces, ids, unit):
    from igl.copyleft.cgal import remesh_self_intersections

    touched = np.isin(faces, ids).any(axis=1)
    if touched.sum() > 256:
        return None
    triangles = output[faces]
    vertices = triangles[touched].reshape(-1, 3)
    nearby = ((triangles.min(axis=1) <= vertices.max(axis=0) + 3 * unit).all(axis=1)
              & (triangles.max(axis=1) >= vertices.min(axis=0) - 3 * unit).all(axis=1))
    if nearby.sum() > 512:
        return None
    indices, inverse = np.unique(faces[nearby].ravel(), return_inverse=True)
    return _Patch(output[indices], inverse.reshape(-1, 3), touched[nearby],
                  np.searchsorted(indices, ids), unit, remesh_self_intersections, indices)


def _refine(patch, output, faces, ids, candidate):
    """Spread difficult moves over adjacent vertices of active tetrahedra."""
    cells = patch.indices[np.array(list(patch.best))]
    extra = np.union1d(ids, cells)
    if len(extra) > _MAX_MOVABLE:
        return None
    expanded = _build(output, faces, extra, patch.unit)
    if expanded is None:
        return None
    local = np.searchsorted(expanded.indices, cells)
    constraints = dict(zip(map(tuple, local), patch.best.values()))
    start = np.zeros((len(extra), 3))
    start[np.searchsorted(extra, ids)] = (candidate - output[ids]) / patch.unit
    state = expanded._fit(np.r_[start.ravel(), 1.5], constraints)
    if state is None:
        return None
    proposal, contacts = expanded._probe(state)
    if len(contacts):
        return None
    if state[-1] < .999:
        return extra, proposal[expanded.ids]

    # Try to contain remaining distortion to one face. Minimize its angle
    # while targeting all displacement and stretch limits and all other
    # normals. The caller's strict test still includes every face.
    tri = proposal[expanded.local]
    edges = tri[:, 1:] - tri[:, :1]
    normal = np.cross(edges[:, 0], edges[:, 1])
    cosine = (normal * expanded.normals).sum(axis=1) / _norm(normal)
    for focus in np.argsort(cosine)[:3]:
        step = expanded._fit(state, constraints, focus)
        if step is None:
            continue
        points, hits = expanded._probe(step)
        if not len(hits):
            return extra, points[expanded.ids]
    return extra, proposal[expanded.ids]


def _search(output, faces, patches, unit):
    budget = _MAX_FITS
    for ids in patches:
        patch = _build(output, faces, ids, unit)
        if patch is None:
            return None
        candidate = patch.search(min(budget, _MAX_LOCAL_FITS))
        if candidate is None:
            return None
        budget -= patch.attempts
        if patch.best and budget >= 4 and _norm(candidate - output[ids]).max() > unit:
            budget -= 4
            refined = _refine(patch, output, faces, ids, candidate)
            if refined is not None:
                ids, candidate = refined
        output[ids] = candidate
    return output


def solve(vertices, faces, pairs):
    """Propose float32-representable positions on a welded GLB triangle mesh.

    The source positions must already round-trip exactly. Exceeding the
    patch or search budgets leaves the entire source unchanged.
    """
    if not 0 < len(pairs) <= 128 or not 0 < len(faces) <= 100_000 or not 0 < len(vertices) <= 300_000:
        return None
    faces = np.asarray(faces, dtype=np.int64)
    pairs = np.asarray(pairs, dtype=np.int64)
    output = np.array(vertices, dtype=np.float64, copy=True)
    if (output.shape != (len(output), 3) or faces.shape != (len(faces), 3)
            or pairs.shape != (len(pairs), 2) or not np.isfinite(output).all()
            or faces.min() < 0 or faces.max() >= len(output)
            or pairs.min() < 0 or pairs.max() >= len(faces)):
        return None
    unit = np.linalg.norm(np.ptp(output, axis=0)) * .001
    if not np.isfinite(unit) or unit <= 0 or not np.array_equal(output, output.astype(np.float32)):
        return None
    patches = _patches(faces, pairs)
    if not patches:
        return None

    # Load SciPy's BLAS first. These tiny dense least-squares systems can be
    # much slower with a large thread pool. Restore its setting on every exit.
    from scipy.optimize import minimize  # noqa: F401
    from threadpoolctl import threadpool_limits

    try:
        with threadpool_limits(limits=1, user_api="blas"), np.errstate(
            invalid="raise", divide="raise", over="raise"
        ):
            return _search(output, faces, patches, unit)
    except (ArithmeticError, np.linalg.LinAlgError, RuntimeError, TypeError, ValueError):
        return None
