# Evaluate a local asset collection

A manifest lists the files to inspect and the geometric checks to run on each. The evaluator reads the files, measures the geometry and writes a JSON report. It leaves the input files untouched.

## Try it on a known defect

From the repository root, install the [assets extra](dependencies.md) for the manifest reader and run the tetrahedron example. The preview command can read this plain OBJ on its own. The evaluator uses the general geometry adapter for both the original and the candidate.

```sh
python -m pip install '.[assets]'
mesh-repair doctor --json
mesh-repair run examples/meshes/inverted-tetrahedron.obj --out-dir collection-run --save-candidate
```

Save this as `collection.json` next to the root README. It asks the same question about the source and the candidate. Does each have one closed, topologically valid component?

```json
{
  "schema_version": 1,
  "cases": [
    {
      "id": "before",
      "source": "Bundled tetrahedron with a duplicate face",
      "path": "examples/meshes/inverted-tetrahedron.obj",
      "constraints": {"require_closed": true, "expected_components": 1}
    },
    {
      "id": "after",
      "source": "Candidate exported by mesh-repair run",
      "path": "collection-run/candidate.obj",
      "constraints": {"require_closed": true, "expected_components": 1}
    }
  ]
}
```

```sh
mesh-repair advanced evaluate-manifest collection.json --output report.json
```

The expected summary is one `fail` and one `pass` (exit code 1). Both meshes have one component. The original fails the topology check and the cleaned candidate passes it. Read `cases[].verification.checks` to see the individual results.

## Use your own meshes

Each case needs a unique `id`, a local `path` and a human-readable `source` label. Paths are relative to the manifest. To pin a file, add its 64-character hexadecimal `sha256`. For distance or normal checks, supply a `reference` object with its own `path`, `source` and optional `sha256`. Use a new output filename for each run.

## Inputs and controls

- Geometry NPZ and STL work with the base install. The `assets` extra supports GLB/glTF, OBJ and PLY via trimesh. Evaluation uses the geometry-only view and applies scene instance transforms. For a .blend file, export the intended object's triangle geometry first.
- Each SHA-256 covers the named file's bytes. Some file formats also use sidecar buffers or textures. Prefer a self-contained NPZ or GLB for byte-level reproducibility. The geometry fingerprint records the arrays actually evaluated. Materials, textures and animations are outside the scope of these checks.
- `constraints` accepts `tolerance`, `require_closed`, `expected_components`, `expected_genus`, `expected_euler_characteristic`, [dimensions and hole constraints](cad.md#express-the-design-requirements), `bounds`, `max_surface_distance`, `max_normal_angle_degrees` and `min_thickness`. Distances use the input coordinate units. Supply a reference for deviation checks. Thickness measurement requires an available Blender BVH and suitable geometry.
- `budget` accepts `max_pairs`, `max_tests`, `max_broadphase_tests`, `surface_samples` and `max_distance_tests`. Set these to limit the corresponding searches. Use process-level limits if you also need to cap total runtime or memory.

## Interpret the report

| Status | Meaning |
| --- | --- |
| `pass` | The independent verifier passed the requested checks at their documented coverage and tolerance. Exactly equal oriented triangles prove zero surface and face-normal deviation, including after face reorder or vertex reindexing. |
| `fail` | A geometric check detected a violation. Read `verification.checks` and the corresponding metrics. |
| `unknown` | Coverage or prerequisites prevented a decision. A sampled distance check can have `sampled_pass: true` and still have an overall unknown verdict. |
| `error` | An asset could not be evaluated, for example because its hash differed, its loader failed or an option was invalid. Other valid case IDs continue. |

Each evaluated row includes its inspection, verification details, declared and effective settings, measured geometry fingerprint and elapsed seconds. Rows with input errors contain the reason and any file hashes obtained before the error. The report also records the manifest SHA-256 and counts all four statuses. The counts describe how the supplied assets fare against your constraints.

For exact reference equality, both deviation checks report
`coverage: exact_oriented_triangles` and `exact_pass: true`; no distance samples
are needed. Equality preserves winding and triangle multiplicity, applies no
tolerance and ignores unused vertices. Topology and intersection checks still
run independently. Different triangulations or deformation retain sampled
semantics even when all sampled distances are zero.

The CLI exits with 0 when all cases pass, 1 when any are failed or unknown, and 2 for input, output or case errors. A mix of case errors and verification failures exits with 2 and keeps all rows in the report. A malformed top-level manifest or duplicate case ID prevents evaluation.

## Run the intent and public-asset regression tier

The repository includes a small [offline regression tier](../benchmarks/asset_regression/README.md)
with licensed Box and Avocado geometry, declared intent pairs, injected winding
and duplicate defects, cavity preservation, uncertain checks and reference
comparisons. It reuses this evaluator and independently checks Auto exports.

```sh
python benchmarks/asset_regression/run.py --out asset-regression
```

Read the per-case expectations and separate external/synthetic metrics in its
`results.json`. Expected unknown results count as correct abstentions, not
successful repairs. The public-asset faults are injected or scope mismatches;
these fixtures do not establish real-world defect prevalence or repair rates.
