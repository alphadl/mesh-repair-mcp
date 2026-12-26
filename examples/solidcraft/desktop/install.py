"""Install the SolidCraft launcher in a fresh user-owned environment."""
import argparse
from html import escape
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import venv
import webbrowser

VERSION = "0.10.0"

# Use the installed wheel's built-in triangulator so setup needs no CAD app or assets.
SAMPLES = """
import json
from pathlib import Path
from agentic_mesh.plate_demo import CONTRACT, plate_faces, write_stl

Path("plate.json").write_text(json.dumps(CONTRACT, indent=2), encoding="utf-8")
for name, x in [("offset", 20.04), ("nominal", 20.00)]:
    bores = [(-x, 0, 2.5), (x, 0, 2.5)]
    write_stl(Path(name + ".stl"), plate_faces(CONTRACT["expected_dimensions"], bores, split=0))
"""


def command(args):
    if os.name == "nt":
        return "& " + " ".join("'" + str(arg).replace("'", "''") + "'" for arg in args)
    return shlex.join(map(str, args))


def first_run(root, python, launcher):
    """Exercise the installed executable without replacing a user's latest report."""
    samples = root / "sample"
    samples.mkdir()
    bundled = Path(__file__).resolve().with_name("sample")
    if bundled.exists():
        source = "two compact SolidCraft STL exports"
        for name in ("offset.stl", "nominal.stl", "plate.json"):
            part = bundled / name
            if not part.is_file():
                raise SystemExit(f"Missing {name}. Extract the complete setup ZIP and run it again.")
            shutil.copyfile(part, samples / name)
    else:
        source = "two locally generated sample plates"
        subprocess.run([str(python), "-I", "-c", SAMPLES], cwd=samples, check=True)
    out = samples / "reports"
    cards = []
    for name, code, status, spacing in [("offset", 1, "failed", 40.08), ("nominal", 0, "ready", 40)]:
        stl = samples / (name + ".stl")
        args = [str(launcher), f"--out-dir={out}", f"--contract={samples / 'plate.json'}", str(stl)]
        run = subprocess.run([*args, "--no-open"], stdout=subprocess.DEVNULL)
        error = f"Viewer self-test failed for {stl.name}. Do not register this copy."
        if run.returncode != code:
            raise SystemExit(error)
        lines = (out / "mesh-check.txt").read_text(encoding="ascii").splitlines()
        if len(lines) != 4 or lines[:3] != ["MESH-CHECK/1", status, stl.name]:
            raise SystemExit(error)
        reports = [p for p in out.glob("check-*/report.html") if f"Run={p.parent.name} |" in lines[3]]
        if len(reports) != 1:
            raise SystemExit(error)
        report = reports[0]
        data = json.loads(report.with_suffix(".json").read_bytes())
        holes = data["checks"]["holes"]
        if (data["status"] != status
                or round(holes["measured_spacing"], 4) != spacing
                or [m["status"] for m in holes["measurements"]] != ["pass", "pass"]):
            raise SystemExit(error)
        cards.append(f"""<tr><td>{stl.name}</td><td>{holes['measured_spacing']:.2f} mm</td>
<td class="{status}">{status}</td><td><a href="{report.relative_to(root).as_posix()}">Open {name} report</a></td></tr>""")
    reports = Path.home() / "MeshRepairReports"
    directions = (
        "Optional SolidCraft desktop setup\n"
        "On macOS with SolidCraft 0.68.0 through 0.69.1, use the terminal command instead. "
        "If Add app shows <program>, stop. The picker may add a custom slicer.\n\n"
        "Insert > Files > Send to App > Add app...\n"
        "Name: Mesh Repair\n"
        f"Program: {launcher}\n"
        "Format: STL\n"
        "Arguments (one line):\n{file}\n\n"
        "This checks geometry. Add --contract=/absolute/path/to/drawing.json on its own line "
        "for drawing checks. Use a drawing matching your part.\n"
        f"Reports: {reports}\n"
        "Optional panel: https://workshop.solidcraft.io/plugin/alphadl/mesh-check-viewer\n"
    )
    (root / "Send-to-App.txt").write_text(directions, encoding="utf-8")
    shell = "PowerShell" if os.name == "nt" else "your terminal"
    sample_args = [launcher, f"--out-dir={out}", f"--contract={samples / 'plate.json'}"]
    server = Path(launcher).with_name("mesh-repair-mcp" + (".exe" if os.name == "nt" else ""))
    config = {"mcpServers": {"mesh-repair": {
        "command": str(server),
        "args": ["--cad", "--project-dir", str(samples), "--workspace", str(samples / ".work")],
    }}}
    start = root / "Start-here.html"
    start.write_text(f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Mesh Repair · Your first STL checks</title>
<style>
body{{font:16px/1.55 system-ui,sans-serif;color:#193246;max-width:48rem;margin:5vh auto;padding:0 5%}}
header{{font-size:.8rem;font-weight:bold;letter-spacing:.12em}}h1{{line-height:1.2}}h2{{font-size:1.25rem}}
table{{width:100%;border-collapse:collapse;text-align:left}}td,th{{padding:.55em .2em;border-bottom:1px solid #cbdce4}}
a{{color:#005b97}}.ready{{color:#00634e}}.failed{{color:#a1391b}}
pre,code{{overflow-wrap:anywhere;white-space:pre-wrap}}pre{{padding:1em;background:#eff5f8;font-size:.9rem}}
</style>
<header>MESH REPAIR {VERSION} · SETUP COMPLETE</header>
<h1>Both holes pass. Why does one plate fail?</h1>
<p>Setup checked {source} against <a href="sample/plate.json">one drawing</a>.
Moving each hole outward by 0.04 mm keeps both centers within tolerance.
Their spacing exceeds the 40.05 mm limit by 0.03 mm. The first failure is expected.</p>
<table><tr><th>Sample</th><th>Spacing</th><th>Verdict</th><th>Local HTML</th></tr>
{''.join(cards)}</table>
<h2>Check your own STL</h2>
<p>In {shell}, replace the last argument with your exported STL path.
This checks geometry alone. Add your own drawing to check dimensions.</p>
<pre>{escape(command([launcher, 'your-part.stl']))}</pre>
<p>Your checks write to <code>{escape(str(reports))}</code>. The examples stay separate.</p>
<h2>Try the optional SolidCraft panel</h2>
<p>In <a href="https://workshop.solidcraft.io/plugin/alphadl/mesh-check-viewer">Mesh Check Viewer</a>,
grant read access to this sample report folder only.</p><pre>{escape(str(out))}</pre>
<p>Choose Model → Mesh Check Viewer: refresh → Run. The latest sample is nominal.stl.
Run either command in {shell}, then choose Refresh report. Check the file name each time.</p>
<pre>{escape(command([*sample_args, samples / 'offset.stl']))}</pre>
<pre>{escape(command([*sample_args, samples / 'nominal.stl']))}</pre>
<p>For your own exports, switch the folder to your reports after your first check.</p>
<details><summary>Try Mesh Repair MCP in an agent</summary>
<p>For clients that accept <code>mcpServers</code>, merge this entry into your settings.
It uses the installed server in CAD mode and resolves relative paths in the sample folder.
Setup leaves your client configuration unchanged. Use trusted files and clients. The server can access paths outside this folder.</p>
<pre id="mcp">{escape(json.dumps(config, indent=2))}</pre>
<p>Restart the client and try this request. The agent can read the drawing from the prompt.</p>
<pre>Call mesh_check on offset.stl and nominal.stl separately. For each call, use the JSON below
as acceptance. Compare measured spacing with tolerance and explain why just one plate fails.
Leave both files unchanged.
{escape((samples / "plate.json").read_text(encoding="utf-8"))}</pre>
<p>These calls return results in the client. The panel displays checks from the viewer.</p></details>
<details><summary>Optional Send to App settings</summary><pre>{escape(directions)}</pre></details>
</html>""", encoding="utf-8")
    return start


def install(parent, wheel_dir=None, open_page=False):
    if sys.version_info < (3, 10):
        raise SystemExit("Install Python 3.10 or later, then run this installer again.")
    parent = parent.expanduser().absolute()
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Never update an executable the user has previously approved in the CAD app.
    root = Path(tempfile.mkdtemp(prefix=f"viewer-{VERSION}-", dir=parent))
    print(f"Creating a new environment in {root}", flush=True)
    venv.EnvBuilder(with_pip=True).create(root)
    programs = root / ("Scripts" if os.name == "nt" else "bin")
    suffix = ".exe" if os.name == "nt" else ""
    python = programs / ("python" + suffix)
    args = [str(python), "-I", "-m", "pip", "--isolated", "install",
            "--no-input", "--disable-pip-version-check", "--only-binary=:all:"]
    if wheel_dir:
        args += ["--no-index", "--find-links", str(wheel_dir.resolve())]
    subprocess.run([*args, f"mesh-repair-mcp=={VERSION}"], check=True)
    launcher = programs / ("mesh-repair-view" + suffix)
    start = first_run(root, python, launcher)
    print(f"Two sample checks matched. Open {start}")
    print(f"Program: {launcher}\nSolidCraft settings: {root / 'Send-to-App.txt'}")
    if open_page:
        try:
            webbrowser.open(start.as_uri())
        except (OSError, webbrowser.Error):
            pass  # Printed above for systems without a default browser.
    return launcher


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parent", type=Path, default=Path.home() / "MeshRepairTools")
    parser.add_argument("--offline", type=Path, metavar="WHEELS",
                        help="Use only trusted local wheels for Mesh Repair MCP and NumPy")
    parser.add_argument("--open", action="store_true", help="Open the local sample results after setup")
    options = parser.parse_args()
    install(options.parent, options.offline, options.open)
