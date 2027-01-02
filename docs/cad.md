# Check a CAD export

[Compare the four examples in your browser](https://liamding.cc/mesh-repair-mcp/) or
[download the demo and STL files](https://liamding.cc/mesh-repair-mcp/two-hole-plate-demo.zip).
The page shows recorded results. To check a new export, run the CLI locally.
For repair and a visual report in one step, see [Auto repair](auto.md).

Use a local STL path readable by the process running Mesh Repair MCP. All coordinates,
dimensions and tolerances must use the same units. STL does not encode a unit.
Choose a fresh demo directory. The generated plate is centered on X and Y and spans
Z = 0 to 6 mm.

```sh
python -m pip install mesh-repair-mcp==0.14.2
mesh-repair doctor
mesh-repair cad-demo --out plate-demo
mesh-repair check plate-demo/nominal.stl --contract plate-demo/plate.json --json
```

The demo succeeds when the four verdicts match the expected outcomes. Its
`report.json` contains the measurements. A standalone check returns its own
verdict. The next command should return exit code 1.

```sh
mesh-repair check plate-demo/offset.stl --contract plate-demo/plate.json --json
```

| Input | Expected result | Diagnostic |
| --- | --- | --- |
| nominal.stl | ready | Two Ø5 mm holes, centers 40 mm apart |
| missing.stl | failed | One through-hole missing |
| offset.stl | failed | Right hole shifted 0.5 mm, spacing 40.5 mm |
| undersized.stl | failed | Right hole diameter 4 mm |

The four fixtures isolate geometry checks. This is a small regression test.
It gives no estimate of success on other CAD designs or real printer settings.

## Check your own file

```sh
mesh-repair check part.stl --json
mesh-repair check part.stl --contract requirements.json --json
```

The default solid profile checks closure. Choose `--profile surface` for an
intentionally open surface. Dimensions, hole locations and design intent need
explicit requirements. Use `--reference original.stl` for requested deviation
checks. The file must be independent of the input, including hard links.
Both Check and Auto default to zero surface distance and zero normal deviation
when you supply a reference without either limit. Set just one limit to request
only that check. A sampled bound alone cannot clear the comparison. Check reads
the input without creating a session or writing a mesh.

| Exit | Status | Action |
| --- | --- | --- |
| 0 | ready | Declared geometry checks passed. Verify any other engineering requirements separately. |
| 1 | failed | Inspect `failed_checks`. Change the CAD source for a design mismatch, or try a guarded repair for a mesh defect. |
| 2 | error | Correct the path, format, dependency or contract. |
| 3 | needs_review | Inspect `unknown_checks`, `coverage` and `review_reasons`. Block unattended delivery. |

### Confirm the export unit

An STL stores numbers without a unit. A closed plate exported in metres is still
closed, so a check with no drawing returns `ready` for it. The example writes the
demo plate twice in a temporary directory. The second copy multiplies every
coordinate by 0.001, as a CAD export in metres would. Run it with the base
install.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from agentic_mesh.plate_demo import plate, write_stl
from mesh_repair_advanced.cad import mesh_check

drawing = {"expected_dimensions": [60, 40, 6], "dimension_tolerance": 0.05}
with TemporaryDirectory() as folder:
    for name, scale in (("plate-mm.stl", 1), ("plate-m.stl", 0.001)):
        path = Path(folder, name)
        write_stl(path, plate() * scale)
        bare = mesh_check(str(path))
        drawn = mesh_check(str(path), acceptance=drawing)
        extents = [round(v, 6) for v in drawn["checks"]["dimensions"]["actual"]]
        print(name, bare["status"], drawn["status"], drawn["failed_checks"], extents)
```

Expected output:

```text
plate-mm.stl ready ready [] [60.0, 40.0, 6.0]
plate-m.stl ready failed ['dimensions'] [0.06, 0.04, 0.006]
```

Without a drawing, both files are `ready`. With `expected_dimensions` of
`[60, 40, 6]` and `dimension_tolerance` of 0.05, only the millimetre file
passes. The metre file measures 0.06 x 0.04 x 0.006, a factor of 1,000 smaller,
so the `dimensions` check fails. Do not loosen the tolerance or rescale the file
to make it pass. Confirm the unit in the CAD export settings or the part's
documentation, then export again in the unit the drawing uses. Keep the
coordinates, dimensions and tolerances in one unit.

### Express the design requirements

Start with [plate.json](../examples/cad/plate.json). The same object works as a
CLI contract, MCP `acceptance`, `mesh_verify.options` and the geometry
`constraints` in a [manifest](asset-evaluation.md). Manifest budgets go in
`budget`. Session exports honor the original contract on [STL readback](delivery.md#stl-import-and-export).

- `expected_dimensions` checks the three extents of referenced vertices, aligned with X, Y and Z. `dimension_tolerance` is absolute.
- `expected_holes` declares the complete set of round vertical through-holes. Matching is one-to-one and independent of input order. Each tolerance bounds both the XY center distance and absolute diameter error. The default is 0.05 in input units.
- `expected_hole_spacing` checks the distance between exactly two centers independently of individual tolerances.
- For a coaxial pin, include both `pin_diameter` and `min_radial_clearance` in an expected hole. The pin is centered at the requested XY position. The gap uses the closest polygon edge and the pin radius. The fitted diameter alone can overestimate usable space. Clearance has its own minimum without an extra tolerance.

For example, the following entry in `expected_holes` requests a 4.5 mm pin
with at least 0.15 mm radial clearance at the drawing position.

```json
{"center":[-20,0],"diameter":5,"tolerance":0.05,"pin_diameter":4.5,"min_radial_clearance":0.15}
```

**Measurement limits.** Use a single closed, outward-wound flat plate with two
horizontal faces and matching straight vertical walls. Since 0.6.0, the
walls can have intermediate vertices at different heights. The checker traces
the full walls and compares the two contours, ignoring only exact straight
subdivisions. See the [SolidCraft replay](../examples/solidcraft/README.md).
The rim fit needs at least
12 samples with no angular gap above 36° and low radial residual. Blind holes,
counterbores, chamfers, tilted walls or poor sampling can return `unknown`.
For adaptive tessellation, `sampled_z_cylinders` reports nominal fits only.
The exterior contours must still match. Independently sampled bore rims must
identify exactly the same wall triangles from both ends. The lower fit and
`upper_rim` must match one drawing target, with the larger center and diameter
errors reported. With two holes, `lower_spacing` and `upper_spacing` record
both distances. The end farthest from the requested spacing determines
`measured_spacing` and the verdict. For two fitted rims, `cad_corrections` gives the
controlling `rim` and its value for each suggested edit. See the [Fine STL case](../examples/solidcraft/fine.md).
Every wall
vertex must lie within one part per million of its fitted radius. Each facet
normal must be within 10° of the inward radial direction at its three vertices.
Nonzero XY edge spans must exceed two parts per million of the radius. A request
for pin clearance disables that fallback. Independent checks, including
self-intersection coverage, still apply. The check covers the declared geometry. It cannot certify a complete
assembly, a manufacturing process, or the accuracy of the original CAD program.

## Use a local agent

[Choose your client](clients.md) for direct installation or install the
[Codex and Claude Code plugin](plugins.md) for a guided workflow.
For a manual setup, keep generated project paths in project settings.
When using one server across projects, pass absolute file paths and omit
`--project-dir`. A CAD server without a project directory rejects relative paths.

Run one configuration command from the directory containing your CAD files. Paste the output
into the client's corresponding local MCP settings, merging existing entries.
Use an absolute workspace outside the source tree for long-lived projects.

```sh
mesh-repair mcp-config --cad --workspace mesh-work --client claude
mesh-repair mcp-config --cad --workspace mesh-work --client cursor
mesh-repair mcp-config --cad --workspace mesh-work --client vscode
mesh-repair mcp-config --cad --workspace mesh-work --client codex
```

Codex receives TOML. The other clients receive JSON. Restart the client or
reconnect the server and look for four tools. For a command-based setup use
`mesh-repair-mcp --cad --workspace /absolute/path/to/mesh-work`. The server
and CAD exporter must have access to the same files. Leave trusted Python
execution disabled for this workflow.

Generated CAD configurations capture the current project directory.
Set `--project-dir` to override it. The workspace stores sessions separately.
Choose `--launcher uvx` to generate a version-pinned launcher that survives
eviction of the temporary Python environment. Regenerate old configurations.
When starting the server manually without a project, always use absolute file paths.
A relative filename may exist in several projects with different contents.

> Resolve the exported STL and plate.json to absolute paths in this project. Check the STL against plate.json. Read the file and pass the JSON object as acceptance. If a hole is misplaced, explain the measured error and correct the parameter in the CAD source. Export a new file and check again. Do not overwrite my original or infer design dimensions from the faulty mesh.

For a topology issue, call `mesh_fix` with the same requirements. The tool
keeps the baseline and tries cleanup and orientation on a separate branch.

Like Auto, `mesh_fix` checks that the indexed triangle surface is unchanged.
Reordering or reorienting triangles, removing repeated faces and discarding
unused vertices can preserve that surface exactly. The result reports
`exact_indexed_surface` as `true` for a proof, `false` for a discrepancy or
ambiguous seam, and `null` for a rejected batch without a proof. A proof
resolves only the sampled shape comparison. A misplaced bore still fails,
and an incomplete intersection check still requires review.

Use `mesh_compare` with the returned `session_ids`. Compare the edit and read
the candidate verdict. For a ready candidate, call `mesh_deliver` with its
`session_id`, reviewed `expected_version` and a new STL or NPZ path.
A review or failure blocks delivery. Correct misplaced holes in CAD source.
For object-level Blender editing or manual review use the [full tool set](tools.md).

## Use in CI

Install the package in a separate step. Commit a requirements file with your
CAD code. After the exporter succeeds, fail the job on any nonzero result.
Keep the JSON report as an artifact even on failure.

```yaml
- name: Check exported geometry
  run: mesh-repair check out/plate.stl --contract cad/plate.json --json > verdict.json
- name: Keep verification evidence
  if: always()
  uses: actions/upload-artifact@cf430e030ddbb5b0abf93d22962f4752f3646cd9
  with:
    name: cad-verdict
    path: verdict.json
```

Reports may contain local paths. Review them before sharing. See the
[build123d and OpenSCAD examples](../examples/integrations/README.md) for
checks immediately after export.
