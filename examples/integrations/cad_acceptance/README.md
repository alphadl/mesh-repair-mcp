# CAD acceptance through MCP, smolagents, and Google ADK

This deterministic example checks real STL meshes against a fixed drawing and
tests delivery gates through three existing MCP client adapters. It requires
neither Blender nor a language model. It is an integration prototype rather than
a completed conversational agent or cloud service.

The drawing is a 60 × 40 × 6 mm plate with two 5 mm through-bores, 40 mm apart.
Generated fixtures cover a nominal part, a reversed triangle, a duplicate
triangle, wrong bore spacing, a missing bore, an undersized bore, and deliberately
incomplete verification. The generator comes from the version-pinned package;
the real verifier runs in a separate local stdio MCP process.

## Setup

Use Python 3.12 and a fresh environment. From this directory:

```bash
uv venv .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

The requirements include both optional frameworks so that all three adapter runs
can be reproduced. They do not change the Mesh Repair MCP project's core
dependencies. The default SDK-only mode needs `mesh-repair-mcp`, `mcp`, and NumPy.

## Run

Choose new output directories; an existing directory is refused.

```bash
.venv/bin/python cad_acceptance_demo.py --adapter mcp --out output/mcp
.venv/bin/python cad_acceptance_demo.py --adapter smolagents --out output/smolagents
.venv/bin/python cad_acceptance_demo.py --adapter adk --out output/adk
.venv/bin/python -m unittest -v test_delivery_gate
```

Each integration run performs 32 real tool calls and writes inputs, immutable
drawing files, a local repair workspace, a JSON-lines call trace, `report.json`,
and only the permitted delivered files. Exit 0 means all expected positive and
negative cases passed; it does not mean every input was acceptable. Assertion or
execution failures stop the run; a reused output directory exits 2.

| Fixture | Before | After fix | Delivery |
| --- | --- | --- | --- |
| Nominal | `ready` | `ready` | Saved and reopened |
| Reversed face | `failed` | `ready` | Saved and reopened |
| Duplicate face | `failed` | `needs_review` | Refused |
| Offset bore | `failed` | `failed` | Refused |
| Missing bore | `failed` | `failed` | Refused |
| Undersized bore | `failed` | `failed` | Refused |
| Incomplete check | `needs_review` | `needs_review` | Refused |

The duplicate cleanup is accepted and its declared geometry checks pass, but
sampled shape-preservation coverage retains `needs_review`. That verdict is not
waived. The incomplete-check fixture has its own low-budget contract declared
before execution, rather than lowering a failing run's requirements.

## What the example teaches

- A successful MCP call can return `failed` or `needs_review` domain status.
- An accepted repair edit is not necessarily permission to deliver.
- Requirements stay fixed and the original STL bytes remain unchanged.
- The host checks verdicts and the server independently refuses invalid
  deliveries, stale versions, overwrites, and attempts to waive review.
- Every delivered STL is reopened and its fingerprint checked against its
  version-bound receipt.

The smolagents `MCPClient` adapter returns structured payloads without the full MCP
envelope, so `protocol_is_error` is recorded as `null` for that adapter. The SDK
and ADK adapters preserve the wire flag. Every adapter checks returned error data
and the domain verdict separately. Deliberately attempted bad deliveries are
negative tests; a normal host would stop at the non-ready verdict.

This example executes actual `MCPClient` and `McpToolset` tool objects. It does not
run a `CodeAgent`/ADK agent loop or call an LLM, and it makes no claims about model
success, costs, container deployment, or cloud compatibility. See `VALIDATION.md`
for the recorded environment and results.

The fixture is a static, textureless STL with straight bores. `ready` means the
declared geometry checks passed within the reported coverage. It does not certify
manufacturability, arbitrary feature preservation, UVs, materials, rigs, or pin
fit. Dimensional errors require correction in the CAD source; conservative mesh
cleanup does not redesign the part.
