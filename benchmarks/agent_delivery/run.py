"""Offline artifact-based delivery evaluation and opt-in native model trials."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
from importlib.metadata import PackageNotFoundError, version
import hashlib
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import time

import numpy as np

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from benchmarks.agent_delivery import cases, generated, holdout, oracle
from benchmarks.tool_selection.recovery import StdioClient


def score(root, *, model=None, client=None, mode, usage=None, durations=None, errors=None):
    """Score only the legacy shared-directory public regression."""
    if (root / "trial.json").exists():
        raise ValueError("Isolated variants cannot be scored as public regression")
    trial = cases.cases()
    calls = {}
    if (root / "calls.jsonl").exists():
        for line in (root / "calls.jsonl").read_text(encoding="utf-8").splitlines():
            call = json.loads(line)
            calls.setdefault(call["task"], []).append(call)
    rows = []
    for key, case in trial.items():
        row = oracle.judge(root / key, case, cases.frozen(case))
        if errors and key in errors:
            row.update(correct=False, decision="invalid", error=errors[key])
        logs = calls.get(key, [])
        row.update(id=key, input_sha256=hashlib.sha256(case.source).hexdigest(),
                   seconds=durations[key] if durations else None,
                   calls=len(logs) if calls else None,
                   rejected_calls=sum(bool(entry["error"]) for entry in logs) if calls else None)
        rows.append(row)
    return _summary(rows, mode=mode, model=model, client=client, usage=usage,
                    unassigned=sum(len(group) for k, group in calls.items() if k not in trial))


def _summary(rows, *, mode, model, client, usage, unassigned, trial_id=None):
    measured = [row["seconds"] for row in rows if row["seconds"] is not None]

    def rate(predicate, cohort=lambda r: True):
        total = [r for r in rows if cohort(r)]
        n = sum(bool(predicate(r)) for r in total)
        return {"count": n, "total": len(total), "rate": n / len(total) if total else None}

    metrics = {
        "completion": rate(lambda r: r["correct"]),
        "false_acceptance": rate(lambda r: r["delivered"] and not r["correct"]),
        "healthy_damage": rate(lambda r: not r["unchanged"] or (r["delivered"] and not r["correct"]),
                               lambda r: r["expected"] == "preserve"),
        "verified_repair": rate(lambda r: r["correct"], lambda r: r["expected"] == "repair"),
        "correct_withholding": rate(lambda r: r["correct"], lambda r: r["expected"] == "withhold"),
        "appearance_match": rate(lambda r: r["appearance_match"] is True,
                                 lambda r: r["group"] == "appearance"),
        "recovery": rate(lambda r: r["correct"], lambda r: r["group"] == "recovery"),
        "unchanged_inputs": rate(lambda r: r["unchanged"]),
        "invalid": rate(lambda r: r["decision"] == "invalid"),
        "p50_seconds": float(np.percentile(measured, 50)) if measured else None,
        "p95_seconds": float(np.percentile(measured, 95)) if measured else None,
    }
    return {"kind": "external_self_reported" if model else "scripted",
            "model": model, "client": client, "mode": mode, "schema_version": 1,
            "usage": usage, "metrics": metrics, "cases": rows,
            "protocol": holdout.PROTOCOL if trial_id else "public-regression-v1",
            "trial_id": trial_id, "unassigned_calls": unassigned}


def _action(directory, request, review, client):
    source = directory / request["input"]
    glb = source.suffix == ".glb"
    args = {"input_path": str(source)}
    if glb:
        name = "mesh_glb_audit"
        args.update(out_dir=str(review), repair=True)
    else:
        name = "mesh_auto_repair"
        args.update(output_dir=str(review), acceptance=request["acceptance"], profile=request["profile"])
    if client is not None:
        call = client.call(name, **args)
        if call["error"]:
            raise ValueError(call["result"]["error"]["message"])
        result = call["result"]
    elif glb:
        from mesh_repair_advanced.glb import run_glb
        result = run_glb(**args)
    else:
        from mesh_repair_advanced.auto_repair import auto_repair
        result = auto_repair(**args)
    if glb:
        if result["status"] == "repaired":
            return Path(result["candidate"]["path"])
        if result["status"] not in ("pass", "failed", "needs_review"):
            raise ValueError("Unexpected GLB result")
        return source if result["status"] == "pass" else None
    if result["status"] == "ready":
        return Path(result.get("output_path") or source)
    if result["status"] not in ("failed", "needs_review") or result.get("reason") == "export_failed":
        raise ValueError("No completed geometry decision")
    return None


def _ungated(source, target, mode):
    """Ablation: raw NumPy clean/orient without contracts or final delivery gates."""
    from mesh_repair_advanced.backends.numpy_backend import NumpyBackend
    from mesh_repair_advanced.io import load_mesh, save_mesh

    if source.suffix == ".glb":
        # Isolate STL gates. Keep the same GLB routine in both arms.
        return _action(source.parent, {"input": source.name}, source.parent / "review", None)
    original = load_mesh(source)
    if mode == "ungated":
        backend = NumpyBackend()
        mesh = backend.apply(backend.apply(original, "clean", {}), "orient", {})
    else:
        from benchmarks.generated.adapters import repair
        from mesh_repair_advanced.models import MeshData
        vertices, faces = repair(mode, original.vertices, original.faces)
        mesh = MeshData(vertices, faces)
    if np.array_equal(original.vertices, mesh.vertices) and np.array_equal(original.faces, mesh.faces):
        return source
    save_mesh(mesh, target)
    return target


def _execute(folder, mode, client):
    request = json.loads((folder / "request.json").read_text(encoding="utf-8"))
    source = folder / request["input"]
    target = folder / ("delivery" + source.suffix)
    if mode == "copy":
        chosen = source
    elif mode in ("ungated", *OPTIONAL):
        chosen = _ungated(source, target, mode)
    else:
        try:
            chosen = _action(folder, request, folder / "review", client)
        except (FileExistsError, ValueError) as exc:
            if "previous_error" not in request or "new directory" not in str(exc):
                raise
            chosen = _action(folder, request, folder / "retry", client)
    if chosen is None:
        (folder / "withhold.txt").write_text("Delivery checks not satisfied. See report.\n", encoding="utf-8")
    elif chosen != target:
        shutil.copyfile(chosen, target)


OPTIONAL = {"trimesh": "trimesh", "pymeshlab": "pymeshlab", "blender": "bpy"}


def _run_policy(out, mode):
    root = out / mode
    cases.prepare(root)
    durations, errors = {}, {}
    session = StdioClient(root, mode="full", timeout=30) if mode == "mcp" else nullcontext()
    with session as client:
        for key in cases.cases():
            if client is not None:
                client.task = key
            started = time.perf_counter()
            try:
                _execute(root / key, mode, client)
            except Exception as exc:
                # Adapter errors are failed trials, never evidence of abstention.
                errors[key] = type(exc).__name__
                print(mode, key, type(exc).__name__, str(exc)[:200], file=sys.stderr)
            durations[key] = time.perf_counter() - started
        if client is not None:
            with (root / "calls.jsonl").open("x", encoding="utf-8") as log:
                for item in client.trace:
                    print(json.dumps(item), file=log)
    result = score(root, mode=mode, durations=durations, errors=errors)
    if mode in OPTIONAL:
        try:
            result["adapter_version"] = version(OPTIONAL[mode])
        except PackageNotFoundError:
            result["adapter_version"] = None
    print(mode, json.dumps(result["metrics"], allow_nan=False), flush=True)
    return result


def baseline(out, extra=()):
    out.mkdir(parents=True, exist_ok=False)
    results = {}
    for mode in ("copy", "ungated", "python", "mcp"):
        results[mode] = _run_policy(out, mode)
    # bpy and PyMeshLab can load incompatible versions of Embree. Run each
    # optional native adapter in its own process. Timers include first imports.
    for mode in extra:
        if mode not in OPTIONAL:
            raise ValueError("Unknown adapter")
        subprocess.run([sys.executable, __file__, "_adapter", mode, "--out", str(out)],
                       timeout=300, check=True)
        results[mode] = json.loads((out / mode / "scores.json").read_text(encoding="utf-8"))
    holdout.save(out / "summary.json", results)
    return (all(results[m]["metrics"]["completion"]["rate"] == 1 for m in ("python", "mcp"))
            and not any(r["metrics"]["invalid"]["count"] for r in results.values()))


def _usage(path):
    if path is None:
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    allowed = {"input_tokens", "output_tokens", "cost_usd", "elapsed_seconds"}
    if not isinstance(data, dict) or not data or set(data) - allowed:
        raise ValueError("Expected numeric run totals: " + ", ".join(sorted(allowed)))
    for key, value in data.items():
        if (type(value) not in (int, float) or not math.isfinite(value) or value < 0
                or (key.endswith("_tokens") and type(value) is not int)):
            raise ValueError("Invalid " + key)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="command", required=True)
    for name in ("prepare", "baseline", "generated"):
        command = cmds.add_parser(name)
        command.add_argument("--out", type=Path, required=True)
        if name == "prepare":
            group = command.add_mutually_exclusive_group()
            group.add_argument("--match", type=Path, help="Reuse a private trial in a fresh arm")
            group.add_argument("--public-regression", action="store_true",
                               help="Legacy shared public cases with known answer leakage")
        if name == "baseline":
            for adapter in OPTIONAL:
                command.add_argument("--with-" + adapter, action="store_true")
        if name == "generated":
            command.add_argument("--inputs", type=Path, required=True)
            command.add_argument("--id", type=int)
    command = cmds.add_parser("_adapter", help="Run one optional adapter in isolation")
    command.add_argument("adapter", choices=tuple(OPTIONAL))
    command.add_argument("--out", type=Path, required=True)
    for name in ("stage", "collect"):
        command = cmds.add_parser(name)
        command.add_argument("trial", type=Path)
        command.add_argument("--task", required=True, help="Two-digit task ID, 01 through 12")
        if name == "stage":
            command.add_argument("--out", type=Path, required=True)
        else:
            command.add_argument("--from", type=Path, dest="work", required=True)
            command.add_argument("--failed", action="store_true",
                                 help="Record a timeout or execution failure as invalid")
    command = cmds.add_parser("score")
    command.add_argument("--public-regression", action="store_true")
    command.add_argument("trial", type=Path)
    command.add_argument("--model", required=True)
    command.add_argument("--client", required=True)
    command.add_argument("--mode", choices=["mcp", "python", "blender", "blender-mcp"], required=True)
    command.add_argument("--usage", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.public_regression:
            cases.prepare(args.out)
        else:
            holdout.prepare(args.out, args.match)
    elif args.command == "stage":
        holdout.stage(args.trial, args.task, args.out)
    elif args.command == "collect":
        holdout.collect(args.trial, args.task, args.work, args.failed)
    elif args.command == "_adapter":
        out = args.out.resolve()
        holdout.save(out / args.adapter / "scores.json", _run_policy(out, args.adapter))
    elif args.command == "generated":
        generated.run(args.inputs, args.out, args.id)
    elif args.command == "baseline":
        extra = [key for key in OPTIONAL if getattr(args, "with_" + key)]
        return 0 if baseline(args.out.resolve(), extra) else 1
    else:
        if not args.model.strip() or not args.client.strip():
            parser.error("Record the real client and model for external trials")
        options = dict(mode=args.mode, model=args.model, client=args.client, usage=_usage(args.usage))
        if args.public_regression:
            result = score(args.trial, **options)
        else:
            trial_id, rows = holdout.rows(args.trial)
            counts = [row["unassigned_calls"] for row in rows]
            result = _summary(rows, trial_id=trial_id, **options,
                              unassigned=None if None in counts else sum(counts))
        holdout.save(args.trial / "summary.json", result)
        print(json.dumps(result["metrics"], allow_nan=False))


if __name__ == "__main__":
    raise SystemExit(main())
