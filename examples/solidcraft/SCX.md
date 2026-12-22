# Can a plate pass a volume check with its holes in the wrong places?

Move the two openings outward by 0.04 mm each. The plate keeps its volume and bounding box. Both centers stay within 0.05 mm of their targets, yet the distance between them grows to 40.08 mm. The drawing allows at most 40.05 mm.

This is a separate control for the [published scx benchmark criteria](https://github.com/tangency-labs/solidcraft/blob/6a0e7c23bcb2ac722e868d50070c0135e6f056e7/docs/scx-hybrid/README.md#L129-L135). It compares scoring rules on saved STL exports. It runs no agent or upstream grader and makes no change to the 23 original tasks or their scores.

## Run the control

Download [plate-replay.zip](https://raw.githubusercontent.com/alphadl/mesh-repair-mcp/0963f21651f2a7aa343eca941740aa54b5758280/solidcraft/plate-replay.zip) into the repository root. Leave it zipped. Use Python 3.10 or later with the standard library.

```sh
python3 examples/solidcraft/scx_control.py plate-replay.zip
```

The script checks the archive digest before reading it. It exits successfully when all four files reproduce the table, including the two expected spacing failures.

| SolidCraft export | Triangles | Volume (mm³) | Volume and bounds | Both openings individually | Pitch (mm) | Pitch check |
| --- | ---: | ---: | --- | --- | ---: | --- |
| Default, nominal | 2,870 | 14,165.348289 | Pass | Pass | 40.00 | Pass |
| Default, offset | 2,956 | 14,165.348330 | Pass | Pass | 40.08 | Fail |
| Compact, nominal | 340 | 14,165.348289 | Pass | Pass | 40.00 | Pass |
| Compact, offset | 340 | 14,165.348330 | Pass | Pass | 40.08 | Fail |

## How the two checks work

1. **Whole body.** [The task](scx_control.json) follows the [scx example layout](https://github.com/tangency-labs/solidcraft/blob/6a0e7c23bcb2ac722e868d50070c0135e6f056e7/docs/scx-hybrid/tasks/simple.json). Each fixture has one body, as recorded in its saved component check. The script sums signed tetrahedron volumes and checks the six coordinate limits. It applies the published tolerances of 0.1% for volume and 0.05 mm for each bound. The reference volume comes from the [sketch](build.json). Each inscribed 40-gon removes an area of `40 × 2.5² × sin(2π/40) / 2` mm² through all 6 mm of the plate.
2. **Features.** The script projects the inside walls into XY, excludes the flat caps and measures each symmetric 40-gon from its extrema. It checks each center and circumdiameter, then the center distance, against [one fixed drawing](../cad/plate.json). It compares its measurements with the independently fitted spacing in the archived Mesh Repair MCP 0.6.0 reports. The two measurements agree within 0.00001 mm on these exports.

The script assumes the orientation, symmetry, straight walls and single body of these four SolidCraft 0.68.0 fixtures. The two tessellations represent the same design pair. They do not establish a general error rate or printed fit. For new exports, [run both MCP servers](README.md#run-both-mcp-servers-locally).

A native CAD test could read the two inner loops on the plate's planar end face and compute their centers from exact opposite vertices. It should report a missing or ambiguous loop separately and keep the whole-body and spacing results visible. That would test design intent before export. The STL check tests the delivered file.
