#!/bin/sh
set -eu
cd -- "$(dirname -- "$0")"
exec python -I -B -S unified.py install "$@"
