"""Visual evidence must stay local and reflect the actual verdict and geometry."""

import base64
from copy import deepcopy
from pathlib import Path
import re
import struct
from tempfile import TemporaryDirectory
import unittest
import zlib

import numpy as np

from agentic_mesh.plate_demo import CONTRACT, plate, plate_faces, write_stl
from mesh_repair_advanced._report_views import projections
from mesh_repair_advanced.auto_repair import auto_repair
from mesh_repair_advanced.io import load_mesh
from mesh_repair_advanced.models import MeshData
from mesh_repair_advanced.visual_report import render_report


EXAMPLE = (
    Path(__file__).resolve().parents[1] / "examples/meshes/inverted-tetrahedron.obj"
)


_FEEDBACK = {
    "cad-regression.yml": ("Report a mesh issue", "反馈网格问题"),
    "integration.yml": ("Share an integration", "分享接入案例"),
    "missing-tool.yml": ("Request a tool", "建议新增工具"),
}


def _feedback_anchor(form):
    url = f"https://github.com/alphadl/mesh-repair-mcp/issues/new?template={form}"
    return f'<a href="{url}" rel="noreferrer noopener">'


def _rows(page):
    return dict(re.findall(r"<tr><th scope=row>(.*?)</th>(.*?)</tr>", page))


def _pixels(uri):
    data = base64.b64decode(uri.split(",", 1)[1], validate=True)
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("Expected an inline PNG")
    width, height = struct.unpack(">II", data[16:24])
    start = data.index(b"IDAT")
    length = int.from_bytes(data[start - 4 : start], "big")
    rows = zlib.decompress(data[start + 4 : start + 4 + length])
    rgb = np.frombuffer(rows, dtype=np.uint8).reshape(height, 1 + width * 3)
    return rgb[:, 1:].reshape(height, width, 3)


