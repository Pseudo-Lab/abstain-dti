#!/usr/bin/env python3
"""분할이 실제로 신규성을 만드는지 측정합니다. test 가 train 과 얼마나 닮았는지 잽니다.

    python 05c_leakage_check.py

입력
----
    data/all/splits/pairs.tsv        05_build_split_tables.py
    data/all/proteins_grouped.tsv    04_group_proteins.py
    data/all/proteins.fasta          04_group_proteins.py

출력
----
    out/leakage_check.csv            분할별 최대 유사도 분포 요약
    figures/split_novelty.png        리간드 최대 Tanimoto 와 단백질 최대 identity 의 누적 분포

**왜 필요한가.** 분할 이름이 `cold` 라고 해서 test 가 train 과 다르다는 보장이 없습니다.
정체 기준 `cold_drug` 은 InChIKey 만 다르면 되므로, 원자 하나 다른 유사체가 test 에 들어올 수
있습니다. Ru et al. (PLoS Comput Biol, 2026-11-10) 이 split 조합과 함께 **train-test 격차의
정량 지표**를 보고하라고 요구합니다. 이 스크립트가 그 지표를 만듭니다.

재는 것 두 가지입니다.

1. **리간드.** test 리간드마다 train 리간드 전체에 대한 최대 Tanimoto (ECFP4, Morgan r=2, 2048 bit).
   `cold_drug` 은 1.0 미만이기만 하면 되고, `cold_drug_cluster` 는 설계상 0.60 미만이어야 합니다.
2. **단백질.** test 서열마다 train 서열에 대한 최대 identity (MMseqs2 `easy-search`).
   `cold_target` 은 100 % 미만이기만 하면 되고, `cold_target_cluster` 는 30 % 쪽으로 내려가야 합니다.

표본을 씁니다. 전수는 2 x 10^10 쌍이라 필요 없습니다. `--sample` 로 조절합니다.
"""

from __future__ import annotations

import argparse
import csv
import multiprocessing as mp
import random as rnd
import statistics
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "all"
SPLITS = DATA / "splits"
MMSEQS = Path("/data/hps/assoc/private/rsc/user/ybae/miniforge3/envs/mmseqs2/bin/mmseqs")
SCRATCH = Path("/data/hps/assoc/private/rsc/user/ybae/tmp")
SEED = 20261203

csv.field_size_limit(10_000_000)

LIGAND_SPLITS = ["cold_drug", "cold_drug_cluster", "cold_scaffold", "random"]
PROTEIN_SPLITS = ["cold_target", "cold_target_cluster", "random"]


def _fp(args):
    from rdkit import Chem, RDLogger
    from rdkit.Chem import rdFingerprintGenerator

    RDLogger.DisableLog("rdApp.*")
    gen = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)
    out = []
    for smi in args:
        mol = Chem.MolFromSmiles(smi)
        out.append(gen.GetFingerprint(mol) if mol is not None else None)
    return out


def _max_sim(args):
    from rdkit import DataStructs

    queries, refs = args
    out = []
    for q in queries:
        if q is None:
            out.append(None)
            continue
        out.append(max(DataStructs.BulkTanimotoSimilarity(q, refs)))
    return out


def fingerprints(smiles, procs):
    chunks = [smiles[i:i + 2000] for i in range(0, len(smiles), 2000)]
    out = []
    with mp.Pool(procs) as pool:
        for part in pool.imap(_fp, chunks):
            out.extend(part)
    return out


def ligand_novelty(pairs, split, sample, procs):
    """test 리간드의 최대 Tanimoto 를 잽니다. train 리간드 전체가 비교 대상입니다."""
    train, test = {}, {}
    for r in pairs:
        if not r["ligand_smiles"]:
            continue
        b = r[split]
        if b == "train":
            train.setdefault(r["inchikey_curated"], r["ligand_smiles"])
        elif b == "test":
            test.setdefault(r["inchikey_curated"], r["ligand_smiles"])
    tr_keys = sorted(train)
    te_keys = sorted(test)
    rnd.Random(SEED).shuffle(te_keys)
    te_keys = te_keys[:sample]
    rnd.Random(SEED + 1).shuffle(tr_keys)
    tr_keys = tr_keys[: sample * 10]
    print(f"  {split}: test {len(te_keys):,} 개를 train {len(tr_keys):,} 개와 비교", flush=True)
    tr_fps = [f for f in fingerprints([train[k] for k in tr_keys], procs) if f is not None]
    te_fps = fingerprints([test[k] for k in te_keys], procs)
    batches = [te_fps[i:i + 200] for i in range(0, len(te_fps), 200)]
    sims = []
    with mp.Pool(procs) as pool:
        for part in pool.imap(_max_sim, [(b, tr_fps) for b in batches]):
            sims.extend(x for x in part if x is not None)
    return sims


