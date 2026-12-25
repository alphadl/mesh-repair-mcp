# Verify the CAD client trial

[Run the example](README.md#run-the-example) and inspect one fresh run
directory per adapter. The client must discover all four CAD tools. A passing
run has 33 tool calls across seven cases.

| Tool | Calls | Evidence |
| --- | ---: | --- |
| `mesh_check` | 10 | Seven inputs plus all three delivered STLs, reopened with their original contracts |
| `mesh_fix` | 7 | One candidate and a separate original session for each fixture |
| `mesh_compare` | 1 | The reversed-face original fails and its repaired candidate passes |
| `mesh_deliver` | 15 | Three deliveries, three overwrite refusals, one stale version, four withheld candidates and four rejected waivers |

## What counts as a pass

The host requires a `ready` verdict, all seven declared checks passing, and
empty failure, unknown and review lists. The deliberate invalid delivery
requests test server enforcement. A normal client should stop at the first
non-ready verdict.

- Compare each case's `contract_sha256` with its entry in
  `protected_file_sha256`. Only the incomplete check uses `limited-contract.json`.
  All original STL and drawing hashes must survive the run.
- For each delivery, the receipt must bind the candidate version and evidence
  ID. Its readback fingerprint must match a new check on the saved STL. The
  example records `output_sha256` and verifies the overwrite attempt leaves
  the file unchanged.
- The two kinds of delivery refusal are `delivery_failed` and
  `delivery_needs_review`. Attempts to add a review waiver must return
  `invalid_arguments`. A worker failure cannot count as an expected refusal.
- A successful MCP request can report a geometric failure. In `calls.jsonl`,
  both the MCP SDK and Google ADK expose `protocol_is_error`. The smolagents
  adapter returns only the structured payload, so that field is `null`.

## Compare the three clients

The [CAD delivery workflow](../../../.github/workflows/cad-acceptance.yml)
installs the checkout, runs all three clients in fresh directories and compares
the seven verdict pairs, input hashes and saved STL bytes. Its logs show
the dependency versions, outcomes and output hashes. Full traces stay on
the runner. [View workflow runs](https://github.com/alphadl/mesh-repair-mcp/actions/workflows/cad-acceptance.yml).
