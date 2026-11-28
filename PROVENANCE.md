# Project provenance

Mesh Repair MCP descends from Agentic Mesh Repair and the mesh repair toolkit extracted from the maintainer's `tpp_service_repair` project. The maintainer confirmed authority to relicense that derived code and chose the MIT license in LICENSE.

The public 0.1.0 implementation introduced its own immutable triangle geometry, SQLite-backed edit proposals, revision checks, file adapters and Blender review copies. Version 0.2.0 retains that workflow and incorporates the source of the earlier 0.3.0 advanced SDK, CLI, tools, operations, tests and examples. The earlier standalone extraction retained the five-stage pipeline and its configuration for compatibility. The public toolkit now also includes features from the domain-organized candidate at commit `56c683e`, including seam-preserving compaction and a resumable first-repair workflow.

The source archive used for the 0.3.0 migration has SHA-256 `5053c849fa6561fbf141a64078096c00ebaf33847e6b56595c3f93191a24b1e8`. Its package is now `mesh_repair_advanced`. Reports of the later 0.4 series informed additional implementation and tests. The original 0.4 source and regression archive were unavailable for source-level comparison.

The original extraction excluded the FaaS application, deployment and upload services, secrets, proprietary binaries and original asset data. The mechanical examples and regression fixtures generate geometry from coordinates or Blender primitives. Users can run the manifest evaluator on their own assets. Blender, NumPy, optional dependencies and separately installed native components retain their respective license terms.

The Avocado gallery example uses Microsoft's publicly released textured model. The example deliberately introduces a winding defect. The repository includes a diagnostic illustration derived from the model. The reproduction script uses the pinned source GLB. Khronos credits Microsoft and identifies the asset as CC0 1.0 Universal. [Asset credit and license](https://github.com/KhronosGroup/glTF-Sample-Assets/blob/0b4f3a5862f3037c7092206e75c6f2a31a504ca5/Models/Avocado/README.md)
