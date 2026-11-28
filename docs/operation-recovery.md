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
