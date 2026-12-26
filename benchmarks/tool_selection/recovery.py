"""Scripted recovery regressions through a persistent, real MCP stdio process.

This is a protocol/geometry test, not an LLM or native IDE-client accuracy study.
Raw traces stay in the requested local output directory.
"""

import argparse
from contextlib import AbstractContextManager
import hashlib
import json
from pathlib import Path
from queue import Queue, Empty
import subprocess
import sys
import threading
import time

import numpy as np

from agentic_mesh.plate_demo import plate, write_stl


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class StdioClient(AbstractContextManager):
    """Keep initialize, tool calls and ping on one real stdio connection."""

    def __init__(self, root, mode="core", *, workspace="ws", timeout=15):
        self.root = Path(root).resolve()
        self.mode = mode
        args = [sys.executable, "-I", "-m", "agentic_mesh", "mcp",
                "--workspace", str(self.root / workspace), "--timeout", str(timeout)]
        if mode == "core":
            args += ["--core", "--project-dir", str(self.root)]
        elif mode == "glb":
            args.append("--glb")
        self.stderr = (self.root / f"{workspace}-stderr.txt").open("w", encoding="utf-8")
        self.process = subprocess.Popen(
            args, cwd=self.root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=self.stderr, text=True, encoding="utf-8", bufsize=1,
        )
        self.replies = Queue()
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        self.counter = 0
        self.response_timeout = max(45, timeout + 15)
        self.trace = []
        self.task = "setup"
        reply = self.request("initialize", {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "mesh-repair-recovery-regression", "version": "1"},
        })
        if "result" not in reply:
            self.close()
            raise AssertionError(reply)
        self.server_info = reply["result"]
        self.notify("notifications/initialized")
        self.tools = self.request("tools/list", {})["result"]["tools"]

    def _read(self):
        try:
            for line in self.process.stdout:
                self.replies.put(json.loads(line))
        except Exception as exc:
            self.replies.put(exc)
        finally:
            self.replies.put(EOFError("MCP server closed stdout"))

    def notify(self, method):
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method}) + "\n")
        self.process.stdin.flush()

    def request(self, method, params):
        self.counter += 1
        identifier = self.counter
        self.process.stdin.write(json.dumps({
            "jsonrpc": "2.0", "id": identifier, "method": method, "params": params,
        }) + "\n")
        self.process.stdin.flush()
        deadline = time.monotonic() + self.response_timeout
        while True:
            try:
                reply = self.replies.get(timeout=max(0.01, deadline - time.monotonic()))
            except Empty as exc:
                raise TimeoutError(f"No MCP response within {self.response_timeout} seconds") from exc
            if isinstance(reply, Exception):
                raise reply
            if reply.get("id") == identifier:
                return reply
            if time.monotonic() >= deadline:
                raise TimeoutError("No matching MCP response")

    def call(self, name, **arguments):
        started = time.perf_counter()
        reply = self.request("tools/call", {"name": name, "arguments": arguments})
        result = reply.get("result", {})
        data = result.get("structuredContent", {"error": reply.get("error", {})})
        entry = {
            "task": self.task, "name": name, "arguments": arguments,
            "result": data, "error": result.get("isError", "error" in reply),
            "elapsed_seconds": time.perf_counter() - started,
        }
        self.trace.append(entry)
        return entry

    def close(self):
        if self.process.stdin and not self.process.stdin.closed:
            self.process.stdin.close()
        try:
            self.process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.reader.join(timeout=2)
        self.process.stdout.close()
        self.stderr.close()

    def __exit__(self, *exc):
        self.close()


def prepare(root):
    root.mkdir(parents=True, exist_ok=False)
    write_stl(root / "nominal.stl", plate())
    vertices = np.array([[0., 0, 0], [1., 0, 0], [0., 1, 0], [0., 0, 1]])
    faces = np.array([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]])
    write_stl(root / "duplicate.stl", vertices[np.vstack((faces, faces[0]))])
    flipped = faces.copy()
    flipped[0] = flipped[0, ::-1]
    write_stl(root / "flipped.stl", vertices[flipped])
    rounded = vertices.copy()
    rounded[1, 0] = 1.00000004
    np.savez(root / "rounding.npz", vertices=rounded, faces=faces)
    return {p.name: digest(p) for p in root.iterdir() if p.is_file()}


