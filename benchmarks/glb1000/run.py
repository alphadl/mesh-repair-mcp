"""Run each public GLB through a new installed Auto MCP server, then check the saved files."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha256
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
MANIFEST = json.loads((HERE / "inputs.json").read_bytes())
VERSION = "0.14.1"
VALIDATOR = "2.0.0-dev.3.10"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify_input(path, spec):
    raw = path.read_bytes()
    require(len(raw) == spec["size"] and sha256(raw).hexdigest() == spec["sha256"], "input drift")
    magic, version, size, length, tag = struct.unpack_from("<4sIII4s", raw)
    require((magic, version, size, tag) == (b"glTF", 2, len(raw), b"JSON"), "not GLB2")
    doc = json.loads(raw[20:20 + length])
    return len(doc.get("images", []))


def fetch(spec, dest):
    path = f"outputs/{spec['model']}/{spec['prompt']}.glb"
    url = f"https://huggingface.co/datasets/{MANIFEST['repo']}/resolve/{MANIFEST['revision']}/{quote(path)}"
    subprocess.run(["curl", "-fsSL", "--retry", "4", "--max-time", "180", "--max-filesize",
                    str(spec["size"]), url, "-o", str(dest)], check=True)


def call(path, root, launcher):
    args = dict(input_path=path.name, output_dir=str(root / "out"), untangle=True, fix_image_types=True)
    requests = [
        ("initialize", dict(protocolVersion="2025-06-18", capabilities={},
                            clientInfo=dict(name="glb1000", version="1"))),
        ("notifications/initialized", {}),
        ("tools/list", {}),
        ("tools/call", dict(name="mesh_auto_repair", arguments=args)),
    ]
    lines = []
    for i, (method, params) in enumerate(requests):
        msg = dict(jsonrpc="2.0", method=method, params=params)
        if i != 1:
            msg["id"] = i
        lines.append(json.dumps(msg))
    env = dict(os.environ, OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1")
    raw = subprocess.run([launcher, "--auto", "--project-dir", str(path.parent),
                          "--workspace", str(root / "ws")], input=("\n".join(lines) + "\n").encode(),
                         stdout=subprocess.PIPE, env=env, timeout=180, check=True)
    init, catalog, reply = map(json.loads, raw.stdout.splitlines())
    require(init["result"]["serverInfo"]["version"] == VERSION, "wrong server version")
    tools = {t["name"]: t for t in catalog["result"]["tools"]}
    require(set(tools) == {"mesh_check", "mesh_auto_repair"} and
            "untangle" in tools["mesh_auto_repair"]["inputSchema"]["properties"], "wrong tools")
    require(reply["id"] == 3 and "result" in reply, str(reply)[:500])
    return reply["result"]


def validate(paths):
    if not paths:
        return {}
    raw = subprocess.check_output(["node", str(HERE / "check_assets.cjs"), *map(str, paths)], timeout=120)
    obj = json.loads(raw)
    require(obj["version"] == VALIDATOR, "validator version mismatch")
    require(set(obj["results"]) == {p.name for p in paths}, "missing validation result")
    return obj["results"]


def measure(spec, source, root, launcher):
    images = verify_input(source, spec)
    result = call(source, root, launcher)
    require(sha256(source.read_bytes()).hexdigest() == spec["sha256"], "source changed")
    out = root / "out"
    paths = sorted(out.glob("*.glb"))
    assets = {p.name: sha256(p.read_bytes()).hexdigest() for p in paths}
    row = dict(**spec, images=images, assets=assets, route=None, blockers=[], faces=None,
               indexed_boundary=None, grouped_boundary=None, untangle="not_attempted",
               before_pairs=None, after_pairs=None, validation={})
    require(not result["isError"], repr(result)[:650])
    data = result["structuredContent"]
    report = json.loads((out / "report.json").read_bytes())
    for key in ("status", "input_sha256", "output_path", "render_path", "output_sha256",
                "render_sha256", "export_verified", "details"):
        require(report[key] == data[key], "MCP/report mismatch " + key)
    require(data["input_sha256"] == spec["sha256"] == report["source_sha256"], "source hash mismatch")
    pair = report["geometry_copy"]
    status = data["status"]
    require(status in {"ready", "needs_review", "failed"}, "unknown status")
    ready = status == "ready"
    require(ready == data["export_verified"] == bool(data["output_path"]) == bool(data["render_path"]),
            "unsafe handoff")
    for key in ("geometry", "render", "review_geometry", "review_render"):
        if pair.get(key + "_path"):
            file = out / (key.replace("_", "-") + ".glb")
            require(str(file) == pair[key + "_path"] and assets[file.name] == pair[key + "_sha256"],
                    "asset mismatch")
    u = pair["untangle"]
    seams = pair["seams"]["checked_pairs"]
    row.update(status=status, mcp_status=status, blockers=report["details"], faces=report["indexed"]["faces"],
               indexed_boundary=report["indexed"]["boundary"], grouped_boundary=report["positions"]["boundary"],
               seam_pairs=seams, untangle=u["status"], before_pairs=u.get("before_pairs"),
               after_pairs=u.get("after_pairs"), image_fixes=(pair["render"] or {}).get("image_types_fixed", 0))
    if u.get("metrics"):
        row["fidelity"] = u["metrics"]
    if ready:
        v = pair["verification"]
        c = v["self_intersections"]
        render = pair["render"]
        require(pair["status"] == v["status"] == "ready" and not pair["blockers"] and
                data["output_path"] == pair["geometry_path"] and data["render_path"] == pair["render_path"]
                and v["sha256"] == data["output_sha256"] and v["vertex_links"]["status"] == "pass" and
                pair["readback"]["oriented_corners_equal"] and render["texture_bytes_equal"] and
                render["render_indices_equal"] and render["materials_equal"] and
                (render["attributes_equal"] or render.get("non_position_attributes_equal")) and
                not render["image_mime_mismatches"], "bad pair readback")
        require(c["status"] == "pass" and c["search_complete"] and c["coverage"] == "complete_float"
                and c["violation_count"] == c["uncertain_pairs"] == 0
                and assets == {"geometry.glb": data["output_sha256"], "render.glb": data["render_sha256"]},
                "incomplete verification")
        require(u["status"] in ("not_needed", "repaired"), "unexpected solver state")
        if u["status"] == "repaired":
            require(u["metrics"]["passes"] and u["before_pairs"] > 0 and u["after_pairs"] == 0, "bad move")
            row["route"] = "untangle"
        else:
            row["route"] = "seam" if seams else "closed"
    else:
        require("geometry.glb" not in assets and not data["output_sha256"] and not data["render_sha256"],
                "unverified handoff")
    row["validation"] = validate(paths)
    if ready and any(x["errors"] or x["truncated"] for x in row["validation"].values()):
        row.update(status="format_review", route=None, blockers=["format_validation"])
    return row


def run_one(spec, directory, launcher, cached=None):
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    dest = directory / f"{spec['id']:03}.json"
    require(not dest.exists(), f"refusing to overwrite {dest}")
    with TemporaryDirectory(dir=directory) as tmp:
        root = Path(tmp)
        source = cached or (root / dest.with_suffix(".glb").name)
        if not cached:
            fetch(spec, source)
        row = measure(spec, source.resolve(), root, launcher)
        stage = root / "row.json"
        stage.write_text(json.dumps(row, sort_keys=True, allow_nan=False) + "\n", encoding="utf8")
        stage.replace(dest)
        return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--ids", type=int, nargs="+")
    parser.add_argument("--launcher", default="mesh-repair-mcp")
    args = parser.parse_args()
    rows = MANIFEST["rows"]
    if args.ids:
        require(all(0 <= i < len(rows) for i in args.ids), "input ID outside manifest")
        rows = [rows[i] for i in args.ids]
    require(len(set(r["id"] for r in rows)) == len(rows), "duplicate id")
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        tasks = {pool.submit(run_one, r, args.output, args.launcher): r["id"] for r in rows}
        errors = 0
        for job in as_completed(tasks):
            try:
                print(tasks[job], job.result()["status"], flush=True)
            except Exception as e:
                print(tasks[job], e, file=sys.stderr, flush=True)
                errors += 1
        if errors:
            raise SystemExit(f"{errors} incomplete requests")


if __name__ == "__main__":
    main()
