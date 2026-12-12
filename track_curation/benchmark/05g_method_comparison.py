#!/usr/bin/env python
"""다른 논문의 묶음 방법을 우리 데이터에 그대로 돌려서 비교합니다.

왜: 조사에서 논문마다 묶음 방법이 다르다는 것은 알았습니다. 그 차이가 우리
데이터에서 실제로 얼마나 다른지는 몰랐습니다. 이 스크립트가 그것을 잽니다.

리간드 축 일곱 가지
    sphere_060   RDKit LeaderPicker, Tanimoto 0.60   우리 방식. Chung et al. 2026
    sphere_040   같은 방식, 0.40
    butina_060   Taylor-Butina, 0.60                 RUBY 2026
    butina_040   Taylor-Butina, 0.40                 BioXArena 2026
    conncomp_040 유사도 그래프의 연결 성분, 0.40     Lo-Hi 의 전제 조건
    conncomp_095 같은 방식, 0.95                     PepBenchmark 2026
    scaffold     Bemis-Murcko                        CurvFlow-DTA 2026
    umap_hdbscan UMAP 좌표의 HDBSCAN                 Guo et al. 2025

단백질 축 두 가지
    mmseqs_30    MMseqs2 --min-seq-id 0.3 -c 0.8     우리 방식
    kmer3_040    amino-acid 3-mer 집합의 Jaccard 0.40  Chung et al. 2026

재는 것: 방법마다 묶음 단위로 70/15/15 로 가릅니다. 그리고 test 리간드가
train 에 얼마나 닮은 이웃을 갖는지 봅니다. 이것이 05c 가 재는 것과 같은 양이고,
방법 사이를 나란히 둘 수 있게 만듭니다.

내는 것
    method_comparison.tsv    방법 한 줄. 묶음 수와 누출
    method_assignments.tsv   표본 리간드 한 줄. 방법마다 묶음 번호와 바구니
    method_protein.tsv       단백질 한 줄. mmseqs 묶음과 3-mer 묶음
"""

import argparse
import csv
import io
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
D = HERE / "data" / "all"

FP_RADIUS = 2
FP_BITS = 2048
FRACTIONS = (0.70, 0.15, 0.15)


def log(msg, t0):
    print("[%6.1f s] %s" % (time.time() - t0, msg), flush=True)


# ---------------------------------------------------------------- 묶음 방법

def butina_numpy(adj):
    """Taylor-Butina. adj 는 임계값을 넘는 쌍이 True 인 대칭 행렬입니다.

    이웃이 많은 분자를 먼저 중심으로 잡습니다. 그 이웃 중 아직 안 묶인 것을
    데려갑니다. 남은 것으로 되풀이합니다. RDKit Butina.ClusterData 와 같은
    순서입니다.
    """
    n = adj.shape[0]
    deg = adj.sum(axis=1)
    order = np.argsort(-deg, kind="stable")
    lab = np.full(n, -1, dtype=np.int32)
    nxt = 0
    for i in order:
        if lab[i] != -1:
            continue
        members = np.flatnonzero(adj[i] & (lab == -1))
        lab[members] = nxt
        lab[i] = nxt
        nxt += 1
    return lab


def conncomp(adj):
    from scipy.sparse import csr_matrix
    from scipy.sparse.csgraph import connected_components

    _, lab = connected_components(csr_matrix(adj), directed=False)
    return lab.astype(np.int32)


def sphere_exclusion(fps, thr):
    """우리 03 스크립트와 같은 호출입니다."""
    from rdkit import DataStructs
    from rdkit.SimDivFilters import rdSimDivPickers

    picker = rdSimDivPickers.LeaderPicker()
    leaders = list(picker.LazyBitVectorPick(fps, len(fps), 1.0 - thr))
    lead_fps = [fps[i] for i in leaders]
    lab = np.empty(len(fps), dtype=np.int32)
    for i, fp in enumerate(fps):
        sims = DataStructs.BulkTanimotoSimilarity(fp, lead_fps)
        lab[i] = int(np.argmax(sims))
    return lab, leaders


