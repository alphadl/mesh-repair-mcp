# Candidate verification

This independent edition targets Python 3.10+ and ships as agentic-mesh-workbench 0.1.0. Install in a separate environment from the earlier release.

```sh
python -m pip install build
python -m build
python -m pip install dist/*.whl
python -m unittest discover -s tests -v
python scripts/check_release.py
python examples/cases.py verification-cases --blender
```

Set `AGENTIC_MESH_BLENDER` to the Blender executable before running the final command and tests. Set `AGENTIC_MESH_TEST_LEGACY_PYTHON` to the earlier candidate’s interpreter to include the optional legacy forwarding test. The release check expects an installed wheel, runs a demo outside the source tree and reconnects an MCP client to its workspace. Use `python scripts/draw_case.py` to regenerate the README illustration.

Mac validation used Python 3.12.11, a separate Python 3.10.18 environment and Blender 4.3.2. All three README cases were executed. The tool server also completed initialize, tools/list and a session inspection with the official Python MCP SDK. The synthetic cases measure their stated checks. The kernel does not certify self-intersection, arbitrary shell containment, manufacturability or appearance on general assets.

CI builds and tests the package on Linux and macOS, and runs the Blender cases in a dedicated Linux job. No remote publication or hosted CI run is part of this local build.
