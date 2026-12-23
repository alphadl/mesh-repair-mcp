"""Exercise real CAD acceptance and delivery through three MCP client adapters.

Usage:
    python cad_acceptance_demo.py --adapter mcp --out /tmp/cad-mcp-new
    python cad_acceptance_demo.py --adapter smolagents --out /tmp/cad-smol-new
    python cad_acceptance_demo.py --adapter adk --out /tmp/cad-adk-new

The output directory must not exist. This deterministic integration prototype
calls no language model. Fixtures use the published mesh-repair-mcp 0.6.0 demo
generator; verification and delivery run in a separate, real stdio MCP process.
"""

from __future__ import annotations

import argparse
import asyncio
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
import hashlib
from importlib.metadata import version
import json
from pathlib import Path
import sys


TOOLS = {"mesh_check", "mesh_fix", "mesh_compare", "mesh_deliver"}


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, data) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
        stream.write("\n")


def delivery_allowed(result: dict) -> bool:
    """Reject missing/unknown status and incomplete or contradictory evidence."""
    return (
        result.get("status") == "ready"
        and result.get("failed_checks") == []
        and result.get("unknown_checks") == []
        and result.get("review_reasons") == []
        and "error" not in result
    )


@dataclass
class Reply:
    data: dict
    # smolagents' structured adapter returns the payload, not the MCP envelope.
    protocol_is_error: bool | None

    @property
    def has_error(self) -> bool:
        return self.protocol_is_error is True or "error" in self.data


def envelope(raw: dict) -> Reply:
    data = raw.get("structuredContent")
    if data is None:
        text = next(item["text"] for item in raw["content"] if item["type"] == "text")
        data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(raw.get("isError"), bool):
        raise ValueError("MCP returned an unexpected result envelope")
    return Reply(data, raw["isError"])


@asynccontextmanager
async def connect(adapter: str, workspace: Path):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "agentic_mesh", "mcp", "--cad", "--workspace", str(workspace)],
    )
    if adapter == "mcp":
        async with AsyncExitStack() as stack:
            read, write = await stack.enter_async_context(stdio_client(params))
            client = await stack.enter_async_context(ClientSession(read, write))
            await client.initialize()
            names = {tool.name for tool in (await client.list_tools()).tools}

            async def call(name, arguments):
                return envelope((await client.call_tool(name, arguments)).model_dump(by_alias=True))

            yield names, call
    elif adapter == "smolagents":
        from smolagents import MCPClient

        with MCPClient(params, structured_output=True) as imported:
            tools = {tool.name: tool for tool in imported}

            async def call(name, arguments):
                data = await asyncio.to_thread(tools[name], **arguments)
                if not isinstance(data, dict):
                    raise ValueError("smolagents did not return structured content")
                return Reply(data, None)

            yield set(tools), call
    else:
        from google.adk.tools.mcp_tool import McpToolset
        from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams

        toolset = McpToolset(connection_params=StdioConnectionParams(server_params=params, timeout=120))
        try:
            tools = {tool.name: tool for tool in await toolset.get_tools()}

            async def call(name, arguments):
                # These local stdio tools have no auth, confirmation, or UI hooks.
                raw = await tools[name].run_async(args=arguments, tool_context=None)
                return envelope(raw)

            yield set(tools), call
        finally:
            await toolset.close()


def stage(root: Path):
    import numpy as np
    from agentic_mesh.plate_demo import CONTRACT, plate, write_stl

    # Freeze the full drawing before any check. A distinct low-budget contract
    # deliberately demonstrates an incomplete verdict; it is never a retry.
    contract = json.dumps(CONTRACT, sort_keys=True, separators=(",", ":"))
    limited = json.dumps(dict(CONTRACT, max_tests=1), sort_keys=True, separators=(",", ":"))
    (root / "contract.json").write_text(contract + "\n", encoding="utf-8")
    (root / "limited-contract.json").write_text(limited + "\n", encoding="utf-8")
    inputs = root / "inputs"
    inputs.mkdir()
    nominal = plate()
    reversed_face = nominal.copy()
    reversed_face[0] = reversed_face[0][::-1]
    fixtures = [
        ("nominal", nominal, contract, "ready", "ready"),
        ("reversed-face", reversed_face, contract, "failed", "ready"),
        ("duplicate-face", np.concatenate([nominal, nominal[:1]]), contract, "failed", "needs_review"),
        ("offset-bore", plate(dx=0.5), contract, "failed", "failed"),
        ("missing-bore", plate(missing=True), contract, "failed", "failed"),
        ("undersized-bore", plate(radius=2.0), contract, "failed", "failed"),
        ("incomplete-check", nominal, limited, "needs_review", "needs_review"),
    ]
    for name, triangles, _, _, _ in fixtures:
        write_stl(inputs / f"{name}.stl", triangles)
    return fixtures


