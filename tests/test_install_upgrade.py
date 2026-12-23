"""Existing clients can change mode without losing user-owned settings."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import patch

from agentic_mesh import install
from agentic_mesh.interfaces import main


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / "部件 project"
        self.project.mkdir()
        home = patch.object(Path, "home", return_value=self.root)
        home.start()
        self.addCleanup(home.stop)
        probe = patch("agentic_mesh.probe.probe", return_value={"tools": ["mesh_check"]})
        self.probe = probe.start()
        self.addCleanup(probe.stop)
        self.command = str(self.root / "bin" / "uvx")

    def legacy(self, client, mode="cad", *, entry=None):
        path = self.project / install.CLIENTS[client]
        path.parent.mkdir(exist_ok=True)
        if entry is None:
            entry = install.cad_entry(
                self.project, self.command, ["mesh-repair-mcp@0.6.0"], mode=mode
            )
            if client == "vscode":
                entry["type"] = "stdio"
        if client == "codex":
            prefix = '# keep this comment\r\n[mcp_servers.other]\r\ncommand = "another"\r\n'
            original = prefix + "\n\n" + install.codex_block(entry)
        else:
            section = "servers" if client == "vscode" else "mcpServers"
            original = json.dumps(
                {"inputs": [{"id": "preserve-me"}], section: {
                    "other": {"env": {"TOKEN": "unrelated-private-value"}},
                    install.NAME: entry,
                }}, ensure_ascii=False,
            )
        path.write_bytes(original.encode("utf-8"))
        return path, entry, original

    def upgrade(self, client, **kwargs):
        return install.configure(
            client, self.project, self.command, ["mesh-repair-mcp@0.7.0"],
            mode="core", upgrade=True, **kwargs,
        )

    def test_legacy_upgrade_preview_backup_and_repeat_for_every_client(self):
        for client in install.CLIENTS:
            with self.subTest(client=client):
                path, old, original = self.legacy(client)
                preview = self.upgrade(client, dry_run=True)
                self.probe.assert_not_called()
                self.assertEqual(preview["planned"], "upgraded")
                self.assertEqual(preview["changes"]["before"], old)
                self.assertIn("--core", preview["changes"]["after"]["args"])
                self.assertEqual(path.read_bytes(), original.encode("utf-8"))
                self.assertFalse(install._receipt_path(path, client).exists())
                self.assertFalse(list(path.parent.glob("*.mesh-repair-backup-*")))

                result = self.upgrade(client)
                self.assertEqual(result["status"], "upgraded")
                self.assertEqual(result["ownership"], "legacy_0.6.0_layout")
                backup = Path(result["backup_path"])
                self.assertEqual(backup.read_bytes(), original.encode("utf-8"))
                if os.name != "nt":
                    self.assertEqual(backup.stat().st_mode & 0o777, 0o600)
                self.assertNotIn("unrelated-private-value", json.dumps(result))
                if client == "codex":
                    self.assertTrue(path.read_bytes().startswith(original.split("\n\n")[0].encode()))
                    current = install._read_toml(path.read_text())
                    self.assertEqual(current["mcp_servers"]["other"]["command"], "another")
                else:
                    current = json.loads(path.read_bytes())
                    section = "servers" if client == "vscode" else "mcpServers"
                    self.assertEqual(current["inputs"], [{"id": "preserve-me"}])
                    self.assertEqual(current[section]["other"]["env"]["TOKEN"], "unrelated-private-value")
                before = path.read_bytes()
                repeated = self.upgrade(client)
                self.assertEqual(repeated["status"], "unchanged")
                self.assertNotIn("backup_path", repeated)
                self.assertEqual(path.read_bytes(), before)
                self.probe.reset_mock()

    def test_auto_legacy_and_receipt_owned_launcher_changes(self):
        path, _, _ = self.legacy("claude", "auto")
        self.assertEqual(self.upgrade("claude")["status"], "upgraded")
        # A later environment/launcher migration is allowed only by an intact receipt.
        result = install.configure(
            "claude", self.project, sys.executable,
            ["-m", "agentic_mesh.interfaces", "mcp"], mode="full", upgrade=True,
        )
        self.assertEqual(result["ownership"], "receipt")
        entry = json.loads(path.read_bytes())["mcpServers"][install.NAME]
        self.assertEqual(entry["command"], sys.executable)
        self.assertNotIn("--core", entry["args"])
        self.assertEqual(install.configure(
            "claude", self.project, sys.executable,
            ["-m", "agentic_mesh.interfaces", "mcp"], mode="full", remove=True,
        )["status"], "removed")
        self.assertFalse(install._receipt_path(path, "claude").exists())

    def test_custom_legacy_options_and_changed_receipts_are_refused(self):
        for change in ("environment", "workspace", "launcher", "extra_arg", "other_version"):
            with self.subTest(change=change):
                entry = install.cad_entry(self.project, self.command, ["mesh-repair-mcp@0.6.0"])
                if change == "environment":
                    entry["env"] = {"AGENTIC_MESH_BLENDER": "/custom/blender"}
                elif change == "workspace":
                    entry["args"][-1] = str(self.root / "custom-workspace")
                elif change == "launcher":
                    entry["command"] = "/some/other/uvx"
                elif change == "extra_arg":
                    entry["args"].append("--allow-code-execution")
                else:
                    entry["args"][0] = "mesh-repair-mcp@9.9.9"
                path, _, original = self.legacy("claude", entry=entry)
                with self.assertRaisesRegex(ValueError, "not an unchanged installation"):
                    self.upgrade("claude")
                self.assertEqual(path.read_bytes(), original.encode("utf-8"))
        self.probe.assert_not_called()

        path, _, _ = self.legacy("claude")
        self.upgrade("claude")
        contents = json.loads(path.read_bytes())
        contents["mcpServers"][install.NAME]["args"].append("--timeout=123")
        changed = json.dumps(contents)
        path.write_text(changed)
        with self.assertRaisesRegex(ValueError, "receipt changed"):
            self.upgrade("claude")
        self.assertEqual(path.read_text(), changed)

    def test_commented_or_reformatted_owned_toml_block_is_not_overwritten(self):
        path, _, original = self.legacy("codex")
        # The parsed entry is unchanged; the inline note belongs to the user.
        lines = original.splitlines(keepends=True)
        for index, line in enumerate(lines):
            if line.startswith("args ="):
                lines[index] = line.rstrip("\n") + " # preserve this intent\n"
        changed = "".join(lines)
        path.write_bytes(changed.encode("utf-8"))
        with self.assertRaisesRegex(ValueError, "Codex block changed"):
            self.upgrade("codex")
        self.assertEqual(path.read_bytes(), changed.encode("utf-8"))
        self.probe.assert_not_called()

    def test_probe_failure_and_concurrent_config_changes_leave_old_settings(self):
        path, _, original = self.legacy("cursor")
        self.probe.side_effect = ValueError("new server unavailable")
        with self.assertRaisesRegex(ValueError, "new server unavailable"):
            self.upgrade("cursor")
        self.assertEqual(path.read_bytes(), original.encode("utf-8"))
        self.assertFalse(install._receipt_path(path, "cursor").exists())
        self.assertFalse(list(path.parent.glob("*.mesh-repair-backup-*")))
        self.assertFalse(install._lock_path(path, "cursor").exists())

        self.probe.side_effect = lambda *a, **kw: path.write_text('{"new": "user edit"}')
        with self.assertRaisesRegex(ValueError, "changed during setup"):
            self.upgrade("cursor")
        self.assertEqual(path.read_text(), '{"new": "user edit"}')
        self.assertFalse(install._lock_path(path, "cursor").exists())

    def test_concurrent_setup_process_is_refused_before_reading_or_probing(self):
        path, _, original = self.legacy("claude")
        entered, release = Event(), Event()

        def wait_for_competitor(*args, **kwargs):
            entered.set()
            if not release.wait(15):
                raise AssertionError("Competing setup did not finish")
            return {"tools": ["mesh_check"]}

        self.probe.side_effect = wait_for_competitor
        # The first real configure call holds the lock while its probe waits.
        # A separate Python process must reject that same project/client lock.
        # Exercise a legacy Windows stdout encoding even under isolated Python,
        # which ignores PYTHONIOENCODING inherited from the test runner.
        code = """
