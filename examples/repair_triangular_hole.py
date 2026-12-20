"""Run a real Blender repair through the default MCP server.

Install the project and the optional Python MCP client (mcp>=1.12,<2).
Use a new output directory on each run. No model API key is needed.
The two *-overlay.png files are matched mesh_observe renders of the same part.
"""

import argparse
import asyncio
import json
import os
from pathlib import Path
import shutil
import sys

import numpy as np
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run(directory: Path, blender: Path):
    blender = blender.expanduser().resolve(strict=True)
    directory = directory.resolve()
    directory.mkdir(parents=True, exist_ok=False)
    source = directory / "open-shell.npz"
    candidate = directory / "patched-shell.npz"
    # The missing triangle (0, 3, 2) faces the three-quarter camera.
    vertices = [[0, 0, 0], [0, 1, 0], [-1, 0, 0], [0, 0, 1]]
    triangles = [[0, 2, 1], [0, 1, 3], [1, 2, 3]]
    np.savez(source, vertices=vertices, faces=triangles)
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "agentic_mesh", "mcp", "--workspace", str(directory / "workspace")],
        env={**os.environ, "AGENTIC_MESH_BLENDER": str(blender)},
    )
    async with stdio_client(server) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(name, **arguments):
            response = await client.call_tool(name, arguments)
            if response.isError:
                raise RuntimeError(f"{name}: {response.content[0].text}")
            return response.structuredContent

        opened = await call(
            "mesh_session_open",
            input_path=str(source),
            backend="blender",
            profile="solid",
        )
        session = opened["session_id"]

        async def observe(version, name):
            result = await call(
                "mesh_observe",
                session_id=session,
                expected_version=version,
                views=["three_quarter"],
                resolution=384,
                samples=32,
                overlays=True,
            )
            image = result["images"][0]
            shutil.copyfile(image["path"], directory / name)
            return image["camera"], result["overlays"]["highlighted_polygon_count"]

        before = await call("mesh_session_inspect", session_id=session)
        original_view, marked_before = await observe(
            before["version"], "open-shell-overlay.png"
        )
        loops = await call(
            "mesh_elements",
            session_id=session,
            kind="boundary_loops",
            expected_version=0,
        )
        edit = await call(
            "mesh_apply",
            session_id=session,
            operation="fill_holes",
            parameters={"max_edges": 3},
            expected_version=before["version"],
        )
        after = await call("mesh_session_inspect", session_id=session)
        revision = after["version"]
        patched_view, marked_after = await observe(
            revision, "patched-shell-overlay.png"
        )
        if original_view != patched_view or (marked_before, marked_after) != (3, 0):
            raise RuntimeError(
                "Expected matched views with 3 then 0 highlighted faces."
            )
        checked = await call(
            "mesh_verify",
            session_id=session,
            expected_version=revision,
            options={"require_closed": True, "expected_components": 1},
        )
        # Approve a specifically inspected review copy of this known synthetic asset.
        if (
            loops["total"] != 1
            or edit["version"] != before["version"] + 1
            or before["diagnostics"]["boundary_edges"] != 3
            or after["diagnostics"]["boundary_edges"] != 0
            or checked["verification"]["status"] != "pass"
        ):
            raise RuntimeError("The fixture did not meet its stated geometry checks.")
        exported = await call(
            "mesh_session_export",
            session_id=session,
            expected_version=revision,
            accept_needs_review=True,
            output_path=str(candidate),
        )
        reopened = await call(
            "mesh_session_open",
            input_path=str(candidate),
            backend="blender",
            profile="solid",
        )
        inspected = await call(
            "mesh_session_inspect", session_id=reopened["session_id"]
        )
        if inspected["fingerprint"] != after["fingerprint"]:
            raise RuntimeError(
                "Reopened candidate differs from the inspected revision."
            )
        report = {
            "session_id": session,
            "accepted_version": revision,
            "boundary_edges_before": before["diagnostics"]["boundary_edges"],
            "boundary_edges_after": after["diagnostics"]["boundary_edges"],
            "faces_before": before["diagnostics"]["num_faces"],
            "faces_after": after["diagnostics"]["num_faces"],
            "highlighted_polygons_before": marked_before,
            "highlighted_polygons_after": marked_after,
            "verification": checked["verification"]["status"],
            "export": exported,
            "reopened_fingerprint": inspected["fingerprint"],
        }
        (directory / "report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--blender", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(asyncio.run(run(args.directory, args.blender)), indent=2))
