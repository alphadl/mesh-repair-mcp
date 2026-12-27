"""Run Auto on your own triangle mesh and require a Blender import check."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

import numpy as np


def _worker(source, folder):
    """Run inside a clean Blender process, independently of the host package."""
    import bpy

    bpy.ops.wm.read_factory_settings(use_empty=True)
    ext = source.suffix.lower()
    if ext == ".npz":
        with np.load(source, allow_pickle=False) as data:
            mesh = bpy.data.meshes.new("Readback")
            mesh.from_pydata(data["vertices"].tolist(), [], data["faces"].tolist())
            mesh.update()
        route = "numpy_to_blender_mesh"
    else:
        options = dict(filepath=str(source), forward_axis="Y", up_axis="Z")
        if ext == ".stl":
            bpy.ops.wm.stl_import(**options, use_scene_unit=False)
            route = "wm.stl_import"
        elif ext == ".obj":
            bpy.ops.wm.obj_import(**options)
            route = "wm.obj_import"
        else:
            raise ValueError("Expected STL, plain OBJ or NPZ")
        obj, = bpy.context.scene.objects
        if obj.type != "MESH" or not obj.matrix_world.is_identity:
            raise ValueError("Expected a single mesh with an identity transform")
        mesh = obj.data
    if mesh.validate() or any(p.loop_total != 3 for p in mesh.polygons):
        raise ValueError("Blender modified the mesh or found non-triangular faces")
    vertices = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    faces = np.empty(len(mesh.loops), dtype=np.int32)
    mesh.vertices.foreach_get("co", vertices)
    mesh.loops.foreach_get("vertex_index", faces)
    np.savez(folder / "import.npz", vertices=vertices.reshape(-1, 3), faces=faces.reshape(-1, 3))
    with (folder / "worker.json").open("x", encoding="utf-8") as f:
        json.dump({"version": bpy.app.version_string, "route": route}, f)


def _readback(path, folder, blender, acceptance, profile, reference_path):
    from mesh_repair_advanced.auto_repair import _read
    from mesh_repair_advanced.cad import mesh_check
    from mesh_repair_advanced.runtime.runner import resolve_blender_executable
    from mesh_repair_advanced.stl import check_stl

    executable = resolve_blender_executable(blender or os.getenv("AGENTIC_MESH_BLENDER") or None)
    if not executable:
        raise ValueError("Set --blender to the Blender executable.")
    proc = subprocess.run(
        [executable, "-b", "--factory-startup", "--disable-autoexec", "--python-exit-code",
         "1", "--python", str(Path(__file__).resolve()), "--", str(path), str(folder)],
        capture_output=True, timeout=120,
    )
    if proc.returncode:
        tail = (proc.stdout + proc.stderr).decode(errors="replace")[-1000:]
        raise ValueError(f"Blender import failed ({proc.returncode}): {tail}")
    result = json.loads((folder / "worker.json").read_text(encoding="utf-8"))
    native = folder / "import.npz"
    expected, actual = _read(path), _read(native)
    if path.suffix.lower() != ".stl":
        if not (np.array_equal(expected.faces, actual.faces)
                and np.array_equal(expected.vertices.astype(np.float32), actual.vertices)):
            raise ValueError("Blender changed the indexed triangles beyond float32 conversion")
        if len(np.unique(actual.vertices, axis=0)) < len(np.unique(expected.vertices, axis=0)):
            raise ValueError("Blender rounding merged distinct vertex positions")
    # OBJ and NPZ preserve indices, but rounding can still reverse a face.
    # Reuse the STL corner-by-corner coordinates and normal direction checks.
    check_stl(expected.vertices, expected.faces, actual)
    checked = mesh_check(native, acceptance=acceptance, profile=profile, reference_path=reference_path)
    checked.pop("input_path")
    result.update(checked)
    return result


def run(source, directory, *, acceptance=None, profile="solid", blender=None,
        language="en", reference_path=None, restore_missing=False):
    from agentic_mesh.blender import _sha
    from mesh_repair_advanced.auto_repair import _local_path, _new_directory, _read, auto_repair
    from mesh_repair_advanced.visual_report import render_report

    source = _local_path(source)
    if not source.is_file() or source.suffix.lower() not in {".stl", ".obj", ".npz"}:
        raise ValueError("Choose a local STL, plain triangle OBJ or geometry NPZ")
    digest = _sha(source)
    reference = {}
    if reference_path is not None:
        reference_path = _local_path(reference_path)
        reference_digest = _sha(reference_path)
        reference = dict(reference_path=reference_path, restore_missing=restore_missing)
    elif restore_missing:
        raise ValueError("--restore-missing requires --reference")
    directory = _new_directory(source, directory)
    with TemporaryDirectory(dir=directory) as folder:
        stage = Path(folder)
        data = auto_repair(source, output_dir=stage / "auto", acceptance=acceptance,
                           profile=profile, language=language, **reference)
        data.update(input_sha256=digest, auto_status=data["status"], blender={"status": "skipped"})
        report = Path(data["report_path"])
        html = report.read_text(encoding="utf-8")
        target = None
        if data["status"] == "ready":
            if data["export_verified"] and data["output_path"]:
                candidate = Path(data["output_path"])
                target = directory / candidate.name
            elif data["reason"] == "already_ready" and not data["output_path"]:
                candidate = source
            else:
                raise ValueError("Inconsistent Auto delivery evidence")
            candidate_hash = _sha(candidate)
            mesh = _read(candidate)
            if mesh.fingerprint() != (data["after"] or data["before"])["fingerprint"]:
                raise ValueError("Geometry changed after Auto verification")
            try:
                evidence = _readback(candidate, stage, blender, data["acceptance"],
                                     profile, reference_path)
            except (ValueError, OSError, subprocess.TimeoutExpired) as error:
                evidence = {"status": "error", "error": str(error)}
            data["blender"] = evidence
            if _sha(candidate) != candidate_hash:
                raise ValueError("Geometry changed during Blender import")
            if evidence["status"] != "ready":
                status = "needs_review" if evidence["status"] == "needs_review" else "failed"
                data.update(status=status, reason="export_mismatch", output_path=None,
                            export_verified=False)
                reasons = evidence.get("failed_checks", []) + evidence.get("unknown_checks", [])
                detail = evidence.get("error") or ", ".join(reasons) or evidence["status"]
                data.pop("output_sha256", None)
                data["details"].append("Blender import check: " + detail)
                if data["after"]:
                    data["after"]["input_path"] = None
                    data["face_changes"]["target"] = "withheld_candidate"
                html = render_report(data, _read(source), mesh if target else None)
                target = None
            elif target:
                data.update(output_path=str(target), output_sha256=candidate_hash)
                data["after"]["input_path"] = str(target)

        if _sha(source) != digest:
            raise ValueError("Input changed during review")
        if reference_path is not None and _sha(reference_path) != reference_digest:
            raise ValueError("Reference changed during review")
        changes = data.get("face_changes")
        if changes and changes["csv_path"]:
            csv = directory / "face_changes.csv"
            os.link(changes["csv_path"], csv)
            changes["csv_path"] = str(csv)
        data.update(report_path=str(directory / "report.html"), json_path=str(directory / "report.json"))
        _local_path(directory)
        if target:
            os.link(candidate, target)
        with Path(data["report_path"]).open("x", encoding="utf-8") as stream:
            stream.write(html)
        with Path(data["json_path"]).open("x", encoding="utf-8") as stream:
            json.dump(data, stream, allow_nan=False, indent=2)
            stream.write("\n")
        return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("directory", type=Path, help="New output directory")
    parser.add_argument("--blender")
    parser.add_argument("--contract", type=Path, help="Fixed acceptance criteria in JSON")
    parser.add_argument("--reference", type=Path, help="Trusted matching reference geometry")
    parser.add_argument("--restore-missing", action="store_true", help="Restore proven missing faces")
    parser.add_argument("--profile", choices=("solid", "surface"), default="solid")
    parser.add_argument("--lang", choices=("en", "zh"), default="en")
    args = parser.parse_args()
    try:
        from agentic_mesh.interfaces import _read_contract

        contract = _read_contract(args.contract)
        result = run(args.source, args.directory, acceptance=contract, profile=args.profile,
                     blender=args.blender, language=args.lang,
                     reference_path=args.reference, restore_missing=args.restore_missing)
    except (ValueError, TypeError, OSError, RuntimeError, OverflowError) as error:
        print(json.dumps({"status": "error", "error": str(error)}))
        return 2
    print(json.dumps({k: result[k] for k in ("status", "reason", "export_verified",
                                             "output_path", "report_path", "json_path")}))
    return {"ready": 0, "failed": 1, "needs_review": 3}[result["status"]]


if __name__ == "__main__":
    if "bpy" in sys.modules and "--" in sys.argv:
        _worker(*map(Path, sys.argv[sys.argv.index("--") + 1:]))
    else:
        sys.exit(main())
