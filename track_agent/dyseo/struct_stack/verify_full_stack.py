"""Verify installed tools in the 6-stage structural biology stack."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(os.environ.get("STRUCT_STACK_ROOT", Path(__file__).resolve().parent))
BIN = ROOT / "bin"
PROTENIX_PY = os.environ.get("PROTENIX_PY", str(ROOT / "envs/protenix/bin/python"))
PROTENIX_ROOT = os.environ.get("PROTENIX_ROOT_DIR", str(ROOT / "cache/protenix"))
PROBIS_LD = os.environ.get("PROBIS_LD_LIBRARY_PATH", "")

CHECKS = [
    ("Stage 1: RDKit + gemmi", [str(ROOT / "envs/cpu-tools/bin/python"), "-c", "import rdkit, gemmi, scipy, pandas; print('RDKit', rdkit.__version__, 'gemmi', gemmi.__version__)"], None),
    ("Stage 2: P2Rank", [str(BIN / "prank"), "-v"], None),
    ("Stage 2: Fpocket", [str(BIN / "fpocket"), "-h"], None),
    ("Stage 2: DiffDock-L (CUDA)", [str(ROOT / "envs/diffdock/bin/python"), "-c", "import torch, torch_geometric, e3nn, rdkit, esm; print('torch', torch.__version__, 'cuda', torch.cuda.is_available())"], None),
    ("Stage 2: Boltz-2 (CUDA)", [str(ROOT / "envs/boltz2/bin/python"), "-c", "import boltz, torch; print('boltz2 cuda', torch.cuda.is_available())"], None),
    ("Stage 2: Protenix v2 (CUDA)", [PROTENIX_PY, "-c", "import torch, protenix; print('protenix', protenix.__version__, 'cuda', torch.cuda.is_available())"], {"LAYERNORM_TYPE": "torch", "PROTENIX_ROOT_DIR": PROTENIX_ROOT}),
    ("Stage 3: US-align", [str(BIN / "USalign"), "-h"], None),
    ("Stage 4: Foldseek", [str(BIN / "foldseek"), "version"], None),
    ("Stage 4: ProBiS", [str(BIN / "probis"), "-h"], {"LD_LIBRARY_PATH": PROBIS_LD} if PROBIS_LD else None),
    ("Stage 5: GNINA", [str(BIN / "gnina"), "--version"], None),
    ("Stage 6: PoseBusters", [str(BIN / "bust"), "--version"], None),
]

for name, cmd, extra_env in CHECKS:
    if not Path(cmd[0]).exists() and not shutil.which(cmd[0]):
        print(f"[SKIP] {name:30s} -> binary not installed: {cmd[0]}")
        continue
    env = os.environ.copy()
    if extra_env:
        env.update(extra_env)
    p = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=30)
    first_lines = " | ".join(l.strip() for l in p.stdout.splitlines() if l.strip())[:110]
    ok = (
        (p.returncode == 0)
        or ("fpocket" in name.lower() and "fpocket" in p.stdout.lower())
        or ("probis" in name.lower() and "probis" in p.stdout.lower())
        or ("us-align" in name.lower() and "US-align" in p.stdout)
    )
    print(f"[{'PASS' if ok else f'FAIL(rc={p.returncode})':4s}] {name:30s} -> {first_lines}")
