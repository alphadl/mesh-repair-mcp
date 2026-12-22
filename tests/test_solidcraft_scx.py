"""Controls for the two-hole plate comparison in examples/solidcraft."""

import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from examples.solidcraft import scx_control as control


class SolidCraftControlTests(unittest.TestCase):
    def test_reference_volume_and_limits(self):
        task = json.loads(control.TASK.read_text(encoding="utf-8"))["two_hole_pitch"]
        (ref,) = task["bodies"]
        area = 40 * 2.5**2 * math.sin(math.tau / 40) / 2
        self.assertAlmostEqual(ref["volume"], (60 * 40 - 2 * area) * 6)
        box = [[-30, -20, -3], [30, 20, 3]]
        self.assertTrue(control.body_ok(ref["volume"] * 1.0009, box, ref))
        self.assertFalse(control.body_ok(ref["volume"] * 1.0011, box, ref))
        # Preserve dimensions while shifting both X limits by 0.06 mm.
        self.assertFalse(control.body_ok(ref["volume"], [[-29.94, -20, -3], [30.06, 20, 3]], ref))

    def test_independent_center_and_spacing_limits(self):
        path = control.TASK.parents[1] / "cad" / "plate.json"
        drawing = json.loads(path.read_text(encoding="utf-8"))
        for left, right, single, spacing in (
            (-20, 20, True, True),
            (-20.04, 20.04, True, False),
            (-19.94, 20.06, False, True),
            (-20.06, 20.06, False, False),
        ):
            with self.subTest(left=left, right=right):
                holes = [((left, 0), 5), ((right, 0), 5)]
                result = control.check_holes(holes, drawing)
                self.assertEqual(result, (single, right - left, spacing))

    def test_rejects_unrecognized_archive(self):
        with TemporaryDirectory() as root:
            path = Path(root) / "plate-replay.zip"
            path.write_bytes(b"unexpected input")
            with self.assertRaisesRegex(ValueError, "pinned"):
                control.run(path)
