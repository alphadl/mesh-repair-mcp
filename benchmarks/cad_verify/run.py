"""Generate a closed, labelled 30-case set and score Auto on exported STLs."""

import argparse
import csv
from copy import deepcopy
from hashlib import sha256
from importlib.metadata import version
import io
import json
from pathlib import Path
import platform
from statistics import median
from time import perf_counter
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

import agentic_mesh
from mesh_repair_advanced.auto_repair import auto_repair
from mesh_repair_advanced.cad import mesh_check

if __package__:
    from . import fixtures, page
else:
    import fixtures
    import page


ROOT = Path(__file__).resolve().parents[2]
ARCHIVE = "cad-verify-bench.zip"
PUBLIC = ("index.html", "results.json", "results.csv", ARCHIVE)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def write_json(path, value):
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def generate(folder, designs):
    """Write every drawing, input hash and ground truth before invoking any tool."""
    cases = []
    for design in designs:
        base = folder / design.name
        base.mkdir(parents=True)
        drawing = design.drawing()
        write_json(base / "drawing.json", drawing)
        for variant in fixtures.VARIANTS:
            source = base / f"{variant}.stl"
            source.write_bytes(fixtures.encode(fixtures.triangles(design, variant)))
            cases.append(
                {
                    "id": f"{design.name}/{variant}",
                    "path": source.relative_to(folder).as_posix(),
                    "source": "CAD-Verify-Bench synthetic extrusion",
                    "sha256": digest(source),
                    "constraints": drawing,
                }
            )
    write_json(folder / "manifest.json", {"schema_version": 1, "cases": cases})
    return cases


def score(variant, result, matches, unchanged, saved, target):
    """Different denominators and success conditions for the three tasks."""
    if not unchanged:
        return False
    if variant == "clean":
        return (
            result["status"] == "ready"
            and result["reason"] == "already_ready"
            and not saved
            and not result["output_path"]
        )
    if variant == "repair":
        return bool(
            result["status"] == "ready"
            and saved
            and result["output_path"]
            and result["export_verified"]
            and matches
        )
    if variant == "off_spec":
        last = result["after"] or result["before"]
        return bool(
            result["status"] == "failed"
            and not saved
            and not result["output_path"]
            and result["reason"] == "checks_failed"
            and target in last["failed_checks"]
        )
    raise ValueError(variant)


def trimesh_baseline(source, reference, repair):
    """A volume predicate plus a specified cleanup recipe on damaged examples."""
    import trimesh

    mesh = trimesh.load_mesh(io.BytesIO(source), file_type="stl", process=True)
    volume = bool(mesh.is_volume)
    fixed = None
    if repair:
        mesh.update_faces(mesh.unique_faces())
        mesh.remove_unreferenced_vertices()
        mesh.fix_normals()
        output = fixtures.decode(mesh.export(file_type="stl"))
        fixed = fixtures.signature(output) == reference
    return volume, fixed


def evaluate(case, root, reference, compare):
    name, variant = case["id"].split("/")
    source = root / "fixtures" / case["path"]
    raw = source.read_bytes()
    faces = fixtures.decode(raw)
    clean = fixtures.signature(reference)
    destination = root / "reviews" / name / variant
    target = "holes" if case["constraints"].get("expected_holes") else "dimensions"
    row = {
        "design": name,
        "expected_failure": target if variant == "off_spec" else None,
        "variant": variant,
        "sha256": case["sha256"],
        "triangles": len(faces),
        "edges_paired": fixtures.paired(faces),
        "geometry_only": None,
        "envelope": None,
        "envelope_and_genus": None,
        "trimesh_volume": None,
        "trimesh_restored": None,
        "auto": "error",
        "reason": None,
        "failed_checks": None,
        "export_verified": False,
        "copy_written": False,
        "reference_match": None,
        "source_unchanged": False,
        "success": False,
        "auto_ms": None,
    }
    if compare:
        row["trimesh_volume"], row["trimesh_restored"] = trimesh_baseline(
            raw, clean, variant == "repair"
        )
    try:
        row["geometry_only"] = mesh_check(source)["status"]
        if variant == "off_spec":
            drawing = case["constraints"]
            opts = {
                k: drawing[k]
                for k in (
                    "require_closed",
                    "expected_components",
                    "expected_dimensions",
                    "dimension_tolerance",
                )
            }
            row["envelope"] = mesh_check(source, acceptance=opts)["status"]
            opts["expected_genus"] = drawing["expected_genus"]
            row["envelope_and_genus"] = mesh_check(source, acceptance=opts)["status"]
    except Exception as exc:
        row["geometry_only"] = "error"
        print(f"{case['id']} baseline error: {exc}")
    start = perf_counter()
    result = None
    try:
        result = auto_repair(
            source, output_dir=destination, acceptance=deepcopy(case["constraints"])
        )
        row["auto_ms"] = round((perf_counter() - start) * 1000, 2)
        row["auto"] = result["status"]
        row["reason"] = result["reason"]
        row["export_verified"] = result["export_verified"]
        last = result["after"] or result["before"]
        row["failed_checks"] = ", ".join(last["failed_checks"])
        if result["output_path"]:
            delivery = destination / "repaired.stl"
            if Path(result["output_path"]) != delivery:
                raise ValueError("Unexpected delivery path")
            row["reference_match"] = (
                fixtures.signature(fixtures.decode(delivery.read_bytes())) == clean
            )
    except Exception as exc:
        # Keep the case in its denominator. Local diagnostics may contain paths.
        row["auto"] = "error"
        row["reason"] = type(exc).__name__
        print(f"{case['id']} Auto error: {exc}")
    row["copy_written"] = any(destination.glob("*.stl"))
    row["source_unchanged"] = source.is_file() and digest(source) == case["sha256"]
    if row["auto"] != "error":
        row["success"] = score(
            variant,
            result,
            row["reference_match"],
            row["source_unchanged"],
            row["copy_written"],
            target,
        )
    return row


