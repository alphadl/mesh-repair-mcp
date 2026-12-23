"""A documentation shortcut must never hide shared geometry or unknown changes."""

import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ci_scope", ROOT / "scripts/ci_scope.py")
scope = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scope)


class ScopeTests(unittest.TestCase):
    def test_docs_only_keep_the_always_on_metadata_gate(self):
        self.assertFalse(any(scope.classify(["README.md", "docs/cad.md"]).values()))

    def test_install_change_keeps_portable_and_windows(self):
        result = scope.classify(["src/agentic_mesh/install.py", "docs/clients.md"])
        self.assertEqual(result, {"portable": True, "client": True, "blender": False, "cad": False})

    def test_shared_code_and_unknown_paths_cannot_skip(self):
        for path in ("src/mesh_repair_advanced/verification.py", "pyproject.toml",
                     ".github/workflows/test.yml", "scripts/ci_scope.py", "new-engine.bin",
                     "src/new_feature.md", "unknown/runtime-data.md"):
            with self.subTest(path=path):
                self.assertTrue(all(scope.classify(["README.md", path]).values()))

    def test_manual_full_and_interactive_pages(self):
        self.assertTrue(all(scope.classify([], full=True).values()))
        self.assertTrue(scope.classify(["docs/install/index.html"])["client"])
        self.assertTrue(scope.classify(["plugins/mesh-repair-mcp/skills/check-cad/SKILL.md"])["client"])


if __name__ == "__main__":
    unittest.main()