def umap_hdbscan(sim):
    from sklearn.cluster import HDBSCAN
    import umap

    dist = (1.0 - sim).astype(np.float32)
    np.fill_diagonal(dist, 0.0)
    emb = umap.UMAP(n_neighbors=15, min_dist=0.1, metric="precomputed",
                    random_state=0).fit_transform(dist)
    lab = HDBSCAN(min_cluster_size=5).fit_predict(emb)
    # 잡음(-1) 은 각각 홑 묶음으로 둡니다. 안 그러면 한 덩어리로 세어집니다.
    lab = lab.astype(np.int32)
    free = int(lab.max()) + 1 if lab.size else 0
    for i in np.flatnonzero(lab < 0):
        lab[i] = free
        free += 1
    return lab, emb


# ---------------------------------------------------------------- 분할과 누출

def split_by_cluster(lab, rng):
    """묶음을 통째로 train, cal, test 에 넣습니다. 리간드 수로 70/15/15 를 맞춥니다."""
    n = lab.size
    ids = np.unique(lab)
    rng.shuffle(ids)
    want_tr = FRACTIONS[0] * n
    want_cal = (FRACTIONS[0] + FRACTIONS[1]) * n
    sizes = {int(c): int((lab == c).sum()) for c in ids}
    out = np.empty(n, dtype=object)
    run = 0
    for c in ids:
        s = sizes[int(c)]
        b = "train" if run < want_tr else ("cal" if run < want_cal else "test")
        out[lab == c] = b
        run += s
    return out


def leak_stats(sim, buckets):
    tr = np.flatnonzero(buckets == "train")
    te = np.flatnonzero(buckets == "test")
    if tr.size == 0 or te.size == 0:
        return None
    mx = sim[np.ix_(te, tr)].max(axis=1)
    return {
        "n_test": int(te.size),
        "n_train": int(tr.size),
        "median": float(np.median(mx)),
        "p90": float(np.percentile(mx, 90)),
        "over_040": float((mx > 0.40).mean()),
        "over_060": float((mx > 0.60).mean()),
        "over_090": float((mx > 0.90).mean()),
    }


def cluster_stats(lab):
    _, cnt = np.unique(lab, return_counts=True)
    return {"n_clusters": int(cnt.size), "largest": int(cnt.max()),
            "singletons": int((cnt == 1).sum()),
            "mean_size": float(cnt.mean())}


# ---------------------------------------------------------------- 단백질 축

def kmer_jaccard_clusters(seqs, thr, t0):
    """amino-acid 3-mer 집합의 Jaccard 가 thr 를 넘으면 한 묶음. Chung et al. 2026."""
    sets = []
    for s in seqs:
        sets.append(frozenset(s[i:i + 3] for i in range(max(0, len(s) - 2))))
    n = len(sets)
    log("3-mer 집합 %d 개" % n, t0)
    # 3-mer 어휘를 비트로 깔아 행렬 한 번에 처리합니다
    vocab = {}
    for st in sets:
        for k in st:
            if k not in vocab:
                vocab[k] = len(vocab)
    M = np.zeros((n, len(vocab)), dtype=bool)
    for i, st in enumerate(sets):
        for k in st:
            M[i, vocab[k]] = True
    log("어휘 %d 개, 행렬 %s" % (len(vocab), M.shape), t0)
    Mf = M.astype(np.float32)
    inter = Mf @ Mf.T
    size = Mf.sum(axis=1)
    union = size[:, None] + size[None, :] - inter
    with np.errstate(divide="ignore", invalid="ignore"):
        jac = np.where(union > 0, inter / union, 0.0)
    adj = jac >= thr
    np.fill_diagonal(adj, True)
    return conncomp(adj), jac


