# Release checks

Use a clean checkout and a new Python 3.10+ virtual environment. From the repository root, build the distribution and test the installed wheel.

```sh
python -m pip install build twine
python -m build
python -m twine check --strict dist/*
python -m pip install dist/*.whl 'trimesh>=4' 'mcp>=1.12,<2'
python -m unittest discover -s tests -v
python -m unittest discover -s tests/advanced -v
python scripts/check_release.py
```

The release script runs the CLI outside the source tree, checks the demo's exported geometry, and reconnects to the saved session over MCP. It also checks the package versions, license files and advanced tool interface.

The release build extracts the latest dated section with `python scripts/release_notes.py "$(python -c 'import json;print(json.load(open("server.json"))["version"])')"`. Missing, stale, empty or duplicate release sections stop the build. In a separate Python 3.12 environment, run the same three-client check as the release workflow.

```sh
python -m pip install dist/*.whl -r examples/integrations/cad_acceptance/requirements.txt
python -I scripts/check_cad_clients.py
```

## Blender checks

Set `AGENTIC_MESH_BLENDER` to the actual Blender executable. On macOS with Blender in Applications, use the binary inside the app bundle.

```sh
export AGENTIC_MESH_BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"
```

On Linux, if Blender is on your PATH, use `export AGENTIC_MESH_BLENDER="$(command -v blender)"`. The integration suite runs inside Blender's own Python. Use fresh output directories for the benchmark and examples.

```sh
"$AGENTIC_MESH_BLENDER" -b --factory-startup --disable-autoexec --python-exit-code 1 --python tests/advanced/run_blender_suite.py
"$AGENTIC_MESH_BLENDER" -b --factory-startup --disable-autoexec --python-exit-code 1 --python tests/advanced/run_blender_benchmark.py -- --output-dir benchmark-results
python examples/repair_triangular_hole.py hole-review --blender "$AGENTIC_MESH_BLENDER"
python examples/repair_gallery.py gallery-review --blender "$AGENTIC_MESH_BLENDER"
python examples/cases.py verification-cases --blender
```

The benchmark checks the expected behavior on 17 generated meshes. A fixture can pass when the software detects a defect and sends the candidate for review. The [fixture definitions](../examples/advanced/benchmark_cases.json) describe the expected outcome of each case.

The [GitHub Actions workflow](../.github/workflows/test.yml) tests portable wheels on Linux and macOS with Python 3.10 and 3.12. Windows exercises the project installers, plugin, MCP probe and desktop bundle. A separate Linux job uses Blender 4.3.2. For the optional legacy-forwarding test, set `AGENTIC_MESH_TEST_LEGACY_PYTHON` to an existing legacy environment's Python executable. Native backend integration tests require compatible MeshLib and `pymeshutils` binaries.

## Publish a verified version

The [release workflow](../.github/workflows/release.yml) is manual. It runs on
`main` in the upstream repository. A push or pull request never publishes a
package. Set the package version once in `pyproject.toml`, then run
`python scripts/sync_release.py`. It updates Python versions, registry and
Desktop metadata, plugin launchers, current install commands and encoded
editor links. `python scripts/sync_release.py --check` rejects drift in CI.
Historical results, migration guards and changelog entries are not rewritten.
The README's reviewed Action SHA and the package that SHA installs are kept
in `release-links.json`. After the Action checks pass and the package is available
on PyPI, update both fields and run `python scripts/sync_release.py` again.
The PyPI badge, its link and the standalone agent skill runner use this published package version. Each release
has its own badge URL, so previewing the README during a build cannot cache
the previous version at the new address.

Add a changelog entry and test the installed wheel's Auto, CAD, Core, GLB and Full
modes before publishing. From the repository root, choose a new output
directory and generate both sets of downloads.

```sh
python scripts/build_mcpb.py --out mesh-repair-mcp.mcpb
python scripts/build_auto_page.py auto-site
python benchmarks/generated/study.py --out verification-site
python benchmarks/agent_delivery/run.py baseline --out delivery-evidence
python -m unittest discover -s tests -p 'test_*page.py' -v
```

The [study builder](../benchmarks/generated/study.py) checks the pinned per-file results and generates the bilingual `gh-pages/verification/` directory with two self-contained reports. Run the controlled trials with the installed wheel. Network-backed full-file measurements use the separate manual workflow.

The [Auto page builder](../scripts/build_auto_page.py) generates
`mesh-repair-auto.mcpb`, macOS and Windows launchers, the example parts,
bilingual reports and `SHA256SUMS` in the output directory.

1. Run `verify` to build the wheel and source archive, validate metadata, check the installed package and assemble the offline example. The artifacts stay in Actions.
2. After the full push or manual checks pass on the same commit, run `github` once to create the tag and attach the wheel, source archive, both desktop extensions, `sample-parts.zip`, demo, dataset, `mesh-check-viewer.zip`, aggregate recovery/asset regression summaries and checksums. Raw local traces are not release assets.
   The SolidCraft plugin has its own version. The build checks the Workshop archive against its manifest and copies it unchanged under the stable filename `mesh-check-viewer.zip`. Keep this name so plugin directories can distinguish it from the sample data.
3. Configure [PyPI trusted publishing](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) for `mesh-repair-mcp`, owner `alphadl`, repository `mesh-repair-mcp`, workflow `release.yml`, environment `pypi`. Use the existing project settings if it already exists. Run `pypi` to publish the files from the GitHub release. The following `verify-published` job installs that exact version from PyPI, exercises all four modes and checks the public uvx Core launcher. No package credentials belong in this repository.
4. After PyPI shows this version and the README ownership marker, run `registry`. The job validates `server.json` and uses GitHub OIDC with the [official MCP Registry](https://modelcontextprotocol.io/registry/github-actions). Verify the published package name and version in both registries.

After the pinned package is available on PyPI, run the [Desktop bundle checks](desktop.md#build-and-test-from-source)
with `MESH_REPAIR_TEST_UV=1`. Refresh `gh-pages/install/` using
`docs/install/index.html` and the CAD bundle, and `gh-pages/auto/` using the
generated Auto site. Rebuild the site-wide checksums and compare the
published files with the local builds.

Keep the main branch at the release commit until publication completes. Publication
checks that the tag resolves to the same commit. To install a release wheel
locally, use `python -m pip install dist/mesh_repair_mcp-0.14.0-py3-none-any.whl`
and run `mesh-repair doctor`.

## CI scope

Pull requests run once per update; only `main` also runs on push. A newer run
cancels obsolete work for the same PR or branch. Documentation-only changes
still validate release metadata and encoded install links. Client setup
changes run portable and Windows checks. Shared geometry, package metadata,
workflow changes and unknown paths retain the full matrix. Manual runs always
use the full matrix, and the final `verified` job rejects failed or cancelled
dependencies. Publication checks every expected job, including all matrix
entries, on a successful push or manual run of the exact release SHA. A
documentation-only success with skipped geometry jobs cannot authorize a
release; dispatch the full workflow on that SHA first.
