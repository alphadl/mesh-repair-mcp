"""Check an STL or export a trusted SolidCraft design copy and inspect the result."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import webbrowser
import zipfile
from html import escape
from pathlib import Path

CODES = {"ready": 0, "failed": 1, "error": 2, "needs_review": 3}


def export_design(cli, design, stl):
    if not cli or not cli.is_absolute() or cli.name.lower() not in ("solidcraft-cli", "solidcraft-cli.exe"):
        raise ValueError("Provide --solidcraft with the absolute path to solidcraft-cli.")
    # Accept saved .sc archives only. Never pass a positional command script to run.
    with zipfile.ZipFile(design) as archive:
        if "document.json" not in archive.namelist():
            raise ValueError("Expected a SolidCraft design archive.")
    result = subprocess.run(
        [str(cli), "run", "--in", str(design), "--out", str(stl), "--flat-faces", "compact"],
        cwd=stl.parent, stdin=subprocess.DEVNULL, capture_output=True,
    )
    log = result.stderr.decode("utf-8", "replace").strip()
    if result.returncode or not stl.is_file():
        raise ValueError(log or "SolidCraft did not export the design.")
    return log


def check(stl, contract):
    if stl.suffix.lower() != ".stl":
        return {"status": "error", "error": "Choose STL as the Send to App format."}
    cmd = [sys.executable, "-I", "-m", "mesh_repair", "check", "--json"]
    if contract:
        cmd.append(f"--contract={contract}")
    result = subprocess.run(cmd + ["--", str(stl)], capture_output=True)
    try:
        report = json.loads(result.stdout)
        if isinstance(report, dict) and CODES.get(report.get("status")) == result.returncode:
            return report
    except ValueError:
        pass
    message = result.stderr.decode("utf-8", "replace").strip()[-1000:]
    return {"status": "error", "error": message or "No consistent verdict from mesh-repair."}


def _error_and_tolerance(error, tolerance):
    """Format error/tolerance, adding precision only if distinct values look equal."""
    for precision in range(5, 11):
        shown = (f"{error:.{precision}g}", f"{tolerance:.{precision}g}")
        if error == tolerance or shown[0] != shown[1]:
            return shown
    return shown


def summary(report):
    if report["status"] == "error":
        return report["error"]
    items = ["Drawing checks" if report["scope"] == "declared_geometry" else "Geometry only"]
    for name, key in (("Failed", "failed_checks"), ("Unresolved", "unknown_checks")):
        if report[key]:
            items.append(name + " " + ", ".join(report[key]))
    holes = report["checks"].get("holes", {})
    if holes.get("measured_spacing") is not None:
        items.append(f"Spacing {holes['measured_spacing']:.7g} ({holes.get('spacing_status', 'measured')})")
    items.append("Mesh " + report["fingerprint"][:12])
    return " | ".join(items)


def panel_summary(report, run):
    """Fit whole display fields into one backward-compatible 512-byte ASCII line."""
    if run is None:
        return "Check incomplete"
    if report["status"] == "error":
        # Avoid exposing absolute paths, subprocess messages or user input in the panel.
        return f"Run={run.name} | Open report.html for the error"
    scope = "Drawing checks" if report["scope"] == "declared_geometry" else "Geometry only"
    fields = [scope, f"Run={run.name}", "Mesh=" + report["fingerprint"][:12]]
    holes = report["checks"].get("holes", {})
    if holes.get("measured_spacing") is not None:
        fields.append(f"Spacing={holes['measured_spacing']:.7g} ({holes.get('spacing_status', 'measured')})")
    for label, key in (("Failed", "failed_checks"), ("Unresolved", "unknown_checks")):
        if report[key]:
            fields.append(label + "=" + ", ".join(report[key]))
    if "spacing_status" in holes:
        error, tolerance = _error_and_tolerance(holes["spacing_error"], holes["spacing_tolerance"])
        fields.extend([f"Abs. error={error}", f"Tolerance={tolerance}"])
    stats = report["topology"]
    fields.extend([f"Triangles={stats['num_faces']}", f"Open edges={stats['boundary_edges']}"])
    measurements = holes.get("measurements", [])
    if measurements:
        fields.append(f"Holes={len(measurements)} measured")
    for i, hole in enumerate(measurements[:4], 1):
        x, y = hole["center"]
        fields.append(f"Hole {i}=XY ({x:.7g}, {y:.7g}), D {hole['diameter']:.7g} ({hole['status']})")
    if len(measurements) > 4:
        fields.append("More=See report.html")
    while len(" | ".join(fields)) > 512:
        fields[-2:] = ["More=See report.html"]
    return " | ".join(fields)


def verdict(path, name, report, run=None):
    """Replace the plugin's snapshot atomically, including on a failed check."""
    def line(value, limit):
        return "".join(c if " " <= c <= "~" else "?" for c in value).strip()[:limit] or "-"

    details = line(panel_summary(report, run), 512)
    text = f"MESH-CHECK/1\n{report['status']}\n{line(name, 255)}\n{details}\n"
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(text.encode("ascii"))
    os.replace(stream.name, path)


