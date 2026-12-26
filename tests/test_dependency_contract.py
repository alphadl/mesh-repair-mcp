"""The advertised geometry readers and optional kernels should match the runtime."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agentic_mesh.doctor import doctor
from mesh_repair_advanced.agent_tools import dispatch_agent_tool
from mesh_repair_advanced.io import AssetIOError, load_mesh, save_mesh
from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.tools import capabilities, dispatch_tool


class DependencyContractTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.obj = self.root / "triangle.obj"
        self.obj.write_text("v 0 0 0\nv 0 1 0\nv 1 0 0\nf 1 2 3\n")

    def call(self, name, **args):
        return dispatch_agent_tool(
            {"name": name, "arguments": args}, workspace_root=str(self.root / "work")
        )

    def test_base_capabilities_distinguish_specialized_readers(self):
        with patch.dict(sys.modules, {"trimesh": None}):
            result = self.call("mesh_capabilities", backend="numpy")["result"]
            self.assertEqual(result["input_formats"], ["npz", "stl"])
            self.assertEqual(result["output_formats"], ["npz", "stl"])
            self.assertEqual(result["self_intersection_check"], "triangle_clipping_float64")
            self.assertFalse(result["optional_dependencies"]["trimesh"]["available"])
            tools = result["tool_formats"]
            self.assertIn("obj", tools["mesh_check"]["input"])
            self.assertIn("obj", tools["mesh_auto_repair"]["input"])
            self.assertEqual(tools["mesh_glb_audit"]["input"], ["glb"])
            self.assertEqual(tools["mesh_glb_audit"]["output"], ["glb"])
            self.assertIn("review or repair", tools["mesh_glb_audit"]["scope"])
            self.assertTrue(self.call("mesh_check", input_path=str(self.obj))["ok"])
            for tool in ("mesh_file_inspect", "mesh_session_open", "mesh_fix"):
                self.assertNotIn("obj", tools[tool]["input"])

    def test_mesh_check_polygon_obj_requires_exchange_reader(self):
        self.obj.write_text("v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3 4\n")
        with patch.dict(sys.modules, {"trimesh": None}):
            result = self.call("mesh_check", input_path=str(self.obj))
            self.assertEqual(result["error"]["details"]["extra"], "assets")
        if capabilities(backend="numpy")["optional_dependencies"]["trimesh"]["available"]:
            result = self.call("mesh_check", input_path=str(self.obj))
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["result"]["topology"]["num_faces"], 2)

    def test_missing_import_and_unsupported_version_are_actionable(self):
        for module in (None, SimpleNamespace(__version__="3.9.0"),
                       SimpleNamespace(__version__="4.0.0")):
            with self.subTest(module=module), patch.dict(sys.modules, {"trimesh": module}):
                self.assertNotIn("obj", capabilities(backend="numpy")["input_formats"])
                for name in ("mesh_inspect", "mesh_session_open"):
                    error = self.call(name, backend="numpy", input_path=str(self.obj))["error"]
                    self.assertEqual(error["code"], "asset_io_error")
                    self.assertFalse(error["retryable"])
                    self.assertEqual(error["details"]["extra"], "assets")
                    self.assertIn("mesh-repair-mcp[assets]", error["next_step"])

    def test_meshlib_alone_does_not_enable_native(self):
        meshlib = SimpleNamespace(
            mrmeshpy=SimpleNamespace(MeshBuilderSettings=object),
            mrmeshnumpy=SimpleNamespace(
                meshFromFacesVerts=object, getNumpyVerts=object, getNumpyFaces=object
            ),
        )
        with patch.dict(sys.modules, {"meshlib": meshlib, "pymeshutils": None}):
            result = capabilities(backend="numpy")["optional_dependencies"]["native"]
            self.assertFalse(result["available"])
            self.assertEqual(result["unavailable"], ["pymeshutils"])
            error = dispatch_tool(
                {"name": "mesh_capabilities", "arguments": {"backend": "native"}}
            )["error"]
            self.assertEqual(error["code"], "backend_unavailable")
            self.assertIn("pymeshutils", error["next_step"])

    def test_doctor_and_tool_agree_on_broken_optional_imports(self):
        with patch.dict(sys.modules, {"trimesh": None, "meshlib": None, "pymeshutils": None}), \
                patch("agentic_mesh.doctor.resolve_blender_executable", return_value=None), \
                patch.dict("os.environ", {}, clear=True), redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(doctor(as_json=True), 0)
            report = json.loads(stdout.getvalue())
            self.assertFalse(report["trimesh_available"])
            result = capabilities(backend="numpy")
            for key in ("input_formats", "output_formats", "optional_dependencies", "tool_formats"):
                self.assertEqual(report[key], result[key])

    def test_advertised_geometry_writers_round_trip(self):
        mesh = MeshData([[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]])
        result = capabilities(backend="numpy")
        self.assertNotIn("gltf", result["output_formats"])
        for ext in result["output_formats"]:
            with self.subTest(ext=ext):
                asset = self.root / ("output." + ext)
                save_mesh(mesh, asset)
                self.assertEqual(len(load_mesh(asset, geometry_only=True).faces), 1)
        with patch.dict(sys.modules, {"trimesh": None}):
            asset = self.root / "unavailable.ply"
            with self.assertRaises(AssetIOError) as error:
                save_mesh(mesh, asset)
            self.assertEqual(error.exception.details["dependency"], "trimesh")
            self.assertFalse(asset.exists())
