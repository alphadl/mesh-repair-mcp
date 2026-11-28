# Structured repair plans

Call `mesh_explore` with an advanced session ID and a list of structured decisions to try a plan without a model connection. A Python planner can instead implement `propose(observation)` and choose each decision from the current diagnostics, remaining actions and recent feedback. The default rule planner still works when `decisions` is omitted.

Here is a plan for a mesh with duplicate triangles. Supply the session ID returned by `mesh_session_open`. This plan needs four planner iterations and two geometry actions.

```json
{
  "session_id": "1234567890abcdef1234567890abcdef",
  "max_iterations": 4,
  "decisions": [
    {"action": "branch", "label": "clean-and-orient"},
    {"action": "apply_batch", "operations": [{"operation": "clean"}, {"operation": "orient"}]},
    {"action": "verify", "options": {"require_closed": true, "expected_components": 1}},
    {"action": "request_review", "reason": "Compare the repaired candidate with the input."}
  ]
}
```

| Decision | Effect |
| --- | --- |
| `inspect`, `observe` | Read diagnostics or render the current candidate. A run can request up to two observations. |
| `apply` | Try one permitted geometry operation using the version just inspected. |
| `apply_batch` | Use the existing transaction checks and charge the shared budget for its child operations. If the remaining budget is insufficient, the batch does not start. |
| `branch` | Continue exploration on a child at the observed version, or an explicitly supplied historical `version`. An optional `label` identifies the child. |
| `restore` | Set an earlier `version` of the active session as the starting point for subsequent decisions. Restoring retains the action history and budget. |
| `verify` | Use the independent verifier on the observed version. Accepts its existing `options` and an optional `reference` of `initial` or `none`. |
| `finish`, `request_review` | Stop the loop and return its actual geometry verdict and history. These decisions do not approve delivery or certify a repair. |

Inspect the returned `start_session_id` and `session_id`. After a branch, `session_id` identifies the active child to review or export. Verification feedback in the trajectory includes its session ID, revision, geometry fingerprint, coverage and checks. The independent verdict can pass while the session still needs review. An explicit branch or restore starts a new baseline for the loop's final candidate selection.

Every decision uses one of the caller's bounded `max_iterations`. With zero edit attempts left, supplied planners can still inspect, observe, verify, finish or request review. Creating more branches or restoring versions does not extend that budget. A verification call remains subject to its own search and sample limits. The planner cannot override the session policy, choose an unrelated session or expand the configured tool permissions.
