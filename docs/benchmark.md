# CAD-Verify-Bench · Edition 01

**[Explore the measurements](https://liamding.cc/mesh-repair-mcp/benchmark/)** · [Download the cases, reports and code](https://liamding.cc/mesh-repair-mcp/benchmark/cad-verify-bench.zip) · [JSON](https://liamding.cc/mesh-repair-mcp/benchmark/results.json) · [CSV](https://liamding.cc/mesh-repair-mcp/benchmark/results.csv)

Can a watertight export violate a drawing? Change one parameter in a solid, such as the diameter of a through-hole, while keeping the original requirements. Compare basic geometric checks with a review that uses the drawing.

**范围**　这是 10 个原创合成设计的 30 个受控样本。每件分别测试原件保留、重复面或翻面修复、超差拦截。以原始 CAD 参数和独立 STL 三角面比对判定结果。样本规模和缺陷类型有限，不能据此推算真实项目的修复成功率。

## Scope and ground truth

Ten small parametric designs cover a concave angle, a dovetail, a sloping ramp, a tapered pad, a hex washer, a sensor tab, an oval lug, a keyed shim and two dual-bore parts. All geometry is generated locally in millimetres under the repository's MIT license. No external assets or user models are included.

The [generator](../benchmarks/cad_verify/fixtures.py) fixes the nominal dimensions and feature parameters independently of the fault code. The evaluator writes all ten drawings and hashes all 30 binary STLs **before** checking any file. All variants of a design share a drawing, with 0.05 mm absolute tolerance on each declared dimension, fitted diameter, XY center distance and specified spacing. The drawings assume a single closed part. Round through-bores use straight walls along Z on a two-plane plate.

| Group | 10 variants per group | Success condition |
| --- | --- | --- |
| Clean | Original design | Auto reports `already_ready`, preserves the input bytes and emits no redundant mesh. |
| Repair | Four with a duplicate face, three with reversed faces and three with both | Auto reopens and verifies its copy. An independent STL reader must also recover exactly the original oriented triangles. |
| Off-spec | Four extent errors, three wrong diameters, one shifted bore, one missing bore and one spacing error | Auto fails the relevant dimensions or hole check and withholds the mesh. |

The independent comparison canonicalizes cyclic triangle rotations and ignores face order. It preserves orientation, multiplicity and exact float32 vertex coordinates. It ignores the STL header and normal field. This deliberately strict metric suits these defects. It would penalize equivalent remeshing or alternative triangulation.

A source hash mismatch aborts publication. Tool errors and unresolved checks remain in the denominator. An off-spec example counts as falsely accepted if Auto returns `ready` or releases a mesh. A review or error cannot count as a successful rejection.

## Reproduce

Use an extracted archive or a source checkout. In a fresh Python 3.10+ environment install the version to evaluate. The downloadable summary lists exact observed versions and a reproduction command. For a local checkout use `python -m pip install .`.

```sh
python benchmarks/cad_verify/run.py --out run-one
```

To reproduce the [recorded 0.4.0 baseline](https://github.com/alphadl/mesh-repair-mcp/blob/main/benchmarks/cad_verify/baseline-0.4.0.json) with the optional Trimesh comparison, use a separate Python 3.12 environment. Run from the repository root or the extracted archive, without a source-tree `PYTHONPATH`.

```sh
python -m pip install mesh-repair-mcp==0.4.0 numpy==2.5.5 trimesh==5.2.5 scipy==1.18.1 networkx==3.7
python benchmarks/cad_verify/run.py --out baseline --trimesh
```

The runner requires a new output directory. It exits 1 if an expected Auto outcome is missed or a baseline file check errors. It records the versions, fixture manifest digest, per-file SHA-256, timing and verdicts. Compare the hash list before comparing versions. Binary geometry is fixed for the archived data. Timings vary with the machine, library versions and cache. Auto timings include local HTML and JSON generation. The median covers completed calls in a single run.

For a single case, change into the generated output directory or the unzipped archive and try these commands.

```sh
mesh-repair check fixtures/tie-bar/off_spec.stl --json
mesh-repair auto fixtures/tie-bar/off_spec.stl --contract fixtures/tie-bar/drawing.json
```

The first command checks geometry. The second should exit 1 because the 28.5 mm hole spacing exceeds 28 ± 0.05 mm. For a read-only audit of all raw inputs, run `mesh-repair advanced evaluate-manifest fixtures/manifest.json --output audit.json`. Expect 10 clean inputs and 20 deliberately defective ones before any repair.

## Interpreting the controls

In the 0.4.0 baseline, all 10 off-spec solids passed the edge-pair test, Trimesh `is_volume` and `mesh_check` without a drawing. Adding XYZ extents and component count left six undetected. Adding genus left five. Full drawing checks caught the remaining hole defects. Both Auto and the Trimesh cleanup restored all ten intentionally damaged meshes. Auto kept all ten healthy inputs unchanged without producing a second model.

The edge test counts two uses per undirected edge. Trimesh loads STL with `process=True` and checks `is_volume`. For damaged files only, its separate cleanup retains unique faces, removes unreferenced vertices, runs `fix_normals()` and exports STL bytes for the same independent comparison. Geometric predicates answer narrower questions than full drawing checks. These controlled observations support no ranking of general-purpose repair tools. The ten designs share a generator, remain public and cover a narrow range of intentional faults. Real scan defects, general CAD intent, printability and end-to-end agent success require independent studies.

## Publish the results

Publish only `index.html`, `results.json`, `results.csv`, `cad-verify-bench.zip` and `SHA256SUMS` from the [runner](../benchmarks/cad_verify/run.py). The archive includes the STL corpus, drawings, manifest, offline HTML reports, verified copies, runner and license. Raw report JSON stays local because it contains absolute paths.

[Share a small synthetic failure](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=cad-regression.yml). Omit personal paths and proprietary data.
