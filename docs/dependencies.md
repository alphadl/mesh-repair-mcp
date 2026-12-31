# Dependencies and supported file types

Python 3.10 or newer with NumPy 1.24 or newer runs the base package. Python 3.10 also needs `tomli`. The package installer resolves both requirements. Run these commands in the Python environment used by the server.

```sh
python -m pip install mesh-repair-mcp
mesh-repair doctor --json
```

The Full MCP catalog exposes `mesh_capabilities`. Pass `{"backend":"numpy"}` to check the Python geometry adapter. Its `input_formats` and `output_formats` reflect usable imports. Check `tool_formats` when choosing a specific tool and `optional_dependencies` to diagnose missing or incompatible packages. An omitted optional package leaves the base installation usable.

## Local GLB crossing repair

Install `python -m pip install 'mesh-repair-mcp[untangle]'` in the Python environment that runs the command or server. This extra supplies SciPy, threadpoolctl, Pillow and libigl. The solver uses `igl.copyleft.cgal` for triangle intersection queries. Check [upstream terms](../PROVENANCE.md) and wheel availability for the target platform. These components are installed separately. The base package keeps its NumPy workflow. [Try the textured crossing example](glb.md#repair-local-crossings).

## Choose a reader

| Tool or path | Base install | Additional support |
| --- | --- | --- |
| `mesh_open` and preview CLI | Plain triangle OBJ, STL, geometry NPZ and mesh JSON | Preview export writes OBJ, NPZ or JSON |
| `mesh_auto_repair` | Static GLB, plain triangle OBJ, STL and geometry NPZ | For [GLB copies](auto.md#static-glb-files), use `[untangle]` for local crossing repair or `[textures]` for image type correction alone |
| `mesh_check` | Plain triangle OBJ, STL and geometry NPZ | The assets extra can also triangulate polygonal OBJ and read PLY, GLB and glTF geometry |
| `mesh_glb_audit` and `mesh-repair glb` | [Static GLB reports](glb.md) by default | Explicit review or repair may write a separate index-cleanup copy when eligible, with no extra required. [Seam reconstruction](glb.md#recover-a-closed-geometry-copy) uses the base install. Optional JPEG/PNG correction uses `[textures]` and Pillow 11.2 or newer. Local crossing repair uses `[untangle]`, which includes Pillow |
| `mesh_file_inspect`, `mesh_repair`, `mesh_fix`, Python sessions and [manifest evaluation](asset-evaluation.md) | STL and geometry NPZ | The assets extra reads GLB, glTF, OBJ and PLY |
| `mesh_session_export` and `mesh_repair` output | STL and geometry NPZ | The assets extra writes GLB, OBJ and PLY. Use GLB for a single-file result |
| `mesh_deliver` | STL and geometry NPZ | Same outputs with extras |

Plain triangle OBJ uses vertex and triangle records without material, group, UV or normal data. For `mesh_check`, export a single geometry object if the reader detects attributes or multiple instances. Geometry NPZ contains `vertices` and `faces` arrays. File support describes readers and writers. Geometry checks, attribute restrictions and delivery gates still apply.

For general exchange files, install the assets extra and restart the server. It provides `trimesh>=4.0`.

```sh
python -m pip install 'mesh-repair-mcp[assets]'
mesh-repair doctor --json
```

With an isolated `uvx` server, set the package in the launch command, for example `uvx --from 'mesh-repair-mcp[assets]' mesh-repair-mcp`. Add any existing server flags. The general geometry adapter bakes instance transforms and can lose scene data. Use the Blender scene workflow when those attributes matter.

## Backends

- NumPy includes [bounded self-intersection detection](advanced-operations.md#reading-a-self-intersection-result). It has no intersection repair kernel.
- Blender requires its own executable. Run `mesh-repair doctor --blender /path/to/blender --json` to test a worker. With Blender configured, `mesh_session_open` can import GLB, glTF, OBJ, PLY and STL through Blender or select a mesh in a local `.blend`. The worker uses its own Python environment for geometry exports.
- Native repair requires compatible builds of both MeshLib and separately supplied `pymeshutils` on the same platform and Python ABI. The `meshlib` extra installs MeshLib. The older `native` extra remains an alias for this one component. Neither supplies `pymeshutils`. Check `optional_dependencies.native.unavailable` to see which bindings failed to import or lacked required APIs. The probe checks imports and API availability only.

If a tool reports `asset_io_error`, inspect `details.extra` and `next_step` before retrying. A broken installation can require a fresh environment. A file that fails parsing with a working reader needs separate investigation.
