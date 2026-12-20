# Release checks

Use a clean checkout and a new Python 3.10+ virtual environment. From the repository root, build the distribution and test the installed wheel.

```sh
python -m pip install build
python -m build
python -m pip install dist/*.whl 'trimesh>=4' 'mcp>=1.12,<2'
python -m unittest discover -s tests -v
python -m unittest discover -s tests/advanced -v
python scripts/check_release.py
```

The release script runs the CLI outside the source tree, checks the demo's exported geometry, and reconnects to the saved session over MCP. It also checks the package versions, license files and advanced tool interface.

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
package. Keep `pyproject.toml`, both Python versions, `server.json`, the
release test and changelog synchronized. Check the plugin manifest and pinned
launcher, the Desktop manifest and dependency, the Colab notebook and the
encoded install links in both the README and the install page. Run
`python -m unittest discover -s tests -p test_install_page.py` to compare
the launch commands. Test against a locally built wheel before publishing a new
pin. Upload the updated page and bundle to `gh-pages/install/` only after the
pinned package is available on PyPI. Rebuild the Pages checksums.

1. Run `verify` to build the wheel and source archive, validate metadata, check the installed package and assemble the offline example. The artifacts stay in Actions.
2. After the push checks pass on the same commit, run `github` once to create the tag and attach the wheel, source archive, desktop extension, demo, dataset and checksums.
3. Configure [PyPI trusted publishing](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) for `mesh-repair-mcp`, owner `alphadl`, repository `mesh-repair-mcp`, workflow `release.yml`, environment `pypi`. Use the existing project settings if it already exists. Run `pypi` to publish the files from the GitHub release. No package credentials belong in this repository.
4. After PyPI shows this version and the README ownership marker, run `registry`. The job validates `server.json` and uses GitHub OIDC with the [official MCP Registry](https://modelcontextprotocol.io/registry/github-actions). Verify the published package name and version in both registries.

Keep the main branch at the release commit until publication completes. Publication
checks that the tag resolves to the same commit. To install a release wheel
locally, use `python -m pip install ./mesh_repair_mcp-0.3.1-py3-none-any.whl`
and run `mesh-repair doctor`.