class TestVisualReport(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def report(self, source, **options):
        data = auto_repair(source, output_dir=self.root / "out", **options)
        return data, Path(data["report_path"]).read_text(encoding="utf-8")

    def assert_offline(self, page, zh=False):
        # Only three literal opt-in links may leave this document. No report
        # attributes, filenames or arbitrary query arguments may accompany them.
        self.assertIn('name="referrer" content="no-referrer"', page)
        self.assertIn("default-src 'none'; img-src data:", page)
        for form, labels in _FEEDBACK.items():
            link = _feedback_anchor(form) + labels[int(zh)] + "</a>"
            self.assertEqual(page.count(link), 1)
            page = page.replace(link, "")
        self.assertNotRegex(page, r"(?i)<script|<img onerror|https?://|href=|private")

    def test_auto_feedback_and_discovery_links(self):
        root = Path(__file__).resolve().parents[1]
        page = (root / "docs/auto/index.html").read_text(encoding="utf-8")
        for form, (en, zh) in _FEEDBACK.items():
            self.assertIn(
                _feedback_anchor(form)
                + f'<span lang="en">{en}</span><span lang="zh">{zh}</span></a>',
                page,
            )
        for path in ("../playground/", "../benchmark/"):
            self.assertIn(f'href="{path}"', page)

    def test_actual_export_and_safe_offline_evidence(self):
        data, page = self.report(EXAMPLE)
        self.assertIn("Geometry only", page)
        self.assertIn("Export reopened and verified", page)
        self.assertIn("Duplicate faces", page)
        self.assertIn("1 → 0", page)
        self.assertNotIn(str(self.root), page)
        uris = re.findall('src="([^"]+)"', page)
        self.assertEqual(len(uris), 4)
        for uri in uris:
            self.assertTrue(uri.startswith("data:image/png;base64,"))
            pixels = _pixels(uri)
            self.assertTrue(np.any(pixels != pixels[0, 0]))

        injection = '<script>alert(1) & "x"'
        data.update(
            input_path="D:\\private\\<img onerror=oops>.obj",
            details=[injection],
            operations=[injection],
            output_path=injection,
        )
        data["after"]["checks"][injection] = {
            "expected": injection,
            "status": injection,
        }
        page = render_report(
            data, load_mesh(EXAMPLE), load_mesh(self.root / "out" / "repaired.obj")
        )
        self.assertIn("&lt;img onerror=oops&gt;", page)
        self.assertIn("&lt;script&gt;alert(1) &amp; &quot;x&quot;", page)
        self.assert_offline(page)

    def test_spacing_alone_can_fail_a_pair_of_passing_holes(self):
        source = self.root / "pair.stl"
        write_stl(
            source,
            plate_faces([60, 40, 6], [(-20.04, 0, 2.5), (20.04, 0, 2.5)], split=0),
        )
        data, page = self.report(source, acceptance=CONTRACT)
        self.assertEqual(data["status"], "failed")
        self.assertIsNone(data["output_path"])
        rows = _rows(page)
        for name in (
            "Hole count", "Hole 1 · XY center", "Hole 2 · XY center",
            "Hole 1 · Diameter", "Hole 2 · Diameter",
        ):
            self.assertIn('class="tag pass"', rows[name], name)
        self.assertIn("40.08", rows["Hole spacing"])
        self.assertIn('class="tag fail"', rows["Hole spacing"])
        self.assertIn("Spacing", rows["Hole pattern"])
        self.assertIn('class="tag fail"', rows["Hole pattern"])

    def test_measuring_a_distance_does_not_imply_a_spacing_requirement(self):
        source = self.root / "nominal.stl"
        write_stl(source, plate())
        _, page = self.report(
            source, acceptance={"expected_holes": CONTRACT["expected_holes"]}
        )
        self.assertIn("Measured center spacing", page)
        self.assertNotIn("Hole spacing", _rows(page))

    def test_spacing_and_diameter_are_separate_from_pin_clearance(self):
        source = self.root / "板件.stl"
        write_stl(source, plate(dx=0.5))
        contract = deepcopy(CONTRACT)
        contract["expected_holes"][0].update(pin_diameter=5, min_radial_clearance=0.01)
        _, page = self.report(
            source, mode="inspect", language="zh", acceptance=contract
        )
        for phrase in (
            "检查未通过",
            "仅检查",
            "图纸孔中心距",
            "40 ± 0.05",
            "40.5",
            "+0.5",
            "0.45",
            "销径向间隙",
            "孔 2 · XY 中心",
            "孔 2 · 直径",
            "俯视",
        ):
            self.assertIn(phrase, page)
        self.assert_offline(page, zh=True)
        rows = _rows(page)
        self.assertIn('class="tag pass"', rows["通孔数量"])
        self.assertIn('class="tag fail"', rows["孔中心距"])
        self.assertNotIn("通过复验", page)
        self.assertEqual(page.count("<figure>"), 1)

    def test_missing_holes_are_not_invented(self):
        source = self.root / "missing.stl"
        write_stl(source, plate(missing=True))
        _, page = self.report(source, acceptance=CONTRACT)
        self.assertIn("Output withheld", page)
        self.assertIn("Center and diameter comparison unavailable", page)
        rows = _rows(page)
        self.assertIn('class="tag fail"', rows["Hole count"])
        self.assertIn("<td>1</td>", rows["Hole count"])
        self.assertNotIn("Hole spacing", rows)
        self.assertNotIn("Measured spacing", page)
        self.assertNotIn("Verified output", page)

    def test_unmeasurable_holes_have_no_passing_count_or_spacing(self):
        _, page = self.report(EXAMPLE, mode="inspect", acceptance=CONTRACT)
        rows = _rows(page)
        self.assertIn('class="tag unknown"', rows["Hole count"])
        self.assertNotIn("Hole spacing", rows)

    def test_same_camera_independent_of_unused_vertices(self):
        triangle = MeshData([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1e8, 0, 0]], [[0, 1, 2]])
        scaled = MeshData(triangle.vertices[:3] * 2, triangle.faces)
        _, top = projections(triangle, scaled)
        widths = []
        for uri, sampled in top:
            self.assertFalse(sampled)
            pixels = _pixels(uri)
            visible = np.any(pixels != pixels[0, 0], axis=2)
            widths.append(np.ptp(np.where(visible)[1]))
        self.assertGreater(widths[0], 100)
        self.assertAlmostEqual(widths[1], widths[0] * 2, delta=2)

    def test_edge_on_sheet_and_geometry_scope(self):
        _, page = self.report(EXAMPLE, mode="inspect", acceptance={"max_tests": 1})
        self.assertIn("No drawing requirements supplied", page)
        vertical = MeshData([[0, 0, 0], [0, 1, 0], [0, 0, 1]], [[0, 1, 2]])
        angled, top = projections(vertical, None)
        self.assertFalse(angled[0][1])
        self.assertTrue(top[0][1])
        pixels = _pixels(top[0][0])
        self.assertTrue(np.any(pixels != pixels[0, 0]))

    def test_point_preview_is_disclosed(self):
        data, _ = self.report(EXAMPLE, mode="inspect")
        heavy = MeshData(
            [[0, 0, 0], [1, 0, 0], [0, 1, 0]], np.tile([0, 1, 2], (50000, 1))
        )
        page = render_report(data, heavy)
        self.assertIn("Sampled point preview", page)
        self.assertLess(len(page), 200000)


if __name__ == "__main__":
    unittest.main()
