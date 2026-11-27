#!/bin/sh
set -eu
rotator_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$rotator_dir"
exec python3 -m rotator gui --config config.json "$@"
