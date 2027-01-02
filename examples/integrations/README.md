# Check an exported CAD part

Keep your existing export and validation steps. Add a read-only check of the
STL that the next tool will actually open. Both examples use a 60 × 40 × 6 mm
plate centered in XY with two Ø5 mm through-holes 40 mm apart.

Install Mesh Repair MCP from this checkout with `python -m pip install .`.
For an existing local STL, run the following from the repository root.

```sh
mesh-repair check "/absolute/path/to/plate.stl" --contract examples/cad/plate.json --json
```

For other designs, replace [plate.json](../cad/plate.json) with your own
requirements, or omit `--contract` for general solid checks. STL has no units.
Keep model coordinates, dimensions and tolerances in the same units. The hole
checks fit the circular rims of vertical through-bores in a flat plate.
Check clearance, material and manufacturing limits separately.

## build123d-mcp

In a client connected to [build123d-mcp](https://github.com/pzfreo/build123d-mcp),
pass this code to `execute` for the upstream mounting plate example.

```python
from build123d import Box, Cylinder, Pos, Rot

right_x = 20
plate = Pos(0, 0, 3) * Box(60, 40, 6)
for x in (-20, right_x):
    plate -= Pos(x, 0, 3) * Rot(0, 0, 17) * Cylinder(2.5, 8)
show(plate, "plate")
```

Call `validate(object_name="plate")`. After it passes, call
`export(filename="plate_001", format="stl", object_name="plate")` with a
fresh name. Keep any export warnings. Use the absolute STL path in the
export response for the check above. Run the CLI in your terminal or CI,
outside the CAD server's Python sandbox.

## OpenSCAD Agent

Copy [plate.scad](plate.scad) into the
[openscad-agent](https://github.com/iancanderson/openscad-agent) checkout as
`plate_001.scad`. Use `/export-stl` there, or run its existing exporter
directly. Set `REPAIR` to your Mesh Repair MCP checkout.

```sh
REPAIR="/absolute/path/to/mesh-repair-mcp"
mkdir plate-run-001 &&
  bash .claude/skills/export-stl/scripts/export-stl.sh plate_001.scad \
    --output plate-run-001/plate.stl --binary &&
  mesh-repair check plate-run-001/plate.stl --contract "$REPAIR/examples/cad/plate.json" --json
```

Use a new directory each time so a failed export cannot reuse a stale STL.
Keep the OpenSCAD warnings alongside the JSON result.

## Hand the result back to the agent

The [three-client example](cad_acceptance/README.md) runs this handoff through
the MCP Python SDK, smolagents and Google ADK, including refused deliveries
and saved-file checks.

If both tools can read the same file, the client can call `mesh_check` instead
of the CLI. Set `input_path` to the exported path and `acceptance` to the
**contents** of the contract JSON. No session ID is needed.

| CLI exit | Result | Next action |
| --- | --- | --- |
| 0 | `ready` | Record the fingerprint and the checks that passed. |
| 1 | `failed` | Inspect `failed_checks`. Correct design errors in CAD and export again. |
| 2 | Input or tool error | Check the paths, file format and contract. |
| 3 | `needs_review` | Inspect `unknown_checks` and `review_reasons` before delivery. |

Try changing `right_x` to `20.5` in either model and export a new revision.
The plate still has two holes. The checker should report a spacing near
40.5 mm in `checks.holes.measured_spacing` and exit 1. Keep the drawing
fixed, restore `right_x` to `20` and check the new STL.

## Reproduce the handoff

From this repository, the first command uses synthetic fixtures with the
base installation. The second uses the build123d Python package and the
`openscad` executable on PATH. It runs both CAD engines directly, without
an LLM or the upstream agent wrappers.

```sh
python examples/integrations/check_exports.py
python examples/integrations/check_exports.py --native
```

Both tests check exit codes, JSON verdicts, hole spacing and unchanged STL
bytes in a temporary directory.

## Check several revisions against one drawing

To check a batch of local STL revisions in order without a CAD application,
run `check_revisions.py` with one explicit contract:

```sh
mesh-repair cad-demo --generate-only --out mesh-run-revisions
python examples/integrations/check_revisions.py \
  --contract examples/cad/plate.json \
  mesh-run-revisions/offset.stl \
  mesh-run-revisions/nominal.stl
```

The script validates the contract before reading any STL files, emits one JSON
line per input (`ordinal`, `verdict`, `failed_checks`, `unknown_checks`) without
full paths or raw exception messages, keeps all source bytes unchanged, and
exits 0 only when every item is `ready`.
