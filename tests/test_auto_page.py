"""Build the public Auto downloads offline and check what each client receives."""

import base64
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from urllib.parse import parse_qs, unquote, urlsplit
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
VERSION = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))["version"]


class Links(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.urls = []
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag == "a" and "href" in dict(attrs):
            self.urls.append(urlsplit(dict(attrs)["href"]))


class AutoPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory(prefix="private-build-")
        cls.addClassCleanup(folder.cleanup)
        cls.out = Path(folder.name) / "auto site"
        subprocess.run(
            [sys.executable, str(ROOT / "scripts/build_auto_page.py"), str(cls.out)],
            check=True,
            cwd=ROOT,
            env=dict(os.environ, TMPDIR=folder.name, TEMP=folder.name, TMP=folder.name),
            timeout=90,
        )
        cls.page = (cls.out / "index.html").read_text(encoding="utf-8")
        plugin = ROOT / "plugins/mesh-repair-auto/.mcp.json"
        cls.config = json.loads(plugin.read_text(encoding="utf-8"))["mcpServers"][
            "mesh-repair-auto"
        ]

    def test_page_links_resolve_and_editor_settings_match_plugin(self):
        self.assertNotRegex(self.page, r"@[A-Z_]+@")
        urls = Links(self.page).urls
        for url in urls:
            if not url.scheme and url.path and not url.path.startswith("../"):
                self.assertTrue((self.out / url.path).is_file(), url.path)
        (cursor,) = [url for url in urls if url.scheme == "cursor"]
        self.assertEqual(cursor.netloc, "anysphere.cursor-deeplink")
        self.assertEqual(cursor.path, "/mcp/install")
        params = parse_qs(cursor.query)
        self.assertEqual(params["name"], ["mesh-repair-auto"])
        actual = json.loads(base64.b64decode(params["config"][0], validate=True))
        self.assertEqual(actual, self.config)
        (vscode,) = [url for url in urls if url.scheme == "vscode"]
        self.assertEqual(vscode.path, "mcp/install")
        self.assertEqual(
            json.loads(unquote(vscode.query)),
            {"name": "mesh-repair-auto", "type": "stdio", **self.config},
        )

    def test_project_commands_use_the_release_and_persistent_uvx(self):
        self.assertEqual(
            self.config["args"],
            [
                f"mesh-repair-mcp@{VERSION}",
                "--auto",
                "--workspace",
                "~/.mesh-repair-workspace",
            ],
        )
        self.assertIn(f"uvx --from mesh-repair-mcp=={VERSION} mesh-repair ", self.page)
        self.assertIn("client + ' --mode auto --launcher uvx'", self.page)
        self.assertIn("command + 'setup ' + flags", self.page)
        self.assertIn("command + 'uninstall ' + flags", self.page)
        self.assertIn("auto bracket.stl --contract drawing.json --lang ", self.page)
        self.assertIn(f"/releases/tag/v{VERSION}", self.page)
        self.assertIn(f"pypi.org/project/mesh-repair-mcp/{VERSION}/", self.page)
        for obsolete in (
            "--source-revision",
            "/archive/",
            "LOCAL PREVIEW",
            "预览版源码",
        ):
            self.assertNotIn(obsolete, self.page)

    def test_downloads_use_one_release_and_match_checksums(self):
        source = f"mesh-repair-mcp=={VERSION}"
        for client in ("claude", "codex"):
            stem = f"install-{client}"
            with ZipFile(self.out / (stem + "-macos.zip")) as archive:
                script = archive.read(stem + ".command")
                self.assertIn(source.encode(), script)
                self.assertEqual(script, (self.out / (stem + ".command")).read_bytes())
            self.assertIn(source.encode(), (self.out / (stem + ".cmd")).read_bytes())
        with ZipFile(self.out / "mesh-repair-auto.mcpb") as archive:
            self.assertIn(source.encode(), archive.read("pyproject.toml"))
        manifest = self.out / "SHA256SUMS"
        self.assertCountEqual(
            manifest.read_text(encoding="ascii").splitlines(),
            [
                f"{sha256(path.read_bytes()).hexdigest()}  {path.name}"
                for path in self.out.iterdir()
                if path != manifest
            ],
        )

    def test_examples_show_verified_and_withheld_outcomes_offline(self):
        with ZipFile(self.out / "sample-parts.zip") as archive:
            self.assertCountEqual(
                archive.namelist(), ["bracket.stl", "offset.stl", "drawing.json"]
            )
            self.assertEqual(
                json.loads(archive.read("drawing.json"))["expected_hole_spacing"],
                {"distance": 40, "tolerance": 0.05},
            )
        for lang, locale in (("zh", "zh-CN"), ("en", "en")):
            for name in ("bracket", "offset"):
                with self.subTest(language=lang, part=name):
                    path = self.out / f"{name}-{lang}.html"
                    report = path.read_text(encoding="utf-8")
                    self.assertIn(f'<html lang="{locale}">', report)
                    self.assertIn(name + ".stl", report)
                    self.assertNotIn("private-build-", report)
                    self.assertNotIn("<script", report.lower())
                    self.assertIn("data:image/png;base64,", report)
                    if name == "bracket":
                        self.assertIn("repaired.stl", report)
                        self.assertIn('class="hero pass"', report)
                    else:
                        self.assertNotIn("repaired.stl", report)
                        self.assertIn('class="hero fail"', report)
                        self.assertIn("40.5", report)
