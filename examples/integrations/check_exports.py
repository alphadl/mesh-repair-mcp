"""Check the CLI handoff with fixtures, or use --native for real CAD exports."""

import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


HERE = Path(__file__).resolve().parent
CONTRACT = HERE.parent / "cad" / "plate.json"


def export_build123d(path, right_x):
    from build123d import Box, Cylinder, Pos, Rot, export_stl

    plate = Pos(0, 0, 3) * Box(60, 40, 6)
    for x in (-20, right_x):
        # Rotate the cylinder seam off the Y = 0 axis before STL rounding.
        plate -= Pos(x, 0, 3) * Rot(0, 0, 17) * Cylinder(2.5, 8)
    if not export_stl(plate, str(path)):
        raise RuntimeError(f"build123d could not write {path}")


def export_openscad(path, right_x):
    subprocess.run(
        [
            "openscad",
            "--export-format",
            "binstl",
            "-D",
            f"right_x={right_x}",
            "-o",
            str(path),
            str(HERE / "plate.scad"),
        ],
        check=True,
    )


def check(path, right_x):
    """Require the expected feature verdict and preserve the exported bytes."""
    before = path.read_bytes()
    result = subprocess.run(
        ["mesh-repair", "check", str(path), "--contract", str(CONTRACT), "--json"],
        capture_output=True,
        text=True,
    )
    expected = (0, "ready", "pass") if right_x == 20 else (1, "failed", "fail")
    if result.returncode != expected[0]:
        raise AssertionError(
            f"{path.name} {result.returncode}\n{result.stdout}\n{result.stderr}"
        )
    reply = json.loads(result.stdout)
    holes = reply["checks"]["holes"]
    if (reply["status"], holes["status"]) != expected[1:]:
        raise AssertionError(reply)
    if not math.isclose(holes["measured_spacing"], right_x + 20, abs_tol=0.001):
        raise AssertionError(holes)
    if before != path.read_bytes():
        raise AssertionError(f"Check modified {path.name}")
    print(f"{path.name}  {reply['status']}  {holes['measured_spacing']:.3f} mm")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--native", action="store_true", help="Requires build123d and openscad on PATH"
    )
    args = parser.parse_args()
    with TemporaryDirectory(prefix="plate check ") as temp:
        root = Path(temp)
        if not args.native:
            subprocess.run(
                [
                    sys.executable,
                    str(HERE.parent / "cad_plate.py"),
                    "--generate-only",
                    "--out",
                    str(root / "fixtures"),
                ],
                check=True,
            )
        for name, right_x in (("nominal", 20), ("offset", 20.5)):
            if args.native:
                for engine, export in (
                    ("build123d", export_build123d),
                    ("openscad", export_openscad),
                ):
                    path = root / f"{engine}-{name}.stl"
                    export(path, right_x)
                    check(path, right_x)
            else:
                check(root / "fixtures" / f"{name}.stl", right_x)


if __name__ == "__main__":
    main()
