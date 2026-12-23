"""Only the requested project entry may change. Existing client settings are private."""

from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from agentic_mesh.interfaces import main

CLIENTS = {
    "codex": ".codex/config.toml",
    "claude": ".mcp.json",
    "cursor": ".cursor/mcp.json",
    "vscode": ".vscode/mcp.json",
}


class InstallTests(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()
        self.project = self.root / "门板 CAD"
        self.project.mkdir()
        home = patch.object(Path, "home", return_value=self.root)
        home.start()
        self.addCleanup(home.stop)
        probe = patch(
            "agentic_mesh.probe.probe", return_value={"measured_spacing": 40.5}
        )
        self.probe = probe.start()
        self.addCleanup(probe.stop)

    def run_cli(self, client, *opts, action="install", ok=True):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(
                [
                    action,
                    client,
                    "--launcher",
                    "python",
                    "--project-dir",
                    str(self.project),
                    *opts,
                ]
            )
        self.assertEqual(code, 0 if ok else 1, err.getvalue() or out.getvalue())
        return json.loads((out if ok else err).getvalue())

    def test_install_repeat_preview_and_uninstall(self):
        for client, filename in CLIENTS.items():
            with self.subTest(client):
                path = self.project / filename
                self.probe.reset_mock()
                preview = self.run_cli(client, "--dry-run")
                self.assertFalse(
                    path.parent.exists()
                    if path.parent != self.project
                    else path.exists()
                )
                self.probe.assert_not_called()
                args = preview["entry"]["args"]
                self.assertIn("--cad", args)
                self.assertIn("-I", args)
                self.assertNotIn("--allow-code-execution", args)
                self.assertEqual(
                    args[args.index("--project-dir") + 1], str(self.project)
                )
                self.assertEqual(self.run_cli(client)["status"], "installed")
                self.probe.assert_called_once_with(
                    preview["entry"]["command"], args, mode="cad"
                )
                before = path.read_bytes()
                self.assertEqual(self.run_cli(client)["status"], "unchanged")
                self.assertEqual(path.read_bytes(), before)
                if client != "codex":
                    section = "servers" if client == "vscode" else "mcpServers"
                    self.assertEqual(
                        json.loads(before)[section]["mesh-repair-mcp"], preview["entry"]
                    )
                self.run_cli(client, "--dry-run", action="uninstall")
                self.assertEqual(before, path.read_bytes())
                self.assertEqual(
                    self.run_cli(client, action="uninstall")["status"], "removed"
                )
                self.assertFalse(path.exists())
                self.assertEqual(
                    self.run_cli(client, action="uninstall")["status"], "absent"
                )

    def test_all_install_modes_are_project_scoped_and_reversible(self):
        for client, filename in CLIENTS.items():
            path = self.project / filename
            path.parent.mkdir(exist_ok=True)
            original = (
                b'# keep\n[mcp_servers.other]\ncommand = "elsewhere"\n'
                if client == "codex"
                else b'{"unrelated":{"enabled":true}}'
            )
            for mode in ("auto", "cad", "core", "full"):
                with self.subTest(client=client, mode=mode):
                    self.probe.reset_mock()
                    path.write_bytes(original)
                    flags = ("--mode", mode)
                    preview = self.run_cli(client, *flags, "--dry-run")
                    self.probe.assert_not_called()
                    self.assertEqual(path.read_bytes(), original)
                    entry = preview["entry"]
                    args = entry["args"]
                    self.assertNotIn("--allow-code-execution", args)
                    self.assertEqual("--auto" in args, mode == "auto")
                    self.assertEqual("--cad" in args, mode == "cad")
                    self.assertEqual("--core" in args, mode == "core")
                    self.assertEqual("--project-dir" in args, mode != "full")
                    if mode != "full":
                        self.assertEqual(
                            args[args.index("--project-dir") + 1], str(self.project)
                        )
                    self.assertEqual("--workspace", args[-2])
                    self.assertEqual(
                        Path(args[-1]).parent, self.root / ".mesh-repair-workspace"
                    )
                    self.assertEqual(self.run_cli(client, *flags)["mode"], mode)
                    self.probe.assert_called_once_with(
                        entry["command"], args, mode=mode
                    )
                    installed = path.read_bytes()
                    self.assertEqual(
                        self.run_cli(client, *flags)["status"], "unchanged"
                    )
                    wrong = "cad" if mode != "cad" else "auto"
                    for action in ("install", "uninstall"):
                        self.run_cli(client, "--mode", wrong, action=action, ok=False)
                    self.assertEqual(path.read_bytes(), installed)
                    self.assertEqual(
                        self.run_cli(client, *flags, action="uninstall")["status"],
                        "removed",
                    )
                    if client == "codex":
                        self.assertEqual(path.read_bytes(), original)
                    else:
                        self.assertEqual(
                            json.loads(path.read_bytes())["unrelated"],
                            {"enabled": True},
                        )

    def test_setup_defaults_to_auto_and_does_not_overwrite_cad(self):
        entry = self.run_cli("codex", "--dry-run", action="setup")["entry"]
        self.assertIn("--auto", entry["args"])
        self.assertNotIn("--cad", entry["args"])
        self.probe.assert_not_called()
        self.assertEqual(self.run_cli("codex", action="setup")["status"], "installed")
        self.run_cli("codex", ok=False)
        self.assertEqual(
            self.run_cli("codex", "--mode", "auto", action="uninstall")["status"],
            "removed",
        )

    def test_setup_without_client_opens_picker_or_explains_cli_fallback(self):
        argv = ["setup", "--launcher", "python", "--project-dir", str(self.project)]
        with patch("agentic_mesh.setup_gui.run", return_value=0) as picker:
            self.assertEqual(main(argv), 0)
            self.assertEqual(picker.call_args.kwargs["project"], self.project)
            self.assertEqual(picker.call_args.kwargs["mode"], "auto")
        headless = SimpleNamespace(
            Tk=Mock(side_effect=RuntimeError("no display")),
            TclError=RuntimeError,
            filedialog=None,
            ttk=None,
        )
        for tk in (None, headless):
            error = StringIO()
            with patch.dict(sys.modules, {"tkinter": tk}), redirect_stderr(error):
                self.assertEqual(main(argv), 1)
            self.assertIn(
                "mesh-repair setup codex --mode auto",
                json.loads(error.getvalue())["error"],
            )
        headless.Tk.assert_called_once()
        self.assertEqual(list(self.project.iterdir()), [])
        self.probe.assert_not_called()

    def test_malformed_duplicate_or_conflicting_settings_fail_closed(self):
        path = self.project / ".mcp.json"
        for data in (
            "{ // comments",
            "[]",
            '{"mcpServers":null}',
            '{"mcpServers":{},"mcpServers":{}}',
            '{"mcpServers":{"mesh-repair-mcp":{"command":"not-ours"}}}',
        ):
            path.write_text(data)
            for action in ("install", "uninstall"):
                self.run_cli("claude", action=action, ok=False)
                self.assertEqual(path.read_text(), data)
        self.probe.assert_not_called()

    def test_keep_existing_json_data_and_do_not_print_secrets(self):
        path = self.project / ".vscode/mcp.json"
        path.parent.mkdir()
        data = {
            "inputs": [{"id": "model"}],
            "servers": {"other": {"env": {"TOKEN": "very-secret"}}},
        }
        path.write_text(json.dumps(data))
        self.assertNotIn("very-secret", str(self.run_cli("vscode")))
        self.assertEqual(json.loads(path.read_bytes())["inputs"], data["inputs"])
        self.run_cli("vscode", action="uninstall")
        self.assertEqual(json.loads(path.read_bytes()), data)

    def test_keep_existing_toml_including_comments(self):
        path = self.project / ".codex/config.toml"
        path.parent.mkdir()
        before = b'# keep me\r\n[mcp_servers.other]\r\ncommand = "another"'
        path.write_bytes(before)
        self.run_cli("codex")
        self.assertTrue(path.read_bytes().startswith(before))
        self.run_cli("codex", action="uninstall")
        self.assertEqual(path.read_bytes(), before)
        for data in (
            b"invalid =[",
            b'[mcp_servers."mesh-repair-mcp"]\ncommand = "other"',
            b"mcp_servers = {}",
        ):
            path.write_bytes(data)
            self.run_cli("codex", ok=False)
            self.assertEqual(path.read_bytes(), data)

    def test_manual_change_is_preserved_on_install_and_remove(self):
        for client, filename in CLIENTS.items():
            path = self.project / filename
            self.run_cli(client)
            data = path.read_bytes().replace(b"--cad", b"--other")
            path.write_bytes(data)
            self.run_cli(client, ok=False)
            self.run_cli(client, action="uninstall", ok=False)
            self.assertEqual(path.read_bytes(), data)

    def test_failed_probe_or_concurrent_edit_aborts_before_write(self):
        path = self.project / ".mcp.json"
        self.probe.side_effect = ValueError("server unavailable")
        self.run_cli("claude", ok=False)
        self.assertFalse(path.exists())
        self.probe.side_effect = lambda *a, **kw: path.write_bytes(b"{}")
        self.run_cli("claude", ok=False)
        self.assertEqual(path.read_bytes(), b"{}")

    @unittest.skipIf(
        os.name == "nt", "creating links may require administrator on Windows"
    )
    def test_no_writes_through_symlinks(self):
        target = self.root / "other"
        target.mkdir()
        (self.project / ".cursor").symlink_to(target, target_is_directory=True)
        (self.project / ".mcp.json").symlink_to(target / "a")
        for c in ("cursor", "claude"):
            for mode in ("auto", "cad", "core", "full"):
                self.run_cli(c, "--mode", mode, ok=False)
                self.run_cli(c, "--mode", mode, action="uninstall", ok=False)
        self.probe.assert_not_called()
        self.assertFalse(list(target.iterdir()))

    def test_project_workspace_is_stable_and_isolated(self):
        first = self.run_cli("cursor", "--dry-run")["entry"]
        self.assertEqual(first, self.run_cli("claude", "--dry-run")["entry"])
        self.project = self.root / "other"
        self.project.mkdir()
        self.assertNotEqual(
            first["args"][-1], self.run_cli("cursor", "--dry-run")["entry"]["args"][-1]
        )

    def test_never_replace_user_scope_settings(self):
        with patch.dict(os.environ, CODEX_HOME=str(self.project / ".codex")):
            self.run_cli("codex", ok=False)
        self.project = self.root
        for name in CLIENTS:
            self.run_cli(name, ok=False)
        self.probe.assert_not_called()
