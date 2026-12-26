#!/usr/bin/env bash
set -euo pipefail
exec python -u "$(dirname "$0")/main.py" "$@"
