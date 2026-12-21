"""Check radial pin clearance on two STL exports of the same build123d design."""

import argparse
import json
from pathlib import Path

from build123d import Box, BuildPart, GridLocations, Hole, export_stl
from mesh_repair_advanced.cad import mesh_check


DRAWING = Path(__file__).resolve().parents[1] / "cad" / "plate.json"


def make_plate():
    """Build a fresh copy so neither export can reuse the other's triangulation."""
    with BuildPart() as plate:
        Box(60, 40, 6)
        with GridLocations(40, 1, 2, 1):
            Hole(radius=2.5)
    return plate.part


def export_checked(part, folder, drawing, **settings):
    """Export a build123d part into a new folder and check the actual STL."""
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=False)
    stl = folder / "part.stl"
    if not export_stl(part, str(stl), **settings) or not stl.is_file():
        raise RuntimeError(f"build123d could not write {stl}")
    before = stl.read_bytes()
    result = mesh_check(str(stl), acceptance=drawing)
    if stl.read_bytes() != before:
        raise RuntimeError(f"Check changed {stl}")
    (folder / "report.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def run(out):
    """Assert that the two exports differ in clearance despite common dimensions."""
    out.mkdir(parents=True, exist_ok=False)
    drawing = json.loads(DRAWING.read_bytes())
    for hole in drawing["expected_holes"]:
        hole.update(pin_diameter=4.9, min_radial_clearance=0.03)
    contract = out / "pin.json"
    contract.write_text(json.dumps(drawing, indent=2) + "\n", encoding="utf-8")
    for name, settings, expected in [
        ("coarse", {"tolerance": 0.1, "angular_tolerance": 0.7}, "failed"),
        ("fine", {"tolerance": 0.001, "angular_tolerance": 0.1}, "ready"),
    ]:
        result = export_checked(make_plate(), out / name, drawing, **settings)
        holes = result["checks"]["holes"]
        fits = holes.get("measurements", [])
        coarse = name == "coarse"
        if not (
            result["status"] == expected
            and result["failed_checks"] == (["holes"] if coarse else [])
            and not result["unknown_checks"]
            and holes.get("spacing_status") == "pass"
            and len(fits) == 2
            and all(
                m["center_error"] <= m["tolerance"]
                and m["diameter_error"] <= m["tolerance"]
                and m["pin_center_inside"]
                and m["clearance_status"] == ("fail" if coarse else "pass")
                and (m["radial_clearance"] < 0.03) == coarse
                for m in fits
            )
        ):
            raise RuntimeError(f"Unexpected result. Inspect {out / name / 'report.json'}")
        gap = min(m["radial_clearance"] for m in fits)
        print(f"{name}: {gap:.4f} mm minimum radial clearance, {result['status']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="New directory for both exports")
    run(parser.parse_args().out)
