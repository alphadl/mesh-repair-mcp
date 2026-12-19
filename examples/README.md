# Examples

[Run the four-plate CAD demo](../docs/cad.md) · [Verify native CAD exports](integrations/README.md)

Run these from the repository root after installing the package with `python -m pip install .` in a virtual environment. Give each run a new output directory so you can compare it with an earlier run.

## First repair

```sh
python examples/cases.py mesh-run-cases
```

Open `mesh-run-cases/evidence.json`. The cleanup takes a tetrahedron from five triangles to four by removing a repeated face, then corrects the winding. The second case contains a cavity. Its inner wall faces the opposite way by design, so the tool leaves it at version 0. Both cases run with the base install.

To include a Blender scene in the same report, run `python examples/cases.py mesh-run-scene --blender`. Open `mesh-run-scene/scene/review.blend` to compare the original object and the repaired copy, including their UV layer and two materials. Set `AGENTIC_MESH_BLENDER` to the Blender executable if needed.

## More repairs

| Example | Requirements | What to look at |
| --- | --- | --- |
| [Repair winding on a textured Avocado](../docs/gallery.md#recover-a-missing-looking-patch-on-a-textured-avocado) | Base install and the linked GLB | Compare the rendered cut face, then check the output file's hash against the undamaged source. |
| [Rebuild a collar, remove fragments and flatten a dent](../docs/gallery.md#reconnect-a-hollow-collar) | Blender to regenerate the cases | Open any of the [included OBJ pairs](meshes/repair-gallery) in your mesh viewer or inspect the measured changes in `manifest.json`. |
| [Patch a triangular hole over MCP](repair_triangular_hole.py) | Blender and the Python MCP client | Follow the client from inspecting a boundary loop to exporting the patched mesh and reopening it in a second session. |

To run the MCP example, install its client into the same environment and pass the path to your Blender executable.

```sh
python -m pip install --prefer-binary 'mcp>=1.12,<2'
python examples/repair_triangular_hole.py mesh-run-hole --blender /absolute/path/to/blender
```

The generated `mesh-run-hole/report.json` records three open edges before the edit and zero afterward. The script compares the reopened file's geometry fingerprint with the revision that passed verification.

## Integrations

- [Repair the active object inside Blender](advanced/blender_repair.py) with the Python API, or [start a live bridge](advanced/start_live_bridge.py) for an MCP client.
- [External planner](advanced/external_planner.py) reads an observation from standard input and returns a review request as JSON.
- The [advanced MCP config](advanced/mcp_config.json) starts the server with its [original tool names](../docs/migration.md). Use `mesh-repair mcp-config --workspace mesh-run-workspace` to generate a config for the default server.
- [Benchmark fixtures](advanced/benchmark_cases.json) lists what each synthetic mesh exercises and the checks it must pass.
