"""Indexed triangle surfaces, topology observations, and conservative edits.

Indices describe connectivity. Distinct slots at identical coordinates may carry a
seam, so none of the operations in this module merges them.
"""

from __future__ import annotations

import hashlib
import math
import struct
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from fractions import Fraction
from numbers import Integral, Real

Point = tuple[float, float, float]
Triangle = tuple[int, int, int]


def _rows(values, label):
    try:
        for row in values:
            row = tuple(row)
            if len(row) != 3:
                raise ValueError(f"Each {label} must contain exactly three numbers")
            yield row
    except TypeError as exc:
        raise ValueError(f"Expected an iterable of {label} triples") from exc


def _coordinate(value: Real) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("Point coordinates must be real numbers")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError("Coordinate exceeds the finite binary64 range") from exc
    if not math.isfinite(number):
        raise ValueError("Point coordinates must be finite")
    return number if number else 0.0  # A geometric zero has a single encoding.


@dataclass(frozen=True, slots=True, init=False)
class Surface:
    """Immutable snapshot. Points use binary64; triangles use zero-based indices."""

    points: tuple[Point, ...]
    triangles: tuple[Triangle, ...]
    digest: str = field(compare=False, repr=False)

    def __init__(self, points, triangles):
        vertices = tuple(
            tuple(_coordinate(x) for x in row) for row in _rows(points, "point")
        )
        faces = []
        for row in _rows(triangles, "triangle"):
            if any(isinstance(i, bool) or not isinstance(i, Integral) for i in row):
                raise ValueError("Triangle indices must be integers")
            face = tuple(int(i) for i in row)
            if min(face) < 0 or max(face) >= len(vertices):
                raise ValueError("Triangle index outside the point array")
            faces.append(face)
        if not vertices or not faces:
            raise ValueError("A surface requires vertices and at least one triangle")

        digest = hashlib.sha256(b"agentic-mesh/surface/v1\0")
        digest.update(struct.pack("<QQ", len(vertices), len(faces)))
        for point in vertices:
            digest.update(struct.pack("<3d", *point))
        for triangle in faces:
            digest.update(struct.pack("<3Q", *triangle))
        object.__setattr__(self, "points", vertices)
        object.__setattr__(self, "triangles", tuple(faces))
        object.__setattr__(self, "digest", digest.hexdigest())


def _has_area(points, triangle):
    """Test area without a model-wide tolerance that erases small valid features."""
    a, b, c = (points[i] for i in triangle)
    if a == b or b == c or a == c:
        return False
    # A well-separated 2-D determinant certifies non-collinearity. For near-
    # cancellation, underflow or overflow, evaluate the stored floats exactly.
    u = tuple(q - p for p, q in zip(a, b))
    v = tuple(q - p for p, q in zip(a, c))
    for i, j in ((0, 1), (1, 2), (2, 0)):
        left, right = u[i] * v[j], u[j] * v[i]
        error_bound = 16 * sys.float_info.epsilon * (abs(left) + abs(right))
        if abs(left - right) > max(error_bound, sys.float_info.min):
            return True
    u = tuple(Fraction(q) - Fraction(p) for p, q in zip(a, b))
    v = tuple(Fraction(q) - Fraction(p) for p, q in zip(a, c))
    return any(u[i] * v[j] != u[j] * v[i] for i, j in ((0, 1), (1, 2), (2, 0)))


