# Recover a lost edit response

For advanced sessions, send an `operation_id` with `mesh_apply` or `mesh_apply_batch`. Save the ID and the request before sending it. Use 32 lowercase hexadecimal characters, for example `uuid.uuid4().hex` in Python. Pass the version you inspected as `expected_version`.

```json
{
  "name": "mesh_apply",
  "arguments": {
    "session_id": "1234567890abcdef1234567890abcdef",
    "operation": "clean",
    "expected_version": 0,
    "operation_id": "7e80dd904e5c430fbe91c94c3766c401"
  }
}
```

If the response is lost, reconnect to the same workspace and ask for the saved result.

```json
{
  "name": "mesh_operation_status",
  "arguments": {"operation_id": "7e80dd904e5c430fbe91c94c3766c401"}
}
```

| Status | Next step |
| --- | --- |
| `completed` | Read `result`. It contains the original response with its event, verdict and revision. A completed request can contain a rejected edit. |
| `pending` | Recheck the status and inspect the session. The worker reserved the ID and may still be running, or it may have stopped after consuming budget. A retry with the same ID will leave the reservation in place. |
| `unknown` | Check the workspace path. Retry the identical request with the same ID. This also handles an original worker that has yet to reserve the request. |

Repeating a completed request returns the original result even after the session has advanced. Reusing its ID with a different request, including a different expected version, raises an error. For an intentional new edit, inspect the session and generate a new ID. The server rejects a stale expected version before it reserves a new ID or spends budget.

## What survives a restart

The advanced workspace keeps receipts in `operations/`. The worker reserves its receipt before spending budget and stages the reply before it publishes the version. A lookup returns `completed` only when the saved reply points to a committed version marked with the same operation ID. Copy the entire workspace when moving these sessions.

The isolated worker and its nested Blender calls share a deadline. On POSIX a timeout stops the worker's process group, including headless Blender processes still in that group.

An operation sent to a live Blender window can finish after the client times out. Look up the live bridge's own `request_id` using `blender_live_result` before attempting another scene edit. The error contains the ID, sometimes under `details`.

## Recover a compact-tool failure

The Auto, CAD and Core workflows report common failures as structured MCP tool
errors. Read `structuredContent.error.code` and the accompanying `next_step`.
`retryable: true` means the same request can be retried after the stated wait;
`false` means an input, precondition or review must change first. It does not
authorize overwriting files, changing the drawing or bypassing delivery checks.

| Code | Meaning and next action |
| --- | --- |
| `input_not_found` | Confirm the local file and correct its path. Never create an empty placeholder mesh. |
| `invalid_arguments` | Check the tool's schema and correct the supplied fields. |
| `unknown_session` | Use an ID from the same server workspace. Reconnect to that workspace or reopen the source with an available tool. |
| `stale_version` | Read `details.expected_version` and `details.current_version`. Reinspect or compare before using the new version. A strict delivery error also supplies both `session_ids` for `mesh_compare`. |
| `output_exists` | Choose a fresh output path. The existing file was not replaced. |
| `delivery_needs_review` | Read `details.review_reasons`, `unknown_checks` and `checks`; keep delivery withheld while they remain unresolved. `details.stage` distinguishes the in-memory candidate from the saved STL readback. |
| `delivery_failed` | Inspect failed checks and repair or correct the CAD source before comparing again. |
| `workspace_busy` | Wait for the active operation and use bounded backoff. Do not delete the lock file. |
| `timeout` | The local worker was stopped. Reconnect and inspect current evidence and outputs before retrying: state may already have been committed. |
| `live_timeout` | The live scene operation has an indeterminate outcome. Query its `request_id` with `blender_live_result` before another edit. |

`mesh_deliver` has no review override and accepts no `accept_needs_review` or
`overwrite` argument. A review-only candidate stays withheld even if the agent
repeats the request. Core exposes only its five tools; recovery guidance must
not depend on a hidden advanced tool. Other failures retain their existing
codes and messages; these common categories are not an exhaustive taxonomy.

Run the [persistent stdio recovery cases](../benchmarks/tool_selection/README.md#recovery-regressions)
to reproduce rejected delivery, stale versions, output conflicts and reconnection.
