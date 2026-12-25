"""Compare scalar and indexed intersection searches on one original GLB geometry.

Each profile runs in a fresh subprocess. Keep timeouts and worker failures in
the report; neither outcome says anything about the asset's geometry.
"""

import argparse
import json
import math
from pathlib import Path
import subprocess
import sys
import time


def worker(path, profile):
    import numpy as np
    from mesh_repair_advanced.models import MeshData
    from mesh_repair_advanced.verification import _intersection_search

    with np.load(path, allow_pickle=False) as data:
        mesh = MeshData(data["indexed_v"], data["indexed_f"])
    extended = profile == "extended"
    start = time.perf_counter()
    result = _intersection_search(
        mesh,
        200,
        2_000_000 if extended else 200_000,
        1e-8,
        200_000_000 if extended else 2_000_000,
        accelerated=profile != "baseline",
    )
    elapsed = time.perf_counter() - start
    try:
        import resource

        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        rss = round(rss / (1048576 if sys.platform == "darwin" else 1024), 2)
    except ImportError:
        rss = None
    keys = (
        "coverage", "search_complete", "tested_pairs", "broadphase_pairs_examined",
        "internal_box_tests", "fast_rejections", "violation_count", "uncertain_pairs",
        "budget_exhausted", "broadphase", "degenerate_faces", "numerical_resolution_limited",
    )
    status = "pass" if result["coverage"] == "complete_float" else "unknown"
    if result["violation_count"]:
        status = "fail"
    print(json.dumps(dict(
        {key: result[key] for key in keys}, faces=len(mesh.faces), rss_mib=rss,
        status=status, kernel_s=round(elapsed, 6),
    )))


def run(path, profile, timeout):
    cmd = [sys.executable, __file__, str(path), "--worker", profile]
    start = time.perf_counter()
    try:
        process = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        if process.returncode:
            row = {"status": "error", "rss_mib": None, "exit_code": process.returncode}
            print(process.stderr[-1000:], file=sys.stderr)
        else:
            row = json.loads(process.stdout)
    except subprocess.TimeoutExpired:
        row = {"status": "timeout", "rss_mib": None}
    row.update(wall_s=round(time.perf_counter() - start, 6), timeout_s=timeout)
    return row


def seconds(value):
    val = float(value)
    if not math.isfinite(val) or val <= 0:
        raise argparse.ArgumentTypeError("expected a finite positive timeout")
    return val


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--id", type=int)
    parser.add_argument("--timeout", type=seconds, default=30)
    parser.add_argument("--baseline-timeout", type=seconds)
    parser.add_argument("--extended-timeout", type=seconds)
    parser.add_argument("--worker", choices=("baseline", "optimized", "extended"),
                        help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        worker(args.path, args.worker)
        return
    row = {"id": args.id if args.id is not None else int(args.path.stem)}
    profiles = {
        "baseline": args.baseline_timeout or args.timeout,
        "optimized": args.timeout,
        "extended": args.extended_timeout,
    }
    for profile, timeout in profiles.items():
        if timeout:
            row[profile] = run(args.path, profile, timeout)
    print("INTERSECTION_ROW", json.dumps(row, separators=(",", ":")), flush=True)
    if any(row[p]["status"] == "error" for p in profiles if p in row):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
