#!/usr/bin/env python3
"""퍼짐이 큰 쌍을 한 줄로 요약해 눈으로 볼 수 있게 만듭니다.

    python 05b_spread_digest.py

입력
----
    data/all/splits/pairs_flagged_spread.tsv   05_build_split_tables.py (측정 한 줄씩, 긴 형식)
    data/all/splits/pairs.tsv                  클러스터 열을 붙이기 위해 (05)
    data/all/splits/pairs_08.tsv               분할 칸을 붙이기 위해 (09b, 08 평면)

출력
----
    data/all/splits/pairs_flagged_spread_top.tsv  쌍 한 줄. 값 목록과 출처 목록을 담습니다
    out/spread_digest_summary.csv                 퍼짐 구간별 건수와 의심 유형

`pairs_flagged_spread.tsv` 는 측정마다 한 줄이라 5,159 쌍이 수만 줄로 퍼집니다. 이 파일은
쌍 하나를 한 줄로 접어 **값 목록을 정렬해 그대로 보여 줍니다.** 어떤 쌍이 왜 벌어졌는지
(단위 착오인지, 출처가 다른지, 한쪽이 극단값인지) 한눈에 보기 위한 표입니다.

의심 유형을 셋으로 나눕니다. 근거가 있는 분류가 아니라 **눈으로 고르기 위한 힌트**입니다.

| 유형 | 조건 |
| --- | --- |
| `unit_error_suspect` | 퍼짐이 5.5 에서 6.5 p 단위 사이. 10^6 배는 nM 과 mM 을 맞바꾼 크기입니다 |
| `implausible_value` | 값이 10^8 nM (0.1 M) 이상이거나 10^-4 nM 이하인 측정이 섞임 |
| `cross_article` | 값이 두 편 이상의 논문에서 옴 |
"""

from __future__ import annotations

import argparse
import csv
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPLITS = HERE / "data" / "all" / "splits"

csv.field_size_limit(10_000_000)

UNIT_LOW, UNIT_HIGH = 5.5, 6.5
BIG_NM = 1e8
TINY_NM = 1e-4

