"""Fixed-command Blender worker. May also dispatch inside the opt-in live bridge."""

from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import traceback

# Select Blender's own NumPy before making the host package directory visible.
import numpy

# Direct execution by Blender --python does not necessarily include the project.
_REPO = Path(__file__).resolve().parents[2]
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

from mesh_repair_advanced.runtime.runner import COMMANDS, _failure
from mesh_repair_advanced.errors import recovery_fields

_ALLOWED = {
    "scene_info": {"blend_path"},
    "audit_attributes": {"blend_path", "object_name", "uv_tolerance", "max_charts"},
    "snapshot": {"blend_path", "object_name", "output_path", "evaluated"},
    "apply_candidate": {
        "blend_path",
        "object_name",
        "candidate_path",
        "output_blend",
        "geometry_only",
        "name",
        "hide_original",
    },
    "observe": {
        "blend_path",
        "object_name",
        "candidate_path",
        "geometry_only",
        "output_dir",
        "views",
        "resolution",
        "overlays",
        "reference_bounds",
        "samples",
    },
    "observe_mesh": {
        "mesh_path",
        "output_dir",
        "views",
        "resolution",
        "overlays",
        "reference_bounds",
        "samples",
    },
    "import_asset": {"blend_path", "asset_path", "output_blend", "normalize_seams"},
    "build_from_code": {"code", "output_blend", "working_dir"},
    "workspace_call": {"workspace_root", "method", "arguments"},
    "inspect_interactions": {"blend_path", "object_names", "limit"},
    "combine_objects": {
        "blend_path",
        "object_names",
        "mode",
        "name",
        "geometry_only",
        "output_blend",
    },
    "transfer_attributes": {
        "blend_path",
        "source_object",
        "target_object",
        "output_blend",
        "options",
    },
}


def _path(value, label, suffix=None, must_exist=False):
    if not isinstance(value, str) or not value or "://" in value:
        raise ValueError(f"{label} must be a non-empty local path")
    path = Path(value).expanduser().resolve()
    if suffix and path.suffix.lower() not in suffix:
        raise ValueError(f"{label} must have one of these suffixes: {sorted(suffix)}")
    if must_exist and not path.is_file():
        raise ValueError(f"{label} does not exist: {path}")
    return path


