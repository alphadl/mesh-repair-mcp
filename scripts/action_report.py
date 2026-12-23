"""Present the pinned CLI verdict without changing the mesh or re-running checks."""

from html import escape
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


CODES = {"ready": 0, "failed": 1, "error": 2, "needs_review": 3}
HEADERS = ("Check", "Requirement", "Measured", "Δ from target", "Result")
NA = "—"


def number(value):
    if isinstance(value, list):
        return "(" + ", ".join(map(number, value)) + ")"
    return f"{value:.7g}" if value is not None else NA


def delta(actual, target):
    if actual is None:
        return NA
    diff = actual - target
    return f"{diff:+.4g}" if diff else "0"


def hole_rows(check, drawing):
    count = check.get("actual_count")
    expected = check["expected_count"]
    if count is None:
        yield "Through-holes", str(expected), NA, NA, check["status"]
        return
    yield (
        "Hole count",
        str(expected),
        str(count),
        delta(count, expected),
        "pass" if count == expected else "fail",
    )
    if check["status"] == "unknown" and not check.get("measurements"):
        yield "Hole measurements", "Measurable bores", "Unavailable", NA, "unknown"
        return
    if "spacing_status" in check:
        target = drawing["expected_hole_spacing"]["distance"]
        measured = check["measured_spacing"]
        tolerance = check["spacing_tolerance"]
        yield (
            "Hole spacing",
            f"{number(target)} ± {number(tolerance)}",
            number(measured),
            delta(measured, target),
            check["spacing_status"],
        )
    for hole in check.get("measurements", []):
        index = hole["expected_index"]
        target = drawing["expected_holes"][index]
        tolerance = hole["tolerance"]
        for key, label in (("center", "XY center"), ("diameter", "fitted Ø")):
            error = hole[key + "_error"]
            difference = (
                number(error) if key == "center" else delta(hole[key], target[key])
            )
            yield (
                f"Hole {index + 1} · {label}",
                f"{number(target[key])} ± {number(tolerance)}",
                number(hole[key]),
                difference,
                "pass" if error <= tolerance else "fail",
            )
        if "clearance_status" in hole:
            gap = hole["radial_clearance"]
            minimum = target["min_radial_clearance"]
            yield (
                f"Hole {index + 1} · Ø{number(target['pin_diameter'])} pin gap",
                f"≥ {number(minimum)}",
                number(gap) if gap is not None else "Axis outside bore",
                delta(gap, minimum),
                hole["clearance_status"],
            )


def rows(result, drawing):
    """Allow only fixed labels and validated measurements into the job summary."""
    for name, check in result.get("checks", {}).items():
        status = check["status"]
        if name == "holes":
            yield from hole_rows(check, drawing)
        elif name == "dimensions":
            tol = check["absolute_tolerance"]
            for axis, target, actual in zip("XYZ", check["expected"], check["actual"]):
                yield (
                    f"Size {axis}",
                    f"{number(target)} ± {number(tol)}",
                    number(actual),
                    delta(actual, target),
                    "pass" if abs(actual - target) <= tol else "fail",
                )
        elif name == "closed":
            edges = check["boundary_edges"]
            yield "Boundary edges", "0", str(edges), delta(edges, 0), status
        elif name == "topology":
            yield (
                "Topology",
                "Valid surface",
                "Clear" if status == "pass" else "Defects",
                NA,
                status,
            )
        elif name == "self_intersections":
            reading = {
                "pass": "None found",
                "fail": "Detected",
                "unknown": "Partial search",
            }
            yield "Self-intersections", "None", reading[status], NA, status
        elif name == "minimum_thickness":
            value = check["minimum_normal_ray_candidate"]
            threshold = check["threshold"]
            yield (
                "Thickness sample",
                "≥ " + number(threshold),
                number(value),
                delta(value, threshold),
                status,
            )
        elif name == "bounds":
            target = check["requested"]
            yield (
                "Bounds",
                number(target["min"]) + " … " + number(target["max"]),
                number(check["actual_min"]) + " … " + number(check["actual_max"]),
                NA,
                status,
            )
        elif name == "reference_constraints":
            yield "Reference", "Reference mesh", "Unavailable", NA, status
        else:
            target, actual = check.get("expected"), check.get("actual")
            yield (
                name.replace("_", " ").capitalize(),
                number(target),
                number(actual),
                delta(actual, target),
                status,
            )


def guidance(result):
    checks = result.get("checks", {})
    holes = checks.get("holes", {})
    if result["status"] == "error":
        return "Check the STL path, file format and drawing JSON. See report.json for the error."
    if result["status"] == "ready":
        if result["scope"] == "geometry_only":
            return "Basic geometry passed. Supply a drawing contract to check dimensions and fit."
        return (
            "Declared checks passed. Review any unmeasured manufacturing requirements."
        )
    if result["status"] == "needs_review":
        if holes.get("status") == "unknown":
            return "Check hole geometry manually. Automatic checks cover straight Z bores in flat plates."
        return (
            "Hold delivery. Review incomplete checks and review_reasons in report.json."
        )
    if holes.get("spacing_status") == "fail":
        return "Check the hole pitch and both center positions in CAD. Re-export and recheck the STL."
    if any(h.get("clearance_status") == "fail" for h in holes.get("measurements", [])):
        return "Check pin alignment, bore size and export tessellation. Re-export and verify the radial gap."
    if set(result["failed_checks"]) & {"holes", "dimensions", "bounds"}:
        return "Check model units and drawing dimensions in CAD. Correct the source and re-export."
    return "Inspect the failed geometry. Preserve the source and recheck any repaired copy."