def page(stl, contract, report):
    status = report["status"]
    checks = report.get("checks", {})
    holes = checks.get("holes", {})
    stats = report.get("topology", {})
    metrics = []
    if stats:
        metrics.extend([("Triangles", stats["num_faces"]), ("Boundary edges", stats["boundary_edges"])])
    if "measured_spacing" in holes:
        metrics.append(("Hole spacing", f"{holes['measured_spacing']:.7g}"))
    if "spacing_status" in holes:
        metrics.extend([
            ("Absolute error", _error_and_tolerance(holes["spacing_error"], holes["spacing_tolerance"])[0]),
            ("Tolerance", _error_and_tolerance(holes["spacing_error"], holes["spacing_tolerance"])[1]),
        ])
    labels = "".join(f"<div>{k}<b>{escape(str(v))}</b></div>" for k, v in metrics)
    rows = "".join(
        f"<tr><th>{escape(k.replace('_', ' '))}</th><td>{escape(c['status'])}</td>"
        f"<td>{escape(c.get('coverage', ''))}</td></tr>" for k, c in checks.items()
    )
    note = report.get("next_step", "") + " " + " ".join(report.get("review_reasons", []))
    log = report.get("export_log", "")
    if log:
        note += " " + log
    source = escape(str(contract)) if contract else "None supplied"
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{escape(stl.name)} · {status}</title>
<style>
body{{font:16px/1.5 system-ui,sans-serif;color:#1b3046;max-width:820px;margin:5vh auto;
padding:0 5%;overflow-wrap:anywhere}}header{{letter-spacing:.12em;font-size:13px;font-weight:700}}
h1{{margin:.25em 0;color:#9d440c}}.ready{{color:#00715f}}.failed,.error{{color:#ab2f20}}
section{{display:flex;gap:1.5em;flex-wrap:wrap;padding:1em 0}}b{{display:block;font-size:1.5em}}
table{{border-collapse:collapse;width:100%;text-align:left}}td,th{{border-bottom:1px solid #d7e1e5;
padding:.55em .3em}}small{{color:#475f72}}details{{padding-top:1em}}summary{{cursor:pointer}}
pre{{white-space:pre-wrap;background:#eff5f8;padding:1em}}
</style>
<header>MESH REPAIR &nbsp; / &nbsp; STL CHECK</header>
<h1 class="{status}">{status.replace('_', ' ').capitalize()}</h1>
<strong>{escape(summary(report))}</strong>
<p>{escape(note)}</p><section>{labels}</section><table>{rows}</table>
<p><small>Lengths use STL coordinates. Review any requirements outside these checks.</small></p>
<p>STL<br><code>{escape(str(stl))}</code></p><p>Drawing<br><code>{source}</code></p>
<details><summary>Full check record</summary>
<pre>{escape(json.dumps(report, indent=2))}</pre></details></html>"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, help="An STL export or a trusted .sc copy")
    parser.add_argument("--solidcraft", type=Path, help="Absolute solidcraft-cli path for .sc input")
    parser.add_argument("--contract", type=Path)
    parser.add_argument("--out-dir", type=Path, default=Path.home() / "MeshRepairReports")
    parser.add_argument("--no-open", action="store_true")
    args = parser.parse_args(argv)
    source = args.file.expanduser().absolute()
    contract = args.contract.expanduser().absolute() if args.contract else None
    folder = args.out_dir.expanduser().absolute()
    snapshot = folder / "mesh-check.txt"
    try:
        if any(p and p.resolve() == snapshot.resolve() for p in (source, contract)):
            parser.error("Choose a report directory separate from the input files.")
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        verdict(snapshot, source.name, {"status": "error", "error": "Check incomplete"})
        run = Path(tempfile.mkdtemp(dir=folder, prefix="check-"))
        stl = source
        log = ""
        try:
            if source.suffix.lower() == ".sc":
                stl = run / source.with_suffix(".stl").name
                log = export_design(args.solidcraft, source, stl)
            report = check(stl, contract)
        except (OSError, ValueError, zipfile.BadZipFile) as exc:
            report = {"status": "error", "error": str(exc)}
        if source != stl:
            report["solidcraft_source"] = str(source)
            report["export_log"] = log
        (run / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        viewer = run / "report.html"
        viewer.write_text(page(stl, contract, report), encoding="utf-8", errors="replace")
        verdict(snapshot, stl.name, report, run)
    except OSError as exc:
        print(exc, file=sys.stderr)
        return 2
    print(viewer)
    if not args.no_open:
        try:
            webbrowser.open(viewer.as_uri())
        except (OSError, webbrowser.Error) as exc:
            print(exc, file=sys.stderr)
    return CODES[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
