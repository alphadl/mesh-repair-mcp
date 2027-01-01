# Documentation

[Which file passed?](compatibility.md) · [Version compatibility](compatibility.md#upgrading-an-integration) · [First contribution](../CONTRIBUTING.md)

[Set up Auto](https://liamding.cc/mesh-repair-mcp/auto/) · [Explore the 3D comparisons](visual-guide.md) · [Check a CAD export](cad.md) · [中文入门](cad-zh.md)

To try Mesh Repair MCP on a small mesh, start with the [project README](../README.md). The [repair gallery](gallery.md) shows the defects and what changed in each case. The [examples directory](../examples/README.md) has the commands to reproduce them.

| I want to… | Read |
| --- | --- |
| Compare generated GLBs across 20 generators | [1,000-file benchmark](../benchmarks/glb1000/) · [Interactive per-file report](https://liamding.cc/mesh-repair-mcp/glb-1000/) |
| Repair crossings on textured copies | [Local shape limits and review paths](glb.md#repair-local-crossings) · [37-model replay](../benchmarks/generated/untangle.md) |
| Preserve GLB textures and reconstruct closed geometry | [Exact seam workflow](glb.md#recover-a-closed-geometry-copy) |
| Recover known missing faces from an approved solid | [Reference checks and restoration](auto.md#restore-known-missing-faces) |
| Check the saved mesh in a separate Blender process | [Blender import verification](blender-user-asset.md) |
| Find the right package for each file type | [Dependencies](dependencies.md) |
| Trace changed faces and vertex movement | [Face changes](face-changes.md) |
| Find a tool by its input and result | [Illustrated tool examples](tool-examples.md) |
| Inspect GLB boundaries and UV seams without welding | [Static GLB reports](glb.md) · [100 full files](https://liamding.cc/mesh-repair-mcp/verification/) |
| Compare search budgets and interpret incomplete results | [Self-intersection checks](intersections.md) |
| Evaluate saved artifacts, preservation and refusals | [Agent trials and scripted controls](agent-evaluation.md) |
| Check the same CAD drawing through three MCP clients | [Python SDK, smolagents and Google ADK](../examples/integrations/cad_acceptance/README.md) |
| See what passes, fails or needs review in a first run | [Blender, SolidCraft and ComfyUI examples](../examples/README.md#compare-three-workflows) |
| Try safe STL cleanup in a browser | [Local playground](https://liamding.cc/mesh-repair-mcp/playground/) |
| Turn a plate request into acceptance checks and retry an export | [Drawing plans and CAD correction](intent.md) |
| Reproduce the measurements | [30-case benchmark](benchmark.md) · [Two upstream export paths](agent-examples.md) |
| Repair a copy and get a visual report in one request | [Auto repair and sample reports](auto.md) |
| Install for my editor or desktop app | [Client setup and removal](clients.md) · [Auto and CAD plugins for Codex and Claude Code](plugins.md) · [Desktop extension](desktop.md) |
| Call a tool from an MCP client | [MCP tool reference](tools.md) for arguments, results and working examples |
| Choose an edit for a hole, seam, intersection or other defect | [Geometry operations](advanced-operations.md) for backend support, parameters and limits |
| Open a session and try a repair in Python | [Python API](api.md) |
| Check a candidate against my delivery requirements | [Delivery checks](delivery.md) |
| Compare UV charts or transfer attributes to a repaired object | [Blender attribute guide](attribute-audit.md) |
| Run a bounded repair plan with an external planner | [Planner decisions](planner-decisions.md) |
| Recover an edit after a timeout | [Edit recovery](operation-recovery.md) |
| Evaluate a collection of my own meshes | [Asset manifests](asset-evaluation.md) |

For the code layout and on-disk formats, see [Architecture](architecture.md). For an existing integration, see [Migrating a client](migration.md). Maintainers can reproduce the wheel and Blender checks with the [release guide](release.md).
