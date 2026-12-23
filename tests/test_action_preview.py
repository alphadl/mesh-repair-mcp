"""Exercise the opt-in 3D artifact with real check results and untrusted inputs."""

import base64
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agentic_mesh.plate_demo import CONTRACT, plate, write_stl
from mesh_repair_advanced.cad import mesh_check
from scripts import action_preview


class ActionPreviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name) / "private-model.stl"
        self.output = Path(tmp.name) / "preview.html"

    def generate(self, result):
        source = self.source.read_bytes()
        self.assertTrue(action_preview.write_preview(self.source, result, self.output))
        self.assertEqual(source, self.source.read_bytes())
        html = self.output.read_text(encoding="utf-8")
        self.assertNotIn(self.source.name, html)
        self.assertNotIn("script src=", html)
        self.assertEqual(html.count("</script>"), 1)
        script = html.split("<script>")[1].split("</script>")[0]
        digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn(f"script-src 'sha256-{digest}'", html)
        self.assertIn("default-src 'none'", html)
        return json.loads(script.split("const model = ")[1].split(";", 1)[0])

    def test_failing_spacing_uses_report_and_original_mesh(self):
        write_stl(self.source, plate(dx=0.5))
        result = mesh_check(self.source, acceptance=CONTRACT)
        model = self.generate(result)
        self.assertEqual(model["status"], "failed")
        self.assertEqual(model["extent"], [60, 40, 6])
        self.assertEqual(len(model["faces"]), result["topology"]["num_faces"])
        self.assertEqual(model["spacing"]["status"], "fail")
        self.assertAlmostEqual(model["spacing"]["distance"], 40.5, places=5)
        self.assertAlmostEqual(model["spacing"]["centers"][1][0], 20.5 / 30, places=5)
        self.assertEqual(
            model["units"], "STL units"
        )  # No unit declaration on this drawing.
        self.output.write_text("existing", encoding="utf-8")
        self.assertFalse(action_preview.write_preview(self.source, result, self.output))
        self.assertEqual(self.output.read_text(encoding="utf-8"), "existing")

    def test_ascii_signed_zero_and_unsafe_metadata(self):
        self.source.write_text(
            "solid </script><script>alert(1)</script>\nfacet normal 0 0 1\nouter loop\n"
            "vertex -0 0 0\nvertex 1 0 0\nvertex 0 1 0\nendloop\nendfacet\nendsolid\n",
            encoding="ascii",
        )
        result = mesh_check(self.source)
        result["units"] = "</script><script>alert(2)</script>"
        model = self.generate(result)
        self.assertEqual(model["units"], "STL units")
        self.assertIsNone(model["spacing"])
        self.assertEqual(len(model["faces"]), 1)

    def test_invalid_oversize_or_stale_mesh_is_never_shown(self):
        write_stl(self.source, plate())
        result = mesh_check(self.source, acceptance=CONTRACT)
        for key in ("MAX_BYTES", "MAX_FACES"):
            with patch.object(action_preview, key, 1):
                self.assertFalse(
                    action_preview.write_preview(self.source, result, self.output)
                )
        self.source.unlink()
        write_stl(self.source, plate(missing=True))
        self.assertFalse(action_preview.write_preview(self.source, result, self.output))
        self.source.write_bytes(b"solid\n")
        self.assertFalse(action_preview.write_preview(self.source, result, self.output))
        self.source.unlink()
        self.assertFalse(action_preview.write_preview(self.source, result, self.output))
        self.assertFalse(self.output.exists())
