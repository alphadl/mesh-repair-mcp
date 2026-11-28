# Moving an existing client

Install this edition in a separate virtual environment. Both editions use the Python names `agentic_mesh` and `mesh_repair`. Keep existing workspaces and caches with the edition that created them. To migrate geometry, export a geometry-only OBJ or create a new Blender snapshot.

Geometry-only NPZ files may contain `vertices`, `faces` and an optional scalar `metadata_json` containing the empty object `{}`. Additional arrays or nonempty metadata are refused. Keep the original file and use its runtime for attributed data. OBJ input requires indexed triangles and positions. STL imports indexed geometry by sharing exactly equal corner coordinates; normals are derived from the triangle winding. Facet attributes and binary color or material headers require a scene-aware importer.

The in-memory adapter supports `from mesh_repair import MeshData, RepairPolicy, RepairSession`, the surface profile, NumPy sessions, inspect, apply, repair and result. It maps `remove_loose_geometry` to `compact`. Index-based `clean` preserves distinct coincident seam vertices; explicit vertex welding, advanced policies, arbitrary operation parameters and legacy metadata require the earlier runtime. The portable adapter supplies the common diagnostic fields; old report schemas, fingerprints and event histories are not interchangeable.

The new tool server has its own tool names and transaction model. Use MCP discovery to obtain its schemas. A client that depends on **all** legacy CLI/MCP contracts can continue to use the original executable directly. Alternatively set `MESH_REPAIR_LEGACY_PYTHON` to the absolute path of a **separate** earlier installation's Python before launching `mesh-repair` or `mesh-repair-mcp`. Those two launchers then run the earlier implementation and schemas. The `agentic-mesh` command always runs this edition.

This release focuses on clean, compact, orientation, proposal review, durable undo and Blender object copies. Earlier remeshing, native kernels, external planner adapters, live scene bridges and additional Blender primitives remain available in the earlier candidate. Do not point those tools at this edition’s SQLite database.

Mesh Repair MCP was previously named Agentic Mesh Workbench. The public distribution is now `mesh-repair-mcp`. The Python import `agentic_mesh`, existing generated client configurations and the `agentic-mesh` CLI remain usable. Use a fresh virtual environment when switching distribution names.
