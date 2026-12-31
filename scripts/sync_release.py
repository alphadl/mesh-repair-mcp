"""Generate release pins from pyproject.toml; --check rejects stale tracked files.

Historical benchmark results, changelog entries and compatibility guards are
deliberately excluded. The independently pinned README Action has its own
reviewed commit/version in release-links.json until a new release is published.
"""

import argparse
import base64
import json
from pathlib import Path
import re
from urllib.parse import quote

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]
VERSION = r"\d+\.\d+\.\d+"
DOCS = (
    "README.md", "PYPI.md", "docs/100-models.md", "docs/glb.md", "docs/auto.md", "docs/clients.md", "docs/cad.md",
    "docs/cad-zh.md", "docs/plugins.md", "docs/desktop.md", "docs/action.md",
    "docs/agent-examples.md", "docs/release.md", "docs/install/index.html", "docs/intent.md",
    "examples/plate_demo/quickstart.ipynb", "examples/solidcraft/README.md",
    "examples/solidcraft/desktop/README.md", "examples/solidcraft/plugin/README.md",
)


def version(root=ROOT):
    value = tomllib.loads((root / "pyproject.toml").read_text())["project"]["version"]
    if not re.fullmatch(VERSION, value):
        raise ValueError("Use a stable three-part package version in pyproject.toml")
    return value


def pinned_text(text, release):
    for prefix in (
        r"mesh-repair-mcp(?:==|@|%40)", r"mesh-repair-mcp\[(?:textures|untangle)\]==",
        r"/project/mesh-repair-mcp/",
        r"mesh_repair_mcp-",
        r"PyPI(?: version)? ",
    ):
        text = re.sub(r"(" + prefix + r")" + VERSION,
                      lambda m: m[1] + release, text)
    text = re.sub(r"\[" + VERSION + r" package on PyPI\]",
                  f"[{release} package on PyPI]", text)
    return text


