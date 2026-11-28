# Migrate an existing client

Mesh Repair MCP 0.2.0 combines the public preview workflow with the advanced toolkit migrated from the available v0.3 source. Install this edition in its own virtual environment and point the client's server command at that environment. The `agentic-mesh`, `mesh-repair` and `mesh-repair-mcp` launchers are included.

## From the public v0.1.0 release

Use the same workspace path for `mesh-repair mcp --workspace ROOT`. The original ten tool names, preview session IDs, SQLite database and proposal/decision workflow carry forward. The unified server now also exposes advanced sessions under `ROOT/advanced`. The two session types have their own histories. Use the ID with the tool family that opened the session.

A preview session starts with `mesh_open` or `blender_open`. It uses `mesh_propose` and an explicit accept/reject decision. An advanced session starts with `mesh_session_open` or `blender_open_object`. It uses `mesh_apply` or `mesh_apply_batch`, branch/restore, independent verification and per-version review. To take preview geometry into advanced repair, export a reviewed file and open it in a new advanced session. Keep the source .blend when scene structure and attributes matter.

## From the advanced v0.3 toolkit

**Keep your old wire contract.** If your existing workspace is `/data/repair-sessions`, resume it in place with the following command. The path should contain the existing advanced session manifests and blobs.

```sh
mesh-repair advanced mcp --workspace /data/repair-sessions --blender /absolute/path/to/blender
```

This endpoint preserves all 30 default v0.3 tool names and the optional trusted build tool. It also exposes delivery evidence, edit recovery and attribute inspection. For earlier CLI commands use the same prefix, for example `mesh-repair advanced inspect part.npz --backend numpy` or `mesh-repair advanced agent-tools`. The `advanced tools` command lists the smaller one-shot function interface. For all persistent tools use `advanced agent-tools`.

**Adopt the unified server.** To let old-name and new-name clients see the same advanced sessions, point the unified server at `ROOT` and the advanced-only server at `ROOT/advanced`. For example, assuming `/data/review/advanced` is the advanced workspace:

```sh
mesh-repair mcp-config --workspace /data/review --blender /absolute/path/to/blender
mesh-repair advanced mcp --workspace /data/review/advanced --blender /absolute/path/to/blender
```

Use the generated entry for the unified client. Use the second command as the advanced-only client's stdio launch command. If the old workspace lives elsewhere, it can stay there with the advanced-only entry point. To relocate it, stop writers, copy the entire workspace, keep the original as a backup and recheck referenced source asset paths. Preserving `sessions/` alone omits blobs and shared task state. Confirm existing IDs with `mesh_sessions_list`.

Two names are translated when an advanced client moves to the unified endpoint. All other advanced tool names retain their spelling and argument schema.

| Original advanced call | Unified endpoint | Original arguments retained |
| --- | --- | --- |
| `mesh_inspect` | `mesh_file_inspect` | `input_path`, optional `backend`. For an advanced session ID use `mesh_session_inspect`. |
| `mesh_export` | `mesh_session_export` | `session_id`, `output_path`, optional `expected_version`, `accept_needs_review` and `overwrite`. |

On the unified endpoint, `mesh_inspect` takes a **preview session ID**. Its `mesh_export` uses `output` and `accept_review`. For numeric edge or face selections, re-read the current version and fingerprint after an edit regardless of endpoint.

## Python, files and history

Use `from mesh_repair_advanced import MeshData, RepairPolicy, RepairSession` for the migrated SDK, including its advanced profiles, backends and operation parameters. Earlier imports such as `mesh_repair.agent_tools` can move to `mesh_repair_advanced.agent_tools`. For the public preview SDK use `agentic_mesh.Workspace`. The `mesh_repair` import remains available to callers of the public v0.1.0 migration adapter. See the [Python examples](api.md).

For direct compatibility with an entirely separate original installation, `MESH_REPAIR_LEGACY_PYTHON` forwards the `mesh-repair` and `mesh-repair-mcp` launchers to its absolute Python executable. Unset it to use the built-in 0.2.0 toolkit. The `agentic-mesh` command always launches this edition.

The advanced exchange adapter accepts geometry NPZ and, with the assets extra, GLB/glTF, STL, OBJ or PLY. Rich assets can lose attributes when flattened to geometry. Use Blender to preserve supported structure and channels, or pass `geometry_only` when that tradeoff is acceptable. The preview reader accepts stricter geometry-only inputs and writes OBJ, NPZ or mesh JSON. The two workflows' reports, digests and session histories have different contracts.

The source-level baseline for this migration is the complete v0.3 toolkit. Several capabilities described for later private candidates were implemented from their documented behavior, including fixed [delivery checks](delivery.md), [edit recovery](operation-recovery.md) and [local manifest evaluation](asset-evaluation.md). The original v0.4.x archive was unavailable. Clients depending on v0.4.x wire contracts, persisted state or exact geometric behavior should compare them against the original runtime before migrating.
