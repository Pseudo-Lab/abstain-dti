#!/usr/bin/env python
"""조각이 갈리는 문제를 두 방법 중 어느 쪽이 더 잘 다루는지 잽니다.

두 방법
    우리         MMseqs2 --cov-mode 0 로 묶고, UniProt 등록번호로 union 합니다
    ESM3         MMseqs2 --cov-mode 1 로 묶습니다. union 은 없습니다
                 (Hayes et al. 2025 부록 A.2.1.2:
                  --kmer-per-seq 100 --cluster-mode 2 --cov-mode 1 -c 0.8)

cov-mode 0 은 둘 중 긴 쪽에 대한 겹침입니다. cov-mode 1 은 target 에 대한
겹침입니다. 그래서 cov-mode 1 은 짧은 조각을 긴 단백질에 흡수합니다.
MMseqs2 위키가 0 은 full length, 1 은 fragment 용이라고 적습니다.

재는 것
    1. cov-mode 1 이 TYK2 (P29597) 의 조각들을 정말 다시 합치는가
    2. cov-mode 1 이 서로 다른 등록번호를 몇 개나 한 묶음에 섞는가 (과합침)
    3. cov-mode 1 로도 여전히 갈리는 등록번호가 몇 개인가 (못 고친 것)
    4. 세 분할이 측정 쌍을 어떻게 나누는가

내는 것
    covmode_compare.tsv    요약 한 줄씩
    covmode_clusters.tsv   서열 한 줄. 세 가지 묶음 번호
"""

import argparse
import collections
import csv
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
D = HERE / "data" / "all"
MMSEQS = Path("/data/hps/assoc/private/rsc/user/ybae/miniforge3/envs/mmseqs2/bin/mmseqs")
SCRATCH = Path("/data/hps/assoc/private/rsc/user/ybae/tmp/covmode")


def log(m, t0):
    print("[%6.1f s] %s" % (time.time() - t0, m), flush=True)


