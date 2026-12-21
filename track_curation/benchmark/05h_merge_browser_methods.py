#!/usr/bin/env python
"""05g 의 방법별 묶음 번호를 browser_ligands.json 에 붓습니다.

브라우저가 "묶음 방법" 선택 상자로 색과 동반자 목록을 바꿀 수 있게 만듭니다.

넣는 것
    methods        방법 이름 -> 묶음 번호 배열. nodes 순서와 같습니다
    method_labels  [방법 이름, 화면에 쓸 이름, 쓴 곳] 목록. 화면 순서대로입니다
    method_stats   방법마다 묶음 수와 누출. 표본 안 기준입니다
"""

import argparse
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LABELS = [
    ("ours", "우리 방법 (sphere 0.60)", "Chung et al. 2026"),
    ("sphere_040", "sphere exclusion 0.40", "같은 방법, 임계값만 낮춤"),
    ("butina_060", "Taylor-Butina 0.60", "RUBY 2026"),
    ("butina_040", "Taylor-Butina 0.40", "BioXArena 2026"),
    ("conncomp_040", "연결 성분 0.40", "Lo-Hi 의 전제 조건"),
    ("conncomp_095", "연결 성분 0.95", "PepBenchmark 2026"),
    ("scaffold_g", "Bemis-Murcko scaffold", "CurvFlow-DTA 2026"),
    ("umap_hdbscan", "UMAP 좌표의 HDBSCAN", "Guo et al. 2025"),
]
# tsv 열 이름 -> json 이름. ours 와 scaffold 는 nodes 에 이미 있으므로 건너뜁니다.
FROM_TSV = {
    "sphere_040": "sphere_040",
    "butina_060": "butina_060",
    "butina_040": "butina_040",
    "conncomp_040": "conncomp_040",
    "conncomp_095": "conncomp_095",
    "scaffold_g": "scaffold",
    "umap_hdbscan": "umap_hdbscan",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--assign", type=Path,
                    default=HERE / "data" / "all" / "browser" / "method_assignments.tsv")
    ap.add_argument("--stats", type=Path,
                    default=HERE / "data" / "all" / "browser" / "method_comparison.tsv")
    ap.add_argument("--json", type=Path,
                    default=HERE.parent.parent / "docs" / "literature" / "data" / "browser_ligands.json")
    args = ap.parse_args()

    by_key = {}
    with open(args.assign, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            by_key[r["inchikey_curated"]] = r

    d = json.loads(args.json.read_text())
    nodes = d["nodes"]
    n = len(nodes)
    missing = sum(1 for nd in nodes if nd["k"] not in by_key)
    print("노드 %d 개, 배정 없는 것 %d 개" % (n, missing))
    if missing:
        raise SystemExit("배정이 없는 노드가 있습니다. 키 목록이 어긋났습니다")

    # ours 의 묶음 번호는 nodes 에 이미 있지만, 05g 가 그은 분할은 없습니다.
    # 방법끼리 like-for-like 로 견주려면 ours 쪽 05g 분할도 필요합니다.
    splits = {}
    for name, col in list(FROM_TSV.items()) + [("ours", "sphere_060")]:
        splits[name] = [by_key[nd["k"]][col + "_split"] for nd in nodes]
        from collections import Counter
        c = Counter(splits[name])
        print("  %-14s 분할 %s" % (name, dict(c)))

    methods = {}
    for name, col in FROM_TSV.items():
        arr = [0] * n
        ids = {}
        for i, nd in enumerate(nodes):
            raw = by_key[nd["k"]][col + "_cluster"]
            arr[i] = ids.setdefault(raw, len(ids))
        methods[name] = arr
        print("  %-14s 묶음 %d 개" % (name, len(ids)))

    stats = {}
    with open(args.stats, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            key = "scaffold_g" if r["method"] == "scaffold" else r["method"]
            if r["method"] == "sphere_060":
                key = "ours"
            stats[key] = {
                "n_clusters": int(r["n_clusters"]),
                "largest": int(r["largest"]),
                "singletons": int(r["singletons"]),
                "leak_median": float(r["leak_median"]),
                "over_060": float(r["share_over_0.60"]),
            }

    d["methods"] = methods
    d["method_splits"] = splits
    d["method_split_name"] = "05g 70/15/15 (방법 비교용)"
    d["method_labels"] = [list(x) for x in LABELS]
    d["method_stats"] = stats
    d["method_note"] = (
        "방법별 묶음은 이 표본 10,000 개에만 돌린 것입니다. 표본은 균일 무작위가 아닙니다. "
        "가장 큰 sphere 묶음 10 개가 통째로 들어 있고 나머지는 무작위입니다 "
        "(05d_embed_clusters.py). 방법 사이의 누출 비교는 균일 무작위 20,000 개로 따로 "
        "쟀습니다. 그 숫자가 인용할 숫자입니다 (method_comparison.tsv). 여기 숫자는 "
        "모양을 보기 위한 것입니다. method_splits 는 05g 가 방법마다 묶음 단위로 그은 "
        "70 / 15 / 15 입니다. 파이프라인의 random, cold_drug, cold_drug_cluster 와는 다른 "
        "분할이므로 섞어 읽지 마십시오. 방법끼리 견주는 데만 씁니다.")
    args.json.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")))
    print("적음: %s  (%.2f MB)" % (args.json, args.json.stat().st_size / 2**20))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
