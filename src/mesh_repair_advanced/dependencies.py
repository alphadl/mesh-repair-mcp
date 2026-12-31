"""Runtime capability checks shared by file adapters, backend selection and doctor."""

from __future__ import annotations

from .models import BackendUnavailable

BUILTIN_FORMATS = ("npz", "stl")
ASSET_FORMATS = ("glb", "gltf", "obj", "ply")
ASSETS_INSTALL = "python -m pip install 'mesh-repair-mcp[assets]'"
NATIVE_GUIDANCE = (
    "Use backend='numpy' for inspection and basic repairs. For native operations "
    "install mesh-repair-mcp[meshlib] and separately supply a compatible "
    "pymeshutils build for this Python and platform. Restart the server."
)


def require_trimesh():
    """Probe the actual adapter API, including broken or incompatible installs."""
    try:
        import trimesh

        if int(trimesh.__version__.split(".")[0]) < 4:
            raise ImportError("trimesh>=4.0 required")
        for name in ("load", "Trimesh", "Scene", "transform_points"):
            if not callable(getattr(trimesh, name, None)):
                raise ImportError(f"trimesh.{name} unavailable")
    except Exception as exc:
        # Optional binary dependencies can also raise OSError or ValueError on import.
        raise ImportError("A working trimesh>=4.0 installation is required") from exc
    return trimesh


def _native_imports():
    missing = []
    try:
        from pymeshutils import algorithm, detect

        for module, names in (
            (algorithm, ("collapse_short_edges", "get_volume_range", "make_mesh_epeck",
                         "mesh_boolean_epeck")),
            (detect, ("TopoMesh", "is_self_intersected", "do_meshes_face_intersect")),
        ):
            if not all(callable(getattr(module, name, None)) for name in names):
                raise ImportError("Incompatible pymeshutils API")
    except Exception:
        missing.append("pymeshutils")
    try:
        from meshlib import mrmeshnumpy, mrmeshpy

        if not all(callable(getattr(mrmeshnumpy, name, None)) for name in (
            "meshFromFacesVerts", "getNumpyVerts", "getNumpyFaces"
        )) or not hasattr(mrmeshpy, "MeshBuilderSettings"):
            raise ImportError("Incompatible MeshLib API")
    except Exception:
        missing.append("meshlib")
    return missing, None if missing else (algorithm, detect)


class NativeUnavailable(BackendUnavailable):
    code = "backend_unavailable"
    retryable = False
    next_step = NATIVE_GUIDANCE


def require_native():
    missing, bindings = _native_imports()
    if missing:
        error = NativeUnavailable(
            "Native repair needs compatible pymeshutils and MeshLib builds. "
            f"Unavailable: {', '.join(missing)}. {NATIVE_GUIDANCE}"
        )
        error.details = {"backend": "native", "unavailable": missing}
        raise error
    return bindings


def dependency_report(backend="numpy"):
    """Describe Python geometry I/O separately from tool-specific readers."""
    try:
        version = require_trimesh().__version__
    except ImportError:
        version = None
    missing, _ = _native_imports()
    inputs = sorted(BUILTIN_FORMATS + (ASSET_FORMATS if version else ()))
    outputs = [ext for ext in inputs if ext != "gltf"]
    session_inputs = inputs
    session_export = {"output": outputs}
    if backend == "blender":
        # Session open routes exchange assets through Blender's scene importer.
        session_inputs = sorted(BUILTIN_FORMATS + ASSET_FORMATS + ("blend",))
        session_export = {
            "output": list(BUILTIN_FORMATS),
            "scope": "Additional writers depend on Blender's Python environment.",
        }
    return {
        "input_formats": inputs,
        "output_formats": outputs,
        "format_support": {
            "builtin": list(BUILTIN_FORMATS),
            "assets": list(ASSET_FORMATS),
            "read_only": ["gltf"],
            "scope": "Python geometry adapter. Tool-specific readers are listed in tool_formats.",
        },
        "tool_formats": {
            "mesh_open": {
                "input": ["json", "npz", "obj", "stl"],
                "builtin_obj": "plain triangles only",
            },
            "mesh_export": {"output": ["json", "npz", "obj"]},
            "mesh_file_inspect": {"input": inputs},
            "mesh_repair": {"input": inputs, "output": outputs},
            "mesh_session_open": {"input": session_inputs},
            "mesh_session_export": session_export,
            "mesh_fix": {"input": inputs},
            "mesh_deliver": {"output": list(BUILTIN_FORMATS)},
            "mesh_check": {
                "input": sorted(set(inputs) | {"obj"}),
                "builtin_obj": "plain triangles only",
                "scope": (
                    "The assets reader can triangulate polygonal OBJ. "
                    "Detected attributes or multiple instances require a separate geometry export."
                    if version else "Use plain triangle OBJ, STL or geometry NPZ."
                ),
            },
            "mesh_auto_repair": {
                "input": ["glb", "npz", "obj", "stl"],
                "glb": "Strict static GLB checks. geometry_copy requests a closed pair. "
                       "untangle implies geometry_copy and requires the untangle extra for local crossings.",
                "builtin_obj": "plain triangles only",
            },
            "mesh_glb_audit": {
                "input": ["glb"],
                "output": ["glb"],
                "scope": (
                    "Static GLB reports by default. Explicit review or repair may write "
                    "a separate index-cleanup copy if eligible. geometry_copy requests "
                    "a verified seam reconstruction. Correcting JPEG/PNG declarations "
                    "requires Pillow>=11.2. Local self-intersection repair requires the untangle extra."
                ),
            },
        },
        "optional_dependencies": {
            "trimesh": {
                "available": version is not None,
                "version": version,
                "extra": "assets",
                "requires": "trimesh>=4.0",
                "install": ASSETS_INSTALL,
            },
            "native": {
                "available": not missing,
                "requires": ["meshlib>=3.1.3.297", "pymeshutils"],
                "unavailable": missing,
                "setup": NATIVE_GUIDANCE,
            },
        },
        "self_intersection_check": {
            "numpy": "triangle_clipping_float64",
            "native": "pymeshutils.native",
            "blender": "blender_bvh_non_adjacent_triangles",
        }[backend],
    }
