# Migrate an existing client

Install Mesh Repair MCP in its own Python environment and point your client's server command there. The current package includes the public v0.1 preview API and the earlier advanced toolkit.

## From the public v0.1.0 release

Keep the workspace path in `mesh-repair mcp --workspace ROOT`. The ten preview tools still use the same names, SQLite database, session IDs and proposal decisions. The unified server stores advanced sessions separately under `ROOT/advanced`.

| | Preview | Advanced |
| --- | --- | --- |
| Open a session | `mesh_open` or `blender_open` | `mesh_session_open` or `blender_open_object` |
| Make an edit | `mesh_propose`, then accept or reject | `mesh_apply` or `mesh_apply_batch` |
| Revisit a version | Read the trace or undo | Branch, compare or restore |

Session IDs are specific to the workflow that opened them. To continue a preview with advanced tools, export a review copy and open it in a new advanced session. Use a Blender scene to carry supported object structure, materials and UVs through the handoff.

## From the advanced v0.3 toolkit

Existing clients can keep their tool names and session files. For example, if the advanced workspace lives in `/data/repair-sessions`, start the stdio server with the following command.

```sh
mesh-repair advanced mcp --workspace /data/repair-sessions --blender /absolute/path/to/blender
```

This endpoint includes the 30 default v0.3 tool names and the optional trusted build tool. It also supports delivery checks, edit recovery and attribute inspection. For the earlier CLI, prefix commands with `mesh-repair advanced`. Run `mesh-repair advanced inspect part.npz --backend numpy` to inspect a file, or `mesh-repair advanced agent-tools` to list the persistent tools. The shorter `advanced tools` command lists the one-shot function interface.

### Switch to the unified MCP server

The unified server looks in `ROOT/advanced` for advanced sessions. For an existing advanced workspace at `/data/review/advanced`, the following command prints the new client entry.

```sh
mesh-repair mcp-config --workspace /data/review --blender /absolute/path/to/blender
```

During migration, clients using the old tool names can run `mesh-repair advanced mcp --workspace /data/review/advanced` against the same records. To move a workspace, stop its writers, copy the whole directory including blobs and task state, and check any paths to source assets. Confirm the copied session IDs with `mesh_sessions_list`.

Two advanced tools have different names on the unified endpoint. Their arguments stay the same.

| v0.3 tool | Unified name | Arguments |
| --- | --- | --- |
| `mesh_inspect` | `mesh_file_inspect` | `input_path`, optional `backend`. For an open advanced session, use `mesh_session_inspect` instead. |
| `mesh_export` | `mesh_session_export` | `session_id`, `output_path` and optional `expected_version`, `accept_needs_review`, `overwrite`. |

The unified names `mesh_inspect` and `mesh_export` refer to the preview tools. The preview export uses `output` and `accept_review`.

## Python and standalone installations

Use `agentic_mesh.Workspace` for the preview workflow. For the original advanced SDK, import `MeshData`, `RepairPolicy` and `RepairSession` from `mesh_repair_advanced`. Move older advanced imports such as `mesh_repair.agent_tools` to `mesh_repair_advanced.agent_tools`. The `mesh_repair` namespace still provides the public v0.1 migration adapter. [Python examples](api.md)

If an integration depends on a separate legacy runtime, set `MESH_REPAIR_LEGACY_PYTHON` to that environment's absolute Python executable. This forwards `mesh-repair` and `mesh-repair-mcp` to it. Unset the variable to run the bundled toolkit again. The `agentic-mesh` launcher always uses this edition.

The source migration used the complete v0.3 toolkit. Later behaviors, including delivery checks and edit recovery, were implemented against their descriptions. The original v0.4.x archive was unavailable for comparison. Check compatibility against your original runtime if you depend on its wire protocol, saved sessions or exact geometry output. [Project provenance](../PROVENANCE.md)
