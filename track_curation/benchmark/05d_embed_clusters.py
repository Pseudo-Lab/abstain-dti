#!/usr/bin/env python3
"""클러스터와 분할을 2 차원 지도로 그립니다. PCA, t-SNE, UMAP 세 가지를 같이 보여 줍니다.

    python 05d_embed_clusters.py --ligand-sample 10000

입력
----
    data/all/ligand_clusters.tsv     03_standardize_ligands.py
    data/all/proteins_grouped.tsv    04_group_proteins.py
    data/all/splits/pairs_08.tsv     09b_view_08_for_05c.py (08 평면의 분할 열)

출력
----
    figures/ligand_embedding.png     리간드 9 패널 (방법 3 x 색칠 3)
    figures/protein_embedding.png    단백질 9 패널
    data/all/splits/embedding_ligand.tsv    좌표와 색칠 라벨 (팀이 다시 그릴 수 있게)
    data/all/splits/embedding_protein.tsv
    out/embedding_summary.csv        초매개변수와 설명된 분산

**이 그림으로 할 수 있는 말과 할 수 없는 말.**

할 수 있는 말: 어떤 분할이 test 를 train 에서 떼어 내는지 눈으로 봅니다. 정체 기준
`cold_drug` 은 같은 자리에 train 과 test 가 섞여 있고, 클러스터 기준 `cold_drug_cluster`
는 덩어리째 갈립니다. `random` 은 같은 리간드가 train 과 test 에 동시에 들어갑니다
(`mixed` 색). 이것이 이 그림의 용도입니다.

할 수 없는 말: 덩어리 사이의 거리, 덩어리의 모양, 점의 밀도는 해석하면 안 됩니다.
Chari & Pachter (PLOS Comput Biol 19:e1011288, 2023) 가 2 차원 투영이 고차원 기하를
95 % 이상 잃는다고 보였습니다. t-SNE 와 UMAP 은 **국소 이웃만** 지킵니다. 분할이
실제로 얼마나 격차를 만드는지는 05c_leakage_check.py 의 최근접 유사도 분포가
정량 근거이고, 이 그림은 그 보조입니다.

방법 설정 근거
--------------
- t-SNE 는 Kobak & Berens (Nat Commun 10:5416, 2019) 의 권고를 따릅니다.
  PCA 초기화, 학습률 n/12, perplexity 50.
- UMAP 은 n_neighbors=30, min_dist=0.3, random_state=42 (McInnes et al. arXiv:1802.03426).
- 리간드 거리는 클러스터링에 쓴 것과 같은 Tanimoto (ECFP4, Morgan r=2, 2048 bit) 입니다.
  t-SNE 는 precomputed 거리, UMAP 은 `metric="jaccard"` 로 같은 척도를 씁니다.
- 단백질은 서열마다 좌표가 있어야 하므로 3-mer 조성 (20^3 = 8,000 차원, 서열별 L1 정규화
  후 열 표준화) 을 씁니다. MMseqs2 identity 는 먼 쌍에서 값이 비므로 지도의 좌표로는
  쓰지 않고, 색칠 라벨 (cluster_30) 로만 씁니다.
"""

from __future__ import annotations

import argparse
import csv
import random as rnd
import sys
import textwrap
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "all"
SPLITS = DATA / "splits"
SEED = 20261205

csv.field_size_limit(10_000_000)

# Okabe-Ito. 색각 이상에서도 구분됩니다.
OKABE = ["#E69F00", "#56B4E9", "#009E73", "#F0E442", "#0072B2",
         "#D55E00", "#CC79A7", "#8C8C8C", "#7E6148", "#4DBBD5",
         "#B09C85", "#3C5488"]
GREY = "#D9D9D9"
BUCKET_COLORS = {"train": "#8a8580", "cal": "#E69F00", "test": "#D55E00",
                 "mixed": "#9467bd", "": GREY}
BUCKET_ORDER = ["train", "cal", "test", "mixed"]


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------------------------------------------------------- 입력 읽기

