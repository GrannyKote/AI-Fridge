#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD:$PWD/.venv/lib/python3.12/site-packages"
# Resolve the cached overlay, then exec Python directly so TERM reaches the server.
overlay=$(uv run --offline --no-project --no-env-file --no-config --python .venv/bin/python \
  --with pgserver --with httpx --with pyjwt --with alembic python -B -c \
  'from pathlib import Path; import pgserver; print(Path(pgserver.__file__).resolve().parents[1])')
export PYTHONPATH="$PYTHONPATH:$overlay"
exec .venv/bin/python -B tools/pilot_server.py "$@"
