"""Exercise an installed wheel from outside the source tree."""

from importlib.metadata import distribution
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from agentic_mesh.io import load_mesh


def main():
    release = distribution("mesh-repair-mcp")
    assert (
        release.version == "0.7.0" and release.metadata["License-Expression"] == "MIT"
    )
    manifest = json.loads(
        (Path(__file__).resolve().parents[1] / "server.json").read_text()
    )
    (package,) = manifest["packages"]
    assert manifest["version"] == package["version"] == release.version
    assert package["identifier"] == release.metadata["Name"]
    assert "mcp-name: " + manifest["name"] in release.read_text("METADATA")
    import agentic_mesh
    import mesh_repair_advanced
    from agentic_mesh.interfaces import tool_catalog

    assert (
        release.version == agentic_mesh.__version__ == mesh_repair_advanced.__version__
    )
    assert {
        "mesh_check",
        "mesh_auto_repair",
        "mesh_fix",
        "mesh_deliver",
        "mesh_session_open",
        "mesh_finalize",
        "mesh_operation_status",
        "blender_audit_attributes",
    } <= {item["name"] for item in tool_catalog()}
    assert any(ep.name == "mesh-repair-view" and ep.value == "mesh_repair.viewer:main"
               for ep in release.entry_points)
    assert {"LICENSE", "PROVENANCE.md"} <= {p.name for p in release.files}
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp) / "demo"
        run = subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "agentic_mesh",
                "demo",
                "--out-dir",
                str(directory),
            ],
            cwd=temp,
            check=True,
            capture_output=True,
            text=True,
        )
        report = json.loads(run.stdout)
        assert report["digest"] == load_mesh(report["output"]).digest
        config = subprocess.check_output(
            [
                sys.executable,
                "-I",
                "-m",
                "agentic_mesh",
                "mcp-config",
                "--workspace",
                report["workspace"],
            ],
            cwd=temp,
            text=True,
        )
        server = next(iter(json.loads(config)["mcpServers"].values()))
        requests = [
            {
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "release", "version": "1"},
                },
            },
            {"method": "notifications/initialized"},
            {
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "mesh_inspect",
                    "arguments": {"session_id": report["session_id"]},
                },
            },
        ]
        server_run = subprocess.run(
            [server["command"], *server["args"]],
            cwd=temp,
            check=True,
            timeout=30,
            input="".join(json.dumps({"jsonrpc": "2.0", **r}) + "\n" for r in requests),
            text=True,
            capture_output=True,
        )
        result = json.loads(server_run.stdout.splitlines()[-1])["result"]
        assert not result.get("isError")
        inspected = json.loads(result["content"][0]["text"])
        assert (
            inspected["status"] == report["status"]
            and inspected["digest"] == report["digest"]
        )
        advanced = subprocess.run(
            [
                sys.executable,
                "-I",
                "-m",
                "agentic_mesh",
                "advanced",
                "agent-request",
                "--workspace",
                str(Path(temp) / "advanced"),
            ],
            cwd=temp,
            check=True,
            text=True,
            capture_output=True,
            timeout=30,
            input=json.dumps(
                {"name": "mesh_capabilities", "arguments": {"backend": "numpy"}}
            ),
        )
        assert json.loads(advanced.stdout)["ok"]
    print(
        "Installed wheel, license, candidate export, MCP handoff and advanced tools verified."
    )


if __name__ == "__main__":
    main()
