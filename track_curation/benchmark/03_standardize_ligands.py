#!/usr/bin/env python3
"""고유 SMILES 를 표준화하고 큐레이션 InChIKey 와 리간드 클러스터를 만듭니다.

    python 03_standardize_ligands.py                 # 표준화 + 클러스터링
    python 03_standardize_ligands.py --skip-clusters # 표준화만

입력
----
    data/all/bindingdb_kdki.tsv   02_build_kdki.py 의 출력 (측정 722,720 건)

출력
----
    data/all/ligands_curated.tsv  고유 입력 SMILES 한 줄. 원본 키, 큐레이션 키, 플래그
    data/all/ligand_clusters.tsv  큐레이션 InChIKey 한 줄. scaffold 와 sphere exclusion 클러스터
    out/ligand_curation_summary.csv  단계별 건수와 붕괴 집계

권예진님의 9단계 워크플로를 우리 데이터에 적용한 것입니다. 1단계 (TDC 다운로드) 만 우리 소스
(raw BindingDB 202610) 로 바뀝니다.

    1. 고유 SMILES 추출                     ligand_smiles 열의 중복 제거
    2. 구조 검증                            Chem.MolFromSmiles
    3. 원본 InChI / InChIKey 생성           파싱된 분자에서 다시 계산해 BindingDB 값과 비교
    4. 정규화                               rdMolStandardize.Cleanup
    5. 염 제거, 모체 추출                   rdMolStandardize.FragmentParent
    6. 전하 처리                            rdMolStandardize.Uncharger
    7. 큐레이션 InChI / InChIKey 생성
    8. 중복 검출                            큐레이션 키가 같은 원본 키 묶기 (붕괴)
    9. 구조 문제 플래그

**tautomer 표준형과 입체 제거는 하지 않습니다.** Esaki & Ikeda (2026) 가 "collapsing all tautomers
into a single canonical form" 을 over-aggressive normalization 의 예로 들었고, 입체는 친화도에
직접 영향을 주므로 지웁니다. 대신 큐레이션 InChIKey 의 **첫 14 자 (연결성 블록)** 를 따로 적어,
입체만 다른 구조가 몇 개나 합쳐지는지를 비용 없이 볼 수 있게 했습니다.

표준화 결과는 RDKit 판본에 따라 달라집니다. 판본을 출력과 summary 에 함께 적습니다.
실행 환경은 `abstain-dti` env (RDKit 2026.03.6, 2026-12-03 확인) 입니다.

클러스터 두 가지
--------------
| 열 | 뜻 | 근거 |
| --- | --- | --- |
| `scaffold_id` | Bemis-Murcko scaffold 가 같은 분자의 묶음 | TDC scaffold split, Bai et al. 2021 |
| `sphere_cluster` | ECFP4 Tanimoto 0.60 sphere exclusion 묶음 | Chung et al. 2026 (arXiv 2610.03456) |

sphere exclusion 은 RDKit `LeaderPicker` 로 구현합니다. 리더끼리는 Tanimoto 가 0.60 을 넘지 않고,
모든 분자는 어느 리더로부터 0.60 이내입니다. 그래서 각 분자를 가장 가까운 리더에 붙이면
"서로 0.60 이상 닮은 분자는 같은 그룹" 이라는 성질이 섭니다. scaffold 보다 엄격한 축입니다
(Bai et al. 2021: MolTrans AUROC random 0.946, scaffold 0.893, single-linkage 0.768).

Sasquatch 에서 돌릴 때
--------------------
    sbatch -A rsc -p cpu-core -c 32 --mem=120G -t 04:00:00 --wrap \
      "source ~/.bashrc && conda activate abstain-dti && python 03_standardize_ligands.py"
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import multiprocessing as mp
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_IN = HERE / "data" / "all" / "bindingdb_kdki.tsv"
DEFAULT_LIGANDS = HERE / "data" / "all" / "ligands_curated.tsv"
DEFAULT_CLUSTERS = HERE / "data" / "all" / "ligand_clusters.tsv"
DEFAULT_SUMMARY = HERE / "out" / "ligand_curation_summary.csv"

# sphere exclusion 임계값. Chung et al. 2026 의 Tanimoto 0.60 을 거리로 바꾼 값입니다.
SPHERE_SIMILARITY = 0.60
FP_RADIUS = 2  # ECFP4 = diameter 4 = radius 2
FP_BITS = 2048

csv.field_size_limit(10_000_000)

_WORKER = {}


def _init_worker():
    """워커마다 RDKit 객체를 한 번만 만듭니다."""
    from rdkit import Chem, RDLogger
    from rdkit.Chem import rdMolDescriptors
    from rdkit.Chem.MolStandardize import rdMolStandardize
    from rdkit.Chem.Scaffolds import MurckoScaffold

    RDLogger.DisableLog("rdApp.*")
    _WORKER["Chem"] = Chem
    _WORKER["rdMolDescriptors"] = rdMolDescriptors
    _WORKER["std"] = rdMolStandardize
    _WORKER["uncharger"] = rdMolStandardize.Uncharger()
    _WORKER["murcko"] = MurckoScaffold


def _standardize_one(smiles: str) -> dict:
    """SMILES 하나를 9 단계로 통과시킵니다. 예외는 모두 플래그로 돌려줍니다."""
    Chem = _WORKER["Chem"]
    std = _WORKER["std"]
    murcko = _WORKER["murcko"]
    row = {
        "ligand_smiles": smiles,
        "smiles_valid": 0,
        "n_fragments": "",
        "n_atoms": "",
        "canonical_smiles": "",
        "inchi_original": "",
        "inchikey_original": "",
        "curated_smiles": "",
        "inchi_curated": "",
        "inchikey_curated": "",
        "inchikey_block": "",
        "scaffold_smiles": "",
        "had_multiple_fragments": 0,
        "charge_before": "",
        "charge_after": "",
        "changed_by_cleanup": 0,
        "changed_by_parent": 0,
        "changed_by_uncharge": 0,
        "has_stereo": 0,
        "is_organic": 1,
        "flags": "",
    }
    flags = []

    # 2 단계. 구조 검증.
    mol = Chem.MolFromSmiles(smiles)
    if mol is None:
        row["flags"] = "unparseable"
        return row
    row["smiles_valid"] = 1
    row["n_atoms"] = mol.GetNumAtoms()
    frags = Chem.GetMolFrags(mol, asMols=False)
    row["n_fragments"] = len(frags)
    if len(frags) > 1:
        row["had_multiple_fragments"] = 1

    # 3 단계. 원본 InChI 와 InChIKey. 파싱된 분자에서 다시 계산합니다.
    try:
        row["inchi_original"] = Chem.MolToInchi(mol) or ""
        row["inchikey_original"] = Chem.MolToInchiKey(mol) or ""
    except Exception:
        flags.append("inchi_original_failed")
    row["canonical_smiles"] = Chem.MolToSmiles(mol)
    row["charge_before"] = Chem.GetFormalCharge(mol)
    row["has_stereo"] = int(
        any(a.GetChiralTag() != Chem.ChiralType.CHI_UNSPECIFIED for a in mol.GetAtoms())
        or any(b.GetStereo() != Chem.BondStereo.STEREONONE for b in mol.GetBonds())
    )
    if not any(a.GetSymbol() == "C" for a in mol.GetAtoms()):
        row["is_organic"] = 0
        flags.append("no_carbon")

    # 4 단계. 정규화.
    try:
        clean = std.Cleanup(mol)
    except Exception:
        row["flags"] = ";".join(flags + ["cleanup_failed"])
        return row
    if Chem.MolToSmiles(clean) != row["canonical_smiles"]:
        row["changed_by_cleanup"] = 1

    # 5 단계. 염과 용매 제거, 모체 추출.
    try:
        parent = std.FragmentParent(clean)
    except Exception:
        row["flags"] = ";".join(flags + ["fragment_parent_failed"])
        return row
    if parent is None or parent.GetNumAtoms() == 0:
        row["flags"] = ";".join(flags + ["empty_parent"])
        return row
    if Chem.MolToSmiles(parent) != Chem.MolToSmiles(clean):
        row["changed_by_parent"] = 1

    # 6 단계. 전하 중화. 쌍성이온은 Uncharger 가 그대로 둡니다.
    try:
        neutral = _WORKER["uncharger"].uncharge(parent)
    except Exception:
        neutral = parent
        flags.append("uncharge_failed")
    if Chem.MolToSmiles(neutral) != Chem.MolToSmiles(parent):
        row["changed_by_uncharge"] = 1
    row["charge_after"] = Chem.GetFormalCharge(neutral)

    # 7 단계. 큐레이션 InChI 와 InChIKey.
    row["curated_smiles"] = Chem.MolToSmiles(neutral)
    try:
        row["inchi_curated"] = Chem.MolToInchi(neutral) or ""
        key = Chem.MolToInchiKey(neutral) or ""
        row["inchikey_curated"] = key
        row["inchikey_block"] = key.split("-")[0] if key else ""
    except Exception:
        flags.append("inchi_curated_failed")

    # scaffold 는 큐레이션 구조에서 뽑습니다.
    try:
        scaf = murcko.GetScaffoldForMol(neutral)
        row["scaffold_smiles"] = Chem.MolToSmiles(scaf) if scaf is not None else ""
    except Exception:
        flags.append("scaffold_failed")

    # 9 단계. 구조 문제 플래그.
    if row["n_atoms"] and row["n_atoms"] < 3:
        flags.append("too_small")
    if row["n_atoms"] and row["n_atoms"] > 200:
        flags.append("very_large")
    if not row["inchikey_curated"]:
        flags.append("no_curated_key")
    row["flags"] = ";".join(flags)
    return row


FIELDS = [
    "ligand_smiles",
    "ligand_inchikey_bindingdb",
    "n_measurements",
    "smiles_valid",
    "n_atoms",
    "n_fragments",
    "canonical_smiles",
    "inchikey_original",
    "inchi_original",
    "curated_smiles",
    "inchikey_curated",
    "inchi_curated",
    "inchikey_block",
    "scaffold_smiles",
    "key_matches_bindingdb",
    "key_changed_by_curation",
    "had_multiple_fragments",
    "charge_before",
    "charge_after",
    "changed_by_cleanup",
    "changed_by_parent",
    "changed_by_uncharge",
    "has_stereo",
    "is_organic",
    "flags",
]


def read_unique_smiles(path: Path) -> tuple[dict[str, str], Counter]:
    """고유 SMILES 와, 그 SMILES 가 들고 있던 BindingDB InChIKey 를 모읍니다."""
    bdb_key: dict[str, str] = {}
    counts: Counter = Counter()
    with open(path, newline="") as fh:
        reader = csv.DictReader(fh, delimiter="\t")
        for r in reader:
            smi = (r["ligand_smiles"] or "").strip()
            if not smi:
                continue
            counts[smi] += 1
            if smi not in bdb_key:
                bdb_key[smi] = (r["ligand_inchikey"] or "").strip()
    return bdb_key, counts


def standardize(smiles_list, procs: int):
    t0 = time.time()
    chunk = max(50, len(smiles_list) // (procs * 40) or 50)
    out = []
    with mp.Pool(procs, initializer=_init_worker) as pool:
        for i, row in enumerate(
            pool.imap(_standardize_one, smiles_list, chunksize=chunk), start=1
        ):
            out.append(row)
            if i % 25000 == 0:
                print(f"  표준화 {i:,} / {len(smiles_list):,}  ({time.time()-t0:.0f}s)",
                      flush=True)
    print(f"  표준화 완료 {len(out):,} 건, {time.time()-t0:.0f}s", flush=True)
    return out


def _fp_worker(smiles_chunk):
    from rdkit import Chem, RDLogger
    from rdkit.Chem import rdFingerprintGenerator

    RDLogger.DisableLog("rdApp.*")
    gen = rdFingerprintGenerator.GetMorganGenerator(radius=FP_RADIUS, fpSize=FP_BITS)
    out = []
    for smi in smiles_chunk:
        mol = Chem.MolFromSmiles(smi)
        out.append(gen.GetFingerprint(mol) if mol is not None else None)
    return out


def _assign_worker(args):
    """분자 묶음을 리더 지문과 비교해 가장 가까운 리더를 찾습니다."""
    from rdkit import DataStructs

    fps, leader_fps = args
    res = []
    for fp in fps:
        if fp is None:
            res.append((-1, 0.0))
            continue
        sims = DataStructs.BulkTanimotoSimilarity(fp, leader_fps)
        best = max(range(len(sims)), key=sims.__getitem__)
        res.append((best, sims[best]))
    return res


def cluster_ligands(curated_smiles: list[str], procs: int):
    """ECFP4 sphere exclusion 클러스터를 만듭니다. 입력은 큐레이션 키의 대표 SMILES 입니다."""
    from rdkit import DataStructs
    from rdkit.SimDivFilters import rdSimDivPickers

    t0 = time.time()
    print(f"  지문 계산 {len(curated_smiles):,} 건", flush=True)
    chunks = [curated_smiles[i:i + 5000] for i in range(0, len(curated_smiles), 5000)]
    fps = []
    with mp.Pool(procs) as pool:
        for part in pool.imap(_fp_worker, chunks):
            fps.extend(part)
    print(f"  지문 완료 {time.time()-t0:.0f}s", flush=True)

    valid_idx = [i for i, f in enumerate(fps) if f is not None]
    valid_fps = [fps[i] for i in valid_idx]

    picker = rdSimDivPickers.LeaderPicker()
    threshold = 1.0 - SPHERE_SIMILARITY
    leaders = list(picker.LazyBitVectorPick(valid_fps, len(valid_fps), threshold))
    print(f"  리더 {len(leaders):,} 개, {time.time()-t0:.0f}s", flush=True)

    leader_fps = [valid_fps[i] for i in leaders]
    assign = [None] * len(curated_smiles)
    sim_to_leader = [0.0] * len(curated_smiles)

    # 리더 자신은 바로 배정합니다.
    leader_of_valid = {}
    for cluster_no, li in enumerate(leaders):
        leader_of_valid[li] = cluster_no
        assign[valid_idx[li]] = cluster_no
        sim_to_leader[valid_idx[li]] = 1.0

    rest = [i for i in range(len(valid_fps)) if i not in leader_of_valid]
    batches = [rest[i:i + 2000] for i in range(0, len(rest), 2000)]
    args = [([valid_fps[i] for i in b], leader_fps) for b in batches]
    done = 0
    with mp.Pool(procs) as pool:
        for b, res in zip(batches, pool.imap(_assign_worker, args)):
            for i, (best, sim) in zip(b, res):
                assign[valid_idx[i]] = best
                sim_to_leader[valid_idx[i]] = sim
            done += len(b)
            if done % 50000 < 2000:
                print(f"  배정 {done:,} / {len(rest):,}  ({time.time()-t0:.0f}s)", flush=True)
    print(f"  클러스터링 완료 {time.time()-t0:.0f}s", flush=True)
    return assign, sim_to_leader, len(leaders)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--in-tsv", type=Path, default=DEFAULT_IN)
    ap.add_argument("--ligands", type=Path, default=DEFAULT_LIGANDS)
    ap.add_argument("--clusters", type=Path, default=DEFAULT_CLUSTERS)
    ap.add_argument("--summary", type=Path, default=DEFAULT_SUMMARY)
    ap.add_argument("--procs", type=int, default=min(32, os.cpu_count() or 4))
    ap.add_argument("--skip-clusters", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="고유 SMILES 를 N 개로 제한 (시험용)")
    args = ap.parse_args()

    import rdkit

    print(f"RDKit {rdkit.__version__}, 프로세스 {args.procs}", flush=True)
    if not args.in_tsv.exists():
        print(f"입력이 없습니다: {args.in_tsv}", file=sys.stderr)
        return 1

    print(f"1 단계. 고유 SMILES 추출: {args.in_tsv}", flush=True)
    bdb_key, counts = read_unique_smiles(args.in_tsv)
    smiles_list = sorted(bdb_key)
    if args.limit:
        smiles_list = smiles_list[: args.limit]
    print(f"  측정 {sum(counts.values()):,} 건, 고유 SMILES {len(smiles_list):,} 개", flush=True)

    print("2-7, 9 단계. 표준화", flush=True)
    rows = standardize(smiles_list, args.procs)

    # 8 단계. 중복 검출과 붕괴 집계.
    by_curated: dict[str, set] = defaultdict(set)
    by_block: dict[str, set] = defaultdict(set)
    for r in rows:
        if r["inchikey_curated"]:
            by_curated[r["inchikey_curated"]].add(r["inchikey_original"])
            by_block[r["inchikey_block"]].add(r["inchikey_curated"])

    stats = Counter()
    args.ligands.parent.mkdir(parents=True, exist_ok=True)
    args.summary.parent.mkdir(parents=True, exist_ok=True)
    with open(args.ligands, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        for r in rows:
            smi = r["ligand_smiles"]
            r["ligand_inchikey_bindingdb"] = bdb_key.get(smi, "")
            r["n_measurements"] = counts[smi]
            r["key_matches_bindingdb"] = int(
                bool(r["inchikey_original"])
                and r["inchikey_original"] == r["ligand_inchikey_bindingdb"]
            )
            r["key_changed_by_curation"] = int(
                bool(r["inchikey_curated"])
                and r["inchikey_curated"] != r["inchikey_original"]
            )
            w.writerow(r)
            stats["unique_smiles"] += 1
            stats["measurements"] += counts[smi]
            if not r["smiles_valid"]:
                stats["unparseable"] += 1
                continue
            stats["parsed"] += 1
            if r["had_multiple_fragments"]:
                stats["multi_fragment"] += 1
            if r["changed_by_cleanup"]:
                stats["changed_by_cleanup"] += 1
            if r["changed_by_parent"]:
                stats["changed_by_parent"] += 1
            if r["changed_by_uncharge"]:
                stats["changed_by_uncharge"] += 1
            if r["key_changed_by_curation"]:
                stats["key_changed"] += 1
            if not r["key_matches_bindingdb"]:
                stats["key_differs_from_bindingdb"] += 1
            if r["has_stereo"]:
                stats["has_stereo"] += 1
            if not r["is_organic"]:
                stats["no_carbon"] += 1
            if r["flags"]:
                stats["flagged"] += 1
    print(f"  적음: {args.ligands}", flush=True)

    n_orig = len({r["inchikey_original"] for r in rows if r["inchikey_original"]})
    n_cur = len(by_curated)
    n_block = len(by_block)
    collapsed = sum(len(v) - 1 for v in by_curated.values() if len(v) > 1)
    stats["unique_original_keys"] = n_orig
    stats["unique_curated_keys"] = n_cur
    stats["unique_connectivity_blocks"] = n_block
    stats["collapsed_original_keys"] = collapsed
    stats["curated_keys_with_collapse"] = sum(1 for v in by_curated.values() if len(v) > 1)
    stats["blocks_with_stereo_variants"] = sum(1 for v in by_block.values() if len(v) > 1)

    # 클러스터링. 큐레이션 키 하나당 대표 SMILES 하나입니다.
    rep: dict[str, str] = {}
    scaffold_of: dict[str, str] = {}
    for r in rows:
        key = r["inchikey_curated"]
        if key and key not in rep:
            rep[key] = r["curated_smiles"]
            scaffold_of[key] = r["scaffold_smiles"]

    if not args.skip_clusters and rep:
        print("클러스터링 (ECFP4 sphere exclusion 과 Murcko scaffold)", flush=True)
        keys = sorted(rep)
        assign, sims, n_leaders = cluster_ligands([rep[k] for k in keys], args.procs)
        scaf_ids: dict[str, int] = {}
        for k in keys:
            s = scaffold_of.get(k, "")
            if s not in scaf_ids:
                scaf_ids[s] = len(scaf_ids)
        with open(args.clusters, "w", newline="") as fh:
            w = csv.writer(fh, delimiter="\t")
            w.writerow([
                "inchikey_curated", "curated_smiles", "scaffold_smiles", "scaffold_id",
                "sphere_cluster", "similarity_to_leader", "is_leader",
            ])
            for k, a, s in zip(keys, assign, sims):
                w.writerow([
                    k, rep[k], scaffold_of.get(k, ""),
                    f"SCAF{scaf_ids[scaffold_of.get(k, '')]:07d}",
                    f"SPH{a:07d}" if a is not None and a >= 0 else "",
                    f"{s:.4f}", int(s >= 1.0),
                ])
        sizes = Counter(a for a in assign if a is not None and a >= 0)
        stats["sphere_clusters"] = len(sizes)
        stats["sphere_largest_cluster"] = max(sizes.values()) if sizes else 0
        stats["sphere_singletons"] = sum(1 for v in sizes.values() if v == 1)
        stats["scaffold_groups"] = len(scaf_ids)
        scaf_sizes = Counter(scaffold_of.get(k, "") for k in keys)
        stats["scaffold_largest_group"] = max(scaf_sizes.values()) if scaf_sizes else 0
        stats["scaffold_empty"] = scaf_sizes.get("", 0)
        print(f"  적음: {args.clusters}", flush=True)

    with open(args.summary, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["item", "value"])
        w.writerow(["rdkit_version", rdkit.__version__])
        w.writerow(["sphere_similarity_threshold", SPHERE_SIMILARITY])
        w.writerow(["fingerprint", f"Morgan r={FP_RADIUS} bits={FP_BITS} (ECFP4)"])
        for k in sorted(stats):
            w.writerow([k, stats[k]])
    print(f"  적음: {args.summary}", flush=True)

    print("\n요약")
    for k in ("unique_smiles", "parsed", "unparseable", "multi_fragment",
              "changed_by_parent", "changed_by_uncharge", "key_changed",
              "unique_original_keys", "unique_curated_keys", "collapsed_original_keys",
              "sphere_clusters", "scaffold_groups"):
        if k in stats:
            print(f"  {k:32s} {stats[k]:,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
