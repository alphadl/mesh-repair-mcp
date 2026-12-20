#!/bin/sh
# Mesh Repair MCP for Claude Code. Only the selected project gets client settings.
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

printf '%s\n' 'Mesh Repair MCP for Claude Code' 'Source revision 1b81f61777dd3f89bf52923e87e7193276f0b5ff'
if ! command -v uvx >/dev/null 2>&1; then
    printf '%s\n' 'uvx is missing. Install uv and try again. https://docs.astral.sh/uv/getting-started/installation/' >&2
    finish 1
fi

if ! project=$(/usr/bin/osascript <<'APPLESCRIPT'
try
    return POSIX path of (choose folder with prompt "Choose the Claude Code project to set up. This will download Mesh Repair MCP and update .mcp.json in this folder.")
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
uvx --from 'https://github.com/alphadl/mesh-repair-mcp/archive/1b81f61777dd3f89bf52923e87e7193276f0b5ff.zip' mesh-repair setup claude --mode auto --project-dir "$project" --source-revision '1b81f61777dd3f89bf52923e87e7193276f0b5ff'
finish "$?"
