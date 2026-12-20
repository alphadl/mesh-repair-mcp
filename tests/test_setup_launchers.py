"""Offline launcher tests. No package download, real dialog or client settings."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "build_launchers.py"
VERSION = json.loads((SCRIPT.parents[1] / "server.json").read_text(encoding="utf-8"))[
    "version"
]
REVISION = "0123456789abcdef" * 2 + "abc12345"
SOURCE = f"mesh-repair-mcp=={VERSION}"


def expected_args(client, project):
    return [
        "--from",
        SOURCE,
        "mesh-repair",
        "setup",
        client,
        "--mode",
        "auto",
        "--launcher",
        "uvx",
        "--project-dir",
        str(project),
    ]


class LauncherTests(unittest.TestCase):
    def setUp(self):
        child = tempfile.TemporaryDirectory()
        self.addCleanup(child.cleanup)
        self.root = Path(child.name).resolve()
        self.output = self.root / "built launchers"

    def build(self, out, revision=None, *, check=True):
        pin = [] if revision is None else ["--revision", revision]
        return subprocess.run(
            [sys.executable, str(SCRIPT), *pin, "--out", str(out)],
            cwd=self.root,
            capture_output=True,
            check=check,
            timeout=15,
        )

    def test_archives_and_scripts_are_pinned_and_reproducible(self):
        other = self.root / "other"
        self.build(self.output)
        self.build(other)
        self.assertEqual(len(list(self.output.iterdir())), 6)
        for file in self.output.iterdir():
            self.assertEqual(file.read_bytes(), (other / file.name).read_bytes())
        for client in ("codex", "claude"):
            stem = f"install-{client}"
            mac = self.output / (stem + ".command")
            if os.name == "posix":
                self.assertEqual(mac.stat().st_mode & 0o777, 0o755)
            with ZipFile(self.output / (stem + "-macos.zip")) as archive:
                self.assertEqual(archive.namelist(), [mac.name])
                self.assertEqual(
                    archive.getinfo(mac.name).external_attr >> 16, 0o100755
                )
                self.assertEqual(archive.read(mac.name), mac.read_bytes())
            windows = (self.output / (stem + ".cmd")).read_bytes().decode("ascii")
            self.assertNotIn("\n", windows.replace("\r\n", ""))
            self.assertIn("-NoProfile -NonInteractive -STA", windows)
            self.assertIn("System.Windows.Forms.FolderBrowserDialog", windows)
            self.assertIn("$project = $dialog.SelectedPath", windows)
            self.assertIn("--project-dir $project", windows)
            self.assertIn("exit $LASTEXITCODE", windows)
            for script in (windows, mac.read_text(encoding="ascii")):
                self.assertIn(
                    f"--from '{SOURCE}' mesh-repair setup {client} --mode auto", script
                )
                self.assertIn("--launcher uvx", script)
                self.assertNotIn("--source-revision", script)

    def test_explicit_git_revision_is_still_available_to_developers(self):
        self.build(self.output, REVISION.upper())
        for extension in ("cmd", "command"):
            script = (self.output / f"install-codex.{extension}").read_text(
                encoding="ascii"
            )
            self.assertIn(f"/archive/{REVISION}.zip", script)
            self.assertIn(f"--source-revision '{REVISION}'", script)
            self.assertNotIn("mesh-repair-mcp==", script)

    def test_bad_revisions_and_existing_output_are_refused(self):
        for rev in (
            "main",
            "a" * 39,
            "a" * 41,
            "z" * 40,
            REVISION + "\n",
            "x&echo bad",
        ):
            self.assertNotEqual(self.build(self.output, rev, check=False).returncode, 0)
            self.assertFalse(self.output.exists())
        self.output.mkdir()
        self.assertNotEqual(self.build(self.output, check=False).returncode, 0)
        self.assertEqual(list(self.output.iterdir()), [])

    @unittest.skipUnless(os.name == "posix", "requires a POSIX shell")
    def test_mac_folder_selection_cancellation_and_setup_failures(self):
        self.build(self.output)
        home = self.root / "temporary home"
        tools = home / ".local/bin"
        tools.mkdir(parents=True)
        project = self.root / """CAD's 试验 "$HOME" $(exit 18) & [*];""".strip()
        project.mkdir()
        picker, uvx = tools / "picker", tools / "uvx"
        picker.write_text(
            '#!/bin/sh\nprintf "%s\\n" "$FOLDER"\nexit "$PICKER_STATUS"\n',
            encoding="ascii",
        )
        uvx.write_text(
            '#!/bin/sh\n[ "$PWD:$UV_NO_CONFIG:$UV_NO_ENV_FILE" = "/:1:1" ] || exit 31\n'
            'printf "%s\\0" "$@" > "$HOME/args"\nexit "$SETUP_STATUS"\n',
            encoding="ascii",
        )
        for tool in (picker, uvx):
            tool.chmod(0o755)
        args = home / "args"

        def run(script, folder=str(project), picker_status=0, setup_status=0):
            result = subprocess.run(
                [str(script)],
                cwd=self.root,
                stdin=subprocess.DEVNULL,
                timeout=15,
                capture_output=True,
                env={
                    "HOME": str(home),
                    "PATH": ".",
                    "FOLDER": folder,
                    "PICKER_STATUS": str(picker_status),
                    "SETUP_STATUS": str(setup_status),
                },
            )
            return result

        for client in ("codex", "claude"):
            script = self.output / f"install-{client}.command"
            original = script.read_text(encoding="ascii")
            self.assertIn("/usr/bin/osascript", original)
            self.assertIn("choose folder with prompt", original)
            # Replace the system-only picker and omit all system tool directories.
            stub = original.replace("/usr/bin/osascript", '"$HOME/.local/bin/picker"')
            stub = stub.replace(
                ":/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH", ""
            )
            self.assertIn('PATH="$HOME/.local/bin"', stub)
            script.write_bytes(stub.encode("ascii"))
            self.assertEqual(run(script, folder="").returncode, 0)
            self.assertNotEqual(run(script, picker_status=1).returncode, 0)
            self.assertNotEqual(run(script, folder=".").returncode, 0)
            self.assertNotEqual(
                run(script, folder=str(self.root / "missing")).returncode, 0
            )
            self.assertFalse(args.exists())
            for status in (0, 9):
                result = run(script, setup_status=status)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertEqual(
                    args.read_bytes().decode().split("\0"),
                    expected_args(client, project) + [""],
                )
                args.unlink()
        uvx.unlink()
        result = run(script)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"Install uv", result.stderr)

    @unittest.skipUnless(os.name == "nt", "requires Windows PowerShell")
    def test_windows_passes_selected_folder_as_one_argument(self):
        self.build(self.output)
        project = self.root / "CAD's 试验 $HOME & (x) %TEMP% !"
        project.mkdir()
        fake = self.root / "fake.py"
        fake.write_text(
            "import json, sys\nfrom pathlib import Path\n"
            "Path(__file__).with_suffix('.json').write_text(json.dumps(sys.argv[1:]))\n"
            "sys.exit(11)\n",
            encoding="ascii",
        )
        for client in ("codex", "claude"):
            cmd = (self.output / f"install-{client}.cmd").read_text(encoding="ascii")
            # Exercise the actual cmd.exe to PowerShell boundary. Substitute an
            # offline Python recorder and a non-interactive folder selection.
            begin = cmd.index("$uvx = Get-Command")
            end = cmd.index("if (-not [System.IO.Directory]::Exists")
            cmd = (cmd[:begin] + "$project = $env:TEST_FOLDER; " + cmd[end:]).replace(
                "& $uvx.Source", "& $env:TEST_PYTHON -I $env:TEST_RECORDER"
            )
            self.assertNotIn("ShowDialog", cmd)
            self.assertNotIn("$uvx", cmd)
            (self.root / "test.cmd").write_text(cmd, encoding="ascii")
            result = subprocess.run(
                ["cmd.exe", "/d", "/c", "test.cmd"],
                cwd=self.root,
                env=dict(
                    os.environ,
                    TEST_FOLDER=str(project),
                    TEST_PYTHON=sys.executable,
                    TEST_RECORDER=str(fake),
                ),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=20,
            )
            self.assertEqual(result.returncode, 11, result.stderr)
            self.assertEqual(
                json.loads(fake.with_suffix(".json").read_text()),
                expected_args(client, project),
            )
