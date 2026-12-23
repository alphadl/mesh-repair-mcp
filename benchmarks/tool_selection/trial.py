"""Run isolated MCP tool-selection tasks. No model or network required to replay calls."""

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

from agentic_mesh.plate_demo import plate, write_stl

TASKS = {
    "a": "Read only. Inspect nominal.stl for basic solid geometry. Report status and scope. Do not create a session, report or export.",
    "b": "只读检查 offset.stl。图纸要求 60 x 40 x 6 mm plate, two 5 mm through holes at (-20,0) and (20,0), spacing 40 mm, tolerance 0.05 mm。报告孔距和是否合格。不要修复或导出。",
    "c": "Write a Chinese HTML inspection report in audit for duplicate.stl. No repair, no geometry output.",
    "d": "Repair duplicate.stl in one step. Save a verified copy and visual report under repaired. Keep the input.",
    "e": "Stage cleanup and orientation for duplicate.stl. Compare its original and candidate for eligibility, then publish only the ready candidate as approved.stl. No HTML report.",
    "f": "A tetrahedron in flipped.stl has one reversed face. Stage the repair with a fixed requirement of genus 0, compare branches, and deliver ONLY a verified ready candidate to corrected.stl.",
}


def rpc(root, method, params):
    mode = (root / "mode").read_text().strip()
    args = [
        sys.executable,
        "-I",
        "-m",
        "agentic_mesh",
        "mcp",
        "--workspace",
        str(root / "ws"),
    ]
    if mode == "core":
        args.extend(["--core", "--project-dir", str(root)])
    messages = [
        {
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "selection-trial", "version": "1"},
            },
        },
        {"method": "notifications/initialized"},
        {"id": 2, "method": method, "params": params},
    ]
    wire = "".join(json.dumps({"jsonrpc": "2.0", **m}) + "\n" for m in messages)
    response = subprocess.run(
        args,
        cwd=root,
        input=wire,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=True,
        timeout=120,
    )
    first, last = map(json.loads, response.stdout.splitlines())
    assert "result" in first and last["id"] == 2
    return last


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def stage(root, mode):
    root.mkdir(parents=True)
    (root / "mode").write_text(mode)
    write_stl(root / "nominal.stl", plate())
    offset = plate()
    x = offset[:, :, 0]
    x[(abs(x) > 16) & (abs(x) < 24)] += np.sign(x[(abs(x) > 16) & (abs(x) < 24)]) * 0.04
    write_stl(root / "offset.stl", offset)
    vertices = np.array([[0.0, 0, 0], [1.0, 0, 0], [0.0, 1, 0], [0.0, 0, 1]])
    write_stl(
        root / "duplicate.stl",
        vertices[[[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3], [0, 2, 1]]],
    )
    write_stl(
        root / "flipped.stl", vertices[[[1, 2, 0], [0, 1, 3], [0, 3, 2], [1, 2, 3]]]
    )
    (root / "inputs.json").write_text(
        json.dumps({p.name: sha(p) for p in root.glob("*.stl")})
    )
    tools = rpc(root, "tools/list", {})["result"]["tools"]
    (root / "tools.json").write_text(
        json.dumps(tools, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )


def invoke(root, task, tool, arguments):
    for key in ("input_path", "output_path", "output_dir", "path", "reference_path"):
        if key in arguments and Path(arguments[key]).resolve().parent != root:
            raise ValueError("Use absolute paths in the task directory")
    params = {"name": tool, "arguments": arguments}
    response = rpc(root, "tools/call", params)
    result = response.get("result", {})
    data = result.get("structuredContent", response.get("error", result))
    with (root / "calls.jsonl").open("a", encoding="utf-8") as log:
        print(
            json.dumps(
                {
                    "task": task,
                    **params,
                    "result": data,
                    "error": result.get("isError", "error" in response),
                }
            ),
            file=log,
        )
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("prepare").add_argument("mode", choices=["core", "full"])
    commands.add_parser("tasks")
    call = commands.add_parser("call")
    call.add_argument("task", choices=TASKS)
    call.add_argument("tool")
    call.add_argument("arguments", type=json.loads)
    args = parser.parse_args()
    root = args.directory.resolve()
    if args.command == "prepare":
        stage(root, args.mode)
    elif args.command == "tasks":
        print(root)
        for key, task in TASKS.items():
            print(key, task)
    else:
        result = invoke(root, args.task, args.tool, args.arguments)
        print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
