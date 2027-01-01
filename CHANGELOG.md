# Changelog

## Unreleased

## 0.14.2 · 2027-01-01

- Show the requested GLB pair and the original verdict separately on share cards. A verified seam copy can be ready while its source still needs review. Refresh the [standalone skill](https://github.com/alphadl/mesh-repair-mcp/blob/main/docs/share.md) to get the fix and the new explicit `--geometry-copy` option.
- Keep incomplete evidence and review-only outputs out of delivery. Check the installed wheel against ready, failed and review cases before release. Geometry limits are unchanged.
- Explain the next step in English and Chinese in Auto CLI and GLB reports. Preview selected counts and status locally before opening the new [mesh feedback form](https://github.com/alphadl/mesh-repair-mcp/issues/new?template=mesh-report.yml). No automatic submission.
- Try the [two cats](https://liamding.cc/mesh-repair-mcp/generated-glb/), [run a first test](https://github.com/alphadl/mesh-repair-mcp/blob/main/CONTRIBUTING.md) or [pick a contributor task](https://github.com/alphadl/mesh-repair-mcp/contribute).

## 0.14.1 · 2027-01-01

- Use `mesh_auto_repair` with `untangle=true` in Auto, Core or Full, or `mesh-repair auto model.glb --untangle`. Install the optional `mesh-repair-mcp[untangle]` extra. Auto checks a closed geometry copy and a separate render copy with the same 0.14 limits. [One-step example](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.1/docs/auto.md#static-glb-files).
- Read the same Auto verdict in the CLI, MCP response and saved JSON. Only verified ready pairs expose both top-level paths. GLB inspection never moves vertices. Auto refuses CAD constraints on GLB.
- [Replay 100 original GLBs over MCP](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.1/benchmarks/generated/auto-glb.md). The 56 ready pairs include 20 already-closed inputs, 25 seam reconstructions and 11 local repairs. All 74 files from the original 37-case cohort match the 0.14.0 hashes. [Reproduce the 096 obstruction](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.1/benchmarks/generated/096.md) for fixed connectivity and the original movement and normal limits.

## 0.14.0 · 2027-01-01

- Repair local self-intersections on eligible static GLBs with `mesh-repair glb model.glb --geometry-copy --untangle` or `geometry_copy=true` and `untangle=true` on `mesh_glb_audit`. Install the optional `mesh-repair-mcp[untangle]` extra. [Run the textured sample](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.0/docs/glb.md#repair-local-crossings).
- Keep the source intact, move UV seam duplicates together and preserve render indices, materials and texture bytes. Check the complete proposed surface with libigl/CGAL and the saved geometry with the NumPy verifier. Report maximum displacement, face normal changes and principal stretches. Over-limit pairs receive review-only filenames and a nonzero CLI exit.
- [Replay the 37 original seam candidates](https://github.com/alphadl/mesh-repair-mcp/blob/v0.14.0/benchmarks/generated/untangle.md). All 25 previous pairs kept their hashes. All 143 crossings on the other 12 cleared, 11 passed the shape limits and one face of model 096 stayed in review. The combined result is 36 ready pairs out of 37 screened files.

## 0.13.0 · 2027-01-01

- Request `mesh-repair glb model.glb --geometry-copy` or `geometry_copy=true` on `mesh_glb_audit`. For eligible split seams, keep render indices, UVs and textures intact in `render.glb` and write a separate `geometry.glb`. The render copy includes a verified `EXT_mesh_manifold` mapping.
- Check every candidate seam, preserve triangle order and coordinates, reopen the geometry and require closed vertex links and a complete, clear self-intersection check. The source verdict stays separate. [Workflow and limits](https://github.com/alphadl/mesh-repair-mcp/blob/v0.13.0/docs/glb.md#recover-a-closed-geometry-copy)
- With the optional textures extra, add `--fix-image-types` to correct verified JPEG/PNG declarations on a copy without re-encoding images. This can produce a render-only copy when geometry is withheld.
- [Replay 100 original GLBs](https://github.com/alphadl/mesh-repair-mcp/blob/v0.13.0/benchmarks/generated/README.md#seam-reconstruction-in-013). Of 37 candidates, 25 passed and 12 had self-intersections. All 38 render copies matched the source pixels in one fixed Blender view each.
- For two independently fitted bore rims, report the end responsible for each CAD correction and its measured value.

## 0.12.1 · 2026-12-31

- Preserve high-precision STL coordinates during STL repair. Use round-trip ASCII when binary float32 would move vertices. Auto reports the encoding and maximum displacement and withholds a changed surface on readback.
- Make `mesh_check` and `check --reference` use the same limits as Auto. Supplying neither deviation limit requests zero distance and zero normal deviation. Reject the input itself and hard link aliases as references.
- Verify independently sampled circular rims even when all wall vertices are on the cap planes. Subdividing a remote exterior edge no longer changes the bore verdict. Pin clearance still requires exact vertical facets.

## 0.12.0 · 2026-12-31

- Inspect non-manifold vertices in both the indexed and exact-position GLB views. The JSON and bilingual HTML reports show which locations changed, including when the total fell. An incomplete check returns a null count. [Issue #20](https://github.com/alphadl/mesh-repair-mcp/issues/20)
- Withhold GLB review copies that introduce a vertex defect in either view. Compare all IDs on readback, retain the existing strict checks and keep position grouping read-only. [Guide](https://github.com/alphadl/mesh-repair-mcp/blob/v0.12.0/docs/glb.md#track-local-changes)
- Recount [vertex links on the original 100 GLBs](https://github.com/alphadl/mesh-repair-mcp/blob/v0.12.0/docs/100-models.md#vertex-links). Of 28 files with newly affected locations, nine had fewer non-manifold vertices after grouping.

## 0.11.1 · 2026-12-30

- Verify nominal Z bores when a CAD exporter samples the two rims at different angles or counts. Both fits must certify the same wall triangles and satisfy the same drawing. Keep the 1 ppm radial bound, 10° normal limit, exact exterior check and restriction on pin clearance.
- Report both end spacings for independently sampled rims. The reported spacing and error use the end farthest from the requested distance.
- [Replay the SolidCraft Fine case](https://github.com/alphadl/mesh-repair-mcp/blob/v0.11.1/examples/solidcraft/fine.md) with a 133/132-vertex bore. The new drawing check ran locally. Vidimus handled CAD, copy repair and DFM on a byte-identical export. Its 0.11.0 worker still required review for the bore check during this test.

## 0.11.0 · 2026-12-27

- Compare a local STL, plain triangle OBJ or geometry NPZ with an approved reference at input, after cleanup and on readback. Use `mesh-repair auto part.stl --reference approved.stl` or pass `reference_path` to `mesh_auto_repair`. Without explicit deviation limits both thresholds default to zero.
- Add `--restore-missing` or `restore_missing=true` only to recover known missing faces. Require a verified solid reference, identical used positions and exact matching of every retained triangle. Recheck the saved file against the reference and the full contract. [Workflow and example](https://github.com/alphadl/mesh-repair-mcp/blob/v0.11.0/docs/auto.md#restore-known-missing-faces)
- Run an optional [Blender import check on your own file](https://github.com/alphadl/mesh-repair-mcp/blob/v0.11.0/docs/blender-user-asset.md) in a separate local process. Hold back the copy if Blender import or verification disagrees.
- Prune separated subtrees in the intersection search before spending the face-pair budget. Measure numerical resolution on referenced positions. Incomplete searches, ambiguous contacts and sampled-only bounds still block delivery.

## 0.10.0 · 2026-12-26

- Check installed readers and writers with `mesh-repair doctor --json` or `mesh_capabilities`. The base package includes NumPy, a plain OBJ reader for Auto and a static GLB audit. Use `mesh-repair-mcp[assets]` for general exchange geometry. Both `[meshlib]` and the compatibility alias `[native]` install MeshLib. Native repair also needs compatible, separately supplied pymeshutils bindings.
- Run a bounded float64 triangle search in NumPy inspection. Return face pairs, limits and reasons for uncertainty. Localize shared-index crossings, check near-plane contacts conservatively and scale the strict GLB comparison budget with model size. A partial search cannot clear a mesh.
- Inspect zero-based face changes in Auto and GLB review reports. Reopened GLB copies retain source face IDs and duplicate references. Reports with more than 24 edits include a full CSV and its SHA-256. Use `mesh_session_inspect` with `face_offset` to page through session changes, including per-vertex distances where indices are preserved.
- Keep the source file intact and delivery checks separate. Review copies still require human review. See the [dependency guide](https://github.com/alphadl/mesh-repair-mcp/blob/v0.10.0/docs/dependencies.md) and [face report guide](https://github.com/alphadl/mesh-repair-mcp/blob/v0.10.0/docs/face-changes.md).

## 0.9.0 · 2026-12-26

- Use `mesh-repair glb model.glb --review` or `mesh_glb_audit(review=true)` to make a separate index-cleanup copy for human review. Preserve split vertices, UVs, embedded textures and opposite windings. Permit validated texture-local WebP references on otherwise supported assets.
- Check the exact retained index order on readback and compare topology counts before and after. The English and Chinese reports show removed faces and outstanding flags. Review mode can never return `delivery_status=ready`. Strict delivery and the default read-only behavior are unchanged.
- Offer an optional review call after eligible GLB inspections. GLB and Full MCP clients receive startup guidance. Full also exposes optional STL and NPZ repair suggestions.
- Add an independent, reproducible stdio coverage check for the 41 original GLBs and a community example for gripper scale before Isaac Sim import.

## 0.8.1 · 2026-12-26

- Use the same conservative cleanup in Auto and staged CAD delivery. Recheck exact duplicate removal and winding corrections against the frozen drawing. Keep the source intact and withhold geometry that still fails.
- Add `mesh-repair glb --strict` and `mesh_glb_audit(strict=true)`. Check vertex links and intersections across instances, including on reopened copies. Only `delivery_status=ready` passes the strict geometry gate. Rendered appearance, design intent and printability remain outside it.
- Isolate new agent evaluations by staging one task at a time. Check for target reuse across inputs. Treat the previous twelve public tasks as regression evidence only.
- Run `mesh-repair glb-demo --out glb-demo` for a textured offline example. Route `auto model.glb` through strict verification, or install only the GLB tool with `mesh-repair setup codex --mode glb`.
- Verify an explicitly configured Blender with a headless scene request. Report discovery separately from a working installation.
- Test the exact candidate wheel with three CAD clients and generate these notes from the versioned changelog.
- Move the illustrated tool catalog to the [tool examples](https://github.com/alphadl/mesh-repair-mcp/blob/v0.8.1/docs/tool-examples.md) and keep the original README anchors.

- Compare seven CAD delivery decisions through the MCP Python SDK, smolagents and Google ADK. Verify that all three clients keep the inputs intact and produce identical saved files.
- Test winding correction on mirrored Blender instances that share a mesh. Check the original object, UVs, material and world geometry.
- Reproduce the Blender viewport comparison and cover image with the extension built from the current checkout.

## 0.8.0 · 2026-12-26

- Add `mesh-repair glb` and the Full-only `mesh_glb_audit` tool. Inspect indexed and coincident geometry, UVs, normals and materials in local English or Chinese reports. Reopen eligible index-only copies and verify the retained surface and attributes. Other modes retain their tool counts.
- Accelerate large triangle searches with a NumPy hierarchy and conservative separation tests. Report traversal, search completion and unresolved near-plane contacts separately. A partial search cannot certify a clean mesh.
- Publish per-file results for 100 original GLBs and a separate 12-task delivery benchmark with artifact grading, seven scripted controls and two single-session agent trials. Include the machine-readable results in release downloads.

## 0.7.1 · 2026-12-24

- Separate hole count, spacing and individual bore results in English and Chinese Auto reports. Show the spacing tolerance and excess in the terminal. The drawing checks and delivery verdicts are unchanged.
- Reject malformed Blender source and material metadata when loading an NPZ so automated checks receive a JSON error and exit code 2.
- Add an optional five-tool Core plugin for GitHub Copilot CLI. The verify-mesh skill separates inspection from an approved repair and verifies the exported copy.
- Link the Blender, SolidCraft and ComfyUI examples with expected results and a bilingual integration feedback form.

## 0.7.0 · 2026-12-24

- Offer a five-tool Core profile for Auto reports and staged CAD delivery. New plain `mcp-config` entries default to Auto; existing workspace configurations and bare stdio retain the full catalog. Verify the non-root container over stdio without network access.
- Add explicit project `setup --upgrade` with a dry run, new-server probe, recognized-entry checks, a private backup and rollback on receipt failure. Preserve unrelated client settings and refuse unknown or modified entries.
- Return typed recovery information for failed tool calls. Strict delivery still refuses unreviewed candidates and no longer recommends an unsupported override. Check rejected calls and recovery over persistent MCP subprocesses.
- Establish zero reference deviation for exact oriented-triangle equivalence, including face reorder and vertex reindex. Keep general sampled comparisons inconclusive and retain independent topology/intersection checks.
- Add a bounded, provenance-pinned asset regression corpus and distinguish external geometry, injected defects and synthetic intent pairs. Report semantic outcomes separately from optimal tool sequences.
- Show drawing deviations in GitHub Actions summaries and save offline inspection artifacts before enforcing verdicts. Geometry previews are opt-in; checks preserve original inputs.
- Generate current package pins and encoded client links from `pyproject.toml`. Validate all four installed-wheel modes and verify the actual PyPI package after publishing. Deduplicate CI triggers, cancel superseded runs and keep full checks for shared geometry and releases.

## 0.6.0 · 2026-12-21

- Measure through-holes on flat plates with additional height levels along straight walls. Compare both cap contours, check the full wall and ignore exactly collinear subdivisions. Keep incomplete coverage for unsupported geometry.
- Install `mesh-repair-view` with the main package. Check STL exports locally, view the HTML report and optionally display a short measurement snapshot in SolidCraft with Mesh Check Viewer 0.2.0.
- Exercise the same SolidCraft design and drawing with default and compact exports. Add a FreeCAD selection macro, a two-server CadQuery example and a build123d pin clearance comparison.

## 0.5.0 · 2026-12-20

- Plan supported English or Chinese plate requirements before reading a mesh. Recheck revisions against the same plan ID and ask for clarification on incomplete drawings.
- Run `mesh-repair plate-loop` with the built-in generator, OpenSCAD, build123d or CadQuery. Preserve each export, correct flagged bore parameters once and record both verdicts.
- Try privacy-preserving STL cleanup and matched 3D previews in the bilingual browser playground. Download an offline report and, when checks pass, the reloaded STL.
- Publish a reproducible 30-case synthetic benchmark and six real CAD exports from two integrations. Separate mesh validity from drawing compliance.
- Link to integration, regression and missing-tool forms without attaching local files.

## 0.4.0 · 2026-12-20

- Ask for a repair with `mesh_auto_repair` or `mesh-repair auto`. Keep the source, limit changes to cleanup and orientation, then reopen and verify a changed export before delivery.
- Review local English or Chinese HTML and JSON reports, with matched views, drawing measurements, failed checks and next steps. Distinguish geometry-only checks from supplied requirements.
- Offer a two-tool `--auto` server, a separate Auto plugin and Desktop bundle, project setup with real server probes, and a bilingual installer with two reproducible example reports.
- Write worker results and CLI text in UTF-8 for non-ASCII paths on Windows.
- Add project-scoped `install` and `uninstall` commands for Codex, Claude Code, Cursor and VS Code. Preview changes with `--dry-run`. Exercise a real four-tool CAD server with `doctor --mcp`.
- In CAD mode, use absolute paths or set `--project-dir`. A server without a project now refuses ambiguous relative paths.
- Add a shared CAD plugin and skill, a Claude Desktop extension, a bilingual client picker and Windows setup checks.
- Document all 48 tools with illustrations and publish 32 interactive comparisons with examples and offline downloads.

Existing installations continue to use their configured mode. To switch from a previous CAD or source preview setup, remove the old registration using the original installer or client settings, then choose one [0.4.0 setup](docs/auto.md).

## 0.3.1

- Generate CAD client configurations that resolve relative file paths from the intended project directory even if the client launches elsewhere. Regenerate existing settings to opt in.
- Add a version-pinned uvx launcher for installations that use disposable environments.
- Point new users to the PyPI package and the official MCP Registry. Use absolute paths in the first CAD prompt.

## 0.3.0

- Check a single STL with `mesh-repair check` or `mesh_check`. File checks require no persistent session. Use `mesh-repair cad-demo --out plate-demo` to reproduce four mounting plate verdicts.
- Start a focused four-tool server with `--cad`. The full server keeps the previous preview, session and Blender tools. Use `doctor` for a local STL round trip and `mcp-config --client` for client-specific setup.
- Verify nominal hole diameters, XY centers, paired spacing and optional round pin clearance on supported two-plane plates. Use the same dimensions and hole constraints for manifests, one-shot checks, sessions and STL readback. Unsupported measurements require review.
- Exclude demonstrably separated triangle pairs from near-plane contact warnings. Retain ambiguous contacts and finite-search limits.
- Share exact position indexing across STL readers. Reload staged binary STL and recheck delivery constraints before replacing a destination. Preserve topology targets and sample changed geometry during deviation checks.
- Add optional build123d and OpenSCAD workflows. The core package still requires only NumPy.

See the [CAD guide](docs/cad.md) for the contract, scope and exit codes.
