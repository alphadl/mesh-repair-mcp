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

The [GitHub Actions workflow](../.github/workflows/test.yml) tests portable wheels on Linux and macOS with Python 3.10 and 3.12. A separate Linux job uses Blender 4.3.2. For the optional legacy-forwarding test, set `AGENTIC_MESH_TEST_LEGACY_PYTHON` to an existing legacy environment's Python executable. Native backend integration tests require compatible MeshLib and `pymeshutils` binaries.
