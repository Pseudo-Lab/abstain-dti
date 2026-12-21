#!/usr/bin/env python3
"""분할이 실제로 신규성을 만드는지 측정합니다. test 가 train 과 얼마나 닮았는지 잽니다.

    python 05c_leakage_check.py

입력
----
    data/all/splits/pairs_08.tsv     09b_view_08_for_05c.py (08 평면 view)
    data/all/proteins_grouped.tsv    04_group_proteins.py
    data/all/proteins.fasta          04_group_proteins.py

출력
----
    out/leakage_check_08.csv         분할별 최대 유사도 분포 요약 (test 기준)
    out/novelty_per_entity_08.tsv    개체별 최대 유사도. cal 과 test 양쪽. 바구니 입력
    figures/split_novelty.png        리간드 최대 Tanimoto 와 단백질 최대 identity 의 누적 분포

**왜 필요한가.** 분할 이름이 `cold` 라고 해서 test 가 train 과 다르다는 보장이 없습니다.
정체 기준 `cold_drug` 은 InChIKey 만 다르면 되므로, 원자 하나 다른 유사체가 test 에 들어올 수
있습니다. Ru et al. (PLoS Comput Biol, 2026-11-10) 이 split 조합과 함께 **train-test 격차의
정량 지표**를 보고하라고 요구합니다. 이 스크립트가 그 지표를 만듭니다.

재는 것 두 가지입니다.

1. **리간드.** test 리간드마다 train 리간드 전체에 대한 최대 Tanimoto (ECFP4, Morgan r=2, 2048 bit).
   `cold_drug` 은 1.0 미만이기만 하면 되고, `cold_drug_cluster` 는 설계상 0.60 미만이어야 합니다.
   `--include-chirality` 를 `features.py` 와 **맞춰야 합니다.** 이 축은 모델이 보는 시야를
   서술하는 것이므로, 한쪽만 입체를 보면 서술이 다른 모델 이야기가 됩니다. 끄면 거울상
   이성질체 한 쌍이 Tanimoto 1.0000, 켜면 0.7143 입니다 (L-/D-alanine 실측).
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

# 2026-12-17: 08 쿼리 평면의 분할 이름입니다. 분할은 `08_make_splits.py` 한 곳이 만듭니다.
# `cold_target` 과 `cold_both` 는 리간드 축에서 빼고 단백질 축에서 잽니다. 그 둘의 test
# 리간드는 train 에 그대로 있어서 (cold_target) 리간드 신규성이 random 과 같습니다.
LIGAND_SPLITS = ["random", "cold_drug", "cold_both", "temporal",
                 "cold_drug_cluster", "cold_scaffold", "cold_both_cluster"]
PROTEIN_SPLITS = ["random", "cold_target", "cold_both", "cold_target_cluster",
                  "cold_both_cluster"]


def _fp(args):
    from rdkit import Chem, RDLogger
    from rdkit.Chem import rdFingerprintGenerator

    chunk, include_chirality = args
    RDLogger.DisableLog("rdApp.*")
    gen = rdFingerprintGenerator.GetMorganGenerator(
        radius=2, fpSize=2048, includeChirality=include_chirality)
    out = []
    for smi in chunk:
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


def fingerprints(smiles, procs, include_chirality):
    chunks = [(smiles[i:i + 2000], include_chirality)
              for i in range(0, len(smiles), 2000)]
    out = []
    with mp.Pool(procs) as pool:
        for part in pool.imap(_fp, chunks):
            out.extend(part)
    return out


def ligand_novelty(pairs, split, sample, procs, train_sample=0,
                   include_chirality=False):
    """cal 과 test 리간드의 train 최대 Tanimoto 를 **개체별로** 돌려줍니다.

    반환은 `{part: {inchikey: max_tanimoto}}` 입니다. part 는 `cal` 과 `test` 입니다.

    이전 판은 값만 리스트로 돌려줬습니다. 개체 ID 가 없어 분위수 바구니를 못 만들었고,
    SMILES 파싱 실패로 생긴 `None` 을 중간에서 버려 `te_keys` 와 자리 맞춤도 깨졌습니다.
    이제 (키, 지문) 쌍을 끝까지 같이 들고 다닙니다.

    `train_sample` 이 0 이면 train 전수와 비교합니다. 보정 때와 에이전트 때가 **같은
    기준 집합** 을 써야 바구니가 어긋나지 않으므로, 바구니를 만들 때는 0 이어야 합니다.
    """
    by_part: dict[str, dict[str, str]] = {"train": {}, "cal": {}, "test": {}}
    for r in pairs:
        if not r["ligand_smiles"]:
            continue
        b = r[split]
        if b in by_part:
            by_part[b].setdefault(r["inchikey_curated"], r["ligand_smiles"])

    tr_keys = sorted(by_part["train"])
    if train_sample:
        rnd.Random(SEED + 1).shuffle(tr_keys)
        tr_keys = tr_keys[:train_sample]
        tr_keys.sort()
    tr_fps = [f for f in fingerprints([by_part["train"][k] for k in tr_keys], procs,
                                      include_chirality)
              if f is not None]

    out: dict[str, dict[str, float]] = {}
    for part in ("cal", "test"):
        keys = sorted(by_part[part])
        if sample:
            rnd.Random(SEED).shuffle(keys)
            keys = keys[:sample]
            keys.sort()
        print(f"  {split}/{part}: {len(keys):,} 개를 train {len(tr_fps):,} 개와 비교",
              flush=True)
        if not keys or not tr_fps:
            out[part] = {}
            continue
        fps = fingerprints([by_part[part][k] for k in keys], procs, include_chirality)
        assert len(fps) == len(keys), f"지문 {len(fps)} 개 != 키 {len(keys)} 개"
        batches = [(keys[i:i + 200], fps[i:i + 200]) for i in range(0, len(keys), 200)]
        vals: dict[str, float] = {}
        with mp.Pool(procs) as pool:
            for ks, sims in zip(
                (b[0] for b in batches),
                pool.imap(_max_sim, [(b[1], tr_fps) for b in batches]),
            ):
                for k, v in zip(ks, sims):
                    if v is not None:
                        vals[k] = v
        out[part] = vals
    return out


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

    by_part: dict[str, set[str]] = {"train": set(), "cal": set(), "test": set()}
    for r in pairs:
        b = r[split]
        if b in by_part:
            by_part[b].add(r["protein_id"])
    train = by_part["train"]
    query = (by_part["cal"] | by_part["test"])
    # 이전 판은 `test -= train` 으로 train 과 겹치는 서열을 **뺐습니다.** 그래서
    # protein/random 의 n 이 333 까지 떨어졌습니다. 겹치는 서열의 최대 identity 는
    # 정의상 1.0 이고, 그것도 바구니에 필요한 값입니다. 빼지 않고 전부 잽니다.
    print(f"  {split}: cal+test 서열 {len(query):,} 개를 train {len(train):,} 개와 비교",
          flush=True)
    if not query or not train:
        return {"cal": {}, "test": {}}

    work = SCRATCH / f"leak_{split}"
    work.mkdir(parents=True, exist_ok=True)
    qf, tf = work / "query.fasta", work / "target.fasta"
    for path, ids in ((qf, query), (tf, train)):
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
        return {"cal": {}, "test": {}}
    best: dict[str, float] = defaultdict(float)
    with open(res) as fh:
        for line in fh:
            f = line.split("\t")
            best[f[0]] = max(best[f[0]], float(f[2]))
    # 맞은 상대가 아예 없는 서열은 identity 0 으로 둡니다.
    return {part: {i: best.get(i, 0.0) for i in sorted(by_part[part])}
            for part in ("cal", "test")}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    # 2026-12-17: 05 의 쌍 표에서 08 의 쿼리 평면 view 로 바꿨습니다. 05 는 더 이상
    # 분할 열을 들고 있지 않고, 두 트랙이 평가하는 평면은 08 입니다.
    # 이 파일은 `09b_view_08_for_05c.py` 가 만듭니다.
    ap.add_argument("--pairs", type=Path, default=SPLITS / "pairs_08.tsv")
    ap.add_argument("--fasta", type=Path, default=DATA / "proteins.fasta")
    ap.add_argument("--out", type=Path, default=HERE / "out" / "leakage_check_08.csv")
    ap.add_argument("--sample", type=int, default=0,
                    help="test 쪽 표본 크기. 0 이면 전수입니다. 바구니를 만들 때는 0 이어야 "
                         "합니다. 표본으로 자르면 바구니 경계가 흔들립니다")
    ap.add_argument("--per-entity", type=Path,
                    default=HERE / "out" / "novelty_per_entity_08.tsv",
                    help="개체별 최대 유사도. 분위수 바구니를 만들 때 쓰는 입력입니다")
    ap.add_argument("--train-sample", type=int, default=0,
                    help="train 쪽 표본 크기. 0 이면 전수입니다. 바구니를 만들 때는 0 이어야 "
                         "합니다. 보정 때와 에이전트 때가 같은 기준 집합을 써야 합니다")
    ap.add_argument("--procs", type=int, default=8)
    ap.add_argument("--include-chirality", action="store_true",
                    help="ECFP4 에 입체 정보를 넣습니다. 신규성 축은 모델이 분자를 보는 "
                         "방식과 같아야 하므로, track_ml-baselines 의 features.py 가 쓰는 "
                         "features.ligand.include_chirality 와 맞추십시오")
    # 쉼표로 넘기고, 빈 문자열이면 그 축을 건너뜁니다. 2026-12-17 까지는 단백질 축을
    # 건너뛸 수밖에 없었습니다. `pairs_08.tsv` 에 `protein_id` 가 없었기 때문입니다.
    # 이제 `09b_view_08_for_05c.py` 가 그 열을 적으므로 두 축을 다 돕니다 (티켓 02).
    ap.add_argument("--ligand-splits", default=",".join(LIGAND_SPLITS),
                    help="리간드 축으로 잴 분할. 쉼표 구분. 빈 문자열이면 건너뜁니다")
    ap.add_argument("--protein-splits", default=",".join(PROTEIN_SPLITS),
                    help="단백질 축으로 잴 분할. 쉼표 구분. 빈 문자열이면 건너뜁니다")
    args = ap.parse_args()

    if not args.pairs.exists():
        print(f"입력이 없습니다: {args.pairs}", file=sys.stderr)
        return 1

    lig_splits = [x for x in args.ligand_splits.split(",") if x]
    prot_splits = [x for x in args.protein_splits.split(",") if x]

    want = {"inchikey_curated", "ligand_smiles"} | set(lig_splits + prot_splits)
    if prot_splits:
        want.add("protein_id")
    with open(args.pairs, newline="") as fh:
        rd = csv.DictReader(fh, delimiter="\t")
        missing = want - set(rd.fieldnames or [])
        if missing:
            print(f"{args.pairs} 에 열이 없습니다: {sorted(missing)}", file=sys.stderr)
            return 1
        pairs = [{k: r[k] for k in want} for r in rd]
    print(f"쌍 {len(pairs):,} 개 읽음  리간드 축 {lig_splits}  단백질 축 {prot_splits}",
          flush=True)

    # {(axis, split): {part: {entity_id: max_sim}}}
    per_entity = {}
    print("리간드 최대 Tanimoto", flush=True)
    for s in lig_splits:
        per_entity[("ligand", s)] = ligand_novelty(
            pairs, s, args.sample, args.procs, args.train_sample,
            include_chirality=args.include_chirality)
    print("단백질 최대 identity", flush=True)
    for s in prot_splits:
        per_entity[("protein", s)] = protein_novelty(pairs, s, args.fasta, args.procs)

    # 요약은 test 쪽 값에서 뽑습니다. 이전 판과 같은 모양을 유지합니다.
    results = {k: sorted(v.get("test", {}).values()) for k, v in per_entity.items()}

    args.per_entity.parent.mkdir(parents=True, exist_ok=True)
    with open(args.per_entity, "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["axis", "split", "part", "entity_id", "max_sim_to_train"])
        for (axis, sp), parts in sorted(per_entity.items()):
            for part, vals in sorted(parts.items()):
                for ent, v in sorted(vals.items()):
                    w.writerow([axis, sp, part, ent, f"{v:.6f}"])
    n_rows = sum(len(v) for parts in per_entity.values() for v in parts.values())
    print(f"  적음: {args.per_entity}  ({n_rows:,} 행)", flush=True)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["axis", "split", "n", "median", "mean", "p90", "share_over_0.6",
                    "share_over_0.9"])
        for (axis, s), vals in results.items():
            if not vals:
                w.writerow([axis, s, 0, "", "", "", "", ""])
                continue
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
    """축마다 분할 하나씩 작은 칸으로 그립니다.

    **왜 한 칸에 겹치지 않는가.** 08 평면은 리간드 축 일곱, 단백질 축 다섯입니다. 선
    일곱 개를 한 칸에 겹치면 색으로 구별해야 하는데, 전쌍이 구별되는 범주형 팔레트는
    슬롯 세 개까지입니다. 네 번째부터는 정상 시각에서도 인접 쌍의 Delta E 가 15 아래로
    떨어집니다. 쓰던 네 색을 검증기에 넣어 보니 이미 떨어져 있었습니다
    (`#4a6fa5` 대 `#1f6f5c` 가 12.9). 색을 늘리는 대신 칸을 늘립니다. 칸마다 선이
    하나라 색이 필요 없습니다.

    기준선 하나를 모든 칸에 같은 자리에 그어 칸끼리 눈으로 견줄 수 있게 합니다.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    fig_dir = HERE / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    AXES = (
        ("ligand", "Test ligand vs nearest train ligand",
         "max Tanimoto to train (ECFP4)", 0.6),
        ("protein", "Test protein vs nearest train protein",
         "max sequence identity to train (MMseqs2)", 0.3),
    )
    INK, SECOND, GRID = "#191919", "#666666", "#e7e7e7"

    panels = []
    for axis, title, xlabel, line in AXES:
        for (a, s), vals in results.items():
            if a == axis and vals:
                panels.append((axis, s, title, xlabel, line, vals))
    if not panels:
        print("  그림 건너뜀: 그릴 값이 없습니다", flush=True)
        return

    ncol = max(len(set(s for ax, s, *_ in panels if ax == a)) for a in ("ligand", "protein"))
    ncol = max(ncol, 1)
    rows = [a for a in ("ligand", "protein")
            if any(ax == a for ax, *_ in panels)]
    fig, grid = plt.subplots(len(rows), ncol, figsize=(2.05 * ncol, 2.5 * len(rows)),
                             squeeze=False, sharex=True, sharey=True)
    for cell in grid.flat:
        cell.set_visible(False)

    for ri, axis in enumerate(rows):
        mine = [p for p in panels if p[0] == axis]
        for ci, (_, s, title, xlabel, line, vals) in enumerate(mine):
            ax = grid[ri][ci]
            ax.set_visible(True)
            v = np.sort(np.array(vals))
            ax.plot(v, np.arange(1, len(v) + 1) / len(v), lw=2, color=INK)
            ax.axvline(line, color=GRID, ls="--", lw=1.2)
            ax.set_title(f"{s}\nn={len(v):,}  med={np.median(v):.3f}",
                         fontsize=8, color=INK)
            ax.set_xlim(0, 1)
            ax.set_ylim(0, 1)
            ax.tick_params(labelsize=7, colors=SECOND)
            ax.spines[["top", "right"]].set_visible(False)
            for sp in ("left", "bottom"):
                ax.spines[sp].set_color("#c2c2c2")
            if ci == 0:
                ax.set_ylabel(f"{axis}\ncumulative share", fontsize=8, color=SECOND)
            if ri == len(rows) - 1:
                ax.set_xlabel(xlabel, fontsize=7.5, color=SECOND)

    fig.suptitle("Does the split actually make the test set new?\n"
                 "Dashed line is the clustering threshold for that axis",
                 fontsize=11, color=INK)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(fig_dir / "split_novelty.png", dpi=150)
    print(f"  그림: {fig_dir / 'split_novelty.png'}  칸 {len(panels)} 개", flush=True)


if __name__ == "__main__":
    sys.exit(main())
