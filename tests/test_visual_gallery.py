"""Check the published gallery against the server and the downloadable models."""

from contextlib import redirect_stdout
import hashlib
from html.parser import HTMLParser
import io
import json
import math
from pathlib import Path, PurePosixPath
import re
import tempfile
import unittest
from xml.etree import ElementTree
import zipfile
import zlib

from agentic_mesh.geometry import Surface
from agentic_mesh.interfaces import tool_catalog
from agentic_mesh.io import load_mesh
from examples.visual_gallery import pack, tool_cards
from mesh_repair_advanced.operations import OPERATIONS


ROOT = Path(__file__).resolve().parents[1]
IMAGES = ROOT / "docs/images/tool-examples"
CASES = ROOT / "examples/visual_gallery/cases"
TOOLS = {entry["name"] for entry in tool_catalog(True)}
SCHEMATICS = {"collapse_short_edges", "remove_nested_shells"}


class ViewerPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.resources = []
        self.canvases = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "script":
            self.resources.append(attrs["src"])
        if tag == "link" and attrs.get("rel") == "stylesheet":
            self.resources.append(attrs["href"])
        if tag == "canvas":
            self.canvases += 1


class VisualGalleryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.site = Path(directory.name) / "gallery"
        cls.cases = list(pack.catalog(CASES))
        cls.revision = "abcd" * 10
        with redirect_stdout(io.StringIO()):
            pack.build(CASES, cls.site, revision=cls.revision)

    def test_observation_overlays_differ_beyond_png_metadata(self):
        # Ignore timestamps and compression levels when comparing PNG scanlines.
        def raster_digest(filename):
            data = (IMAGES / filename).read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            chunks = bytearray()
            offset = 8
            while offset < len(data):
                length = int.from_bytes(data[offset : offset + 4], "big")
                if data[offset + 4 : offset + 8] == b"IDAT":
                    chunks.extend(data[offset + 8 : offset + 8 + length])
                offset += 12 + length
            return hashlib.sha256(zlib.decompress(chunks)).hexdigest()

        self.assertNotEqual(
            raster_digest("open-shell-overlay.png"),
            raster_digest("patched-shell-overlay.png"),
        )

    def test_tool_diagrams_follow_the_live_catalog(self):
        # Compare the generator in memory, exactly as tool_cards.py --check does.
        cards = tool_cards.cards()
        self.assertEqual(set(cards), TOOLS)
        self.assertEqual(
            {
                p.stem
                for p in IMAGES.glob("*.svg")
                if p.stem.startswith(("mesh_", "blender_"))
            },
            TOOLS,
        )
        for name, svg in cards.items():
            with self.subTest(tool=name):
                path = IMAGES / (name + ".svg")
                self.assertEqual(path.read_text(encoding="utf-8"), svg)
                root = ElementTree.fromstring(svg)
                self.assertIn(name, root.findtext("{*}title"))
                self.assertTrue(root.findtext("{*}desc"))

    def test_operations_have_measured_pairs_or_marked_schematics(self):
        measured = {case["operation"] for case in self.cases}
        self.assertEqual(
            measured.intersection(OPERATIONS), set(OPERATIONS) - SCHEMATICS
        )
        native = {
            p.stem.removeprefix("native-"): p for p in IMAGES.glob("native-*.svg")
        }
        self.assertEqual(set(native), SCHEMATICS)
        for name, path in native.items():
            with self.subTest(operation=name):
                title = ElementTree.parse(path).findtext("{*}title")
                self.assertIn("schematic", title.lower())

    def test_gallery_links_and_comparison_images(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        guide = (ROOT / "docs/visual-guide.md").read_text(encoding="utf-8")
        examples = (ROOT / "docs/tool-examples.md").read_text(encoding="utf-8")
        for tool in TOOLS:
            self.assertEqual(examples.count(f"(images/tool-examples/{tool}.svg)"), 1)
            self.assertNotIn(f"(docs/images/tool-examples/{tool}.svg)", readme)
        for image in ("open-shell-overlay", "patched-shell-overlay", "transfer-scene"):
            self.assertIn(f"(images/tool-examples/{image}.png)", examples)
        for slug in pack.FEATURED:
            self.assertIn(f"docs/images/comparisons/{slug}.png", readme)
        for case in self.cases:
            slug = case["id"]
            path = f"images/comparisons/{slug}.png"
            self.assertIn(path, guide)
            self.assertTrue((ROOT / "docs" / path).is_file())
            self.assertIn(f"/gallery/#{slug})", guide)
        for name in re.findall(r"/gallery/((?:cases|native-inputs)/[^)]+)", guide):
            self.assertTrue((self.site / name).is_file(), name)

    def test_index_and_embedded_models(self):
        page = ViewerPage()
        index = (self.site / "index.html").read_text(encoding="utf-8")
        self.assertIn(f"/tree/{self.revision}/examples/visual_gallery", index)
        page.feed(index)
        self.assertEqual(page.canvases, 2)
        self.assertEqual(
            page.resources, ["viewer.css", "cases.js", "mesh.js", "viewer.js"]
        )
        for name in page.resources:
            self.assertGreater((self.site / name).stat().st_size, 0)

        script = (self.site / "cases.js").read_text(encoding="utf-8").strip()
        self.assertTrue(
            script.startswith("window.MESH_CASES = ") and script.endswith(";")
        )
        entries = json.loads(script.split("=", 1)[1][:-1])
        ids = [item["id"] for item in entries]
        self.assertCountEqual(ids, [p.stem for p in CASES.glob("*.json")])
        self.assertEqual(ids[: len(pack.FEATURED)], list(pack.FEATURED))
        for item, source in zip(entries, self.cases, strict=True):
            with self.subTest(case=source["id"]):
                self.assertEqual(
                    item, {k: v for k, v in source.items() if k != "recipe"}
                )
                self.assertIn(item["tool"], TOOLS)
                for key in ("title", "summary", "beforeLabel", "afterLabel"):
                    self.assertTrue(item[key].strip(), key)
                self.assertEqual(len(item["view"]), 3)
                self.assertTrue(0 < math.hypot(*item["view"]) < math.inf)

    def test_downloads_match_each_measured_pair(self):
        for item in self.cases:
            with self.subTest(case=item["id"]):
                folder = self.site / "cases" / item["id"]
                recipe = json.loads(
                    (folder / "recipe.json").read_text(encoding="utf-8")
                )
                self.assertTrue(item["recipe"])
                self.assertEqual(recipe["recipe"], item["recipe"])
                self.assertEqual(recipe["id"], item["id"])
                digests = []
                for side in ("before", "after"):
                    mesh = item[side]
                    # Surface validates finite coordinates, triangle arity and index
                    # bounds. Intentional duplicates and open edges are valid fixtures.
                    model = Surface(mesh["vertices"], mesh["faces"])
                    digests.append(model.digest)
                    path = folder / (side + ".obj")
                    self.assertEqual(load_mesh(path).digest, model.digest)
                    if "obj_sha256" in item["recipe"]:
                        self.assertEqual(
                            hashlib.sha256(path.read_bytes()).hexdigest(),
                            item["recipe"]["obj_sha256"][side],
                        )
                    for key, rows in (
                        ("highlightFaces", model.triangles),
                        ("highlightVertices", model.points),
                    ):
                        for index in mesh.get(key, []):
                            self.assertIs(type(index), int)
                            self.assertTrue(0 <= index < len(rows), (side, key, index))
                self.assertNotEqual(*digests, "The two downloaded models are identical")

    def test_offline_archive_is_portable(self):
        path = self.site / "mesh-repair-gallery.zip"
        local_path = re.compile(
            rb"(?:[a-z]:[\\/]+Users[\\/]+|/(?:Users|home|tmp|var/folders)/)", re.I
        )
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            self.assertEqual(len(names), len(set(names)))
            self.assertIn("LICENSE", names)
            for source in [
                *CASES.parent.glob("*.py"),
                CASES.parent / "README.md",
                CASES.parent / "snapshots.cjs",
            ]:
                self.assertEqual(
                    archive.read("source/" + source.name), source.read_bytes()
                )
            for name in names:
                self.assertFalse(PurePosixPath(name).is_absolute(), name)
                self.assertNotIn("..", PurePosixPath(name).parts)
                self.assertNotIn("\\", name)
                self.assertNotIn("__pycache__", name)
                self.assertFalse(local_path.search(archive.read(name)), name)
            for file in self.site.rglob("*"):
                if file.is_file() and file != path:
                    name = file.relative_to(self.site).as_posix()
                    self.assertEqual(archive.read(name), file.read_bytes(), name)