def read_bucket_maps(pairs: Path, keys):
    """배정 표를 한 번 읽어 개체마다 어떤 바구니에 들어갔는지 모읍니다.

    같은 개체가 두 바구니에 걸치면 `mixed` 입니다. `random` 은 쌍 단위로 나누므로
    한 리간드가 train 과 test 에 동시에 들어갈 수 있고, 그것이 바로 보여 줄 것입니다.
    """
    sets = {k: defaultdict(set) for k in keys}
    with open(pairs, newline="") as fh:
        for i, r in enumerate(csv.DictReader(fh, delimiter="\t")):
            for k, (ent_col, split_col) in keys.items():
                sets[k][r[ent_col]].add(r[split_col])
            if (i + 1) % 200_000 == 0:
                log(f"  pairs {i + 1:,} 줄")
    out = {}
    for k, d in sets.items():
        out[k] = {e: (next(iter(v)) if len(v) == 1 else "mixed") for e, v in d.items()}
    return out


def read_ligands(path: Path, sample: int, anchor: int = 10):
    """표본을 고릅니다. 큰 sphere 클러스터는 통째로 넣고 나머지는 무작위로 채웁니다.

    그냥 무작위로 10,000 개를 뽑으면 61,062 개 클러스터가 잘게 부서져 한 클러스터에
    10 여 개만 남습니다. 그러면 "클러스터가 화학 공간에서 모여 있는가" 라는 질문에
    답할 수 없습니다. 큰 클러스터를 통째로 넣어야 그 질문에 답하는 그림이 됩니다.
    대신 이 표본은 무작위가 아니므로 밀도를 모집단의 밀도로 읽으면 안 됩니다.
    """
    rows = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["curated_smiles"]:
                rows.append((r["inchikey_curated"], r["curated_smiles"],
                             r["sphere_cluster"], r["scaffold_id"]))
    by_cluster = defaultdict(list)
    for i, r in enumerate(rows):
        if r[2]:
            by_cluster[r[2]].append(i)
    big = sorted(by_cluster, key=lambda c: -len(by_cluster[c]))[:anchor]
    keep = set()
    for c in big:
        keep.update(by_cluster[c])
    log(f"  큰 클러스터 {len(big)} 개를 통째로 넣습니다: "
        + ", ".join(f"{c}({len(by_cluster[c])})" for c in big[:5]) + " ...")
    n_anchor = len(keep)
    rest = [i for i in range(len(rows)) if i not in keep]
    rnd.Random(SEED).shuffle(rest)
    keep.update(rest[:max(0, sample - n_anchor)])
    out = [rows[i] for i in sorted(keep)]
    log(f"리간드 {len(rows):,} 개 중 {len(out):,} 개 표본 "
        f"(큰 클러스터에서 {n_anchor:,} 개, 무작위로 {len(out) - n_anchor:,} 개)")
    return out


def read_proteins(path: Path, sample: int):
    rows = []
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            rows.append((r["protein_id"], int(r["seq_len"]), r["cluster_30"],
                         r["target_name_example"], r["organism_list"]))
    if sample and len(rows) > sample:
        rnd.Random(SEED).shuffle(rows)
        rows = rows[:sample]
    log(f"단백질 {len(rows):,} 개")
    return rows


def read_fasta(path: Path):
    seqs, name, buf = {}, None, []
    with open(path) as fh:
        for line in fh:
            if line.startswith(">"):
                if name:
                    seqs[name] = "".join(buf)
                name, buf = line[1:].strip(), []
            else:
                buf.append(line.strip())
    if name:
        seqs[name] = "".join(buf)
    return seqs


# ---------------------------------------------------------------- 특징 만들기

def ligand_features(smiles):
    """ECFP4 지문과 Tanimoto 거리 행렬. 클러스터링에 쓴 것과 같은 척도입니다."""
    import numpy as np
    from rdkit import Chem, DataStructs, RDLogger
    from rdkit.Chem import rdFingerprintGenerator

    RDLogger.DisableLog("rdApp.*")
    gen = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)
    fps, ok = [], []
    for i, smi in enumerate(smiles):
        mol = Chem.MolFromSmiles(smi)
        if mol is None:
            continue
        fps.append(gen.GetFingerprint(mol))
        ok.append(i)
    log(f"  지문 {len(fps):,} 개")

    n = len(fps)
    X = np.zeros((n, 2048), dtype=np.uint8)
    for i, fp in enumerate(fps):
        DataStructs.ConvertToNumpyArray(fp, X[i])
    D = np.empty((n, n), dtype=np.float32)
    for i, fp in enumerate(fps):
        D[i] = 1.0 - np.asarray(DataStructs.BulkTanimotoSimilarity(fp, fps),
                                dtype=np.float32)
        if (i + 1) % 2000 == 0:
            log(f"  Tanimoto 행 {i + 1:,}/{n:,}")
    D = 0.5 * (D + D.T)
    np.fill_diagonal(D, 0.0)
    return X, D, ok


