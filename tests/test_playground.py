"""Check the local-only playground, including the exact deployed JavaScript."""

import base64
from html.parser import HTMLParser
from pathlib import Path
import re
import shutil
import struct
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs" / "playground"


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.resources = []
        self.links = []
        self.ids = []
        self.policy = ""
        self.forbidden = []

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        if "id" in attrs:
            self.ids.append(attrs["id"])
        if "src" in attrs:
            self.resources.append(attrs["src"])
        if tag == "link":
            self.resources.append(attrs["href"])
        if tag == "a":
            self.links.append(attrs["href"])
        if attrs.get("http-equiv") == "Content-Security-Policy":
            self.policy = attrs["content"]
        if tag in {"form", "iframe", "object", "embed"} or "ping" in attrs:
            self.forbidden.append(tag)


class PlaygroundTests(unittest.TestCase):
    def test_offline_assets_and_privacy(self):
        page = Page()
        page.feed((SITE / "index.html").read_text(encoding="utf-8"))
        self.assertIn("default-src 'none'", page.policy)
        self.assertIn("connect-src 'none'", page.policy)
        self.assertIn("worker-src 'self'", page.policy)
        self.assertFalse(page.forbidden)
        self.assertEqual(len(set(page.ids)), len(page.ids))
        self.assertCountEqual(
            page.resources,
            ["playground.css", "app.js", "viewer.js", "sample.js", "mesh.js"],
        )
        for name in page.resources:
            source = (SITE / name).read_text(encoding="utf-8")
            if name != "sample.js":
                self.assertNotRegex(
                    source,
                    r"fetch\(|sendBeacon|XMLHttpRequest|WebSocket|localStorage|document\.cookie",
                )
        self.assertIn("../auto/", page.links)
        for link in page.links:
            if "?template=" in link:
                self.assertTrue(
                    (
                        ROOT / ".github/ISSUE_TEMPLATE" / link.split("?template=")[1]
                    ).is_file()
                )
        app = (SITE / "app.js").read_text(encoding="utf-8")
        self.assertIn("new Worker('mesh.js')", app)
        self.assertTrue(set(re.findall(r"\$\('([A-Za-z]+)'\)", app)) <= set(page.ids))

    def test_local_stl_has_a_duplicate_triangle(self):
        source = (SITE / "sample.js").read_text(encoding="ascii")
        raw = base64.b64decode("".join(re.findall('"([A-Za-z0-9+/=]+)"', source)))
        size = struct.unpack_from("<I", raw, 80)[0]
        self.assertEqual(size, 481)
        self.assertEqual(len(raw), 84 + 50 * size)
        self.assertEqual(raw[96:132], raw[-38:-2])

    @unittest.skipUnless(shutil.which("node"), "requires Node.js")
    def test_shipped_javascript(self):
        result = subprocess.run(
            ["node", str(ROOT / "scripts/test_playground.js")],
            capture_output=True,
            cwd=ROOT,
            encoding="utf-8",
            timeout=35,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Verified STL cleanup", result.stdout)
