@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%SystemRoot%\System32" || exit /b 1
set "PSModulePath=%SystemRoot%\System32\WindowsPowerShell\v1.0\Modules"
set "PYTHONHOME="
set "PYTHONPATH="
set "UV_CONFIG_FILE="
set "UV_ENV_FILE="
set "UV_NO_CONFIG=1"
set "UV_NO_ENV_FILE=1"
echo Mesh Repair MCP for Claude Code
echo Source revision 1b81f61777dd3f89bf52923e87e7193276f0b5ff
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -NonInteractive -STA -Command "$ErrorActionPreference = 'Stop'; $env:Path = $env:USERPROFILE + '\.local\bin;' + $env:Path; $uvx = Get-Command uvx.exe -CommandType Application -ErrorAction SilentlyContinue; if (-not $uvx) { Write-Host 'uvx is missing. Install uv and try again. https://docs.astral.sh/uv/getting-started/installation/'; exit 1 }; Add-Type -AssemblyName System.Windows.Forms; $dialog = New-Object System.Windows.Forms.FolderBrowserDialog; try { $dialog.Description = 'Choose the Claude Code project to set up. This will download Mesh Repair MCP and update .mcp.json in this folder.'; $dialog.ShowNewFolderButton = $false; if ($dialog.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK) { Write-Host 'Setup cancelled.'; exit 0 }; $project = $dialog.SelectedPath } finally { $dialog.Dispose() }; if (-not [System.IO.Directory]::Exists($project)) { throw 'Choose an existing folder.' }; Write-Host 'Checking the server before writing project settings...'; & $uvx.Source --from 'https://github.com/alphadl/mesh-repair-mcp/archive/1b81f61777dd3f89bf52923e87e7193276f0b5ff.zip' mesh-repair setup claude --mode auto --project-dir $project --source-revision '1b81f61777dd3f89bf52923e87e7193276f0b5ff'; exit $LASTEXITCODE"
set "result=%errorlevel%"
pause
exit /b %result%
