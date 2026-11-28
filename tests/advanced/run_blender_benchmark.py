"""Run actual Blender synthetic repair cases in isolated headless workers.

blender --background --factory-startup --python-exit-code 1 \
  --python tests/advanced/run_blender_benchmark.py -- --output-dir /tmp/mesh-benchmark

This generates its own geometry and never opens or edits a user scene.
"""

from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from mesh_repair_advanced.benchmark import run_benchmark


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir")
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument(
        "--in-process",
        action="store_true",
        help="For trusted tests only; disables per-case crash isolation",
    )
    parser.add_argument("--cases", nargs="*")
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    args = parser.parse_args(argv)
    report = run_benchmark(
        "blender",
        args.output_dir,
        args.cases,
        args.timeout,
        isolate=not args.in_process,
    )
    print(
        "BLENDER_BENCHMARK",
        json.dumps(
            {
                "fixture_count": report["fixture_count"],
                "counts": report["counts"],
                "elapsed_seconds": report["elapsed_seconds"],
            },
            allow_nan=False,
        ),
        flush=True,
    )
    # Known failures are reported as failures, not quietly skipped. A shell
    # runner can use the exit status while keeping the full review report.
    if (
        not report["fixture_count"]
        or report["counts"]["skipped"]
        or report["counts"]["invariants_failed"]
    ):
        raise RuntimeError(
            "Benchmark task invariants failed; inspect benchmark_report.json"
        )


if __name__ == "__main__":
    main()
