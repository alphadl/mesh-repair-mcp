# SolidCraft Fine STL → Mesh Repair → DFM

A 60 × 32 × 4 mm test plate has two Ø8 mm through holes at (15, 16) and
(45, 16). One bore has 133 vertices at the bottom and 132 at the top.
Both openings describe the same nominal cylinder. Requiring identical sample
positions sent the plate to review in 0.11.0.

[Download the original Fine STL](https://liamding.cc/mesh-repair-mcp/cases/solidcraft-fine.stl) ·
[Measurements and SHA-256 digests](https://liamding.cc/mesh-repair-mcp/cases/solidcraft-fine.json)

## What ran on 30 December 2026

1. Vidimus SolidCraft 0.63.0 exported 12,052 triangles. On a copy, we duplicated
   triangle 0 at index 12,052 and reversed triangle 6,026 (zero-based).
   The damaged plate had three non-manifold edges and inconsistent winding.
2. With the complete drawing, Vidimus Mesh Repair 0.11.0 returned
   `needs_review` for the unmatched contours and withheld the export.
   In a separate geometry-only diagnostic for the bores, the hosted worker
   cleaned and oriented a copy with the solid, size, component and genus
   checks enabled. Its full drawing recheck still required review.
3. The **local 0.11.1 MCP** repaired the identical damaged input against the
   full drawing and the original STL as an exact reference. It removed one
   duplicate, reversed one triangle and moved no vertices. On readback the
   oriented triangles matched the reference exactly. Both ends passed the
   30.00 ± 0.05 mm spacing and Ø8.00 ± 0.05 mm checks. Changing only the
   spacing to 30.50 mm, one diameter to 8.50 mm or one center by 0.10 mm
   failed the holes check. A request for pin clearance stayed unresolved.
4. The local and hosted copies had identical SHA-256 digests. We supplied
   the hosted copy directly to Vidimus DFM with `expected_mesh_sha256`.
   The drawing verdict came from the patched local MCP. This run does not
   establish that the hosted worker has been upgraded.

| FDM check | Result on the repaired STL | Negative control |
| --- | --- | --- |
| Envelope, 65 × 35 × 10 mm | 60 × 32 × 4 mm | 59 mm X limit flagged |
| Wall threshold, 2 mm | 4.000 mm sampled minimum | 4.5 mm threshold flagged |
| Overhang, +Z, 45°, bed contact excluded | 0 flagged triangles | — |

11,851 of 12,052 rays reached an opposing surface. The 201 unresolved rays
limit the wall result to sampled evidence. These checks do not certify a
print or guarantee pin clearance.

## Replay the local verification

From the repository root, install the checkout with `python -m pip install .`.
Download the linked STL as `solidcraft-fine.stl`, then run the following with
Python 3.10 or newer in a fresh directory. No cloud connection is required.

```python
from hashlib import sha256
from pathlib import Path
import struct

from mesh_repair_advanced.auto_repair import auto_repair
from mesh_repair_advanced.cad import mesh_check

source = Path("solidcraft-fine.stl")
raw = source.read_bytes()
assert sha256(raw).hexdigest() == "46e788834814ce881a8fb74eec6c43619fb464b59dee921bb9c2d9f103edb401"
data = bytearray(raw + raw[84:134])
struct.pack_into("<I", data, 80, 12053)
k = 84 + 50 * 6026
normal = struct.unpack_from("<3f", raw, k)
struct.pack_into("<3f", data, k, *[-x for x in normal])
data[k+24:k+48] = raw[k+36:k+48] + raw[k+24:k+36]
assert sha256(data).hexdigest() == "1a3e817536c966faaf857eaaf05b1ac2602ab798b0e03c9f08bbafa4a44a5866"
with open("damaged.stl", "xb") as stream:
    stream.write(data)

drawing = {
    "require_closed": True, "expected_components": 1, "expected_genus": 2,
    "expected_dimensions": [60, 32, 4], "dimension_tolerance": 0.05,
    "expected_holes": [
        {"center": [x, 16], "diameter": 8, "tolerance": 0.05} for x in (15, 45)
    ],
    "expected_hole_spacing": {"distance": 30, "tolerance": 0.05},
}
assert mesh_check("damaged.stl", acceptance=drawing)["status"] == "failed"
result = auto_repair("damaged.stl", acceptance=drawing, reference_path=source)
assert result["status"] == "ready" and result["export_verified"]
assert result["reference"]["readback_coverage"] == "exact_oriented_triangles"
part = result["output_path"]
check = mesh_check(part, acceptance=drawing)
assert check["status"] == "ready"
print(check["checks"]["holes"])
wrong = dict(drawing, expected_hole_spacing={"distance": 30.5, "tolerance": 0.05})
assert mesh_check(part, acceptance=wrong)["failed_checks"] == ["holes"]
```

The two rim fits must select the same wall triangles. Every vertex has to
satisfy the original 1 ppm radius bound from both fits. The normal limit
remains 10°. The larger error controls each drawing comparison. The exterior
still needs matching contours and straight walls. The synthetic probes in
[the regression suite](../../tests/advanced/test_bore_sampling.py) also exercise
dents, taper, shifted angles and an upper-only tolerance miss.
