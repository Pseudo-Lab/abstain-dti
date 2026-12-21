#!/usr/bin/env python
"""2 차원 지도가 묶음 방법과 얼마나 맞는지 잽니다. 그리고 한 가지를 고칩니다.

왜: 묶음 방법을 바꾸면 색이 바뀌지만 점의 자리는 그대로입니다. 자리는 지문
거리에서만 나오고 묶음 이름표와 무관하기 때문입니다. 이것은 설계대로입니다.
같은 지도에 색만 바꿔야 방법끼리 견줄 수 있습니다.

그런데 한 방법만 예외입니다. `umap_hdbscan` 은 묶음을 UMAP 좌표에서 만듭니다.
05g 는 자기 UMAP 을 새로 돌려 썼고 (precomputed, n_neighbors 15, min_dist 0.1,
seed 0), 브라우저가 그리는 UMAP 은 05d 의 것입니다 (jaccard, n_neighbors 30,
min_dist 0.3, seed 42). 배치가 달라서 이름표가 지도와 어긋났습니다.

하는 일
    1. 방법마다 "자리 일치도" 를 잽니다. 점의 가장 가까운 이웃 k 개 중 같은
       묶음인 것의 비율입니다. UMAP 과 t-SNE 둘 다 잽니다.
    2. `umap_hdbscan` 을 브라우저가 그리는 좌표에서 다시 만듭니다. 그리고
       browser_ligands.json 을 고쳐 씁니다.

내는 것
    embedding_agreement.tsv       방법 한 줄
    browser_ligands.json 갱신     umap_hdbscan 묶음과 분할
"""

import argparse
import collections
import csv
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
JSON = HERE.parent.parent / "docs" / "literature" / "data" / "browser_ligands.json"
OUT = HERE / "data" / "all" / "embedding_agreement.tsv"
FRACTIONS = (0.70, 0.15, 0.15)


def purity(co, lab, k=10):
    """점마다 가까운 이웃 k 개 중 같은 묶음인 비율. 홑 묶음은 따로 셉니다."""
    from scipy.spatial import cKDTree

    tree = cKDTree(co)
    _, idx = tree.query(co, k=k + 1)
    idx = idx[:, 1:]
    same = (lab[idx] == lab[:, None]).mean(axis=1)
    size = collections.Counter(lab.tolist())
    multi = np.array([size[int(x)] > 1 for x in lab])
    return {
        "purity_all": float(same.mean()),
        "purity_multi": float(same[multi].mean()) if multi.any() else float("nan"),
        "n_multi": int(multi.sum()),
    }


def split_by_cluster(lab, seed=0):
    rng = np.random.default_rng(seed)
    n = lab.size
    ids = np.unique(lab)
    rng.shuffle(ids)
    want_tr = FRACTIONS[0] * n
    want_cal = (FRACTIONS[0] + FRACTIONS[1]) * n
    out = np.empty(n, dtype=object)
    run = 0
    for c in ids:
        m = lab == c
        b = "train" if run < want_tr else ("cal" if run < want_cal else "test")
        out[m] = b
        run += int(m.sum())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--json", type=Path, default=JSON)
    ap.add_argument("--no-write", action="store_true")
    args = ap.parse_args()

    d = json.loads(args.json.read_text())
    nodes = d["nodes"]
    n = len(nodes)
    co = {kk: np.array([[nd[kk][0], nd[kk][1]] for nd in nodes], dtype=np.float64)
          for kk in ("u", "t", "p")}
    print("노드 %s 개" % f"{n:,}")

    labels = {"ours": np.array([hash(nd["sc"]) for nd in nodes], dtype=np.int64),
              "scaffold_nodes": np.array([hash(nd["sf"]) for nd in nodes], dtype=np.int64)}
    for name, arr in d["methods"].items():
        labels[name] = np.array(arr, dtype=np.int64)

    # --- umap_hdbscan 을 브라우저가 그리는 좌표에서 다시 만듭니다
    from sklearn.cluster import HDBSCAN

    lab = HDBSCAN(min_cluster_size=5).fit_predict(co["u"]).astype(np.int64)
    free = int(lab.max()) + 1 if lab.size else 0
    noise = int((lab < 0).sum())
    for i in np.flatnonzero(lab < 0):
        lab[i] = free
        free += 1
    print("umap_hdbscan 재계산: 묶음 %s 개 (잡음 %s 개를 홑 묶음으로 둠)"
          % (f"{len(np.unique(lab)):,}", f"{noise:,}"))
    old = labels["umap_hdbscan"]
    agree = (old[:, None] == old[None, :]) == (lab[:, None] == lab[None, :])
    print("  옛 이름표와 같은-묶음 관계 일치 %.2f %%" % (100 * agree.mean()))
    labels["umap_hdbscan_old"] = old
    labels["umap_hdbscan"] = lab

    order = ["ours", "sphere_040", "butina_060", "butina_040", "conncomp_040",
             "conncomp_095", "scaffold_g", "umap_hdbscan", "umap_hdbscan_old"]
    rows = []
    for name in order:
        if name not in labels:
            continue
        r = {"method": name, "n_clusters": int(len(np.unique(labels[name])))}
        for kk, nm in (("u", "umap"), ("t", "tsne"), ("p", "pca")):
            p = purity(co[kk], labels[name], args.k)
            r[nm + "_purity_all"] = round(p["purity_all"], 4)
            r[nm + "_purity_multi"] = round(p["purity_multi"], 4)
        rows.append(r)
        print("%-18s 묶음 %6d | 이웃 %d 개 중 같은 묶음 비율  UMAP %.3f  t-SNE %.3f  PCA %.3f"
              % (name, r["n_clusters"], args.k, r["umap_purity_all"],
                 r["tsne_purity_all"], r["pca_purity_all"]), flush=True)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()), delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    print("적음: %s" % OUT)

    if args.no_write:
        return 0

    d["methods"]["umap_hdbscan"] = [int(x) for x in lab]
    d["method_splits"]["umap_hdbscan"] = list(split_by_cluster(lab))
    d["method_labels"] = [
        (x if x[0] != "umap_hdbscan" else [x[0], "UMAP 좌표의 HDBSCAN", "Guo et al. 2025"])
        for x in d["method_labels"]]
    st = d["method_stats"].get("umap_hdbscan", {})
    sizes = collections.Counter(lab.tolist())
    st.update({"n_clusters": len(sizes), "largest": max(sizes.values()),
               "singletons": sum(1 for v in sizes.values() if v == 1)})
    d["method_stats"]["umap_hdbscan"] = st
    d["embedding_note"] = (
        "점의 자리는 지문 거리에서만 나옵니다. 묶음 방법을 바꿔도 자리는 그대로입니다. "
        "같은 지도에 색만 바꿔야 방법끼리 견줄 수 있기 때문입니다. 다만 umap_hdbscan 은 "
        "묶음을 UMAP 좌표에서 만드는 방법이므로, 이 페이지가 그리는 그 좌표에서 다시 "
        "만들었습니다 (05j_embedding_agreement.py).")
    args.json.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")))
    print("고쳐 적음: %s  (%.2f MB)" % (args.json, args.json.stat().st_size / 2**20))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
