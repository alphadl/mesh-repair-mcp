"""Real audited-source pagination through the public tool dispatcher; no bpy."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import uuid

from mesh_repair_advanced.agent_tools import dispatch_agent_tool, list_agent_tools


class AuditedSourceTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.build_id = uuid.uuid4().hex

    def create_build(self, code):
        folder = self.root / "builds" / self.build_id
        folder.mkdir(parents=True)
        digest = hashlib.sha256(code.encode("utf8")).hexdigest()
        path = folder / f"build_{digest}.py"
        path.write_bytes(code.encode("utf8"))
        self.record = {
            "build_id": self.build_id,
            "parent_build_id": None,
            "label": "source-pagination-fixture",
            "status": "completed",
            "source_code_path": str(path),
            "source_code_sha256": digest,
            "output_blend": str(folder / "scene.blend"),
            "created_unix": 0.0,
        }
        (folder / "build.json").write_text(json.dumps(self.record), encoding="utf8")

    def request(self, **arguments):
        return dispatch_agent_tool(
            {
                "id": "source",
                "name": "mesh_read_build",
                "arguments": {"build_id": self.build_id, **arguments},
            },
            workspace_root=str(self.root),
        )

    def test_default_short_source_keeps_old_fields_and_exact_newlines(self):
        code = '# audited source\r\nprint("猫咪 🐈")\n'
        self.create_build(code)
        reply = self.request()
        self.assertTrue(reply["ok"], reply)
        result = reply["result"]
        self.assertEqual(result["build"], self.record)
        self.assertEqual(result["code"], code)
        self.assertFalse(result["truncated"])
        self.assertEqual(result["offset"], 0)
        self.assertEqual(result["total_length"], len(code))
        self.assertIsNone(result["next_offset"])

    def test_all_pages_reconstruct_maximum_length_unicode_source(self):
        # The modeling tool accepts up to 262144 characters. Mix newlines and
        # multibyte code points to catch byte-offset and newline-normalization bugs.
        motif = '# 猫咪 🐈 café\r\nvalue = "mesh"\n'
        code = (motif * ((262144 // len(motif)) + 1))[:262144]
        self.create_build(code)
        pieces = []
        offset = 0
        pages = 0
        while True:
            reply = self.request(offset=offset, limit=32767)
            self.assertTrue(reply["ok"], reply)
            result = reply["result"]
            pages += 1
            self.assertEqual(result["offset"], offset)
            self.assertEqual(result["total_length"], len(code))
            self.assertLessEqual(len(result["code"]), 32767)
            pieces.append(result["code"])
            if result["next_offset"] is None:
                self.assertFalse(result["truncated"])
                break
            self.assertTrue(result["truncated"])
            self.assertGreater(result["next_offset"], offset)
            offset = result["next_offset"]
            self.assertLess(pages, 20)
        self.assertGreater(pages, 2)
        self.assertEqual("".join(pieces), code)
        self.assertEqual(
            hashlib.sha256("".join(pieces).encode("utf8")).hexdigest(),
            self.record["source_code_sha256"],
        )

    def test_default_long_source_is_backward_compatible_first_page(self):
        code = "x" * 70000
        self.create_build(code)
        result = self.request()["result"]
        self.assertEqual(result["code"], code[:65536])
        self.assertTrue(result["truncated"])
        self.assertEqual(result["next_offset"], 65536)
        last = self.request(offset=result["next_offset"])["result"]
        self.assertEqual(result["code"] + last["code"], code)
        self.assertIsNone(last["next_offset"])
        self.assertFalse(last["truncated"])

    def test_end_offset_is_empty_and_excessive_offset_rejected(self):
        code = "print(1)"
        self.create_build(code)
        result = self.request(offset=len(code))["result"]
        self.assertEqual(result["code"], "")
        self.assertIsNone(result["next_offset"])
        self.assertFalse(result["truncated"])
        self.assertFalse(self.request(offset=len(code) + 1)["ok"])

    def test_invalid_pagination_parameters_are_rejected(self):
        self.create_build("print(1)")
        cases = [
            {"offset": -1},
            {"offset": True},
            {"offset": 1.0},
            {"offset": "0"},
            {"limit": 0},
            {"limit": -1},
            {"limit": 65537},
            {"limit": True},
            {"limit": 10.0},
            {"limit": "10"},
            {"unexpected": 1},
        ]
        for arguments in cases:
            with self.subTest(arguments=arguments):
                reply = self.request(**arguments)
                self.assertFalse(reply["ok"], reply)

    def test_schema_exposes_strict_bounds_and_defaults(self):
        tool = next(
            item for item in list_agent_tools() if item["name"] == "mesh_read_build"
        )
        parameters = tool["parameters"]
        properties = parameters["properties"]
        self.assertEqual(parameters["required"], ["build_id"])
        self.assertFalse(parameters["additionalProperties"])
        self.assertEqual(
            properties["offset"], {"type": "integer", "minimum": 0, "default": 0}
        )
        self.assertEqual(
            properties["limit"],
            {"type": "integer", "minimum": 1, "maximum": 65536, "default": 65536},
        )


if __name__ == "__main__":
    unittest.main()
