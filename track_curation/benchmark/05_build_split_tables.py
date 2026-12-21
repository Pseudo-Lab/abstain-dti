#!/usr/bin/env python3
"""쌍 수준 큐레이션 표를 만듭니다. 측정 단위 표 하나, 쌍 단위 표 하나, 퍼짐 플래그 표 하나.

**분할은 여기서 만들지 않습니다 (2026-12-17).** `08_make_splits.py` 한 곳이 만듭니다.
이 파일의 이름에 `split` 이 남아 있는 것은 문서 수십 곳이 이 경로를 가리키기 때문입니다.

    python 05_build_split_tables.py

입력
----
    data/all/bindingdb_kdki.tsv      02_build_kdki.py
    data/all/ligands_curated.tsv     03_standardize_ligands.py
    data/all/ligand_clusters.tsv     03_standardize_ligands.py
    data/all/proteins_grouped.tsv    04_group_proteins.py

출력 (모두 `data/all/splits/`)
----
    measurements.tsv            측정 한 줄. SMILES, 서열, 측정종, 값, 큐레이션 키, 클러스터
    pairs.tsv                   쌍 한 줄. 대표값은 **정확값의 중앙값**, 퍼짐은 max - min (p 척도)
    pairs_flagged_spread.tsv    퍼짐이 2 p 단위를 넘는 쌍의 측정 전부 + 메타데이터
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

분할이 여기 없는 이유
------------------
2026-12-17 까지 이 파일은 분할 여덟 열을 직접 만들었습니다. 그래서 분할 정의가 두 벌이
되었습니다. `08_make_splits.py` 가 쿼리 단위로 일곱 개를 만들고 여기서 쌍 단위로 여덟 개를
만들었는데, 목록도 씨앗도 달랐습니다 (20261203 대 42).

**두 벌은 조용히 어긋났습니다.** 두 평면에 다 있는 리간드 249,967 개 가운데 `cold_drug` 의
칸이 같은 것은 43.5 % 뿐이었습니다. 05 에서 test 인데 08 에서 train 인 리간드가 41,698 개
있었습니다. 큐레이션 리포트가 "`cold_drug` 의 test 리간드" 를 그리고 ML 이 "`cold_drug` 의
test coverage" 를 적으면 읽는 사람은 같은 집합이라고 믿습니다. 아니었습니다.

그래서 분할을 08 한 곳으로 모았습니다. 08 은 티켓 02 에서 `cold_target_cluster` 와
`cold_both_cluster` 를 받아 아홉 개가 되었으므로 이 파일이 만들던 여덟 개를 다 덮습니다.
이 파일은 쌍 수준 **사실**만 남깁니다. 대표값, 퍼짐, 개수, 깃발, 클러스터 id 입니다.

분할 칸이 필요하면 `data/all/splits_assignment.tsv` 를 `query_id` 로 붙이십시오.
라벨이 서지 않은 쌍 (회색 구간, 애매한 검열) 은 쿼리가 없으므로 칸도 없습니다.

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
import statistics
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "all"
DEFAULT_OUT = DATA / "splits"
# 씨앗과 비율은 분할을 만드는 `08_make_splits.py` 가 들고 있습니다 (기본 42, 0.7).
SPREAD_FLAG_P = 2.0
IMPLAUSIBLE_HIGH_NM = 1e8   # 0.1 M
IMPLAUSIBLE_LOW_NM = 1e-4   # 0.1 fM
FP_RADIUS_FIG = 2
FP_BITS_FIG = 2048

csv.field_size_limit(10_000_000)

def p_scale(value_nm: float) -> float:
    return 9.0 - math.log10(value_nm)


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
]

PAIR_FIELDS = [
    "pair_id", "inchikey_curated", "ligand_smiles", "protein_id", "target_sequence",
    "measurement_type", "n_measurements", "n_exact", "n_right_censored", "n_left_censored",
    "n_implausible", "value_nm", "p_value", "p_min", "p_max", "p_spread",
    "p_min_all", "p_max_all", "p_spread_all",
    "n_articles", "ligand_cluster", "scaffold_id",
    "protein_cluster_30", "protein_cluster_50", "protein_group", "uniprot_list", "organism",
    "ligand_flags", "protein_flags", "pair_flags",
]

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

    args.out_dir.mkdir(parents=True, exist_ok=True)

    print("pairs.tsv 적기", flush=True)
    with open(args.out_dir / "pairs.tsv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=PAIR_FIELDS, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for r in pair_rows:
            row = dict(r)
            row["target_sequence"] = "" if args.no_sequence else r["sequence"]
            row["p_value"] = f"{r['p_value']:.4f}" if r["p_value"] is not None else ""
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

    if args.figures:
        make_figures(pair_rows, args.out_dir, args.spread_threshold)

    write_readme(args.out_dir, pair_rows, n_written, args.spread_threshold)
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


def write_readme(out_dir: Path, pair_rows, n_meas: int, threshold: float) -> None:
    n_pairs = len(pair_rows)
    n_multi = sum(1 for r in pair_rows if r["n_exact"] > 1)
    n_flag = sum(1 for r in pair_rows if "wide_spread" in r["pair_flags"])
    n_noexact = sum(1 for r in pair_rows if "no_exact_value" in r["pair_flags"])
    lines = [
        "# splits/ - 쌍 수준 큐레이션 표",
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
        "| `pairs_08.tsv` | 08 배정표를 05c 가 읽는 모양으로 편 것 "
        "(`09b_view_08_for_05c.py`) |",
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
        "## 분할 열은 여기 없습니다",
        "",
        "2026-12-17 에 분할을 `08_make_splits.py` 한 곳으로 모았습니다. 이 표는 쌍 수준",
        "**사실**만 들고 있습니다. 대표값, 퍼짐, 개수, 깃발, 클러스터 id 입니다.",
        "",
        "정의가 두 벌이던 동안 둘은 조용히 어긋났습니다. 두 평면에 다 있는 리간드",
        "249,967 개 가운데 `cold_drug` 의 칸이 같은 것은 43.5 % 뿐이었습니다.",
        "",
        "## 읽는 법",
        "",
        "```python",
        "import pandas as pd",
        "",
        'pairs = pd.read_csv("pairs.tsv", sep="\\t")',
        "",
        "# 분할 칸이 필요하면 08 의 배정표를 붙입니다.",
        'asg = pd.read_csv("../splits_assignment.tsv", sep="\\t")',
        'meta = pd.read_csv("../bindingdb_all_queries_meta.tsv", sep="\\t")',
        "# query_id -> (inchikey_curated, measurement_type) 로 쌍에 맞춥니다.",
        "```",
        "",
        "라벨이 서지 않은 쌍 (회색 구간, 애매한 검열) 은 쿼리가 없으므로 칸도 없습니다.",
        "`--no-sequence` 로 만들면 서열 열이 비고, `../proteins_grouped.tsv` 의",
        "`protein_id` 로 join 하면 됩니다.",
        "",
        "## 재현",
        "",
        "```bash",
        "python 03_standardize_ligands.py   # 큐레이션 InChIKey, 리간드 클러스터",
        "python 04_group_proteins.py        # 고유 서열, MMseqs2 클러스터",
        "python 05_build_split_tables.py --figures",
        "python 05b_spread_digest.py            # 퍼짐 큰 쌍을 한 줄로 접은 표",
        "python 07_make_queries.py              # 라벨이 선 쿼리",
        "python 08_make_splits.py               # 분할 아홉 열. 여기가 유일한 분할 정의입니다",
        "python 09b_view_08_for_05c.py          # 08 배정을 05c 가 읽는 모양으로",
        "python 05c_leakage_check.py --pairs data/all/splits/pairs_08.tsv",
        "```",
        "",
        "`05c_leakage_check.py` 는 test 리간드의 최대 Tanimoto 와 test 서열의 최대 identity 를",
        "재서 `out/leakage_check_08.csv` 와 `figures/split_novelty.png` 로 적습니다.",
        "분할 이름이 cold 라고 해서 test 가 train 과 다르다는 보장이 없기 때문입니다.",
        "",
        "분할 씨앗은 `08_make_splits.py` 의 `--seed` (기본 42) 입니다.",
    ]
    (out_dir / "README.md").write_text("\n".join(lines) + "\n")
    print(f"  적음: {out_dir / 'README.md'}", flush=True)


if __name__ == "__main__":
    sys.exit(main())
