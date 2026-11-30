#!/usr/bin/env bash
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
exec "$HERE/.venv/bin/python" "$HERE/studio.py" --engine "$HERE/../r1_engine" --models "$HERE/models" --workspace "$HERE/../studio_runs" --no-browser "$@"
