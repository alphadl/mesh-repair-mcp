"""Check the CAD evidence builder without downloading third-party programs."""

from hashlib import sha256
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from agentic_mesh.plate_demo import CONTRACT, plate, write_stl

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "agent_examples", ROOT / "scripts/build_agent_examples.py"
)
examples = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(examples)


class AgentExamplesTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory(prefix="private-evidence-")
        self.addCleanup(tmp.cleanup)
        self.source = Path(tmp.name).resolve()
        self.out = self.source / "public"
        self.drawing = self.source / "plate.json"
        self.drawing.write_bytes((json.dumps(CONTRACT, indent=2) + "\n").encode())
        self.assertEqual(
            sha256(self.drawing.read_bytes()).hexdigest(), examples._DRAWING
        )

    def test_refuses_changed_drawing_or_export(self):
        self.drawing.write_text("{}")
        with self.assertRaisesRegex(ValueError, "plate.json"):
            examples.build(self.source, self.out)
        self.assertFalse(self.out.exists())
        self.drawing.write_bytes((json.dumps(CONTRACT, indent=2) + "\n").encode())
        (self.source / "plate.stl").write_bytes(b"unreviewed mesh")
        with self.assertRaisesRegex(ValueError, "plate.stl"):
            examples.build(self.source, self.out)
        self.assertFalse(self.out.exists())

    def test_controlled_replay_and_public_file_allowlist(self):
        # Exercise the real inspection logic with one controlled triplet. The
        # production builder accepts only the six separately recorded STL hashes.
        files = {}
        for name, dx in [("plate.stl", 0), ("offset.stl", 0.5), ("restored.stl", 0)]:
            path = self.source / name
            write_stl(path, plate(dx=dx))
            files[name] = sha256(path.read_bytes()).hexdigest()
        (self.source / "report.json").write_text("private, do not include")
        folder, pr, _ = examples._EXPORTS["build123d-mcp"]
        exports = {"build123d-mcp": (folder, pr, files)}
        with patch.object(examples, "_EXPORTS", exports):
            examples.build(self.source, self.out)
        with ZipFile(self.out / "agent-examples.zip") as archive:
            self.assertCountEqual(
                archive.namelist(), [*files, "plate.json", "trace.json"]
            )
            for name, digest in files.items():
                self.assertEqual(sha256(archive.read(name)).hexdigest(), digest)
            trace = archive.read("trace.json")
        self.assertEqual(trace, (self.out / "trace.json").read_bytes())
        rows = json.loads(trace)["exports"]["build123d-mcp"]
        self.assertEqual([r["status"] for r in rows], ["ready", "failed", "ready"])
        self.assertEqual([r["sha256"] for r in rows], list(files.values()))
        self.assertNotIn(b"_path", trace)
        for lang, home in (("en", "index.html"), ("zh", "zh.html")):
            page = (self.out / home).read_text(encoding="utf-8")
            self.assertEqual(page.count("40.50 mm"), 1)
            for name in files:
                href = Path(name).stem + "-" + lang + ".html"
                self.assertIn(f'href="{href}"', page)
                report = (self.out / href).read_text(encoding="utf-8")
                self.assertIn("Inspection only" if lang == "en" else "仅检查", report)
                self.assertIn("data:image/png;base64,", report)
                self.assertNotIn("private-evidence-", report)
        with self.assertRaises(FileExistsError):
            examples.build(self.source, self.out)
