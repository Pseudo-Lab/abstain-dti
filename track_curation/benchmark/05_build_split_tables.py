#!/usr/bin/env python3
"""공유용 분할 테이블을 만듭니다. 측정 단위 표 하나, 쌍 단위 표 하나, 퍼짐 플래그 표 하나.

    python 05_build_split_tables.py

입력
----
    data/all/bindingdb_kdki.tsv      02_build_kdki.py
    data/all/ligands_curated.tsv     03_standardize_ligands.py
    data/all/ligand_clusters.tsv     03_standardize_ligands.py
    data/all/proteins_grouped.tsv    04_group_proteins.py

출력 (모두 `data/all/splits/`)
----
    measurements.tsv            측정 한 줄. SMILES, 서열, 측정종, 값, 큐레이션 키, 클러스터, 분할
    pairs.tsv                   쌍 한 줄. 대표값은 **정확값의 중앙값**, 퍼짐은 max - min (p 척도)
    pairs_flagged_spread.tsv    퍼짐이 2 p 단위를 넘는 쌍의 측정 전부 + 메타데이터
    splits_summary.tsv          분할별 크기와 균형 지표
    README.md                   열 설명

쌍의 정의
--------
쌍 = (`inchikey_curated`, `protein_id`, `measurement_type`) 입니다. **Kd 와 Ki 를 섞지 않습니다**
(2026-12-03 사용자 결정). 근거는 Curate-DTI 가 네 종점을 분리하는 이유 서술과 Landrum & Riniker
(JCIM 2024) 의 "문헌 assay 를 섞으면 Ki 도 IC50 만큼 잡음이 난다" 는 측정입니다.

검열값 처리
---------
부등호 행을 **버리지 않습니다.** 대표값은 정확값 (`qualifier` 가 빈 행) 만의 중앙값이고,
정확값이 하나도 없는 쌍은 대표값이 비며 `no_exact_value` 플래그가 붙습니다. 쌍마다 정확 /
오른쪽 검열 (`>`) / 왼쪽 검열 (`<`) 개수를 셉니다. Curate-DTI 의 규칙과 같습니다.
"Inequality-qualified measurements were retained as experimental evidence but were not treated as
exact regression observations."

p 척도
-----
`p = 9 - log10(value_nm)` 입니다. Kd 에는 pKd, Ki 에는 pKi 로 읽습니다. 값이 0 이거나 음수인 행은
p 를 비우고 `bad_value` 플래그를 답니다.

분할 여덟 종
----------
| 이름 | 묶음 단위 | 성질 |
| --- | --- | --- |
| `random` | 없음 (측정종 x p 사분위로 층화) | 기준선 |
| `cold_drug` | 큐레이션 InChIKey | 정체 기준 |
| `cold_target` | 고유 서열 | 정체 기준 |
| `cold_both` | 둘 다 | 정체 기준, 교차 쌍은 drop |
| `cold_drug_cluster` | ECFP4 Tanimoto 0.60 sphere exclusion | 유사도 기준 |
| `cold_scaffold` | Bemis-Murcko scaffold | 유사도 기준 |
| `cold_target_cluster` | MMseqs2 30 % 클러스터를 UniProt 계정으로 한 번 더 묶은 그룹 | 유사도 기준 |
| `cold_both_cluster` | 위 둘 | 유사도 기준, 교차 쌍은 drop |

각 분할은 `train` / `cal` / `test` 세 칸입니다. `cal` 은 conformal prediction 의 보정 세트이고
test 와 같은 신규성 영역에서 뽑습니다 (`08_make_splits.py` 와 같은 근거).

**균형을 맞추는 방법.** 그룹 기준 분할은 그룹을 큰 것부터 훑어 "목표 대비 가장 모자란 칸" 에
넣습니다 (greedy). 크기는 이렇게 맞고, 측정종 비율과 p 분포는 강제하지 않고 `splits_summary.tsv`
에 보고합니다. `random` 만 (측정종 x p 사분위) 층화로 분포까지 맞춥니다.

Sasquatch 에서 돌릴 때
--------------------
    sbatch -A rsc -p cpu-core -c 8 --mem=64G -t 02:00:00 --wrap \
      "/path/to/envs/abstain-dti/bin/python 05_build_split_tables.py"
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import math
import random as rnd
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "all"
DEFAULT_OUT = DATA / "splits"
SEED = 20261203
FRACTIONS = {"train": 0.70, "cal": 0.15, "test": 0.15}
SPREAD_FLAG_P = 2.0
IMPLAUSIBLE_HIGH_NM = 1e8   # 0.1 M
IMPLAUSIBLE_LOW_NM = 1e-4   # 0.1 fM
FP_RADIUS_FIG = 2
FP_BITS_FIG = 2048

csv.field_size_limit(10_000_000)

SPLITS = [
    ("random", None, None),
    ("cold_drug", "inchikey_curated", None),
    ("cold_target", "protein_id", None),
    ("cold_both", "inchikey_curated", "protein_id"),
    ("cold_drug_cluster", "ligand_cluster", None),
    ("cold_scaffold", "scaffold_id", None),
    ("cold_target_cluster", "protein_group", None),
    ("cold_both_cluster", "ligand_cluster", "protein_group"),
]


def p_scale(value_nm: float) -> float:
    return 9.0 - math.log10(value_nm)


def stable_key(name: str) -> int:
    return int(hashlib.sha256(name.encode()).hexdigest()[:12], 16)


def assign_groups(stats: dict[str, dict]) -> dict[str, str]:
    """그룹을 큰 것부터 '가장 모자란 칸' 에 넣습니다. 결정적입니다.

    모자람을 세 축으로 함께 봅니다. 쌍 수, Kd 쌍 수, p 값의 합입니다. 각자의 총합으로 나눠
    단위를 없앤 뒤 무게를 달리 줍니다. **크기가 주 축이고 나머지는 동률 깨기입니다.**

    크기는 먼저 맞추고 나머지는 동률 구간에서만 씁니다. 세 축에 같은 무게를 주면 크기가 깨집니다.
    2026-12-03 에 같은 무게로 돌려 보니
    cold_target 의 train 이 77.6 % 가 되었습니다 (목표 70 %). Kd 비율과 친화도 평균은
    그룹 단위 분할에서 완전히 맞출 수 없습니다. 어떤 단백질 패밀리는 Kd 만, 어떤 쪽은 Ki 만
    들고 있어 그룹을 쪼개지 않는 한 비율이 따라오지 않습니다. 그래서 크기를 맞추고
    남는 치우침은 `splits_summary.tsv` 에 그대로 보고합니다.

    `stats[group]` 은 `{"n": 쌍 수, "kd": Kd 쌍 수, "p": p 값 합}` 입니다.
    """
    tolerance = 0.002  # 크기 모자람이 이 비율 안에서 같으면 '동률' 로 봅니다
    totals = {
        "n": sum(s["n"] for s in stats.values()) or 1,
        "kd": sum(s["kd"] for s in stats.values()) or 1,
        "p": sum(s["p"] for s in stats.values()) or 1.0,
    }
    target = {b: {k: f * totals[k] for k in totals} for b, f in FRACTIONS.items()}
    have = {b: {k: 0.0 for k in totals} for b in FRACTIONS}
    out: dict[str, str] = {}
    order = sorted(stats.items(), key=lambda kv: (-kv[1]["n"], stable_key(kv[0])))
    for g, s in order:
        def deficit(b: str, k: str) -> float:
            return (target[b][k] - have[b][k]) / totals[k]
        best_size = max(deficit(b, "n") for b in FRACTIONS)
        # 크기 모자람이 사실상 같은 칸들만 후보로 두고, 그 안에서 Kd 와 p 로 고릅니다.
        cands = [b for b in FRACTIONS if deficit(b, "n") >= best_size - tolerance]
        bucket = max(cands, key=lambda b: (deficit(b, "kd") + 0.5 * deficit(b, "p"),
                                           -stable_key(b)))
        out[g] = bucket
        for k in totals:
            have[bucket][k] += s["n"] if k == "n" else s[k]
    return out


def group_stats(pair_rows, col: str, fallback: str) -> dict[str, dict]:
    """묶음 열 하나로 그룹별 (쌍 수, Kd 쌍 수, p 합) 을 셉니다."""
    stats: dict[str, dict] = {}
    for r in pair_rows:
        g = r[col] or f"{fallback}{r['pair_id']}"
        s = stats.get(g)
        if s is None:
            s = stats[g] = {"n": 0, "kd": 0, "p": 0.0}
        s["n"] += 1
        if r["measurement_type"] == "Kd":
            s["kd"] += 1
        if r["p_value"] is not None:
            s["p"] += r["p_value"]
    return stats


def assign_stratified(pairs: list[dict]) -> dict[str, str]:
    """random 분할. (측정종 x p 사분위) 안에서 비율대로 나눕니다."""
    ps = [r["p_value"] for r in pairs if r["p_value"] is not None]
    qs = statistics.quantiles(ps, n=4) if len(ps) >= 4 else [0, 0, 0]

    def bin_of(r):
        p = r["p_value"]
        if p is None:
            return (r["measurement_type"], "na")
        q = 0 if p <= qs[0] else 1 if p <= qs[1] else 2 if p <= qs[2] else 3
        return (r["measurement_type"], q)

    strata: dict[tuple, list[str]] = defaultdict(list)
    for r in pairs:
        strata[bin_of(r)].append(r["pair_id"])
    out: dict[str, str] = {}
    for key, ids in sorted(strata.items(), key=lambda kv: str(kv[0])):
        ids = sorted(ids)
        rnd.Random(SEED + stable_key(str(key))).shuffle(ids)
        n = len(ids)
        n_train = int(round(n * FRACTIONS["train"]))
        n_cal = int(round(n * FRACTIONS["cal"]))
        for i, pid in enumerate(ids):
            out[pid] = "train" if i < n_train else "cal" if i < n_train + n_cal else "test"
    return out


def load_ligands(path: Path):
    """ligand_smiles -> (큐레이션 키, 큐레이션 SMILES, 플래그)"""
    key_of: dict[str, str] = {}
    cur_smiles: dict[str, str] = {}
    flags: dict[str, str] = {}
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            smi = r["ligand_smiles"]
            key_of[smi] = r["inchikey_curated"]
            if r["inchikey_curated"] and r["inchikey_curated"] not in cur_smiles:
                cur_smiles[r["inchikey_curated"]] = r["curated_smiles"]
            if r["flags"]:
                flags[smi] = r["flags"]
    return key_of, cur_smiles, flags


def load_ligand_clusters(path: Path):
    sphere: dict[str, str] = {}
    scaf: dict[str, str] = {}
    if not path.exists():
        print(f"  경고: 리간드 클러스터 파일이 없습니다 ({path}). "
              f"`cold_drug_cluster` 와 `cold_scaffold` 는 쓸 수 없습니다. "
              f"03_standardize_ligands.py 를 먼저 돌리십시오", file=sys.stderr)
        return sphere, scaf
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            sphere[r["inchikey_curated"]] = r["sphere_cluster"]
            scaf[r["inchikey_curated"]] = r["scaffold_id"]
    return sphere, scaf


def load_proteins(path: Path):
    c30: dict[str, str] = {}
    c50: dict[str, str] = {}
    flags: dict[str, str] = {}
    accs: dict[str, list] = {}
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            c30[r["protein_id"]] = r["cluster_30"]
            c50[r["protein_id"]] = r["cluster_50"]
            flags[r["protein_id"]] = r["flags"]
            accs[r["protein_id"]] = [a for a in r["uniprot_list"].split(";") if a]
    return c30, c50, flags, accs


def build_protein_groups(c30: dict, prot_acc: dict) -> dict[str, str]:
    """같은 30 % 클러스터이거나 같은 UniProt 계정을 공유하면 한 그룹으로 묶습니다.

    **왜 클러스터만으로 부족한가.** MMseqs2 `easy-cluster` 를 `-c 0.8` 로 돌리면 정렬이 양쪽
    길이의 80 % 를 덮어야 같은 클러스터가 됩니다. BindingDB 의 construct 는 같은 단백질의
    조각이라 이 조건을 못 넘기고 **다른 클러스터로 갈라집니다.** 그래서 클러스터 기준으로
    잘라도 사실상 같은 단백질이 train 과 test 양쪽에 남습니다.

    2026-12-03 측정이 그것을 보여 주었습니다. `cold_target_cluster` 의 test 서열 가운데
    12.9 %가 train 에 identity 90 % 이상인 상대를 가지고 있었습니다 (`out/leakage_check.csv`).

    그래서 계정으로 한 번 더 묶습니다. 계정이 같으면 construct 든 변이체든 한 그룹입니다.
    계정이 없는 서열 (490 개) 은 자기 클러스터만 따릅니다.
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
            parent[min(ra, rb)] = max(ra, rb)

    for pid in c30:
        find(f"P:{pid}")
    for pid, rep in c30.items():
        if rep:
            union(f"P:{pid}", f"C:{rep}")
    for pid, accs in prot_acc.items():
        for a in accs:
            union(f"P:{pid}", f"U:{a}")
    return {pid: f"G_{find('P:' + pid)[2:]}" for pid in c30}


