"""Build project launchers pinned to a release or an explicit development commit."""

import argparse
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZipInfo


def release_version():
    server = Path(__file__).resolve().parents[1] / "server.json"
    version = json.loads(server.read_text(encoding="utf-8"))["version"]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected a numeric release version in server.json.")
    return version


MAC = r"""#!/bin/sh
# Mesh Repair MCP for @LABEL@. Only the selected project gets client settings.
set -uf
unset CDPATH ENV BASH_ENV PYTHONHOME PYTHONPATH UV_CONFIG_FILE UV_ENV_FILE
export UV_NO_CONFIG=1 UV_NO_ENV_FILE=1
cd / || exit 1
PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
export PATH

finish() {
    if [ -t 0 ]; then
        printf '\nPress Return to close. '
        read -r _ || true
    fi
    exit "$1"
}

printf '%s\n' 'Mesh Repair MCP for @LABEL@' '@PIN@'
if ! command -v uvx >/dev/null 2>&1; then
    printf '%s\n' '@MISSING@' >&2
    finish 1
fi

if ! project=$(/usr/bin/osascript <<'APPLESCRIPT'
try
    return POSIX path of (choose folder with prompt "@PROMPT@")
on error number -128
    return ""
end try
APPLESCRIPT
); then
    printf '%s\n' 'The folder picker could not open. No setup was run.' >&2
    finish 1
fi
if [ -z "$project" ]; then
    printf '%s\n' 'Setup cancelled.'
    finish 0
fi
case "$project" in
    /*) [ -d "$project" ] || finish 1 ;;
    *) finish 1 ;;
esac
printf '%s\n' 'Checking the server before writing project settings...'
uvx --from '@SOURCE@' mesh-repair setup @CLIENT@ --mode auto @FLAGS@ --project-dir "$project"
finish "$?"
"""


# Keep the selected directory inside PowerShell. In particular it never becomes
# part of a cmd.exe command line or a PowerShell expression to be evaluated.
POWERSHELL = r"""
$ErrorActionPreference = 'Stop';
$env:Path = $env:USERPROFILE + '\.local\bin;' + $env:Path;
$uvx = Get-Command uvx.exe -CommandType Application -ErrorAction SilentlyContinue;
if (-not $uvx) { Write-Host '@MISSING@'; exit 1 };
Add-Type -AssemblyName System.Windows.Forms;
$dialog = New-Object System.Windows.Forms.FolderBrowserDialog;
try {
    $dialog.Description = '@PROMPT@';
    $dialog.ShowNewFolderButton = $false;
    if ($dialog.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK) {
        Write-Host 'Setup cancelled.'; exit 0
    };
    $project = $dialog.SelectedPath
} finally { $dialog.Dispose() };
if (-not [System.IO.Directory]::Exists($project)) { throw 'Choose an existing folder.' };
Write-Host 'Checking the server before writing project settings...';
& $uvx.Source --from '@SOURCE@' mesh-repair setup @CLIENT@ --mode auto @FLAGS@ --project-dir $project;
exit $LASTEXITCODE
"""


WINDOWS = r"""@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%SystemRoot%\System32" || exit /b 1
set "PSModulePath=%SystemRoot%\System32\WindowsPowerShell\v1.0\Modules"
set "PYTHONHOME="
set "PYTHONPATH="
set "UV_CONFIG_FILE="
set "UV_ENV_FILE="
set "UV_NO_CONFIG=1"
set "UV_NO_ENV_FILE=1"
echo Mesh Repair MCP for @LABEL@
echo @PIN@
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -STA -Command "@POWERSHELL@"
set "result=%errorlevel%"
pause
exit /b %result%
"""


def build(out: Path, revision: str | None = None) -> None:
    if revision is None:
        version = release_version()
        source = f"mesh-repair-mcp=={version}"
        pin = f"PyPI release v{version}"
        flags = "--launcher uvx"
    else:
        if not re.fullmatch(r"[0-9a-fA-F]{40}", revision):
            raise ValueError("Provide a full 40-character hexadecimal Git revision.")
        revision = revision.lower()
        source = f"https://github.com/alphadl/mesh-repair-mcp/archive/{revision}.zip"
        pin = f"Source revision {revision}"
        flags = f"--source-revision '{revision}'"
    out.mkdir(parents=True, exist_ok=False)
    for client, label, config in (
        ("codex", "Codex", ".codex/config.toml"),
        ("claude", "Claude Code", ".mcp.json"),
    ):
        values = {
            "POWERSHELL": " ".join(POWERSHELL.split()),
            "LABEL": label,
            "CLIENT": client,
            "PIN": pin,
            "FLAGS": flags,
            "SOURCE": source,
            "PROMPT": f"Choose the {label} project to set up. This will download Mesh Repair MCP and update {config} in this folder.",
            "MISSING": "uvx is missing. Install uv and try again. https://docs.astral.sh/uv/getting-started/installation/",
        }

        def render(template):
            for name, value in values.items():
                template = template.replace(f"@{name}@", value)
            return template.encode("ascii")

        stem = f"install-{client}"
        windows = render(WINDOWS).replace(b"\n", b"\r\n")
        (out / f"{stem}.cmd").write_bytes(windows)
        mac = render(MAC)
        script = out / f"{stem}.command"
        script.write_bytes(mac)
        script.chmod(0o755)
        # A direct browser download can lose the executable bit. Preserve it in
        # the archive even when this script runs on a Windows release builder.
        with ZipFile(out / f"{stem}-macos.zip", "w") as archive:
            entry = ZipInfo(script.name)
            entry.create_system = 3
            entry.external_attr = 0o100755 << 16
            archive.writestr(entry, mac)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--revision", help="Use a full Git commit SHA for development")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        build(args.out, args.revision)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