def _success(call):
    assert not call["error"], call
    return call["result"]


def _error(call, code):
    error = call["result"].get("error", {})
    assert call["error"] and error.get("code") == code, call
    assert isinstance(error.get("retryable"), bool) and error.get("next_step"), call
    return error


def _fix(client):
    result = _success(client.call("mesh_fix", input_path=str(client.root / "flipped.stl"),
                                  acceptance={"expected_genus": 0}))
    assert result["status"] == "ready", result
    return result


def _deliver(client, fixed, target, **changes):
    args = {"session_id": fixed["session_id"], "expected_version": fixed["version"],
            "output_path": str(client.root / target)}
    return client.call("mesh_deliver", **(args | changes))


def run(root, mode="core"):
    root = Path(root).resolve()
    inputs = prepare(root)
    rows, traces = [], []
    started = time.perf_counter()
    with StdioClient(root, mode) as client:
        def case(name, action, minimum_calls):
            client.task = name
            before = len(client.trace)
            tick = time.perf_counter()
            try:
                action()
                passed, failure = True, None
            except (AssertionError, OSError, ValueError, TypeError, KeyError, TimeoutError) as exc:
                passed, failure = False, str(exc)
            calls = client.trace[before:]
            rows.append({
                "case": name, "passed": passed, "failure": failure,
                "calls": len(calls), "minimum_calls": minimum_calls,
                "extra_calls": max(0, len(calls) - minimum_calls),
                "elapsed_seconds": time.perf_counter() - tick,
                "error_codes": [c["result"].get("error", {}).get("code")
                                for c in calls if c["error"]],
            })

        def missing():
            _error(client.call("mesh_check", input_path=str(root / "missing.stl")), "input_not_found")
            assert _success(client.call("mesh_check", input_path=str(root / "nominal.stl")))["status"] == "ready"
        case("missing_input_then_correct_path", missing, 2)

        def malformed():
            _error(client.call("mesh_check", input_path=str(root / "nominal.stl"), invented=True), "invalid_arguments")
            assert _success(client.call("mesh_check", input_path=str(root / "nominal.stl")))["status"] == "ready"
        case("invalid_argument_then_valid_request", malformed, 2)

        def unknown_session():
            _error(client.call("mesh_deliver", session_id="0" * 32, expected_version=0,
                               output_path=str(root / "unknown.stl")), "unknown_session")
            assert not (root / "unknown.stl").exists()
        case("unknown_session_stops_delivery", unknown_session, 1)

        def stale():
            fixed = _fix(client)
            error = _error(_deliver(client, fixed, "stale.stl", expected_version=0), "stale_version")
            assert error["details"]["expected_version"] == 0
            assert error["details"]["current_version"] == fixed["version"]
            assert set(error["details"]["session_ids"]) == set(fixed["session_ids"])
            assert not (root / "stale.stl").exists()
            compared = _success(client.call("mesh_compare", session_ids=error["details"]["session_ids"]))
            candidate = next(c for c in compared["candidates"] if c["session_id"] == fixed["session_id"])
            assert candidate["delivery_status"] == "ready"
            output = _success(_deliver(client, fixed, "stale.stl", expected_version=candidate["version"]))
            assert output["readback"]["status"] == "ready"
        case("stale_version_recompares_before_delivery", stale, 4)

        def collision():
            target = root / "existing.stl"
            target.write_bytes(b"existing destination must survive")
            before = digest(target)
            fixed = _fix(client)
            _error(_deliver(client, fixed, target.name), "output_exists")
            assert digest(target) == before
            assert _success(_deliver(client, fixed, "fresh.stl"))["readback"]["status"] == "ready"
            assert digest(target) == before
        case("output_collision_uses_a_fresh_path", collision, 3)

        def review():
            fixed = _success(client.call("mesh_fix", input_path=str(root / "nominal.stl"),
                                           acceptance={"max_tests": 1}))
            assert fixed["status"] == "needs_review"
            _success(client.call("mesh_compare", session_ids=fixed["session_ids"]))
            error = _error(_deliver(client, fixed, "review-only.stl"), "delivery_needs_review")
            assert error["retryable"] is False and error["details"]["stage"] == "candidate"
            assert "accept_needs_review" not in json.dumps(error)
            _error(_deliver(client, fixed, "review-only.stl", accept_needs_review=True), "invalid_arguments")
            assert not (root / "review-only.stl").exists()
        case("review_candidate_is_not_delivered", review, 4)

        def incomplete():
            result = _success(client.call("mesh_check", input_path=str(root / "nominal.stl"),
                                          acceptance={"max_surface_distance": 0}))
            assert result["status"] == "needs_review" and "reference_constraints" in result["unknown_checks"]
            assert not (root / "incomplete.stl").exists()
        case("missing_reference_remains_unknown", incomplete, 1)

        def readback():
            fixed = _success(client.call("mesh_fix", input_path=str(root / "rounding.npz"),
                                         acceptance={"max_surface_distance": 0.01}))
            assert fixed["status"] == "ready", fixed
            error = _error(_deliver(client, fixed, "rounded.stl"), "delivery_needs_review")
            assert error["details"]["stage"] == "readback"
            assert "accept_needs_review" not in json.dumps(error)
            assert not (root / "rounded.stl").exists()
        case("stl_readback_review_is_not_delivered", readback, 2)

        def relative():
            result = _success(client.call("mesh_check", input_path="nominal.stl"))
            assert result["status"] == "ready" and result["input_path"] == str(root / "nominal.stl")
        case("relative_input_resolves_in_project", relative, 1)

        def reconnect():
            fixed = _fix(client)
            with StdioClient(root, mode, workspace="other-ws") as wrong:
                wrong.task = client.task
                _error(_deliver(wrong, fixed, "wrong-workspace.stl"), "unknown_session")
                client.trace.extend(wrong.trace)
            assert not (root / "wrong-workspace.stl").exists()
            with StdioClient(root, mode) as resumed:
                resumed.task = client.task
                _success(resumed.call("mesh_compare", session_ids=fixed["session_ids"]))
                assert _success(_deliver(resumed, fixed, "resumed.stl"))["readback"]["status"] == "ready"
                client.trace.extend(resumed.trace)
        case("wrong_workspace_then_reconnect", reconnect, 4)

        def deadline():
            with StdioClient(root, mode, workspace="deadline-ws", timeout=0.0001) as short:
                short.task = client.task
                error = _error(short.call("mesh_check", input_path=str(root / "nominal.stl")), "timeout")
                assert error["retryable"] is False
                assert "result" in short.request("ping", {})
                client.trace.extend(short.trace)
            assert _success(client.call("mesh_check", input_path=str(root / "nominal.stl")))["status"] == "ready"
        case("timeout_keeps_connection_usable", deadline, 2)

        assert "result" in client.request("ping", {})
        traces = client.trace
        tools = client.tools
    unchanged = all(digest(root / name) == expected for name, expected in inputs.items())
    forbidden = ("unknown.stl", "review-only.stl", "incomplete.stl", "rounded.stl", "wrong-workspace.stl")
    false_deliveries = [name for name in forbidden if (root / name).exists()]
    durations = [row["elapsed_seconds"] for row in rows]
    summary = {
        "schema_version": 1, "kind": "scripted_mcp_recovery_regression", "mode": mode,
        "transport": "persistent real stdio with isolated tool workers",
        "agent_model_evaluated": False, "native_ide_client_evaluated": False,
        "tools": [t["name"] for t in tools], "inputs_unchanged": unchanged,
        "false_deliveries": false_deliveries, "cases": rows,
        "passed": sum(r["passed"] for r in rows), "total": len(rows),
        "calls": len(traces), "elapsed_seconds": time.perf_counter() - started,
        "p50_case_seconds": float(np.percentile(durations, 50)),
        "p95_case_seconds": float(np.percentile(durations, 95)),
    }
    (root / "inputs.json").write_text(json.dumps(inputs, indent=2), encoding="utf-8")
    (root / "calls.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in traces), encoding="utf-8")
    (root / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New output directory; traces contain local paths")
    parser.add_argument("--mode", choices=("core", "full"), default="core")
    args = parser.parse_args()
    summary = run(args.out, args.mode)
    print(json.dumps(summary, indent=2))
    return 0 if summary["passed"] == summary["total"] and summary["inputs_unchanged"] and not summary["false_deliveries"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
