#!/usr/bin/env python3
"""묶음이 온전한지, 그리고 분할이 정말 큐레이션 표 위에 서 있는지 확인합니다.

    python 13_verify_bundle.py                       # 저장소 안의 묶음
    python 13_verify_bundle.py --bundle <내려받은 폴더>
    python 13_verify_bundle.py --skip-lineage        # 해시만

두 가지를 봅니다.

1. **해시.** `MANIFEST.tsv` 의 sha256 과 파일을 대조합니다. Drive 를 거치면서 잘리거나
   섞였는지 봅니다.
2. **계보.** 쿼리와 배정표가 큐레이션 측정 표와 같은 키 우주 위에 있는지 봅니다.
   "분할은 큐레이션 표에서 나옵니다" 는 주장이고, 이 검사가 그 주장의 증거입니다.
   주장을 문서에 적어 두기만 하면 조용히 틀려집니다.

계보 검사 넷입니다.

| 검사 | 묻는 것 | 깨지면 |
| --- | --- | --- |
| L1 | 배정표의 `query_id` 집합이 쿼리 파일과 같은가 | 두 파일이 다른 실행에서 났습니다 |
| L2 | 쿼리 메타의 `inchikey_curated` 가 모두 큐레이션 표에 있는가 | 쿼리가 큐레이션 밖 리간드를 담았습니다 |
| L3 | (키, 측정 종류) 쌍이 모두 큐레이션 표에 있는가 | 쌍이 표에 없는 측정에서 났습니다 |
| L4 | 분할 열이 아는 9 종인가 | 코드와 표의 분할 목록이 어긋났습니다 |

종료 코드는 실패 하나라도 있으면 1 입니다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHUNK = 1 << 20

SPLIT_NAMES = (
    "random", "cold_drug", "cold_target", "cold_both", "temporal",
    "cold_drug_cluster", "cold_scaffold", "cold_target_cluster", "cold_both_cluster",
)


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while block := fh.read(CHUNK):
            h.update(block)
    return h.hexdigest()


def check_hashes(bundle: Path) -> list[str]:
    """MANIFEST.tsv 와 대조합니다. 돌려주는 것은 실패 사유 목록입니다."""
    manifest = bundle / "MANIFEST.tsv"
    if not manifest.is_file():
        return [f"MANIFEST.tsv 가 없습니다: {manifest}"]

    fails = []
    with manifest.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh, delimiter="\t"))
    print(f"해시 대조 {len(rows)} 개")
    for r in rows:
        path = bundle / r["path"]
        if not path.is_file():
            fails.append(f"파일이 없습니다: {r['path']}")
            continue
        size = path.stat().st_size
        if size != int(r["bytes"]):
            fails.append(f"크기가 다릅니다: {r['path']} ({size:,} 대 {int(r['bytes']):,})")
            continue
        got = sha256_of(path)
        ok = got == r["sha256"]
        print(f"  {'OK  ' if ok else '실패'} {r['path']}")
        if not ok:
            fails.append(f"sha256 가 다릅니다: {r['path']}")
    return fails


def curated_keys(path: Path) -> tuple[set[str], set[tuple[str, str]]]:
    """큐레이션 측정 표에서 키 우주를 읽습니다. (키 집합, (키, 측정 종류) 집합).

    **측정 종류는 소문자로 맞춥니다.** `05_build_split_tables.py` 는 BindingDB 의 표기를
    그대로 받아 `Kd` 와 `Ki` 로 적고, `07_make_queries.py` 와 `09b_view_08_for_05c.py` 는
    `kd` 와 `ki` 로 적습니다. 같은 것을 가리키는 두 표기라 비교할 때 맞춥니다. 이 검사가
    2026-12-20 에 그 어긋남을 처음 잡았습니다. 두 표를 그 열로 join 하면 **조용히 0 행이
    나옵니다.**
    """
    keys: set[str] = set()
    pairs: set[tuple[str, str]] = set()
    with path.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            k = r["inchikey_curated"]
            keys.add(k)
            pairs.add((k, r["measurement_type"].strip().lower()))
    return keys, pairs


def check_lineage(bundle: Path) -> list[str]:
    """분할이 큐레이션 표 위에 서 있는지 봅니다."""
    base = bundle / "data" / "all"
    measurements = base / "splits" / "measurements.tsv"
    queries = base / "bindingdb_all_queries.jsonl"
    meta = base / "bindingdb_all_queries_meta.tsv"
    assignment = base / "splits_assignment.tsv"

    for path in (measurements, queries, meta, assignment):
        if not path.is_file():
            return [f"계보 검사에 필요한 파일이 없습니다: {path}"]

    fails = []

    with queries.open(encoding="utf-8") as fh:
        q_ids = {json.loads(line)["query_id"] for line in fh if line.strip()}

    with assignment.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        cols = [c for c in (reader.fieldnames or []) if c != "query_id"]
        a_ids = {r["query_id"] for r in reader}

    print(f"\n계보 검사   쿼리 {len(q_ids):,}   배정 {len(a_ids):,}   분할 열 {len(cols)}")

    if q_ids != a_ids:
        only_q = len(q_ids - a_ids)
        only_a = len(a_ids - q_ids)
        fails.append(f"L1 query_id 집합이 다릅니다 (쿼리에만 {only_q:,}, 배정에만 {only_a:,})")
    else:
        print(f"  OK   L1 query_id 집합이 같습니다 ({len(q_ids):,})")

    if list(cols) != list(SPLIT_NAMES):
        fails.append(f"L4 분할 열이 아는 목록과 다릅니다: {cols}")
    else:
        print(f"  OK   L4 분할 열 {len(cols)} 종이 코드와 같습니다")

    keys, pairs = curated_keys(measurements)
    print(f"  큐레이션 표: 키 {len(keys):,}   (키, 측정 종류) {len(pairs):,}")

    miss_key = 0
    miss_pair = 0
    n_meta = 0
    with meta.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            n_meta += 1
            k = r.get("inchikey_curated", "")
            if k not in keys:
                miss_key += 1
            if (k, r.get("measurement_type", "").strip().lower()) not in pairs:
                miss_pair += 1

    if miss_key:
        fails.append(f"L2 큐레이션 표에 없는 키를 쓴 쿼리 {miss_key:,} / {n_meta:,}")
    else:
        print(f"  OK   L2 쿼리 {n_meta:,} 개의 키가 모두 큐레이션 표에 있습니다")

    if miss_pair:
        fails.append(f"L3 큐레이션 표에 없는 (키, 측정 종류) 쌍 {miss_pair:,} / {n_meta:,}")
    else:
        print(f"  OK   L3 (키, 측정 종류) 쌍이 모두 큐레이션 표에 있습니다")

    return fails


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--bundle", type=Path, default=HERE / "data" / "all" / "bundle")
    p.add_argument("--skip-lineage", action="store_true",
                   help="해시만 봅니다. 큰 표를 읽지 않아 빠릅니다")
    p.add_argument("--skip-hashes", action="store_true",
                   help="계보만 봅니다")
    args = p.parse_args()

    if not args.bundle.is_dir():
        sys.exit(f"묶음 폴더가 없습니다: {args.bundle}\n먼저 12_make_bundle.py 를 돌리십시오.")

    fails: list[str] = []
    if not args.skip_hashes:
        fails += check_hashes(args.bundle)
    if not args.skip_lineage:
        fails += check_lineage(args.bundle)

    if fails:
        print(f"\n실패 {len(fails)} 건")
        for f in fails:
            print(f"  {f}")
        sys.exit(1)
    print("\n전부 통과했습니다.")


if __name__ == "__main__":
    main()
