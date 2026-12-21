#!/usr/bin/env python3
"""08 배정표를 `05c_leakage_check.py` 가 읽는 모양으로 폅니다.

    python 09b_view_08_for_05c.py

입력
----
    data/all/bindingdb_all_queries.jsonl       07 (SMILES 와 서열)
    data/all/bindingdb_all_queries_meta.tsv     07 (inchikey_curated)
    data/all/splits_assignment.tsv              08 (분할 아홉 열)

출력
----
    data/all/splits/pairs_08.tsv   05c 가 바로 읽는 표이자 두 평면을 잇는 유일한 다리

열
--
    query_id, inchikey_curated, ligand_smiles, protein_id, measurement_type, <분할 아홉 열>

`(inchikey_curated, protein_id, measurement_type)` 이 05 의 쌍 키와 같습니다. 그래서 이
표 하나로 05 의 쌍 표에 08 의 분할 칸을 붙일 수 있습니다. `05b_spread_digest.py` 가
그렇게 씁니다.

**왜 이 단계가 필요한가.** `05c_leakage_check.py` 는 원래 `data/all/splits/pairs.tsv` 를
읽었습니다. 그 표에는 05 의 쌍 평면과 05 의 분할 배정이 들어 있었습니다. 그런데 두 트랙이
평가하는 평면은 08 의 쿼리 평면입니다. 신규성도 거기서 나와야 합니다. 05c 에 입력 모양을
하나 더 가르치는 대신, 05c 가 이미 원하는 열만 적어 줍니다.

2026-12-17 까지 이 스크립트는 `.scratch/` 에만 있었습니다. 그래서 clone 만으로는 이 단계가
없었습니다. 정식 파일로 옮겼습니다.

**`protein_id` 를 함께 적습니다.** 05c 가 단백질 축을 돌 때 `proteins.fasta` 의 헤더와
맞춰 봅니다. 그 헤더는 04 가 `sha256(strip+upper(서열))[:16]` 로 만든 것이므로 여기서
같은 함수로 다시 냅니다. 이 열이 없던 동안 단백질 축을 못 돌았습니다 (티켓 02).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "all"


def protein_id(seq: str) -> str:
    """04_group_proteins.py 와 05_build_split_tables.py 가 쓰는 것과 같은 함수입니다."""
    return hashlib.sha256(seq.strip().upper().encode()).hexdigest()[:16]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--queries", type=Path, default=DATA / "bindingdb_all_queries.jsonl")
    ap.add_argument("--meta", type=Path, default=DATA / "bindingdb_all_queries_meta.tsv")
    ap.add_argument("--assignment", type=Path, default=DATA / "splits_assignment.tsv")
    ap.add_argument("--out", type=Path, default=DATA / "splits" / "pairs_08.tsv")
    args = ap.parse_args()

    for p in (args.queries, args.meta, args.assignment):
        if not p.is_file():
            print(f"입력이 없습니다: {p}\n07 과 08 을 먼저 돌리십시오.", file=sys.stderr)
            return 1

    smiles: dict[str, str] = {}
    prot: dict[str, str] = {}
    with args.queries.open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            r = json.loads(line)
            smiles[r["query_id"]] = r["smiles"]
            prot[r["query_id"]] = protein_id(r["sequence"])
    print(f"쿼리 {len(smiles):,} 개, 고유 단백질 {len(set(prot.values())):,} 개")

    curated: dict[str, str] = {}
    mtype: dict[str, str] = {}
    with args.meta.open(newline="", encoding="utf-8") as fh:
        rd = csv.DictReader(fh, delimiter="\t")
        if "inchikey_curated" not in (rd.fieldnames or []):
            print(f"{args.meta.name} 에 `inchikey_curated` 열이 없습니다. "
                  "07_make_queries.py 를 다시 돌리십시오.", file=sys.stderr)
            return 1
        for r in rd:
            curated[r["query_id"]] = r["inchikey_curated"]
            mtype[r["query_id"]] = r["measurement_type"]

    n_written = n_no_key = n_no_smiles = 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.assignment.open(newline="", encoding="utf-8") as fh, \
            args.out.open("w", newline="", encoding="utf-8") as out:
        rd = csv.DictReader(fh, delimiter="\t")
        splits = [c for c in (rd.fieldnames or []) if c != "query_id"]
        w = csv.writer(out, delimiter="\t", lineterminator="\n")
        w.writerow(["query_id", "inchikey_curated", "ligand_smiles", "protein_id",
                    "measurement_type", *splits])
        for r in rd:
            q = r["query_id"]
            key = curated.get(q, "")
            smi = smiles.get(q, "")
            if not key:
                n_no_key += 1
                continue
            if not smi:
                n_no_smiles += 1
                continue
            w.writerow([q, key, smi, prot[q], mtype.get(q, ""),
                        *(r[s] for s in splits)])
            n_written += 1

    print(f"적음: {args.out}  {n_written:,} 행, 분할 {len(splits)} 열")
    print(f"  분할: {', '.join(splits)}")
    if n_no_key:
        print(f"  뺀 행: 큐레이션 키 없음 {n_no_key:,}")
    if n_no_smiles:
        print(f"  뺀 행: SMILES 없음 {n_no_smiles:,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
