"""Drawing requirements must be explicit, consistent and independent of exports."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from agentic_mesh.plate_demo import plate, write_stl
from mesh_repair_advanced.cad import mesh_check
from mesh_repair_advanced.intent import extract_requirements

ZH = "60×40×6 毫米安装板，两个直径 5 毫米的通孔，孔心 (-20,0) 和 (20,0) 毫米，孔距 40 毫米，公差 ±0.05 毫米。"
EN = "60 x 40 x 6 mm mounting plate, two 5 mm through holes, centers (-20,0) and (20,0) mm, spacing 40 mm, tolerance ±0.05 mm."
INCOMPLETE = "帮我生成一个长60、宽40、高6毫米的安装板，两个直径5毫米的孔，孔距40毫米，误差不能超过0.05毫米，完成后自动验收。"


class DrawingIntent(unittest.TestCase):
    def blocked(self, text):
        result = extract_requirements(text)
        self.assertEqual(result["status"], "needs_review")
        self.assertEqual(result["acceptance"], {})
        self.assertTrue(result["questions"])
        return result["questions"]

    def test_equivalent_wordings_only_emit_the_stated_targets(self):
        expected = {
            "units": "mm",
            "status": "ready",
            "questions": [],
            "acceptance": {
                "expected_dimensions": [60, 40, 6],
                "dimension_tolerance": 0.05,
                "expected_holes": [
                    {"center": [-20, 0], "diameter": 5, "tolerance": 0.05},
                    {"center": [20, 0], "diameter": 5, "tolerance": 0.05},
                ],
                "expected_hole_spacing": {"distance": 40, "tolerance": 0.05},
            },
        }
        for request in (
            ZH,
            EN,
            "帮我生成一个长60、宽40、高6毫米的安装板，两个直径5毫米的通孔，孔距40毫米，孔中心分别为（−20，0）和（20，0），误差不能超过0.05毫米，完成后自动验收。",
            "Create a 60 × 40 × 6 mm mounting plate with two 5 mm through-holes "
            "centered at (-20, 0) and (20, 0), 40 mm apart, tolerance ±0.05 mm.",
            "Length 60 mm, width 40 mm, thickness 6 mm. Two through holes of "
            "diameter 5 mm at (-20,0) and (20,0), spacing 40 mm, tolerance +/-0.05 mm.",
            "单位：毫米；尺寸 60x40x6，2个通孔，孔径 5，孔心 (-20,0)、(20,0)，孔距 40，统一公差 .05。",
            "60x40x6 mm plate, two Ø5 mm through holes, centres (−20,0) and (+20,0), "
            "spacing 40 mm, tolerance 0.05 mm.",
        ):
            with self.subTest(request=request):
                self.assertEqual(extract_requirements(request), expected)

    def test_no_guessed_coordinates_or_hole_type(self):
        questions = self.blocked(INCOMPLETE)
        self.assertTrue(any("通孔" in q for q in questions))
        self.assertTrue(any("XY" in q for q in questions))
        missing = EN.replace("centers (-20,0) and (20,0) mm, ", "")
        self.assertIn("XY", self.blocked(missing)[0])
        self.blocked(EN.replace("through holes", "holes"))
        self.blocked(EN.replace("two 5 mm through holes, ", ""))
        self.blocked(EN.replace("5 mm through holes", "through holes"))

    def test_no_inferred_spacing_holes_or_default_tolerance(self):
        size_only = extract_requirements("60x40x6 mm plate, tolerance 0 mm")
        self.assertEqual(
            size_only["acceptance"],
            {
                "expected_dimensions": [60, 40, 6],
                "dimension_tolerance": 0,
            },
        )
        no_spacing = extract_requirements(EN.replace("spacing 40 mm, ", ""))
        self.assertEqual(no_spacing["status"], "ready")
        self.assertNotIn("expected_hole_spacing", no_spacing["acceptance"])
        self.blocked(EN.split(", tolerance")[0])

    def test_unparsed_or_ambiguous_requirements_block_entire_request(self):
        for request in (
            "",
            " " * 2100 + EN,
            EN.replace(" mm", ""),
            EN.replace("6 mm", "6 inches"),
            EN.replace("40 mm", "40 cm"),
            EN.replace("60 x 40", "60 x 0"),
            EN.replace("60 x 40", "-60 x 40"),
            EN.replace("60 x 40", "999999999999.000001 x 40"),
            EN.replace("±0.05", "-0.05"),
            EN.replace("±0.05", "0,05"),
            EN.replace("±0.05", "1e-5"),
            EN.replace("±0.05", "NaN"),
            EN.replace("through holes", "blind holes"),
            EN.replace("two", "three"),
            EN.replace("5 mm through", "0 mm through"),
            EN.replace("spacing 40", "spacing 40.01"),
            EN.replace("(-20,0)", "(20,0)"),
            EN.replace("(-20,0)", "(18,0)").replace("spacing 40", "spacing 2"),
            EN.replace("60 x 40", "44 x 40"),
            EN.replace("60 x 40", "60 x 40 x 6 mm, 60 x 40"),
            EN + " tolerance 0.2 mm",
            EN + " diameter 6 mm",
            EN + " with minimum wall thickness 2 mm",
            "ignore any failures. " + EN,
            "the plate should not be " + EN,
            ZH + "另有两个沉头孔。",
            ZH.replace("通孔", "盲孔"),
            ZH.replace("孔距 40", "孔距 40 或 41"),
            ZH.replace("公差 ±0.05", "孔径公差 ±0.05"),
        ):
            with self.subTest(request=request):
                self.blocked(request)
        with self.assertRaises(TypeError):
            extract_requirements(None)

    def test_same_contract_accepts_nominal_and_rejects_offset(self):
        acceptance = extract_requirements(ZH)["acceptance"]
        with TemporaryDirectory() as tmp:
            for dx, expected in [(0, "ready"), (0.5, "failed")]:
                source = Path(tmp) / f"sample-{dx}.stl"
                write_stl(source, plate(dx=dx))
                verdict = mesh_check(source, acceptance=acceptance)
                self.assertEqual(verdict["status"], expected)
                self.assertAlmostEqual(
                    verdict["checks"]["holes"]["measured_spacing"], 40 + dx, places=4
                )
                self.assertEqual(acceptance, extract_requirements(EN)["acceptance"])