def generated(root=ROOT):
    release = version(root)
    output = {}

    def edit(path, transform):
        source = (root / path).read_text(encoding="utf-8")
        output[path] = transform(source)

    for path in ("src/agentic_mesh/__init__.py", "src/mesh_repair_advanced/__init__.py"):
        edit(path, lambda s: re.sub(r'^__version__ = "[^"]+"$',
                                   f'__version__ = "{release}"', s, flags=re.M))
    for path in (
        "server.json", "desktop/manifest.json", "desktop/auto/manifest.json",
        "plugins/mesh-repair-mcp/.claude-plugin/plugin.json",
        "plugins/mesh-repair-auto/.claude-plugin/plugin.json",
        "plugins/mesh-repair-core/plugin.json",
    ):
        edit(path, lambda s: re.sub(r'("version"\s*:\s*")[^"]+("\s*[,}])',
                                   lambda m: m[1] + release + m[2], s))
    for path in ("plugins/mesh-repair-mcp/.mcp.json", "plugins/mesh-repair-auto/.mcp.json",
                 "plugins/mesh-repair-core/mcp.json",
                 "desktop/pyproject.toml", "examples/solidcraft/desktop/pyproject.toml",
                 "action.yml"):
        edit(path, lambda s: pinned_text(s, release))
    output["desktop/pyproject.toml"] = re.sub(
        r'^version = "[^"]+"$', f'version = "{release}"',
        output["desktop/pyproject.toml"], flags=re.M)
    edit("examples/solidcraft/desktop/install.py",
         lambda s: re.sub(r'^VERSION = "[^"]+"$', f'VERSION = "{release}"', s, flags=re.M))
    for path in DOCS:
        edit(path, lambda s: pinned_text(s, release))
    for path in ("PYPI.md", "examples/solidcraft/desktop/README.md", "examples/solidcraft/plugin/README.md"):
        output[path] = re.sub(r"(Installing |Setup installs Mesh Repair MCP |It installs Mesh Repair MCP |from Mesh Repair MCP )" + VERSION,
                              lambda m: m[1] + release, output[path])
    output["docs/install/index.html"] = re.sub(r"· v" + VERSION,
                                               "· v" + release, output["docs/install/index.html"])
    output["docs/intent.md"] = re.sub(r"Mesh Repair MCP " + VERSION,
                                    "Mesh Repair MCP " + release, output["docs/intent.md"])

    # The encoded install links are generated from the same CAD config as the
    # visible commands. Do not try to edit encoded version text in place.
    config = {"command": "uvx", "args": [f"mesh-repair-mcp@{release}", "--cad", "--workspace", "~/.mesh-repair-workspace"]}
    compact = lambda obj: json.dumps(obj, separators=(",", ":"))
    cursor = quote(base64.b64encode(compact(config).encode()).decode(), safe="")
    vscode = quote(compact({"type": "stdio", **config}), safe="")
    output["README.md"] = re.sub(r"^\[cursor-install\]: .*",
        "[cursor-install]: https://cursor.com/install-mcp?name=mesh-repair-mcp&config=" + cursor,
        output["README.md"], flags=re.M)
    output["README.md"] = re.sub(r"^\[vscode-install\]: .*",
        "[vscode-install]: https://vscode.dev/redirect/mcp/install?name=mesh-repair-mcp&config=" + vscode,
        output["README.md"], flags=re.M)
    page = output["docs/install/index.html"]
    page = re.sub(r'(<a id="open-cursor"[^>]*href=")[^"]+',
                  lambda m: m[1] + "cursor://anysphere.cursor-deeplink/mcp/install?name=mesh-repair-mcp&amp;config=" + cursor, page)
    page = re.sub(r'(<a id="open-vscode"[^>]*href=")[^"]+',
                  lambda m: m[1] + "vscode:mcp/install?" + quote(compact({"name": "mesh-repair-mcp", "type": "stdio", **config}), safe=""), page)
    output["docs/install/index.html"] = page

    links = json.loads((root / "release-links.json").read_text())
    commit, checker = links["action_commit"], links["action_package_version"]
    if not re.fullmatch(r"[0-9a-f]{40}", commit) or not re.fullmatch(VERSION, checker):
        raise ValueError("The README Action requires a reviewed full SHA and package version")
    # The standalone runner also needs a wheel that is already on PyPI.
    runner = "skills/mesh-repair/scripts/repair.py"
    edit(runner, lambda s: pinned_text(s, checker))
    if output[runner].count(f'"mesh-repair-mcp=={checker}"') != 1:
        raise ValueError("Expected one pinned mesh-repair-mcp dependency in the skill runner")
    # The Action pin advances after PyPI publication. A dynamic badge fetched
    # while staging a release can cache the previous package under the new URL.
    badge = (f"[![PyPI v{checker}](https://img.shields.io/badge/PyPI-v{checker}-2463A1"
             f"?logo=pypi&logoColor=white)](https://pypi.org/project/mesh-repair-mcp/{checker}/)")
    output["README.md"], count = re.subn(
        r"^\[!\[PyPI(?: v[\d.]+)?\]\([^)\n]+\)\]\([^)\n]+\)$",
        badge, output["README.md"], flags=re.M)
    if count != 1:
        raise ValueError("Expected one PyPI badge in README.md")
    output["README.md"] = re.sub(r"(uses: alphadl/mesh-repair-mcp@)[0-9a-f]{40}",
                                  lambda m: m[1] + commit, output["README.md"])
    output["README.md"] = re.sub(r"(mesh-repair-mcp/blob/)[0-9a-f]{40}(/action.yml)",
                                  lambda m: m[1] + commit + m[2], output["README.md"])
    output["README.md"] = re.sub(r"(The pinned action above installs Mesh Repair MCP )" + VERSION,
                                  lambda m: m[1] + checker, output["README.md"])
    return output


def synchronize(root=ROOT, *, check=False):
    changed = []
    for name, content in generated(root).items():
        path = root / name
        if path.read_text(encoding="utf-8") == content:
            continue
        changed.append(name)
        if not check:
            path.write_text(content, encoding="utf-8")
    return changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    changed = synchronize(check=options.check)
    if changed:
        print(("Stale release files: " if options.check else "Updated: ") + ", ".join(changed))
    else:
        print("Release versions and install links are consistent.")
    return 1 if options.check and changed else 0


if __name__ == "__main__":
    raise SystemExit(main())
