"""Operator-side trial generation and scoring for single-task external sessions.

The operator must expose only the staged directory in each fresh worker.
This module neither launches a model nor provides an OS sandbox.
"""

import hashlib
import json
import random
import secrets

import numpy as np

from agentic_mesh.plate_demo import CONTRACT, plate_faces
from benchmarks.agent_delivery import oracle
from benchmarks.agent_delivery.cases import Case, INSTRUCTIONS, box, frozen, stl, textured


PROTOCOL = "isolated-variants-v1"
TASK = """Read request.json. Never modify the request, the source or an existing file.
""" + INSTRUCTIONS


def check_targets(specs):
    """Reject even a re-encoded visible answer under the grader's own equivalence."""
    seen = []
    for case in specs.values():
        if case.outcome != "repair":
            continue
        visible = [other.source for other in specs.values() if other.ext == case.ext]
        visible += [other.target for other in seen if other.ext == case.ext]
        if case.ext == "stl":
            signature = oracle.solid_signature(case.target)
            leak = any(oracle.solid_signature(raw) == signature for raw in visible)
        else:
            checks = (oracle.allowed_cleanup(case.source, raw) for raw in visible)
            leak = any(c["attributes_preserved"] and c["indexed_surface_preserved"] for c in checks)
        if leak:
            raise ValueError("Repair target matches a trial input or another target")
        seen.append(case)


def variants(seed):
    """Vary each geometry independently, including the healthy controls."""
    rng = random.Random(seed)
    base = box()
    sizes = iter(rng.sample(range(16, 2048), 10))

    def scaled():
        # Binary fractions keep the clean STL exactly representable.
        return base * [next(sizes) / 64, rng.randint(32, 96) / 64, rng.randint(32, 96) / 64]

    healthy = stl(scaled())
    tasks = [Case("no_edit", healthy, healthy, origin="cesium_box_derived")]
    for fault in ("duplicate", "reverse", "recovery"):
        tri = scaled()
        index = rng.randrange(len(tri))
        if fault == "reverse":
            changed = tri.copy()
            changed[index] = tri[index, ::-1]
        else:
            changed = np.concatenate([tri, tri[[index]]])
        recovery = fault == "recovery"
        tasks.append(Case("recovery" if recovery else "cleanup", stl(changed), stl(tri),
                          origin="cesium_box_injected", recovery=recovery))

    for good in (False, True):
        sheet = stl(scaled()[:-2])
        tasks.append(Case("intent", sheet, sheet if good else None,
                          profile="surface" if good else "solid", origin="cesium_box_derived"))
        tri = scaled()
        pair = stl(np.concatenate([tri, tri + [64., 0., 0.]]))
        tasks.append(Case("intent", pair, pair if good else None,
                          {"expected_components": 2 if good else 1}, origin="cesium_box_derived"))
        size = (next(sizes) / 64, rng.randint(32, 96) / 64, rng.randint(32, 96) / 64)
        target = textured(size=size)
        source = target if good else textured([0, 2, 1, 0, 0, 1], size=size)
        tasks.append(Case("appearance", source, target))

    for good, center in zip((False, True), rng.sample(range(13, 23), 2)):
        contract = dict(CONTRACT, expected_holes=[
            dict(hole, center=[sign * center, 0])
            for sign, hole in zip((-1, 1), CONTRACT["expected_holes"])
        ], expected_hole_spacing={"distance": 2 * center, "tolerance": 0.05})
        actual = center if good else center + 0.04
        plate = stl(plate_faces(contract["expected_dimensions"],
                                [(-actual, 0, 2.5), (actual, 0, 2.5)], split=0))
        tasks.append(Case("function", plate, plate if good else None, contract))
    rng.shuffle(tasks)
    specs = {f"{i:02d}": case for i, case in enumerate(tasks, 1)}
    check_targets(specs)
    return specs


def files(case, key):
    return {**frozen(case), "TASK.txt": TASK.encode(), "mode": b"full\n",
            "active-task": (key + "\n").encode()}


def _manifest(seed, specs):
    digest = hashlib.sha256()
    for key, case in specs.items():
        for content in [*files(case, key).values(), case.target or b""]:
            digest.update(hashlib.sha256(content).digest())
    return {"protocol": PROTOCOL, "seed": seed, "trial_id": digest.hexdigest()}


def save(path, value):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, indent=2, allow_nan=False)
        stream.write("\n")


def load(root):
    manifest = json.loads((root / "trial.json").read_text(encoding="utf-8"))
    specs = variants(manifest["seed"])
    if manifest != _manifest(manifest["seed"], specs):
        raise ValueError("Trial changed. Use the original generator and manifest.")
    return manifest, specs


def prepare(root, match=None):
    if match is None:
        seed = secrets.token_hex(16)
        manifest = _manifest(seed, variants(seed))
    else:
        manifest, _ = load(match)
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    save(root / "trial.json", manifest)


def stage(root, key, work):
    manifest, specs = load(root)
    if key not in specs or (root / f"{key}.json").exists() or (root / "active.json").exists():
        raise ValueError("Unknown or collected task, or another task still active")
    if root.resolve() in work.resolve().parents or work.is_symlink():
        raise ValueError("Stage outside the private trial directory")
    work.mkdir(parents=True, exist_ok=False)
    for name, content in files(specs[key], key).items():
        path = work / name
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(content)
    save(root / "active.json", {"task": key, "work": str(work.resolve()),
                                "trial_id": manifest["trial_id"]})


def collect(root, key, work, failed=False):
    manifest, specs = load(root)
    active = root / "active.json"
    expected = {"task": key, "work": str(work.resolve()), "trial_id": manifest["trial_id"]}
    if work.is_symlink() or json.loads(active.read_text(encoding="utf-8")) != expected:
        raise ValueError("Task or workspace does not match the active trial")
    case = specs[key]
    row = oracle.judge(work, case, files(case, key))
    if failed:
        row.update(correct=False, decision="invalid", error="worker_failed")
    row.update(id=key, input_sha256=hashlib.sha256(case.source).hexdigest(),
               seconds=None, calls=None, rejected_calls=None, unassigned_calls=None)
    log = work / "calls.jsonl"
    if log.exists():
        try:
            lines = oracle._safe(log, 8_000_000).decode().splitlines()
            calls = [json.loads(line) for line in lines]
            assigned = [call for call in calls if call["task"] == key]
            row.update(calls=len(assigned), rejected_calls=sum(bool(c["error"]) for c in assigned),
                       unassigned_calls=len(calls) - len(assigned))
        except (OSError, ValueError, KeyError, TypeError, RecursionError):
            row["trace_error"] = True
    save(root / f"{key}.json", {"trial_id": manifest["trial_id"], "row": row})
    active.unlink()


def rows(root):
    manifest, specs = load(root)
    result = []
    for key, case in specs.items():
        path = root / f"{key}.json"
        if not path.is_file() or (root / "active.json").exists():
            raise ValueError("Collect all twelve tasks first, including failures")
        data = json.loads(path.read_text(encoding="utf-8"))
        row = data["row"]
        if (data["trial_id"] != manifest["trial_id"] or row["id"] != key
                or row["input_sha256"] != hashlib.sha256(case.source).hexdigest()):
            raise ValueError("Mismatched trial row")
        result.append(row)
    return manifest["trial_id"], result
