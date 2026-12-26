"""Meaningful transport/asset boundaries; optional format dependency tests are skipped."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from mesh_repair_advanced import MeshData
from mesh_repair_advanced.io import AssetIOError, load_mesh, save_mesh
from mesh_repair_advanced.tools import (
    dispatch_tool,
    inspect_mesh,
    list_repair_tools,
    repair_mesh,
)


class AssetAndToolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.mesh = MeshData(
            np.asarray([[0.0, 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]),
            np.asarray([[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]]),
            {"label": "四面体"},
        )
        self.source = self.root / "input.npz"
        save_mesh(self.mesh, self.source)

    def tearDown(self):
        self.tmp.cleanup()

    def test_npz_roundtrip_and_input_protection(self):
        loaded = load_mesh(self.source)
        np.testing.assert_array_equal(loaded.vertices, self.mesh.vertices)
        self.assertEqual(loaded.metadata["label"], "四面体")
        with self.assertRaises(AssetIOError):
            save_mesh(loaded, self.source, overwrite=True)
        alias = self.root / "alias.npz"
        alias.symlink_to(self.source)
        with self.assertRaises(AssetIOError):
            save_mesh(loaded, alias, overwrite=True)
        output = self.root / "output.npz"
        save_mesh(loaded, output)
        with self.assertRaises(AssetIOError):
            save_mesh(loaded, output)
        save_mesh(loaded, output, overwrite=True)

    def test_pickle_and_malformed_assets_rejected(self):
        evil = self.root / "object.npz"
        np.savez(
            evil,
            vertices=np.asarray([{"unsafe": "object"}], dtype=object),
            faces=self.mesh.faces,
        )
        with self.assertRaises(AssetIOError):
            load_mesh(evil)
        with self.assertRaises(AssetIOError):
            load_mesh(self.root / "scene.blend")
        with self.assertRaises(AssetIOError):
            load_mesh("https://example.org/mesh.glb")
        channels = self.root / "with_uv.npz"
        np.savez(
            channels,
            vertices=self.mesh.vertices,
            faces=self.mesh.faces,
            uv=np.zeros((4, 2)),
        )
        with self.assertRaises(AssetIOError):
            load_mesh(channels)
        self.assertEqual(
            load_mesh(channels, geometry_only=True).metadata["source_attributes"],
            ["uv"],
        )

    def test_inspection_does_not_modify_source(self):
        original = self.source.read_bytes()
        response = inspect_mesh(str(self.source), backend="numpy")
        self.assertEqual(response["diagnostics"]["num_faces"], 4)
        self.assertEqual(self.source.read_bytes(), original)

    def test_tools_execute_real_npz_repair_and_keep_unknown_checks(self):
        output = self.root / "result.npz"
        response = repair_mesh(str(self.source), str(output), backend="numpy")
        self.assertTrue(output.is_file())
        self.assertEqual(response["status"], "needs_review")
        self.assertEqual(load_mesh(output).vertices.shape, (4, 3))
        self.assertEqual(response["output_path"], str(output.resolve()))

    def test_invalid_tool_arguments_and_code_are_not_executed(self):
        target = self.root / "rejected.npz"
        reply = dispatch_tool(
            {
                "name": "mesh_repair",
                "arguments": {
                    "input_path": str(self.source),
                    "output_path": str(target),
                    "backend": "numpy",
                    "operations": [{"operation": "union_components"}],
                },
            }
        )
        self.assertFalse(reply["ok"])
        self.assertEqual(reply["error"]["code"], "repair_failed")
        self.assertFalse(target.exists())
        self.assertFalse(
            dispatch_tool(
                {"name": "exec", "arguments": {"code": "raise SystemExit()"}}
            )["ok"]
        )
        self.assertFalse(
            dispatch_tool(
                {
                    "name": "mesh_inspect",
                    "arguments": {"input_path": str(self.source), "extra": 1},
                }
            )["ok"]
        )
        self.assertFalse(
            dispatch_tool(
                {
                    "name": "mesh_repair",
                    "arguments": {
                        "input_path": str(self.source),
                        "output_path": str(self.source),
                    },
                }
            )["ok"]
        )
        self.assertFalse(
            dispatch_tool(
                {
                    "name": "mesh_repair",
                    "arguments": {
                        "input_path": str(self.source),
                        "output_path": str(self.root / "unused.npz"),
                        "geometry_only": "false",
                    },
                }
            )["ok"]
        )
        self.assertTrue(
            all(
                x["parameters"]["additionalProperties"] is False
                for x in list_repair_tools()
            )
        )

    def test_instance_transforms_reflection_and_attribute_gate(self):
        class Geometry:
            vertices = np.asarray([[0.0, 0, 0], [1, 0, 0], [0, 1, 0]])
            faces = np.asarray([[0, 1, 2]])
            visual = SimpleNamespace(kind=None)

        class Scene:
            geometry = {"mesh": Geometry()}
            graph = {
                "a": (np.eye(4), "mesh"),
                "b": (
                    np.asarray(
                        [[-1.0, 0, 0, 4], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
                    ),
                    "mesh",
                ),
            }

        class Graph(dict):
            nodes_geometry = ["a", "b"]

        Scene.graph = Graph(Scene.graph)
        scene = Scene()
        fake = SimpleNamespace(
            __version__="4.0.0",
            Trimesh=Geometry,
            Scene=Scene,
            load=lambda *a, **k: scene,
            transform_points=lambda v, t: v @ t[:3, :3].T + t[:3, 3],
        )
        asset = self.root / "scene.glb"
        asset.write_bytes(b"fixture uses a fake loader")
        with patch.dict(sys.modules, {"trimesh": fake}):
            with self.assertRaises(AssetIOError):
                load_mesh(asset)
            loaded = load_mesh(asset, geometry_only=True)
            self.assertEqual(len(loaded.vertices), 6)
            np.testing.assert_array_equal(
                loaded.vertices[3:], [[4, 0, 0], [3, 0, 0], [4, 1, 0]]
            )
            np.testing.assert_array_equal(loaded.faces[1], [5, 4, 3])
            self.assertEqual(len(loaded.metadata["source_objects"]), 2)
            Geometry.visual = SimpleNamespace(kind="texture")
            with self.assertRaises(AssetIOError):
                load_mesh(asset)
            self.assertIn(
                "texture",
                load_mesh(asset, geometry_only=True).metadata["source_attributes"],
            )

    def test_jsonl_workers_and_invalid_json(self):
        requests = (
            "not-json\n"
            + json.dumps(
                {
                    "id": "check",
                    "name": "mesh_inspect",
                    "arguments": {"input_path": str(self.source), "backend": "numpy"},
                }
            )
            + "\n"
        )
        run = subprocess.run(
            [
                sys.executable,
                "-m",
                "mesh_repair_advanced",
                "serve",
                "--max-requests",
                "2",
            ],
            input=requests,
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        lines = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertFalse(lines[0]["ok"])
        self.assertTrue(lines[1]["ok"], lines[1])
        self.assertEqual(lines[1]["id"], "check")

    def test_cli_report_cannot_overwrite_input(self):
        before = self.source.read_bytes()
        run = subprocess.run(
            [
                sys.executable,
                "-m",
                "mesh_repair_advanced",
                "repair",
                str(self.source),
                "--backend",
                "numpy",
                "--output",
                str(self.root / "new.npz"),
                "--report",
                str(self.source),
                "--overwrite",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertNotEqual(run.returncode, 0)
        self.assertEqual(self.source.read_bytes(), before)
        self.assertFalse((self.root / "new.npz").exists())

    def test_blender_attribute_export_requires_opt_in(self):
        self.mesh.metadata["blender_source"] = {
            "uv_layers": ["UVMap"],
            "materials": ["Wax"],
        }
        output = self.root / "blender_geometry.npz"
        with self.assertRaises(AssetIOError):
            save_mesh(self.mesh, output)
        self.mesh.metadata["geometry_only"] = True
        save_mesh(self.mesh, output)
        self.assertTrue(output.is_file())

    def test_worker_failure_and_timeout_are_structured(self):
        from mesh_repair_advanced.__main__ import _worker

        request = {"id": "x", "name": "mesh_capabilities", "arguments": {}}
        with patch(
            "mesh_repair_advanced.__main__.subprocess.run",
            side_effect=subprocess.TimeoutExpired("worker", 0.01),
        ):
            self.assertEqual(_worker(request, 0.01)["error"]["code"], "timeout")
        with patch(
            "mesh_repair_advanced.__main__.subprocess.run",
            return_value=subprocess.CompletedProcess([], -11, "", "native crash"),
        ):
            self.assertEqual(_worker(request, 1)["error"]["code"], "worker_failed")

    def test_real_stl_exchange(self):
        stl = self.root / "exchange.stl"
        save_mesh(self.mesh, stl)
        loaded = load_mesh(stl)
        self.assertEqual(len(loaded.vertices), 4)
        np.testing.assert_array_equal(
            loaded.vertices[loaded.faces], self.mesh.vertices[self.mesh.faces]
        )
        facts = inspect_mesh(str(stl), backend="numpy")["diagnostics"]
        self.assertEqual(facts["num_components"], 1)
        self.assertTrue(facts["is_closed"])

    @unittest.skipUnless(importlib.util.find_spec("trimesh"), "trimesh is optional")
    def test_stl_export_interoperates_with_trimesh(self):
        import trimesh

        path = save_mesh(self.mesh, self.root / "exchange.stl")
        third_party = trimesh.load(str(path), process=False)
        np.testing.assert_array_equal(
            third_party.triangles, self.mesh.vertices[self.mesh.faces]
        )
        np.testing.assert_allclose(
            third_party.face_normals[-1], np.ones(3) / np.sqrt(3)
        )

    def test_stl_with_per_face_data_requires_consent(self):
        stl = self.root / "tagged.stl"
        save_mesh(self.mesh, stl)
        with stl.open("r+b") as stream:
            # Header (80), triangle count (4), normal and vertices (48).
            stream.seek(132)
            stream.write(bytes.fromhex("0180"))
        with self.assertRaisesRegex(AssetIOError, "face_attributes"):
            load_mesh(stl)
        geometry = load_mesh(stl, geometry_only=True)
        self.assertIn("face_attributes", geometry.metadata["source_attributes"])


if __name__ == "__main__":
    unittest.main()
