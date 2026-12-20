"""Check four versions of a 60 x 40 x 6 mm mounting plate against one drawing.

    mesh-repair cad-demo --out plate-demo

The design follows the two-hole example at github.com/pzfreo/build123d-mcp.
The meshes here are synthetic. Each bore is a 32-sided polygon whose vertices
lie on the specified circle. All dimensions are in mm. The drawing calls for
two 5 mm through-bores 40 mm apart. Only the right bore varies across cases.

Exit 0 means all four verdicts matched expectations, including rejection of
the three defective parts. Use --generate-only to inspect the inputs first.
"""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

import numpy as np

from mesh_repair_advanced.workspace import WorkspaceManager


CONTRACT = {
    "require_closed": True,
    "expected_components": 1,
    "expected_dimensions": [60, 40, 6],
    "dimension_tolerance": 0.001,
    "expected_genus": 2,
    "expected_holes": [
        {"center": [-20, 0], "diameter": 5, "tolerance": 0.05},
        {"center": [20, 0], "diameter": 5, "tolerance": 0.05},
    ],
    "expected_hole_spacing": {"distance": 40, "tolerance": 0.05},
}
CASES = [
    ("nominal", {}, "ready"),
    ("missing", {"missing": True}, "failed"),
    ("offset", {"dx": 0.5}, "failed"),
    ("undersized", {"radius": 2.0}, "failed"),
]


def plate(dx=0.0, radius=2.5, missing=False):
    """Triangulate the two halves with shared vertices along x = 0."""
    bores = [(-20, 0, 2.5), (20 + dx, 0, 0 if missing else radius)]
    return plate_faces([60, 40, 6], bores, split=0)


def plate_faces(dimensions, bores, *, split):
    """Fan each bore to its own rectangular cell, sharing the dividing edge."""
    width, depth, height = dimensions
    triangles = []

    def quad(a, b, c, d):
        triangles.extend([[a, b, c], [a, c, d]])

    for left in (True, False):
        x0, x1 = (-width / 2, split) if left else (split, width / 2)
        cx, cy, r = bores[0 if left else 1]
        y = depth / 2
        corners = [(x0, -y), (x1, -y), (x1, y), (x0, y)]
        outer = []
        for a, b in zip(corners, corners[1:] + corners[:1]):
            outer.extend(
                (a[0] + (b[0] - a[0]) * i / 8, a[1] + (b[1] - a[1]) * i / 8)
                for i in range(8)
            )

        def point(i, z, bore=False):
            x, y = outer[i % len(outer)]
            if bore:
                angle = math.atan2(y - cy, x - cx)
                x, y = cx + r * math.cos(angle), cy + r * math.sin(angle)
            return x, y, z

        for i in range(len(outer)):
            a, b = point(i, 0), point(i + 1, 0)
            c, d = point(i + 1, height), point(i, height)
            if a[0] != split or b[0] != split:
                quad(a, b, c, d)  # Omit the interior wall.
            if r == 0:  # Missing bore fixture keeps the nominal fan center.
                triangles.extend([[d, c, (cx, cy, height)], [b, a, (cx, cy, 0)]])
                continue
            e, f = point(i, 0, True), point(i + 1, 0, True)
            g, h = point(i + 1, height, True), point(i, height, True)
            quad(d, c, g, h)  # Top
            quad(a, e, f, b)  # Bottom
            quad(e, h, g, f)  # Bore wall
    return np.asarray(triangles)


def write_stl(path, triangles):
    """Write binary STL independently of the verifier's export checks."""
    with path.open("xb") as stream:
        stream.write(struct.pack("<80sI", b"Mounting plate", len(triangles)))
        for triangle in triangles:
            a, b, c = triangle
            normal = np.cross(b - a, c - a)
            normal /= np.linalg.norm(normal)
            stream.write(struct.pack("<12fH", *normal, *triangle.flat, 0))


def describe(check):
    """Show the measured defect even when topology and global extents pass."""
    if "measurements" not in check:
        return check["details"]
    sizes = ", ".join(f"{item['diameter']:.2f}" for item in check["measurements"])
    return f"Diameters {sizes} mm, spacing {check['measured_spacing']:.2f} mm"


def score(folder, contract):
    results = []
    with TemporaryDirectory() as scratch:
        manager = WorkspaceManager(Path(scratch))
        for name, _, expected in CASES:
            path = folder / f"{name}.stl"
            opened = manager.open(
                str(path), backend="numpy", profile="solid", acceptance=contract
            )
            report = manager.finalize(opened["session_id"], expected_version=0)
            status = report["delivery"]["status"]
            checks = report["verification"]["checks"]
            print(f"{path.name:18} {status:14} {describe(checks['holes'])}")
            results.append(
                {
                    "file": path.name,
                    "expected": expected,
                    "status": status,
                    "checks": checks,
                    "review_reasons": report["delivery"]["review_reasons"],
                }
            )
    return {
        "contract": contract,
        "counts": dict(Counter(case["status"] for case in results)),
        "matched": sum(case["status"] == case["expected"] for case in results),
        "cases": results,
    }


def _write_json(path, data):
    with path.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(data, output, indent=2, allow_nan=False)
        output.write("\n")


def run(folder, generate_only=False):
    folder.mkdir(parents=True)
    _write_json(folder / "plate.json", CONTRACT)
    for name, options, _ in CASES:
        write_stl(folder / f"{name}.stl", plate(**options))
    if generate_only:
        print(f"Wrote four STL files and plate.json to {folder}")
        return 0
    report = score(folder, CONTRACT)
    _write_json(folder / "report.json", report)
    print(
        f"{report['matched']}/{len(CASES)} verdicts matched. See {folder / 'report.json'}"
    )
    return int(report["matched"] != len(CASES))


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="mesh-repair cad-demo" if argv is not None else None,
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    parser.add_argument(
        "--generate-only",
        action="store_true",
        help="Write just the STL files and plate.json",
    )
    args = parser.parse_args(argv)
    folder = args.out.expanduser().absolute()
    try:
        return run(folder, args.generate_only)
    except FileExistsError:
        print(
            f"Choose a new output directory. {folder} already exists.", file=sys.stderr
        )
    except (OSError, ValueError) as exc:
        print(f"Cannot run the plate example. {exc}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