def protein_features(seqs):
    """3-mer 조성. 서열마다 L1 정규화해 길이 효과를 없앱니다."""
    import numpy as np

    AA = "ACDEFGHIKLMNPQRSTVWY"
    idx = {a: i for i, a in enumerate(AA)}
    X = np.zeros((len(seqs), 20 ** 3), dtype=np.float32)
    for r, s in enumerate(seqs):
        s = s.upper()
        row = X[r]
        a = b = -1
        for ch in s:
            c = idx.get(ch, -1)
            if c < 0:
                a = b = -1
                continue
            if a >= 0 and b >= 0:
                row[a * 400 + b * 20 + c] += 1.0
            a, b = b, c
        t = row.sum()
        if t > 0:
            row /= t
        if (r + 1) % 2000 == 0:
            log(f"  3-mer 행 {r + 1:,}/{len(seqs):,}")
    keep = X.sum(axis=0) > 0
    log(f"  관찰된 3-mer {int(keep.sum()):,} / 8,000")
    X = X[:, keep]
    mu = X.mean(axis=0)
    sd = X.std(axis=0)
    sd[sd == 0] = 1.0
    return (X - mu) / sd


# ---------------------------------------------------------------- 임베딩

def run_pca(X, n_components=50):
    from sklearn.decomposition import PCA
    import numpy as np

    pca = PCA(n_components=min(n_components, min(X.shape) - 1),
              svd_solver="randomized", random_state=42)
    Y = pca.fit_transform(np.asarray(X, dtype=np.float32))
    return Y, pca.explained_variance_ratio_


def run_tsne(X=None, D=None, init=None, perplexity=50):
    from sklearn.manifold import TSNE
    import numpy as np

    n = (D if D is not None else X).shape[0]
    perp = min(perplexity, max(5.0, n / 30))
    kw = dict(n_components=2, perplexity=perp, early_exaggeration=12.0,
              learning_rate=max(50.0, n / 12), max_iter=750, random_state=42)
    if D is not None:
        # precomputed 거리는 init 에 배열만 받습니다. PCA 2 축을 축소해 넣습니다.
        start = np.asarray(init[:, :2], dtype=np.float32).copy()
        start *= 1e-4 / max(1e-12, start[:, 0].std())
        emb = TSNE(metric="precomputed", init=start, **kw).fit_transform(D)
    else:
        emb = TSNE(metric="euclidean", init="pca", **kw).fit_transform(X)
    log(f"  t-SNE 끝 (perplexity={perp:.1f}, lr={max(50.0, n / 12):.0f})")
    return emb, perp


def run_umap(X, metric="euclidean", n_neighbors=30, min_dist=0.3):
    import umap

    emb = umap.UMAP(n_neighbors=n_neighbors, min_dist=min_dist, n_components=2,
                    metric=metric, random_state=42).fit_transform(X)
    log(f"  UMAP 끝 (metric={metric}, n_neighbors={n_neighbors}, min_dist={min_dist})")
    return emb


# ---------------------------------------------------------------- 그림

def cluster_palette(labels, top=10):
    """큰 클러스터 top 개만 색을 주고 나머지는 회색으로 둡니다."""
    counts = Counter(l for l in labels if l)
    big = [c for c, _ in counts.most_common(top)]
    color = {c: OKABE[i % len(OKABE)] for i, c in enumerate(big)}
    return [color.get(l, GREY) for l in labels], big, counts


def robust_lims(emb, lo=0.5, hi=99.5, pad=0.06):
    """바깥값 몇 점이 나머지를 한 점으로 뭉개지 않게 축을 백분위로 자릅니다."""
    import numpy as np

    out = []
    for k in (0, 1):
        a, b = np.percentile(emb[:, k], [lo, hi])
        if b <= a:
            a, b = emb[:, k].min(), emb[:, k].max() + 1e-9
        m = (b - a) * pad
        out.append((a - m, b + m))
    return out