def protein_id(seq: str) -> str:
    return hashlib.sha256(seq.strip().upper().encode()).hexdigest()[:16]


MEAS_FIELDS = [
    "measurement_id", "pair_id", "ligand_smiles", "target_sequence", "measurement_type",
    "value_nm", "qualifier", "p_value", "inchikey_curated", "ligand_cluster",
    "scaffold_id", "protein_id", "protein_cluster_30", "protein_cluster_50",
    "protein_group", "pmid", "ph", "temp_c", "curation_source", "date_publication",
] + [s[0] for s in SPLITS]

PAIR_FIELDS = [
    "pair_id", "inchikey_curated", "ligand_smiles", "protein_id", "target_sequence",
    "measurement_type", "n_measurements", "n_exact", "n_right_censored", "n_left_censored",
    "n_implausible", "value_nm", "p_value", "p_min", "p_max", "p_spread",
    "p_min_all", "p_max_all", "p_spread_all",
    "n_articles", "ligand_cluster", "scaffold_id",
    "protein_cluster_30", "protein_cluster_50", "protein_group", "uniprot_list", "organism",
    "ligand_flags", "protein_flags", "pair_flags",
] + [s[0] for s in SPLITS]

FLAGGED_FIELDS = [
    "pair_id", "inchikey_curated", "protein_id", "measurement_type", "n_exact",
    "p_spread", "p_median", "value_nm", "qualifier", "p_value",
    "pmid", "article_doi", "ph", "temp_c", "curation_source", "date_publication",
    "organism", "target_name", "reactant_set_id",
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in-tsv", type=Path, default=DATA / "bindingdb_kdki.tsv")
    ap.add_argument("--ligands", type=Path, default=DATA / "ligands_curated.tsv")
    ap.add_argument("--ligand-clusters", type=Path, default=DATA / "ligand_clusters.tsv")
    ap.add_argument("--proteins", type=Path, default=DATA / "proteins_grouped.tsv")
    ap.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--spread-threshold", type=float, default=SPREAD_FLAG_P)
    ap.add_argument("--no-sequence", action="store_true",
                    help="서열 열을 비워 파일을 작게 만듭니다. protein_id 로 join 하십시오")
    ap.add_argument("--figures", action="store_true", help="퍼짐 분포 그림을 그립니다")
    args = ap.parse_args()

    for p in (args.in_tsv, args.ligands, args.proteins):
        if not p.exists():
            print(f"입력이 없습니다: {p}", file=sys.stderr)
            return 1

    print("리간드·단백질 표 읽기", flush=True)
    key_of, cur_smiles, lig_flags = load_ligands(args.ligands)
    sphere, scaf = load_ligand_clusters(args.ligand_clusters)
    c30, c50, prot_flags, prot_acc = load_proteins(args.proteins)
    prot_group = build_protein_groups(c30, prot_acc)
    print(f"  단백질 그룹 {len(set(prot_group.values())):,} 개 "
          f"(클러스터 {len(set(v for v in c30.values() if v)):,} 개를 계정으로 더 묶음)", flush=True)
    print(f"  리간드 {len(key_of):,} SMILES, 큐레이션 키 {len(cur_smiles):,}, "
          f"sphere {len(set(sphere.values())):,}, 단백질 {len(c30):,}", flush=True)

    print("1 차 통과. 쌍 집계", flush=True)
    pairs: dict[str, dict] = {}
    skipped = Counter()
    n_rows = 0
    with open(args.in_tsv, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            n_rows += 1
            smi = (r["ligand_smiles"] or "").strip()
            seq = (r["target_sequence"] or "").strip().upper()
            mtype = (r["measurement_type"] or "").strip()
            if not smi or not seq or not mtype:
                skipped["missing_field"] += 1
                continue
            key = key_of.get(smi, "")
            if not key:
                skipped["no_curated_key"] += 1
                continue
            pid = protein_id(seq)
            pair_id = f"{key}|{pid}|{mtype}"
            d = pairs.get(pair_id)
            if d is None:
                d = pairs[pair_id] = {
                    "pair_id": pair_id,
                    "inchikey_curated": key,
                    "protein_id": pid,
                    "measurement_type": mtype,
                    "sequence": seq,
                    "exact_p": [],
                    "all_p": [],
                    "exact_nm": [],
                    "all_nm": [],
                    "n_measurements": 0,
                    "n_exact": 0,
                    "n_gt": 0,
                    "n_lt": 0,
                    "articles": set(),
                    "uniprots": set(),
                    "organisms": set(),
                    "bad_value": 0,
                    "implausible": 0,
                }
            d["n_measurements"] += 1
            q = (r["qualifier"] or "").strip()
            if q == ">":
                d["n_gt"] += 1
            elif q == "<":
                d["n_lt"] += 1
            else:
                d["n_exact"] += 1
            try:
                v = float(r["value_nm"])
            except (TypeError, ValueError):
                v = 0.0
            if v > 0:
                p = p_scale(v)
                d["all_p"].append(p)
                d["all_nm"].append(v)
                if not q:
                    d["exact_p"].append(p)
                    d["exact_nm"].append(v)
                # 0.1 M 이상이나 0.1 fM 이하는 친화도로 보기 어렵습니다. 입력 전체에서
                # 616 건과 35 건입니다 (2026-12-03). "결합 없음" 을 부등호 대신 큰 숫자로
                # 적어 넣은 행이 섞여 있습니다. 값은 그대로 두고 플래그만 답니다.
                if v >= IMPLAUSIBLE_HIGH_NM or v <= IMPLAUSIBLE_LOW_NM:
                    d["implausible"] += 1
            else:
                d["bad_value"] += 1
            if r["pmid"]:
                d["articles"].add(r["pmid"])
            elif r["article_doi"]:
                d["articles"].add(r["article_doi"])
            if r["uniprot_swissprot"]:
                d["uniprots"].add(r["uniprot_swissprot"].strip())
            if r["organism"]:
                d["organisms"].add(r["organism"].strip())
            if n_rows % 200000 == 0:
                print(f"  {n_rows:,} 행", flush=True)
    print(f"  측정 {n_rows:,} 행, 쌍 {len(pairs):,} 개, 건너뜀 {dict(skipped)}", flush=True)

    # 쌍마다 대표값과 퍼짐.
    pair_rows = []
    for pair_id, d in pairs.items():
        exact = d["exact_p"]
        allp = d["all_p"]
        flags = []
        if d["n_exact"] == 0:
            flags.append("no_exact_value")
        if d["bad_value"]:
            flags.append("bad_value")
        if d["implausible"]:
            flags.append("implausible_value")
        if d["n_gt"] and d["n_exact"]:
            flags.append("mixed_exact_and_right_censored")
        if len(d["articles"]) > 1:
            flags.append("multiple_articles")
        spread = (max(exact) - min(exact)) if len(exact) > 1 else None
        spread_all = (max(allp) - min(allp)) if len(allp) > 1 else None
        if spread is not None and spread > args.spread_threshold:
            flags.append("wide_spread")
        key = d["inchikey_curated"]
        pair_rows.append({
            "pair_id": pair_id,
            "inchikey_curated": key,
            "ligand_smiles": cur_smiles.get(key, ""),
            "protein_id": d["protein_id"],
            "sequence": d["sequence"],
            "measurement_type": d["measurement_type"],
            "n_measurements": d["n_measurements"],
            "n_exact": d["n_exact"],
            "n_right_censored": d["n_gt"],
            "n_left_censored": d["n_lt"],
            "n_implausible": d["implausible"],
            "value_nm": f"{statistics.median(d['exact_nm']):.6g}" if d["exact_nm"] else "",
            "p_value": statistics.median(exact) if exact else None,
            "p_min": f"{min(exact):.4f}" if exact else "",
            "p_max": f"{max(exact):.4f}" if exact else "",
            "p_spread": f"{spread:.4f}" if spread is not None else "",
            "p_min_all": f"{min(allp):.4f}" if allp else "",
            "p_max_all": f"{max(allp):.4f}" if allp else "",
            "p_spread_all": f"{spread_all:.4f}" if spread_all is not None else "",
            "n_articles": len(d["articles"]),
            "ligand_cluster": sphere.get(key, ""),
            "scaffold_id": scaf.get(key, ""),
            "protein_cluster_30": c30.get(d["protein_id"], ""),
            "protein_cluster_50": c50.get(d["protein_id"], ""),
            "protein_group": prot_group.get(d["protein_id"], ""),
            "uniprot_list": ";".join(sorted(d["uniprots"])),
            "organism": ";".join(sorted(d["organisms"]))[:120],
            "ligand_flags": "",
            "protein_flags": prot_flags.get(d["protein_id"], ""),
            "pair_flags": ";".join(flags),
        })

    print("분할 배정", flush=True)
    assignment: dict[str, dict[str, str]] = {}
    for name, lig_col, prot_col in SPLITS:
        if name == "random":
            assignment[name] = assign_stratified(pair_rows)
            continue
        # 묶음 열이 비어 있으면 그 쌍은 자기 혼자 그룹이 되어 cold 성질을 잃습니다.
        # 조용히 random 으로 바뀌는 것을 막기 위해 비율을 찍습니다.
        for col in (lig_col, prot_col):
            if not col:
                continue
            n_empty = sum(1 for r in pair_rows if not r[col])
            if n_empty:
                print(f"    경고: {name} 의 `{col}` 이 빈 쌍 {n_empty:,} 개 "
                      f"({n_empty / len(pair_rows):.1%}). 이 쌍들은 단독 그룹이 됩니다",
                      flush=True)
        if prot_col is None:
            buckets = assign_groups(group_stats(pair_rows, lig_col, "__none__"))
            assignment[name] = {
                r["pair_id"]: buckets[r[lig_col] or f"__none__{r['pair_id']}"]
                for r in pair_rows
            }
        else:
            lb = assign_groups(group_stats(pair_rows, lig_col, "__L__"))
            pb = assign_groups(group_stats(pair_rows, prot_col, "__P__"))
            out = {}
            for r in pair_rows:
                a = lb[r[lig_col] or f"__L__{r['pair_id']}"]
                b = pb[r[prot_col] or f"__P__{r['pair_id']}"]
                out[r["pair_id"]] = a if a == b else "drop"
            assignment[name] = out
        counts = Counter(assignment[name].values())
        print(f"  {name:22s} {dict(counts)}", flush=True)

    args.out_dir.mkdir(parents=True, exist_ok=True)

    print("pairs.tsv 적기", flush=True)
    with open(args.out_dir / "pairs.tsv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=PAIR_FIELDS, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for r in pair_rows:
            row = dict(r)
            row["target_sequence"] = "" if args.no_sequence else r["sequence"]
            row["p_value"] = f"{r['p_value']:.4f}" if r["p_value"] is not None else ""
            for name, _, _ in SPLITS:
                row[name] = assignment[name][r["pair_id"]]
            w.writerow(row)

    print("2 차 통과. measurements.tsv 와 플래그 표 적기", flush=True)
    pair_lookup = {r["pair_id"]: r for r in pair_rows}
    flagged_ids = {r["pair_id"] for r in pair_rows if "wide_spread" in r["pair_flags"]}
    n_written = 0
    with open(args.in_tsv, newline="") as fh, \
         open(args.out_dir / "measurements.tsv", "w", newline="") as mf, \
         open(args.out_dir / "pairs_flagged_spread.tsv", "w", newline="") as ff:
        mw = csv.DictWriter(mf, fieldnames=MEAS_FIELDS, delimiter="\t", extrasaction="ignore")
        mw.writeheader()
        fw = csv.DictWriter(ff, fieldnames=FLAGGED_FIELDS, delimiter="\t", extrasaction="ignore")
        fw.writeheader()
        for i, r in enumerate(csv.DictReader(fh, delimiter="\t"), start=1):
            smi = (r["ligand_smiles"] or "").strip()
            seq = (r["target_sequence"] or "").strip().upper()
            mtype = (r["measurement_type"] or "").strip()
            if not smi or not seq or not mtype:
                continue
            key = key_of.get(smi, "")
            if not key:
                continue
            pid = protein_id(seq)
            pair_id = f"{key}|{pid}|{mtype}"
            pr = pair_lookup[pair_id]
            try:
                v = float(r["value_nm"])
            except (TypeError, ValueError):
                v = 0.0
            p = f"{p_scale(v):.4f}" if v > 0 else ""
            row = {
                "measurement_id": f"M{i:08d}",
                "pair_id": pair_id,
                "ligand_smiles": smi,
                "target_sequence": "" if args.no_sequence else seq,
                "measurement_type": mtype,
                "value_nm": r["value_nm"],
                "qualifier": (r["qualifier"] or "").strip(),
                "p_value": p,
                "inchikey_curated": key,
                "ligand_cluster": pr["ligand_cluster"],
                "scaffold_id": pr["scaffold_id"],
                "protein_id": pid,
                "protein_cluster_30": pr["protein_cluster_30"],
                "protein_cluster_50": pr["protein_cluster_50"],
                "protein_group": pr["protein_group"],
                "pmid": r["pmid"],
                "ph": r["ph"],
                "temp_c": r["temp_c"],
                "curation_source": r["curation_source"],
                "date_publication": r["date_publication"],
            }
            for name, _, _ in SPLITS:
                row[name] = assignment[name][pair_id]
            mw.writerow(row)
            n_written += 1
            if pair_id in flagged_ids:
                fw.writerow({
                    "pair_id": pair_id,
                    "inchikey_curated": key,
                    "protein_id": pid,
                    "measurement_type": mtype,
                    "n_exact": pr["n_exact"],
                    "p_spread": pr["p_spread"],
                    "p_median": f"{pr['p_value']:.4f}" if pr["p_value"] is not None else "",
                    "value_nm": r["value_nm"],
                    "qualifier": (r["qualifier"] or "").strip(),
                    "p_value": p,
                    "pmid": r["pmid"],
                    "article_doi": r["article_doi"],
                    "ph": r["ph"],
                    "temp_c": r["temp_c"],
                    "curation_source": r["curation_source"],
                    "date_publication": r["date_publication"],
                    "organism": r["organism"],
                    "target_name": (r["target_name"] or "")[:120],
                    "reactant_set_id": r["reactant_set_id"],
                })
    print(f"  측정 {n_written:,} 줄, 퍼짐 플래그 쌍 {len(flagged_ids):,} 개", flush=True)

    print("splits_summary.tsv 적기", flush=True)
    with open(args.out_dir / "splits_summary.tsv", "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["split", "bucket", "n_pairs", "n_measurements", "share_pairs",
                    "kd_share", "p_mean", "p_median", "censored_pair_share",
                    "n_ligand_keys", "n_proteins"])
        for name, _, _ in SPLITS:
            buckets = defaultdict(list)
            for r in pair_rows:
                buckets[assignment[name][r["pair_id"]]].append(r)
            total = len(pair_rows)
            for b in ("train", "cal", "test", "drop"):
                rows = buckets.get(b, [])
                if not rows:
                    continue
                ps = [r["p_value"] for r in rows if r["p_value"] is not None]
                w.writerow([
                    name, b, len(rows), sum(r["n_measurements"] for r in rows),
                    f"{len(rows)/total:.4f}",
                    f"{sum(1 for r in rows if r['measurement_type']=='Kd')/len(rows):.4f}",
                    f"{statistics.mean(ps):.4f}" if ps else "",
                    f"{statistics.median(ps):.4f}" if ps else "",
                    f"{sum(1 for r in rows if r['n_right_censored'] or r['n_left_censored'])/len(rows):.4f}",
                    len({r["inchikey_curated"] for r in rows}),
                    len({r["protein_id"] for r in rows}),
                ])

    if args.figures:
        make_figures(pair_rows, args.out_dir, args.spread_threshold)
        try:
            make_space_figure(pair_rows, assignment)
        except Exception as exc:  # 그림 하나가 실패해도 표는 남깁니다
            print(f"  화학 공간 그림 건너뜀: {exc}", flush=True)

    write_readme(args.out_dir, pair_rows, n_written, assignment, args.spread_threshold)
    print(f"\n완료. {args.out_dir}", flush=True)
    return 0


def make_figures(pair_rows, out_dir: Path, threshold: float) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig_dir = HERE / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    spreads = [float(r["p_spread"]) for r in pair_rows if r["p_spread"]]
    flagged = [s for s in spreads if s > threshold]

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    axes[0].hist(spreads, bins=80, color="#2f6f4f", log=True)
    axes[0].axvline(threshold, color="#c2622c", ls="--", lw=1.4)
    axes[0].set_xlabel("p spread of exact values (max - min)")
    axes[0].set_ylabel("pairs (log scale)")
    axes[0].set_title(f"Spread of repeated measurements\n"
                      f"{len(spreads):,} pairs with 2+ exact values, "
                      f"{len(flagged):,} over {threshold:g}")
    kd = [float(r["p_spread"]) for r in pair_rows
          if r["p_spread"] and r["measurement_type"] == "Kd"]
    ki = [float(r["p_spread"]) for r in pair_rows
          if r["p_spread"] and r["measurement_type"] == "Ki"]
    axes[1].boxplot([kd, ki], tick_labels=[f"Kd (n={len(kd):,})", f"Ki (n={len(ki):,})"],
                    showfliers=False)
    axes[1].axhline(threshold, color="#c2622c", ls="--", lw=1.4)
    axes[1].set_ylabel("p spread")
    axes[1].set_title("Spread by measurement type")
    for ax in axes:
        ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(fig_dir / "pair_spread.png", dpi=150)
    print(f"  그림: {fig_dir / 'pair_spread.png'}", flush=True)

    multi = [r for r in pair_rows if r["p_spread"]]
    fig2, ax = plt.subplots(figsize=(6.4, 4.2))
    xs = [r["n_exact"] for r in multi]
    ys = [float(r["p_spread"]) for r in multi]
    ax.scatter(xs, ys, s=4, alpha=0.15, color="#4a6fa5", edgecolors="none")
    ax.axhline(threshold, color="#c2622c", ls="--", lw=1.4)
    ax.set_xscale("log")
    ax.set_xlabel("exact measurements in the pair")
    ax.set_ylabel("p spread")
    ax.set_title("More repeats, wider spread")
    ax.spines[["top", "right"]].set_visible(False)
    fig2.tight_layout()
    fig2.savefig(fig_dir / "pair_spread_vs_n.png", dpi=150)
    print(f"  그림: {fig_dir / 'pair_spread_vs_n.png'}", flush=True)


def make_space_figure(pair_rows, assignment, sample: int = 30000) -> None:
    """ECFP4 를 PCA 두 축으로 줄여 random 과 유사도 분할이 공간을 어떻게 자르는지 봅니다.

    **PCA 는 분할 수단이 아닙니다.** DTI 문맥에서 지문 PCA 로 train/test 를 가른 1 차 문헌을
    찾지 못했습니다 (2026-12-03 조사). 그룹 경계는 sphere exclusion 과 scaffold 가 만들고,
    이 그림은 그 경계가 화학 공간에서 어떻게 보이는지만 보여 줍니다.
    """
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from rdkit import Chem, RDLogger
    from rdkit.Chem import rdFingerprintGenerator
    from sklearn.decomposition import TruncatedSVD

    RDLogger.DisableLog("rdApp.*")
    fig_dir = HERE / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    first: dict[str, dict] = {}
    for r in pair_rows:
        if r["ligand_smiles"] and r["inchikey_curated"] not in first:
            first[r["inchikey_curated"]] = r
    keys = sorted(first)
    rnd.Random(SEED).shuffle(keys)
    keys = keys[:sample]
    print(f"  화학 공간 그림: 리간드 {len(keys):,} 개 표본", flush=True)

    gen = rdFingerprintGenerator.GetMorganGenerator(radius=FP_RADIUS_FIG, fpSize=FP_BITS_FIG)
    rows, kept = [], []
    for k in keys:
        mol = Chem.MolFromSmiles(first[k]["ligand_smiles"])
        if mol is None:
            continue
        arr = np.zeros((FP_BITS_FIG,), dtype=np.uint8)
        fp = gen.GetFingerprint(mol)
        for b in fp.GetOnBits():
            arr[b] = 1
        rows.append(arr)
        kept.append(k)
    X = np.vstack(rows)
    xy = TruncatedSVD(n_components=2, random_state=SEED).fit_transform(X.astype(np.float32))

    colors = {"train": "#9fb9ad", "cal": "#4a6fa5", "test": "#c2622c", "drop": "#d8d4cd"}
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 5.2), sharex=True, sharey=True)
    for ax, split in zip(axes, ("random", "cold_drug_cluster")):
        bucket_of = {}
        for r in pair_rows:
            k = r["inchikey_curated"]
            if k not in bucket_of:
                bucket_of[k] = assignment[split][r["pair_id"]]
        for b in ("train", "cal", "test", "drop"):
            idx = [i for i, k in enumerate(kept) if bucket_of.get(k) == b]
            if not idx:
                continue
            ax.scatter(xy[idx, 0], xy[idx, 1], s=3, alpha=0.35, c=colors[b],
                       edgecolors="none", label=f"{b} ({len(idx):,})")
        ax.set_title(f"{split}", fontsize=12)
        ax.set_xlabel("PC1 of ECFP4")
        ax.spines[["top", "right"]].set_visible(False)
        leg = ax.legend(markerscale=5, frameon=False, fontsize=9, loc="upper right")
        for h in leg.legend_handles:
            h.set_alpha(1)
    axes[0].set_ylabel("PC2 of ECFP4")
    fig.suptitle("Where each split cuts chemical space (PCA of ECFP4, "
                 f"{len(kept):,} curated ligands)", fontsize=13)
    fig.tight_layout()
    fig.savefig(fig_dir / "chemical_space_splits.png", dpi=150)
    print(f"  그림: {fig_dir / 'chemical_space_splits.png'}", flush=True)