def inspect(stl, contract):
    args = [sys.executable, "-I", "-m", "mesh_repair", "check", "--json"]
    if not stl:
        return {"status": "error", "error": "The stl input is required."}, {}
    # The checker and the report must use the very same drawing. Never put its
    # source file in the artifact. Let the CLI validate it, including duplicate keys.
    with tempfile.TemporaryDirectory() as tmp:
        raw = b"{}"
        if contract:
            try:
                raw = Path(contract).expanduser().read_bytes()
            except OSError:
                return {
                    "status": "error",
                    "error": "Cannot read the contract file.",
                }, {}
            snapshot = Path(tmp, "drawing.json")
            snapshot.write_bytes(raw)
            args.append(f"--contract={snapshot}")
        run = subprocess.run([*args, "--", stl], capture_output=True)
    try:
        result = json.loads(run.stdout)
        if (
            isinstance(result, dict)
            and CODES.get(result.get("status")) == run.returncode
        ):
            return result, {} if result["status"] == "error" else json.loads(raw)
    except (ValueError, TypeError, RecursionError):
        pass
    return {
        "status": "error",
        "error": "The checker did not return a valid verdict.",
    }, {}


def html_report(title, note, table, preview_note, has_preview):
    header = "".join(f"<th>{escape(h)}</th>" for h in HEADERS)
    body = "".join(
        f'<tr class="{escape(row[-1])}">'
        + "".join(f"<td>{escape(cell)}</td>" for cell in row)
        + "</tr>"
        for row in table
    )
    preview = '<a href="preview.html">Explore in 3D</a>' if has_preview else ""
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{escape(title)}</title><style>
body{{margin:5vh auto;padding:0 4vw;max-width:960px;color:#162840;font:16px/1.5 system-ui}}
a{{color:#075985;font-weight:600;margin-right:1.3em}}section{{overflow:auto}}
table{{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}}
th,td{{padding:.6em .8em;text-align:left;border-bottom:1px solid #dde6eb;white-space:nowrap}}
th{{background:#17344b;color:#fff}}td:last-child{{text-transform:uppercase;font-weight:600}}
.fail{{background:#fff0ed;color:#9c2118}}.unknown{{background:#fff8d9;color:#735600}}
.pass td:last-child{{color:#00664f}}small{{color:#40586a}}h1{{overflow-wrap:anywhere}}</style>
<h1>{escape(title)}</h1><p>{escape(note)}</p>
<p>{preview}<a href="report.json">Full JSON report</a></p>
<section><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></section>
<p><small>{escape(LEGEND)} {escape(preview_note)}</small></p></html>
"""


LEGEND = (
    "Lengths use model units. XY deviations are distances. Values are rounded for display. "
    "Unknown checks require review."
)


def main():
    stl = os.environ["STL_PATH"]
    preview = os.environ["PREVIEW"].lower()
    if preview not in ("true", "false") or os.environ["UPLOAD"].lower() not in (
        "true",
        "false",
    ):
        raise SystemExit("preview and upload must be true or false")
    out = Path(
        tempfile.mkdtemp(prefix="mesh-report-", dir=os.environ["RUNNER_TEMP"])
    ).resolve()
    result, drawing = inspect(stl, os.environ["CONTRACT_PATH"])
    verdict = result["status"]
    path = out / "report.json"
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    # Keep JSON on stdout, but never let a field become a runner command.
    print(
        json.dumps(result).replace("::", r"\u003a\u003a").replace("##", r"\u0023\u0023")
    )
    has_preview = False
    preview_note = ""
    if preview == "true" and verdict != "error":
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        from action_preview import write_preview

        has_preview = write_preview(
            Path(stl).expanduser(), result, out / "preview.html"
        )
        preview_note = (
            "3D preview includes the model geometry."
            if has_preview
            else "Preview unavailable. The geometry verdict is unchanged."
        )
    title = (
        "STL check · "
        + verdict
        + " · "
        + re.sub(r"[^a-zA-Z0-9. -]", "-", Path(stl).name)[:96]
    )
    note = guidance(result)
    table = list(rows(result, drawing))
    (out / "report.html").write_text(
        html_report(title, note, table, preview_note, has_preview), encoding="utf-8"
    )
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        print(f"## {title}\n\n**{note}**\n", file=summary)
        if table:
            print("| " + " | ".join(HEADERS) + " |", file=summary)
            print("| --- | --- | --- | --- | --- |", file=summary)
            for row in table:
                print("| " + " | ".join(row) + " |", file=summary)
            print(f"\n{LEGEND} {preview_note}", file=summary)
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as outputs:
        print(f"verdict={verdict}\nexit-code={CODES[verdict]}", file=outputs)
        print(
            f"report-dir={out}\nreport-path={path}\nartifact-name={out.name}",
            file=outputs,
        )


if __name__ == "__main__":
    main()
