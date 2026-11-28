# Evaluate a local asset collection

Use a manifest when you want a repeatable answer to a specific geometric question, such as whether a collection of generated parts is closed and has one connected component. The evaluator reads assets on the local filesystem, computes geometry diagnostics and runs the independent verifier. It makes no edits. A file's provenance, measured SHA-256, geometry fingerprint and verification settings travel with the results.

Save a JSON manifest like the following alongside your files. Replace the example paths with local geometry that you have permission to evaluate. Add an expected `sha256` to pin a particular revision. The `source` field is a human-readable provenance label and is never fetched.

```json
{
  "schema_version": 1,
  "cases": [
    {
      "id": "housing-closed",
      "source": "My housing, exported from CAD at revision 7",
      "path": "assets/housing.npz",
      "constraints": {"require_closed": true, "expected_components": 1},
      "budget": {"max_tests": 200000, "max_broadphase_tests": 2000000}
    },
    {
      "id": "housing-fidelity",
      "source": "Manually reviewed repair candidate",
      "path": "assets/candidate.npz",
      "reference": {"source": "Original scan", "path": "assets/scan.npz"},
      "constraints": {"max_surface_distance": 0.05},
      "budget": {"surface_samples": 128, "max_distance_tests": 1000000}
    }
  ]
}
```

```sh
mesh-repair advanced evaluate-manifest collection.json --output report.json
```

Each case requires a unique `id`, a local `path` and a `source`. A `reference` uses the same `path`, `source` and optional 64-hex-character `sha256`. Relative paths are resolved from the manifest's directory. The report is created at a new path, so use a fresh filename for each run. The example is a manifest template. The package includes generated test fixtures and has no bundled real-asset corpus.

## Inputs and controls

- Geometry NPZ works with the base install. The `assets` extra supports GLB/glTF, OBJ, PLY and STL via trimesh. Evaluation uses the geometry-only view and applies scene instance transforms. For a .blend file, export the intended object's triangle geometry first.
- Each SHA-256 covers the named file's bytes. Some file formats also use sidecar buffers or textures. Prefer a self-contained NPZ or GLB for byte-level reproducibility. The geometry fingerprint records the arrays actually evaluated. Materials, textures and animations are outside the scope of these checks.
- `constraints` accepts `tolerance`, `require_closed`, `expected_components`, `bounds`, `max_surface_distance`, `max_normal_angle_degrees` and `min_thickness`. Distances use the input coordinate units. Supply a reference for deviation checks. Thickness measurement requires an available Blender BVH and suitable geometry.
- `budget` accepts `max_pairs`, `max_tests`, `max_broadphase_tests`, `surface_samples` and `max_distance_tests`. These limit particular verification calculations. The report also records wall-clock duration. The command has no hard wall-clock or memory limit.

## Interpret the report

| Status | Meaning |
| --- | --- |
| `pass` | The independent verifier passed the requested checks at their documented coverage and tolerance. |
| `fail` | A geometric check detected a violation. Read `verification.checks` and the corresponding metrics. |
| `unknown` | Coverage or prerequisites prevented a decision. A sampled distance check can have `sampled_pass: true` and still have an overall unknown verdict. |
| `error` | An asset could not be evaluated, for example because its hash differed, its loader failed or an option was invalid. Other valid case IDs continue. |

Each evaluated row includes its inspection, verification details, declared and effective settings, measured geometry fingerprint and elapsed seconds. Rows with input errors contain the reason and any file hashes obtained before the error. The report also records the manifest SHA-256 and counts all four statuses. These counts describe the supplied collection and constraints. They do not measure repair success.

The CLI exits with 0 when all cases pass, 1 when any are failed or unknown, and 2 for input, output or case errors. A mix of case errors and verification failures exits with 2 and keeps all rows in the report. A malformed top-level manifest or duplicate case ID prevents evaluation.
