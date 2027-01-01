#!/bin/sh
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if ! command -v python3 >/dev/null 2>&1; then
    printf '%s\n' 'Python 3.10 or later is required. Install Python, then open this launcher again.'
    exit 1
fi
exec python3 "$ROOT/claude_migrate.py" --ui "$@"
