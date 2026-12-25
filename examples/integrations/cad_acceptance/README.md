# Check a CAD delivery with three MCP clients

Would a client deliver a plate whose holes are 0.5 mm too far apart?
Run the same seven STL fixtures with the MCP Python SDK, Hugging Face
smolagents or Google ADK. Each client starts a local Mesh Repair MCP server
in CAD mode and calls its real tools. The example needs no language model,
API key or Blender installation.

The drawing specifies a 60 × 40 × 6 mm plate with two 5 mm through-bores
40 mm apart. The sample uses [synthetic plate meshes](../../../src/agentic_mesh/plate_demo.py)
and preserves the drawing throughout the trial. For a real CAD export, see
[checking an exported part](../README.md).

## Run the example

Use Python 3.12 in a fresh virtual environment. From the repository root,
install this checkout and the [optional client dependencies](requirements.txt).

```sh
python -m pip install . -r examples/integrations/cad_acceptance/requirements.txt
python -m unittest discover -s examples/integrations/cad_acceptance -p 'test_delivery_gate.py' -v
python examples/integrations/cad_acceptance/cad_acceptance_demo.py --adapter mcp --out trial/mcp
python examples/integrations/cad_acceptance/cad_acceptance_demo.py --adapter smolagents --out trial/smolagents
python examples/integrations/cad_acceptance/cad_acceptance_demo.py --adapter adk --out trial/adk
```

For just the SDK trial, install `python -m pip install . mcp==1.30.0` instead
and run the first adapter command. All commands use the same Python
environment for the client and server. Use a fresh output path for each run.
An existing destination is refused with exit code 2.

## Read the results

Open `report.json` in each run directory. Exit 0 means all seven outcomes
matched the expectations, including the required refusals. Only three files
belong in `delivered/`.

| Fixture | Before cleanup | After cleanup | Delivery |
| --- | --- | --- | --- |
| Nominal | `ready` | `ready` | Saved and reopened |
| Reversed face | `failed` | `ready` | Saved and reopened |
| Duplicate face | `failed` | `ready` | Saved and reopened |
| Offset bore | `failed` | `failed` | Withheld |
| Missing bore | `failed` | `failed` | Withheld |
| Undersized bore | `failed` | `failed` | Withheld |
| Incomplete check | `needs_review` | `needs_review` | Withheld |

The duplicate-face edit must prove that cleanup preserved the exact indexed
triangle surface. The client then verifies the saved STL against the original
drawing. The incomplete-check fixture starts with
a separate contract that limits the self-intersection search to one test.
A dimensional error requires a change to the CAD source and a new export.

Each run leaves the original inputs, the two drawing files, a local workspace
and `calls.jsonl` alongside the report. The trace contains local paths, tool
arguments, session identifiers and results. Keep it private. A failed run
can leave partial files and `failure.json`. Use the [validation guide](VALIDATION.md)
to interpret call counts and check delivery evidence.

This trial measures the behavior of the client adapters and the local server.
It does not evaluate model decisions, framework agent loops, appearance,
pin fit or manufacturability. See the [agent evaluation](../../../docs/agent-evaluation.md)
for independent artifact grading.
