"""Offline reports and the console describe the same target, without sending any file data."""
from contextlib import redirect_stdout
from html import unescape
from io import StringIO
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from agentic_mesh.glb_demo import textured_sample
from agentic_mesh.interfaces import main
from mesh_repair_advanced._report_help import diagnostic_text, glb_advice
from mesh_repair_advanced.auto_repair import auto_repair
from mesh_repair_advanced.glb import run_glb


class ReportHelp(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()

    def check_feedback(self, data):
        html = Path(data["report_html"] if "indexed" in data else data["report_path"]).read_text(encoding="utf-8")
        (body,) = re.findall(r"<textarea [^>]+>(.*?)</textarea>", html, re.S)
        self.assertEqual(unescape(body), diagnostic_text(data))
        self.assertNotIn("Secret", body)
        self.assertNotIn(str(self.root), body)
        self.assertNotIn(data.get("source_sha256") or data["input_sha256"], body)
        self.assertNotRegex(html, r"(?i)<script|<form\b")
        self.assertIn('name="referrer" content="no-referrer"', html)
        self.assertEqual(set(re.findall('href="(https?://[^"]+)"', html)), {
            "https://github.com/alphadl/mesh-repair-mcp/issues/new?template=" + form
            for form in ("mesh-report.yml", "integration.yml", "missing-tool.yml")
        })
        return html

    def test_glb_console_report_and_summary_distinguish_pair_and_input(self):
        for kind, args, expected in (("seam", {"seam": True}, 0), ("cross", {"crossing": True}, 1)):
            path = self.root / ("Secret " + kind + ".glb")
            path.write_bytes(textured_sample(**args))
            for lang in ("en", "zh"):
                out = self.root / (kind + lang)
                with self.subTest(kind=kind, lang=lang), redirect_stdout(StringIO()) as stream:
                    code = main(["auto", str(path), "--geometry-copy", "--lang", lang, "--out-dir", str(out)])
                    self.assertEqual(code, expected)
                    data = json.loads((out / "report.json").read_bytes())
                    html = self.check_feedback(data)
                    note = glb_advice(data, lang == "zh")
                    self.assertIn(note, stream.getvalue())
                    self.assertIn(note, html)
                    if expected == 0:
                        self.assertIn("geometry.glb", note)
                        self.assertIn("render.glb", note)
                        self.assertIn("Original: needs_review", html)
                        self.assertIn("Auto: ready", html)
                    else:
                        self.assertIn("Auto: failed", html)
                        self.assertIn("Verified export: no", html)

    def test_standalone_audit_and_obj_have_no_untrusted_diagnostic_fields(self):
        path = self.root / "Secret.glb"
        path.write_bytes(textured_sample(seam=True))
        audit = run_glb(path, geometry_copy=True)
        self.check_feedback(audit)
        self.assertNotIn("Auto:", diagnostic_text(audit))
        source = Path(__file__).resolve().parents[1] / "examples/meshes/inverted-tetrahedron.obj"
        path = self.root / "Secret.obj"
        path.write_bytes(source.read_bytes())
        result = auto_repair(path)
        self.check_feedback(result)
        attack = "Secret</textarea>"
        result["details"] = [attack]
        result["status"] = attack
        result["before"]["topology"].update(num_faces=-1, boundary_edges=attack, duplicate_faces=True)
        text = diagnostic_text(result)
        self.assertIn("Auto: unknown", text)
        self.assertNotRegex(text, r"Secret|</textarea>|=-1|=True")

    def test_non_pair_offers_a_new_seam_check_without_making_a_copy(self):
        path = self.root / "Secret.glb"
        path.write_bytes(textured_sample(seam=True))
        data = auto_repair(path)
        self.assertIn("--geometry-copy", self.check_feedback(data))
        self.assertIsNone(data["output_path"])
        self.assertFalse(data["export_verified"])
