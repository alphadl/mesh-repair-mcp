"""Validate a 3D Arena audit. Read plain CI logs from files or stdin, emit JSON.

    python summarize.py --run 51802791859 shard*.log > /tmp/results.json
    python summarize.py --check results.json

Only the Python standard library is needed. This validates records and sample
pairing offline. collect.py verifies the original GLB bytes against the source.
"""

import argparse
from contextlib import nullcontext
import hashlib
import json
import math
from pathlib import Path
import re
import sys

REVISION = "7ccea51c54a516056d45e089d0436b39dd7d8dd0"
RUN_PREFIX = "https://github.com/alphadl/mesh-repair-mcp/actions/runs/"
MODELS = ("Hunyuan3D-2.1", "TRELLIS.2-4B", "TripoSG")
METHODS = ("blender", "mcp", "meshlib", "pymeshfix", "pymeshlab", "trimesh")
METRICS = {"vertices", "faces", "duplicates", "degenerate", "boundary", "nonmanifold", "winding"}
MARKER = re.compile(r"\b(ARENA_ROW|TEST_ROW)\s+(?=\{)")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique_keys(items):
    obj = dict(items)
    require(len(obj) == len(items), "duplicate key in JSON object")
    return obj


def read_logs(paths, run):
    if re.fullmatch(r"[1-9][0-9]*", run):
        run = RUN_PREFIX + run
    data = dict(revision=REVISION, run=run, native=[], tests=[])
    decoder = json.JSONDecoder(object_pairs_hook=unique_keys)
    for path in paths or ["-"]:
        stream = nullcontext(sys.stdin) if path == "-" else open(path, encoding="utf-8-sig")
        with stream as lines:
            for line_no, line in enumerate(lines, 1):
                if "_ROW" not in line:
                    continue
                # Ignore timestamps, job names and native progress output. Skip
                # over the entire JSON value before looking for another record.
                line = ANSI.sub("", line)
                end = 0
                while marker := MARKER.search(line, end):
                    try:
                        row, end = decoder.raw_decode(line, marker.end())
                    except ValueError as exc:
                        raise ValueError(f"{path}:{line_no}: {exc}") from exc
                    data["native" if marker[1] == "ARENA_ROW" else "tests"].append(row)
    return data


def count(x):
    return type(x) is int and x >= 0


def validate_mesh(row):
    i = row["id"]
    require(row.get("model") == MODELS[i % 3], f"wrong model for GLB {i}")
    require(isinstance(row.get("prompt"), str) and row["prompt"].strip(), f"invalid prompt for GLB {i}")
    require(isinstance(row.get("sha256"), str) and re.fullmatch("[0-9a-f]{64}", row["sha256"]),
            f"invalid SHA-256 for GLB {i}")
    require(count(row.get("size")) and 0 < row["size"] <= 180 * 1024**2, f"invalid size for GLB {i}")
    require(type(row.get("uv_declared")) is bool, f"missing UV declaration for GLB {i}")
    for view in ("indexed", "positions"):
        m = row.get(view)
        require(isinstance(m, dict) and all(count(m.get(k)) for k in METRICS),
                f"invalid {view} measurements for GLB {i}")
        require(m["vertices"] > 0 and m["faces"] > 0 and
                max(m["duplicates"], m["degenerate"]) <= m["faces"],
                f"inconsistent {view} counts for GLB {i}")
    a, b = row["indexed"], row["positions"]
    require(a["faces"] == b["faces"] and b["vertices"] <= a["vertices"],
            f"incompatible indexed/position views for GLB {i}")


def validate_trial(out, label):
    require(isinstance(out, dict), f"missing {label}")
    if "error" in out:
        require(set(out) == {"error", "reason"} and isinstance(out["error"], str) and
                out["error"] and isinstance(out["reason"], str), f"invalid error in {label}")
        return
    for k in ("same", "oriented"):
        require(type(out.get(k)) is bool, f"invalid {k} in {label}")
    for k in ("ms", "drift"):
        require(type(out.get(k)) in (int, float) and math.isfinite(out[k]) and out[k] >= 0,
                f"invalid {k} in {label}")
    require(count(out.get("edges")) and count(out.get("bad")), f"invalid counts in {label}")
    require(not out["oriented"] or out["same"], f"winding match without geometry in {label}")
    require(not out["same"] or out["drift"] <= 1e-6, f"geometry beyond tolerance in {label}")


def validate(data):
    require(isinstance(data, dict) and data.get("revision") == REVISION, "wrong 3D Arena revision")
    require(isinstance(data.get("run"), str) and
            re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/actions/runs/[1-9][0-9]*", data["run"]),
            "expected a GitHub Actions run URL or a numeric --run ID")
    meshes, pairs = {}, {}
    for key in ("native", "tests"):
        require(isinstance(data.get(key), list), f"invalid or missing {key} array")
        for row in data[key]:
            require(isinstance(row, dict), f"invalid {key} record")
            i = row.get("id")
            require(count(i) and i < 100, f"invalid {key} ID {i!r}")
            if key == "native":
                require(i not in meshes, f"duplicate GLB {i}")
                validate_mesh(row)
                meshes[i] = row
            else:
                method = row.get("method")
                require(method in METHODS, f"unknown method {method!r} for GLB {i}")
                require((i, method) not in pairs, f"duplicate test for GLB {i}, {method}")
                for case in ("clean", "damaged"):
                    validate_trial(row.get(case), f"GLB {i}, {method}, {case}")
                pairs[i, method] = row

    for i in range(100):
        require(i in meshes, f"missing GLB {i}")
        for method in METHODS:
            require((i, method) in pairs, f"missing test for GLB {i}, {method}")
    require(len({r["sha256"] for r in meshes.values()}) == 100, "repeated GLB digest")
    # collect.py orders 33 common prompts by hash, then adds a Hunyuan-only sample.
    prompts = [meshes[i]["prompt"] for i in range(0, 99, 3)]
    require(len(set(prompts + [meshes[99]["prompt"]])) == 34, "repeated prompt group")
    for i in range(99):
        require(meshes[i]["prompt"] == prompts[i // 3], f"unmatched prompt for GLB {i}")
    ranks = [hashlib.sha256(("mesh-repair-v1/" + p).encode()).digest() for p in prompts]
    require(ranks == sorted(ranks), "prompt order differs from the collector")
    data["native"] = [meshes[i] for i in range(100)]
    data["tests"] = [pairs[k] for k in sorted(pairs)]


def render(data):
    def compact(value):
        return json.dumps(value, separators=(",", ":"), ensure_ascii=False, allow_nan=False)

    def array(key):
        return "[" + ",\n".join(map(compact, data[key])) + "]"

    return ('{"revision":' + compact(data["revision"]) + ',"run":' + compact(data["run"])
            + ',"native":' + array("native") + ',"tests":' + array("tests") + "}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--check", type=Path, help="validate existing JSON without rewriting it")
    source.add_argument("--run", help="GitHub Actions run ID or URL for the input logs")
    parser.add_argument("logs", nargs="*", help="plain logs, in any order (default: stdin)")
    args = parser.parse_args()
    if args.check and args.logs:
        parser.error("--check takes no log files")
    try:
        if args.check:
            data = json.loads(args.check.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
        else:
            data = read_logs(args.logs, args.run)
        validate(data)
        errors = sum("error" in r[k] for r in data["tests"] for k in ("clean", "damaged"))
        if not args.check:
            print(render(data))
        print(f"Verified 100 GLBs and 600 paired tests (1,200 trials, {errors} errors).", file=sys.stderr)
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
