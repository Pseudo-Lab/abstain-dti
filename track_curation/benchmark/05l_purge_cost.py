#!/usr/bin/env python
"""train 에서 test 와 닮은 것을 지울 때 얼마를 잃는지 잽니다.

ESM3 (Hayes et al. 2025, 부록 A.2.1.7) 가 쓰는 방식입니다. test 를 고르는 것이
아니라 train 을 깎습니다.

    Train purges are run to generate a list of blacklisted UniRef, MGnify, and JGI
    IDs, which are removed from the training set.

ESM3 는 서열 동일성 70 % 를 썼고 깃발이 --alignment-mode 3 -c 0.8 --cov-mode 0
입니다. 커버리지 설정이 우리와 같습니다.

두 축을 따로 잽니다.
    리간드   train 리간드마다 test 리간드와의 최대 Tanimoto. 임계값별 손실
    단백질   train 서열마다 test 서열과의 최대 동일성. mmseqs easy-search

내는 것
    purge_cost_ligand.tsv    임계값 한 줄
    purge_cost_protein.tsv   임계값 한 줄
"""

import argparse
import collections
import csv
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
D = HERE / "data" / "all"
MMSEQS = Path("/data/hps/assoc/private/rsc/user/ybae/miniforge3/envs/mmseqs2/bin/mmseqs")
SCRATCH = Path("/data/hps/assoc/private/rsc/user/ybae/tmp/purge")

FP_RADIUS = 2
FP_BITS = 2048
LIG_THR = [0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 0.95]
PRO_THR = [0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90]


def log(m, t0):
    print("[%7.1f s] %s" % (time.time() - t0, m), flush=True)


