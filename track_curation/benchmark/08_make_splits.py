#!/usr/bin/env python3
"""train / cal / test 분할 9 종을 만들어 한 파일에 적습니다.

    python 08_make_splits.py

입력
----
    data/all/bindingdb_all_queries.jsonl       07_make_queries.py 가 만든 쿼리
    data/all/bindingdb_all_queries_meta.tsv    temporal 분할에 쓰는 date_publication
    data/all/ligands_curated.tsv               ligand_smiles -> inchikey_curated (03)
    data/all/ligand_clusters.tsv               inchikey_curated -> sphere_cluster, scaffold_id (03)
    data/all/proteins_grouped.tsv              protein_id -> cluster_30, uniprot_list (04)
    data/all/proteins.fasta                    서열 해시를 protein_id 에 잇는 다리 (04)

출력
----
    data/all/splits_assignment.tsv  query_id 한 줄, 분할 9 열. **이 파일이 동결 대상입니다**
    data/all/splits_summary.tsv   분할별 train / cal / test / drop 수와 양성 비율

**왜 배정 표 한 장인가.** 분할마다 train·cal·test 파일을 따로 쓰면 21 개 파일이 되고 같은
단백질 서열이 27 번 중복됩니다 (서열 평균 길이가 수백 자라 금방 수백 MB 입니다). 배정 표는
몇 MB 이고, 쓸 때 `queries.jsonl` 과 `query_id` 로 join 하면 됩니다. 아래 "읽는 법" 참고.

**3 분할인 이유.** conformal prediction 은 학습에 쓰이지 않은 별도 보정 세트가 필요합니다.
train/test 2 분할로는 조건 A 의 핵심 결과 (coverage 보장 검증) 를 만들 수 없습니다.

**cal 을 holdout 에서 뽑는 이유.** cal 을 train 쪽에서 뽑으면 cold 분할에서 cal 과 test 의
분포가 달라져, coverage 가 깨진 원인이 cold 때문인지 cal 때문인지 가릴 수 없습니다. cal 과
test 를 같은 holdout 에서 반으로 나누면 둘의 분포가 같아집니다.

분할 아홉 종
-----------
| 이름 | 정의 |
| --- | --- |
| `random` | 쌍을 무작위로 나눕니다. 비교 기준선입니다 |
| `cold_drug` | test 의 리간드는 train 에 없습니다 |
| `cold_target` | test 의 단백질은 train 에 없습니다 |
| `cold_both` | 리간드도 단백질도 train 에 없습니다 |
| `temporal` | train 은 경계 연도 전에 발행된 측정, holdout 은 그 이후 |
| `cold_drug_cluster` | test 리간드는 train 리간드와 ECFP4 Tanimoto 0.60 sphere 가 다릅니다 |
| `cold_scaffold` | test 리간드는 train 리간드와 Bemis-Murcko scaffold 가 다릅니다 |
| `cold_target_cluster` | test 단백질은 train 단백질과 `protein_group` 이 다릅니다 |
| `cold_both_cluster` | 리간드 sphere 도 `protein_group` 도 다릅니다. 교차 쌍은 drop |

`cold_both` 는 리간드 집합과 단백질 집합을 각각 둘로 가른 뒤, 양쪽이 모두 train 쪽인 쌍과
양쪽이 모두 holdout 쪽인 쌍만 남깁니다. 한쪽만 겹치는 쌍은 어느 편에도 둘 수 없어 `drop`
으로 적습니다. 이 손실이 cold_both 가 늘 가장 작은 이유입니다.

`temporal` 은 다른 여섯과 성질이 다릅니다. 나머지는 `--train-fraction` 으로 크기를 맞추지만
temporal 은 **경계 연도가 크기를 정합니다.** 발행일을 읽을 수 없는 쌍은 어느 편에도 두지 않고
`drop` 입니다. 날짜 없는 쌍을 train 에 몰아 넣으면 "오래된 것" 이라는 잘못된 신호가 됩니다.

temporal 이 특별한 이유는 **조건 A 와 B·C·D 가 같은 경계를 공유하는 유일한 축**이기 때문입니다.
다른 축은 조건 A 의 학습 분할을 기준으로 정의되므로 LLM 에게도 난이도인지는 검증 전 가정이지만,
발행일은 기준 코퍼스가 무엇이든 같은 뜻입니다. 경계 오른쪽은 조건 A 에게 "학습하지 않은 미래"
이고 LLM 에게 "외웠을 수 없는 구간" 입니다.

**리간드 축은 정체 기준 하나와 유사도 기준 둘입니다.** `cold_drug` 는 같은 InChIKey 만 같은
그룹이라 **가장 느슨한 cold 분할**입니다. `cold_drug_cluster` 와 `cold_scaffold` 는 03 이 만든
그룹을 씁니다. 우리 데이터에서 test 리간드가 train 리간드에게 갖는 최대 Tanimoto 의 중앙값은
random 1.0000, cold_drug 0.8000, cold_scaffold 0.7222, cold_drug_cluster 0.6739 입니다
(`out/leakage_check_08.csv`, 이 배정표에서 전수로 쟀습니다). `out/leakage_check.csv` 는
05 의 쌍 평면 값이라 train 집합이 달라 숫자가 다릅니다. 셋을 같이 적어야 "신규성이 올라가면 깨진다" 는 주장이 한 축 위에
섭니다.

**단백질 축도 이제 정체 기준과 유사도 기준 둘입니다 (2026-12-17, 티켓 02).** 쿼리 메타에
`protein_group` 열이 없는 것은 그대로인데, 그 열이 필요 없습니다. `proteins.fasta` 의 헤더가
`protein_id` 이고 본문이 그 서열이므로, 서열을 정규화해 해시하면 04 의 표로 바로 건너갑니다.
`load_protein_groups` 가 그 다리이고 `05_build_split_tables.py` 와 같은 union-find 를 써서
같은 그룹 id 를 냅니다. 문헌 조사 결과는
`.scratch/benchmark-dataset/research/03-dti-split-protocols.md` 에 있습니다.

**유사도 분할도 정체 묶기를 포함합니다.** 클러스터 id 로만 묶으면 같은 분자가 양쪽에 설 수
있습니다. BindingDB 의 같은 InChIKey 가 SMILES 두 개를 들고 있고 그 둘이 표준화 뒤 다른
`inchikey_curated` 가 되면 scaffold 도 클러스터도 갈라집니다. 이 쿼리 세트에서 scaffold 는
lig 그룹 1,802 개 (쿼리 8,340 건), sphere 는 43 개 (쿼리 189 건) 가 그렇습니다. 그래서
`ligand_groups()` 의 연결 요소에 클러스터 id 를 **세 번째 노드로 넣습니다.** 묶기가 느슨해지는
방향이라 누수가 생기지 않습니다.

리간드는 **InChIKey 와 SMILES 를 둘 다** 보고 묶습니다. 두 키 중 하나라도 같으면 같은 그룹입니다.
InChIKey 만 쓰면 BindingDB 에 같은 SMILES 가 InChIKey 두 개를 들고 있는 행이 있어 cold_drug 가
샙니다. 자세한 것은 `ligand_groups()` 의 docstring 에 있습니다.

읽는 법
------
    import json, pandas as pd

    q = pd.DataFrame(json.loads(l) for l in open("data/queries.jsonl"))
    a = pd.read_csv("data/all/splits_assignment.tsv", sep="\t")
    df = q.merge(a, on="query_id", validate="one_to_one")

    train = df[df.cold_target == "train"]
    cal   = df[df.cold_target == "cal"]
    test  = df[df.cold_target == "test"]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# 새 분할은 뒤에 붙입니다. 기존 열의 자리를 옮기지 않으려는 것입니다. ML 트랙은
# `common_io.py` 가 열 이름으로 읽으므로 순서에 의존하지 않습니다.
SPLIT_NAMES = (
    "random", "cold_drug", "cold_target", "cold_both", "temporal",
    "cold_drug_cluster", "cold_scaffold",
    # 2026-12-17 추가 (티켓 02). 05 의 쌍 표에만 있던 둘입니다. 이제 두 평면의 분할
    # 목록이 같습니다. 다리를 놓는 법은 `load_protein_groups` 를 보십시오.
    "cold_target_cluster", "cold_both_cluster",
)

# 분할 이름 -> (묶음 열, 이 열이 비면 drop 할 열).
CLUSTER_SPLITS = {
    "cold_drug_cluster": ("lig_cluster", "cl"),
    "cold_scaffold": ("lig_scaffold", "sc"),
    "cold_target_cluster": ("tgt_cluster", "tc"),
}


def seq_key(seq: str) -> str:
    """서열 원문을 키로 들고 있으면 메모리가 큽니다. 05 와 같은 해시를 씁니다."""
    return hashlib.blake2b(seq.encode(), digest_size=12).hexdigest()


def pub_year(value: str) -> int | None:
    """`date_publication` 에서 연도만. BindingDB 는 M/D/YYYY 로 적습니다.

    읽히지 않으면 None 이고 temporal 에서 그 쌍은 제외합니다. 이 데이터에는 `//0`,
    `12/28/0` 같은 깨진 값이 실제로 있습니다.
    """
    s = (value or "").strip()
    if not s:
        return None
    tail = s.split("/")[-1].split("-")[0]
    if len(tail) == 4 and tail.isdigit() and 1970 <= int(tail) <= 2027:
        return int(tail)
    return None


def ligand_groups(rows: list[dict], extra: str | None = None) -> dict[int, str]:
    """리간드를 InChIKey 와 SMILES 양쪽으로 묶어 그룹 id 를 돌려줍니다.

    `extra` 를 주면 그 열의 값 (클러스터 id 나 scaffold id) 을 **세 번째 노드**로 같이
    잇습니다. 값이 빈 행은 잇지 않습니다. 그 행은 자기 lig 그룹으로 남고 호출하는 쪽이
    drop 합니다.

    **왜 두 키를 다 보는가.** BindingDB 에는 **같은 SMILES 에 InChIKey 가 두 개** 붙은 행이
    있습니다. 이 쿼리 세트에서 2 건입니다.

        Nc1ncc(CN[C@H]2C[C@@H]2c2ccc(OCc3ccccc3)cc2)s1
            UKYBJIFGAZGUOR-UHFFFAOYSA-N   (ki_129790 등)
            UKYBJIFGAZGUOR-MOPGFXCFSA-N   (ki_99455 등)

    첫 14 자(골격)는 같고 두 번째 블록만 다릅니다. SMILES 에 `[C@H]` 로 입체 정보가 있는데
    한쪽 키에는 그 층이 반영되지 않은 것으로 보이지만 **InChI 명세를 조회해 확인하지는
    않았습니다.** 원인이 무엇이든, InChIKey 만으로 묶으면 같은 분자가 두 그룹이 되어
    cold_drug 의 train 과 test 에 함께 들어갑니다. 실제로 그렇게 새어 ML 트랙의
    `src/splits.py` 점검이 잡았습니다.

    그래서 (InChIKey, SMILES) 를 잇는 그래프의 연결 요소를 그룹으로 씁니다. 두 키 중 어느
    하나라도 같으면 같은 그룹입니다. 묶기가 느슨해지는 방향이므로 누수가 생기지 않습니다.

    2026-12-17 부터 `inchikey` 자리에는 `inchikey_curated` 가 들어가므로, 이 두 키 그래프는
    유일한 방어선이 아니라 이중 방어입니다. 그래도 한 SMILES 에 큐레이션 키가 두 개 붙는
    경우는 여전히 이것만 잡으므로 남겨 둡니다.
    """
    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for r in rows:
        # 세 이름공간이 섞이지 않게 접두사를 붙입니다.
        union(f"k:{r['inchikey']}", f"s:{r['smiles']}")
        if extra and r[extra]:
            union(f"s:{r['smiles']}", f"c:{r[extra]}")

    return {i: find(f"s:{r['smiles']}") for i, r in enumerate(rows)}


def load_curated_keys(path: Path) -> dict[str, str]:
    """`ligand_smiles` -> `inchikey_curated`. 05_build_split_tables.py 의 load_ligands 와
    같은 열을 같은 뜻으로 읽습니다. 두 스크립트가 같은 그룹을 보게 하려는 것입니다."""
    if not path.is_file():
        sys.exit(
            f"큐레이션 리간드 표가 없습니다: {path}\n"
            "먼저 03_standardize_ligands.py 를 돌리십시오."
        )
    out: dict[str, str] = {}
    with path.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            out[r["ligand_smiles"]] = r["inchikey_curated"]
    return out


def load_ligand_clusters(path: Path) -> tuple[dict[str, str], dict[str, str]]:
    """`inchikey_curated` -> (`sphere_cluster`, `scaffold_id`)."""
    if not path.is_file():
        sys.exit(
            f"리간드 클러스터 표가 없습니다: {path}\n"
            "먼저 03_standardize_ligands.py 를 돌리십시오 (`--skip-clusters` 없이)."
        )
    sphere: dict[str, str] = {}
    scaf: dict[str, str] = {}
    with path.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            sphere[r["inchikey_curated"]] = r["sphere_cluster"]
            scaf[r["inchikey_curated"]] = r["scaffold_id"]
    return sphere, scaf


def load_protein_groups(fasta: Path, grouped: Path) -> dict[str, str]:
    """`seq_key(정규화한 서열)` -> `protein_group`. 단백질 축 유사도 분할의 다리입니다.

    04 는 서열에 `protein_id` (sha256 앞 16 자) 로 이름을 붙이고 08 은 `seq_key`
    (blake2b 12 바이트) 로 붙입니다. 두 이름은 서로를 모르므로 `proteins.fasta` 를 거쳐
    잇습니다. 그 파일의 헤더가 `protein_id` 이고 본문이 그 서열이기 때문입니다.

    **정규화가 필요합니다.** fasta 의 서열은 04 가 이미 `strip().upper()` 한 것이라,
    찾는 쪽도 정규화한 서열로 `seq_key` 를 내야 합니다. 이 쿼리 세트의 고유 서열 6,181 개
    가운데 15 개가 원문에 소문자나 공백을 달고 있어 정규화 없이는 안 걸립니다. 정규화하면
    6,181 / 6,181 입니다. 그 15 개가 서로나 다른 서열과 겹치지는 않으므로 `cold_target`
    이 새고 있지는 않았습니다 (2026-12-17 측정, 겹친 단백질 0 개).

    **왜 `cluster_30` 이 아니라 `protein_group` 인가.** MMseqs2 를 `-c 0.8` 로 돌리면
    정렬이 양쪽 길이의 80 % 를 덮어야 같은 클러스터가 됩니다. BindingDB 의 construct 는
    같은 단백질의 조각이라 그 조건을 못 넘기고 다른 클러스터로 갈라집니다. 2026-12-03 에
    그 탓으로 `cold_target_cluster` 의 test 서열 12.9 % 가 train 에 identity 90 % 짝을
    가지고 있었습니다. 그래서 30 % 클러스터**이거나** UniProt 계정을 공유하면 한 그룹으로
    묶습니다. `05_build_split_tables.py` 의 `build_protein_groups` 와 같은 union-find 이고,
    두 평면이 같은 그룹 id 를 내야 하므로 로직을 그대로 옮겼습니다.
    """
    for path in (fasta, grouped):
        if not path.is_file():
            sys.exit(f"단백질 표가 없습니다: {path}\n먼저 04_group_proteins.py 를 돌리십시오.")

    seq_of: dict[str, str] = {}
    name: str | None = None
    buf: list[str] = []
    with fasta.open(encoding="utf-8") as fh:
        for line in fh:
            if line.startswith(">"):
                if name:
                    seq_of[name] = "".join(buf)
                name, buf = line[1:].strip(), []
            else:
                buf.append(line.strip())
    if name:
        seq_of[name] = "".join(buf)

    c30: dict[str, str] = {}
    accs: dict[str, list[str]] = {}
    with grouped.open(newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            c30[r["protein_id"]] = r["cluster_30"]
            accs[r["protein_id"]] = [a for a in r["uniprot_list"].split(";") if a]

    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[min(ra, rb)] = max(ra, rb)

    for pid in c30:
        find(f"P:{pid}")
    for pid, rep in c30.items():
        if rep:
            union(f"P:{pid}", f"C:{rep}")
    for pid, a_list in accs.items():
        for a in a_list:
            union(f"P:{pid}", f"U:{a}")

    out: dict[str, str] = {}
    for pid, seq in seq_of.items():
        if pid in c30:
            out[seq_key(seq)] = f"G_{find('P:' + pid)[2:]}"
    return out


def load_rows(q_path: Path, m_path: Path, lig_path: Path, cl_path: Path,
              prot_path: Path, fasta_path: Path) -> list[dict]:
    if not q_path.is_file():
        sys.exit(f"쿼리 파일이 없습니다: {q_path}\n먼저 07_make_queries.py 를 돌리십시오.")
    if not m_path.is_file():
        sys.exit(f"메타데이터가 없습니다: {m_path}\n먼저 07_make_queries.py 를 돌리십시오.")

    with m_path.open(newline="", encoding="utf-8") as fh:
        meta = {r["query_id"]: r for r in csv.DictReader(fh, delimiter="\t")}

    # SMILES 로 두 번 타고 들어갑니다: ligand_smiles -> inchikey_curated -> 클러스터.
    # 개체 id 와 클러스터 join 에 둘 다 큐레이션 키를 쓰므로 키 공간이 하나입니다.
    key_of = load_curated_keys(lig_path)
    group_of = load_protein_groups(fasta_path, prot_path)

    rows = []
    with q_path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            d = json.loads(line)
            m = meta.get(d["query_id"])
            if m is None:
                sys.exit(
                    f"{d['query_id']} 가 메타데이터에 없습니다. 두 파일이 같은 실행에서 "
                    "나온 것이 아닙니다. 05_make_queries.py 를 다시 돌리십시오."
                )
            # `tgt` 는 원문 서열의 해시이고 `tc` 는 정규화한 서열로 찾은 그룹입니다.
            # 두 해시가 다른 서열이 15 개 있어 찾는 쪽만 정규화합니다. `tgt` 를 바꾸면
            # 이미 동결한 `cold_target` 배정이 통째로 달라지므로 건드리지 않습니다.
            tc = group_of.get(seq_key(d["sequence"].strip().upper()), "")
            rows.append(
                {
                    "query_id": d["query_id"],
                    "truth": bool(d["truth"]),
                    "smiles": d["smiles"],
                    "inchikey": key_of.get(d["smiles"], "") or d["smiles"],
                    # lig 는 아래 ligand_groups() 가 채웁니다.
                    "lig": "",
                    "tgt": seq_key(d["sequence"]),
                    "tc": tc,
                    "tgt_cluster": tc or seq_key(d["sequence"]),
                    "year": pub_year(m.get("date_publication", "")),
                    # 교환 가능성 진단용입니다. cal 과 test 에서 이 둘의 비율이
                    # 어긋나면 신규성 분포가 같아도 가정이 깨진 것입니다.
                    "mtype_is_kd": (m.get("measurement_type", "") or "").strip().lower() == "kd",
                    "censored": (m.get("label_source", "") or "") != "exact",
                    # 아래 세 줄은 클러스터 표를 붙인 뒤 채웁니다.
                    "cl": "",
                    "sc": "",
                    "lig_cluster": "",
                    "lig_scaffold": "",
                }
            )
    if not rows:
        sys.exit(f"쿼리 파일이 비어 있습니다: {q_path}")
    rows.sort(key=lambda r: r["query_id"])  # 순서를 고정합니다.

    n_no_tc = sum(1 for r in rows if not r["tc"])
    if n_no_tc:
        print(f"  protein_group 없음 {n_no_tc:,}   (단백질 축 유사도 분할에서 drop 합니다)")

    sphere, scaf = load_ligand_clusters(cl_path)
    n_no_key = n_no_cl = n_no_sc = 0
    for r in rows:
        k = key_of.get(r["smiles"], "")
        if not k:
            n_no_key += 1
            continue
        r["cl"] = sphere.get(k, "")
        r["sc"] = scaf.get(k, "")
        if not r["cl"]:
            n_no_cl += 1
        if not r["sc"]:
            n_no_sc += 1
    if n_no_key or n_no_cl or n_no_sc:
        print(
            f"  클러스터 미해결: inchikey_curated 없음 {n_no_key:,}   "
            f"sphere_cluster 없음 {n_no_cl:,}   scaffold_id 없음 {n_no_sc:,}   "
            "(해당 분할에서 drop 합니다)"
        )

    for field, extra in (("lig", None), ("lig_cluster", "cl"), ("lig_scaffold", "sc")):
        groups = ligand_groups(rows, extra)
        for i, r in enumerate(rows):
            r[field] = groups[i]
    return rows


def split_random(rows, frac, rng):
    idx = list(range(len(rows)))
    rng.shuffle(idx)
    cut = int(len(idx) * frac)
    return idx[:cut], idx[cut:], 0


def split_by_group(rows, field, frac, rng, require: str | None = None):
    """그룹째로 나눕니다. 같은 키의 쌍은 train 과 holdout 에 섞이지 않습니다.

    `require` 를 주면 그 열이 빈 쌍을 **drop** 합니다. 클러스터 id 가 없는 쌍을 단독 그룹으로
    두면 cold 성질을 잃고 조용히 random 쌍이 됩니다. temporal 이 날짜 없는 쌍을 빼는 것과
    같은 규칙입니다. `05_build_split_tables.py` 는 단독 그룹으로 두고 경고만 찍습니다.
    여기서는 빼는 쪽을 택했습니다.
    """
    groups: dict[str, list[int]] = {}
    dropped = 0
    for i, r in enumerate(rows):
        if require and not r[require]:
            dropped += 1
            continue
        groups.setdefault(r[field], []).append(i)

    keys = sorted(groups)
    rng.shuffle(keys)
    target = (len(rows) - dropped) * frac

    train: list[int] = []
    holdout: list[int] = []
    for k in keys:
        (train if len(train) < target else holdout).extend(groups[k])
    return train, holdout, dropped


def split_cold_both(rows, frac, rng, lig_field="lig", tgt_field="tgt",
                    require: tuple[str, ...] = ()):
    """두 축을 동시에 가릅니다. 한쪽만 걸치는 쌍은 어느 편에도 못 두므로 drop 입니다.

    `require` 의 열이 빈 쌍도 drop 입니다. `cold_both_cluster` 가 클러스터 id 없는 쌍을
    빼는 데 씁니다. `split_by_group` 의 `require` 와 같은 규칙입니다.

    `require` 가 비면 `live` 가 전체라서 `cold_both` 의 결과는 바뀌지 않습니다.
    rng 도 같은 상태에서 같은 목록을 섞습니다.
    """
    live = [i for i, r in enumerate(rows) if all(r[c] for c in require)]
    lig = sorted({rows[i][lig_field] for i in live})
    tgt = sorted({rows[i][tgt_field] for i in live})
    rng.shuffle(lig)
    rng.shuffle(tgt)

    # 쌍 수가 두 집합의 곱에 비례하므로, 비율의 제곱근으로 가릅니다.
    f = frac**0.5
    lig_train = set(lig[: max(1, int(len(lig) * f))])
    tgt_train = set(tgt[: max(1, int(len(tgt) * f))])

    train, holdout, dropped = [], [], len(rows) - len(live)
    for i in live:
        r = rows[i]
        in_lig = r[lig_field] in lig_train
        in_tgt = r[tgt_field] in tgt_train
        if in_lig and in_tgt:
            train.append(i)
        elif not in_lig and not in_tgt:
            holdout.append(i)
        else:
            dropped += 1
    return train, holdout, dropped


def split_temporal(rows, cutoff):
    train, holdout, dropped = [], [], 0
    for i, r in enumerate(rows):
        if r["year"] is None:
            dropped += 1
        elif r["year"] < cutoff:
            train.append(i)
        else:
            holdout.append(i)
    return train, holdout, dropped


def cut_holdout(holdout, test_fraction, rng):
    """holdout 을 cal 과 test 로 나눕니다."""
    h = list(holdout)
    rng.shuffle(h)
    cut = int(len(h) * (1 - test_fraction))
    return h[:cut], h[cut:]


def share(rows, part, field) -> float:
    """`part` 안에서 `field` 가 참인 비율입니다. cal 과 test 를 견주는 데 씁니다.

    coverage 보장은 cal 과 test 가 교환 가능하다는 가정 위에 섭니다. 신규성 분포가 같아도
    측정종 구성이나 검열 비율이 어긋나 있으면 결합 분포는 다릅니다. 그래서 둘 다 적습니다.
    05 의 쌍 표가 `kd_share` 로 이것을 보고하고 있었는데, 분할을 08 로 모으면서 여기로
    옮겼습니다. 분할을 만드는 쪽이 균형도 보고하는 편이 맞습니다.
    """
    if not part:
        return 0.0
    return round(sum(bool(rows[i][field]) for i in part) / len(part), 4)


def pos_rate(rows, part) -> float:
    if not part:
        return 0.0
    return round(sum(rows[i]["truth"] for i in part) / len(part), 4)


def main() -> None:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--queries", type=Path,
                   default=HERE / "data" / "all" / "bindingdb_all_queries.jsonl")
    p.add_argument("--meta", type=Path,
                   default=HERE / "data" / "all" / "bindingdb_all_queries_meta.tsv")
    p.add_argument("--ligands", type=Path,
                   default=HERE / "data" / "all" / "ligands_curated.tsv",
                   help="03 의 출력. ligand_smiles -> inchikey_curated")
    p.add_argument("--ligand-clusters", type=Path,
                   default=HERE / "data" / "all" / "ligand_clusters.tsv",
                   help="03 의 출력. inchikey_curated -> sphere_cluster, scaffold_id")
    p.add_argument("--proteins", type=Path,
                   default=HERE / "data" / "all" / "proteins_grouped.tsv",
                   help="04 의 출력. protein_id -> cluster_30, uniprot_list")
    p.add_argument("--fasta", type=Path,
                   default=HERE / "data" / "all" / "proteins.fasta",
                   help="04 의 출력. 서열 해시를 protein_id 에 잇는 다리")
    p.add_argument("--out-dir", type=Path, default=HERE / "data" / "all")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument(
        "--train-fraction",
        type=float,
        # 2026-12-16 에 0.6 에서 올렸습니다. 70 / 15 / 15 는 2026-12-11 에 이미 결정으로
        # 기록돼 있었는데 이 기본값만 따라오지 않고 있었습니다.
        #
        # **이 값이 70/15/15 를 주는 분할은 일곱 중 다섯뿐입니다.** `cold_both` 와
        # `cold_both_cluster` 는 두 축을 각각 `frac**0.5` 로 가르므로 train 은 0.70 이
        # 되지만 holdout 은 `(1-0.7**0.5)**2 = 0.027` 이고, 교차 쌍은 drop 입니다.
        # `temporal` 은 이 값을 아예 안 읽습니다. 경계 연도가 크기를 정합니다.
        default=0.7,
        help="train 이 차지하는 비율. 나머지가 holdout. temporal 에는 적용되지 않습니다",
    )
    p.add_argument(
        "--test-fraction-of-holdout",
        type=float,
        default=0.5,
        help="holdout 을 cal 과 test 로 나누는 비율",
    )
    p.add_argument(
        "--cutoff-year",
        type=int,
        default=2025,
        help="temporal 의 경계 연도. 이 연도 이상이 holdout 입니다",
    )
    args = p.parse_args()

    rows = load_rows(args.queries, args.meta, args.ligands, args.ligand_clusters,
                     args.proteins, args.fasta)
    ids = [r["query_id"] for r in rows]
    n_lig = len({r["lig"] for r in rows})
    n_tgt = len({r["tgt"] for r in rows})

    print(f"쿼리 {len(rows):,}   고유 리간드 (그룹) {n_lig:,}   고유 단백질 (서열) {n_tgt:,}")
    print(f"리간드 sphere 그룹 {len({r['lig_cluster'] for r in rows}):,}   "
          f"scaffold 그룹 {len({r['lig_scaffold'] for r in rows}):,}")
    print(f"양성 {sum(r['truth'] for r in rows):,} ({pos_rate(rows, range(len(rows))):.1%})")
    print(f"seed {args.seed}   train_fraction {args.train_fraction}   경계 연도 {args.cutoff_year}\n")

    assignment: dict[str, dict[str, str]] = {qid: {} for qid in ids}
    summary = []

    for name in SPLIT_NAMES:
        rng = random.Random(args.seed)
        if name == "random":
            train, holdout, dropped = split_random(rows, args.train_fraction, rng)
        elif name == "cold_drug":
            train, holdout, dropped = split_by_group(rows, "lig", args.train_fraction, rng)
        elif name == "cold_target":
            train, holdout, dropped = split_by_group(rows, "tgt", args.train_fraction, rng)
        elif name == "cold_both":
            train, holdout, dropped = split_cold_both(rows, args.train_fraction, rng)
        elif name == "cold_both_cluster":
            train, holdout, dropped = split_cold_both(
                rows, args.train_fraction, rng,
                lig_field="lig_cluster", tgt_field="tgt_cluster", require=("cl", "tc"),
            )
        elif name in CLUSTER_SPLITS:
            field, require = CLUSTER_SPLITS[name]
            train, holdout, dropped = split_by_group(
                rows, field, args.train_fraction, rng, require=require
            )
        else:
            train, holdout, dropped = split_temporal(rows, args.cutoff_year)

        cal, test = cut_holdout(holdout, args.test_fraction_of_holdout, rng)

        assigned = set()
        for part, label in ((train, "train"), (cal, "cal"), (test, "test")):
            for i in part:
                assignment[ids[i]][name] = label
                assigned.add(i)
        for i in range(len(rows)):
            if i not in assigned:
                assignment[ids[i]][name] = "drop"

        summary.append(
            {
                "split": name,
                "train": len(train),
                "cal": len(cal),
                "test": len(test),
                "drop": dropped,
                "train_pos_rate": pos_rate(rows, train),
                "cal_pos_rate": pos_rate(rows, cal),
                "test_pos_rate": pos_rate(rows, test),
                "n_train_ligands": len({rows[i]["lig"] for i in train}),
                "n_train_targets": len({rows[i]["tgt"] for i in train}),
                "n_test_ligands": len({rows[i]["lig"] for i in test}),
                "n_test_targets": len({rows[i]["tgt"] for i in test}),
                "train_kd_share": share(rows, train, "mtype_is_kd"),
                "cal_kd_share": share(rows, cal, "mtype_is_kd"),
                "test_kd_share": share(rows, test, "mtype_is_kd"),
                "train_censored_share": share(rows, train, "censored"),
                "cal_censored_share": share(rows, cal, "censored"),
                "test_censored_share": share(rows, test, "censored"),
            }
        )
        s = summary[-1]
        gap_kd = abs(s["cal_kd_share"] - s["test_kd_share"]) * 100
        gap_ce = abs(s["cal_censored_share"] - s["test_censored_share"]) * 100
        print(
            f"{name:<19} train {len(train):>7,}  cal {len(cal):>6,}  test {len(test):>6,}  "
            f"drop {dropped:>7,}   test 양성 {pos_rate(rows, test):.1%}   "
            f"cal-test 어긋남 Kd {gap_kd:.2f}pp 검열 {gap_ce:.2f}pp"
        )

    # 누수 점검. cold 분할이 실제로 cold 인지 확인합니다.
    print("\n누수 점검 (train 과 test 가 공유하는 키의 수. cold 는 0 이어야 합니다)")
    for name, fields in (
        ("cold_drug", ("lig",)),
        ("cold_target", ("tgt",)),
        ("cold_both", ("lig", "tgt")),
        ("cold_drug_cluster", ("lig", "lig_cluster", "cl")),
        ("cold_scaffold", ("lig", "lig_scaffold", "sc")),
        ("cold_target_cluster", ("tgt", "tgt_cluster", "tc")),
        ("cold_both_cluster", ("lig", "tgt", "lig_cluster", "tgt_cluster")),
    ):
        for field in fields:
            tr = {r[field] for r in rows if assignment[r["query_id"]][name] == "train"}
            te = {r[field] for r in rows if assignment[r["query_id"]][name] == "test"}
            shared = len(tr & te)
            flag = "OK" if shared == 0 else "누수"
            print(f"  {name:<12} {field:<4} 공유 {shared:>6,}  {flag}")
            if shared:
                sys.exit(f"{name} 의 {field} 가 누수되었습니다. 코드를 고쳐야 합니다.")

    args.out_dir.mkdir(parents=True, exist_ok=True)
    a_path = args.out_dir / "splits_assignment.tsv"
    s_path = args.out_dir / "splits_summary.tsv"

    with a_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, delimiter="\t", lineterminator="\n")
        w.writerow(["query_id", *SPLIT_NAMES])
        for qid in ids:
            w.writerow([qid, *(assignment[qid][n] for n in SPLIT_NAMES)])

    with s_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(summary[0]), delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(summary)

    print(f"\n{a_path.name}: {len(ids):,} 행, 분할 {len(SPLIT_NAMES)} 열")
    print(f"{s_path.name}: 분할별 요약 {len(summary)} 행")
    print(f"중앙값 train 크기 {statistics.median(s['train'] for s in summary):,.0f}")


if __name__ == "__main__":
    main()
