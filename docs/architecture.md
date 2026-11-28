# Architecture

The CLI and the MCP server use the same repair code. A workspace can hold two kinds of session. Choose a preview session for an edit that needs an explicit accept or reject decision. Choose an advanced session for local topology edits, branches or verification against a geometric requirement.

| | Preview session | Advanced session |
| --- | --- | --- |
| Open a file or Blender object | `mesh_open`, `blender_open` | `mesh_session_open`, `blender_open_object` |
| Change a mesh | Propose `clean`, `compact` or `orient`, then accept or reject the candidate. | Apply a permitted operation or batch. Fork a branch to try another repair. |
| Stored under the server's workspace root | `workspace.sqlite3`. Blender sessions also pin the source scene in `blender-sources/`. | `advanced/`. Session manifests reference geometry snapshots, a shared action budget and an event history. |
| Revisit a decision | Undo restores the parent geometry in a new revision. | Restore a revision or compare two branches. Branches share the budget. |

Each session ID belongs to the workflow that created it. To move geometry between workflows, export a review copy and open it in the other workflow. Use a Blender scene when you need to retain object structure and supported attributes. [Client migration and workspace paths](migration.md)

## Follow a preview edit through the code

1. The [CLI and MCP server](../src/agentic_mesh/interfaces.py) take a file path or a named object. The [file reader](../src/agentic_mesh/io.py) loads triangle geometry. The [Blender adapter](../src/agentic_mesh/blender.py) reads a saved object's base mesh and records the scene's file hash.
2. The [geometry module](../src/agentic_mesh/geometry.py) inspects an immutable `Surface`. Each edit returns a new surface. The digest includes vertex and face order, so it can detect a change in indexing even when the shape looks the same.
3. The [workspace](../src/agentic_mesh/workspace.py) stores a proposal with its base revision. Acceptance checks that the revision is still current. The [file workflow](../src/agentic_mesh/workflow.py) applies the same review steps to cleanup and orientation and uses the file writer to check the saved geometry before publishing the export.

## Follow an advanced edit through the code

| Where | Responsibility |
| --- | --- |
| [Public name adapter](../src/agentic_mesh/advanced.py) and [tool registry](../src/mesh_repair_advanced/agent_tools.py) | Expose the advanced tools on the shared MCP server. The adapter maps two names already used by the preview workflow. |
| [Workspace manager](../src/mesh_repair_advanced/workspace.py) | Loads the requested version, manages branches and records the result of each edit. |
| [Repair session](../src/mesh_repair_advanced/core.py), [operations](../src/mesh_repair_advanced/operations.py) and [backends](../src/mesh_repair_advanced/backends) | Check policy and resource limits, run the operation and decide whether to keep the candidate. Each backend implements a different subset of operations. |
| [Element inventory](../src/mesh_repair_advanced/elements.py) and [localization](../src/mesh_repair_advanced/localization.py) | Identify faces, edges and boundary loops for a specific revision. |
| [Verification](../src/mesh_repair_advanced/verification.py) and [delivery checks](../src/mesh_repair_advanced/acceptance.py) | Measure the candidate against geometric requirements and record the search limits, tolerances and verdict. |
| [Blender runtime](../src/mesh_repair_advanced/runtime) and [object adapters](../src/mesh_repair_advanced/adapters) | Read assets, inspect objects and write scene copies. An optional live bridge connects to an interactive scene. |
| [Planner adapters](../src/mesh_repair_advanced/planners.py) and [agent loop](../src/mesh_repair_advanced/agent.py) | Run a bounded plan with rules or an external planner. An MCP client can also choose each step itself. |

The standard server exposes named tools with validated arguments. The optional `--allow-code-execution` flag also exposes a tool that runs supplied Python inside Blender with the current user's file access.
