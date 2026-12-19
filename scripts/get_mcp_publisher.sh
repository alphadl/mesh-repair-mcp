#!/usr/bin/env bash
# Pinned official Linux x86-64 binary for the Ubuntu CI runner.
set -euo pipefail
archive=mcp-publisher_linux_amd64.tar.gz
temp=$(mktemp -d)
trap 'rm -rf "$temp"' EXIT
curl -fsSL --retry 3 "https://github.com/modelcontextprotocol/registry/releases/download/v1.8.41/$archive" -o "$temp/$archive"
echo "19c312e8ca959461cdcd66dd64439a0cbfba0ba0ad546faf9ab2b69d66955821  $temp/$archive" | sha256sum -c -
tar -xzf "$temp/$archive" --keep-old-files mcp-publisher