def read_split(split_col, t0):
    """이 분할에서 바구니별 리간드 키, 단백질 id, 쌍 수를 돌려줍니다."""
    lig = collections.defaultdict(set)
    pro = collections.defaultdict(set)
    lig_pairs = collections.Counter()
    pro_pairs = collections.Counter()
    seq_of = {}
    n = 0
    with open(D / "splits" / "pairs.tsv", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            b = r[split_col]
            if not b:
                continue
            n += 1
            k, p = r["inchikey_curated"], r["protein_id"]
            lig[b].add(k)
            pro[b].add(p)
            lig_pairs[k] += 1
            pro_pairs[p] += 1
            if p not in seq_of and r.get("target_sequence"):
                seq_of[p] = r["target_sequence"]
    log("%s: 쌍 %s 개 | train 리간드 %s, test 리간드 %s | train 단백질 %s, test 단백질 %s"
        % (split_col, f"{n:,}", f"{len(lig['train']):,}", f"{len(lig['test']):,}",
           f"{len(pro['train']):,}", f"{len(pro['test']):,}"), t0)
    return lig, pro, lig_pairs, pro_pairs, seq_of, n


def smiles_of(keys, t0):
    want = set(keys)
    out = {}
    with open(D / "ligand_clusters.tsv", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["inchikey_curated"] in want and r["curated_smiles"]:
                out[r["inchikey_curated"]] = r["curated_smiles"]
    log("SMILES %s 개" % f"{len(out):,}", t0)
    return out


def fps_for(keys, smi, t0):
    from rdkit import Chem, RDLogger
    from rdkit.Chem import rdFingerprintGenerator

    RDLogger.DisableLog("rdApp.*")
    gen = rdFingerprintGenerator.GetMorganGenerator(radius=FP_RADIUS, fpSize=FP_BITS)
    ks, fs = [], []
    for k in keys:
        s = smi.get(k)
        if not s:
            continue
        m = Chem.MolFromSmiles(s)
        if m is None:
            continue
        ks.append(k)
        fs.append(gen.GetFingerprint(m))
    log("지문 %s 개" % f"{len(fs):,}", t0)
    return ks, fs


def max_sim_block(args):
    from rdkit import DataStructs

    lo, qs, refs = args
    out = np.empty(len(qs), dtype=np.float32)
    for i, q in enumerate(qs):
        out[i] = max(DataStructs.BulkTanimotoSimilarity(q, refs))
    return lo, out


def ligand_part(split_col, procs, t0):
    lig, _, lig_pairs, _, _, n_all = read_split(split_col, t0)
    tr = sorted(lig["train"])
    te = sorted(lig["test"])
    smi = smiles_of(set(tr) | set(te), t0)
    tr_k, tr_f = fps_for(tr, smi, t0)
    te_k, te_f = fps_for(te, smi, t0)

    step = max(200, len(tr_f) // (procs * 6))
    chunks = [(i, tr_f[i:i + step], te_f) for i in range(0, len(tr_f), step)]
    log("조각 %d 개, 프로세스 %d 개. train %s x test %s = %.2e 쌍"
        % (len(chunks), procs, f"{len(tr_f):,}", f"{len(te_f):,}",
           len(tr_f) * len(te_f)), t0)

    mx = np.empty(len(tr_f), dtype=np.float32)
    import multiprocessing as mp
    with mp.Pool(procs) as pool:
        done = 0
        for lo, vals in pool.imap_unordered(max_sim_block, chunks):
            mx[lo:lo + len(vals)] = vals
            done += 1
            if done % 10 == 0:
                log("  조각 %d/%d" % (done, len(chunks)), t0)

    tr_pairs = np.array([lig_pairs[k] for k in tr_k], dtype=np.int64)
    total_train_pairs = int(tr_pairs.sum())
    rows = []
    print()
    log("리간드 축. train 쌍 %s 개가 기준입니다." % f"{total_train_pairs:,}", t0)
    for t in LIG_THR:
        kill = mx > t
        rows.append({
            "threshold": t,
            "train_ligands_removed": int(kill.sum()),
            "train_ligands_kept": int((~kill).sum()),
            "train_pairs_removed": int(tr_pairs[kill].sum()),
            "train_pairs_kept": int(tr_pairs[~kill].sum()),
            "share_train_pairs_removed": round(float(tr_pairs[kill].sum()) / total_train_pairs, 4),
            "share_all_pairs_removed": round(float(tr_pairs[kill].sum()) / n_all, 4),
        })
        print("  > %.2f : train 리간드 %7s 개 지움 (%5.1f %%) | train 쌍 %8s 개 지움 (%5.1f %%) | 전체 쌍의 %5.2f %%"
              % (t, f"{int(kill.sum()):,}", 100 * kill.mean(),
                 f"{int(tr_pairs[kill].sum()):,}",
                 100 * tr_pairs[kill].sum() / total_train_pairs,
                 100 * tr_pairs[kill].sum() / n_all), flush=True)
    with open(D / "purge_cost_ligand.tsv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    log("적음: %s" % (D / "purge_cost_ligand.tsv"), t0)


def protein_part(split_col, threads, t0):
    _, pro, _, pro_pairs, seq_of, n_all = read_split(split_col, t0)
    tr = [p for p in sorted(pro["train"]) if p in seq_of]
    te = [p for p in sorted(pro["test"]) if p in seq_of]
    SCRATCH.mkdir(parents=True, exist_ok=True)
    wd = SCRATCH / "pro"
    if wd.exists():
        shutil.rmtree(wd)
    wd.mkdir(parents=True)
    for nm, ids in (("query", tr), ("target", te)):
        with open(wd / (nm + ".fasta"), "w") as fh:
            for p in ids:
                fh.write(">%s\n%s\n" % (p, seq_of[p]))
    res = wd / "hits.m8"
    # ESM3 의 깃발입니다 (부록 A.2.1.7)
    cmd = [str(MMSEQS), "easy-search", str(wd / "query.fasta"), str(wd / "target.fasta"),
           str(res), str(wd / "tmp"), "--alignment-mode", "3", "-c", "0.8",
           "--cov-mode", "0", "--max-seqs", "300", "--max-accept", "3",
           "--start-sens", "2", "-s", "7", "--sens-steps", "3",
           "--threads", str(threads), "-v", "1"]
    log("  " + " ".join(cmd), t0)
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stdout[-3000:], file=sys.stderr)
        print(r.stderr[-3000:], file=sys.stderr)
        raise SystemExit("mmseqs easy-search 실패")
    best = collections.defaultdict(float)
    with open(res) as fh:
        for line in fh:
            f = line.rstrip("\n").split("\t")
            best[f[0]] = max(best[f[0]], float(f[2]))
    log("맞은 train 서열 %s 개 / %s" % (f"{len(best):,}", f"{len(tr):,}"), t0)

    total_train_pairs = sum(pro_pairs[p] for p in tr)
    rows = []
    print()
    log("단백질 축. train 쌍 %s 개가 기준입니다." % f"{total_train_pairs:,}", t0)
    for t in PRO_THR:
        kill = [p for p in tr if best.get(p, 0.0) > t]
        rp = sum(pro_pairs[p] for p in kill)
        rows.append({
            "identity_threshold": t,
            "train_proteins_removed": len(kill),
            "train_proteins_kept": len(tr) - len(kill),
            "train_pairs_removed": rp,
            "train_pairs_kept": total_train_pairs - rp,
            "share_train_pairs_removed": round(rp / total_train_pairs, 4),
            "share_all_pairs_removed": round(rp / n_all, 4),
        })
        print("  > %.2f : train 서열 %6s 개 지움 (%5.1f %%) | train 쌍 %8s 개 지움 (%5.1f %%) | 전체 쌍의 %5.2f %%"
              % (t, f"{len(kill):,}", 100 * len(kill) / len(tr), f"{rp:,}",
                 100 * rp / total_train_pairs, 100 * rp / n_all), flush=True)
    with open(D / "purge_cost_protein.tsv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    log("적음: %s" % (D / "purge_cost_protein.tsv"), t0)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--procs", type=int, default=16)
    ap.add_argument("--ligand-split", default="cold_drug_cluster")
    ap.add_argument("--protein-split", default="cold_target_cluster")
    ap.add_argument("--skip-ligand", action="store_true")
    ap.add_argument("--skip-protein", action="store_true")
    args = ap.parse_args()
    t0 = time.time()
    if not args.skip_ligand:
        print("################ 리간드 축 (%s) ################" % args.ligand_split)
        ligand_part(args.ligand_split, args.procs, t0)
    if not args.skip_protein:
        print("\n################ 단백질 축 (%s) ################" % args.protein_split)
        protein_part(args.protein_split, args.procs, t0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
