# How a repair reaches an agent

The unified CLI and stdio server share one tool catalog. The ten preview tools use SQLite transactions for proposals and decisions. The advanced tools use versioned mesh snapshots, a shared action budget and backend-specific geometry operations. A client can choose the workflow that fits a particular object on the same connection.

```text
MCP client ── tools/list or tools/call ── unified server
                                         ├─ preview tools → SQLite workspace
                                         │                  └─ Surface → preview → decision → export
                                         └─ advanced tools → workspace/advanced
                                                            └─ snapshot → branch/edit → verify → export
                                                                             └─ NumPy / Blender / native
```

## Preview workflow

`agentic_mesh.geometry` defines an immutable `Surface` and pure inspection and transformation functions. The digest identifies ordered vertices and triangles. The workspace binds each proposal to a base revision. Acceptance checks that revision. Undo restores earlier geometry in a new revision and records the decision.

`agentic_mesh.workflow` implements the deterministic CLI repair. It inspects, chooses cleanup or orientation, records the decision and reopens the export. `agentic_mesh.blender` takes snapshots of named on-disk Blender objects. Writeback checks the source file hash and the supported attribute correspondence before saving the candidate in a separate scene. [Geometry](../src/agentic_mesh/geometry.py) · [Workspace](../src/agentic_mesh/workspace.py) · [File workflow](../src/agentic_mesh/workflow.py)

## Advanced workflow

| Responsibility | Code | Behavior |
| --- | --- | --- |
| Tool names and schemas | [Unified adapter](../src/agentic_mesh/advanced.py), [advanced registry](../src/mesh_repair_advanced/agent_tools.py) | Derives unified MCP schemas from the dispatcher's tool descriptors and maps two colliding names. |
| Operations and backends | [Operation registry](../src/mesh_repair_advanced/operations.py), [backend implementations](../src/mesh_repair_advanced/backends) | Validates parameters and exposes the subset supported by the actual kernel. The Blender backend includes surgery, remeshing and intersection cuts. |
| Geometry and policy | [Data types](../src/mesh_repair_advanced/models.py), [repair session](../src/mesh_repair_advanced/core.py) | Checks policy, resource budgets and geometry deltas. A single edit or batch can commit or roll back a candidate. |
| Persistence | [Workspace manager](../src/mesh_repair_advanced/workspace.py) | Saves manifests, geometry blobs, job budgets and audit events. Branch and restore preserve lineage. Version checks prevent stale selections from changing a newer candidate when callers supply the observed version. |
| Observation and validation | [Element inventory](../src/mesh_repair_advanced/elements.py), [localization](../src/mesh_repair_advanced/localization.py), [verification](../src/mesh_repair_advanced/verification.py) | Paginates mesh elements, locates candidate defect regions and independently measures requested geometric constraints with explicit budgets. |
| Blender scene and attributes | [Runtime](../src/mesh_repair_advanced/runtime), [object adapters](../src/mesh_repair_advanced/adapters) | Imports structured assets, inspects scene interactions, writes copies and transfers selected channels. A separately configured live bridge supports an interactive scene. |
| Planning | [Planner adapters](../src/mesh_repair_advanced/planners.py), [agent loop](../src/mesh_repair_advanced/agent.py) | Supports bounded rule-based or supplied plans and provider-neutral integrations. An MCP client can drive individual steps itself. |

## Session boundaries

The unified server puts the preview database directly under its workspace root and the advanced workspace in the `advanced/` subdirectory. Starting the advanced-only MCP server against that subdirectory exposes the same advanced records under their original tool names. A preview candidate ID addresses a proposed change, while an advanced version identifies a snapshot or an attempted action in a session's history. Use a reviewed exchange file or Blender scene when transferring geometry between the two workflows. [Migration examples](migration.md)

The normal tool catalog exposes fixed commands. Adding `--allow-code-execution` exposes one more advanced tool that executes trusted Blender Python under the current user's access. Standard tool calls, including the synthetic benchmark, require no model credentials.