def write_readme(out_dir: Path, pair_rows, n_meas: int, assignment, threshold: float) -> None:
    n_pairs = len(pair_rows)
    n_multi = sum(1 for r in pair_rows if r["n_exact"] > 1)
    n_flag = sum(1 for r in pair_rows if "wide_spread" in r["pair_flags"])
    n_noexact = sum(1 for r in pair_rows if "no_exact_value" in r["pair_flags"])
    lines = [
        "# splits/ - 공유용 분할 테이블",
        "",
        f"생성: `05_build_split_tables.py`. 쌍 {n_pairs:,} 개, 측정 {n_meas:,} 줄.",
        "",
        "## 파일",
        "",
        "| 파일 | 한 줄의 뜻 |",
        "| --- | --- |",
        "| `measurements.tsv` | 측정 하나. 같은 쌍의 측정이 여러 줄로 남습니다 |",
        "| `pairs.tsv` | 쌍 하나 (큐레이션 InChIKey x 서열 x 측정종). 대표값과 퍼짐 |",
        "| `pairs_flagged_spread.tsv` | 퍼짐이 "
        f"{threshold:g} p 단위를 넘는 쌍의 측정 전부와 메타데이터 |",
        "| `pairs_flagged_spread_top.tsv` | 같은 쌍을 한 줄로 접고 값 목록과 의심 유형을 붙인 것 "
        "(`05b_spread_digest.py`) |",
        "| `splits_summary.tsv` | 분할별 크기와 균형 지표 |",
        "| `measurements.tsv.gz`, `pairs.tsv.gz` | 공유용 압축본. 내용은 같습니다 |",
        "",
        "## 쌍과 대표값",
        "",
        "- 쌍 = (`inchikey_curated`, `protein_id`, `measurement_type`). **Kd 와 Ki 를 섞지 않습니다.**",
        "- `value_nm` 과 `p_value` 는 **정확값 (부등호 없는 측정) 만의 중앙값**입니다.",
        f"- 정확값이 없는 쌍 {n_noexact:,} 개는 대표값이 비고 `no_exact_value` 플래그가 붙습니다.",
        "- `p_spread` = 정확값의 max - min (p 척도). 정확값이 2 개 이상인 쌍 "
        f"{n_multi:,} 개에만 값이 있습니다.",
        f"- 그 중 {n_flag:,} 개가 {threshold:g} 를 넘어 `wide_spread` 로 플래그됩니다.",
        "- `p_spread_all` 은 검열값까지 포함한 퍼짐입니다. 경계값이 섞이므로 참고용입니다.",
        "- `n_implausible` 은 0.1 M 이상이거나 0.1 fM 이하인 측정의 수입니다. 입력 전체에서 "
        "616 건과 35 건이고, `implausible_value` 플래그가 함께 붙습니다. 값은 고치지 않았습니다.",
        "",
        "## 클러스터 열",
        "",
        "| 열 | 만든 방법 |",
        "| --- | --- |",
        "| `ligand_cluster` | ECFP4 (Morgan r=2, 2048 bit) Tanimoto 0.60 sphere exclusion |",
        "| `scaffold_id` | Bemis-Murcko scaffold |",
        "| `protein_cluster_30` | MMseqs2 easy-cluster, `--min-seq-id 0.3 -c 0.8` |",
        "| `protein_group` | 위 클러스터를 UniProt 계정으로 한 번 더 묶은 것. construct 가 "
        "커버리지 조건 때문에 다른 클러스터로 갈리는 것을 막습니다 |",
        "| `protein_cluster_50` | MMseqs2 easy-cluster, `--min-seq-id 0.5 -c 0.8` |",
        "",
        "## 분할 열",
        "",
        "각 열의 값은 `train` / `cal` / `test` 이고, `cold_both*` 만 `drop` 이 있습니다.",
        "",
        "| 열 | 묶음 | 기준 |",
        "| --- | --- | --- |",
        "| `random` | 없음 | 측정종 x p 사분위 층화 |",
        "| `cold_drug` | 큐레이션 InChIKey | 정체 |",
        "| `cold_target` | 고유 서열 | 정체 |",
        "| `cold_both` | 둘 다 | 정체 |",
        "| `cold_drug_cluster` | sphere exclusion 클러스터 | 유사도 |",
        "| `cold_scaffold` | Murcko scaffold | 유사도 |",
        "| `cold_target_cluster` | `protein_group` (MMseqs2 30 % + 계정) | 유사도 |",
        "| `cold_both_cluster` | 위 둘 | 유사도 |",
        "",
    ]
    for name, _, _ in SPLITS:
        c = Counter(assignment[name].values())
        parts = ", ".join(f"{b} {c[b]:,}" for b in ("train", "cal", "test", "drop") if c[b])
        lines.append(f"- `{name}`: {parts}")
    lines += [
        "",
        "## 읽는 법",
        "",
        "```python",
        "import pandas as pd",
        "",
        'pairs = pd.read_csv("pairs.tsv", sep="\\t")',
        'train = pairs[pairs.cold_target_cluster == "train"]',
        'test  = pairs[pairs.cold_target_cluster == "test"]',
        "```",
        "",
        "`measurements.tsv` 는 같은 분할 열을 들고 있으니 쌍 단위로 쓰든 측정 단위로 쓰든",
        "같은 배정이 적용됩니다. `--no-sequence` 로 만들면 서열 열이 비고,",
        "`../proteins_grouped.tsv` 의 `protein_id` 로 join 하면 됩니다.",
        "",
        "## 재현",
        "",
        "```bash",
        "python 03_standardize_ligands.py   # 큐레이션 InChIKey, 리간드 클러스터",
        "python 04_group_proteins.py        # 고유 서열, MMseqs2 클러스터",
        "python 05_build_split_tables.py --figures",
        "python 05b_spread_digest.py            # 퍼짐 큰 쌍을 한 줄로 접은 표",
        "python 05c_leakage_check.py            # 분할이 실제로 신규성을 만드는지 측정",
        "```",
        "",
        "`05c_leakage_check.py` 는 test 리간드의 최대 Tanimoto 와 test 서열의 최대 identity 를",
        "재서 `out/leakage_check.csv` 와 `figures/split_novelty.png` 로 적습니다.",
        "분할 이름이 cold 라고 해서 test 가 train 과 다르다는 보장이 없기 때문입니다.",
        "",
        f"난수 씨앗 {SEED}. 그룹 배정은 결정적입니다 (크기 내림차순, 동률은 SHA-256 순).",
    ]
    (out_dir / "README.md").write_text("\n".join(lines) + "\n")
    print(f"  적음: {out_dir / 'README.md'}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
