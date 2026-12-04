#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
ENV_DD="$ROOT/envs/diffdock"
REPO="$ROOT/src/DiffDock"
UV="${UV:-$(command -v uv)}"
mkdir -p "$ROOT/envs" "$ROOT/src"

echo "=== 1. Ensure gcorso/DiffDock (DiffDock-L default) is cloned ==="
if [ ! -d "$REPO" ]; then
  git clone --depth 1 https://github.com/gcorso/DiffDock.git "$REPO"
fi

echo "=== 2. Create DiffDock-L Python 3.9 env via uv with PyTorch CUDA 12.1 + PyG ==="
if [ ! -x "$ENV_DD/bin/python" ]; then
  "$UV" venv --clear --python 3.9 "$ENV_DD"
  "$UV" pip install --python "$ENV_DD/bin/python" \
    torch==2.1.2 torchvision==0.16.2 --index-url https://download.pytorch.org/whl/cu121
  "$UV" pip install --python "$ENV_DD/bin/python" \
    pyg_lib torch_scatter torch_sparse torch_cluster torch_spline_conv \
    --find-links https://data.pyg.org/whl/torch-2.1.0+cu121.html
  "$UV" pip install --python "$ENV_DD/bin/python" \
    torch_geometric==2.4.0 PyYAML scipy "networkx[default]" biopython rdkit \
    e3nn==0.5.1 spyrmsd pandas biopandas fair-esm "numpy<2" tqdm requests prody
fi

echo "=== 3. Verify DiffDock-L imports & CUDA ==="
"$ENV_DD/bin/python" -c "import torch, torch_geometric, e3nn, rdkit, esm, prody; print('DiffDock-L env OK | torch:', torch.__version__, 'cuda:', torch.cuda.is_available())"
echo "DIFFDOCK-L READY (weights download automatically on first inference into $REPO/workdir)!"
