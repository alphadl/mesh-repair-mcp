"""Run actual bpy-dependent integration modules, without altering a user's scene."""

from pathlib import Path
import sys
import unittest

import bpy  # Refuse a missing Blender runtime rather than passing with skips.

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
patterns = ["test_blender_integration.py", "test_*_blender.py"]
suite = unittest.TestSuite()
for pattern in patterns:
    suite.addTests(
        unittest.defaultTestLoader.discover(
            str(ROOT / "tests" / "advanced"), pattern=pattern
        )
    )
result = unittest.TextTestRunner(verbosity=2).run(suite)
if not result.wasSuccessful() or not result.testsRun or result.skipped:
    raise RuntimeError("Blender integration suite failed")
