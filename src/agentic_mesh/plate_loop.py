"""Bounded CAD parameter correction for a two-bore plate, with no user code."""

from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import subprocess

from mesh_repair_advanced.auto_repair import auto_repair, _local_path
from mesh_repair_advanced.plans import validate_plan
from .plate_demo import plate_faces, write_stl


def _write(path, obj):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(obj, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")


def _finite(v):
    return type(v) in (float, int) and math.isfinite(v)


def _validate(size, parameters):
    if not isinstance(parameters, dict) or set(parameters) != {"centers", "diameters"}:
        raise ValueError("Initial parameters need two XY centers and two diameters.")
    centers = parameters["centers"]
    diameters = parameters["diameters"]
    if not all(isinstance(arr, list) and len(arr) == 2 for arr in (centers, diameters)):
        raise ValueError("Two centers and two diameters are required.")
    for center, diameter in zip(centers, diameters):
        if not (
            isinstance(center, list)
            and len(center) == 2
            and all(map(_finite, center))
            and _finite(diameter)
            and diameter > 0
        ):
            raise ValueError("Use finite XY pairs and positive diameters.")
        if any(abs(x) + diameter / 2 >= w / 2 for x, w in zip(center, size[:2])):
            raise ValueError("Every bore must be strictly inside the centered plate.")
    if centers[1][0] - centers[0][0] <= sum(diameters) / 2:
        raise ValueError(
            "The plate loop requires separate left and right bore spans in X."
        )


def _export(engine, folder, size, parameters):
    """Render only this built-in recipe. External engines are explicit CLI choices."""
    width, depth, height = size
    bores = [
        (x, y, d / 2)
        for (x, y), d in zip(parameters["centers"], parameters["diameters"])
    ]
    code = [
        "// Centered in XY. Dimensions in mm.",
        "difference() {",
        f"  translate([{-width / 2}, {-depth / 2}, 0]) cube([{width}, {depth}, {height}]);",
        *(
            f"  translate([{x}, {y}, -1]) cylinder(h={height + 2}, r={r}, $fn=64);"
            for x, y, r in bores
        ),
        "}",
    ]
    path = folder / "plate.stl"
    source = folder / "plate.scad"
    with source.open("x", encoding="utf-8") as stream:
        stream.write("\n".join(code) + "\n")
    if engine == "builtin":
        (x0, _, r0), (x1, _, r1) = bores
        split = (x0 + r0 + x1 - r1) / 2
        write_stl(path, plate_faces(size, bores, split=split))
    elif engine == "openscad":
        try:
            subprocess.run(
                ["openscad", "--export-format", "binstl", "-o", str(path), str(source)],
                check=True,
                timeout=90,
                stdout=subprocess.DEVNULL,
            )
        except subprocess.SubprocessError as exc:
            raise RuntimeError(f"OpenSCAD failed: {exc}") from exc
    elif engine == "build123d":
        from build123d import Box, Cylinder, Pos, Rot, export_stl

        model = Pos(0, 0, height / 2) * Box(*size)
        for x, y, r in bores:
            model -= Pos(x, y, height / 2) * Rot(0, 0, 17) * Cylinder(r, height + 2)
        if not export_stl(model, str(path)):
            raise RuntimeError("build123d export failed")
    elif engine == "cadquery":
        import cadquery as cq

        model = cq.Workplane("XY").box(*size, centered=(True, True, False))
        for x, y, r in bores:
            bore = cq.Workplane("XY", origin=(x, y, -1)).circle(r).extrude(height + 2)
            model = model.cut(bore)
        cq.exporters.export(model, str(path), angularTolerance=0.2)
    else:
        raise ValueError("Unknown CAD engine")
    return path


def run_plate_loop(
    plan, out, *, engine="builtin", language="en", right_x=None, initial=None
):
    """Freeze the request, inspect the actual STL and try at most one CAD correction."""
    plan = validate_plan(plan)
    contract = plan["acceptance"]
    size = contract.get("expected_dimensions")
    targets = contract.get("expected_holes", [])
    if not size or len(targets) != 2:
        raise ValueError("Provide the XYZ dimensions and two round through-bores.")
    indices = sorted(range(2), key=lambda i: targets[i]["center"][0])
    canonical = {
        "centers": [targets[i]["center"] for i in indices],
        "diameters": [targets[i]["diameter"] for i in indices],
    }
    _validate(size, canonical)
    current = deepcopy(canonical if initial is None else initial)
    if right_x is not None:
        if initial is not None:
            raise ValueError("Specify right_x or initial, not both.")
        current["centers"][1][0] = right_x
    _validate(size, current)
    folder = _local_path(out)
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    _write(folder / "drawing.plan.json", plan)
    trace = {"plan_id": plan["id"], "engine": engine, "rounds": [], "output_path": None}
    for number in (1, 2):
        revision = folder / f"v{number}"
        revision.mkdir()
        _write(revision / "parameters.json", current)
        path = _export(engine, revision, size, current)
        original = sha256(path.read_bytes()).hexdigest()
        report = auto_repair(
            path,
            mode="inspect",
            language=language,
            plan=plan,
            expected_plan_id=trace["plan_id"],
        )
        if sha256(path.read_bytes()).hexdigest() != original:
            raise RuntimeError(
                "The export changed during inspection. Rerun in a fresh directory."
            )
        status = trace["status"] = report["status"]
        measured = report["before"]["checks"].get("holes", {})
        trace["rounds"].append(
            {
                "revision": number,
                "parameters": deepcopy(current),
                "status": status,
                "stl_sha256": original,
                "plan_id": report["plan_id"],
                "report": Path(report["report_path"]).relative_to(folder).as_posix(),
                "spacing_mm": measured.get("measured_spacing"),
                "failed_checks": report["before"]["failed_checks"],
                "changes_requested": report["cad_corrections"],
            }
        )
        if status == "ready":
            trace["output_path"] = str(path)
            break
        if status != "failed" or not report["cad_corrections"] or number == 2:
            break
        updated = deepcopy(current)
        for edit in report["cad_corrections"]:
            key = {"center": "centers", "diameter": "diameters"}[edit["parameter"]]
            i = indices.index(edit["hole_index"])
            updated[key][i] = deepcopy(canonical[key][i])
        if updated == current:
            break
        _validate(size, updated)
        current = updated
    _write(folder / "trace.json", trace)
    return trace
