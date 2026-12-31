"""Reproduce four specific 3D Arena exports using Mesh Repair MCP 0.14.1."""
import argparse
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2] / "benchmarks" / "generated"
REV = "7ccea51c54a516056d45e089d0436b39dd7d8dd0"
BASE = f"https://huggingface.co/datasets/3d-arena/3d-arena/resolve/{REV}/outputs/"
# Keep the download list fixed. Model IDs and names refer to the 100-file inventory.
CASES = {
    "hunyuan": {
        0: "Hunyuan3D-2.1/a_cat.glb",
        96: "Hunyuan3D-2.1/artificial_intelligence.glb",
    },
    "trellis": {
        1: "TRELLIS.2-4B/a_cat.glb",
        43: "TRELLIS.2-4B/a_blue_t-shirt_with_a_dinosaur_on_it.glb",
    },
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fetch(idx, name, spec, originals):
    size = spec["size"]
    require(0 < size < 12_000_000, "Unexpected input size")
    if originals:
        with (originals / f"{idx:03}.glb").open("rb") as source:
            body = source.read(size + 1)
    else:
        with urlopen(BASE + name, timeout=90) as source:
            body = source.read(size + 1)
    require(len(body) == size and sha(body) == spec["sha256"], f"Wrong input for {idx:03}")
    return body


def run(idx, name, directory, originals, spec, expected):
    require(spec["sha256"] == expected["source_sha256"], "Source hashes disagree")
    require(name == f"{spec['model']}/{spec['prompt']}.glb", "Sample name changed")
    source = directory / f"{idx:03}.glb"
    dest = directory / f"{idx:03}"
    body = fetch(idx, name, spec, originals)
    with source.open("xb") as file:
        file.write(body)
    del body
    proc = subprocess.run(
        [sys.executable, "-I", "-m", "mesh_repair", "auto", str(source),
         "--untangle", "--fix-image-types", "--out-dir", str(dest)],
        env={k: v for k, v in os.environ.items() if k != "MESH_REPAIR_LEGACY_PYTHON"},
        stdout=subprocess.PIPE, timeout=300,
    )
    ready = expected["status"] == "ready"
    require(proc.returncode == (0 if ready else 3),
            f"Unexpected Auto exit {proc.returncode} for {idx:03}. Check your install and {dest}")
    report = json.loads((dest / "report.json").read_bytes())
    require(report["input_sha256"] == spec["sha256"] == sha(source.read_bytes()),
            "Input changed during replay")
    pair = report["geometry_copy"]
    require(report["status"] == expected["status"] and report["export_verified"] is ready,
            "Unexpected Auto verdict")
    require(sorted(pair["blockers"]) == sorted(expected["blockers"]), "Blockers changed")
    for key, file_name in (("output_path", "geometry.glb"), ("render_path", "render.glb")):
        require(report[key] == (str(dest / file_name) if ready else None), f"Unexpected {key}")
    if ready:
        checks = pair["verification"]["self_intersections"]
        render = pair["render"]
        require(pair["status"] == pair["verification"]["status"] == "ready"
                and checks["status"] == "pass" and checks["search_complete"]
                and checks["violation_count"] == checks["uncertain_pairs"] == 0,
                "Incomplete geometry check")
        require(render["texture_bytes_equal"] and render["materials_equal"]
                and render["render_indices_equal"] and not render["image_mime_mismatches"],
                "Render checks failed")
    files = {file.name: sha(file.read_bytes()) for file in dest.glob("*.glb")}
    require(files == expected["assets"], f"Output hashes differ for {idx:03}. Inspect {dest}")
    reason = pair["untangle"]["status"] if ready else ", ".join(pair["blockers"])
    print(f"{idx:03}  {report['status']}  {reason}\n     {(dest / 'report.html').as_uri()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("generator", choices=CASES)
    parser.add_argument("new_directory", type=Path)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--download", action="store_true", help="Fetch two GLBs from Hugging Face")
    inputs.add_argument("--originals", type=Path, help="Read numbered GLBs from this local folder")
    args = parser.parse_args()
    require(version("mesh-repair-mcp") == "0.14.1", "Install mesh-repair-mcp[untangle]==0.14.1")
    inventory = json.loads((ROOT / "results.json").read_bytes())
    ledger = json.loads((ROOT / "auto-glb-0.14.1.json").read_bytes())
    require(inventory["revision"] == ledger["revision"] == REV, "Wrong dataset revision")
    expected = {r["id"]: r for r in ledger["rows"]}
    specs = {r["id"]: r for r in inventory["native"]}
    directory = args.new_directory.resolve()
    directory.mkdir(mode=0o700)
    for idx, name in CASES[args.generator].items():
        run(idx, name, directory, args.originals, specs[idx], expected[idx])
    print("Both verdicts and file hashes match the published MCP replay.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ImportError, subprocess.TimeoutExpired) as error:
        raise SystemExit(f"Replay stopped. {error}") from error