def read_proteins(t0):
    """protein_id -> (서열, 길이, 등록번호 목록, 이름, 우리 cluster_30)."""
    seq, nmeas = {}, collections.Counter()
    with open(D / "splits" / "pairs.tsv", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            pid = r["protein_id"]
            if pid and pid not in seq and r.get("target_sequence"):
                seq[pid] = r["target_sequence"]
            if pid:
                nmeas[pid] += 1
    log("pairs.tsv 에서 서열 %d 개" % len(seq), t0)

    meta = {}
    with open(D / "proteins_grouped.tsv", newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            pid = r["protein_id"]
            if pid not in seq:
                continue
            accs = [a for a in (r.get("uniprot_list") or "").replace(";", "|").split("|") if a]
            meta[pid] = {
                "seq": seq[pid],
                "len": len(seq[pid]),
                "acc": accs,
                "name": r.get("target_name_example") or "",
                "c30": r.get("cluster_30") or "",
                "npairs": nmeas[pid],
            }
    log("메타까지 있는 단백질 %d 개" % len(meta), t0)
    return meta


def run_cluster(meta, tag, extra, min_seq_id, threads, t0):
    SCRATCH.mkdir(parents=True, exist_ok=True)
    wd = SCRATCH / tag
    if wd.exists():
        shutil.rmtree(wd)
    wd.mkdir(parents=True)
    fa = wd / "in.fasta"
    with open(fa, "w") as fh:
        for pid, m in meta.items():
            fh.write(">%s\n%s\n" % (pid, m["seq"]))
    prefix = wd / "clu"
    cmd = [str(MMSEQS), "easy-cluster", str(fa), str(prefix), str(wd / "tmp"),
           "--min-seq-id", str(min_seq_id), "-c", "0.8",
           "--threads", str(threads), "-v", "1"] + extra
    log("  " + " ".join(cmd), t0)
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout[-3000:], file=sys.stderr)
        print(res.stderr[-3000:], file=sys.stderr)
        raise SystemExit("mmseqs 실패: " + tag)
    rep = {}
    with open(str(prefix) + "_cluster.tsv") as fh:
        for line in fh:
            a, b = line.rstrip("\n").split("\t")[:2]
            rep[b] = a
    log("%s: 묶음 %d 개" % (tag, len(set(rep.values()))), t0)
    return rep


def union_by_accession(meta, rep):
    """04/05 와 같은 union-find 입니다. 묶음과 등록번호를 한 덩어리로 봅니다."""
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def join(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for pid, m in meta.items():
        join("P:" + pid, "C:" + rep.get(pid, pid))
        for a in m["acc"]:
            join("P:" + pid, "U:" + a)
    return {pid: find("P:" + pid) for pid in meta}


def stats(label, assign, meta):
    sizes = collections.Counter(assign.values())
    # 한 묶음에 서로 다른 등록번호가 몇 개 섞였나
    accs_per = collections.defaultdict(set)
    for pid, g in assign.items():
        for a in meta[pid]["acc"]:
            accs_per[g].add(a)
    mixed = sum(1 for g, s in accs_per.items() if len(s) > 1)
    mixed_accs = sum(len(s) for g, s in accs_per.items() if len(s) > 1)
    # 한 등록번호가 몇 묶음에 갈렸나
    groups_per_acc = collections.defaultdict(set)
    for pid, g in assign.items():
        for a in meta[pid]["acc"]:
            groups_per_acc[a].add(g)
    split_accs = [a for a, s in groups_per_acc.items() if len(s) > 1]
    split_pairs = sum(meta[p]["npairs"] for p in assign
                      if any(a in set(split_accs) for a in meta[p]["acc"]))
    return {
        "label": label,
        "n_groups": len(sizes),
        "largest": max(sizes.values()) if sizes else 0,
        "singletons": sum(1 for v in sizes.values() if v == 1),
        "groups_mixing_accessions": mixed,
        "accessions_in_mixed_groups": mixed_accs,
        "accessions_still_split": len(split_accs),
        "pairs_on_split_accessions": split_pairs,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-seq-id", type=float, default=0.3)
    ap.add_argument("--threads", type=int, default=16)
    args = ap.parse_args()
    t0 = time.time()

    meta = read_proteins(t0)

    rep0 = run_cluster(meta, "cov0", ["--cov-mode", "0"], args.min_seq_id, args.threads, t0)
    rep1 = run_cluster(meta, "cov1", ["--cov-mode", "1"], args.min_seq_id, args.threads, t0)
    rep1e = run_cluster(meta, "cov1_esm3",
                        ["--cov-mode", "1", "--cluster-mode", "2", "--kmer-per-seq", "100"],
                        args.min_seq_id, args.threads, t0)

    ours = union_by_accession(meta, rep0)

    rows = [
        stats("cov0 (MMseqs2 only)", rep0, meta),
        stats("cov0 + accession union (ours)", ours, meta),
        stats("cov1 (ESM3 coverage mode)", rep1, meta),
        stats("cov1 + cluster-mode 2 (ESM3 flags)", rep1e, meta),
    ]
    keys = list(rows[0].keys())
    with open(D / "covmode_compare.tsv", "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(keys)
        for r in rows:
            w.writerow([r[k] for k in keys])
    print()
    for r in rows:
        print("%-38s 묶음 %5d  최대 %4d  홑 %5d | 등록번호 섞인 묶음 %4d (등록번호 %5d) "
              "| 아직 갈린 등록번호 %4d (쌍 %7d)"
              % (r["label"], r["n_groups"], r["largest"], r["singletons"],
                 r["groups_mixing_accessions"], r["accessions_in_mixed_groups"],
                 r["accessions_still_split"], r["pairs_on_split_accessions"]), flush=True)

    # --- TYK2 직접 시험
    print()
    tyk = [p for p, m in meta.items() if "P29597" in m["acc"]]
    print("P29597 (TYK2) 서열 %d 개" % len(tyk))
    for p in sorted(tyk, key=lambda x: -meta[x]["len"]):
        m = meta[p]
        print("  len %5d  쌍 %6d | cov0 %-18s cov1 %-18s ours %-20s"
              % (m["len"], m["npairs"], rep0.get(p, "")[:18], rep1.get(p, "")[:18],
                 ours.get(p, "")[:20]))
    for nm, asg in (("cov0", rep0), ("cov1", rep1), ("cov1_esm3", rep1e), ("ours", ours)):
        print("  %-10s 가 P29597 을 묶음 %d 개로 나눕니다"
              % (nm, len({asg.get(p) for p in tyk})))

    with open(D / "covmode_clusters.tsv", "w", newline="") as fh:
        w = csv.writer(fh, delimiter="\t")
        w.writerow(["protein_id", "seq_len", "n_pairs", "uniprot_list", "target_name",
                    "cov0", "cov1", "cov1_esm3", "ours_group"])
        for pid, m in meta.items():
            w.writerow([pid, m["len"], m["npairs"], "|".join(m["acc"]), m["name"],
                        rep0.get(pid, ""), rep1.get(pid, ""), rep1e.get(pid, ""),
                        ours.get(pid, "")])
    log("적음: %s" % (D / "covmode_clusters.tsv"), t0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
