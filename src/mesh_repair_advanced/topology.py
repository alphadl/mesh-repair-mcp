"""Combinatorial invariants of the indexed triangle surface."""


def surface_invariants(mesh, diagnostics):
    """Reuse the manifold, boundary and connectivity counts from NumPy inspection.

    Genus is summed over closed orientable components. The separate winding and
    intersection checks still apply, even when the topology matches a target.
    """
    if not diagnostics["is_manifold"] or diagnostics["duplicate_faces"]:
        return {"euler_characteristic": None, "genus": None}

    # Each boundary edge is incident once and each interior edge twice.
    # Thus 3F = 2E - B, avoiding a second pass building an O(F) edge table.
    vertices = len(mesh.vertices) - diagnostics["unused_vertices"]
    faces = len(mesh.faces)
    edges = (3 * faces + diagnostics["boundary_edges"]) // 2
    euler = vertices - edges + faces
    genus = None
    if diagnostics["is_closed"] and diagnostics["is_orientable"]:
        genus = (2 * diagnostics["num_components"] - euler) // 2
    return {"euler_characteristic": euler, "genus": genus}
