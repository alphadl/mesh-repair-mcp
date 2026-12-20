"""Verify the actual install URLs and the copyable settings without opening clients."""

import base64
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import unittest
from urllib.parse import parse_qs, unquote, urlsplit


ROOT = Path(__file__).resolve().parents[1]
NAME = "mesh-repair-mcp"
VERSION = json.loads((ROOT / "server.json").read_text(encoding="utf-8"))["version"]
PACKAGE = f"{NAME}@{VERSION}"
CONFIG = {
    "command": "uvx",
    "args": [PACKAGE, "--cad", "--workspace", "~/.mesh-repair-workspace"],
}


class InstallPage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = {}
        self.text = {}
        self.copies = set()
        self.active = None
        self.resources = []
        self.policy = ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a" and "id" in attrs and "href" in attrs:
            self.links[attrs["id"]] = attrs["href"]
        if "data-copy" in attrs:
            self.copies.add(attrs["data-copy"])
        if tag in ("pre", "script"):
            self.active = attrs.get("id", tag)
            self.text[self.active] = ""
        if "src" in attrs or tag in ("link", "iframe", "form") or "ping" in attrs:
            self.resources.append(tag)
        if attrs.get("http-equiv") == "Content-Security-Policy":
            self.policy = attrs["content"]

    def handle_data(self, data):
        if self.active:
            self.text[self.active] += data

    def handle_endtag(self, tag):
        if tag in ("pre", "script"):
            self.active = None


class InstallLinks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = InstallPage()
        cls.page.feed((ROOT / "docs/install/index.html").read_text(encoding="utf-8"))

    def test_readme_editor_installs(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for editor, endpoint in (
            ("cursor", "https://cursor.com/install-mcp"),
            ("vscode", "https://vscode.dev/redirect/mcp/install"),
        ):
            with self.subTest(editor=editor):
                label = f"{editor}-install"
                self.assertIn(f"][{label}]", readme)
                (link,) = re.findall(rf"^\[{label}\]: (\S+)$", readme, re.MULTILINE)
                url = urlsplit(link)
                self.assertEqual(url._replace(query="").geturl(), endpoint)
                query = parse_qs(url.query, strict_parsing=True)
                self.assertEqual(query.keys(), {"name", "config"})
                self.assertEqual(query["name"], [NAME])
                (encoded,) = query["config"]
                if editor == "cursor":
                    config = json.loads(base64.b64decode(encoded, validate=True))
                    self.assertEqual(config, CONFIG)
                else:
                    self.assertEqual(json.loads(encoded), {"type": "stdio", **CONFIG})

    def test_colab_quickstart(self):
        path = "examples/plate_demo/quickstart.ipynb"
        url = (
            f"https://colab.research.google.com/github/alphadl/{NAME}/blob/main/{path}"
        )
        for doc in ("README.md", "PYPI.md", "docs/cad-zh.md"):
            self.assertIn(f"]({url})", (ROOT / doc).read_text(encoding="utf-8"))
        notebook = json.loads((ROOT / path).read_text(encoding="utf-8"))
        code = [
            "".join(cell["source"])
            for cell in notebook["cells"]
            if cell["cell_type"] == "code"
        ]
        self.assertIn(f'"{NAME}=={VERSION}"', "\n".join(code))
        for source in code:
            compile(source, path, "exec")

    def test_cursor(self):
        url = urlsplit(self.page.links["open-cursor"])
        self.assertEqual(
            (url.scheme, url.netloc, url.path),
            ("cursor", "anysphere.cursor-deeplink", "/mcp/install"),
        )
        query = parse_qs(url.query, strict_parsing=True)
        self.assertEqual(query["name"], [NAME])
        (encoded,) = query["config"]
        self.assertEqual(json.loads(base64.b64decode(encoded, validate=True)), CONFIG)
        self.assertEqual(
            json.loads(self.page.text["cursor-json"]), {"mcpServers": {NAME: CONFIG}}
        )

    def test_vscode(self):
        url = urlsplit(self.page.links["open-vscode"])
        self.assertEqual(
            (url.scheme, url.netloc, url.path), ("vscode", "", "mcp/install")
        )
        config = {"type": "stdio", **CONFIG}
        self.assertEqual(json.loads(unquote(url.query)), {"name": NAME, **config})
        self.assertEqual(
            json.loads(self.page.text["vscode-json"]), {"servers": {NAME: config}}
        )

    def test_desktop_download(self):
        self.assertEqual(self.page.links["desktop-bundle"], "./mesh-repair-mcp.mcpb")

    def test_copy_commands(self):
        workspace = '--workspace "$HOME/.mesh-repair-workspace"'
        self.assertEqual(
            self.page.text["codex-cli"],
            f"codex mcp add {NAME} -- uvx {PACKAGE} --cad {workspace}",
        )
        self.assertEqual(
            self.page.text["claude-cli"],
            f'claude mcp add --scope local {NAME} -- uvx {PACKAGE} --cad --project-dir "$PWD" {workspace}',
        )
        self.assertTrue(
            {"codex-cli", "claude-cli", "cursor-json", "vscode-json"}
            <= self.page.copies
        )
        for key in self.page.copies:
            self.assertTrue(self.page.text[key].strip())

    def test_codex_prefills_the_displayed_command(self):
        script = self.page.text["script"]
        self.assertIn(
            'codex.href = "codex://new?prompt=" + encodeURIComponent(', script
        )
        self.assertIn('document.getElementById("codex-cli").textContent', script)
        self.assertNotIn("location.href =", script)

    def test_offline_and_private(self):
        self.assertEqual(self.page.resources, [])
        self.assertIn("default-src 'none'", self.page.policy)
        self.assertNotIn("connect-src", self.page.policy)
        self.assertNotRegex(
            self.page.text["script"],
            r"fetch\(|sendBeacon|XMLHttpRequest|localStorage|document\.cookie",
        )