def summarize(rows):
    groups = {
        key: [r for r in rows if r["variant"] == key] for key in fixtures.VARIANTS
    }
    wrong = groups["off_spec"]
    durations = [r["auto_ms"] for r in rows if r["auto_ms"] is not None]
    return {
        "tasks": {
            k: {"passed": sum(r["success"] for r in v), "total": len(v)}
            for k, v in groups.items()
        },
        "false_acceptances": sum(
            r["auto"] == "ready" or r["copy_written"] for r in wrong
        ),
        "unchanged": sum(r["source_unchanged"] for r in rows),
        "review": sum(r["auto"] == "needs_review" for r in rows),
        "errors": sum(r["auto"] == "error" for r in rows),
        "baseline_errors": sum(r["geometry_only"] == "error" for r in rows),
        "median_auto_ms": round(median(durations), 2) if durations else None,
        "off_spec_positive": {
            "edges_paired": sum(r["edges_paired"] for r in wrong),
            "geometry_only": sum(r["geometry_only"] == "ready" for r in wrong),
            "envelope": sum(r["envelope"] == "ready" for r in wrong),
            "envelope_and_genus": sum(
                r["envelope_and_genus"] == "ready" for r in wrong
            ),
            "trimesh_volume": sum(r["trimesh_volume"] is True for r in wrong)
            if rows[0]["trimesh_volume"] is not None
            else None,
        },
        "trimesh_restored": sum(r["trimesh_restored"] is True for r in groups["repair"])
        if rows[0]["trimesh_volume"] is not None
        else None,
    }


def bundle(root):
    """Deliberately exclude raw report JSON containing absolute local paths."""
    files = [root / f for f in PUBLIC if f != ARCHIVE]
    files += [
        root / "fixtures/manifest.json",
        *sorted((root / "fixtures").glob("*/*.stl")),
        *sorted((root / "fixtures").glob("*/drawing.json")),
    ]
    files += sorted(root.glob("reviews/*/*/report.html")) + sorted(
        root.glob("reviews/*/*/repaired.stl")
    )
    with ZipFile(root / ARCHIVE, "x") as archive:

        def include(p, base):
            relative = p.relative_to(base).as_posix()
            data = p.read_bytes()
            if p.suffix == ".html" and str(root).encode() in data:
                raise ValueError("Private path in report")
            archive.writestr(ZipInfo(relative), data, compress_type=ZIP_DEFLATED)

        for path in files:
            include(path, root)
        for path in (
            ROOT / "LICENSE",
            ROOT / "docs/benchmark.md",
            *sorted((ROOT / "benchmarks/cad_verify").glob("*.py")),
        ):
            include(path, ROOT)
    (root / "SHA256SUMS").write_text(
        "".join(f"{digest(root / name)}  {name}\n" for name in PUBLIC),
        encoding="ascii",
        newline="\n",
    )


def run(out, *, compare=False, designs=fixtures.DESIGNS):
    packages = ["numpy"] + (["trimesh", "scipy", "networkx"] if compare else [])
    versions = {p: version(p) for p in packages}
    root = out.resolve()
    root.mkdir(parents=True)
    cases = generate(root / "fixtures", designs)
    rows = []
    for case in cases:
        name = case["id"].split("/")[0]
        reference = fixtures.decode(
            (root / "fixtures" / name / "clean.stl").read_bytes()
        )
        rows.append(evaluate(case, root, reference, compare))
    if any(digest(root / "fixtures" / c["path"]) != c["sha256"] for c in cases):
        raise ValueError("Source changed, refusing to publish a modified corpus")
    report = {
        "benchmark": "CAD-Verify-Bench",
        "edition": 1,
        "manifest_sha256": digest(root / "fixtures/manifest.json"),
        "versions": {
            "mesh-repair-mcp": agentic_mesh.__version__,
            "python": platform.python_version(),
            **versions,
        },
        "platform": f"{platform.system()} {platform.machine()}",
        "summary": summarize(rows),
        "cases": rows,
    }
    write_json(root / "results.json", report)
    with (root / "results.csv").open("x", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    (root / "index.html").write_text(
        page.render(report, designs), encoding="utf-8", newline="\n"
    )
    bundle(root)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", required=True, type=Path, help="Fresh output directory"
    )
    parser.add_argument(
        "--trimesh",
        action="store_true",
        help="Also test Trimesh with SciPy and NetworkX installed",
    )
    opts = parser.parse_args()
    result = run(opts.out, compare=opts.trimesh)
    print(json.dumps(result["summary"], indent=2))
    raise SystemExit(
        int(
            any(
                not r["success"] or r["geometry_only"] == "error"
                for r in result["cases"]
            )
        )
    )
