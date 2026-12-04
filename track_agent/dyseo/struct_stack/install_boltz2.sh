#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
ENV_BOLTZ="$ROOT/envs/boltz2"
CACHE="$ROOT/cache/boltz"
UV="${UV:-$(command -v uv)}"
mkdir -p "$ROOT/envs" "$ROOT/bin" "$CACHE"

echo "=== Install Boltz-2 (boltz[cuda]) into isolated uv venv ==="
if [ ! -x "$ENV_BOLTZ/bin/boltz" ]; then
  "$UV" venv --python 3.11 "$ENV_BOLTZ"
  "$UV" pip install --python "$ENV_BOLTZ/bin/python" "boltz[cuda]" -U
fi

ln -sf "$ENV_BOLTZ/bin/boltz" "$ROOT/bin/boltz"
echo "=== Verify Boltz-2 CLI & CUDA ==="
"$ENV_BOLTZ/bin/python" -c "import torch, boltz; print('torch:', torch.__version__, 'cuda:', torch.cuda.is_available(), 'gpu:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else None)"
BOLTZ_CACHE="$CACHE" "$ROOT/bin/boltz" --help | head -n 15
echo "BOLTZ-2 READY!"
