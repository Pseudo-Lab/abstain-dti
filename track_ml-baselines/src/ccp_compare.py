#!/usr/bin/env python3
"""조건부 conformal 네 가지를 우리 신규성 바구니와 같은 test 에서 견줍니다.

    python src/ccp_compare.py --split cold_drug --seed 42 --alpha 0.1

이것은 재현이 아니라 이식입니다
-------------------------------
원 논문 (Rakhshaninejad et al., arXiv:2505.18890v1) 은 **회귀**입니다. nonconformity
score 가 절대 잔차 `|y - f(x)|` 이고 구간이 `f(x) ± qhat` 입니다 (Eq. 1, 4). 우리는 이진
분류이고 LAC 집합 `{y : 1 - p(y) <= qhat}` 을 씁니다. 그러므로 논문의 수치를 재현할 수
없고, 재현하려 들지도 않습니다.

**옮기는 것은 cal 을 묶는 규칙뿐입니다.** 모델도, score 도, test 행도, alpha 도 전부
같게 두고 "어느 cal 부분집합에서 qhat 을 긋는가" 만 바꿉니다. 그래야 차이가 묶는 규칙
때문이라고 말할 수 있습니다.

논문에 적힌 값
--------------
    CCP-NN      이웃 20 개. 약물 쪽과 단백질 쪽을 따로 고르고 **교집합**을 지역 집합으로
                씁니다 (3.4.5 절). 약물 유사도는 Morgan r=2 1024 비트의 Tanimoto 입니다.
    CCP-FC      cal 을 두 쪽으로 가릅니다. 비율이 gamma 이고 큰 쪽이 군집용입니다
                (3.4.3, 3.4.4 절). k-means 를 약물과 단백질에 따로 돌립니다.
                n_clusters 는 {1, 5, 10, ..., 50} 열한 값, gamma 는 {0.25, 0.5, 0.75}
                세 값, 합쳐 서른세 설정을 MACG 평균으로 고릅니다 (Eq. 7).
    분위수      점수를 오름차순으로 놓고 `ceil((1 - alpha) * (n + 1))` 번째입니다 (Eq. 3).
    결합        둘 다 cal 에 있으면 두 쪽 점수를 **합집합**으로 모읍니다 (Eq. 10).
                한쪽만 있으면 그쪽, 둘 다 없으면 전역 임계값입니다.
    MACG        부분군마다 |coverage - (1 - alpha)| 를 내서 평균합니다 (Eq. 14, 15).

논문에 없어서 우리가 정한 것
----------------------------
아래는 전부 **논문이 말하지 않은 것**이고, 여기서 정한 값입니다. 바꾸면 결과가 바뀝니다.

    test 점의 군집 배정    가장 가까운 centroid. k-means 라 함의되지만 명시는 없습니다.
    k-means 씨앗과 초기화  seed 0, `n_init=10`. 논문에 없습니다.
    피처 척도 맞추기       안 합니다. 지문은 0/1 이고 조성은 이미 비율입니다.
    최소 군집 크기         없습니다. 논문도 적지 않았습니다. 대신 군집별 n 을 기록합니다.
    단백질 유사도          420 차원 조성 벡터의 코사인. 논문은 "binary feature profiles"
                           라고만 적고 거리를 적지 않았습니다.
    약물 지문              모델이 쓴 것과 같은 ECFP4 2048 비트, 입체 켬. 논문은 1024 비트에
                           입체를 적지 않았습니다. 모델과 같은 표현을 쓰는 쪽이 통제가
                           깔끔해서 이렇게 했습니다.
    CCP-NN 의 빈 교집합    논문에 처리가 없습니다. 여기서는 전역 임계값으로 되돌리고
                           되돌린 비율을 보고합니다.

고르기를 test 에서 하지 않습니다
--------------------------------
논문의 Eq. 7 은 MACG 로 설정을 고르는데, 4 절과 그림 7 은 그 MACG 를 "in the test set"
에서 쟀다고 적습니다. 그대로 하면 낙관 편향이 들어갑니다. 여기서는 cal 을 두 쪽으로
가릅니다. 80 % 가 `cal_fit`, 20 % 가 `cal_tune` 입니다. **방법 전부가 `cal_fit` 하나만
씁니다.** CCP-FC 의 서른세 설정은 `cal_tune` 의 MACG 로 고릅니다. 전역 임계값도 우리
신규성 바구니도 같은 `cal_fit` 에서 긋습니다. 그래야 cal 크기가 달라서 생기는 차이가
섞이지 않습니다.

비교를 위해 **test 에서 골랐다면 나왔을 값도 따로** 적어 편향의 크기를 보이게 합니다.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from bisect import bisect_right
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BM = ROOT.parent / "track_curation" / "benchmark"

N_CLUSTER_GRID = [1, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50]
GAMMA_GRID = [0.25, 0.5, 0.75]
NN_K = 20


# ------------------------------------------------------------------ conformal

def lac_qhat(scores: np.ndarray, alpha: float) -> float | None:
    """Eq. 3. 오름차순 점수의 ceil((1-alpha)(n+1)) 번째. 모자라면 None."""
    n = scores.size
    if n == 0:
        return None
    rank = math.ceil((1.0 - alpha) * (n + 1))
    if rank > n:
        return None          # n 이 작아 그 분위수를 못 긋습니다.
    return float(np.partition(scores, rank - 1)[rank - 1])


def lac_sets(y: np.ndarray, p1: np.ndarray, qhat: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """집합 {y : 1 - p(y) <= qhat}. (덮음, 답함, 틀림) 을 행마다 돌려줍니다."""
    in0 = (1.0 - (1.0 - p1)) <= qhat        # 라벨 0 의 점수는 1 - (1 - p1) = p1
    in1 = (1.0 - p1) <= qhat
    size = in0.astype(np.int8) + in1.astype(np.int8)
    covered = np.where(y == 1, in1, in0)
    answered = size == 1
    # 집합이 하나일 때 그 라벨은 in1 이면 1, 아니면 0 입니다.
    picked = np.where(in1, 1, 0)
    wrong = answered & (picked != y)
    return covered, answered, wrong


def macg(group: np.ndarray, covered: np.ndarray, alpha: float,
         min_n: int = 1) -> tuple[float, int]:
    """Eq. 14, 15. 부분군마다 |coverage - (1-alpha)| 를 내서 평균합니다."""
    target = 1.0 - alpha
    out = []
    for g in np.unique(group):
        m = group == g
        if m.sum() < min_n:
            continue
        out.append(abs(covered[m].mean() - target))
    return (float(np.mean(out)) if out else float("nan")), len(out)


# ------------------------------------------------------------------ 유사도

def tanimoto_topk(query: np.ndarray, ref: np.ndarray, k: int,
                  chunk: int = 2000, drop_self: bool = False) -> np.ndarray:
    """0/1 지문에서 query 행마다 ref 의 가장 닮은 k 개 색인을 돌려줍니다."""
    q = query.astype(np.float32)
    r = ref.astype(np.float32)
    nq = q.sum(1)
    nr = r.sum(1)
    out = np.empty((q.shape[0], k), dtype=np.int32)
    for i in range(0, q.shape[0], chunk):
        sl = slice(i, min(i + chunk, q.shape[0]))
        inter = q[sl] @ r.T
        union = nq[sl, None] + nr[None, :] - inter
        sim = np.where(union > 0, inter / np.maximum(union, 1e-9), 0.0)
        if drop_self:
            np.fill_diagonal(sim[:, sl], -1.0)
        kk = min(k, sim.shape[1])
        part = np.argpartition(-sim, kk - 1, axis=1)[:, :kk]
        ordr = np.take_along_axis(sim, part, 1).argsort(1)[:, ::-1]
        sel = np.take_along_axis(part, ordr, 1)
        out[sl, :kk] = sel
        if kk < k:
            out[sl, kk:] = sel[:, -1:]
    return out


def cosine_topk(query: np.ndarray, ref: np.ndarray, k: int) -> np.ndarray:
    q = query.astype(np.float32)
    r = ref.astype(np.float32)
    q = q / np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-9)
    r = r / np.maximum(np.linalg.norm(r, axis=1, keepdims=True), 1e-9)
    sim = q @ r.T
    kk = min(k, sim.shape[1])
    part = np.argpartition(-sim, kk - 1, axis=1)[:, :kk]
    ordr = np.take_along_axis(sim, part, 1).argsort(1)[:, ::-1]
    sel = np.take_along_axis(part, ordr, 1)
    if kk < k:
        sel = np.hstack([sel, np.repeat(sel[:, -1:], k - kk, axis=1)])
    return sel


# ------------------------------------------------------------------ 자료 읽기

def load_all(split: str, seed: int) -> dict:
    raw = ROOT / "results" / "raw" / f"A_{split}_{seed}.csv"
    if not raw.is_file():
        sys.exit(f"{raw} 가 없습니다. 먼저 src/train.py 를 돌리십시오.")

    qid, part, y, p1 = [], [], [], []
    with raw.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            qid.append(r["query_id"]); part.append(r["part"])
            y.append(int(r["y"])); p1.append(float(r["p1"]))
    qid = np.array(qid); part = np.array(part)
    y = np.array(y, dtype=np.int8); p1 = np.array(p1, dtype=np.float64)
    print(f"원시 예측 {len(qid):,} 행", flush=True)

    drug_of, prot_of = {}, {}
    with (BM / "data/all/splits/pairs_08.tsv").open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            drug_of[r["query_id"]] = r["inchikey_curated"]
            prot_of[r["query_id"]] = r["protein_id"]
    print(f"쌍 메타 {len(drug_of):,} 행", flush=True)

    index = json.loads((ROOT / "cache" / "index.json").read_text(encoding="utf-8"))
    rows = np.array([index[q] for q in qid], dtype=np.int64)

    nov = {}
    with (BM / "out/novelty_per_entity_08.tsv").open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["axis"] == "ligand" and r["split"] == split:
                nov[r["entity_id"]] = float(r["max_sim_to_train"])

    return {"qid": qid, "part": part, "y": y, "p1": p1, "feat_row": rows,
            "drug": np.array([drug_of[q] for q in qid]),
            "prot": np.array([prot_of[q] for q in qid]),
            "nov": np.array([nov.get(drug_of[q], np.nan) for q in qid])}


# ------------------------------------------------------------------ 방법들

def m_global(cal_s, alpha, n_test):
    q = lac_qhat(cal_s, alpha)
    return np.full(n_test, q), 0.0


def m_novelty_bucket(cal_s, cal_nov, test_nov, alpha, edges):
    """우리 방식. train 최대 Tanimoto 를 분위수로 가른 구간마다 qhat 을 긋습니다."""
    g_cal = np.array([bisect_right(edges, v) for v in cal_nov])
    g_te = np.array([bisect_right(edges, v) for v in test_nov])
    gq = lac_qhat(cal_s, alpha)
    out = np.full(test_nov.size, gq)
    fell = 0
    for b in np.unique(g_te):
        q = lac_qhat(cal_s[g_cal == b], alpha)
        if q is None:
            fell += int((g_te == b).sum())
        else:
            out[g_te == b] = q
    return out, fell / test_nov.size


def _combine(cal_s, key_d_cal, key_t_cal, key_d_te, key_t_te, alpha):
    """Eq. 6 과 Eq. 10 의 네 갈래. 둘 다 있으면 합집합입니다."""
    gq = lac_qhat(cal_s, alpha)
    by_d, by_t = {}, {}
    for i, k in enumerate(key_d_cal):
        by_d.setdefault(k, []).append(i)
    for i, k in enumerate(key_t_cal):
        by_t.setdefault(k, []).append(i)
    by_d = {k: np.array(v) for k, v in by_d.items()}
    by_t = {k: np.array(v) for k, v in by_t.items()}

    cache, out, fell = {}, np.full(len(key_d_te), gq), 0
    for i, (kd, kt) in enumerate(zip(key_d_te, key_t_te)):
        ck = (kd, kt)
        if ck not in cache:
            hd, ht = by_d.get(kd), by_t.get(kt)
            if hd is not None and ht is not None:
                idx = np.union1d(hd, ht)
            elif hd is not None:
                idx = hd
            elif ht is not None:
                idx = ht
            else:
                idx = None
            q = None if idx is None else lac_qhat(cal_s[idx], alpha)
            cache[ck] = q
        q = cache[ck]
        if q is None:
            fell += 1
        else:
            out[i] = q
    return out, fell / len(key_d_te)


def m_gcp(cal_s, d, t, alpha, cal_m, te_m):
    """Mondrian. 약물과 단백질 자체가 군입니다 (Eq. 6)."""
    return _combine(cal_s, d[cal_m], t[cal_m], d[te_m], t[te_m], alpha)


def m_ccp_nn(cal_s, alpha, cal_d, cal_t, te_d, te_t,
             top_d, top_t, intersect=True):
    """3.4.5 절. test 점마다 유사 cal 약물 20 x 단백질 20 의 교집합입니다."""
    gq = lac_qhat(cal_s, alpha)
    by_d = {}
    for i, k in enumerate(cal_d):
        by_d.setdefault(k, []).append(i)
    by_d = {k: np.array(v) for k, v in by_d.items()}
    by_t = {}
    for i, k in enumerate(cal_t):
        by_t.setdefault(k, []).append(i)
    by_t = {k: np.array(v) for k, v in by_t.items()}

    out = np.full(len(te_d), gq)
    fell = empty = 0
    sizes = np.zeros(len(te_d), dtype=np.int32)
    for i in range(len(te_d)):
        dd = [by_d[k] for k in top_d[i] if k in by_d]
        tt = [by_t[k] for k in top_t[i] if k in by_t]
        if not dd or not tt:
            fell += 1; empty += 1; continue
        a = np.unique(np.concatenate(dd))
        b = np.unique(np.concatenate(tt))
        idx = np.intersect1d(a, b, assume_unique=True) if intersect else np.union1d(a, b)
        sizes[i] = idx.size
        if idx.size == 0:
            empty += 1
        q = lac_qhat(cal_s[idx], alpha)
        if q is None:
            fell += 1
        else:
            out[i] = q
    return out, fell / len(te_d), empty / len(te_d), sizes


def fit_kmeans(X: np.ndarray, k: int, seed: int = 0):
    """(라벨, 배정 함수) 를 돌려줍니다. k <= 1 이면 한 군입니다."""
    if k <= 1 or X.shape[0] <= k:
        return (np.zeros(X.shape[0], dtype=np.int32),
                lambda Z: np.zeros(Z.shape[0], dtype=np.int32))
    from sklearn.cluster import KMeans
    km = KMeans(n_clusters=k, n_init=10, random_state=seed).fit(X)
    # test 점은 가장 가까운 centroid 로 갑니다. 논문에 없는 우리 결정입니다.
    return (km.labels_.astype(np.int32),
            lambda Z: km.predict(Z).astype(np.int32))


def m_ccp_fc(cal_s, alpha, k, gamma, seed,
             cal_d, cal_t, targets,
             drug_feat, prot_feat, drug_pos, prot_pos):
    """3.4.4 절. cal 을 gamma 로 갈라 한쪽에서 군집하고 다른 쪽에서 분위수를 냅니다."""
    n = cal_s.size
    rng = np.random.default_rng(seed)
    perm = rng.permutation(n)
    n_clu = int(round(gamma * n))
    clu_i, qnt_i = perm[:n_clu], perm[n_clu:]
    if qnt_i.size == 0 or clu_i.size == 0:
        return None

    # 군집은 군집용 쪽에 나온 개체로만 학습합니다.
    du = np.unique(cal_d[clu_i])
    tu = np.unique(cal_t[clu_i])
    if du.size == 0 or tu.size == 0:
        return None
    dl, d_assign = fit_kmeans(drug_feat[[drug_pos[x] for x in du]], k, seed)
    tl, t_assign = fit_kmeans(prot_feat[[prot_pos[x] for x in tu]], k, seed)
    dmap = dict(zip(du.tolist(), dl.tolist()))
    tmap = dict(zip(tu.tolist(), tl.tolist()))

    def clu_of_drug(keys):
        miss = [x for x in set(keys) - set(dmap) ]
        if miss:
            lab = d_assign(drug_feat[[drug_pos[x] for x in miss]])
            dmap.update(dict(zip(miss, lab.tolist())))
        return [dmap[x] for x in keys]

    def clu_of_prot(keys):
        miss = [x for x in set(keys) - set(tmap)]
        if miss:
            lab = t_assign(prot_feat[[prot_pos[x] for x in miss]])
            tmap.update(dict(zip(miss, lab.tolist())))
        return [tmap[x] for x in keys]

    kd_cal = np.array([f"d{c}" for c in clu_of_drug(cal_d[qnt_i].tolist())])
    kt_cal = np.array([f"t{c}" for c in clu_of_prot(cal_t[qnt_i].tolist())])
    # 군집은 한 번만 학습하고 대상마다 임계값만 다시 붙입니다. 대상이 둘이라고
    # k-means 를 두 번 돌리면 시간이 배로 듭니다.
    out = []
    for td_, tt_ in targets:
        kd = np.array([f"d{c}" for c in clu_of_drug(td_.tolist())])
        kt = np.array([f"t{c}" for c in clu_of_prot(tt_.tolist())])
        out.append(_combine(cal_s[qnt_i], kd_cal, kt_cal, kd, kt, alpha))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--split", default="cold_drug")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--alpha", type=float, default=0.1)
    ap.add_argument("--tune-frac", type=float, default=0.2,
                    help="cal 에서 설정 고르기에만 쓸 비율. test 에서 고르지 않으려는 것입니다")
    ap.add_argument("--nn-test-cap", type=int, default=0,
                    help="CCP-NN 을 돌릴 test 행 수 상한. 0 이면 전수")
    ap.add_argument("--k-grid", default=",".join(str(x) for x in N_CLUSTER_GRID),
                    help="CCP-FC 의 n_clusters 격자. 기본값이 논문의 열한 값입니다")
    ap.add_argument("--gamma-grid", default=",".join(str(x) for x in GAMMA_GRID))
    ap.add_argument("--skip-nn", action="store_true", help="CCP-NN 을 건너뜁니다")
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()
    k_grid = [int(x) for x in args.k_grid.split(",") if x]
    gamma_grid = [float(x) for x in args.gamma_grid.split(",") if x]
    if args.out is None:
        args.out = ROOT / "results" / f"A_ccp_compare_{args.split}_{args.seed}.csv"

    D = load_all(args.split, args.seed)
    a = args.alpha
    cal_m = np.where(D["part"] == "cal")[0]
    te_m = np.where(D["part"] == "test")[0]

    # cal 을 fit 쪽과 tune 쪽으로 가릅니다. 모든 방법이 fit 쪽만 씁니다.
    rng = np.random.default_rng(args.seed)
    perm = rng.permutation(cal_m.size)
    n_tune = int(round(args.tune_frac * cal_m.size))
    tune_i = cal_m[perm[:n_tune]]
    fit_i = cal_m[perm[n_tune:]]
    print(f"cal {cal_m.size:,} = fit {fit_i.size:,} + tune {tune_i.size:,} · "
          f"test {te_m.size:,} · alpha {a}", flush=True)

    y, p1 = D["y"], D["p1"]
    def score(ix):
        return np.where(y[ix] == 1, 1.0 - p1[ix], p1[ix])
    cal_s = score(fit_i)
    y_te, p_te = y[te_m], p1[te_m]

    bj = json.loads((ROOT / "results" / "buckets.json").read_text(encoding="utf-8"))
    edges = bj["splits"][args.split]["edges"]
    nov_te = D["nov"][te_m]
    g_te = np.array([bisect_right(edges, v) for v in nov_te])

    # 개체별 피처 행. 개체 하나에 피처가 하나이므로 첫 등장 행을 씁니다.
    drug_pos, prot_pos = {}, {}
    for i in range(D["qid"].size):
        drug_pos.setdefault(D["drug"][i], D["feat_row"][i])
        prot_pos.setdefault(D["prot"][i], D["feat_row"][i])
    drug_feat = np.load(ROOT / "cache" / "ligand_morgan_chiral.npy", mmap_mode="r")
    prot_feat = np.load(ROOT / "cache" / "protein_composition.npy", mmap_mode="r")

    results = []

    def record(name, qh, fallback, note=""):
        cov, ans, wrong = lac_sets(y_te, p_te, np.asarray(qh, dtype=np.float64))
        worst = min(cov[g_te == b].mean() for b in np.unique(g_te))
        mb, nb = macg(g_te, cov, a)
        md, nd = macg(D["drug"][te_m], cov, a, min_n=5)
        mp, npro = macg(D["prot"][te_m], cov, a, min_n=5)
        results.append({
            "method": name, "coverage": round(float(cov.mean()), 4),
            "answered_rate": round(float(ans.mean()), 4),
            "risk": round(float(wrong.sum() / max(ans.sum(), 1)), 4),
            "worst_bucket_coverage": round(float(worst), 4),
            "macg_bucket": round(mb, 4), "n_bucket": nb,
            "macg_drug": round(md, 4), "n_drug": nd,
            "macg_protein": round(mp, 4), "n_protein": npro,
            "fallback_rate": round(float(fallback), 4), "note": note,
        })
        print(f"  {name:24s} cov {cov.mean():.4f} 답함 {ans.mean():.4f} "
              f"최저구간 {worst:.4f} MACG구간 {mb:.4f} 되돌림 {fallback:.3f}", flush=True)

    print("\n== 기준 ==", flush=True)
    record("global", *m_global(cal_s, a, te_m.size))
    record("novelty_bucket", *m_novelty_bucket(cal_s, D["nov"][fit_i], nov_te, a, edges))

    print("\n== GCP (개체 자체가 군, Eq. 6) ==", flush=True)
    record("gcp", *m_gcp(cal_s, D["drug"], D["prot"], a, fit_i, te_m))

    # ---------------------------------------------------------- CCP-FC
    print("\n== CCP-FC (설정 33 개를 cal_tune 의 MACG 로 고릅니다) ==", flush=True)
    y_tu, p_tu = y[tune_i], p1[tune_i]
    nov_tu = D["nov"][tune_i]
    g_tu = np.array([bisect_right(edges, v) for v in nov_tu])
    best, best_macg, best_qh = None, float("inf"), None
    te_best, te_best_macg, te_best_qh = None, float("inf"), None
    for k in k_grid:
        for gmm in gamma_grid:
            r = m_ccp_fc(cal_s, a, k, gmm, args.seed,
                         D["drug"][fit_i], D["prot"][fit_i],
                         [(D["drug"][tune_i], D["prot"][tune_i]),
                          (D["drug"][te_m], D["prot"][te_m])],
                         drug_feat, prot_feat, drug_pos, prot_pos)
            if r is None:
                continue
            (qh_tu, _), (qh_te, fell_te) = r
            cov, _, _ = lac_sets(y_tu, p_tu, qh_tu)
            md, _ = macg(D["drug"][tune_i], cov, a, min_n=5)
            mp, _ = macg(D["prot"][tune_i], cov, a, min_n=5)
            avg = (md + mp) / 2
            if avg < best_macg:
                best_macg, best = avg, (k, gmm)
                best_qh = (qh_te, fell_te)
            # 같은 설정을 test 에서 골랐다면 어땠을지도 잽니다 (편향 크기 보이기).
            cov2, _, _ = lac_sets(y_te, p_te, qh_te)
            md2, _ = macg(D["drug"][te_m], cov2, a, min_n=5)
            mp2, _ = macg(D["prot"][te_m], cov2, a, min_n=5)
            if (md2 + mp2) / 2 < te_best_macg:
                te_best_macg, te_best = (md2 + mp2) / 2, (k, gmm)
                te_best_qh = (qh_te, fell_te)
            print(f"    k={k:<3d} gamma={gmm}  tune MACG {avg:.4f}  "
                  f"test MACG {(md2 + mp2) / 2:.4f}", flush=True)
    print(f"  고른 설정 (cal_tune): k={best[0]} gamma={best[1]}  MACG {best_macg:.4f}", flush=True)
    print(f"  test 에서 골랐다면:   k={te_best[0]} gamma={te_best[1]}  MACG {te_best_macg:.4f}",
          flush=True)
    record("ccp_fc", best_qh[0], best_qh[1],
           f"k={best[0]} gamma={best[1]}, cal_tune 에서 고름")
    if te_best != best:
        record("ccp_fc_test_selected", te_best_qh[0], te_best_qh[1],
               f"k={te_best[0]} gamma={te_best[1]}, test 에서 고름. 낙관 편향")

    # ---------------------------------------------------------- CCP-NN
    if args.skip_nn:
        print("\nCCP-NN 건너뜀", flush=True)
        _write(results, args.out)
        return
    print("\n== CCP-NN (이웃 20 x 20) ==", flush=True)
    sel = te_m if args.nn_test_cap <= 0 else te_m[:args.nn_test_cap]
    cal_du = np.unique(D["drug"][fit_i])
    cal_tu2 = np.unique(D["prot"][fit_i])
    te_du = np.unique(D["drug"][sel])
    te_tu = np.unique(D["prot"][sel])
    print(f"  cal 약물 {cal_du.size:,} · test 약물 {te_du.size:,} · "
          f"cal 단백질 {cal_tu2.size:,} · test 단백질 {te_tu.size:,}", flush=True)

    dq = np.asarray(drug_feat[[drug_pos[x] for x in te_du]])
    dr = np.asarray(drug_feat[[drug_pos[x] for x in cal_du]])
    print("  약물 Tanimoto 상위 20 계산 중", flush=True)
    td = tanimoto_topk(dq, dr, NN_K)
    pq = np.asarray(prot_feat[[prot_pos[x] for x in te_tu]])
    pr = np.asarray(prot_feat[[prot_pos[x] for x in cal_tu2]])
    tp = cosine_topk(pq, pr, NN_K)
    print("  단백질 코사인 상위 20 계산 끝", flush=True)

    dpos = {k: i for i, k in enumerate(te_du)}
    ppos = {k: i for i, k in enumerate(te_tu)}
    top_d = [cal_du[td[dpos[k]]] for k in D["drug"][sel]]
    top_t = [cal_tu2[tp[ppos[k]]] for k in D["prot"][sel]]

    for mode, inter in (("ccp_nn", True), ("ccp_nn_union", False)):
        qh, fell, empty, sizes = m_ccp_nn(
            cal_s, a, D["drug"][fit_i], D["prot"][fit_i],
            D["drug"][sel], D["prot"][sel], top_d, top_t, intersect=inter)
        nz = sizes[sizes > 0]
        note = (f"지역 집합 중앙값 {int(np.median(nz)) if nz.size else 0}, "
                f"빈 비율 {empty:.3f}")
        if sel.size != te_m.size:
            note += f", test {sel.size:,} 행만"
        if sel.size == te_m.size:
            record(mode, qh, fell, note)
        else:
            print(f"  {mode}: {note}", flush=True)

    _write(results, args.out)


def _write(results, out: Path) -> None:
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(results[0].keys()), lineterminator="\n")
        w.writeheader()
        for r in results:
            w.writerow(r)
    print(f"\n적음: {out} ({out.stat().st_size:,} B)", flush=True)


if __name__ == "__main__":
    main()
