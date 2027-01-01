"""Exercise an installed wheel from outside the source tree."""

from importlib.metadata import distribution
from hashlib import sha256
import json
import runpy
from pathlib import Path
import subprocess
import sys
import tempfile

from agentic_mesh.io import load_mesh


def check_glb_handoff(root):
    """Run the installed package with only its base dependencies, including on a release dry run."""
    from agentic_mesh.glb_demo import textured_sample

    runner = Path(__file__).resolve().parents[1] / "skills/mesh-repair/scripts/repair.py"
    card = runpy.run_path(str(runner))
    for name, sample, status, code in (
        ("seam", textured_sample(seam=True), "ready", 0),
        ("crossing", textured_sample(crossing=True), "failed", 1),
        ("duplicate", textured_sample(), "needs_review", 3),
    ):
        source = root / (name + ".glb")
        source.write_bytes(sample)
        result = subprocess.run(
            [sys.executable, "-I", "-m", "agentic_mesh", "auto", str(source),
             "--geometry-copy", "--out-dir", str(root / name), "--json"],
            cwd=root, capture_output=True, timeout=30,
        )
        assert result.returncode == code, (name, result.stderr, result.stdout[:500])
        record = json.loads((root / name / "report.json").read_bytes())
        assert json.loads(result.stdout) == record and record["status"] == status
        assert source.read_bytes() == sample
        assert card["summary"](record)[0] == status
        page = (root / name / "report.html").read_text(encoding="utf-8")
        assert f"Auto · {status}" in page
        assert record["export_verified"] is (status == "ready")
        for k in ("output", "render"):
            if status == "ready":
                assert record["delivery_status"] == "needs_review"
                path = Path(record[k + "_path"])
                assert sha256(path.read_bytes()).hexdigest() == record[k + "_sha256"]
            else:
                assert record[k + "_path"] is None
    print("GLB source, pair, CLI, JSON, offline report and card verdicts verified.")


def main():
    release = distribution("mesh-repair-mcp")
    assert release.metadata["License-Expression"] == "MIT"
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
    # Verify the actual installed distribution, including every public mode.
    # This runs outside the checkout so an editable/source import cannot hide a
    # missing wheel file or an obsolete launcher default.
    from agentic_mesh.advanced import AUTO_TOOLS, CAD_TOOLS, CORE_TOOLS, GLB_TOOLS

    expected_modes = {"auto": AUTO_TOOLS, "cad": CAD_TOOLS, "core": CORE_TOOLS, "glb": GLB_TOOLS}
    for mode, names in expected_modes.items():
        assert {tool["name"] for tool in tool_catalog(**{mode: True})} == set(names)
    assert {
        "mesh_glb_audit",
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
        check_glb_handoff(Path(temp).resolve())
        for mode in ("auto", "cad", "core", "glb", "full"):
            probe = subprocess.run(
                [sys.executable, "-I", "-m", "agentic_mesh", "doctor", "--mcp",
                 "--mode", mode, "--launcher", "python"],
                cwd=temp, check=True, timeout=90, capture_output=True, text=True,
            )
            observed = json.loads(probe.stdout)
            assert observed["version"] == release.version, (mode, observed)
            expected = (expected_modes[mode] if mode in expected_modes else
                        {tool["name"] for tool in tool_catalog()})
            assert set(observed["tools"]) == set(expected), (mode, observed)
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