# ---------------------------------------------------------------- 본체

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out-dir", type=Path, default=D)
    ap.add_argument("--skip-umap", action="store_true")
    ap.add_argument("--keys", type=Path, default=None,
                    help="이 파일의 InChIKey 만 씁니다. 한 줄에 하나. 무작위 표본 대신입니다")
    ap.add_argument("--skip-protein", action="store_true")
    ap.add_argument("--verify-butina", type=int, default=2000,
                    help="RDKit Butina 와 맞춰 보는 표본 크기. 0 이면 건너뜁니다")
    args = ap.parse_args()
    t0 = time.time()

    # --- 리간드 읽기
    rows = []
    with open(D / "ligand_clusters.tsv", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["curated_smiles"]:
                rows.append((r["inchikey_curated"], r["curated_smiles"],
                             r["scaffold_id"], r["sphere_cluster"]))
    log("리간드 %d 개 읽음" % len(rows), t0)

    if args.keys:
        want = set(io.open(args.keys, encoding="utf-8").read().split())
        samp = [r for r in rows if r[0] in want]
        log("키 목록으로 고른 %d 개 (요청 %d 개)" % (len(samp), len(want)), t0)
    else:
        rng = np.random.default_rng(args.seed)
        pick = rng.choice(len(rows), size=min(args.n, len(rows)), replace=False)
        pick.sort()
        samp = [rows[i] for i in pick]
        log("고른 표본 %d 개 (균일 무작위, seed %d)" % (len(samp), args.seed), t0)

    # --- 지문
    from rdkit import Chem, DataStructs, RDLogger
    from rdkit.Chem import rdFingerprintGenerator

    RDLogger.DisableLog("rdApp.*")
    gen = rdFingerprintGenerator.GetMorganGenerator(radius=FP_RADIUS, fpSize=FP_BITS)
    fps, keep = [], []
    for i, (k, smi, _, _) in enumerate(samp):
        m = Chem.MolFromSmiles(smi)
        if m is None:
            continue
        fps.append(gen.GetFingerprint(m))
        keep.append(i)
    samp = [samp[i] for i in keep]
    n = len(fps)
    log("지문 %d 개" % n, t0)

    # --- 유사도 행렬
    sim = np.empty((n, n), dtype=np.float32)
    for i in range(n):
        sim[i] = DataStructs.BulkTanimotoSimilarity(fps[i], fps)
        if i and i % 4000 == 0:
            log("  유사도 %d/%d" % (i, n), t0)
    log("유사도 행렬 %s, %.2f GB" % (sim.shape, sim.nbytes / 2**30), t0)

    methods = {}

    # --- Butina 구현을 RDKit 과 맞춰 봅니다
    if args.verify_butina:
        from rdkit.ML.Cluster import Butina

        m = min(args.verify_butina, n)
        sub = sim[:m, :m]
        flat = []
        for i in range(1, m):
            flat.extend((1.0 - sub[i, :i]).tolist())
        ref = Butina.ClusterData(flat, m, 1.0 - 0.60, isDistData=True)
        ref_lab = np.empty(m, dtype=np.int32)
        for ci, cl in enumerate(ref):
            for q in cl:
                ref_lab[q] = ci
        mine = butina_numpy(sub >= 0.60)
        same_n = len(np.unique(mine)) == len(ref)
        # 묶음 번호는 다를 수 있으니 같은 묶음 관계로 맞춥니다
        agree = (mine[:, None] == mine[None, :]) == (ref_lab[:, None] == ref_lab[None, :])
        log("Butina 검증 %d 개: 묶음 수 %s (내 %d, RDKit %d), 같은-묶음 관계 일치 %.4f %%"
            % (m, "같음" if same_n else "다름", len(np.unique(mine)), len(ref),
               100 * agree.mean()), t0)

    # --- 리간드 방법들
    for thr in (0.60, 0.40):
        lab, leaders = sphere_exclusion(fps, thr)
        methods["sphere_%03d" % int(thr * 100)] = lab
        log("sphere %.2f: 묶음 %d 개" % (thr, len(leaders)), t0)

    for thr in (0.60, 0.40):
        lab = butina_numpy(sim >= np.float32(thr))
        methods["butina_%03d" % int(thr * 100)] = lab
        log("butina %.2f: 묶음 %d 개" % (thr, len(np.unique(lab))), t0)

    for thr in (0.40, 0.95):
        adj = sim >= np.float32(thr)
        np.fill_diagonal(adj, True)
        lab = conncomp(adj)
        methods["conncomp_%03d" % int(thr * 100)] = lab
        log("conncomp %.2f: 묶음 %d 개" % (thr, len(np.unique(lab))), t0)

    scaf_ids = {}
    lab = np.empty(n, dtype=np.int32)
    for i, (_, _, sid, _) in enumerate(samp):
        lab[i] = scaf_ids.setdefault(sid, len(scaf_ids))
    methods["scaffold"] = lab
    log("scaffold: 묶음 %d 개" % len(scaf_ids), t0)

    emb = None
    if not args.skip_umap:
        lab, emb = umap_hdbscan(sim)
        methods["umap_hdbscan"] = lab
        log("umap_hdbscan: 묶음 %d 개" % len(np.unique(lab)), t0)

    # --- 방법마다 가르고 누출을 잽니다
    args.out_dir.mkdir(parents=True, exist_ok=True)
    buckets = {}
    with open(args.out_dir / "method_comparison.tsv", "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["method", "n_clusters", "largest", "singletons", "mean_size",
                    "n_train", "n_test", "leak_median", "leak_p90",
                    "share_over_0.40", "share_over_0.60", "share_over_0.90"])
        for name in sorted(methods):
            lab = methods[name]
            b = split_by_cluster(lab, np.random.default_rng(args.seed))
            buckets[name] = b
            cs = cluster_stats(lab)
            ls = leak_stats(sim, b)
            w.writerow([name, cs["n_clusters"], cs["largest"], cs["singletons"],
                        "%.2f" % cs["mean_size"], ls["n_train"], ls["n_test"],
                        "%.4f" % ls["median"], "%.4f" % ls["p90"],
                        "%.4f" % ls["over_040"], "%.4f" % ls["over_060"],
                        "%.4f" % ls["over_090"]])
            log("%-14s 묶음 %6d  최대 %5d  홑 %6d | test 누출 중앙 %.3f  0.60 초과 %.1f %%"
                % (name, cs["n_clusters"], cs["largest"], cs["singletons"],
                   ls["median"], 100 * ls["over_060"]), t0)

    # --- 표본 한 줄씩
    with open(args.out_dir / "method_assignments.tsv", "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        head = ["inchikey_curated", "sphere_cluster_full", "scaffold_id_full"]
        if emb is not None:
            head += ["umap_x", "umap_y"]
        for name in sorted(methods):
            head += [name + "_cluster", name + "_split"]
        w.writerow(head)
        for i in range(n):
            row = [samp[i][0], samp[i][3], samp[i][2]]
            if emb is not None:
                row += ["%.3f" % emb[i, 0], "%.3f" % emb[i, 1]]
            for name in sorted(methods):
                row += [int(methods[name][i]), buckets[name][i]]
            w.writerow(row)
    log("적음: %s" % (args.out_dir / "method_assignments.tsv"), t0)

    if args.skip_protein:
        log("단백질 축은 건너뜁니다", t0)
        return 0

    # --- 단백질 축
    # proteins_grouped.tsv 에는 서열이 없고 길이만 있습니다. 서열은 pairs.tsv 에서
    # protein_id 별로 한 번씩 가져옵니다.
    seq_of = {}
    with open(D / "splits" / "pairs.tsv", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            pid = r["protein_id"]
            if pid and pid not in seq_of and r.get("target_sequence"):
                seq_of[pid] = r["target_sequence"]
    log("pairs.tsv 에서 서열 %d 개" % len(seq_of), t0)

    seqs, pids, m30 = [], [], []
    with open(D / "proteins_grouped.tsv", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            sq = seq_of.get(r["protein_id"])
            if sq:
                pids.append(r["protein_id"])
                seqs.append(sq)
                m30.append(r["cluster_30"])
    log("단백질 %d 개 (서열이 있는 것만)" % len(seqs), t0)

    kl, jac = kmer_jaccard_clusters(seqs, 0.40, t0)
    n30 = len(set(m30))
    nk = len(np.unique(kl))
    log("단백질 묶음: MMseqs2 30 %% = %d 개,  3-mer Jaccard 0.40 = %d 개" % (n30, nk), t0)

    with open(args.out_dir / "method_protein.tsv", "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["protein_id", "mmseqs_cluster_30", "kmer3_jaccard_040", "seq_len"])
        for i, p in enumerate(pids):
            w.writerow([p, m30[i], int(kl[i]), len(seqs[i])])
    log("적음: %s" % (args.out_dir / "method_protein.tsv"), t0)

    # 두 방법이 얼마나 어긋나는지
    import collections
    pair30 = collections.defaultdict(set)
    for i, c in enumerate(m30):
        pair30[c].add(i)
    pairk = collections.defaultdict(set)
    for i, c in enumerate(kl):
        pairk[int(c)].add(i)
    split_by_kmer = sum(1 for c, mem in pair30.items()
                        if len({int(kl[i]) for i in mem}) > 1)
    merged_by_kmer = sum(1 for c, mem in pairk.items()
                         if len({m30[i] for i in mem}) > 1)
    log("MMseqs2 묶음 중 3-mer 가 쪼갠 것 %d 개 / %d" % (split_by_kmer, n30), t0)
    log("3-mer 묶음 중 MMseqs2 묶음 여러 개를 합친 것 %d 개 / %d" % (merged_by_kmer, nk), t0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
