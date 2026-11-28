# Recover a lost edit response

Give an advanced `mesh_apply` or `mesh_apply_batch` request an `operation_id` before sending it. Generate a new UUID as 32 lowercase hex characters, for example with `uuid.uuid4().hex` in Python. Keep the ID and request arguments together. Also pass the last inspected `expected_version` to guard against another client changing the input revision.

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

After a timeout, dropped connection or server restart, call `mesh_operation_status` with that ID against the **same advanced workspace**. A workspace-wide ID identifies one request, including its session, method, arguments and requested revision.

| Status | What the client should do |
| --- | --- |
| `completed` | Read `result`. It is the original edit response including its event, geometry verdict and version. A completed request can contain a rejected edit. |
| `pending` | A worker reserved the request, but the expected version has no committed marker for this ID. The worker may still be running or may have exited after consuming budget. Recheck status and inspect the session. Pending operations are never re-executed automatically. |
| `unknown` | The workspace has no persisted reservation yet. Check the workspace path. Retrying the identical request with the same ID is safe even if the original worker is still waiting to start. |

Repeating a completed request with identical arguments returns its original result even if the session has advanced. Changing the payload, including the expected version, while reusing the ID raises an error. A new ID with a stale expected version is refused before reserving the ID or consuming budget. For an intentional new edit, re-inspect the session and use a fresh ID.

Receipts live in the advanced workspace's `operations/` directory. A receipt is reserved before an edit can spend budget. The result is staged before the session publishes its version with the matching operation ID. This lets a later worker distinguish a committed result from an interrupted attempt after process restart. Keep the entire workspace when moving sessions.

This edit receipt covers the two advanced geometry mutation tools. For the Blender live bridge use its own request ID and `blender_live_result`. A timed-out live call can still finish in the open scene. Read the `request_id` from the error (or its nested `details`) and look up the result before issuing another edit.

The standard isolated MCP worker and its nested Blender calls share one absolute deadline, including time spent in earlier steps of the same call. On POSIX the outer supervisor terminates the worker's process group on timeout, including headless Blender descendants that remain in that group. The interactive Blender application belongs to the user and can finish an already-started live request. The process-group guarantee applies to POSIX. Compatibility with the v0.4.x wire contract remains unverified.
