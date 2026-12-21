"""Run a real two-server SolidCraft → STL → drawing check. Python 3.10+."""

import argparse
import hashlib
import json
import subprocess
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@contextmanager
def connect(command):
    """Small blocking MCP client for this local replay, one request at a time."""
    proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            text=True, encoding="utf-8")
    request_id = 0

    def send(method, params, notify=False):
        nonlocal request_id
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notify:
            request_id += 1
            message["id"] = request_id
        proc.stdin.write(json.dumps(message) + "\n")
        proc.stdin.flush()
        if notify:
            return
        for line in proc.stdout:
            reply = json.loads(line)
            if "id" not in reply:
                continue
            if reply["id"] != request_id or "error" in reply:
                raise RuntimeError(f"{command[0]}: {reply}")
            return reply["result"]
        raise RuntimeError(f"{command[0]} stopped during {method}")

    def call(name, **args):
        result = send("tools/call", {"name": name, "arguments": args})
        if result.get("isError"):
            raise RuntimeError(f"{name}: {result['content']}")
        return result["structuredContent"]

    try:
        init = send("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                   "clientInfo": {"name": "plate-replay", "version": "1.0"}})
        if init["protocolVersion"] != "2025-06-18":
            raise RuntimeError("Unsupported MCP protocol")
        send("notifications/initialized", {}, notify=True)
        yield call, init["serverInfo"]
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdout.close()


def run(out, compact=False):
    # Never let a stale STL from an earlier replay satisfy this check.
    out.mkdir(parents=True, exist_ok=False)
    drawing = HERE.parent / "cad" / "plate.json"
    acceptance = json.loads(drawing.read_bytes())
    trace = {"drawing_sha256": digest(drawing), "exports": []}
    with connect(["solidcraft-cli", "mcp", "--headless", "--structured",
                  "--allow-path", str(out)]) as (cad, producer), connect(
        ["mesh-repair-mcp", "--auto", "--project-dir", str(out),
         "--workspace", str(out / ".work")]
    ) as (inspect, checker):
        trace["servers"] = [producer, checker]
        trace["tessellation"] = "compact" if compact else "default"
        cad("batch", **json.loads((HERE / "build.json").read_bytes()))
        for name, expected in [("offset", "failed"), ("nominal", "ready")]:
            if name == "nominal":
                target = acceptance["expected_hole_spacing"]["distance"]
                cad("call_command", id="parameters.change",
                    params={"name": "pitch", "expression": f"{target} mm"})
            cad("save", path=str(out / f"{name}.sc"))
            stl = out / f"{name}.stl"
            export_options = {"path": str(stl), "format": "stl"}
            if compact:
                export_options["flat_faces"] = "compact"
            cad("call_command", id="file.export",
                params=export_options)
            before = digest(stl)
            report = inspect("mesh_check", input_path=str(stl), acceptance=acceptance)
            if before != digest(stl) or trace["drawing_sha256"] != digest(drawing):
                raise RuntimeError("Input or drawing changed during the check")
            (out / f"{name}.json").write_text(json.dumps(report, indent=2) + "\n")
            holes = report["checks"]["holes"]
            spacing = holes.get("measured_spacing")
            if not (report["status"] == expected and not report["unknown_checks"]
                    and report["failed_checks"] == (["holes"] if name == "offset" else [])
                    and holes["spacing_status"] == ("fail" if name == "offset" else "pass")
                    and len(holes["measurements"]) == 2
                    and all(h["status"] == "pass" for h in holes["measurements"])
                    and abs(spacing - (40.08 if name == "offset" else 40.0)) < 1e-4):
                raise RuntimeError(f"Unexpected verdict. See {out / (name + '.json')}")
            trace["exports"].append({"file": stl.name, "sha256": before,
                                     "spacing_mm": spacing, "status": expected})
            print(f"{stl.name}: {spacing:.2f} mm  {expected}")
    (out / "trace.json").write_text(json.dumps(trace, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="New directory for this replay")
    parser.add_argument("--compact", action="store_true", help="Use compact flat faces")
    args = parser.parse_args()
    run(args.out.resolve(), args.compact)
