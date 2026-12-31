"""Check the fixed-connectivity obstruction for 096. See 096.md for the proof."""

import argparse
from collections import Counter
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import struct


SHA256 = "099a864f922b9ade2e2d06f98349eb1124775a084e8253e60fcd4159b45934b8"
# One render vertex per distinct position. Other copies must follow that position.
VERTICES = (3593, 3653, 3611, 25316, 3597, 3652, 25998, 3599, 7554, 25319, 13588)
B = 1000**2  # maximum squared movement = squared bounding-box diagonal / B


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sub(u, v):
    return tuple(a - b for a, b in zip(u, v))


def dot(u, v):
    return sum(a * b for a, b in zip(u, v))


def sq(v):
    return dot(v, v)


def cross(u, v):
    a, b, c = u
    x, y, z = v
    return b*z - c*y, c*x - a*z, a*y - b*x


def read_patch(path):
    """Read only the SHA-pinned GLB's tightly packed, untransformed triangle mesh."""
    data = path.read_bytes()
    require(sha256(data).hexdigest() == SHA256, "expected the original 096.glb")
    length, = struct.unpack_from("<I", data, 12)
    header = json.loads(data[20:20 + length])
    binary = memoryview(data)[28 + length:]
    mesh, = header["meshes"]
    primitive, = mesh["primitives"]
    require(primitive["mode"] == 4 and not any(
        {"matrix", "rotation", "translation", "scale"} & node.keys() for node in header["nodes"]
    ), "expected untransformed triangles")

    def read(index, component, kind, fmt):
        acc = header["accessors"][index]
        view = header["bufferViews"][acc["bufferView"]]
        require((acc["componentType"], acc["type"]) == (component, kind)
                and "byteStride" not in view and "sparse" not in acc, "unexpected accessor")
        start = view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        end = start + acc["count"] * struct.calcsize(fmt)
        return list(struct.iter_unpack(fmt, binary[start:end]))

    positions = read(primitive["attributes"]["POSITION"], 5126, "VEC3", "<fff")
    indices = read(primitive["indices"], 5125, "SCALAR", "<I")
    require(len(indices) % 3 == 0, "incomplete triangle")
    labels = {positions[i]: k for k, i in enumerate(VERTICES)}
    require(len(labels) == len(VERTICES), "duplicate position")
    local = [labels.get(positions[i]) for i, in indices]
    faces, edges = set(), set()
    for k in range(0, len(local), 3):
        face = tuple(local[k:k + 3])
        if None not in face:
            faces.add(face)
        for edge in combinations(face, 2):
            if None not in edge:
                edges.add(tuple(sorted(edge)))

    # Float32 -> exact dyadic rationals -> common integer scale before any arithmetic.
    bounds = [tuple(map(op, zip(*positions))) for op in (min, max)]
    points = [positions[i] for i in VERTICES] + bounds
    scale = max(x.as_integer_ratio()[1] for p in points for x in p)

    def scaled(x):
        n, d = x.as_integer_ratio()
        return n * (scale // d)

    integers = [tuple(map(scaled, p)) for p in points]
    return integers[:-2], sq(sub(*integers[-2:])), faces, edges


def build_clauses(patch, rules):
    points, d2, faces, edges = patch
    ids = {q: k for k, q in enumerate(combinations(range(len(points)), 4), 1)}

    def sign(q):
        # Positive literal iff the ordered tetrahedron has positive orientation.
        inversions = sum(a > b for a, b in combinations(q, 2))
        return ids[tuple(sorted(q))] * (-1)**inversions

    def normal(face):
        require(face in faces, f"missing oriented triangle {face}")
        a, b, c = (points[i] for i in face)
        n = cross(sub(b, a), sub(c, a))
        require(sq(n) > 0, "degenerate source triangle")
        return n

    def locked(q, width):
        a, b, c, d = (points[i] for i in q)
        x, y, z = sub(b, a), sub(c, a), sub(d, a)
        volume = dot(x, cross(y, z))
        require(volume != 0, "coplanar source tetrahedron")
        if width:
            # Gradients of the barycentric coordinates times the oriented volume.
            g = [cross(y, z), cross(z, x), cross(x, y)]
            g.append(tuple(-sum(row) for row in zip(*g)))
            for signs in product((-1, 1), repeat=4):
                v = tuple(dot(row, signs) for row in zip(*g))
                require(d2 * sq(v) < B * volume**2, f"width test failed {q}")
        return [sign(q) if volume > 0 else -sign(q)]

    for kind, *indices in rules:
        q = tuple(indices)
        require(all(type(i) is int and 0 <= i < len(points) for i in q), "invalid vertex")
        if kind == "width":
            yield locked(q, width=True)
        elif kind == "hinge":
            f, g = q[:3], q[3:]
            u, v = normal(f), normal(g)
            i, j = set(f) & set(g)
            require(B * sq(sub(points[i], points[j])) > 4 * d2
                    and 4 * dot(u, v)**2 < sq(u) * sq(v), f"hinge test failed {q}")
            yield locked(tuple(sorted(set(q))), width=False)
        elif kind == "side":
            f = q[:3]
            i, j = q[3:]
            n, d = normal(f), sub(points[i], points[j])
            a, u = sq(n), dot(n, d)
            r = a * sq(d) - u*u
            h = B * (3*u*u - r) - 16*d2*a
            require(u > 0 and h > 0 and h*h > 64*B*d2*a*r, f"side test failed {q}")
            yield [s * sign(f + (k,)) for s, k in ((1, i), (-1, j)) if k not in f]
        elif kind == "edge":
            require(len(set(q)) == len(q) == 5 and q[:3] in faces
                    and tuple(sorted(q[3:])) in edges, f"invalid edge/triangle {q}")
            # Forbid the two choices of sign for the edge/triangle Radon partition.
            c = [(-1)**i * sign(q[:i] + q[i+1:]) * (1 if i < 3 else -1)
                 for i in range(5)]
            yield c
            yield [-lit for lit in c]
        elif kind == "grass":
            require(len(set(q)) == len(q) == 6, "invalid Grassmann-Pluecker rule")
            i, j, k, l = q[2:]
            pairs = ((i, j), (k, l), (i, k), (j, l), (i, l), (j, k))
            ts = [sign(q[:2] + pair) for pair in pairs]
            for s, x, y, z in product((-1, 1), repeat=4):
                # These assignments would give all three terms the same sign.
                pattern = (x, s*x, y, -s*y, z, s*z)
                yield [-t * v for t, v in zip(ts, pattern)]
        else:
            raise ValueError(f"unknown rule {kind}")


def satisfiable(clauses):
    """Complete Boolean search with unit propagation. The branching order is heuristic."""
    while clauses:
        if any(not c for c in clauses):
            return False
        units = {next(iter(c)) for c in clauses if len(c) == 1}
        if not units:
            break
        false = {-x for x in units}
        if units & false:
            return False
        clauses = [c - false for c in clauses if not c & units]
    if not clauses:
        return True
    score = Counter()
    for c in clauses:
        for lit in c:
            score[abs(lit)] += 2**(6 - len(c))
    var = max(score, key=score.get)
    return any(satisfiable(clauses + [{lit}]) for lit in (var, -var))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path, help="unmodified corpus 096.glb")
    args = parser.parse_args()
    rules = json.loads(Path(__file__).with_name("096-rules.json").read_text(encoding="utf-8"))
    clauses = [frozenset(c) for c in build_clauses(read_patch(args.original), rules)]
    variables = {abs(t) for c in clauses for t in c}
    print(f"{len(VERTICES)} positions, {len(rules)} rules, {len(variables)} signs, "
          f"{len(clauses)} clauses")
    require(not satisfiable(clauses), "no contradiction found")
    print("UNSAT: fixed welded connectivity, displacement <= 0.1% of diagonal, "
          "oriented normal change <= 30 degrees, disjoint edges and faces stay disjoint.")


if __name__ == "__main__":
    main()