async def run(adapter: str, root: Path) -> dict:
    fixtures = stage(root)
    protected = [*sorted((root / "inputs").glob("*.stl")), root / "contract.json", root / "limited-contract.json"]
    before = {str(path.relative_to(root)): digest(path.read_bytes()) for path in protected}
    output = root / "delivered"
    output.mkdir()
    report = {
        "adapter": adapter,
        "language_model_executed": False,
        "framework_agent_loop_executed": False,
        "fixture": "Synthetic 60 x 40 x 6 mm plate; two 5 mm through-bores, 40 mm apart",
        "versions": {name: version(name) for name in ["mesh-repair-mcp", "mcp", "numpy"]},
        "cases": [],
        "assertions": {},
    }
    if adapter != "mcp":
        report["versions"][adapter] = version("google-adk" if adapter == "adk" else adapter)
    with (root / "calls.jsonl").open("x", encoding="utf-8") as transcript:
        async with connect(adapter, root / "workspace") as (names, invoke):
            assert names == TOOLS, f"Unexpected --cad tool surface: {sorted(names)}"
            report["tools"] = sorted(names)

            async def call(name, **arguments):
                reply = await invoke(name, arguments)
                transcript.write(json.dumps({
                    "tool": name, "arguments": arguments,
                    "protocol_is_error": reply.protocol_is_error, "result": reply.data,
                }, sort_keys=True) + "\n")
                transcript.flush()
                return reply

            for name, _, frozen, expected_check, expected_fix in fixtures:
                source = root / "inputs" / f"{name}.stl"
                contract = json.loads(frozen)
                checked = await call("mesh_check", input_path=str(source), acceptance=contract)
                assert not checked.has_error, f"{name}: tool execution failed"
                assert checked.data["status"] == expected_check, (name, checked.data)
                if adapter != "smolagents":
                    assert checked.protocol_is_error is False
                fixed = await call("mesh_fix", input_path=str(source), acceptance=json.loads(frozen))
                assert not fixed.has_error, (name, fixed.data)
                assert fixed.data["status"] == expected_fix, (name, fixed.data)
                assert delivery_allowed(fixed.data) == (expected_fix == "ready")
                candidate = fixed.data
                destination = output / f"{name}.stl"
                args = {
                    "session_id": candidate["session_id"],
                    "expected_version": candidate["version"],
                    "output_path": str(destination),
                }
                case = {
                    "name": name, "contract_sha256": digest(frozen.encode()),
                    "check": checked.data, "fixed": candidate,
                    "check_protocol_is_error": checked.protocol_is_error,
                    "host_delivery_allowed": delivery_allowed(candidate),
                }
                if delivery_allowed(candidate):
                    receipt = await call("mesh_deliver", **args)
                    assert not receipt.has_error, receipt.data
                    assert destination.is_file()
                    rechecked = await call("mesh_check", input_path=str(destination), acceptance=json.loads(frozen))
                    assert not rechecked.has_error and delivery_allowed(rechecked.data)
                    assert receipt.data["evidence_id"] == candidate["evidence_id"]
                    assert receipt.data["readback"]["fingerprint"] == rechecked.data["fingerprint"]
                    case.update(delivered=True, receipt=receipt.data, readback=rechecked.data)
                    saved = digest(destination.read_bytes())
                    refused = await call("mesh_deliver", **args)
                    assert refused.has_error and digest(destination.read_bytes()) == saved
                    case["overwrite_refused"] = True
                    if name == "reversed-face":
                        stale_path = output / "stale-version.stl"
                        stale = await call("mesh_deliver", **(args | {"expected_version": 0, "output_path": str(stale_path)}))
                        assert candidate["version"] > 0 and stale.has_error and not stale_path.exists()
                        report["assertions"]["stale_version_refused"] = True
                        comparison = await call("mesh_compare", session_ids=candidate["session_ids"])
                        assert not comparison.has_error
                        compared = {item["session_id"]: item for item in comparison.data["candidates"]}
                        assert compared[candidate["session_id"]]["delivery_status"] == "ready"
                        assert compared[candidate["original_session_id"]]["delivery_status"] == "failed"
                        case["comparison"] = comparison.data
                else:
                    # Deliberate negative test of the server-side gate. The host
                    # would otherwise stop here, even when the MCP call succeeded.
                    refused = await call("mesh_deliver", **args)
                    assert refused.has_error and not destination.exists(), (name, refused.data)
                    waiver = await call("mesh_deliver", **args, accept_needs_review=True)
                    assert waiver.has_error and not destination.exists()
                    case.update(delivered=False, delivery_refusal=refused.data, waiver_refused=True)
                report["cases"].append(case)
                print(f"{adapter}: {name}: {expected_check} -> {expected_fix}; delivered={case['delivered']}", flush=True)

    after = {str(path.relative_to(root)): digest(path.read_bytes()) for path in protected}
    assert before == after, "Input mesh or drawing contract changed"
    assert {path.name for path in output.iterdir()} == {"nominal.stl", "reversed-face.stl"}
    offset = next(case for case in report["cases"] if case["name"] == "offset-bore")
    assert abs(offset["check"]["checks"]["holes"]["measured_spacing"] - 40.5) < 0.001
    report["assertions"].update(
        original_inputs_unchanged=True, original_contracts_unchanged=True,
        no_failed_or_incomplete_artifact_delivered=True,
        saved_outputs_rechecked=True, protocol_success_is_not_domain_acceptance=True,
    )
    report["protected_file_sha256"] = before
    report["result"] = "passed"
    write_json(root / "report.json", report)
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter", choices=("mcp", "smolagents", "adk"), default="mcp")
    parser.add_argument("--out", type=Path, required=True, help="New output directory (never overwritten)")
    args = parser.parse_args(argv)
    root = args.out.expanduser().resolve()
    try:
        root.mkdir(parents=True, exist_ok=False)
    except FileExistsError:
        parser.error(f"output directory already exists: {root}")
    try:
        report = asyncio.run(run(args.adapter, root))
    except (Exception, BaseExceptionGroup) as error:
        write_json(root / "failure.json", {"result": "failed", "error": str(error), "type": type(error).__name__})
        raise
    print(json.dumps({"result": report["result"], "report": str(root / "report.json")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
