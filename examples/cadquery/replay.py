"""Run the bundled plate through CadQuery MCP and Mesh Repair MCP over stdio."""

import argparse
import asyncio
import hashlib
import json
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@asynccontextmanager
async def server(command, *args):
    params = StdioServerParameters(command=command, args=list(args))
    async with stdio_client(params) as streams:
        async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=120)) as client:
            info = await client.initialize()
            yield client, info.serverInfo.model_dump(exclude_none=True)


async def call(client, name, **arguments):
    reply = await client.call_tool(name, arguments)
    if reply.isError:
        raise RuntimeError(f"{name} failed: {reply.content}")
    return reply


async def replay(out):
    drawing = HERE.parent / "cad" / "plate.json"
    acceptance = json.loads(drawing.read_bytes())
    source = (HERE / "plate.py").read_text(encoding="utf-8")
    if source.count("\npitch = 40.08\n") != 1:
        raise ValueError("Use the unmodified plate.py for this two-revision replay.")
    out.mkdir(parents=True, exist_ok=False)
    trace = {"drawing_sha256": digest(drawing), "exports": []}
    async with (
        server("cadquery-mcp") as (cad, producer),
        server("mesh-repair-mcp", "--auto", "--project-dir", str(out),
               "--workspace", str(out / ".work")) as (checker, consumer),
    ):
        trace["servers"] = [producer, consumer]
        for name, verdict, pitch in [("offset", "failed", 40.08), ("nominal", "ready", 40.0)]:
            code = source.replace("\npitch = 40.08\n", f"\npitch = {pitch}\n")
            (out / f"{name}.py").write_text(code, encoding="utf-8")
            inspection = await call(cad, "inspect", code=code)
            (out / f"{name}.txt").write_text(inspection.content[0].text, encoding="utf-8")
            stl = out / f"{name}.stl"
            await call(cad, "export", code=code, filename=str(stl), format="STL")
            before = digest(stl)
            result = await call(checker, "mesh_check", input_path=str(stl), acceptance=acceptance)
            if before != digest(stl) or trace["drawing_sha256"] != digest(drawing):
                raise RuntimeError("STL or drawing changed during the check.")
            report = result.structuredContent
            path = out / f"{name}.json"
            path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
            holes = report["checks"]["holes"]
            measured = holes.get("measured_spacing")
            if not (
                report["status"] == verdict
                and not report["unknown_checks"]
                and report["failed_checks"] == (["holes"] if name == "offset" else [])
                and holes["spacing_status"] == ("fail" if name == "offset" else "pass")
                and len(holes["measurements"]) == 2
                and all(h["status"] == "pass" for h in holes["measurements"])
                and measured is not None and abs(measured - pitch) < 1e-4
            ):
                raise RuntimeError(f"Unexpected result. See {path}")
            trace["exports"].append({"file": stl.name, "sha256": before,
                                     "spacing_mm": measured, "status": verdict})
            print(f"{stl.name}: {measured:.2f} mm  {verdict}")
    (out / "trace.json").write_text(json.dumps(trace, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="New directory for the two exports")
    asyncio.run(replay(parser.parse_args().out.resolve()))
