"""Exercise PartCheckSTL.FCMacro using FreeCAD's Python runtime and a real CLI."""

import json
from pathlib import Path
import runpy
import sys

import FreeCAD as App
import Part

HERE = Path(__file__).resolve().parent


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


def replay(cli, output):
    """Build two plates with analytic cylindrical holes and verify the exported STLs."""
    macro = runpy.run_path(str(HERE / "PartCheckSTL.FCMacro"))
    drawing = HERE.parent / "cad" / "plate.json"
    contract = drawing.read_bytes()
    root = Path(output).resolve()
    root.mkdir(parents=True, exist_ok=False)
    doc = App.newDocument("FreeCADPlateCheck")
    try:
        group = doc.addObject("App::Part", "Fixture")
        part = doc.addObject("Part::Feature", "Plate")
        group.addObject(part)
        for name, pitch, status in [("offset", 40.08, "failed"), ("nominal", 40.0, "ready")]:
            shape = Part.makeBox(60, 40, 6, App.Vector(-30, -20, 0))
            for x in (-pitch / 2, pitch / 2):
                shape = shape.cut(Part.makeCylinder(2.5, 8, App.Vector(x, 0, -1)))
            check(len(shape.Solids) == 1, "Unexpected boolean result")
            part.Shape = shape.Solids[0]
            doc.recompute()
            source = root / (name + ".FCStd")
            doc.saveAs(str(source))
            before = source.read_bytes()
            objects = [obj.Name for obj in doc.Objects]
            original = part.Shape
            folder, report = macro["check_export"](part, cli, drawing, root)
            check([obj.Name for obj in doc.Objects] == objects, "The document tree changed")
            check(part.Shape.isEqual(original), "The selected shape changed")
            check(before == source.read_bytes(), "A saved FreeCAD file changed")
            check(contract == drawing.read_bytes(), "The drawing changed")
            check(report == json.loads((folder / "report.json").read_bytes()), "Report mismatch")
            check((folder / "part.stl").is_file(), "Missing STL export")
            holes = report["checks"]["holes"]
            check(report["status"] == status, "Unexpected verdict")
            check(report["failed_checks"] == (["holes"] if name == "offset" else []),
                  "Unexpected failing check")
            check(not report["unknown_checks"], "Unexpected incomplete check")
            check(len(holes["measurements"]) == 2, "Missing holes")
            check(all(h["status"] == "pass" for h in holes["measurements"]), "Individual hole failed")
            check(abs(holes["measured_spacing"] - pitch) < 0.0001, "Unexpected spacing")
            print(name, macro["describe"](folder, report))
        # Omitting the parent transform would incorrectly approve this export.
        group.Placement = App.Placement(App.Vector(3, 0, 0), App.Rotation())
        doc.recompute()
        folder, report = macro["check_export"](part, cli, drawing, root)
        check(report["status"] == "failed", "Ignored parent placement")
        measured = report["checks"]["holes"]["measurements"]
        check(abs(min(m["center"][0] for m in measured) + 17) < 0.0001, "Wrong coordinates")
        print("translated", macro["describe"](folder, report))
        try:
            macro["check_export"](group, cli, drawing, root)
        except ValueError:
            pass
        else:
            raise RuntimeError("Unexpected container export")
        print("FreeCAD", ".".join(App.Version()[:3]), "passed")
    finally:
        App.closeDocument(doc.Name)


if __name__ == "__main__":
    replay(sys.argv[1], sys.argv[2])
