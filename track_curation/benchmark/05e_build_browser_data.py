#!/usr/bin/env python3
"""클러스터 브라우저용 데이터를 만듭니다. 출력은 JSON 두 개.

    python build_browser_data.py

입력 (전부 track_curation/benchmark/ 아래)
    data/all/splits/embedding_ligand.tsv    05d_embed_clusters.py  (리간드 10,000 표본)
    data/all/splits/embedding_protein.tsv   05d_embed_clusters.py  (단백질 전수 6,628)
    data/all/ligand_clusters.tsv            03_standardize_ligands.py
    data/all/ligands_curated.tsv            03_standardize_ligands.py
    data/all/proteins_grouped.tsv           04_group_proteins.py

출력
    docs/literature/data/browser_ligands.json
    docs/literature/data/browser_proteins.json
"""
import csv, json, io, os
from collections import defaultdict
from pathlib import Path

csv.field_size_limit(10_000_000)
B = Path("/data/hps/assoc/private/rsc/user/ybae/RSC/abstain-dti/track_curation/benchmark")
OUT = Path("/data/hps/assoc/private/rsc/user/ybae/RSC/abstain-dti/docs/literature/data")
OUT.mkdir(parents=True, exist_ok=True)

def rd(p):
    with open(p, newline="") as fh:
        for r in csv.DictReader(fh, delimiter="\t"):
            yield r

# ------------------------------------------------------------------ 리간드
emb = list(rd(B / "data/all/splits/embedding_ligand.tsv"))
keys = {r["inchikey_curated"] for r in emb}

clus = {}
for r in rd(B / "data/all/ligand_clusters.tsv"):
    k = r["inchikey_curated"]
    if k in keys:
        clus[k] = r
# 클러스터 전체 크기와 리더는 표본 밖까지 세어야 맞습니다.
sphere_size = defaultdict(int)
sphere_leader = {}
scaf_size = defaultdict(int)
for r in rd(B / "data/all/ligand_clusters.tsv"):
    sc = r["sphere_cluster"]
    sphere_size[sc] += 1
    if r["is_leader"] in ("True", "true", "1"):
        sphere_leader[sc] = r["inchikey_curated"]
    scaf_size[r["scaffold_id"]] += 1

meas = {}
flags = {}
for r in rd(B / "data/all/ligands_curated.tsv"):
    k = r["inchikey_curated"]
    if k in keys:
        meas[k] = meas.get(k, 0) + int(r["n_measurements"] or 0)
        if r["flags"]:
            flags[k] = r["flags"]

lig = []
for r in emb:
    k = r["inchikey_curated"]
    c = clus.get(k, {})
    lig.append({
        "k": k,
        "s": c.get("curated_smiles", ""),
        "sc": r["sphere_cluster"],
        "sf": r["scaffold_id"],
        "scaf_smi": c.get("scaffold_smiles", ""),
        "sim": float(c["similarity_to_leader"]) if c.get("similarity_to_leader") else None,
        "ld": 1 if c.get("is_leader") in ("True", "true", "1") else 0,
        "n": meas.get(k, 0),
        "fl": flags.get(k, ""),
        "u": [round(float(r["umap1"]), 3), round(float(r["umap2"]), 3)],
        "t": [round(float(r["tsne1"]), 3), round(float(r["tsne2"]), 3)],
        "p": [round(float(r["pca1"]), 4), round(float(r["pca2"]), 4)],
        "sp": [r["random"], r["cold_drug"], r["cold_drug_cluster"]],
        "csz": sphere_size.get(r["sphere_cluster"], 0),
        "fsz": scaf_size.get(r["scaffold_id"], 0),
    })

lig_idx = defaultdict(list)
for i, d in enumerate(lig):
    lig_idx[d["sc"]].append(i)

