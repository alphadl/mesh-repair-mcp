# Provenance and compatibility

The product requirements and public behavior originate in the Agentic Mesh Repair toolkit derived from tpp_service_repair. Its independent release candidate at commit 56c683e remains available in a separate repository. The maintainer confirmed authority to relicense the project and chose MIT. This distribution includes the notice in LICENSE. Blender and NumPy retain their own licenses.

This edition implements a new triangle representation, geometric analysis, candidate lifecycle, storage, file adapters and agent interfaces. It was developed in the context of the earlier project and its observed behavior. This is not a formal clean-room claim. Compatibility, status names, familiar commands and this attribution are intentional. See docs/migration.md for differences.

The public examples generate their meshes from coordinates or Blender primitives. No third-party mesh, customer asset, earlier validation result or model-generated repair trace is included.
