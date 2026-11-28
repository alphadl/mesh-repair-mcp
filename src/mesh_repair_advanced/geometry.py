"""Index transformations for triangle meshes."""

import numpy as np

from mesh_repair_advanced.models import MeshData


def remove_unused_vertices(mesh: MeshData) -> MeshData:
    """Compact unused vertex slots while preserving face order, winding and seams."""
    used, remapped = np.unique(mesh.faces.ravel(), return_inverse=True)
    result = MeshData(
        mesh.vertices[used], remapped.reshape(mesh.faces.shape), mesh.metadata
    )
    result.metadata["topology_preserved"] = len(used) == len(mesh.vertices)
    return result
