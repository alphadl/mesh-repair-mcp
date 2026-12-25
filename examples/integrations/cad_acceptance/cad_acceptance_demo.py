"""Exercise real CAD acceptance and delivery through three MCP client adapters.

Usage:
    python cad_acceptance_demo.py --adapter mcp --out /tmp/cad-mcp-new
    python cad_acceptance_demo.py --adapter smolagents --out /tmp/cad-smol-new
    python cad_acceptance_demo.py --adapter adk --out /tmp/cad-adk-new

The output directory must not exist. This deterministic integration prototype
calls no language model. Fixtures come from the installed project. Verification and
delivery run in a separate local stdio MCP process.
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
PLATE_CHECKS = {"topology", "self_intersections", "closed", "components", "genus", "dimensions", "holes"}


def require(condition, message):
    """Keep the integration checks active even under python -O."""
    if not condition:
        raise ValueError(message)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, data) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def delivery_allowed(result: dict) -> bool:
    """Reject missing/unknown status and incomplete or contradictory evidence."""
    checks = result.get("checks")
    return (
        result.get("status") == "ready"
        and isinstance(checks, dict)
        and PLATE_CHECKS.issubset(checks)
        and all(isinstance(c, dict) and c.get("status") == "pass" for c in checks.values())
        and result.get("isError", False) is False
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


def require_refusal(reply: Reply, expected: str) -> None:
    """A failed worker or unrelated IO error cannot demonstrate a delivery gate."""
    error = reply.data.get("error")
    require(isinstance(error, dict) and error.get("code") == expected
            and reply.protocol_is_error is not False,
            f"Expected {expected}, got {error}")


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
        args=["-I", "-m", "agentic_mesh", "mcp", "--cad", "--workspace", str(workspace)],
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
    elif adapter == "adk":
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
    else:
        raise ValueError(f"Unknown adapter {adapter}")


def stage(root: Path):
    import numpy as np
    from agentic_mesh.plate_demo import CONTRACT, plate, write_stl

    # Freeze the full drawing before any check. A distinct low-budget contract
    # deliberately demonstrates an incomplete verdict; it is never a retry.
    contract = json.dumps(CONTRACT, sort_keys=True, separators=(",", ":"))
    limited = json.dumps(dict(CONTRACT, max_tests=1), sort_keys=True, separators=(",", ":"))
    for filename, content in (("contract.json", contract), ("limited-contract.json", limited)):
        with (root / filename).open("xb") as stream:
            stream.write(content.encode("utf-8"))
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
        "tool_calls": 0,
        "assertions": {},
    }
    if adapter != "mcp":
        report["versions"][adapter] = version("google-adk" if adapter == "adk" else adapter)
    with (root / "calls.jsonl").open("x", encoding="utf-8") as transcript:
        async with connect(adapter, root / "workspace") as (names, invoke):
            require(names == TOOLS, f"Unexpected --cad tool surface: {sorted(names)}")
            report["tools"] = sorted(names)

            async def call(name, **arguments):
                reply = await invoke(name, arguments)
                report["tool_calls"] += 1
                transcript.write(json.dumps({
                    "tool": name, "arguments": arguments,
                    "protocol_is_error": reply.protocol_is_error, "result": reply.data,
                }, sort_keys=True, allow_nan=False) + "\n")
                transcript.flush()
                return reply

            for name, _, frozen, expected_check, expected_fix in fixtures:
                source = root / "inputs" / f"{name}.stl"
                contract = json.loads(frozen)
                checked = await call("mesh_check", input_path=str(source), acceptance=contract)
                require(not checked.has_error and checked.data.get("status") == expected_check,
                        f"{name}: unexpected mesh_check result")
                fixed = await call("mesh_fix", input_path=str(source), acceptance=json.loads(frozen))
                candidate = fixed.data
                require(not fixed.has_error and candidate.get("status") == expected_fix,
                        f"{name}: unexpected mesh_fix result")
                allowed = delivery_allowed(candidate)
                require(allowed == (expected_fix == "ready"), f"{name}: contradictory delivery evidence")
                if name == "duplicate-face":
                    require(candidate["edit_status"] == "accepted" and candidate["review_reasons"]
                            and not candidate["failed_checks"] and not candidate["unknown_checks"],
                            "Duplicate cleanup must still require shape review")
                if name == "incomplete-check":
                    require("self_intersections" in candidate["unknown_checks"],
                            "The budget-limited check should be inconclusive")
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
                    "host_delivery_allowed": allowed,
                }
                if allowed:
                    receipt = await call("mesh_deliver", **args)
                    saved_result = receipt.data
                    require(not receipt.has_error and saved_result.get("status") == "ready"
                            and saved_result["candidate_only"] is False
                            and saved_result["version"] == candidate["version"]
                            and saved_result["evidence_id"] == candidate["evidence_id"]
                            and saved_result["readback"]["status"] == "ready"
                            and Path(saved_result["output_path"]) == destination
                            and destination.is_file() and not destination.is_symlink(),
                            f"{name}: invalid delivery receipt")
                    saved = digest(destination.read_bytes())
                    rechecked = await call("mesh_check", input_path=str(destination), acceptance=json.loads(frozen))
                    require(not rechecked.has_error and delivery_allowed(rechecked.data)
                            and saved_result["readback"]["fingerprint"] == rechecked.data["fingerprint"],
                            f"{name}: saved-file verification failed")
                    case.update(delivered=True, receipt=saved_result, readback=rechecked.data, output_sha256=saved)
                    require_refusal(await call("mesh_deliver", **args), "output_exists")
                    require(digest(destination.read_bytes()) == saved, f"{name}: saved file was modified")
                    case["overwrite_refused"] = True
                    if name == "reversed-face":
                        stale_path = output / "stale-version.stl"
                        stale_args = args | {"expected_version": 0, "output_path": str(stale_path)}
                        require_refusal(await call("mesh_deliver", **stale_args), "stale_version")
                        require(candidate["version"] > 0 and not stale_path.exists(), "Stale delivery")
                        report["assertions"]["stale_version_refused"] = True
                        comparison = await call("mesh_compare", session_ids=candidate["session_ids"])
                        require(not comparison.has_error, "Comparison failed")
                        compared = {item["session_id"]: item for item in comparison.data["candidates"]}
                        require(compared[candidate["session_id"]]["delivery_status"] == "ready"
                                and compared[candidate["original_session_id"]]["delivery_status"] == "failed",
                                "Comparison lost the original or repaired verdict")
                        case["comparison"] = comparison.data
                else:
                    # Test the server gate separately. A normal host stops at this point.
                    refused = await call("mesh_deliver", **args)
                    code = "delivery_needs_review" if expected_fix == "needs_review" else "delivery_failed"
                    require_refusal(refused, code)
                    require(not destination.exists(), f"{name}: unexpected delivery")
                    waiver = await call("mesh_deliver", **args, accept_needs_review=True)
                    require_refusal(waiver, "invalid_arguments")
                    require(not destination.exists(), f"{name}: waiver wrote an output")
                    case.update(delivered=False, delivery_refusal=refused.data, waiver_refused=True)
                report["cases"].append(case)
                print(f"{adapter} {name} {expected_check} -> {expected_fix} delivered={case['delivered']}", flush=True)

    after = {str(path.relative_to(root)): digest(path.read_bytes()) for path in protected}
    require(before == after, "Input mesh or drawing contract changed")
    require(report["tool_calls"] == 32, "Unexpected number of tool calls")
    require({path.name for path in output.iterdir()} == {"nominal.stl", "reversed-face.stl"},
            "Unexpected delivery files")
    offset = next(case for case in report["cases"] if case["name"] == "offset-bore")
    require(abs(offset["check"]["checks"]["holes"]["measured_spacing"] - 40.5) < 0.001,
            "Unexpected bore spacing")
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
    root = args.out.expanduser().absolute()
    try:
        root.mkdir(mode=0o700, parents=True, exist_ok=False)
        root = root.resolve(strict=True)
    except FileExistsError:
        parser.error(f"output directory already exists: {root}")
    try:
        report = asyncio.run(run(args.adapter, root))
    except Exception as error:
        write_json(root / "failure.json", {"result": "failed", "error": str(error), "type": type(error).__name__})
        raise
    print(json.dumps({"result": report["result"], "report": str(root / "report.json")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
