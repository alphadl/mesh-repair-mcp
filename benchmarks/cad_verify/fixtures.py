"""Ten synthetic CAD designs with explicit drawings in millimetres.

All designs and corruption recipes are local to this benchmark. This module
has no dependency on a verifier, mesh repair package or STL importer.
"""

from collections import Counter
from dataclasses import dataclass
import math
import struct


@dataclass(frozen=True)
class Design:
    name: str
    dimensions: tuple
    fault: str
    # A bore is (center_x, center_y, diameter).
    bores: tuple = ()

    def drawing(self):
        options = {
            "require_closed": True,
            "expected_components": 1,
            "expected_genus": len(self.bores),
            "expected_dimensions": list(self.dimensions),
            "dimension_tolerance": 0.05,
        }
        if self.bores:
            options["expected_holes"] = [
                {"center": [x, y], "diameter": d, "tolerance": 0.05}
                for x, y, d in self.bores
            ]
        if len(self.bores) == 2:
            a, b = self.bores
            options["expected_hole_spacing"] = {
                "distance": math.dist(a[:2], b[:2]),
                "tolerance": 0.05,
            }
        return options


DESIGNS = (
    Design("angle-cleat", (28, 21, 4), "Short leg, X span 27.4"),
    Design("dovetail", (30, 16, 8), "Thin rail, Z span 7.7"),
    Design("ramp", (25, 18, 10), "High lip, Z span 10.4"),
    Design("socket-pad", (24, 24, 5), "Overwide pad, Y span 24.8"),
    Design("hex-washer", (24, 20.78461, 3), "Small bore, Ø7.6", ((0, 0, 8),)),
    Design("sensor-tab", (26, 20, 2), "Bore displaced to Y 0.25", ((0, 0, 4),)),
    Design("oval-lug", (32, 20, 6), "Large bore, Ø6.2", ((-3, 0, 6),)),
    Design("keyed-shim", (22, 22, 2.5), "Missing through-bore", ((0, 0, 5),)),
    Design("tie-bar", (56, 28, 4), "Bore spacing 28.5", ((-14, 0, 4), (14, 0, 4))),
    Design("twin-boss", (40, 20, 7), "Right bore Ø5.6", ((-10, 0, 3), (10, 0, 6))),
)
VARIANTS = ("clean", "repair", "off_spec")


def _cell(
    outline,
    height,
    *,
    center=(0, 0),
    diameter=None,
    divisions=1,
    scale=1,
    rise=0,
    seam=False,
):
    """Extrude a counterclockwise polygon from a point in its kernel.

    Split ring walls and caps at the same angles. Two adjoining cells share
    only their x=0 cap edges. The shared interior wall is omitted.
    """
    ring = []
    for (x, y), (u, v) in zip(outline, outline[1:] + outline[:1]):
        for k in range(divisions):
            ring.append((x + (u - x) * k / divisions, y + (v - y) * k / divisions))

    def at(point, top=False):
        x, y = point
        return (x * scale, y * scale, height + rise * x) if top else (x, y, 0)

    def rim(point, top=False):
        x, y = point
        a, b = center
        factor = diameter / (2 * math.dist(center, point))
        return at((a + factor * (x - a), b + factor * (y - b)), top)

    faces = []

    def quad(a, b, c, d):
        faces.extend([(a, b, c), (a, c, d)])

    for p, q in zip(ring, ring[1:] + ring[:1]):
        a, b, c, d = at(p), at(q), at(q, True), at(p, True)
        if not (seam and a[0] == b[0] == 0):
            quad(a, b, c, d)
        if diameter is None:
            faces.extend([(d, c, at(center, True)), (b, a, at(center))])
        else:
            e, f, g, h = rim(p), rim(q), rim(q, True), rim(p, True)
            quad(d, c, g, h)
            quad(a, e, f, b)
            quad(e, h, g, f)
    return faces


def _ellipse(rx, ry, n):
    return [
        (rx * math.cos(math.tau * k / n), ry * math.sin(math.tau * k / n))
        for k in range(n)
    ]