def protein_novelty(pairs, split, fasta: Path, threads: int):
    """test 서열의 최대 identity 를 MMseqs2 easy-search 로 잽니다."""
    if not MMSEQS.exists():
        print(f"  MMseqs2 없음: {MMSEQS}", file=sys.stderr)
        return []
    seqs = {}
    name = None
    buf = []
    with open(fasta) as fh:
        for line in fh:
            if line.startswith(">"):
                if name:
                    seqs[name] = "".join(buf)
                name = line[1:].strip()
                buf = []
            else:
                buf.append(line.strip())
    if name:
        seqs[name] = "".join(buf)

    train, test = set(), set()
    for r in pairs:
        b = r[split]
        if b == "train":
            train.add(r["protein_id"])
        elif b == "test":
            test.add(r["protein_id"])
    test -= train
    print(f"  {split}: test 서열 {len(test):,} 개를 train {len(train):,} 개와 비교", flush=True)
    if not test or not train:
        return []

    work = SCRATCH / f"leak_{split}"
    work.mkdir(parents=True, exist_ok=True)
    qf, tf = work / "query.fasta", work / "target.fasta"
    for path, ids in ((qf, test), (tf, train)):
        with open(path, "w") as fh:
            for i in sorted(ids):
                if i in seqs:
                    fh.write(f">{i}\n{seqs[i]}\n")
    res = work / "hits.m8"
    cmd = [str(MMSEQS), "easy-search", str(qf), str(tf), str(res), str(work / "tmp"),
           "--threads", str(threads), "-s", "7.5", "--max-seqs", "300",
           "-e", "10000", "-v", "1"]
    out = subprocess.run(cmd, capture_output=True, text=True)
    if out.returncode != 0:
        print(out.stderr[-1500:], file=sys.stderr)
        return []
    best: dict[str, float] = defaultdict(float)
    with open(res) as fh:
        for line in fh:
            f = line.split("\t")
            best[f[0]] = max(best[f[0]], float(f[2]))
    # 맞은 상대가 아예 없는 서열은 identity 0 으로 둡니다.
    return [best.get(i, 0.0) for i in sorted(test)]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pairs", type=Path, default=SPLITS / "pairs.tsv")
    ap.add_argument("--fasta", type=Path, default=DATA / "proteins.fasta")
    ap.add_argument("--out", type=Path, default=HERE / "out" / "leakage_check.csv")
    ap.add_argument("--sample", type=int, default=3000)
    ap.add_argument("--procs", type=int, default=8)
    args = ap.parse_args()

    if not args.pairs.exists():
        print(f"입력이 없습니다: {args.pairs}", file=sys.stderr)
        return 1

    want = {"inchikey_curated", "ligand_smiles", "protein_id"} | set(
        LIGAND_SPLITS + PROTEIN_SPLITS)
    pairs = []
    with open(args.pairs, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            pairs.append({k: r[k] for k in want})
    print(f"쌍 {len(pairs):,} 개 읽음", flush=True)

    results = {}
    print("리간드 최대 Tanimoto", flush=True)
    for s in LIGAND_SPLITS:
        results[("ligand", s)] = ligand_novelty(pairs, s, args.sample, args.procs)
    print("단백질 최대 identity", flush=True)
    for s in PROTEIN_SPLITS:
        results[("protein", s)] = protein_novelty(pairs, s, args.fasta, args.procs)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["axis", "split", "n", "median", "mean", "p90", "share_over_0.6",
                    "share_over_0.9"])
        for (axis, s), vals in results.items():
            if not vals:
                w.writerow([axis, s, 0, "", "", "", "", ""])
                continue
            vals = sorted(vals)
            w.writerow([
                axis, s, len(vals), f"{statistics.median(vals):.4f}",
                f"{statistics.mean(vals):.4f}",
                f"{vals[int(len(vals) * 0.9)]:.4f}",
                f"{sum(1 for v in vals if v > 0.6) / len(vals):.4f}",
                f"{sum(1 for v in vals if v > 0.9) / len(vals):.4f}",
            ])
    print(f"  적음: {args.out}", flush=True)

    plot(results)
    return 0


def plot(results) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    fig_dir = HERE / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    colors = {"random": "#8a8580", "cold_drug": "#c2622c", "cold_drug_cluster": "#1f6f5c",
              "cold_scaffold": "#4a6fa5", "cold_target": "#c2622c",
              "cold_target_cluster": "#1f6f5c"}
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.6))
    for ax, axis, title, xlabel, line in (
        (axes[0], "ligand", "Test ligand vs nearest train ligand",
         "max Tanimoto to train (ECFP4)", 0.6),
        (axes[1], "protein", "Test protein vs nearest train protein",
         "max sequence identity to train (MMseqs2)", 0.3),
    ):
        for (a, s), vals in results.items():
            if a != axis or not vals:
                continue
            v = np.sort(np.array(vals))
            ax.plot(v, np.arange(1, len(v) + 1) / len(v), lw=2,
                    color=colors.get(s, "#333"), label=s)
        ax.axvline(line, color="#999", ls="--", lw=1.2)
        ax.set_title(title, fontsize=12)
        ax.set_xlabel(xlabel)
        ax.set_ylabel("cumulative share of test entities")
        ax.set_xlim(0, 1)
        ax.spines[["top", "right"]].set_visible(False)
        ax.legend(frameon=False, fontsize=9, loc="upper left")
    fig.suptitle("Does the split actually make the test set new?", fontsize=13)
    fig.tight_layout()
    fig.savefig(fig_dir / "split_novelty.png", dpi=150)
    print(f"  그림: {fig_dir / 'split_novelty.png'}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
