#!/usr/bin/env python3
"""고유 단백질 서열을 묶고 플래그하고 서열 identity 로 클러스터링합니다.

    python 04_group_proteins.py

입력
----
    data/all/bindingdb_kdki.tsv   02_build_kdki.py 의 출력

출력
----
    data/all/proteins_grouped.tsv  고유 서열 한 줄. 길이, UniProt, 플래그, 클러스터 두 종
    data/all/proteins.fasta        MMseqs2 입력으로 쓴 FASTA (재현용으로 남깁니다)
    out/protein_groups_summary.csv  집계

**서열을 고치지 않습니다.** 태그를 자르거나 변이체를 합치지 않습니다 (2026-12-01 결정).
동일성 키는 정규화한 고유 서열이고 (공백 제거, 대문자화, SHA-256 앞 16 자), UniProt 은 보조 열입니다
(2026-12-03 사용자 결정). 같은 키 정의를 Curate-DTI (arXiv 2610.32490) 가 쓰고,
GenesisPotency-2026 은 같은 일을 `target_sequence_md5` 로 합니다.

플래그
-----
| 플래그 | 뜻 |
| --- | --- |
| `no_uniprot` | `uniprot_swissprot` 이 빈 서열 |
| `multi_uniprot` | 한 서열이 두 개 이상의 계정에 붙음 |
| `short` | 50 잔기 미만. 펩타이드이거나 조각입니다 |
| `very_long` | 5,000 잔기 초과. 다중 사슬 잔재를 의심합니다 |
| `nonstandard_residue` | 20 종 표준 아미노산 밖의 문자 포함 (X, U, B, Z 등) |
| `construct_sibling` | 같은 계정에 서열이 둘 이상 (construct 또는 변이체 후보) |

`construct_sibling` 이 핵심입니다. Curate-DTI 는 계정 하나에 엔터티가 둘 이상인 경우가 469 건이라고
보고하고, 계정만으로 합치면 상호작용 63,341 건을 잃는다고 적습니다. 어느 서열이 정규 서열이고 어느 것이
조각·변이인지의 판정 (Biopython 전역 정렬) 은 이 스크립트가 하지 않습니다. 플래그만 답니다.

클러스터 두 종
------------
MMseqs2 `easy-cluster` 를 두 임계값으로 돌립니다.

| 열 | 설정 | 근거 |
| --- | --- | --- |
| `cluster_30` | `--min-seq-id 0.3 -c 0.8 --cov-mode 0` | MIRAGE, ATOM3D, PepBenchmark 가 쓰는 30 % |
| `cluster_50` | `--min-seq-id 0.5 -c 0.8 --cov-mode 0` | LP-PDBBind 0.5, Kanakala < 50 % |

CD-HIT 는 0.4 가 하한이라 30 % 를 쓰려면 MMseqs2 여야 합니다 (MMseqs2 논문).
임계값을 올리면 큰 패밀리가 쪼개져 평가 대상 층이 작아지므로 (MIRAGE: 30 % -> 40 % 에서
redundant-bin 복합체 3,970 -> 1,248) 두 값을 모두 적고 분할 쪽에서 고릅니다.

MMseqs2 는 `mmseqs2` env 에 있습니다 (20.ae60e, 2026-12-03 설치).
공용 모듈과 공용 bin 에는 없었습니다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import os
import shutil
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_IN = HERE / "data" / "all" / "bindingdb_kdki.tsv"
DEFAULT_OUT = HERE / "data" / "all" / "proteins_grouped.tsv"
DEFAULT_FASTA = HERE / "data" / "all" / "proteins.fasta"
DEFAULT_SUMMARY = HERE / "out" / "protein_groups_summary.csv"
MMSEQS = Path("/data/hps/assoc/private/rsc/user/ybae/miniforge3/envs/mmseqs2/bin/mmseqs")
SCRATCH = Path("/data/hps/assoc/private/rsc/user/ybae/tmp")

STANDARD_AA = set("ACDEFGHIKLMNPQRSTVWY")
SHORT_LEN = 50
LONG_LEN = 5000

csv.field_size_limit(10_000_000)


def seq_id(seq: str) -> str:
    return hashlib.sha256(seq.encode()).hexdigest()[:16]


def read_sequences(path: Path):
    """고유 서열마다 길이, UniProt 집합, 측정 수, 표적 이름 예시를 모읍니다."""
    info: dict[str, dict] = {}
    with open(path, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            seq = (r["target_sequence"] or "").strip().upper()
            if not seq:
                continue
            pid = seq_id(seq)
            acc = (r["uniprot_swissprot"] or "").strip()
            org = (r["organism"] or "").strip()
            name = (r["target_name"] or "").strip()
            d = info.get(pid)
            if d is None:
                d = info[pid] = {
                    "protein_id": pid,
                    "sequence": seq,
                    "seq_len": len(seq),
                    "uniprots": set(),
                    "organisms": set(),
                    "name": name,
                    "n_measurements": 0,
                }
            d["n_measurements"] += 1
            if acc:
                d["uniprots"].add(acc)
            if org:
                d["organisms"].add(org)
    return info


def write_fasta(info: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as fh:
        for pid in sorted(info):
            fh.write(f">{pid}\n")
            seq = info[pid]["sequence"]
            for i in range(0, len(seq), 60):
                fh.write(seq[i:i + 60] + "\n")


def run_mmseqs(fasta: Path, min_seq_id: float, threads: int) -> dict[str, str]:
    """easy-cluster 를 돌려 서열 id 에서 클러스터 대표로 가는 사전을 돌려줍니다."""
    if not MMSEQS.exists():
        print(f"  MMseqs2 가 없습니다: {MMSEQS}", file=sys.stderr)
        return {}
    tag = f"id{int(min_seq_id * 100)}"
    workdir = SCRATCH / f"mmseqs_{tag}"
    if workdir.exists():
        shutil.rmtree(workdir)
    workdir.mkdir(parents=True, exist_ok=True)
    prefix = workdir / "clu"
    cmd = [
        str(MMSEQS), "easy-cluster", str(fasta), str(prefix), str(workdir / "tmp"),
        "--min-seq-id", str(min_seq_id),
        "-c", "0.8", "--cov-mode", "0",
        "--threads", str(threads),
        "-v", "1",
    ]
    print("  " + " ".join(cmd), flush=True)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout[-2000:], file=sys.stderr)
        print(res.stderr[-2000:], file=sys.stderr)
        raise SystemExit(f"mmseqs easy-cluster 실패 (min-seq-id {min_seq_id})")
    tsv = Path(str(prefix) + "_cluster.tsv")
    mapping: dict[str, str] = {}
    with open(tsv) as fh:
        for line in fh:
            rep, member = line.rstrip("\n").split("\t")[:2]
            mapping[member] = rep
    print(f"  {tag}: 클러스터 {len(set(mapping.values())):,} 개, 멤버 {len(mapping):,} 개", flush=True)
    return mapping


FIELDS = [
    "protein_id", "seq_len", "n_measurements", "uniprot_list", "n_uniprot",
    "organism_list", "target_name_example", "cluster_30", "cluster_50",
    "cluster_30_size", "cluster_50_size", "flags",
]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in-tsv", type=Path, default=DEFAULT_IN)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--fasta", type=Path, default=DEFAULT_FASTA)
    ap.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY)
    ap.add_argument("--threads", type=int, default=min(16, os.cpu_count() or 4))
    ap.add_argument("--skip-mmseqs", action="store_true")
    args = ap.parse_args()

    if not args.in_tsv.exists():
        print(f"입력이 없습니다: {args.in_tsv}", file=sys.stderr)
        return 1

    print(f"고유 서열 수집: {args.in_tsv}", flush=True)
    info = read_sequences(args.in_tsv)
    print(f"  고유 서열 {len(info):,} 개", flush=True)

    acc_to_seqs: dict[str, set] = defaultdict(set)
    for pid, d in info.items():
        for a in d["uniprots"]:
            acc_to_seqs[a].add(pid)
    multi_acc = {a for a, s in acc_to_seqs.items() if len(s) > 1}
    sibling_pids = {p for a in multi_acc for p in acc_to_seqs[a]}

    print(f"FASTA 적음: {args.fasta}", flush=True)
    write_fasta(info, args.fasta)

    c30: dict[str, str] = {}
    c50: dict[str, str] = {}
    if not args.skip_mmseqs:
        print("MMseqs2 클러스터링", flush=True)
        c30 = run_mmseqs(args.fasta, 0.3, args.threads)
        c50 = run_mmseqs(args.fasta, 0.5, args.threads)

    size30 = Counter(c30.values())
    size50 = Counter(c50.values())

    stats = Counter()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for pid in sorted(info):
            d = info[pid]
            seq = d["sequence"]
            flags = []
            if not d["uniprots"]:
                flags.append("no_uniprot")
                stats["no_uniprot"] += 1
            if len(d["uniprots"]) > 1:
                flags.append("multi_uniprot")
                stats["multi_uniprot"] += 1
            if d["seq_len"] < SHORT_LEN:
                flags.append("short")
                stats["short"] += 1
            if d["seq_len"] > LONG_LEN:
                flags.append("very_long")
                stats["very_long"] += 1
            if set(seq) - STANDARD_AA:
                flags.append("nonstandard_residue")
                stats["nonstandard_residue"] += 1
            if pid in sibling_pids:
                flags.append("construct_sibling")
                stats["construct_sibling"] += 1
            rep30 = c30.get(pid, "")
            rep50 = c50.get(pid, "")
            w.writerow({
                "protein_id": pid,
                "seq_len": d["seq_len"],
                "n_measurements": d["n_measurements"],
                "uniprot_list": ";".join(sorted(d["uniprots"])),
                "n_uniprot": len(d["uniprots"]),
                "organism_list": ";".join(sorted(d["organisms"]))[:200],
                "target_name_example": d["name"][:120],
                "cluster_30": f"C30_{rep30}" if rep30 else "",
                "cluster_50": f"C50_{rep50}" if rep50 else "",
                "cluster_30_size": size30.get(rep30, ""),
                "cluster_50_size": size50.get(rep50, ""),
                "flags": ";".join(flags),
            })
            stats["sequences"] += 1
            stats["measurements"] += d["n_measurements"]
    print(f"  적음: {args.out}", flush=True)

    lengths = sorted(d["seq_len"] for d in info.values())
    stats["unique_uniprot"] = len(acc_to_seqs)
    stats["uniprot_with_multiple_sequences"] = len(multi_acc)
    stats["extra_sequences_from_construct_siblings"] = sum(
        len(acc_to_seqs[a]) - 1 for a in multi_acc
    )
    stats["clusters_30"] = len(size30)
    stats["clusters_50"] = len(size50)
    stats["largest_cluster_30"] = max(size30.values()) if size30 else 0
    stats["largest_cluster_50"] = max(size50.values()) if size50 else 0
    stats["singleton_clusters_30"] = sum(1 for v in size30.values() if v == 1)
    stats["singleton_clusters_50"] = sum(1 for v in size50.values() if v == 1)

    with open(args.summary, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["item", "value"])
        w.writerow(["mmseqs_version", "20.ae60e"])
        w.writerow(["mmseqs_settings", "easy-cluster --min-seq-id {0.3,0.5} -c 0.8 --cov-mode 0"])
        w.writerow(["seq_len_min", lengths[0]])
        w.writerow(["seq_len_median", lengths[len(lengths) // 2]])
        w.writerow(["seq_len_max", lengths[-1]])
        for k in sorted(stats):
            w.writerow([k, stats[k]])
    print(f"  적음: {args.summary}", flush=True)

    print("\n요약")
    for k in ("sequences", "unique_uniprot", "uniprot_with_multiple_sequences",
              "construct_sibling", "no_uniprot", "multi_uniprot", "short", "very_long",
              "nonstandard_residue", "clusters_30", "clusters_50",
              "largest_cluster_30", "largest_cluster_50"):
        if k in stats:
            print(f"  {k:36s} {stats[k]:,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