def _signed_volume_sign(points, triangles):
    """Evaluate the volume sign exactly for binary64 points on a closed patch.

    A separate power-of-two scale per axis turns the coordinates into integers.
    Translation and the positive scales preserve the volume sign.
    """
    vertices = {i for triangle in triangles for i in triangle}
    ratios = {i: [value.as_integer_ratio() for value in points[i]] for i in vertices}
    denominators = [max(row[d][1] for row in ratios.values()) for d in range(3)]
    scaled = {
        i: tuple(p * (scale // q) for (p, q), scale in zip(row, denominators))
        for i, row in ratios.items()
    }
    origin = next(iter(scaled.values()))
    relative = {i: tuple(x - y for x, y in zip(p, origin)) for i, p in scaled.items()}
    total = 0
    for a, b, c in triangles:
        ax, ay, az = relative[a]
        bx, by, bz = relative[b]
        cx, cy, cz = relative[c]
        total += (
            ax * (by * cz - bz * cy)
            + ay * (bz * cx - bx * cz)
            + az * (bx * cy - by * cx)
        )
    return (total > 0) - (total < 0)


def _flip(triangle):
    a, b, c = triangle
    return a, c, b


def _invalid_link(pairs):
    """A manifold vertex has one path (boundary) or one cycle (interior)."""
    graph = defaultdict(list)
    for a, b in pairs:
        graph[a].append(b)
        graph[b].append(a)
    if any(len(adjacent) > 2 for adjacent in graph.values()):
        return True
    if sum(len(adjacent) == 1 for adjacent in graph.values()) not in (0, 2):
        return True
    pending = [next(iter(graph))]
    visited = set()
    while pending:
        i = pending.pop()
        if i not in visited:
            visited.add(i)
            pending.extend(graph[i])
    return len(visited) != len(graph)


@dataclass
class _Patch:
    members: list[int]
    closed: bool
    bounds: tuple[tuple[float, float], ...]
    volume_sign: int
    consistent: bool


def _shell_constraint(patches):
    """Refuse uncertain shell relationships, within a bounded broad-phase scan."""
    if len(patches) < 2 or not any(p.closed for p in patches):
        return None
    # Sweep the widest distribution of component origins. This makes a line
    # of disjoint shells inexpensive regardless of the axis it follows.
    axis = max(
        range(3),
        key=lambda d: (
            max(p.bounds[d][0] for p in patches) - min(p.bounds[d][0] for p in patches)
        ),
    )
    active = []
    remaining = 250_000
    for patch in sorted(patches, key=lambda p: p.bounds[axis][0]):
        remaining -= len(active)
        if remaining < 0:
            return "Component overlap scan exceeded its orientation budget"
        active = [p for p in active if p.bounds[axis][1] >= patch.bounds[axis][0]]
        for previous in active:
            if not (previous.closed or patch.closed):
                continue
            if all(
                a <= d and c <= b
                for (a, b), (c, d) in zip(previous.bounds, patch.bounds)
            ):
                return "Overlapping component bounds make shell orientation ambiguous"
        active.append(patch)
    return None


def _incidence(surface):
    """Index directed face uses of edges, and opposite edges incident to each vertex."""
    valid = []
    edges = defaultdict(list)
    links = defaultdict(list)
    for index, triangle in enumerate(surface.triangles):
        if not _has_area(surface.points, triangle):
            continue
        valid.append(index)
        a, b, c = triangle
        for head, tail, other in ((a, b, c), (b, c, a), (c, a, b)):
            edges[min(head, tail), max(head, tail)].append((index, head < tail))
            links[other].append((head, tail))
    return valid, edges, links


def _distinct_valid_faces(surface):
    seen = set()
    for face in surface.triangles:
        key = tuple(sorted(face))
        if key not in seen and _has_area(surface.points, face):
            seen.add(key)
            yield face


def winding_after_deduplication(surface: Surface) -> int:
    """Count conflicts on surviving input triangles before compacting their indices."""
    uses = defaultdict(list)
    for a, b, c in _distinct_valid_faces(surface):
        for u, v in ((a, b), (b, c), (c, a)):
            uses[min(u, v), max(u, v)].append(u < v)
    return sum(len(sides) == 2 and sides[0] == sides[1] for sides in uses.values())


def _neighbors(edges):
    graph = defaultdict(list)
    open_faces = set()
    inconsistent_edges = 0
    for uses in edges.values():
        if len(uses) != 2:
            open_faces.update(index for index, _ in uses)
        first, side = uses[0]
        for second, direction in uses[1:]:
            toggle = side == direction
            graph[first].append((second, toggle))
            graph[second].append((first, toggle))
            if len(uses) == 2 and toggle:
                inconsistent_edges += 1
    return graph, open_faces, inconsistent_edges


def _orient_patches(surface, valid, graph, open_faces):
    """Solve neighboring face parity constraints within each edge-connected patch."""
    flips = {}
    patches = []
    contradictory = False
    for root in valid:
        if root in flips:
            continue
        flips[root] = False
        members = []
        pending = [root]
        while pending:
            index = pending.pop()
            members.append(index)
            for neighbor, toggle in graph[index]:
                expected = flips[index] ^ toggle
                if neighbor not in flips:
                    flips[neighbor] = expected
                    pending.append(neighbor)
                elif flips[neighbor] != expected:
                    contradictory = True
        closed = open_faces.isdisjoint(members)
        coherent = [
            _flip(surface.triangles[i]) if flips[i] else surface.triangles[i]
            for i in members
        ]
        points = [surface.points[i] for i in {v for face in coherent for v in face}]
        bounds = tuple(
            (min(p[d] for p in points), max(p[d] for p in points)) for d in range(3)
        )
        sign = _signed_volume_sign(surface.points, coherent) if closed else 0
        patches.append(
            _Patch(members, closed, bounds, sign, not any(flips[i] for i in members))
        )
    return flips, patches, contradictory


class _Analysis:
    def __init__(self, surface):
        faces = surface.triangles
        valid, edges, links = _incidence(surface)
        graph, open_faces, inconsistent_edges = _neighbors(edges)
        self.flips, self.patches, contradictory = _orient_patches(
            surface, valid, graph, open_faces
        )
        bad_edges = sum(len(uses) > 2 for uses in edges.values())
        bad_vertices = sum(_invalid_link(pairs) for pairs in links.values())
        counts = Counter(tuple(sorted(face)) for face in faces)
        duplicate_count = sum(count - 1 for count in counts.values())
        self.limits = []
        if len(valid) != len(faces) or duplicate_count:
            self.limits.append(
                "Clean degenerate and duplicate triangles before orienting"
            )
        if contradictory or bad_edges or bad_vertices:
            self.limits.append(
                "Surface does not admit a consistent manifold orientation"
            )
        if any(p.closed and not p.volume_sign for p in self.patches):
            self.limits.append("An edge-closed patch encloses zero signed volume")
        shell_constraint = _shell_constraint(self.patches)
        if shell_constraint:
            self.limits.append(shell_constraint)
        self.report = {
            "vertices": len(surface.points),
            "triangles": len(faces),
            "unused_vertices": len(surface.points)
            - len({i for face in faces for i in face}),
            "degenerate_faces": len(faces) - len(valid),
            "duplicate_faces": duplicate_count,
            "boundary_edges": sum(len(uses) == 1 for uses in edges.values()),
            "nonmanifold_edges": bad_edges,
            "nonmanifold_vertices": bad_vertices,
            "winding_conflicts": inconsistent_edges,
            "components": len(self.patches),
            "closed_shells": sum(p.closed for p in self.patches),
            "inward_shells": 0
            if self.limits
            else sum(
                p.closed and p.consistent and p.volume_sign < 0 for p in self.patches
            ),
            "orientation_ambiguous": bool(self.limits),
            "orientation_limits": list(self.limits),
            "self_intersection": None,
        }


def inspect(surface: Surface) -> dict:
    """Report indexed topology, excluding degenerate triangles from incidence.

    Duplicate counts ignore winding. Components are connected by shared edges.
    Winding conflicts count two-sided edges traversed in the same direction.
    Inward shells are counted only when their orientation can be assessed.
    Self-intersections are outside this kernel's inspection scope.
    """
    return _Analysis(surface).report


def _compact(surface, faces):
    used = sorted({i for face in faces for i in face})
    if len(used) == len(surface.points) and faces == surface.triangles:
        return surface
    new_index = {old: new for new, old in enumerate(used)}
    return Surface(
        (surface.points[i] for i in used),
        (tuple(new_index[i] for i in f) for f in faces),
    )


def apply(surface: Surface, action: str) -> Surface:
    """Build one candidate. Refusals leave the caller's snapshot unchanged.

    compact: remove unreferenced vertices, keeping vertex and face order.
    clean: discard zero-area and duplicate indexed triangles, then compact.
    orient: reconcile neighboring triangles; preserve a seed face on each open
    patch, orient disjoint closed shells outward, and refuse ambiguous nesting.
    """
    if action == "compact":
        return _compact(surface, surface.triangles)
    if action == "clean":
        keep = tuple(_distinct_valid_faces(surface))
        if not keep:
            raise ValueError("Cleanup would leave no triangles")
        return _compact(surface, keep)
    if action == "orient":
        analysis = _Analysis(surface)
        if analysis.limits:
            raise ValueError("; ".join(analysis.limits))
        faces = list(surface.triangles)
        for patch in analysis.patches:
            reverse = patch.closed and patch.volume_sign < 0
            for index in patch.members:
                if analysis.flips[index] != reverse:
                    faces[index] = _flip(faces[index])
        if tuple(faces) == surface.triangles:
            return surface
        return Surface(surface.points, faces)
    raise ValueError(f"Unknown geometry action: {action!r}")
