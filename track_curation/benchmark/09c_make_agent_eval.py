#!/usr/bin/env python3
"""에이전트 조건 D 대 E 를 재려고 신규성 바구니별로 고른 평가 집합을 적습니다.

    python 09c_make_agent_eval.py --split cold_drug --axis ligand --per-bucket 25

왜 따로 만드는가
----------------
`09_make_demo.py` 가 적는 10 행은 **파싱과 채점 코드를 시험하는 데모**입니다. 그 파일
머리글에 "데모로 정확도나 risk 를 재지 마십시오" 라고 적혀 있습니다. 라벨을 일부러 반반
섞었고, 10 행 중 대부분이 `cold_drug` 기준으로 train 이어서 cal 에서 나온 qhat 이 붙지
않습니다. 기권을 재려면 test 쪽에서, 신규성 바구니마다 고르게 뽑은 집합이 필요합니다.

입력
----
    data/all/bindingdb_nochembl_queries.jsonl       ChEMBL 제외분. 라이선스 때문입니다
    data/all/bindingdb_nochembl_queries_meta.tsv
    data/all/splits_assignment.tsv                  08 이 적은 쿼리 평면
    out/novelty_per_entity_08.tsv                   05c 가 잰 개체별 train 최대 유사도
    ../../track_ml-baselines/results/buckets.json   바구니 경계와 qhat

출력
----
    data/agent_eval_<분할>_<축>.jsonl        query_id, smiles, sequence, truth
    data/agent_eval_<분할>_<축>_meta.tsv     메타 + 분할 배정
    data/agent_eval_<분할>_<축>_context.tsv  조건 E 가 프롬프트에 넣는 값

세 파일은 **행 순서가 같습니다**. `query_id` 로 join 하십시오.

고르는 규칙
-----------
1. **그 분할에서 test 인 행만.** cal 이 qhat 을 정하므로 cal 행에는 못 씁니다. train 행은
   모델이 이미 본 쌍이라 coverage 가 뜻을 잃습니다.
2. **ChEMBL 제외분에서만.** ChEMBL 유래 행은 CC BY-SA 3.0 이고 이 저장소는 MIT 입니다.
   `09_make_demo.py` 와 같은 이유입니다.
3. **검열값도 씁니다.** `09_make_demo.py` 는 `label_source == "exact"` 만 쓰지만 그것은
   pAffinity 회귀를 시험하려는 파일이기 때문입니다. 여기는 결합 여부만 봅니다.
   `07_make_queries.py` 의 `label_of` 가 애매한 검열값(`censored_ambiguous`)을 이미
   버렸으므로, 쿼리 파일에 남은 행은 전부 라벨이 한쪽으로 정해집니다. `>10000 nM` 은
   비결합이 확실합니다. 이 행들을 빼면 확실한 음성이 통째로 빠져 양성 비율이 0.692 에서
   0.860 으로 뜁니다 (측정함). ML 평면도 검열 행을 포함해 qhat 을 정했으므로 평가
   집합이 같아야 그 숫자가 이 쿼리들을 설명합니다.
4. **리간드는 한 번씩만.** 바구니를 리간드 신규성으로 가르므로 같은 리간드가 두 번 나오면
   같은 신규성을 두 번 세는 것입니다. 단백질은 `--max-per-target` 까지 허용합니다.
5. **라벨 비율을 건드리지 않습니다.** 바구니마다 양성 비율이 다른 것 자체가 재려는 현상의
   일부입니다 (가장 새로운 바구니 0.542, 가장 익은 바구니 0.832 으로 측정됨). 반반으로
   맞추면 그 차이가 지워집니다. 대신 바구니별 양성 비율을 출력에 적습니다.
6. **바구니 안에서 고르게 퍼진 위치에서 집습니다.** BindingDB 는 같은 논문에서 온 측정이
   붙어 있어 앞에서 자르면 한 논문의 단백질 변이체만 나옵니다.

같은 입력이면 항상 같은 행이 나옵니다. 난수를 쓰지 않습니다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from bisect import bisect_right
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ML = HERE.parent.parent / "track_ml-baselines"

META_COLS = (
    "query_id",
    "measurement_type",
    "value_nm",
    "qualifier",
    "n_measurements",
    "label_source",
    "ligand_inchikey",
    "chembl_id",
    "target_name",
    "uniprot_swissprot",
    "organism",
    "curation_source",
    "pmid",
    "date_publication",
    "inchikey_curated",
)

CONTEXT_COLS = (
    "query_id",
    "split",
    "axis",
    "entity_id",
    "novelty",
    "bucket",
    "n_buckets",
    "sim_lo",
    "sim_hi",
    "n_cal",
    "alpha",
    "qhat_bucket",
    "qhat_global",
    "coverage_bucket",
    "coverage_global",
    "answered_rate_bucket",
    "answered_rate_global",
    "risk_bucket",
    "risk_global",
    "best_bucket",
    "risk_global_best",
    "coverage_global_best",
    "n_test_pop",
    "coverage_global_pop",
    "answered_rate_global_pop",
    "risk_global_pop",
    "best_bucket_pop",
    "risk_global_best_pop",
)


def protein_id(seq: str) -> str:
    """04_group_proteins.py 와 05_build_split_tables.py 가 쓰는 것과 같은 함수입니다."""
    return hashlib.sha256(seq.strip().upper().encode()).hexdigest()[:16]


def lac_evaluate(rows: list[tuple[int, float]], qhat: float) -> tuple[float, float, float]:
    """LAC 집합 {y : 1 - p(y) <= qhat} 로 (coverage, 답한 비율, 답한 것 중 오답률).

    `novelty_buckets.py` 와 같은 계산입니다. 바구니 여덟 개에서 `buckets.json` 의
    `risk` 를 소수점 넷째 자리까지 재현하는 것을 확인했습니다.
    """
    cov = ans = err = 0
    for y, p1 in rows:
        s = []
        if 1.0 - p1 >= 1.0 - qhat:      # 라벨 0 의 확률은 1 - p1
            s.append(0)
        if p1 >= 1.0 - qhat:
            s.append(1)
        if y in s:
            cov += 1
        if len(s) == 1:
            ans += 1
            if s[0] != y:
                err += 1
    n = len(rows)
    return (cov / n if n else 0.0, ans / n if n else 0.0, err / ans if ans else 0.0)


def stride(xs: list, k: int) -> list:
    """목록 전체에 고르게 퍼진 k 개를 집습니다."""
    if k >= len(xs):
        return list(xs)
    step = len(xs) / k
    return [xs[int(i * step)] for i in range(k)]


def load_buckets(path: Path, split: str, alpha: str) -> tuple[list[float], list[dict]]:
    """buckets.json 에서 그 분할의 경계와 바구니별 숫자를 꺼냅니다."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    if alpha not in doc["alphas"]:
        sys.exit(f"alpha {alpha} 가 {path.name} 에 없습니다. 있는 것: {doc['alphas']}")
    if split not in doc["splits"]:
        sys.exit(f"분할 {split} 이 {path.name} 에 없습니다. 있는 것: {sorted(doc['splits'])}")
    s = doc["splits"][split]
    return s["edges"], s["buckets"]


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--split", default="cold_drug")
    p.add_argument("--axis", default="ligand", choices=("ligand", "protein"))
    p.add_argument("--alpha", default="0.1")
    p.add_argument("--per-bucket", type=int, default=25)
    p.add_argument("--max-per-target", type=int, default=1)
    p.add_argument("--queries", type=Path,
                   default=HERE / "data" / "all" / "bindingdb_nochembl_queries.jsonl")
    p.add_argument("--meta", type=Path,
                   default=HERE / "data" / "all" / "bindingdb_nochembl_queries_meta.tsv")
    p.add_argument("--splits", type=Path,
                   default=HERE / "data" / "all" / "splits_assignment.tsv")
    p.add_argument("--novelty", type=Path,
                   default=HERE / "out" / "novelty_per_entity_08.tsv")
    p.add_argument("--buckets", type=Path, default=None,
                   help="기본값은 축에 따라 buckets.json 또는 buckets_protein.json 입니다")
    p.add_argument("--raw", type=Path, default=None,
                   help="기준 모델 원시 예측. 기본값은 results/raw/A_<분할>_<씨앗>.csv")
    p.add_argument("--seed", type=int, default=42, help="--raw 파일 이름의 씨앗")
    p.add_argument("--out-dir", type=Path, default=HERE / "data")
    args = p.parse_args()

    if args.raw is None:
        args.raw = ML / "results" / "raw" / f"A_{args.split}_{args.seed}.csv"
    if args.buckets is None:
        name = "buckets.json" if args.axis == "ligand" else "buckets_protein.json"
        args.buckets = ML / "results" / name

    for f in (args.queries, args.meta, args.splits, args.novelty, args.buckets, args.raw):
        if not f.is_file():
            sys.exit(f"{f} 가 없습니다.")

    edges, buckets = load_buckets(args.buckets, args.split, args.alpha)
    n_buckets = len(buckets)
    # 전역 임계값에서 오답률이 가장 낮은 바구니. 조건 E 프롬프트가 "가장 익은 구간" 으로
    # 제시하는 비교 기준입니다. 바구니마다 다시 고르면 기준이 흔들립니다.
    best = min(range(n_buckets),
               key=lambda i: buckets[i]["sets"][args.alpha]["global"]["risk"])
    print(f"{args.split} / {args.axis} 축: 바구니 {n_buckets} 개, 경계 {len(edges)} 개")

    # 그 분할에서 test 인 쿼리.
    with args.splits.open(newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh, delimiter="\t")
        if args.split not in (rd.fieldnames or []):
            sys.exit(f"{args.splits.name} 에 {args.split} 열이 없습니다.")
        assign = {r["query_id"]: r for r in rd}
    test_ids = {q for q, r in assign.items() if r[args.split] == "test"}
    print(f"배정 {len(assign):,} 행, 그중 test {len(test_ids):,} 행")

    with args.meta.open(newline="", encoding="utf-8") as fh:
        meta = {r["query_id"]: r for r in csv.DictReader(fh, delimiter="\t")}
    print(f"ChEMBL 제외 메타 {len(meta):,} 행")

    # 개체별 신규성. test 쪽만 씁니다.
    nov: dict[str, float] = {}
    with args.novelty.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["axis"] == args.axis and r["split"] == args.split and r["part"] == "test":
                nov[r["entity_id"]] = float(r["max_sim_to_train"])
    if not nov:
        sys.exit(f"{args.novelty.name} 에 {args.axis}/{args.split}/test 행이 없습니다.")
    print(f"신규성 개체 {len(nov):,} 개")

    # 후보를 바구니로 가릅니다.
    lanes: list[list[dict]] = [[] for _ in range(n_buckets)]
    drop = Counter()
    with args.queries.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            qid = d["query_id"]
            if qid not in test_ids:
                drop["test 아님"] += 1
                continue
            m = meta.get(qid)
            if m is None:
                drop["메타 없음"] += 1
                continue
            if d.get("truth") is None:
                drop["정답 없음"] += 1
                continue
            key = (m["inchikey_curated"] if args.axis == "ligand"
                   else protein_id(d["sequence"]))
            v = nov.get(key)
            if v is None:
                drop["신규성 없음"] += 1
                continue
            b = bisect_right(edges, v)
            if b >= n_buckets:
                drop["바구니 범위 밖"] += 1
                continue
            d["_meta"] = m
            d["_entity"] = key
            d["_novelty"] = v
            d["_bucket"] = b
            lanes[b].append(d)
    print("거른 것:", dict(drop))
    print("바구니별 후보:", [len(x) for x in lanes])

    # 이 평가 집합이 뽑혀 나온 **모집단**에서 기준 모델을 다시 잽니다.
    #
    # 왜 필요한가. 평가 집합은 ChEMBL 제외분에서만 뽑습니다 (ChEMBL 유래 행은
    # CC BY-SA 3.0, 이 저장소는 MIT). 그 부분집합은 바구니마다 양성 쪽으로 3.8 에서
    # 8.6 pp 치우쳐 있고, 그래서 기준 모델 오답률도 1.0 에서 7.1 pp 낮습니다 (측정함).
    # `buckets.json` 의 risk 는 test 전체에서 잰 값이라 이 쿼리들을 설명하지 못합니다.
    # 조건 E 프롬프트가 쓰는 숫자는 여기서 나온 `*_pop` 쪽입니다.
    #
    # qhat 은 cal 전체에서 나온 것을 그대로 씁니다. 그게 배포되는 임계값입니다.
    # cal 까지 라이선스로 걸러 다시 그으면 방법 자체가 달라집니다.
    cand_ids = {r["query_id"] for lane in lanes for r in lane}
    bucket_of = {r["query_id"]: r["_bucket"] for lane in lanes for r in lane}
    pop: list[list[tuple[int, float]]] = [[] for _ in range(n_buckets)]
    with args.raw.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if r["part"] != "test":
                continue
            qid = r["query_id"]
            if qid in cand_ids:
                pop[bucket_of[qid]].append((int(r["y"]), float(r["p1"])))
    pop_stats = []
    for b in range(n_buckets):
        qg = buckets[b]["global_qhat"][args.alpha]
        c, a, k = lac_evaluate(pop[b], qg)
        pop_stats.append({"n": len(pop[b]), "coverage": c, "answered": a, "risk": k})
    best_pop = min(range(n_buckets),
                   key=lambda i: (pop_stats[i]["risk"] if pop_stats[i]["n"] else 9.9))
    print(f"\n모집단 ({args.raw.name} 중 ChEMBL 제외 test):")
    print(f"{'바구니':>4s} {'n':>7s} {'coverage':>9s} {'답함':>7s} {'오답률':>8s} "
          f"{'전체 오답률':>11s}")
    for b in range(n_buckets):
        st = pop_stats[b]
        full = buckets[b]["sets"][args.alpha]["global"]["risk"]
        mark = "  <- 가장 믿을 만함" if b == best_pop else ""
        print(f"{b:4d} {st['n']:7,d} {st['coverage']:9.4f} {st['answered']:7.3f} "
              f"{st['risk']:8.4f} {full:11.4f}{mark}")

    # 바구니마다 겹치지 않게 고르게 집습니다.
    seen_lig: set[str] = set()
    tgt_count: Counter = Counter()
    chosen: list[dict] = []
    short: list[str] = []
    for b, cands in enumerate(lanes):
        picked: list[dict] = []
        # 측정 종류를 번갈아 집어 한 종류로 쏠리지 않게 합니다.
        by_type: dict[str, list[dict]] = {}
        for r in cands:
            by_type.setdefault(r["_meta"]["measurement_type"], []).append(r)
        pool = [stride(v, min(len(v), max(args.per_bucket * 30, args.per_bucket)))
                for _, v in sorted(by_type.items())]
        for i in range(max((len(x) for x in pool), default=0)):
            if len(picked) >= args.per_bucket:
                break
            for lane in pool:
                if i >= len(lane) or len(picked) >= args.per_bucket:
                    continue
                r = lane[i]
                lig = r["_meta"]["inchikey_curated"] or r["smiles"]
                tgt = r["sequence"]
                if lig in seen_lig or tgt_count[tgt] >= args.max_per_target:
                    continue
                seen_lig.add(lig)
                tgt_count[tgt] += 1
                picked.append(r)
        if len(picked) < args.per_bucket:
            short.append(f"바구니 {b}: {len(picked)}/{args.per_bucket}")
        chosen.extend(picked)
    if short:
        print("채우지 못한 바구니:", "; ".join(short))

    # 적습니다.
    args.out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"agent_eval_{args.split}_{args.axis}"
    q_out = args.out_dir / f"{stem}.jsonl"
    m_out = args.out_dir / f"{stem}_meta.tsv"
    c_out = args.out_dir / f"{stem}_context.tsv"
    split_cols = [c for c in assign[chosen[0]["query_id"]] if c != "query_id"]

    with q_out.open("w", encoding="utf-8", newline="") as fh:
        for r in chosen:
            fh.write(json.dumps({k: r[k] for k in ("query_id", "smiles", "sequence", "truth")},
                                ensure_ascii=False) + "\n")

    with m_out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(META_COLS) + split_cols,
                           delimiter="\t", lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        for r in chosen:
            row = {k: r["_meta"].get(k, "") for k in META_COLS}
            row.update({c: assign[r["query_id"]][c] for c in split_cols})
            w.writerow(row)

    with c_out.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CONTEXT_COLS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        for r in chosen:
            b = buckets[r["_bucket"]]
            cov = b["coverage"][args.alpha]
            sets = b["sets"][args.alpha]
            w.writerow({
                "query_id": r["query_id"],
                "split": args.split,
                "axis": args.axis,
                "entity_id": r["_entity"],
                "novelty": f"{r['_novelty']:.6f}",
                "bucket": r["_bucket"],
                "n_buckets": n_buckets,
                "sim_lo": "" if b["sim_lo"] is None else b["sim_lo"],
                "sim_hi": "" if b["sim_hi"] is None else b["sim_hi"],
                "n_cal": b["n_cal"],
                "alpha": args.alpha,
                "qhat_bucket": b["bucket_qhat"][args.alpha],
                "qhat_global": b["global_qhat"][args.alpha],
                "coverage_bucket": cov["bucket"],
                "coverage_global": cov["global"],
                "answered_rate_bucket": sets["bucket"]["answered_rate"],
                "answered_rate_global": sets["global"]["answered_rate"],
                "risk_bucket": sets["bucket"]["risk"],
                "risk_global": sets["global"]["risk"],
                "best_bucket": best,
                "risk_global_best": buckets[best]["sets"][args.alpha]["global"]["risk"],
                "coverage_global_best": buckets[best]["coverage"][args.alpha]["global"],
                "n_test_pop": pop_stats[r["_bucket"]]["n"],
                "coverage_global_pop": round(pop_stats[r["_bucket"]]["coverage"], 6),
                "answered_rate_global_pop": round(pop_stats[r["_bucket"]]["answered"], 6),
                "risk_global_pop": round(pop_stats[r["_bucket"]]["risk"], 6),
                "best_bucket_pop": best_pop,
                "risk_global_best_pop": round(pop_stats[best_pop]["risk"], 6),
            })

    # 바구니별 요약.
    print(f"\n{'바구니':>4s} {'행':>5s} {'양성 비율':>9s} {'신규성 중앙':>11s} "
          f"{'전역 risk':>9s} {'바구니 risk':>11s}")
    for b in range(n_buckets):
        rs = [r for r in chosen if r["_bucket"] == b]
        if not rs:
            continue
        pos = sum(1 for r in rs if r["truth"]) / len(rs)
        med = sorted(r["_novelty"] for r in rs)[len(rs) // 2]
        st = buckets[b]["sets"][args.alpha]
        print(f"{b:4d} {len(rs):5d} {pos:9.3f} {med:11.4f} "
              f"{st['global']['risk']:9.3f} {st['bucket']['risk']:11.3f}")

    src_mix = Counter(r["_meta"]["label_source"] for r in chosen)
    print("\n라벨 출처:", dict(src_mix))
    pos_all = sum(1 for r in chosen if r["truth"]) / len(chosen)
    print(f"\n{len(chosen)} 행, 양성 비율 {pos_all:.3f}, 리간드 {len(seen_lig)} 종, "
          f"단백질 {len(tgt_count)} 종")
    for f in (q_out, m_out, c_out):
        print(f"적음: {f} ({f.stat().st_size:,} B)")


if __name__ == "__main__":
    main()
