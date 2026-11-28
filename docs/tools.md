# Agent tools

Run `mesh-repair tools` to inspect the JSON Schema for every callable tool. Clients connected over MCP receive the same schemas from `tools/list`. The server uses the [MCP 2025-06-18 stdio protocol](https://modelcontextprotocol.io/specification/2025-06-18/basic/transports). Implementation details and tool calls run locally.

Generate a client configuration with `mesh-repair mcp-config --workspace /absolute/path/to/workspace`. The command prints the active interpreter path and arguments. For a CLI demo, use the `workspace` and `session_id` fields in its JSON report to resume the same review. Add the generated entry to the client's existing `mcpServers` settings.

| Family | Tool | Arguments | Effect |
| --- | --- | --- | --- |
| Inspection | `mesh_open` | `path` | Start a session from a supported geometry file and inspect version zero. |
| Inspection | `mesh_inspect` | `session_id` | Read the baseline, the latest committed diagnostics, its digest and the need for review. |
| Repair | `mesh_propose` | `session_id`, `action`, optional `expected_version` | Preview `compact`, `clean` or `orient`. Read the preview and admissibility before choosing a decision. |
| Review | `mesh_accept` | `session_id`, `candidate_id` | Commit an admissible proposal at its original base version. |
| Review | `mesh_reject` | `session_id`, `candidate_id` | Record rejection and retain the current mesh. |
| Review | `mesh_undo` | `session_id`, `expected_version` | Restore the previous geometry after checking the last version seen by the caller. |
| Review | `mesh_trace` | `session_id` | Read session events in chronological order. |
| Delivery | `mesh_export` | `session_id`, `output`, optional `accept_review`, `expected_version` | Export a single committed snapshot. A review-only candidate requires explicit acceptance. |
| Blender | `blender_open` | `blend_file`, `object_name` | Import a named object from a trusted local Blender scene and return its session. |
| Blender | `blender_copy` | `session_id`, `output`, optional `accept_review`, `geometry_only`, `expected_version` | Write a separate scene for a session created with `blender_open`. Setting `geometry_only` permits loss of attributes. |

## Reviewing a proposal

1. Call `mesh_inspect`. Record the session version and choose one measured defect to address.
2. Pass the inspected `version` as `expected_version` to `mesh_propose` and compare the preview with the current diagnostics. Use its candidate ID to accept or reject.
3. Reinspect the committed geometry after acceptance. A successful operation can still leave `status: "needs_review"` when an inspection is incomplete.
4. When you approve a revision for export, pass its `version` as `expected_version` to `mesh_export` or `blender_copy`. Keep the returned digest with the file. A `stale_version` error means another client changed the session. Inspect the current revision and renew approval before exporting. Omitting `expected_version` exports the latest revision at the time the server takes its snapshot.

MCP tool results contain the JSON payload in both `structuredContent` and the text content block. Clients should check `isError` before reading a payload. A successful tool call returns the requested data; the geometry verdict is the `status` field inside the inspection. Blender tools require an accessible Blender executable and operate on the local filesystem.
