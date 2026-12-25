# Examples

[Run the four-plate CAD demo](../docs/cad.md) · [Verify native CAD exports](integrations/README.md)

[Compare the MCP Python SDK, smolagents and Google ADK](integrations/cad_acceptance/README.md) on seven plate checks. Each client starts its own local server, keeps the drawing fixed and reopens the saved parts. The example needs no model or API key.

Run these from the repository root after installing the package with `python -m pip install .` in a virtual environment. Give each run a new output directory so you can compare it with an earlier run.

## Compare three workflows

Pick one example. Each starts with a known defect. Check the result against the original requirement before using the output.

| Workflow | What to try | What the evidence means |
| --- | --- | --- |
| [Blender over MCP](#patch-a-triangular-hole-in-blender) | Patch the one opening in a triangular shell. | Open edges drop from 3 to 0. The reopened geometry matches the edited revision. The export is still a review copy. |
| [SolidCraft exports](solidcraft/README.md#try-the-editable-plate) | Check the two saved STLs against the same drawing. The desktop viewer works without SolidCraft. | Both centers pass individually. Spacing of 40.08 mm exceeds the 40.05 mm upper limit by 0.03 mm (`failed`). The corrected 40.00 mm export is `ready`. |
| [ComfyUI nodes](https://github.com/alphadl/ComfyUI-MeshRepair/tree/57c1037a01df1fd2a76f81548c606e18960cc7c8#workflow) | Load `templates/mesh_repair_demo.json` from node pack 0.1.1 with Mesh Repair MCP 0.7.x. Compare the two reports in `ComfyUI/output/meshrepair/`. | Removing the duplicate reduces 13 triangles to 12. The result changes from `failed` to `needs_review` because the surface comparison is sampled. The [Python demo](https://github.com/alphadl/ComfyUI-MeshRepair/tree/57c1037a01df1fd2a76f81548c606e18960cc7c8#run-the-geometry-demo-and-tests) also checks that Verified Mesh Gate blocks this result by default. |

For a workflow you tried, [share the application, version and outcome](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=integration.yml). A short description of where setup stopped is useful too. Omit private files and paths.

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

## Patch a triangular hole in Blender

Install the Python MCP client into the same environment and pass the path to your Blender executable. The script starts a local Full server for this run.

```sh
python -m pip install --prefer-binary 'mcp>=1.12,<2'
python examples/repair_triangular_hole.py mesh-run-hole --blender /absolute/path/to/blender
```

The generated `mesh-run-hole/report.json` records three open edges before the edit and zero afterward. The script compares the reopened file's geometry fingerprint with the revision that passed verification. It explicitly accepts a review copy for this fixture. Check `export.status` and `export.candidate_only` before interpreting a geometry pass as permission to deliver.

## Integrations

- [Repair the active object inside Blender](advanced/blender_repair.py) with the Python API, or [start a live bridge](advanced/start_live_bridge.py) for an MCP client.
- [External planner](advanced/external_planner.py) reads an observation from standard input and returns a review request as JSON.
- The [advanced MCP config](advanced/mcp_config.json) starts the server with its [original tool names](../docs/migration.md). Use `mesh-repair mcp-config --workspace mesh-run-workspace` to generate a config for the default server.
- [Benchmark fixtures](advanced/benchmark_cases.json) lists what each synthetic mesh exercises and the checks it must pass.
