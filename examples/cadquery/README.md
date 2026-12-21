# Measure a CadQuery plate after STL export

[plate.py](plate.py) is an editable CQ-editor / CQGI model with two Ø5 mm
through-holes. The [drawing](../cad/plate.json) requires 40.00 ± 0.05 mm between
centers. Moving both holes out by 0.04 mm keeps each center within its own
tolerance. The resulting 40.08 mm spacing fails.

The CadQuery MCP `inspect` tool reports a 60 × 40 × 6 mm bounding box, one solid,
eight faces and a volume of 14,164.3806 mm³ for **both** revisions. The exported
STL contains the information needed to distinguish them.

| Model | X coordinates (mm) | Measured spacing (mm) | Individual centers | Drawing result |
| --- | --- | --- | --- | --- |
| offset.py | −20.04 and +20.04 | 40.08 | Both pass | `failed` |
| nominal.py | −20.00 and +20.00 | 40.00 | Both pass | `ready` |

## Run the two local MCP servers

Start at the repository root in an activated Python 3.12 virtual environment
with Git available. This installs the current checkout and the
[CadQuery community MCP server](https://github.com/CadQuery/cadquery-contrib/tree/60e7f79b410166c44b06373b1a42e135be370ef6/mcp-server)
at the tested revision. CadQuery executes Python locally. Review the model and
run only code you trust.

```sh
python -m pip install . "cadquery-mcp @ git+https://github.com/CadQuery/cadquery-contrib.git@60e7f79b410166c44b06373b1a42e135be370ef6#subdirectory=mcp-server"
python examples/cadquery/replay.py cadquery-run
```

Use a fresh output directory. No API key, LLM or GUI is required.
[replay.py](replay.py) calls `inspect` and `export` over stdio, then calls
`mesh_check` on the exact STL with a fixed drawing. After confirming the
spacing failure it changes only `pitch` to 40.0 and repeats the checks.
The script exits successfully only when both outcomes match the table.

Compare `offset.txt` and `nominal.txt` for the CAD inspections. The directory
also contains both Python models, STLs, JSON reports and a `trace.json` with
the server metadata and SHA-256 digests. The script checks that inspection
preserves the drawing and each exported STL.

## Use the check in an existing CadQuery project

For an existing model, use your usual export settings. The following command
uses the example drawing and the nominal export from the replay.

```sh
mesh-repair check cadquery-run/nominal.stl --contract examples/cad/plate.json --json
```

Replace both paths for your own part. Check the exporter succeeded before
reading the file. Only CLI exit 0 passes the requested checks. Exit 1 indicates
a failed check, 2 an error and 3 incomplete coverage. Keep the drawing fixed
when correcting a model. STL is unitless, so the drawing and exported mesh
must use matching coordinates and units. This example measures vertical
through-holes in a flat plate. Check clearance and other manufacturing
requirements separately.

Tested on macOS arm64 with CadQuery 2.8.0, cadquery-mcp 0.2.0, MCP Python SDK
1.30.0 and Mesh Repair MCP 0.6.0.
