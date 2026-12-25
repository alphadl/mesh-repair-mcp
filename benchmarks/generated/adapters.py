"""Geometry-only cleanup recipes for the exact-position GLB view in collect.py.

These measure the named kernels, not default application workflows. The caller
already identifies exactly coincident positions for *all* methods. No reference
geometry, common face cleanup, smoothing, voxelization or fallback is used.
Failures propagate to the benchmark. Run native backends in separate processes.
"""

import numpy as np


def _mcp(v, f):
    """0.7.1 auto repair's NumPy operations, without session/export guards."""
    from mesh_repair_advanced import MeshData
    from mesh_repair_advanced.backends.numpy_backend import NumpyBackend

    backend = NumpyBackend()
    mesh = backend.apply(MeshData(v, f), "clean", {})
    mesh = backend.apply(mesh, "orient", {})
    return mesh.vertices, mesh.faces


def _trimesh(v, f):
    """No extra coordinate rounding. Fix normals per connected body."""
    import trimesh

    mesh = trimesh.Trimesh(vertices=v, faces=f, process=False)
    mesh.update_faces(mesh.nondegenerate_faces(height=0.0) & mesh.unique_faces())
    mesh.remove_unreferenced_vertices()
    trimesh.repair.fix_normals(mesh, multibody=True)
    return mesh.vertices, mesh.faces


def _meshlib(v, f):
    """Float32 topology builder may split non-manifold vertices or skip faces."""
    from meshlib import mrmeshnumpy as arrays, mrmeshpy as mr

    mesh = arrays.meshFromFacesVerts(f, v)
    bad = mr.findDegenerateFaces(mesh)
    if bad.count():
        mesh.deleteFaces(bad)
    mesh.pack()
    if not mesh.topology.getValidFaces().count():
        raise ValueError("MeshLib retained no triangles")

    # Follow MeshLib's component vote, without its hole closing or remeshing.
    params = mr.FindDisorientationParams()
    params.mode = mr.FindDisorientationParams.RayMode.Shallowest
    params.virtualFillHoles = False
    vote = mr.MeshComponents.ExpandToComponentsParams()
    vote.incidence = mr.MeshComponents.FaceIncidence.PerVertex
    vote.coverRatio = 0.5
    flipped = mr.MeshComponents.expandToComponents(
        mesh, mr.findDisorientedFaces(mesh, params), vote
    )
    if flipped.count():
        mesh.topology.flipOrientation(mr.getIncidentEdges(mesh.topology, flipped))
        mesh.invalidateCaches(False)
    return arrays.getNumpyVerts(mesh).copy(), arrays.getNumpyFaces(mesh.topology).copy()


def _pymeshfix(v, f):
    """Connectivity repair plus one degeneracy pass, which may patch holes.

    Do not run full repair: it fills boundaries and can remove components.
    """
    from pymeshfix import PyTMesh

    mesh = PyTMesh()
    mesh.load_array(v, f)
    mesh.fix_connectivity()
    mesh.strong_degeneracy_removal(1)
    return mesh.return_arrays()


def _pymeshlab(v, f):
    """Coherent orientation may refuse non-manifold inputs."""
    import pymeshlab as ml

    ms = ml.MeshSet()
    ms.add_mesh(ml.Mesh(vertex_matrix=v, face_matrix=f))
    ms.meshing_remove_duplicate_vertices()
    ms.meshing_remove_null_faces()
    ms.meshing_remove_duplicate_faces()
    ms.meshing_remove_unreferenced_vertices()
    ms.meshing_re_orient_faces_coherently()
    mesh = ms.current_mesh()
    return mesh.vertex_matrix(), mesh.face_matrix()


def _blender(v, f):
    """Float32 mesh validation and BMesh normals. No scene or file edits."""
    import bpy
    import bmesh

    data = bpy.data.meshes.new("cleanup-benchmark")
    try:
        data.from_pydata(v.tolist(), [], f.tolist())
        data.validate()
        bm = bmesh.new()
        try:
            bm.from_mesh(data)
            flat = [face for face in bm.faces if face.calc_area() == 0]
            if flat:
                bmesh.ops.delete(bm, geom=flat, context="FACES")
            loose = [vert for vert in bm.verts if not vert.link_faces]
            if loose:
                bmesh.ops.delete(bm, geom=loose, context="VERTS")
            bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
            bm.verts.index_update()
            return (
                [tuple(vert.co) for vert in bm.verts],
                [tuple(vert.index for vert in face.verts) for face in bm.faces],
            )
        finally:
            bm.free()
    finally:
        bpy.data.meshes.remove(data)


_METHODS = {
    "mcp": _mcp,
    "trimesh": _trimesh,
    "meshlib": _meshlib,
    "pymeshfix": _pymeshfix,
    "pymeshlab": _pymeshlab,
    "blender": _blender,
}


def _arrays(vertices, faces):
    v, f = np.asarray(vertices), np.asarray(faces)
    if any(a.ndim != 2 or a.shape[1] != 3 or not len(a) for a in (v, f)):
        raise ValueError("Expected non-empty vertex and triangle arrays with three columns")
    if v.dtype.kind not in "fiu" or not np.isfinite(v).all():
        raise ValueError("Expected finite real coordinates")
    if f.dtype.kind not in "iu" or f.min() < 0 or f.max() >= len(v):
        raise ValueError("Invalid triangle indices")
    if f.max() > np.iinfo(np.int32).max:
        raise ValueError("Triangle indices exceed the native index range")
    return np.array(v, dtype=np.float64, order="C"), np.array(f, dtype=np.int32, order="C")


def repair(name, vertices, faces):
    """Return independent triangle arrays. Never substitute an input on error."""
    if name not in _METHODS:
        raise ValueError(f"Unknown cleanup method: {name}")
    return _arrays(*_METHODS[name](*_arrays(vertices, faces)))
