"""Exercise the installed Auto MCP over stdio on all 100 pinned GLBs."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from geometry_trial import digest, inputs, require, REV

HERE = Path(__file__).resolve().parent


def run(source, directory, expected, spec, launcher):
    idx = spec["id"]
    path = source / f"{idx:03}.glb"
    require(digest(path.read_bytes()) == spec["sha256"], f"input drift {idx}")
    root = directory / f"{idx:03}"
    root.mkdir()
    arguments = dict(input_path=path.name, output_dir=str(root / "out"),
                     untangle=True, fix_image_types=True)
    messages = [
        ("initialize", dict(protocolVersion="2025-06-18", capabilities={},
                            clientInfo=dict(name="auto-glb", version="1"))),
        ("notifications/initialized", {}),
        ("tools/list", {}),
        ("tools/call", dict(name="mesh_auto_repair", arguments=arguments)),
    ]
    requests = []
    for i, (method, params) in enumerate(messages):
        msg = dict(jsonrpc="2.0", method=method, params=params)
        if i != 1:
            msg["id"] = i
        requests.append(json.dumps(msg))
    raw = subprocess.run(
        [str(launcher), "--auto", "--project-dir", str(source), "--workspace", str(root / "ws")],
        input=("\n".join(requests) + "\n").encode(), stdout=subprocess.PIPE, check=True, timeout=180,
    )
    init, catalog, reply = map(json.loads, raw.stdout.splitlines())
    version = init["result"]["serverInfo"]["version"]
    tools = {item["name"]: item for item in catalog["result"]["tools"]}
    require(set(tools) == {"mesh_check", "mesh_auto_repair"}
            and "untangle" in tools["mesh_auto_repair"]["inputSchema"]["properties"], "wrong tools")
    result = reply["result"]
    require(not result["isError"], f"{idx} {str(result.get('structuredContent'))[:350]}")
    data = result["structuredContent"]
    report = json.loads((root / "out/report.json").read_bytes())
    for key in ("status", "output_path", "render_path", "export_verified", "input_sha256"):
        require(data[key] == report[key], f"{idx} MCP/report mismatch on {key}")
    require(data["input_sha256"] == spec["sha256"] == digest(path.read_bytes()), "input changed")
    pair = data["geometry_copy"]
    ready = data["status"] == "ready"
    require(ready == data["export_verified"] == bool(data["output_path"]) == bool(data["render_path"]),
            f"unsafe handoff {idx}")
    if ready:
        require(pair["status"] == "ready" and not pair["blockers"] and
                data["output_path"] == pair["geometry_path"] and data["render_path"] == pair["render_path"]
                and pair["verification"]["status"] == "ready" and pair["render"]["texture_bytes_equal"]
                and not pair["render"]["image_mime_mismatches"], f"unchecked delivery {idx}")
    assets = {p.name: digest(p.read_bytes()) for p in (root / "out").glob("*.glb")}
    if idx in expected:
        row = expected[idx]
        prefix = "review-" if row["status"] == "review" else ""
        require(assets == {prefix + k + ".glb": row[k + "_sha256"] for k in ("render", "geometry")}
                and data["status"] == ("needs_review" if prefix else "ready"), f"0.14.0 drift {idx}")
    elif ready:
        # The seam screen excluded meshes that were already closed. Do not
        # count their unchanged geometry as additional crossing repairs.
        require(spec["indexed"]["boundary"] == 0 and pair["untangle"]["status"] == "not_needed"
                and not data["risks"] and pair["render"]["attributes_equal"]
                and pair["seams"]["checked_pairs"] == 0, f"unexpected new repair {idx}")
    else:
        require(not any("geometry" in name for name in assets), f"unverified geometry {idx}")
    if ready:
        checks = pair["verification"]["self_intersections"]
        require(checks["status"] == "pass" and checks["search_complete"]
                and checks["coverage"] == "complete_float"
                and checks["uncertain_pairs"] == checks["violation_count"] == 0
                and assets == {"render.glb": data["render_sha256"], "geometry.glb": data["output_sha256"]},
                f"unverified output hashes or incomplete checks {idx}")
    print(f"{idx:03}", data["status"], flush=True, file=sys.stderr)
    return dict(id=idx, source_sha256=spec["sha256"], package=version, status=data["status"],
                blockers=pair["blockers"], assets=assets)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("originals", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--launcher", default="mesh-repair-mcp")
    p.add_argument("--jobs", default=1, type=int)
    args = p.parse_args()
    specs = inputs(HERE)
    baseline = json.loads((HERE / "untangle.json").read_bytes())
    expected = {row["id"]: row for row in baseline["rows"]}
    require(baseline["revision"] == REV and baseline["package"] == "0.14.0" and
            set(expected) == {s["id"] for s in specs if s["bucket"] == "screened"}, "wrong cohort")
    directory = args.out.resolve()
    directory.mkdir(parents=True)
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        rows = list(pool.map(lambda s: run(args.originals.resolve(), directory, expected, s, args.launcher), specs))
    results = dict(revision=REV, totals=dict(Counter(r["status"] for r in rows)), rows=rows)
    (directory / "ledger.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(results["totals"])


if __name__ == "__main__":
    main()
