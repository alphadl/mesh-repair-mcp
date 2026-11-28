"""Actual subprocess Blender exchange plus bounded protocol/liveness contracts."""

from __future__ import annotations
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from mesh_repair_advanced.runtime import BlenderRunner, LiveBlenderClient
from mesh_repair_advanced.runtime.live import _write_exclusive

BLENDER = shutil.which("blender") or (
    "/Applications/Blender.app/Contents/MacOS/Blender"
    if Path("/Applications/Blender.app/Contents/MacOS/Blender").is_file()
    else None
)


class RuntimeProtocolTests(unittest.TestCase):
    def test_missing_executable_invalid_arguments_and_disabled_code(self):
        runner = BlenderRunner("/does/not/exist")
        self.assertEqual(
            runner.call("scene_info")["error"]["code"], "blender_unavailable"
        )
        self.assertEqual(runner.call("bad")["error"]["code"], "invalid_command")
        self.assertEqual(
            runner.call("scene_info", {"a": float("nan")})["error"]["code"],
            "invalid_arguments",
        )
        self.assertEqual(
            runner.call("build_from_code", {})["error"]["code"],
            "code_execution_disabled",
        )
        with self.assertRaises(ValueError):
            BlenderRunner(timeout=float("nan"))

    def test_headless_timeout_is_not_success(self):
        runner = BlenderRunner(sys.executable, timeout=0.001)
        reply = runner.call("scene_info")
        self.assertFalse(reply["ok"])
        self.assertIn(reply["error"]["code"], ("timeout", "worker_failed"))

    def test_outer_worker_interrupt_terminates_blender_child(self):
        class InterruptedChild:
            pid = 123456

            def poll(self):
                return None

            def wait(self, timeout=None):
                if timeout != 5:
                    raise SystemExit("outer worker terminated")
                return -9

        child = InterruptedChild()
        with (
            patch(
                "mesh_repair_advanced.runtime.runner.subprocess.Popen",
                return_value=child,
            ),
            patch("mesh_repair_advanced.runtime.runner.os.killpg") as kill,
        ):
            with self.assertRaises(SystemExit):
                BlenderRunner(sys.executable).call("scene_info")
            self.assertTrue(kill.called)

    def test_live_absent_and_disabled_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            client = LiveBlenderClient(directory, timeout=0.1)
            self.assertEqual(
                client.call("scene_info")["error"]["code"], "live_bridge_unavailable"
            )
            self.assertEqual(
                client.call("build_from_code", {})["error"]["code"],
                "live_command_disabled",
            )
            self.assertEqual(
                client.result("../outside")["error"]["code"], "invalid_request_id"
            )

    def test_live_completed_result_is_recoverable_and_pending_timeout_cancels(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("inbox", "outbox", "processing"):
                (root / name).mkdir()
            (root / "bridge.json").write_text(
                json.dumps({"status": "running", "token": "test-token"})
            )
            client = LiveBlenderClient(root, timeout=0.02)
            response = client.call("scene_info")
            self.assertEqual(response["error"]["code"], "live_timeout")
            self.assertTrue(response["error"]["pending_request_cancelled"])
            identifier = response["error"]["request_id"]
            _write_exclusive(
                root / "outbox" / f"{identifier}.json",
                {"ok": True, "result": {"objects": []}},
            )
            self.assertTrue(client.result(identifier)["ok"])
            self.assertTrue(client.result(identifier)["ok"])

    def test_filequeue_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.json"
            _write_exclusive(path, {"id": 1})
            with self.assertRaises(FileExistsError):
                _write_exclusive(path, {"id": 2})
            self.assertEqual(json.loads(path.read_text()), {"id": 1})

    def test_outer_interrupt_cancels_queued_live_request(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("inbox", "outbox", "processing"):
                (root / name).mkdir()
            (root / "bridge.json").write_text(
                json.dumps({"status": "running", "token": "test-token"})
            )
            with patch(
                "mesh_repair_advanced.runtime.live.time.sleep",
                side_effect=SystemExit("outer worker terminated"),
            ):
                with self.assertRaises(SystemExit):
                    LiveBlenderClient(root).call("scene_info")
            self.assertFalse(list((root / "inbox").glob("*.json")))


@unittest.skipUnless(BLENDER, "Blender executable is optional")
class BlenderRuntimeIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="mesh-runtime-tests-")
        cls.root = Path(cls.temporary.name)
        cls.runner = BlenderRunner(BLENDER, timeout=40, allow_code_execution=True)
        cls.source = cls.root / "source.blend"
        code = """import bpy
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=2)
bpy.context.object.name='FixtureCube'
material=bpy.data.materials.new('FixtureMaterial')
bpy.context.object.data.materials.append(material)
"""
        response = cls.runner.call(
            "build_from_code",
            {
                "code": code,
                "output_blend": str(cls.source),
                "working_dir": str(cls.root / "code"),
            },
        )
        if not response["ok"]:
            raise RuntimeError(response)
        cls.snapshot = cls.root / "snapshot.npz"
        response = cls.runner.call(
            "snapshot",
            {
                "blend_path": str(cls.source),
                "object_name": "FixtureCube",
                "output_path": str(cls.snapshot),
            },
        )
        if not response["ok"]:
            raise RuntimeError(response)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()

    def test_scene_info_and_snapshot_use_real_blender(self):
        response = self.runner.call("scene_info", {"blend_path": str(self.source)})
        self.assertTrue(response["ok"], response)
        self.assertIn("FixtureCube", [x["name"] for x in response["result"]["objects"]])
        with np.load(self.snapshot, allow_pickle=False) as data:
            self.assertEqual(data["vertices"].shape, (8, 3))
            self.assertEqual(data["faces"].shape, (12, 3))
            metadata = json.loads(data["metadata_json"].item())
            self.assertEqual(
                metadata["blender_source"]["materials"], ["FixtureMaterial"]
            )

    def test_observation_renders_actual_candidate_and_naked_mesh(self):
        arguments = {
            "blend_path": str(self.source),
            "object_name": "FixtureCube",
            "candidate_path": str(self.snapshot),
            "output_dir": str(self.root / "observations"),
            "views": ["front"],
            "resolution": 32,
            "samples": 1,
        }
        reply = self.runner.call("observe", arguments)
        self.assertTrue(reply["ok"], reply)
        image = Path(reply["result"]["images"][0]["path"])
        self.assertEqual(image.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")
        reply = self.runner.call(
            "observe_mesh",
            {
                "mesh_path": str(self.snapshot),
                "output_dir": str(self.root / "observations"),
                "views": ["front"],
                "resolution": 32,
                "samples": 1,
            },
        )
        self.assertTrue(reply["ok"], reply)
        self.assertNotEqual(reply["result"]["images"][0]["path"], str(image))

    def test_apply_candidate_preserves_source_and_rejects_overwrite(self):
        before = self.source.read_bytes()
        with np.load(self.snapshot, allow_pickle=False) as data:
            vertices = data["vertices"].copy()
            faces = data["faces"].copy()
            metadata = json.loads(data["metadata_json"].item())
        metadata["topology_preserved"] = True
        candidate = self.root / "candidate.npz"
        with candidate.open("wb") as stream:
            np.savez_compressed(
                stream,
                vertices=vertices,
                faces=faces,
                metadata_json=json.dumps(metadata),
            )
        output = self.root / "applied.blend"
        response = self.runner.call(
            "apply_candidate",
            {
                "blend_path": str(self.source),
                "object_name": "FixtureCube",
                "candidate_path": str(candidate),
                "output_blend": str(output),
            },
        )
        self.assertTrue(response["ok"], response)
        self.assertEqual(self.source.read_bytes(), before)
        scene = self.runner.call("scene_info", {"blend_path": str(output)})
        names = [x["name"] for x in scene["result"]["objects"]]
        self.assertIn("FixtureCube", names)
        self.assertIn("FixtureCube_Repaired", names)
        self.assertFalse(
            self.runner.call(
                "apply_candidate",
                {
                    "blend_path": str(self.source),
                    "object_name": "FixtureCube",
                    "candidate_path": str(candidate),
                    "output_blend": str(output),
                },
            )["ok"]
        )

    def test_unavailable_object_and_snapshot_overwrite_are_structured(self):
        self.assertFalse(
            self.runner.call(
                "snapshot",
                {
                    "blend_path": str(self.source),
                    "object_name": "Missing",
                    "output_path": str(self.root / "missing.npz"),
                },
            )["ok"]
        )
        self.assertFalse(
            self.runner.call(
                "snapshot",
                {
                    "blend_path": str(self.source),
                    "object_name": "FixtureCube",
                    "output_path": str(self.snapshot),
                },
            )["ok"]
        )

    def test_workspace_call_uses_real_blender_backend_across_workers(self):
        directory = self.root / "workspace"

        def call(method, arguments):
            response = self.runner.call(
                "workspace_call",
                {
                    "workspace_root": str(directory),
                    "method": method,
                    "arguments": arguments,
                },
            )
            self.assertTrue(response["ok"], response)
            return response["result"]

        opened = call("open", {"input_path": str(self.snapshot), "backend": "blender"})
        identifier = opened["session_id"]
        inspected = call("inspect", {"session_id": identifier, "locate": False})
        self.assertEqual(inspected["diagnostics"]["num_vertices"], 8)
        applied = call("apply", {"session_id": identifier, "operation": "orient"})
        forked = call("fork", {"session_id": identifier})
        comparison = call(
            "compare", {"session_ids": [identifier, forked["session_id"]]}
        )
        self.assertIsInstance(comparison, dict)
        result = call("get_result", {"session_id": identifier})
        self.assertEqual(result["result"]["backend"], "blender")
        caps = call("capabilities", {"backend": "blender"})
        self.assertIn("voxel_remesh", str(caps))

    def test_naked_geometry_requires_explicit_loss_permission(self):
        candidate = self.root / "naked.npz"
        with np.load(self.snapshot, allow_pickle=False) as data:
            with candidate.open("wb") as stream:
                np.savez_compressed(
                    stream, vertices=data["vertices"], faces=data["faces"]
                )
        arguments = {
            "blend_path": str(self.source),
            "object_name": "FixtureCube",
            "candidate_path": str(candidate),
            "output_blend": str(self.root / "naked-output.blend"),
        }
        self.assertFalse(self.runner.call("apply_candidate", arguments)["ok"])
        arguments["geometry_only"] = True
        result = self.runner.call("apply_candidate", arguments)
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["result"]["attribute_loss"])

    def test_import_asset_preserves_actual_gltf_materials(self):
        exporter = """import bpy
bpy.ops.wm.read_factory_settings(use_empty=True)
bpy.ops.mesh.primitive_cube_add(size=2)
bpy.context.object.name='ImportedCube'
material=bpy.data.materials.new('ImportedWax')
bpy.context.object.data.materials.append(material)
bpy.ops.export_scene.gltf(filepath='fixture.glb',export_format='GLB')
"""
        response = self.runner.call(
            "build_from_code",
            {
                "code": exporter,
                "output_blend": str(self.root / "exporter.blend"),
                "working_dir": str(self.root / "exporter"),
            },
        )
        self.assertTrue(response["ok"], response)
        response = self.runner.call(
            "import_asset",
            {
                "asset_path": str(self.root / "exporter" / "fixture.glb"),
                "output_blend": str(self.root / "imported.blend"),
            },
        )
        self.assertTrue(response["ok"], response)
        scene = self.runner.call(
            "scene_info", {"blend_path": response["result"]["output_blend"]}
        )
        meshes = [x for x in scene["result"]["objects"] if x["type"] == "MESH"]
        self.assertEqual(len(meshes), 1)
        self.assertEqual(meshes[0]["materials"], ["ImportedWax"])

    def test_assembly_interactions_and_join_preserve_source_objects(self):
        code = """import bpy
bpy.ops.mesh.primitive_cube_add(size=2,location=(0,0,0))
bpy.context.object.name='AssemblyA'
bpy.ops.mesh.primitive_cube_add(size=2,location=(1,0,0))
bpy.context.object.name='AssemblyB'
"""
        scene = self.root / "assembly.blend"
        reply = self.runner.call(
            "build_from_code",
            {
                "code": code,
                "output_blend": str(scene),
                "working_dir": str(self.root / "assembly-code"),
            },
        )
        self.assertTrue(reply["ok"], reply)
        reply = self.runner.call(
            "inspect_interactions",
            {
                "blend_path": str(scene),
                "object_names": ["AssemblyA", "AssemblyB"],
                "limit": 10,
            },
        )
        self.assertTrue(reply["ok"], reply)
        output = self.root / "joined.blend"
        reply = self.runner.call(
            "combine_objects",
            {
                "blend_path": str(scene),
                "object_names": ["AssemblyA", "AssemblyB"],
                "mode": "join",
                "name": "AssemblyJoined",
                "output_blend": str(output),
            },
        )
        self.assertTrue(reply["ok"], reply)
        self.assertTrue(reply["result"]["originals_preserved"])
        actual = self.runner.call("scene_info", {"blend_path": str(output)})
        names = [o["name"] for o in actual["result"]["objects"]]
        self.assertTrue({"AssemblyA", "AssemblyB", "AssemblyJoined"} <= set(names))

    def test_actual_live_tick_authentication_and_no_source_replacement(self):
        # Explicitly install the timer in a separate headless scene, then invoke
        # its tick manually (headless scripts do not run the normal UI event loop).
        directory = self.root / "live"
        marker = self.root / "live-results.json"
        code = f"""import json,time
from pathlib import Path
from mesh_repair_advanced.runtime.live import install_live_bridge,stop_live_bridge,_BRIDGES,_write_exclusive
root=Path({str(directory)!r})
installed=install_live_bridge(root)
config=json.loads((root/'bridge.json').read_text())
identifier='a'*32
_write_exclusive(root/'inbox'/(identifier+'.json'),{{'id':identifier,'command':'scene_info','arguments':{{}},'token':config['token'],'expires_unix':time.time()+30}})
_BRIDGES[str(root.resolve())]['tick']()
valid=json.loads((root/'outbox'/(identifier+'.json')).read_text())
identifier='b'*32
_write_exclusive(root/'inbox'/(identifier+'.json'),{{'id':identifier,'command':'scene_info','arguments':{{}},'token':'wrong','expires_unix':time.time()+30}})
_BRIDGES[str(root.resolve())]['tick']()
invalid=json.loads((root/'outbox'/(identifier+'.json')).read_text())
identifier='c'*32
_write_exclusive(root/'inbox'/(identifier+'.json'),{{'id':identifier,'command':'snapshot','arguments':{{'output_path':str(root/'must-not-exist.npz')}},'token':config['token'],'expires_unix':time.time()-1}})
_BRIDGES[str(root.resolve())]['tick']()
expired=json.loads((root/'outbox'/(identifier+'.json')).read_text())
stopped=stop_live_bridge(root)
Path({str(marker)!r}).write_text(json.dumps({{'valid':valid,'invalid':invalid,'expired':expired,'expired_output_exists':(root/'must-not-exist.npz').exists(),'stopped':stopped,'installed':installed}}))
"""
        response = self.runner.call(
            "build_from_code",
            {
                "code": code,
                "output_blend": str(self.root / "live-test.blend"),
                "working_dir": str(self.root / "live-code"),
            },
        )
        self.assertTrue(response["ok"], response)
        data = json.loads(marker.read_text())
        self.assertTrue(data["valid"]["ok"])
        self.assertFalse(data["invalid"]["ok"])
        self.assertEqual(data["expired"]["error"]["code"], "live_request_expired")
        self.assertFalse(data["expired_output_exists"])
        self.assertNotIn("token", data["installed"])
        self.assertEqual(data["stopped"]["status"], "stopped")


if __name__ == "__main__":
    unittest.main()