json.dump({
    "kind": "ligand",
    "n_total_structures": 277696,
    "n_shown": len(lig),
    "note": "embedding_ligand.tsv 는 277,696 개 중 10,000 개 표본입니다. csz/fsz 는 전수 기준 묶음 크기입니다.",
    "split_names": ["random", "cold_drug", "cold_drug_cluster"],
    "nodes": lig,
    "cluster_members": {k: v for k, v in lig_idx.items() if len(v) > 1},
    "cluster_leader": {k: sphere_leader[k] for k in lig_idx if k in sphere_leader},
}, io.open(OUT / "browser_ligands.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print("ligands", len(lig), "clusters shown", len(lig_idx))

# ------------------------------------------------------------------ 단백질
pemb = list(rd(B / "data/all/splits/embedding_protein.tsv"))
pg = {r["protein_id"]: r for r in rd(B / "data/all/proteins_grouped.tsv")}

# protein_group 을 05 와 같은 규칙으로 다시 만듭니다 (30% 클러스터 + 등록번호 union-find)
parent = {}
def find(x):
    parent.setdefault(x, x)
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x
def union(a, b):
    ra, rb = find(a), find(b)
    if ra != rb:
        parent[min(ra, rb)] = max(ra, rb)
for pid, r in pg.items():
    find("P:" + pid)
for pid, r in pg.items():
    if r["cluster_30"]:
        union("P:" + pid, "C:" + r["cluster_30"])
for pid, r in pg.items():
    for a in r["uniprot_list"].split(";"):
        if a:
            union("P:" + pid, "U:" + a)
group_of = {pid: "G_" + find("P:" + pid)[2:] for pid in pg}

c30_size = defaultdict(int)
grp_size = defaultdict(int)
acc_size = defaultdict(int)
for pid, r in pg.items():
    c30_size[r["cluster_30"]] += 1
    grp_size[group_of[pid]] += 1
    for a in r["uniprot_list"].split(";"):
        if a:
            acc_size[a] += 1

prot = []
for r in pemb:
    pid = r["protein_id"]
    g = pg.get(pid, {})
    accs = [a for a in g.get("uniprot_list", "").split(";") if a]
    prot.append({
        "k": pid,
        "nm": r["target_name_example"],
        "len": int(r["seq_len"]),
        "c30": r["cluster_30"],
        "c50": g.get("cluster_50", ""),
        "gr": group_of.get(pid, ""),
        "acc": accs,
        "org": (g.get("organism_list", "") or "").split(";")[0],
        "n": int(g.get("n_measurements", 0) or 0),
        "fl": g.get("flags", ""),
        "u": [round(float(r["umap1"]), 3), round(float(r["umap2"]), 3)],
        "t": [round(float(r["tsne1"]), 3), round(float(r["tsne2"]), 3)],
        "p": [round(float(r["pca1"]), 4), round(float(r["pca2"]), 4)],
        "sp": [r["random"], r["cold_target"], r["cold_target_cluster"]],
        "csz": c30_size.get(r["cluster_30"], 0),
        "gsz": grp_size.get(group_of.get(pid, ""), 0),
    })

by_c30 = defaultdict(list)
by_grp = defaultdict(list)
by_acc = defaultdict(list)
for i, d in enumerate(prot):
    by_c30[d["c30"]].append(i)
    by_grp[d["gr"]].append(i)
    for a in d["acc"]:
        by_acc[a].append(i)

# union 이 실제로 합친 그룹: 30% 클러스터가 둘 이상 들어간 그룹
merged = {g: sorted({prot[i]["c30"] for i in v})
          for g, v in by_grp.items() if len({prot[i]["c30"] for i in v}) > 1}

json.dump({
    "kind": "protein",
    "n_total_sequences": len(pg),
    "n_shown": len(prot),
    "n_clusters_30": len(c30_size),
    "n_groups": len(grp_size),
    "note": "embedding_protein.tsv 는 전수입니다. gr 은 05_build_split_tables.py 와 같은 union-find 로 다시 만든 protein_group 입니다.",
    "split_names": ["random", "cold_target", "cold_target_cluster"],
    "nodes": prot,
    "cluster_members": {k: v for k, v in by_c30.items() if len(v) > 1},
    "group_members": {k: v for k, v in by_grp.items() if len(v) > 1},
    "accession_members": {k: v for k, v in by_acc.items() if len(v) > 1},
    "groups_that_merged_clusters": merged,
}, io.open(OUT / "browser_proteins.json", "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print("proteins", len(prot), "clusters", len(c30_size), "groups", len(grp_size),
      "groups that merged >1 cluster", len(merged))
for f in ("browser_ligands.json", "browser_proteins.json"):
    print(f, os.path.getsize(OUT / f), "bytes")
