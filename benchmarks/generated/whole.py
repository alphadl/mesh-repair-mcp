"""Run one shard on pinned, hash-checked whole files, without redistributing GLBs."""

import argparse
from pathlib import Path
import json
import subprocess
import sys

import numpy as np

from collect import REV, load

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("intersections", "delivery"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--shard", type=int, default=0)
    parser.add_argument("--total", type=int, default=1)
    parser.add_argument("--id", type=int, help="Reproduce a single row instead of a shard")
    args = parser.parse_args()
    if not 0 <= args.shard < args.total <= 100:
        parser.error("invalid shard")
    corpus = json.loads((HERE / "results.json").read_text())
    rows = corpus["native"]
    if corpus["revision"] != REV or [r["id"] for r in rows] != list(range(100)):
        raise ValueError("unexpected corpus revision or IDs")
    if args.id is not None and not 0 <= args.id < len(rows):
        parser.error("invalid ID")
    folder = args.out.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    failures = []
    selected = [rows[args.id]] if args.id is not None else rows[args.shard::args.total]
    for row in selected:
        idx = row["id"]
        path = folder / f"{idx:03}.glb"
        arrays = path.with_suffix(".npz")
        try:
            v, f, uv = load(row, save_to=path)
            if (len(v), len(f), uv) != (row["indexed"]["vertices"], row["indexed"]["faces"], row["uv_declared"]):
                raise ValueError("source dimensions or attribute declaration changed")
            if args.kind == "intersections":
                np.savez(arrays, indexed_v=v, indexed_f=f)
                cmd = [HERE / "intersections.py", arrays, "--timeout", "20", "--extended-timeout", "50"]
            else:
                cmd = [HERE.parent / "agent_delivery" / "run.py", "generated", "--inputs",
                       folder, "--out", folder / "delivery", "--id", str(idx)]
            del v, f
            subprocess.run([sys.executable, *cmd], check=True, timeout=200)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            print("FAILED", idx, type(exc).__name__, str(exc)[:200], flush=True)
            failures.append(idx)
        finally:
            path.unlink(missing_ok=True)
            arrays.unlink(missing_ok=True)
    if failures:
        raise SystemExit(f"missing or failed rows: {failures}")


if __name__ == "__main__":
    main()
