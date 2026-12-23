"""Record actual native-client MCP calls without substituting an agent or adapter.

Configure this executable as the MCP server in a disposable test project. It
forwards bytes to the real server and records local traces for score.py. No
client is invoked and no model result is claimed by this program itself.
"""

import argparse
import json
from pathlib import Path
import subprocess
import sys
import threading
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Directory prepared by trial.py; traces contain local paths")
    args = parser.parse_args()
    root = args.directory.resolve(strict=True)
    mode = (root / "mode").read_text().strip()
    if mode not in {"core", "full"}:
        parser.error("Prepare a core or full trial directory first")
    command = [sys.executable, "-I", "-m", "agentic_mesh", "mcp",
               "--workspace", str(root / "ws")]
    if mode == "core":
        command += ["--core", "--project-dir", str(root)]
    pending, lock = {}, threading.Lock()
    # Raw traces contain local geometry metadata. Keep them local and explicit.
    with (root / "client-run.json").open("w", encoding="utf-8") as stream:
        json.dump({"kind": "native_client_proxy", "mode": mode,
                   "client_identity": "record the actual client/model/version separately",
                   "model_evaluated_by_proxy": False}, stream, indent=2)
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=sys.stderr, cwd=root)

    def to_server():
        try:
            for wire in sys.stdin.buffer:
                try:
                    message = json.loads(wire)
                    if message.get("method") == "tools/call" and "id" in message:
                        marker = root / "active-task"
                        task = marker.read_text().strip() if marker.is_file() else "unassigned"
                        params = message.get("params", {})
                        with lock:
                            pending[json.dumps(message["id"])] = {
                                "task": task, "name": params.get("name"),
                                "arguments": params.get("arguments", {}),
                                "started": time.perf_counter(),
                            }
                except (ValueError, OSError, AttributeError):
                    pass  # Forward unchanged; the server owns protocol validation.
                process.stdin.write(wire)
                process.stdin.flush()
        except BrokenPipeError:
            pass
        finally:
            process.stdin.close()

    writer = threading.Thread(target=to_server, daemon=True)
    writer.start()
    try:
        with (root / "calls.jsonl").open("a", encoding="utf-8") as log:
            for wire in process.stdout:
                try:
                    reply = json.loads(wire)
                    with lock:
                        call = pending.pop(json.dumps(reply.get("id")), None)
                    if call is not None:
                        elapsed = time.perf_counter() - call.pop("started")
                        result = reply.get("result", {})
                        data = result.get("structuredContent")
                        if data is None:
                            content = result.get("content", [])
                            data = json.loads(content[0]["text"]) if content and content[0].get("type") == "text" else {"error": reply.get("error", {})}
                        log.write(json.dumps({**call, "result": data,
                                              "error": result.get("isError", "error" in reply),
                                              "elapsed_seconds": elapsed}, ensure_ascii=False) + "\n")
                        log.flush()
                except (ValueError, KeyError, AttributeError):
                    pass
                sys.stdout.buffer.write(wire)
                sys.stdout.buffer.flush()
        return process.wait()
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=20)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        process.stdout.close()


if __name__ == "__main__":
    raise SystemExit(main())