def panel(ax, emb, colors, title, xlabel, ylabel, order=None, lims=None):
    import numpy as np

    c = np.asarray(colors)
    grey = c == GREY
    if grey.any():
        ax.scatter(emb[grey, 0], emb[grey, 1], s=2.5, c=GREY, linewidths=0,
                   alpha=0.55, rasterized=True)
    if order is not None:
        for col in order:
            m = c == col
            if m.any():
                ax.scatter(emb[m, 0], emb[m, 1], s=3.5, c=col, linewidths=0,
                           alpha=0.65, rasterized=True)
    else:
        m = ~grey
        ax.scatter(emb[m, 0], emb[m, 1], s=3.5, c=c[m], linewidths=0,
                   alpha=0.65, rasterized=True)
    ax.set_title(title, fontsize=10)
    ax.set_xlabel(xlabel, fontsize=8)
    ax.set_ylabel(ylabel, fontsize=8)
    ax.set_xticks([])
    ax.set_yticks([])
    if lims is not None:
        ax.set_xlim(*lims[0])
        ax.set_ylim(*lims[1])
    for s in ax.spines.values():
        s.set_color("#cccccc")


def figure(embs, var, rows, out: Path, suptitle: str, note: str):
    """3 x 3 격자. 열은 방법, 행은 색칠 기준입니다."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D

    fig, axes = plt.subplots(len(rows), 3, figsize=(13.5, 4.3 * len(rows)))
    if len(rows) == 1:
        axes = [axes]
    method_titles = [
        f"PCA  (PC1 {var[0] * 100:.1f}%, PC2 {var[1] * 100:.1f}%)",
        "t-SNE", "UMAP"]
    axis_labels = [("PC1", "PC2"), ("t-SNE 1", "t-SNE 2"), ("UMAP 1", "UMAP 2")]
    lims = {k: robust_lims(v, 2.0, 98.0) if k == "pca" else robust_lims(v)
            for k, v in embs.items()}
    for ri, (row_name, colors, legend, order) in enumerate(rows):
        for ci, key in enumerate(("pca", "tsne", "umap")):
            ax = axes[ri][ci]
            t = method_titles[ci] if ri == 0 else ""
            panel(ax, embs[key], colors, t, *axis_labels[ci], order=order,
                  lims=lims[key])
            if ci == 0:
                ax.text(-0.14, 0.5, row_name, transform=ax.transAxes, rotation=90,
                        va="center", ha="center", fontsize=10, fontweight="bold")
        handles = [Line2D([], [], marker="o", ls="", ms=5, color=c, label=l)
                   for l, c in legend]
        axes[ri][2].legend(handles=handles, frameon=False, fontsize=7,
                           loc="center left", bbox_to_anchor=(1.01, 0.5))
    fig.suptitle(suptitle, fontsize=13, y=0.995)
    wrapped = "\n".join(textwrap.wrap(note, 150))
    fig.text(0.5, 0.004, wrapped, ha="center", va="bottom", fontsize=8,
             color="#555555", linespacing=1.5)
    fig.tight_layout(rect=(0.028, 0.030, 0.86, 0.985))
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=300)
    log(f"  그림: {out}")


def write_coords(path: Path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(header)
        w.writerows(rows)
    log(f"  좌표: {path}")


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ligands", type=Path, default=DATA / "ligand_clusters.tsv")
    ap.add_argument("--proteins", type=Path, default=DATA / "proteins_grouped.tsv")
    ap.add_argument("--fasta", type=Path, default=DATA / "proteins.fasta")
    # 2026-12-17: `pairs.tsv` 에서 `pairs_08.tsv` 로 바꿨습니다. 분할은 이제
    # `08_make_splits.py` 한 곳이 만들고 05 는 쌍 수준 사실만 들고 있습니다. 두 파일은
    # 개체 열 이름 (`inchikey_curated`, `protein_id`) 과 분할 열 이름이 같아서
    # `read_bucket_maps` 는 그대로입니다. 만드는 법은 `09b_view_08_for_05c.py` 입니다.
    ap.add_argument("--pairs", type=Path, default=SPLITS / "pairs_08.tsv")
    ap.add_argument("--ligand-sample", type=int, default=10000)
    ap.add_argument("--protein-sample", type=int, default=0, help="0 이면 전부")
    ap.add_argument("--anchor", type=int, default=10,
                    help="표본에 통째로 넣을 큰 리간드 클러스터 수")
    ap.add_argument("--skip", choices=["ligand", "protein"], action="append",
                    default=[])
    args = ap.parse_args()

    for p in (args.ligands, args.proteins, args.fasta, args.pairs):
        if not p.exists():
            print(f"입력이 없습니다: {p}", file=sys.stderr)
            return 1

    import numpy as np

    summary = []
    log("분할 열 읽기")
    maps = read_bucket_maps(args.pairs, {
        "lig_random": ("inchikey_curated", "random"),
        "lig_cluster": ("inchikey_curated", "cold_drug_cluster"),
        "lig_cold": ("inchikey_curated", "cold_drug"),
        "prot_random": ("protein_id", "random"),
        "prot_cluster": ("protein_id", "cold_target_cluster"),
        "prot_cold": ("protein_id", "cold_target"),
    })
    for k, d in maps.items():
        mixed = sum(1 for v in d.values() if v == "mixed")
        log(f"  {k}: 개체 {len(d):,} 개, mixed {mixed:,} 개")
        summary.append((f"{k}_entities", len(d)))
        summary.append((f"{k}_mixed", mixed))

    # ------------------------------------------------------------- 리간드
    if "ligand" not in args.skip:
        log("리간드 특징")
        lig = read_ligands(args.ligands, args.ligand_sample, args.anchor)
        X, D, ok = ligand_features([r[1] for r in lig])
        lig = [lig[i] for i in ok]
        log("리간드 PCA")
        pcs, var = run_pca(X, 50)
        log("리간드 t-SNE (Tanimoto precomputed)")
        tsne, perp = run_tsne(D=D, init=pcs)
        log("리간드 UMAP (jaccard)")
        um = run_umap(X, metric="jaccard")
        embs = {"pca": pcs[:, :2], "tsne": tsne, "umap": um}

        cl_colors, big, counts = cluster_palette([r[2] for r in lig], top=10)
        cl_legend = [(f"sphere {c} (n={counts[c]:,})", OKABE[i % len(OKABE)])
                     for i, c in enumerate(big)]
        cl_legend.append(("other clusters", GREY))
        rows = [("sphere cluster", cl_colors, cl_legend,
                 [OKABE[i % len(OKABE)] for i in range(len(big))])]
        for name, key in (("random split", "lig_random"),
                          ("cold_drug_cluster split", "lig_cluster")):
            bl = [maps[key].get(r[0], "") for r in lig]
            cols = [BUCKET_COLORS.get(b, GREY) for b in bl]
            cnt = Counter(bl)
            leg = [(f"{b} (n={cnt.get(b, 0):,})", BUCKET_COLORS[b])
                   for b in BUCKET_ORDER if cnt.get(b)]
            leg.append(("not in this split", GREY))
            rows.append((name, cols, leg,
                         [BUCKET_COLORS[b] for b in BUCKET_ORDER if cnt.get(b)]))
            summary.append((f"ligand_{key}_sampled_" + "_".join(
                f"{b}:{cnt.get(b, 0)}" for b in BUCKET_ORDER), ""))

        figure(embs, var, rows, HERE / "figures" / "ligand_embedding.png",
               f"Ligand chemical space: {len(lig):,} sampled ligands, ECFP4 fingerprints",
               "Local neighbourhoods only. Distance between blobs, blob shape and point density "
               "carry no meaning (Chari & Pachter 2023). The quantitative evidence is the "
               "nearest-neighbour similarity in 05c_leakage_check.py. The 10 largest sphere "
               "clusters are kept whole in the sample, so density is not population "
               "density. Axes are clipped to the 0.5-99.5 percentile.")
        write_coords(SPLITS / "embedding_ligand.tsv",
                     ["inchikey_curated", "sphere_cluster", "scaffold_id",
                      "pca1", "pca2", "tsne1", "tsne2", "umap1", "umap2",
                      "random", "cold_drug", "cold_drug_cluster"],
                     [[r[0], r[2], r[3],
                       f"{pcs[i, 0]:.4f}", f"{pcs[i, 1]:.4f}",
                       f"{tsne[i, 0]:.4f}", f"{tsne[i, 1]:.4f}",
                       f"{um[i, 0]:.4f}", f"{um[i, 1]:.4f}",
                       maps["lig_random"].get(r[0], ""),
                       maps["lig_cold"].get(r[0], ""),
                       maps["lig_cluster"].get(r[0], "")]
                      for i, r in enumerate(lig)])
        summary += [("ligand_n", len(lig)), ("ligand_pc1_var", f"{var[0]:.4f}"),
                    ("ligand_pc2_var", f"{var[1]:.4f}"),
                    ("ligand_pc1_50_var", f"{var.sum():.4f}"),
                    ("ligand_tsne_perplexity", f"{perp:.1f}"),
                    ("ligand_tsne_metric", "precomputed Tanimoto ECFP4"),
                    ("ligand_umap_metric", "jaccard"),
                    ("ligand_umap_n_neighbors", 30), ("ligand_umap_min_dist", 0.3)]

    # ------------------------------------------------------------- 단백질
    if "protein" not in args.skip:
        log("단백질 특징")
        prot = read_proteins(args.proteins, args.protein_sample)
        seqs = read_fasta(args.fasta)
        prot = [r for r in prot if r[0] in seqs]
        Xp = protein_features([seqs[r[0]] for r in prot])
        log("단백질 PCA")
        pcs, var = run_pca(Xp, 50)
        log("단백질 t-SNE (50 PC, euclidean)")
        tsne, perp = run_tsne(X=pcs)
        log("단백질 UMAP (50 PC, euclidean)")
        um = run_umap(pcs, metric="euclidean", n_neighbors=15, min_dist=0.1)
        embs = {"pca": pcs[:, :2], "tsne": tsne, "umap": um}

        cl_colors, big, counts = cluster_palette([r[2] for r in prot], top=10)
        cl_legend = [(f"cluster_30 {c[:18]} (n={counts[c]:,})", OKABE[i % len(OKABE)])
                     for i, c in enumerate(big)]
        cl_legend.append(("other clusters", GREY))
        rows = [("MMseqs2 30% cluster", cl_colors, cl_legend,
                 [OKABE[i % len(OKABE)] for i in range(len(big))])]
        for name, key in (("random split", "prot_random"),
                          ("cold_target_cluster split", "prot_cluster")):
            bl = [maps[key].get(r[0], "") for r in prot]
            cols = [BUCKET_COLORS.get(b, GREY) for b in bl]
            cnt = Counter(bl)
            leg = [(f"{b} (n={cnt.get(b, 0):,})", BUCKET_COLORS[b])
                   for b in BUCKET_ORDER if cnt.get(b)]
            leg.append(("not in this split", GREY))
            rows.append((name, cols, leg,
                         [BUCKET_COLORS[b] for b in BUCKET_ORDER if cnt.get(b)]))

        figure(embs, var, rows, HERE / "figures" / "protein_embedding.png",
               f"Protein sequence space: {len(prot):,} unique sequences, 3-mer composition",
               "Coordinates come from 3-mer composition; the cluster labels come from MMseqs2 "
               "identity, a different measure. Distance between blobs carries no meaning. "
               "Axes are clipped to the 0.5-99.5 percentile.")
        write_coords(SPLITS / "embedding_protein.tsv",
                     ["protein_id", "cluster_30", "seq_len", "target_name_example",
                      "pca1", "pca2", "tsne1", "tsne2", "umap1", "umap2",
                      "random", "cold_target", "cold_target_cluster"],
                     [[r[0], r[2], r[1], r[3],
                       f"{pcs[i, 0]:.4f}", f"{pcs[i, 1]:.4f}",
                       f"{tsne[i, 0]:.4f}", f"{tsne[i, 1]:.4f}",
                       f"{um[i, 0]:.4f}", f"{um[i, 1]:.4f}",
                       maps["prot_random"].get(r[0], ""),
                       maps["prot_cold"].get(r[0], ""),
                       maps["prot_cluster"].get(r[0], "")]
                      for i, r in enumerate(prot)])
        summary += [("protein_n", len(prot)), ("protein_pc1_var", f"{var[0]:.4f}"),
                    ("protein_pc2_var", f"{var[1]:.4f}"),
                    ("protein_pc1_50_var", f"{var.sum():.4f}"),
                    ("protein_tsne_perplexity", f"{perp:.1f}"),
                    ("protein_feature", "3-mer composition, L1 per seq, z-scored"),
                    ("protein_umap_n_neighbors", 15), ("protein_umap_min_dist", 0.1)]

    out = HERE / "out" / "embedding_summary.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["item", "value"])
        w.writerows(summary)
    log(f"요약: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
