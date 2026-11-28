"""Evaluate user-supplied local geometry against a versioned manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import time

from .io import load_mesh
from .verification import verification_schema, verify_mesh


_BUDGET_FIELDS = {
    "max_pairs",
    "max_tests",
    "max_broadphase_tests",
    "surface_samples",
    "max_distance_tests",
}
_CASE_FIELDS = {"id", "path", "source", "sha256", "constraints", "budget", "reference"}


def _fields(value, allowed, label):
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    extra = value.keys() - allowed
    if extra:
        raise ValueError(f"Unknown {label} fields: {', '.join(sorted(extra))}")
    return value


def _reject_nonfinite(value):
    raise ValueError(f"Invalid JSON number: {value}")


def _load_asset(folder, declaration, record):
    """Record the declared and measured provenance even when validation fails."""
    for field in ("path", "source"):
        if (
            not isinstance(declaration.get(field), str)
            or not declaration[field].strip()
        ):
            raise ValueError(f"Each asset requires a nonempty {field}")
    if "://" in declaration["path"]:
        raise ValueError("Asset paths must be local")
    path = (folder / Path(declaration["path"]).expanduser()).resolve()
    expected = declaration.get("sha256")
    if expected is not None and (
        not isinstance(expected, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected)
    ):
        raise ValueError("Expected sha256 must be a 64-character hex digest")
    if not path.is_file():
        raise ValueError(f"Asset is not a regular file: {path}")
    original_stat = path.stat()
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    actual = digest.hexdigest()
    record.update(sha256=actual, size_bytes=original_stat.st_size)
    if expected is not None and actual != expected.lower():
        raise ValueError("Asset SHA-256 does not match manifest")
    mesh = load_mesh(path, geometry_only=True)
    final_stat = path.stat()
    if (
        original_stat.st_dev,
        original_stat.st_ino,
        original_stat.st_mtime_ns,
        original_stat.st_size,
    ) != (
        final_stat.st_dev,
        final_stat.st_ino,
        final_stat.st_mtime_ns,
        final_stat.st_size,
    ):
        raise ValueError("Asset changed while it was being evaluated")
    record["geometry_fingerprint"] = mesh.fingerprint()
    return mesh


def _source_record(declaration):
    return {
        "path": declaration.get("path"),
        "source": declaration.get("source"),
        "expected_sha256": declaration.get("sha256"),
    }


def _evaluate_case(folder, case):
    started = time.monotonic()
    record = {
        "id": case["id"],
        "asset": _source_record(case),
        "constraints": case.get("constraints", {}),
        "budget": case.get("budget", {}),
        "status": "error",
    }
    try:
        _fields(case, _CASE_FIELDS, "case")
        options = verification_schema()["properties"].keys()
        constraints = _fields(
            record["constraints"], options - _BUDGET_FIELDS, "constraint"
        )
        budget = _fields(record["budget"], _BUDGET_FIELDS, "budget")
        mesh = _load_asset(folder, case, record["asset"])
        reference = None
        if "reference" in case:
            declaration = _fields(
                case["reference"], {"source", "path", "sha256"}, "reference"
            )
            record["reference"] = _source_record(declaration)
            reference = _load_asset(folder, declaration, record["reference"])
        verification = verify_mesh(
            mesh, reference=reference, options=constraints | budget
        )
        record["inspection"] = verification["metrics"].pop("topology")
        record["verification"] = verification
        record["status"] = verification["status"]
    # A decoding error from an optional file loader belongs to this case.
    # Other assets must still produce their own measurements and verdicts.
    except Exception as exc:
        record["error"] = {"type": type(exc).__name__, "message": str(exc)}
    record["elapsed_seconds"] = time.monotonic() - started
    return record


def evaluate_manifest(manifest_path):
    """Return independent pass/fail/unknown results and distinct input errors."""
    path = Path(manifest_path).expanduser().resolve()
    raw = path.read_bytes()
    manifest = json.loads(raw, parse_constant=_reject_nonfinite)
    _fields(manifest, {"schema_version", "cases"}, "manifest")
    if (
        type(manifest.get("schema_version")) is not int
        or manifest["schema_version"] != 1
    ):
        raise ValueError("Expected manifest schema_version 1")
    cases = manifest.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("Provide a nonempty list of cases")
    ids = set()
    for case in cases:
        if (
            not isinstance(case, dict)
            or not isinstance(case.get("id"), str)
            or not case["id"].strip()
        ):
            raise ValueError("Each case requires a nonempty string id")
        if case["id"] in ids:
            raise ValueError(f"Duplicate case id: {case['id']}")
        ids.add(case["id"])
    started = time.monotonic()
    results = [_evaluate_case(path.parent, case) for case in cases]
    counts = dict.fromkeys(("pass", "fail", "unknown", "error"), 0)
    for row in results:
        counts[row["status"]] += 1
    return {
        "schema_version": 1,
        "manifest_sha256": hashlib.sha256(raw).hexdigest(),
        "elapsed_seconds": time.monotonic() - started,
        "case_count": len(results),
        "counts": counts,
        "cases": results,
    }


def main(argv=None):
    from .__main__ import _write_report

    parser = argparse.ArgumentParser(
        description="Evaluate local geometry against a manifest"
    )
    parser.add_argument("manifest", type=Path)
    parser.add_argument(
        "--output", type=Path, required=True, help="New JSON report path"
    )
    args = parser.parse_args(argv)
    try:
        if args.output.exists():
            raise FileExistsError(f"Report already exists: {args.output}")
        report = evaluate_manifest(args.manifest)
        _write_report(args.output, report)
    except (ValueError, OSError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    print(
        json.dumps({"output": str(args.output.resolve()), "counts": report["counts"]})
    )
    if report["counts"]["error"]:
        return 2
    return int(bool(report["counts"]["fail"] or report["counts"]["unknown"]))