def _output(value, label, suffix, source=None):
    path = _path(value, label, suffix)
    if source and path == source:
        raise ValueError("Output must differ from the source asset")
    if path.exists():
        raise ValueError(f"Output already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _object(bpy, name=None):
    if name is not None:
        if not isinstance(name, str) or not name:
            raise ValueError("object_name must be a non-empty string")
        obj = bpy.context.scene.objects.get(name)
        if obj is None or obj.type != "MESH":
            raise ValueError(f"No mesh object named {name!r} in the active scene")
        return obj
    obj = bpy.context.active_object
    if obj is not None and obj.type == "MESH":
        return obj
    meshes = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    if len(meshes) == 1:
        return meshes[0]
    raise ValueError("Select one mesh object or provide object_name explicitly")


def _save_blend(bpy, path):
    # Stage in the destination parent so Blender relative remapping stays valid.
    fd, name = tempfile.mkstemp(
        prefix=".repair-scene-", suffix=".blend", dir=path.parent
    )
    os.close(fd)
    temporary = Path(name)
    try:
        bpy.ops.wm.save_as_mainfile(
            filepath=str(temporary), copy=True, check_existing=False
        )
        os.link(temporary, path)  # Exclusive commit; never replaces a race winner.
    finally:
        temporary.unlink(missing_ok=True)
        Path(str(temporary) + "1").unlink(missing_ok=True)


def _snapshot(mesh, path):
    import numpy as np

    fd, name = tempfile.mkstemp(
        prefix=".repair-snapshot-", suffix=".npz", dir=path.parent
    )
    os.close(fd)
    temporary = Path(name)
    try:
        with temporary.open("wb") as stream:
            np.savez_compressed(
                stream,
                vertices=mesh.vertices,
                faces=mesh.faces,
                metadata_json=json.dumps(mesh.metadata, allow_nan=False),
            )
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _apply_candidate(obj, mesh, *, geometry_only=False, name=None):
    from mesh_repair_advanced.adapters.blender import apply_to_object, from_object

    if not mesh.metadata.get("blender_source"):
        if not geometry_only:
            raise ValueError(
                "Candidate has no Blender provenance; geometry_only=True is required for explicit geometry replacement"
            )
        import numpy as np
        from mesh_repair_advanced.models import MeshData

        vertices, faces = mesh.vertices, mesh.faces
        coordinate_space = mesh.metadata.get("coordinate_space", "object_local")
        if coordinate_space == "asset_world":
            transform = np.asarray(obj.matrix_world.inverted(), dtype=float)
            vertices = vertices @ transform[:3, :3].T + transform[:3, 3]
            if np.linalg.det(transform[:3, :3]) < 0:
                faces = faces[:, ::-1]
        elif coordinate_space != "object_local":
            raise ValueError(
                "Naked candidate coordinate_space must be object_local or asset_world"
            )
        metadata = from_object(obj).metadata
        metadata.update(
            {
                "topology_preserved": False,
                "source_topology_preserved": False,
                "geometry_only": True,
            }
        )
        mesh = MeshData(vertices, faces, metadata)
    return apply_to_object(obj, mesh, name=name, geometry_only=geometry_only)


def execute_command(command, arguments=None, *, allow_code_execution=False, live=False):
    """Execute one validated local command; live never opens/replaces a scene."""
    try:
        import bpy

        if command not in COMMANDS:
            raise ValueError("Unknown Blender command")
        args = dict(arguments or {})
        if set(args) - _ALLOWED[command]:
            raise ValueError(
                f"Unexpected arguments: {sorted(set(args) - _ALLOWED[command])}"
            )
        source = None
        if args.get("blend_path"):
            source = _path(
                args["blend_path"], "blend_path", {".blend"}, must_exist=True
            )
            if live:
                if not bpy.data.filepath or Path(bpy.data.filepath).resolve() != source:
                    raise ValueError(
                        "Live command cannot open another .blend; omit blend_path or match the current file"
                    )
            else:
                bpy.ops.wm.open_mainfile(
                    filepath=str(source), load_ui=False, use_scripts=False
                )
        if command == "audit_attributes":
            from mesh_repair_advanced.runtime.attribute_audit import audit_attributes

            obj = _object(bpy, args.get("object_name"))
            options = {
                key: args[key] for key in ("uv_tolerance", "max_charts") if key in args
            }
            return {"ok": True, "result": audit_attributes(obj, **options)}
        if command == "inspect_interactions":
            from mesh_repair_advanced.runtime.scene_ops import inspect_interactions

            options = {
                key: args[key] for key in ("object_names", "limit") if key in args
            }
            return {"ok": True, "result": inspect_interactions(**options)}
        if command == "combine_objects":
            from mesh_repair_advanced.runtime.scene_ops import combine_objects

            target = _output(
                args.get("output_blend"), "output_blend", {".blend"}, source
            )
            options = {
                key: args[key]
                for key in ("object_names", "mode", "name", "geometry_only")
                if key in args
            }
            before = set(bpy.data.objects)
            try:
                result = combine_objects(**options)
                _save_blend(bpy, target)
            except Exception:
                # A failed file commit must not leave an unreported live candidate.
                for obj in set(bpy.data.objects) - before:
                    data = obj.data
                    bpy.data.objects.remove(obj, do_unlink=True)
                    if (
                        data is not None
                        and data.users == 0
                        and isinstance(data, bpy.types.Mesh)
                    ):
                        bpy.data.meshes.remove(data)
                raise
            return {"ok": True, "result": {**result, "output_blend": str(target)}}
        if command == "transfer_attributes":
            from mesh_repair_advanced.runtime.attribute_transfer import (
                transfer_attributes,
            )

            target = _output(
                args.get("output_blend"), "output_blend", {".blend"}, source
            )
            original = _object(bpy, args.get("source_object"))
            destination = _object(bpy, args.get("target_object"))
            if original == destination:
                raise ValueError("source and target must be different objects")
            before = set(bpy.data.objects)
            try:
                result = transfer_attributes(original, destination, args.get("options"))
                if result.get("status") == "failed":
                    raise ValueError(
                        "Attribute transfer failed: "
                        + json.dumps(result, allow_nan=False)
                    )
                _save_blend(bpy, target)
            except Exception:
                for obj in set(bpy.data.objects) - before:
                    data = obj.data
                    bpy.data.objects.remove(obj, do_unlink=True)
                    if (
                        data is not None
                        and data.users == 0
                        and isinstance(data, bpy.types.Mesh)
                    ):
                        bpy.data.meshes.remove(data)
                raise
            return {
                "ok": True,
                "result": {
                    **result,
                    "output_blend": str(target),
                    "originals_preserved": True,
                },
            }
        if command == "workspace_call":
            from mesh_repair_advanced.workspace import WorkspaceManager

            directory = _path(args.get("workspace_root"), "workspace_root")
            method = args.get("method")
            if method not in {
                "open",
                "inspect",
                "apply",
                "apply_batch",
                "verify",
                "finalize",
                "elements",
                "explore",
                "fork",
                "restore",
                "compare",
                "export",
                "list_sessions",
                "get_result",
                "capabilities",
                "benchmark",
                "set_backend",
            }:
                raise ValueError("Unsupported workspace method")
            options = args.get("arguments", {})
            if not isinstance(options, dict):
                raise ValueError("workspace arguments must be an object")
            manager = WorkspaceManager(
                str(directory), blender_executable=bpy.app.binary_path
            )
            return {"ok": True, "result": getattr(manager, method)(**options)}
        if command == "scene_info":
            objects = []
            for obj in bpy.context.scene.objects:
                info = {
                    "name": obj.name,
                    "type": obj.type,
                    "visible": not obj.hide_get(),
                    "matrix_world": [list(row) for row in obj.matrix_world],
                }
                if obj.type == "MESH":
                    info.update(
                        {
                            "num_vertices": len(obj.data.vertices),
                            "num_polygons": len(obj.data.polygons),
                            "dimensions": list(obj.dimensions),
                            "materials": [
                                m.name if m else None for m in obj.data.materials
                            ],
                            "modifiers": [
                                {"name": m.name, "type": m.type} for m in obj.modifiers
                            ],
                        }
                    )
                objects.append(info)
            return {
                "ok": True,
                "result": {
                    "blend_path": bpy.data.filepath or None,
                    "blender_version": bpy.app.version_string,
                    "scene": bpy.context.scene.name,
                    "active_object": bpy.context.active_object.name
                    if bpy.context.active_object
                    else None,
                    "objects": objects,
                },
            }
        if command == "snapshot":
            from mesh_repair_advanced.adapters.blender import from_object

            evaluated = args.get("evaluated", False)
            if type(evaluated) is not bool:
                raise ValueError("evaluated must be boolean")
            obj = _object(bpy, args.get("object_name"))
            target = _output(args.get("output_path"), "output_path", {".npz"}, source)
            mesh = from_object(obj, evaluated=evaluated)
            mesh.metadata["source_blend_path"] = bpy.data.filepath or None
            _snapshot(mesh, target)
            return {
                "ok": True,
                "result": {
                    "object_name": obj.name,
                    "snapshot_path": str(target),
                    "fingerprint": mesh.fingerprint(),
                    "num_vertices": len(mesh.vertices),
                    "num_faces": len(mesh.faces),
                    "metadata": mesh.metadata,
                },
            }
        if command == "apply_candidate":
            from mesh_repair_advanced.io import load_mesh

            geometry_only = args.get("geometry_only", False)
            hide_original = args.get("hide_original", False)
            if type(geometry_only) is not bool or type(hide_original) is not bool:
                raise ValueError("geometry_only/hide_original must be boolean")
            obj = _object(bpy, args.get("object_name"))
            target = _output(
                args.get("output_blend"), "output_blend", {".blend"}, source
            )
            candidate = _path(
                args.get("candidate_path"), "candidate_path", {".npz"}, must_exist=True
            )
            mesh = load_mesh(candidate)
            duplicate = _apply_candidate(
                obj, mesh, name=args.get("name"), geometry_only=geometry_only
            )
            old_hidden = obj.hide_get()
            old_render = obj.hide_render
            try:
                if hide_original:
                    obj.hide_set(True)
                    obj.hide_render = True
                _save_blend(bpy, target)
            except Exception:
                obj.hide_set(old_hidden)
                obj.hide_render = old_render
                data = duplicate.data
                bpy.data.objects.remove(duplicate, do_unlink=True)
                if data.users == 0:
                    bpy.data.meshes.remove(data)
                raise
            return {
                "ok": True,
                "result": {
                    "output_blend": str(target),
                    "original_object": obj.name,
                    "candidate_object": duplicate.name,
                    "original_preserved": True,
                    "original_hidden": hide_original,
                    "attribute_loss": bool(
                        duplicate.get("repair_attribute_loss", False)
                    ),
                },
            }
        if command in ("observe", "observe_mesh"):
            from mesh_repair_advanced.observation import observe_object

            output_dir = _path(args.get("output_dir"), "output_dir")
            options = {
                k: args[k]
                for k in (
                    "views",
                    "resolution",
                    "overlays",
                    "reference_bounds",
                    "samples",
                )
                if k in args
            }
            temporary = None
            try:
                if command == "observe_mesh":
                    from mesh_repair_advanced.io import load_mesh

                    mesh = load_mesh(
                        _path(
                            args.get("mesh_path"),
                            "mesh_path",
                            {".npz"},
                            must_exist=True,
                        )
                    )
                    data = bpy.data.meshes.new("__Repair_Observation_Input")
                    data.from_pydata(mesh.vertices.tolist(), [], mesh.faces.tolist())
                    data.update()
                    temporary = bpy.data.objects.new("__Repair_Observation_Input", data)
                    bpy.context.scene.collection.objects.link(temporary)
                    obj = temporary
                else:
                    obj = _object(bpy, args.get("object_name"))
                    if args.get("candidate_path"):
                        from mesh_repair_advanced.io import load_mesh

                        geometry_only = args.get("geometry_only", False)
                        if type(geometry_only) is not bool:
                            raise ValueError("geometry_only must be boolean")
                        mesh = load_mesh(
                            _path(
                                args["candidate_path"],
                                "candidate_path",
                                {".npz"},
                                must_exist=True,
                            )
                        )
                        temporary = _apply_candidate(
                            obj, mesh, geometry_only=geometry_only
                        )
                        obj = temporary
                return {
                    "ok": True,
                    "result": observe_object(obj, str(output_dir), **options),
                }
            finally:
                if temporary is not None:
                    data = temporary.data
                    bpy.data.objects.remove(temporary, do_unlink=True)
                    if data.users == 0:
                        bpy.data.meshes.remove(data)
        if command == "import_asset":
            if live:
                raise ValueError(
                    "Import into a live scene is not enabled; import offline and explicitly open the result"
                )
            asset = _path(
                args.get("asset_path"),
                "asset_path",
                {".glb", ".gltf", ".obj", ".ply", ".stl"},
                must_exist=True,
            )
            normalize = args.get("normalize_seams", False)
            if type(normalize) is not bool:
                raise ValueError("normalize_seams must be boolean")
            target = _output(
                args.get("output_blend"), "output_blend", {".blend"}, source or asset
            )
            if source is None:
                for obj in list(bpy.data.objects):
                    bpy.data.objects.remove(obj, do_unlink=True)
            before = set(bpy.data.objects)
            if asset.suffix.lower() in (".glb", ".gltf"):
                status = bpy.ops.import_scene.gltf(filepath=str(asset))
            elif asset.suffix.lower() == ".obj":
                status = bpy.ops.wm.obj_import(filepath=str(asset))
            elif asset.suffix.lower() == ".ply":
                status = bpy.ops.wm.ply_import(filepath=str(asset))
            else:
                status = bpy.ops.wm.stl_import(filepath=str(asset))
            if "FINISHED" not in status:
                raise RuntimeError(f"Asset importer failed: {status}")
            imported = [o.name for o in bpy.data.objects if o not in before]
            if not any(bpy.data.objects[name].type == "MESH" for name in imported):
                raise ValueError("Imported asset contains no mesh objects")
            normalized = []
            if normalize:
                from mesh_repair_advanced.runtime.seams import normalize_object_seams

                for name in imported:
                    if bpy.data.objects[name].type == "MESH":
                        normalized.append(
                            normalize_object_seams(bpy.data.objects[name])
                        )
            _save_blend(bpy, target)
            return {
                "ok": True,
                "result": {
                    "output_blend": str(target),
                    "imported_objects": imported,
                    "asset_path": str(asset),
                    "seam_normalization": normalized,
                },
            }
        if command == "build_from_code":
            if live or not allow_code_execution:
                raise ValueError(
                    "Trusted source-code execution is disabled on this channel"
                )
            code = args.get("code")
            if not isinstance(code, str) or not code or len(code.encode()) > 256 * 1024:
                raise ValueError("code must be a non-empty string of at most 256 KiB")
            directory = _path(args.get("working_dir"), "working_dir")
            directory.mkdir(parents=True, exist_ok=True)
            target = _output(args.get("output_blend"), "output_blend", {".blend"})
            digest = hashlib.sha256(code.encode()).hexdigest()
            audit = directory / f"build_{digest}.py"
            if audit.exists():
                if audit.read_text(encoding="utf-8") != code:
                    raise ValueError("Audit code file hash collision")
            else:
                with audit.open("x", encoding="utf-8") as stream:
                    stream.write(code)
            old_directory = Path.cwd()
            try:
                os.chdir(directory)
                bpy.ops.wm.read_factory_settings(use_empty=True)
                exec(
                    compile(code, str(audit), "exec"),
                    {"bpy": bpy, "__name__": "__main__", "__file__": str(audit)},
                )
            finally:
                os.chdir(old_directory)
            _save_blend(bpy, target)
            return {
                "ok": True,
                "result": {
                    "output_blend": str(target),
                    "source_code_path": str(audit),
                    "source_code_sha256": digest,
                    "execution_boundary": "Trusted local code in an isolated process; not an OS security sandbox",
                },
            }
        raise ValueError("Unknown Blender command")
    except Exception as exc:
        return _failure(
            getattr(exc, "code", "blender_command_failed"),
            exc,
            error_type=type(exc).__name__,
            traceback=traceback.format_exc()[-8192:],
            **recovery_fields(exc),
        )


def main():
    if "--" not in sys.argv:
        raise ValueError("Worker expects request and response paths after --")
    paths = sys.argv[sys.argv.index("--") + 1 :]
    if len(paths) != 2:
        raise ValueError("Worker expects exactly request and response paths")
    request_path, response_path = map(Path, paths)
    try:
        if request_path.stat().st_size > 1024 * 1024:
            raise ValueError("Request exceeds 1 MiB")
        request = json.loads(request_path.read_text(encoding="utf-8"))
        if not isinstance(request, dict) or set(request) - {
            "command",
            "arguments",
            "allow_code_execution",
        }:
            raise ValueError("Invalid request envelope")
        result = execute_command(
            request.get("command"),
            request.get("arguments"),
            allow_code_execution=request.get("allow_code_execution") is True,
        )
    except Exception as exc:
        result = _failure("worker_request_error", exc)
    response_path.write_text(json.dumps(result, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