FIELDS = [
    "pair_id", "measurement_type", "target_name", "organism", "inchikey_curated",
    "protein_id", "n_exact", "p_spread", "p_median", "p_min", "p_max",
    "suspect", "n_articles", "value_nm_sorted", "p_sorted", "pmid_list",
    "curation_sources", "years", "ligand_cluster", "protein_cluster_30",
    "random", "cold_drug", "cold_target", "cold_target_cluster",
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--flagged", type=Path, default=SPLITS / "pairs_flagged_spread.tsv")
    ap.add_argument("--pairs", type=Path, default=SPLITS / "pairs.tsv")
    ap.add_argument("--assignment", type=Path, default=SPLITS / "pairs_08.tsv",
                    help="09b_view_08_for_05c.py 의 출력. 08 의 분할 칸을 쌍에 붙입니다")
    ap.add_argument("--out", type=Path, default=SPLITS / "pairs_flagged_spread_top.tsv")
    ap.add_argument("--summary", type=Path, default=HERE / "out" / "spread_digest_summary.csv")
    args = ap.parse_args()

    for p in (args.flagged, args.pairs):
        if not p.exists():
            print(f"입력이 없습니다: {p}", file=sys.stderr)
            return 1

    groups: dict[str, dict] = {}
    with open(args.flagged, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            g = groups.get(r["pair_id"])
            if g is None:
                g = groups[r["pair_id"]] = {
                    "pair_id": r["pair_id"],
                    "measurement_type": r["measurement_type"],
                    "inchikey_curated": r["inchikey_curated"],
                    "protein_id": r["protein_id"],
                    "n_exact": r["n_exact"],
                    "p_spread": r["p_spread"],
                    "p_median": r["p_median"],
                    "target_name": r["target_name"],
                    "organism": r["organism"],
                    "values": [],
                    "ps": [],
                    "pmids": [],
                    "sources": set(),
                    "years": set(),
                }
            if not r["qualifier"] and r["p_value"]:
                try:
                    g["values"].append(float(r["value_nm"]))
                    g["ps"].append(float(r["p_value"]))
                except ValueError:
                    pass
            if r["pmid"]:
                g["pmids"].append(r["pmid"])
            if r["curation_source"]:
                g["sources"].add(r["curation_source"])
            d = (r["date_publication"] or "").strip()
            if d:
                parts = [x for x in d.replace("-", "/").split("/") if len(x) == 4]
                if parts:
                    g["years"].add(parts[0])
    print(f"플래그된 쌍 {len(groups):,} 개", flush=True)

    # 클러스터는 05 의 쌍 표에서, 분할 칸은 08 의 배정표에서 옵니다.
    #
    # 2026-12-17 에 갈라놓았습니다. 그 전에는 둘 다 `pairs.tsv` 에 있었는데, 분할 정의가
    # 05 와 08 두 벌이어서 조용히 어긋났습니다 (리간드 249,967 개 중 칸이 같은 것 43.5 %).
    # 이제 분할은 08 한 곳이 만들고 `09b_view_08_for_05c.py` 가 다리를 놓습니다.
    #
    # 쌍 키는 `(inchikey_curated, protein_id, measurement_type)` 로 같은데 측정종의
    # 대소문자가 다릅니다. 05 는 `Kd`, 08 은 `kd` 입니다. 그래서 소문자로 맞춰 붙입니다.
    SPLIT_COLS = ("random", "cold_drug", "cold_target", "cold_target_cluster")

    def pair_key(key: str, pid: str, mtype: str) -> tuple[str, str, str]:
        return (key, pid, (mtype or "").strip().lower())

    extra: dict[str, dict] = {}
    key_of_pair: dict[str, tuple[str, str, str]] = {}
    with open(args.pairs, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            if r["pair_id"] not in groups:
                continue
            extra[r["pair_id"]] = {
                "pair_id": r["pair_id"],
                "ligand_cluster": r["ligand_cluster"],
                "protein_cluster_30": r["protein_cluster_30"],
            }
            key_of_pair[r["pair_id"]] = pair_key(
                r["inchikey_curated"], r["protein_id"], r["measurement_type"])
    print(f"클러스터 열 붙임 {len(extra):,} 개", flush=True)

    n_split = 0
    if args.assignment.is_file():
        by_key: dict[tuple[str, str, str], dict] = {}
        wanted = set(key_of_pair.values())
        with open(args.assignment, newline="") as fh:
            rd = csv.DictReader(fh, delimiter="\t")
            have = [c for c in SPLIT_COLS if c in (rd.fieldnames or [])]
            for r in rd:
                k = pair_key(r["inchikey_curated"], r["protein_id"],
                             r["measurement_type"])
                if k in wanted:
                    by_key[k] = {c: r[c] for c in have}
        for pid, k in key_of_pair.items():
            extra[pid].update(by_key.get(k, {}))
            if k in by_key:
                n_split += 1
        print(f"분할 칸 붙임 {n_split:,} / {len(key_of_pair):,} 개 "
              f"(나머지는 라벨이 서지 않아 쿼리가 없는 쌍입니다)", flush=True)
    else:
        print(f"  분할 칸 건너뜀: {args.assignment} 가 없습니다. "
              "09b_view_08_for_05c.py 를 돌리면 붙습니다", flush=True)

    stats = Counter()
    rows = []
    for pid, g in groups.items():
        vals = sorted(g["values"])
        suspect = []
        try:
            spread = float(g["p_spread"])
        except (TypeError, ValueError):
            spread = 0.0
        if UNIT_LOW <= spread <= UNIT_HIGH:
            suspect.append("unit_error_suspect")
            stats["unit_error_suspect"] += 1
        if vals and (vals[-1] >= BIG_NM or vals[0] <= TINY_NM):
            suspect.append("implausible_value")
            stats["implausible_value"] += 1
        n_articles = len(set(g["pmids"]))
        if n_articles > 1:
            suspect.append("cross_article")
            stats["cross_article"] += 1
        if n_articles <= 1:
            stats["same_article_only"] += 1
        stats["pairs"] += 1
        stats[f"bin_{int(spread)}"] += 1
        e = extra.get(pid, {})
        rows.append({
            "pair_id": pid,
            "measurement_type": g["measurement_type"],
            "target_name": g["target_name"],
            "organism": g["organism"],
            "inchikey_curated": g["inchikey_curated"],
            "protein_id": g["protein_id"],
            "n_exact": g["n_exact"],
            "p_spread": g["p_spread"],
            "p_median": g["p_median"],
            "p_min": f"{min(g['ps']):.4f}" if g["ps"] else "",
            "p_max": f"{max(g['ps']):.4f}" if g["ps"] else "",
            "suspect": ";".join(suspect),
            "n_articles": n_articles,
            "value_nm_sorted": ",".join(f"{v:.6g}" for v in vals[:40]),
            "p_sorted": ",".join(f"{p:.2f}" for p in sorted(g["ps"])[:40]),
            "pmid_list": ",".join(sorted(set(g["pmids"]))[:20]),
            "curation_sources": ";".join(sorted(g["sources"])),
            "years": ",".join(sorted(g["years"])[:10]),
            "ligand_cluster": e.get("ligand_cluster", ""),
            "protein_cluster_30": e.get("protein_cluster_30", ""),
            "random": e.get("random", ""),
            "cold_drug": e.get("cold_drug", ""),
            "cold_target": e.get("cold_target", ""),
            "cold_target_cluster": e.get("cold_target_cluster", ""),
        })

    rows.sort(key=lambda r: -float(r["p_spread"] or 0))
    with open(args.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"  적음: {args.out}", flush=True)

    spreads = [float(r["p_spread"]) for r in rows if r["p_spread"]]
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    with open(args.summary, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["item", "value"])
        w.writerow(["flagged_pairs", len(rows)])
        if spreads:
            w.writerow(["spread_median", f"{statistics.median(spreads):.4f}"])
            w.writerow(["spread_max", f"{max(spreads):.4f}"])
        for k in sorted(stats):
            w.writerow([k, stats[k]])
    print(f"  적음: {args.summary}", flush=True)

    print("\n가장 넓은 10 쌍")
    for r in rows[:10]:
        print(f"  {r['p_spread']:>8s}  {r['measurement_type']:2s}  n={r['n_exact']:>4s}  "
              f"{r['target_name'][:38]:38s}  {r['value_nm_sorted'][:46]}")
    print("\n유형")
    for k in ("unit_error_suspect", "implausible_value", "cross_article",
              "same_article_only"):
        if k in stats:
            print(f"  {k:24s} {stats[k]:,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
