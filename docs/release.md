# Verifying a release

Use Python 3.10 or newer. From a clean checkout, build and install the wheel, then exercise both workspace implementations and their public tool interfaces.

```sh
python -m pip install build
python -m build
python -m pip install dist/*.whl 'trimesh>=4' 'mcp>=1.12,<2'
python -m unittest discover -s tests -v
python -m unittest discover -s tests/advanced -v
python scripts/check_release.py
```

Place Blender on PATH and set `AGENTIC_MESH_BLENDER` to its executable. The advanced in-process suite requires Blender's own Python runtime. Independent workers exercise import, scene copies, UV transfer, constrained edits and agent calls.

```sh
blender -b --factory-startup --disable-autoexec --python-exit-code 1 --python tests/advanced/run_blender_suite.py
blender -b --factory-startup --disable-autoexec --python-exit-code 1 --python tests/advanced/run_blender_benchmark.py -- --output-dir benchmark-results
python examples/repair_triangular_hole.py hole-review --blender "$AGENTIC_MESH_BLENDER"
python examples/cases.py verification-cases --blender
```

Set `AGENTIC_MESH_TEST_LEGACY_PYTHON` to a separate legacy interpreter to exercise the optional forwarding test. Native integrations require separately installed compatible native libraries. The benchmark checks 17 programmatically generated fixtures with specific expected outcomes. A correctly escalated or rejected repair can satisfy a fixture. Default CI tests the wheel on Linux and macOS and uses Blender 4.3.2 in a dedicated Linux job.
