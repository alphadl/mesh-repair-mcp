"""Contract tests at file boundaries and at the explicitly selected legacy runtime."""

import json
import os
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from agentic_mesh.geometry import Surface
from agentic_mesh.io import load_mesh, save_mesh
from mesh_repair import MeshData, RepairPolicy, RepairSession


class ExchangeContracts(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.mesh = Surface([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [(0, 1, 2)])

    def test_plain_obj_indices_and_three_lossless_exports(self):
        source = self.directory / "negative.obj"
        text = "# triangular patch\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf -3 -2 -1\n"
        source.write_text(text)
        self.assertEqual(load_mesh(source).digest, self.mesh.digest)
        for suffix in (".npz", ".json", ".obj"):
            saved = save_mesh(self.mesh, self.directory / ("copy" + suffix))
            self.assertEqual(load_mesh(saved).digest, self.mesh.digest)
        with self.assertRaises(FileExistsError):
            save_mesh(self.mesh, source)
        self.assertEqual(source.read_text(), text)

    def test_plain_obj_relative_indices_resolve_at_each_face(self):
        source = self.directory / "interleaved.obj"
        text = (
            "v 0 0 0\n"
            "v 1 0 0\n"
            "v 0 1 0\n"
            "f -3 -2 -1\n"
            "v 0 0 1\n"
            "f 1 3 -1\n"
        )
        source.write_text(text)
        mesh = load_mesh(source)
        self.assertEqual(len(mesh.points), 4)
        self.assertEqual([tuple(face) for face in mesh.triangles], [(0, 1, 2), (0, 2, 3)])

        invalid = text.replace("f -3 -2 -1", "f -4 -2 -1", 1)
        source.write_text(invalid)
        with self.assertRaisesRegex(ValueError, r"OBJ line 4: vertex index out of range"):
            load_mesh(source)

    def test_attributed_obj_refuses_flattening(self):
        source = self.directory / "coloured.obj"
        source.write_text("v 0 0 0\nv 0 1 0\nv 1 0 0\nvt 0.1 0.9\nf 1/1 2/1 3/1\n")
        with self.assertRaisesRegex(ValueError, "Blender"):
            load_mesh(source)

    def test_invalid_npz_reports_file_error_before_creating_a_session(self):
        source = self.directory / "part.npz"
        output = self.directory / "review"
        with source.open("wb") as stream:
            np.save(stream, np.array([1, 2, 3]))
        from agentic_mesh.workflow import run_file

        with self.assertRaisesRegex(ValueError, "Expected an NPZ archive"):
            run_file(source, output)
        source.write_bytes(b"PK\x03\x04truncated")
        with self.assertRaisesRegex(ValueError, "corrupt NPZ"):
            run_file(source, output)
        self.assertFalse(output.exists())

    def test_geometry_only_legacy_archive_and_metadata_loss_refusal(self):
        source = self.directory / "transfer.npz"
        geometry = {"vertices": self.mesh.points, "faces": self.mesh.triangles}
        np.savez_compressed(source, **geometry, metadata_json="{}")
        self.assertEqual(load_mesh(source).digest, self.mesh.digest)
        for metadata in (
            '{"units": "mm"}',
            '{"blender_source": {"materials": ["gold"]}}',
            "null",
        ):
            with self.subTest(metadata=metadata):
                np.savez_compressed(source, **geometry, metadata_json=metadata)
                with self.assertRaisesRegex(ValueError, "metadata"):
                    load_mesh(source)
        np.savez_compressed(source, **geometry, metadata_json="{}", uv=[[0.5, 0.6]])
        with self.assertRaisesRegex(ValueError, "extra channels"):
            load_mesh(source)
        np.savez_compressed(
            source, **geometry, metadata_json=np.array({"units": "mm"}, dtype=object)
        )
        with self.assertRaises(ValueError):
            load_mesh(source)

    def test_single_binary_stl_facet_accepts_geometry_refuses_embedded_attributes(self):
        source = self.directory / "triangle.stl"
        for header, attribute, allowed in [
            (b"solid binary", 0, True),
            (b"solid binary", 35, False),
            (b"COLOR=\x91\x11\xa5\xff", 0, False),
        ]:
            with self.subTest(header=header, attribute=attribute):
                source.write_bytes(
                    header.ljust(80, b"\x00")
                    + struct.pack(
                        "<I12fH",
                        1,
                        0.0,
                        0.0,
                        1.0,
                        *(c for point in self.mesh.points for c in point),
                        attribute,
                    )
                )
                if allowed:
                    self.assertEqual(load_mesh(source).digest, self.mesh.digest)
                else:
                    with self.assertRaisesRegex(ValueError, "Blender"):
                        load_mesh(source)

    def test_ascii_stl_shared_edge_and_truncation(self):
        first = """solid patch
facet normal 0 0 1
outer loop
vertex 0 0 0
vertex 1 0 0
vertex 0 1 0
endloop
endfacet
"""
        second = """facet normal 0 0 1
outer loop
vertex 1 0 0
vertex 1 1 0
vertex 0 1 0
endloop
endfacet
endsolid patch
"""
        path = self.directory / "patch.stl"
        path.write_text(first + second)
        patch = load_mesh(path)
        self.assertEqual(len(patch.points), 4)
        self.assertEqual(len(patch.triangles), 2)
        path.write_text(first)
        with self.assertRaisesRegex(ValueError, "Incomplete STL"):
            load_mesh(path)


class PortableMigration(unittest.TestCase):
    def test_legacy_surface_api_decisions_keep_original_immutable(self):
        source = MeshData([[9, 9, 9], [0, 0, 0], [1, 0, 0], [0, 1, 0]], [[1, 2, 3]])
        session = RepairSession(
            source, backend="numpy", policy=RepairPolicy.for_profile("surface")
        )
        self.addCleanup(session.close)
        self.assertEqual(session.apply("remove_loose_geometry")["status"], "accepted")
        self.assertEqual(session.inspect()["num_vertices"], 3)
        self.assertEqual(len(source.vertices), 4)
        self.assertEqual(session.apply("unknown")["status"], "rejected")
        self.assertEqual(session.result().status, "failed")
        self.assertEqual(len(session.result().mesh.vertices), 3)

    def test_legacy_metadata_requires_explicit_geometry_only_conversion(self):
        source = MeshData(
            [[0, 0, 0], [1, 0, 0], [0, 1, 0]], [[0, 1, 2]], {"units": "mm"}
        )
        with self.assertRaisesRegex(ValueError, "metadata"):
            RepairSession(source)
        with self.assertRaisesRegex(ValueError, "dictionary"):
            MeshData(source.vertices, source.faces, [])


@unittest.skipUnless(
    os.getenv("AGENTIC_MESH_TEST_LEGACY_PYTHON"),
    "Set AGENTIC_MESH_TEST_LEGACY_PYTHON to a separate compatible runtime",
)
class LegacyRuntimeExchange(unittest.TestCase):
    def run_forwarded(self, module, arguments, payload=None):
        env = dict(
            os.environ,
            MESH_REPAIR_LEGACY_PYTHON=os.environ["AGENTIC_MESH_TEST_LEGACY_PYTHON"],
        )
        return subprocess.run(
            [sys.executable, "-m", module, *arguments],
            input=payload,
            text=True,
            env=env,
            capture_output=True,
            timeout=30,
            check=True,
        ).stdout

    def test_older_cli_and_stdio_server_share_the_original_tool_names(self):
        catalog = json.loads(self.run_forwarded("mesh_repair", ["agent-tools"]))
        old_names = {tool["name"] for tool in catalog}
        self.assertIn("mesh_session_inspect", old_names)
        with TemporaryDirectory() as directory:
            requests = [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-11-25",
                        "capabilities": {},
                        "clientInfo": {"name": "interop-case", "version": "1"},
                    },
                },
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            ]
            lines = self.run_forwarded(
                "mesh_repair.mcp_server",
                ["--workspace", directory],
                "".join(json.dumps(item) + "\n" for item in requests),
            )
            replies = [json.loads(line) for line in lines.splitlines()]
            self.assertEqual(
                {tool["name"] for tool in replies[-1]["result"]["tools"]}, old_names
            )
