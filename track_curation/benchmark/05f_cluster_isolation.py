#!/usr/bin/env python
"""각 sphere 묶음이 다른 묶음에서 얼마나 떨어져 있는지 잽니다.

묻는 것: 묶음을 무작위로 test 에 뿌리는 것과, 동떨어진 묶음을 골라 test 로
보내는 것이 실제로 얼마나 다른가.

고립도의 정의는 "가장 가까운 다른 묶음의 리더까지의 Tanimoto" 입니다.
낮을수록 동떨어진 묶음입니다.

리더는 is_leader 열로 찾지 않습니다. 그 열은 similarity_to_leader >= 1.0 으로
만들어져서 (03_standardize_ligands.py:477) 리더와 지문이 같은 입체이성질체도
1 이 됩니다. 묶음 61,063 개에 대해 1 인 행이 65,925 개입니다. 대신 묶음마다
similarity_to_leader == 1.0 인 첫 행을 대표로 씁니다. 지문이 같으므로 어느
쪽을 집어도 Tanimoto 결과는 같습니다.

내는 것
    cluster_isolation.tsv   묶음 한 줄. 구성원 수, 가장 가까운 다른 묶음과
                            그 Tanimoto
"""

import argparse
import csv
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_CLUSTERS = HERE / "data" / "all" / "ligand_clusters.tsv"
DEFAULT_OUT = HERE / "data" / "all" / "cluster_isolation.tsv"

FP_RADIUS = 2
FP_BITS = 2048


def read_leaders(path):
    """묶음마다 대표 하나. (묶음 번호, SMILES, 구성원 수) 를 돌려줍니다."""
    rep = {}
    size = {}
    with open(path, newline="") as fh:
        r = csv.DictReader(fh, delimiter="\t")
        for row in r:
            cl = row["sphere_cluster"]
            if not cl:
                continue
            size[cl] = size.get(cl, 0) + 1
            if cl in rep:
                continue
            if row["similarity_to_leader"] == "1.0000":
                rep[cl] = row["curated_smiles"]
    missing = [cl for cl in size if cl not in rep]
    return rep, size, missing


def build_fps(smiles_list):
    from rdkit import Chem, RDLogger
    from rdkit.Chem import rdFingerprintGenerator

    RDLogger.DisableLog("rdApp.*")
    gen = rdFingerprintGenerator.GetMorganGenerator(radius=FP_RADIUS, fpSize=FP_BITS)
    out = []
    for smi in smiles_list:
        mol = Chem.MolFromSmiles(smi)
        out.append(gen.GetFingerprint(mol) if mol is not None else None)
    return out


def nearest_other(args):
    """이 조각의 각 지문에 대해, 자신을 뺀 모든 지문 중 가장 높은 Tanimoto."""
    from rdkit import DataStructs

    lo, hi, fps = args
    best_sim = []
    best_idx = []
    for i in range(lo, hi):
        q = fps[i]
        if q is None:
            best_sim.append(float("nan"))
            best_idx.append(-1)
            continue
        sims = DataStructs.BulkTanimotoSimilarity(q, fps)
        sims[i] = -1.0
        top = max(range(len(sims)), key=sims.__getitem__)
        best_sim.append(sims[top])
        best_idx.append(top)
    return lo, best_sim, best_idx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clusters", type=Path, default=DEFAULT_CLUSTERS)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--procs", type=int, default=16)
    ap.add_argument("--limit", type=int, default=0, help="시험용. 묶음 수를 자릅니다")
    args = ap.parse_args()

    t0 = time.time()
    rep, size, missing = read_leaders(args.clusters)
    print(f"묶음 {len(size):,} 개, 대표 {len(rep):,} 개, 대표 못 찾음 {len(missing):,} 개",
          flush=True)
    if missing[:5]:
        print(f"  대표 없는 묶음 예: {missing[:5]}", flush=True)

    keys = sorted(rep)
    if args.limit:
        keys = keys[: args.limit]
    smis = [rep[k] for k in keys]
    print(f"지문 {len(keys):,} 개 만듭니다", flush=True)

    fps = build_fps(smis)
    n_bad = sum(1 for f in fps if f is None)
    print(f"  읽히지 않은 SMILES {n_bad:,} 개  ({time.time() - t0:.0f} 초)", flush=True)

    n = len(fps)
    step = max(1, n // (args.procs * 8))
    chunks = [(lo, min(lo + step, n), fps) for lo in range(0, n, step)]
    print(f"조각 {len(chunks)} 개, 프로세스 {args.procs} 개", flush=True)

    sim = [float("nan")] * n
    idx = [-1] * n
    if args.procs > 1:
        import multiprocessing as mp

        with mp.Pool(args.procs) as pool:
            done = 0
            for lo, bs, bi in pool.imap_unordered(nearest_other, chunks):
                sim[lo : lo + len(bs)] = bs
                idx[lo : lo + len(bi)] = bi
                done += 1
                if done % 20 == 0:
                    print(f"  조각 {done}/{len(chunks)}  ({time.time() - t0:.0f} 초)",
                          flush=True)
    else:
        for c in chunks:
            lo, bs, bi = nearest_other(c)
            sim[lo : lo + len(bs)] = bs
            idx[lo : lo + len(bi)] = bi

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["sphere_cluster", "n_members", "nn_sim", "nn_cluster"])
        for i, k in enumerate(keys):
            j = idx[i]
            w.writerow([k, size[k],
                        "" if sim[i] != sim[i] else f"{sim[i]:.4f}",
                        keys[j] if j >= 0 else ""])
    print(f"적음: {args.out}  ({time.time() - t0:.0f} 초)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
