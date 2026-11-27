#!/bin/bash
set -euo pipefail
if (( EUID != 0 )); then
    echo "Run this installer with sudo: sudo bash \"${BASH_SOURCE[0]}\"" >&2
    exit 1
fi
project_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
launcher="$project_dir/cryptoW"
target=/usr/local/bin/cryptoW
if [[ ! -x "$launcher" ]]; then
    echo "Missing executable launcher: $launcher" >&2
    exit 1
fi
if [[ -e "$target" || -L "$target" ]]; then
    if [[ "$(readlink -f -- "$target")" != "$launcher" ]]; then
        echo "A different $target already exists; nothing was overwritten." >&2
        exit 1
    fi
else
    install -d -m 0755 /usr/local/bin
    ln -s -- "$launcher" "$target"
fi
echo 'Installed cryptoW. Run cryptoW or sudo cryptoW from your desktop terminal.'
echo 'Keep this project folder in place; the command links to it.'
