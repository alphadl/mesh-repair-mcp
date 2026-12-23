# Recorded validation

Validated locally on 2026-12-24 (Asia/Shanghai) with Python 3.12.16, Mesh Repair MCP 0.6.0,
MCP Python SDK 1.30.0, NumPy 2.5.5, smolagents 1.26.1, mcpadapt 0.1.20, and
Google ADK 2.17.1. Tests used published packages rather than an editable copy of
the server source. All artifacts were written to new isolated work directories.

| Run | Real tool calls | Cases | Outcome |
| --- | --- | --- | --- |
| MCP Python SDK | 32 | 7 | Passed |
| smolagents `MCPClient` | 32 | 7 | Passed |
| Google ADK `McpToolset` | 32 | 7 | Passed |
| Host gate/path unit tests | — | 3 | Passed |

Each adapter produced the same domain outcomes:

- Nominal: `ready` → `ready`; saved and reopened successfully.
- Reversed face: `failed` → `ready`; saved and reopened successfully.
- Duplicate face: `failed` → `needs_review`; delivery refused.
- Offset, missing, undersized bore: `failed` → `failed`; delivery refused.
- Separate incomplete-budget case: `needs_review` → `needs_review`; delivery refused.

The offset case measured approximately 40.5000001 mm bore spacing against the
unchanged 40 mm requirement. Duplicate-face cleanup had `edit_status: accepted`
and no failed/unknown checks but retained a review reason for sampled preservation
coverage. No acceptance requirement was relaxed to make either case deliverable.

The integration assertions verified input and contract immutability, exact
allowed delivery filenames, saved-file readback/fingerprint correspondence,
stale-version rejection, overwrite refusal, and rejection of failed/incomplete
candidates and attempted review waivers. SDK and ADK results confirmed that a
geometry failure can have MCP `isError: false`; smolagents exposes the structured
payload instead of that envelope flag.

The three unit tests exercise insufficient or contradictory acceptance evidence,
accepted edits whose verdict is not ready, and refusal to reuse an output
directory without touching an existing sentinel file. The geometry and MCP
integration tests do not mock geometric results.

No language-model request, framework agent loop, model-based planning evaluation,
serving Docker image, cloud deployment, authentication flow, or model-cost
measurement was performed. Runtime reports and local workspaces are not committed;
rerun the documented commands to generate fresh evidence.
