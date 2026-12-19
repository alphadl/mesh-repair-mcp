---
pretty_name: Mesh Repair MCP two-hole plate fixtures
license: mit
size_categories:
  - n<1K
tags:
  - cad
  - stl
  - mesh-repair
  - synthetic
configs:
  - config_name: default
    data_files:
      - split: test
        path: cases.jsonl
---

# Four mounting plates, one drawing

These synthetic binary STLs exercise geometry and design checks in
[Mesh Repair MCP](https://github.com/alphadl/mesh-repair-mcp). The drawing
follows a mounting plate example in [build123d-mcp](https://github.com/pzfreo/build123d-mcp).
The included meshes come from the independent generator in
[`examples/cad_plate.py`](https://github.com/alphadl/mesh-repair-mcp/blob/main/examples/cad_plate.py).

All coordinates are in millimetres by convention. STL does not encode units.
The drawing specifies a 60 × 40 × 6 mm plate with two straight Ø5 mm bores
centred at (−20, 0) and (20, 0). The hole tolerances are 0.05 mm.

| Case | Change to the right bore | Expected delivery |
| --- | --- | --- |
| nominal | None | ready |
| missing | No bore | failed |
| offset | Centre moves 0.5 mm right | failed |
| undersized | Diameter reduced to 4 mm | failed |

The single test split in `cases.jsonl` has one row per STL. `id`, `stl` and
`sha256` identify each file. `expected` is the generator label, while `status`,
`closed`, `genus`, `hole_check`, `hole_count`, `right_x_mm`, `right_diameter_mm`
and `spacing_mm` come from the NumPy verifier. Missing measurements are null.
`plate.json` holds the shared contract. `report.json` records the full checks.
Read the labels separately from predictions if evaluating an agent.

These four cases are regression fixtures. They cannot estimate real-world
accuracy. Rim diameters are fitted from sampled vertices on two-plane
extrusions. They do not certify minimum physical clearances, manufacturing
tolerances, material strength or printer settings. See the
[build instructions](https://github.com/alphadl/mesh-repair-mcp/tree/main/examples/plate_demo)
to regenerate the files.