import json
import sys
from agentic_mesh.install import configure
sys.stdout.reconfigure(encoding="cp1252")
try:
    configure("claude", sys.argv[1], sys.executable,
              ["-m", "agentic_mesh.interfaces", "mcp"],
              mode="core", upgrade=True)
except ValueError as error:
    print(json.dumps(str(error), ensure_ascii=True))
    raise SystemExit(23)
"""
        with ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(self.upgrade, "claude")
            try:
                self.assertTrue(entered.wait(5), "First setup did not reach its probe")
                lock = install._lock_path(path, "claude")
                self.assertEqual(lock.read_text().strip(), str(os.getpid()))
                if os.name != "nt":
                    self.assertEqual(lock.stat().st_mode & 0o777, 0o600)
                second = subprocess.run(
                    [sys.executable, "-I", "-c", code, str(self.project)],
                    capture_output=True, text=True, encoding="utf-8", timeout=10,
                )
                self.assertEqual(second.returncode, 23, second.stderr)
                diagnostic = json.loads(second.stdout)
                self.assertIn(f"Setup is locked for claude at {lock}.", diagnostic)
                self.assertEqual(path.read_bytes(), original.encode("utf-8"))
                self.assertTrue(lock.exists())
            finally:
                release.set()
            result = first.result(timeout=5)
        self.assertEqual(result["status"], "upgraded")
        self.assertFalse(install._lock_path(path, "claude").exists())
        self.assertEqual(Path(result["backup_path"]).read_bytes(), original.encode("utf-8"))
        self.probe.side_effect = None
        self.assertEqual(self.upgrade("claude")["status"], "unchanged")

    def test_existing_lock_and_invalid_settings_are_preserved(self):
        path, _, original = self.legacy("claude")
        lock = install._lock_path(path, "claude")
        lock.write_text("stopped setup; remove only after checking\n")
        with self.assertRaisesRegex(ValueError, "Setup is locked"):
            self.upgrade("claude")
        self.assertEqual(path.read_bytes(), original.encode("utf-8"))
        self.assertEqual(self.upgrade("claude", dry_run=True)["status"], "preview")
        self.assertEqual(lock.read_text(), "stopped setup; remove only after checking\n")
        self.probe.assert_not_called()
        lock.unlink()
        path.write_text("{invalid json")
        with self.assertRaisesRegex(ValueError, "Expected strict JSON"):
            self.upgrade("claude")
        self.assertEqual(path.read_text(), "{invalid json")
        self.assertFalse(lock.exists())
        self.probe.assert_not_called()

    def test_dry_run_creates_no_lock_or_client_directory(self):
        with patch.object(install, "_setup_lock", side_effect=AssertionError("Unexpected lock")):
            self.assertEqual(self.upgrade("codex", dry_run=True)["status"], "preview")
        self.assertEqual(list(self.project.iterdir()), [])
        self.probe.assert_not_called()

    def test_receipt_failure_rolls_back_upgrade(self):
        path, _, original = self.legacy("claude")
        write = install._write
        def fail_receipt(target, before, after):
            self.assertTrue(install._lock_path(path, "claude").exists())
            if target == install._receipt_path(path, "claude"):
                raise OSError("receipt disk failure")
            return write(target, before, after)
        with patch.object(install, "_write", side_effect=fail_receipt):
            with self.assertRaisesRegex(OSError, "receipt disk failure"):
                self.upgrade("claude")
        self.assertEqual(path.read_bytes(), original.encode("utf-8"))
        self.assertFalse(install._receipt_path(path, "claude").exists())
        self.assertFalse(list(path.parent.glob("*.mesh-repair-backup-*")))
        self.assertFalse(install._lock_path(path, "claude").exists())

    def test_concurrent_receipt_change_is_not_overwritten(self):
        path, _, original = self.legacy("claude")
        receipt = install._receipt_path(path, "claude")
        self.probe.side_effect = lambda *a, **kw: receipt.write_text("user changed receipt")
        with self.assertRaisesRegex(ValueError, "receipt changed during setup"):
            self.upgrade("claude")
        self.assertEqual(path.read_bytes(), original.encode("utf-8"))
        self.assertEqual(receipt.read_text(), "user changed receipt")

    @unittest.skipIf(os.name == "nt", "creating links may require administrator")
    def test_symlinked_receipt_and_config_are_refused(self):
        path, _, original = self.legacy("claude")
        target = self.root / "other"
        target.write_text("outside")
        receipt = install._receipt_path(path, "claude")
        receipt.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.upgrade("claude")
        self.assertEqual(path.read_bytes(), original.encode("utf-8"))
        self.assertEqual(target.read_text(), "outside")
        self.assertFalse(install._lock_path(path, "claude").exists())
        receipt.unlink()
        lock = install._lock_path(path, "claude")
        lock.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "Setup is locked"):
            self.upgrade("claude")
        self.assertTrue(lock.is_symlink())
        self.assertEqual(path.read_bytes(), original.encode("utf-8"))
        self.assertEqual(target.read_text(), "outside")
        self.probe.assert_not_called()

    def test_cli_upgrade_requires_client_and_preview_never_probes(self):
        path = self.project / ".mcp.json"
        legacy = install.cad_entry(
            self.project, sys.executable, ["-m", "agentic_mesh.interfaces", "mcp"], mode="auto"
        )
        self.legacy("claude", entry=legacy)
        before = path.read_bytes()
        out = StringIO()
        with redirect_stdout(out):
            result = main([
                "setup", "claude", "--launcher", "python", "--mode", "core",
                "--upgrade", "--dry-run", "--project-dir", str(self.project),
            ])
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(out.getvalue())["planned"], "upgraded")
        self.assertEqual(path.read_bytes(), before)
        self.probe.assert_not_called()
        err = StringIO()
        with redirect_stderr(err):
            self.assertEqual(main([
                "setup", "--launcher", "python", "--upgrade", "--project-dir", str(self.project),
            ]), 1)
        self.assertIn("Choose a client", err.getvalue())


class UpgradeProbeTests(unittest.TestCase):
    def test_receiptless_python_auto_to_core_uses_a_real_server(self):
        with TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            project = root / "part"
            project.mkdir()
            with patch.object(Path, "home", return_value=root):
                old = install.cad_entry(
                    project, sys.executable,
                    ["-m", "agentic_mesh.interfaces", "mcp"], mode="auto",
                )
                original = json.dumps({"mcpServers": {install.NAME: old}})
                path = project / ".mcp.json"
                path.write_text(original)
                result = install.configure(
                    "claude", project, sys.executable,
                    ["-m", "agentic_mesh.interfaces", "mcp"],
                    mode="core", upgrade=True,
                )
                self.assertEqual(result["status"], "upgraded")
                self.assertEqual(result["probe"]["tools"], [
                    "mesh_auto_repair", "mesh_check", "mesh_compare", "mesh_deliver", "mesh_fix",
                ])
                self.assertTrue(result["probe"]["export_verified"])
                self.assertEqual(Path(result["backup_path"]).read_text(), original)
                self.assertIn("--core", json.loads(path.read_bytes())["mcpServers"][install.NAME]["args"])


if __name__ == "__main__":
    unittest.main()
