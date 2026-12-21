#!/usr/bin/env python3
"""신규성 바구니마다 qhat 을 따로 긋고, 바구니별 coverage 를 잽니다.

    python src/novelty_buckets.py --split all --k 8

입력
----
    ../track_curation/benchmark/out/novelty_per_entity_08.tsv      05c_leakage_check.py
    ../track_curation/benchmark/data/all/splits/pairs_08.tsv       09b_view_08_for_05c.py
    ../track_curation/benchmark/data/all/bindingdb_all_queries_meta.tsv  (join 키)
    results/raw/A_{split}_{seed}.csv                          3 단계 산출물

출력
----
    results/A_novelty_buckets.csv    바구니별 qhat / coverage / 집합 크기 (한 행 = 분할 x alpha x 바구니 x qhat 종류)
    results/buckets.json             바구니 경계와 바구니별 qhat 의 **조회표**

`buckets.json` 은 에이전트 트랙용입니다. 질의의 신규성 s 를 구하고
`bisect_right(edges, s)` 로 바구니 번호를 얻은 뒤 그 바구니의 `bucket_qhat["0.1"]` 를
읽으면 됩니다. `global_qhat` 은 분할 전체에서 하나로 그은 값이라 비교용입니다.
`--split all` 이면 `novelty_per_entity_08.tsv` 에서 그 축의 분할 전부를 한 파일에 담습니다.
축마다 파일이 따로입니다. 리간드는 `buckets.json`, 단백질은 `buckets_protein.json` 입니다.

**이것이 흐름 B 의 핵심 그림입니다.** 신규성이 낮은 바구니로 갈수록 nonconformity score
가 커지고, 고정된 qhat 아래를 통과하는 비율이 줄어드는지를 봅니다.

바구니 경계는 **등개수** 입니다. 등간격이 아닙니다. 유사도 분포가 분할마다 많이 달라
같은 구간에 들어오는 쌍 수가 100 배 넘게 차이납니다. 그러면 분할끼리 비교가 안 됩니다.

경계는 **cal 에서** 정하고 test 에 그대로 적용합니다. test 로 경계를 정하면 test 를
두 번 쓰는 셈이라 coverage 측정이 낙관적으로 휩니다.

최소 바구니 크기
---------------
`lac_qhat` 은 `ceil((n+1)(1-alpha)) > n` 이면 최대 점수를 돌려주고 보장이 깨집니다.
풀면 `n_cal >= (1-alpha)/alpha` 이고, alpha=0.1 에서 9 입니다. 다만 9 개로는 coverage 가
보정 집합을 다시 뽑을 때마다 0.72 에서 0.99 사이로 요동칩니다. 실용 바닥은 500 입니다.
이 스크립트는 바구니가 `--min-cal` 아래면 그 바구니를 비우고 경고합니다.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from collections import defaultdict
from pathlib import Path

import numpy as np

from curves import lac_qhat, read_raw

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / "results"
BENCH = HERE.parents[1] / "track_curation/benchmark"
# 2026-12-17: 둘 다 08 평면으로 바꿨습니다.
#  - 신규성은 `novelty_per_entity_08.tsv`. 옛 기본값 `novelty_per_entity.tsv` 는 05 의
#    쌍 평면 값이라 train 집합이 달라 숫자가 다릅니다. 체인은 늘 명시로 넘기고 있었는데
#    기본값만 낡은 채였습니다.
#  - 개체 지도는 `pairs_08.tsv`. 쿼리 메타에는 `inchikey_curated` 는 있어도
#    `protein_id` 가 없어 단백질 축을 못 돌았습니다. 이 다리는 둘 다 들고 있습니다.
NOVELTY = BENCH / "out" / "novelty_per_entity_08.tsv"
META = BENCH / "data/all/splits/pairs_08.tsv"
ALPHAS = (0.05, 0.1, 0.2)


def load_novelty(path: Path, axis: str, split: str) -> dict[str, float]:
    """개체 하나당 값 하나입니다. cal 과 test 를 합칩니다. 같은 개체면 같은 값입니다."""
    out: dict[str, float] = {}
    with path.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["axis"] == axis and r["split"] == split:
                out[r["entity_id"]] = float(r["max_sim_to_train"])
    return out


def load_entity_of_query(path: Path, column: str) -> dict[str, str]:
    out = {}
    with path.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r.get(column):
                out[r["query_id"]] = r[column]
    return out


def bucket_edges(sim: np.ndarray, k: int) -> np.ndarray:
    """cal 의 신규성을 k 등분하는 경계입니다. 양 끝은 무한대라 새 값도 반드시 들어갑니다."""
    inner = np.quantile(sim, np.linspace(0.0, 1.0, k + 1)[1:-1])
    return np.concatenate([[-np.inf], np.unique(inner), [np.inf]])


def assign(sim: np.ndarray, edges: np.ndarray) -> np.ndarray:
    return np.searchsorted(edges, sim, side="right") - 1


def novelty_dist(sim: np.ndarray) -> dict:
    """신규성 분포 요약입니다. cal 과 test 가 같은 분포인지 눈으로 보려는 것입니다.

    교환 가능성은 cal 과 test 가 교환 가능하다는 가정이고, 그 가정이 분할 수준
    coverage 를 지켜 줍니다. 분위수가 어긋나 있으면 가정이 깨졌다는 뜻입니다.
    이것은 필요 조건이지 충분 조건이 아닙니다. 주변 분포 하나가 맞아도 결합 분포는
    어긋날 수 있습니다 (`cold_target` 이 신규성 KS 는 통과하면서 `kd_share` 는
    4.5 pp 어긋난 사례가 있습니다).
    """
    q = np.quantile(sim, [0.0, 0.05, 0.25, 0.5, 0.75, 0.95, 1.0])
    keys = ("min", "p5", "p25", "median", "p75", "p95", "max")
    out = {"n": int(sim.size)}
    out.update({k: round(float(v), 4) for k, v in zip(keys, q)})
    out["share_eq_1"] = round(float((sim == 1.0).mean()), 4)
    out["share_gt_09"] = round(float((sim > 0.9).mean()), 4)
    return out


def evaluate(qhat: float, y: np.ndarray, p: np.ndarray) -> dict:
    in_true = (1.0 - p) <= qhat
    in_false = p <= qhat
    size = in_true.astype(int) + in_false.astype(int)
    single = size == 1
    covered = np.where(y == 1, in_true, in_false)
    risk = (float((np.where(in_true, 1, 0)[single] != y[single]).mean())
            if single.sum() else None)
    return {
        "empirical_coverage": round(float(covered.mean()), 6),
        "answered_rate": round(float(single.mean()), 6),
        "risk": round(risk, 6) if risk is not None else None,
        "n_both": int((size == 2).sum()),
        "n_empty_set": int((size == 0).sum()),
    }


def run_one(args, split: str, out_lines: list[str]) -> tuple[list[dict], list[float]] | None:
    """분할 하나의 바구니 행과 경계를 돌려줍니다. 입력이 없거나 join 이 비면 None 입니다."""
    raw = RESULTS / "raw" / f"A_{split}_{args.seed}.csv"
    if not raw.exists():
        out_lines.append(f"[건너뜀] {split}: {raw.name} 이 없습니다")
        return None

    column = args.entity_column or (
        "inchikey_curated" if args.axis == "ligand" else "protein_id")
    novelty = load_novelty(args.novelty, args.axis, split)
    if not novelty:
        out_lines.append(f"[건너뜀] {split}: {args.novelty.name} 에 {args.axis} 행이 없습니다")
        return None
    entity_of = load_entity_of_query(args.meta, column)

    per_query: dict[str, list[tuple[str, int, float]]] = defaultdict(list)
    with raw.open(encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            per_query[r["part"]].append((r["query_id"], int(r["y"]), float(r["p1"])))

    joined = {}
    for part in ("cal", "test"):
        rows = [(q, y, p) for q, y, p in per_query.get(part, [])
                if q in entity_of and entity_of[q] in novelty]
        joined[part] = rows
        total = len(per_query.get(part, []))
        share = f"{len(rows) / total:.1%}" if total else "-"
        out_lines.append(f"  {split} {part}: {len(rows):,} / {total:,} ({share}) 가 신규성에 붙었습니다")

    if not joined["cal"] or not joined["test"]:
        out_lines.append(
            f"[건너뜀] {split}: join 이 비었습니다. 원인은 둘 중 하나입니다. "
            f"(1) meta 에 `{column}` 열이 없습니다. 07 을 다시 돌리십시오. "
            "(2) ML raw 의 query_id 가 다른 세대입니다. 07 -> 08 다음 "
            "splits.py -> features.py -> train.py 를 다시 돌리십시오."
        )
        return None

    def arrays(part):
        qs, ys, ps = zip(*joined[part])
        sim = np.array([novelty[entity_of[q]] for q in qs])
        return np.array(ys), np.array(ps), sim

    y_cal, p_cal, sim_cal = arrays("cal")
    y_test, p_test, sim_test = arrays("test")
    edges = bucket_edges(sim_cal, args.k)
    b_cal, b_test = assign(sim_cal, edges), assign(sim_test, edges)

    rows: list[dict] = []
    for alpha in ALPHAS:
        q_global = lac_qhat(y_cal, p_cal, alpha)
        for b in range(len(edges) - 1):
            m_cal, m_test = b_cal == b, b_test == b
            n_cal, n_test = int(m_cal.sum()), int(m_test.sum())
            if n_cal < args.min_cal or n_test == 0:
                out_lines.append(f"  [skip] {split} alpha={alpha} 바구니 {b}: cal {n_cal} test {n_test}")
                continue
            q_bucket = lac_qhat(y_cal[m_cal], p_cal[m_cal], alpha)
            common = {
                "alpha": alpha, "split": split, "axis": args.axis, "bucket": b,
                "sim_lo": None if b == 0 else round(float(edges[b]), 4),
                "sim_hi": None if b == len(edges) - 2 else round(float(edges[b + 1]), 4),
                "sim_median_cal": round(float(np.median(sim_cal[m_cal])), 4),
                "n_cal": n_cal, "n_test": n_test, "target_coverage": 1 - alpha,
            }
            rows.append({**common, "qhat_kind": "bucket", "qhat": round(q_bucket, 6),
                         **evaluate(q_bucket, y_test[m_test], p_test[m_test])})
            rows.append({**common, "qhat_kind": "global", "qhat": round(q_global, 6),
                         **evaluate(q_global, y_test[m_test], p_test[m_test])})

    inner = [round(float(e), 6) for e in edges[1:-1]]
    dist = {"cal": novelty_dist(sim_cal), "test": novelty_dist(sim_test)}
    return rows, inner, dist


def build_json(per_split: dict[str, tuple[list[dict], list[float], dict]], args) -> dict:
    """에이전트 트랙이 질의 하나를 바구니로 보내고 qhat 을 찾을 수 있는 표입니다.

    쓰는 법. 질의의 신규성 s 를 구하고 `bisect_right(edges, s)` 로 바구니 번호를 얻은 뒤
    `splits[<분할>].buckets[<번호>].bucket.qhat["0.1"]` 를 읽습니다. 경계는 **cal 에서만**
    정했으므로 test 나 실제 질의가 경계를 벗어나도 양 끝 바구니가 받습니다.
    """
    out = {
        "generated": datetime.now().astimezone().strftime("%Y-%m-%d"),
        "seed": args.seed,
        "axis": args.axis,
        "k_requested": args.k,
        "min_cal": args.min_cal,
        "alphas": [str(a) for a in ALPHAS],
        "novelty_source": str(args.novelty),
        "how_to_use": (
            "bisect_right(edges, novelty) 로 바구니 번호를 얻고 buckets[번호].bucket.qhat[alpha] "
            "를 씁니다. global 은 분할 전체에서 하나로 그은 qhat 이고 비교용입니다."
        ),
        "splits": {},
    }
    for split, (rows, inner, dist) in sorted(per_split.items()):
        buckets: dict[int, dict] = {}
        for r in rows:
            e = buckets.setdefault(r["bucket"], {
                "bucket": r["bucket"],
                "sim_lo": r["sim_lo"], "sim_hi": r["sim_hi"],
                "sim_median_cal": r["sim_median_cal"],
                "n_cal": r["n_cal"], "n_test": r["n_test"],
                "bucket_qhat": {}, "global_qhat": {}, "coverage": {}, "sets": {},
            })
            a = str(r["alpha"])
            e["sets"].setdefault(a, {})[r["qhat_kind"]] = {
                "answered_rate": r["answered_rate"],
                "n_both": r["n_both"],
                "n_empty_set": r["n_empty_set"],
                "risk": r["risk"],
            }
            if r["qhat_kind"] == "bucket":
                e["bucket_qhat"][a] = r["qhat"]
                e["coverage"][a] = {
                    "bucket": r["empirical_coverage"],
                    "answered_rate": r["answered_rate"],
                }
            else:
                e["global_qhat"][a] = r["qhat"]
                e["coverage"].setdefault(a, {})["global"] = r["empirical_coverage"]
        out["splits"][split] = {
            "edges": inner,
            "novelty_distribution": dist,
            "n_buckets_reported": len(buckets),
            "buckets": [buckets[b] for b in sorted(buckets)],
        }
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--split", required=True,
                    help="분할 이름, 또는 `all` 로 배정표의 분할 전부")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--axis", default="ligand", choices=("ligand", "protein"))
    ap.add_argument("--k", type=int, default=8, help="바구니 수")
    ap.add_argument("--min-cal", type=int, default=500,
                    help="바구니당 최소 보정 쌍. 아래면 그 바구니를 보고하지 않습니다")
    ap.add_argument("--entity-column", default=None,
                    help="meta 에서 개체 id 를 읽을 열. 생략하면 리간드는 "
                         "`inchikey_curated`, 단백질은 `protein_id` 입니다. 05c 가 그 두 "
                         "이름으로 신규성을 적기 때문입니다. 쿼리 메타의 `ligand_inchikey` 는 "
                         "BindingDB 가 저장한 키라 45.4 %% 가 안 맞습니다. 쓰지 마십시오")
    ap.add_argument("--novelty", type=Path, default=NOVELTY)
    ap.add_argument("--meta", type=Path, default=META)
    # 축마다 파일을 따로 씁니다. 한 이름에 두 축을 쓰면 뒤에 돈 축이 앞의 것을 지웁니다.
    # 에이전트 트랙이 읽는 것은 `buckets.json`, 곧 리간드 축입니다.
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--json", type=Path, default=None,
                    help="바구니 경계와 바구니별 qhat 의 조회표. 에이전트 트랙이 씁니다")
    args = ap.parse_args()

    suffix = "" if args.axis == "ligand" else f"_{args.axis}"
    if args.out is None:
        args.out = RESULTS / f"A_novelty_buckets{suffix}.csv"
    if args.json is None:
        args.json = RESULTS / f"buckets{suffix}.json"

    for path in (args.novelty, args.meta):
        if not path.exists():
            print(f"입력이 없습니다: {path}", file=sys.stderr)
            return 1

    if args.split == "all":
        splits = sorted({r["split"] for r in csv.DictReader(
            args.novelty.open(encoding="utf-8"), delimiter="\t")
            if r["axis"] == args.axis})
        if not splits:
            print(f"{args.novelty} 에 {args.axis} 행이 없습니다", file=sys.stderr)
            return 1
        print(f"분할 {len(splits)} 종: {', '.join(splits)}")
    else:
        splits = [args.split]

    per_split: dict[str, tuple[list[dict], list[float], dict]] = {}
    log: list[str] = []
    for split in splits:
        got = run_one(args, split, log)
        if got and got[0]:
            per_split[split] = got
    print("\n".join(log))

    if not per_split:
        print("\n보고할 바구니가 하나도 없습니다. --k 를 줄이거나 --min-cal 을 낮추십시오.",
              file=sys.stderr)
        return 3

    rows = [r for rs, _, _ in per_split.values() for r in rs]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print(f"\n적음: {args.out}  ({len(rows)} 행)")

    args.json.write_text(
        json.dumps(build_json(per_split, args), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    print(f"적음: {args.json}  (분할 {len(per_split)} 종)")

    for split, (rs, _, _) in sorted(per_split.items()):
        print(f"\n=== {split} / {args.axis}, alpha=0.1 ===")
        print(f"{'바구니':>6s} {'유사도 중앙':>11s} {'n_cal':>7s} {'n_test':>7s} "
              f"{'qhat(바구니)':>12s} {'cov(바구니)':>11s} {'qhat(전역)':>11s} {'cov(전역)':>10s}")
        for b in sorted({r["bucket"] for r in rs}):
            g = {r["qhat_kind"]: r for r in rs if r["alpha"] == 0.1 and r["bucket"] == b}
            if len(g) != 2:
                continue
            bk, gl = g["bucket"], g["global"]
            print(f"{b:>6d} {bk['sim_median_cal']:>11.4f} {bk['n_cal']:>7,d} "
                  f"{bk['n_test']:>7,d} {bk['qhat']:>12.4f} "
                  f"{bk['empirical_coverage']:>11.4f} {gl['qhat']:>11.4f} "
                  f"{gl['empirical_coverage']:>10.4f}")
    print("\n  전역 qhat 의 coverage 가 바구니를 따라 내려가면 흐름 B 의 주장이 섭니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