def _shape(name, off):
    # The fault parameters are separate from the fixed drawing, so a changed
    # model cannot change the requirements used to judge it.
    if name == "angle-cleat":
        w = 27.4 if off else 28
        return _cell(
            [(0, 0), (w, 0), (w, 6), (6, 6), (6, 21), (0, 21)], 4, center=(3, 3)
        )
    if name == "dovetail":
        return _cell([(-15, -8), (15, -8), (10, 8), (-10, 8)], 7.7 if off else 8)
    if name == "ramp":
        return _cell(
            [(0, 0), (25, 0), (25, 18), (0, 18)],
            2,
            center=(12, 9),
            rise=(8.4 if off else 8) / 25,
        )
    if name == "socket-pad":
        y = 12.4 if off else 12
        return _cell(
            [
                (-9, -y),
                (9, -y),
                (12, -9),
                (12, 9),
                (9, y),
                (-9, y),
                (-12, 9),
                (-12, -9),
            ],
            5,
            scale=0.7,
        )
    if name == "hex-washer":
        return _cell(_ellipse(12, 12, 6), 3, diameter=7.6 if off else 8, divisions=4)
    if name == "sensor-tab":
        return _cell(
            [(-13, -8), (13, -8), (9, 8), (0, 12), (-9, 8)],
            2,
            center=(0, 0.25 if off else 0),
            diameter=4,
            divisions=6,
        )
    if name == "oval-lug":
        return _cell(
            _ellipse(16, 10, 24), 6, center=(-3, 0), diameter=6.2 if off else 6
        )
    if name == "keyed-shim":
        return _cell(
            [(-11, -11), (11, -11), (11, 5), (5, 11), (-11, 11)],
            2.5,
            diameter=None if off else 5,
            divisions=5,
        )
    if name == "tie-bar":
        left = [(-28, -10), (-24, -14), (0, -14), (0, 14), (-24, 14), (-28, 10)]
        right = [(-x, y) for x, y in reversed(left)]
        return _cell(
            left, 4, center=(-14, 0), diameter=4, divisions=6, seam=True
        ) + _cell(
            right,
            4,
            center=(14.5 if off else 14, 0),
            diameter=4,
            divisions=6,
            seam=True,
        )
    if name == "twin-boss":
        left = [
            (-20, -5),
            (-15, -10),
            (-5, -10),
            (0, -5),
            (0, 5),
            (-5, 10),
            (-15, 10),
            (-20, 5),
        ]
        right = [(-x, y) for x, y in reversed(left)]
        return _cell(
            left, 7, center=(-10, 0), diameter=3, divisions=3, seam=True
        ) + _cell(
            right, 7, center=(10, 0), diameter=5.6 if off else 6, divisions=3, seam=True
        )
    raise ValueError(name)


def defect(design):
    return ("Duplicate face", "Reversed patch", "Both defects")[
        DESIGNS.index(design) % 3
    ]


def triangles(design, variant):
    if variant not in VARIANTS:
        raise ValueError(variant)
    faces = _shape(design.name, variant == "off_spec")
    if variant == "repair":
        kind = defect(design)
        if kind != "Duplicate face":
            for i in range(2, len(faces), 7):
                faces[i] = faces[i][::-1]
        if kind != "Reversed patch":
            faces.append(faces[0])
    return faces


_RECORD = struct.Struct("<3f9fH")


def encode(faces):
    """Build binary STL with normals derived from the oriented corners."""
    raw = bytearray(struct.pack("<80sI", b"CAD-Verify-Bench", len(faces)))
    # Suppress platform-specific trig residues at axes, including negative zero.
    for face in faces:
        a, b, c = [tuple(round(t, 9) or 0.0 for t in point) for point in face]
        u, v = [x - y for x, y in zip(b, a)], [x - y for x, y in zip(c, a)]
        n = [u[i - 2] * v[i - 1] - u[i - 1] * v[i - 2] for i in range(3)]
        length = math.hypot(*n)
        raw.extend(_RECORD.pack(*(x / length for x in n), *a, *b, *c, 0))
    return bytes(raw)


def decode(raw):
    """Read triangles from binary STL without the exporter's loader."""
    count = struct.unpack_from("<I", raw, 80)[0]
    if not count or len(raw) != 84 + 50 * count:
        raise ValueError("Expected a complete nonempty binary STL")
    return [(f[3:6], f[6:9], f[9:12]) for f in _RECORD.iter_unpack(raw[84:])]


def paired(faces):
    counts = Counter(
        tuple(sorted((a, b)))
        for face in faces
        for a, b in zip(face, face[1:] + face[:1])
    )
    return bool(counts) and all(v == 2 for v in counts.values())


def signature(faces):
    """Triangle multiset modulo cyclic rotations, preserving orientation."""
    return Counter(min(f, (f[1], f[2], f[0]), (f[2], f[0], f[1])) for f in faces)
