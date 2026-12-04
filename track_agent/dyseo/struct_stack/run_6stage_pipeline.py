"""Full 6-Stage Structural Biology Pipeline (Stage 1 -> Stage 6)
Implements the exact 6-stage architecture:
  Stage 1: RCSB PDB + RDKit + UniProt (via stage1_prep.py)
  Stage 2: Multi-source pocket hypothesis generation
           - RCSB PDB experimental holo pockets
           - P2Rank & Fpocket (ligand-independent cavity detection)
           - DiffDock-L (blind docking)
           - Boltz-2 & Protenix v2 (co-folding)
  Stage 3: US-align + Residue mapping + Spatial clustering -> Pocket A/B/C/D
  Stage 4: Foldseek (local search) + ProBiS (local pocket surface similarity)
  Stage 5: GNINA multi-pocket ensemble docking (Pocket x Receptor conf x Ligand state)
  Stage 6: PoseBusters pose validation (Pass/Fail + failure causes)

GPU tools run strictly sequentially (1 GPU job at a time) for RTX 3060 12 GB VRAM safety.
Zero truth leakage: reads ONLY Stage 1 public outputs + raw (smiles, sequence).
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import gemmi
import numpy as np
from rdkit import Chem
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.spatial.distance import pdist

ROOT = Path(os.environ.get("STRUCT_STACK_ROOT", Path(__file__).resolve().parent))
BIN = ROOT / "bin"
RUNS = ROOT / "runs"

BOLTZ_BIN = Path(os.environ.get("BOLTZ_BIN", ROOT / "envs/boltz2/bin/boltz"))
DIFFDOCK_PY = Path(os.environ.get("DIFFDOCK_PY", ROOT / "envs/diffdock/bin/python"))
DIFFDOCK_REPO = Path(os.environ.get("DIFFDOCK_REPO", ROOT / "src/DiffDock"))
CPU_PY = Path(os.environ.get("CPU_PY", ROOT / "envs/cpu-tools/bin/python"))
PROTENIX_PY = Path(os.environ.get("PROTENIX_BIN", ROOT / "envs/protenix/bin/protenix"))
PROTENIX_ROOT = Path(os.environ.get("PROTENIX_ROOT_DIR", ROOT / "cache/protenix"))

FOLDSEEK_REF_DIR = Path(os.environ.get("FOLDSEEK_REF_DIR", ROOT / "cache/foldseek_holo_refs"))
PROBIS_LD = os.environ.get("PROBIS_LD_LIBRARY_PATH", "")

AA3_TO_1 = {
    "ALA": "A", "ARG": "R", "ASN": "N", "ASP": "D", "CYS": "C",
    "GLN": "Q", "GLU": "E", "GLY": "G", "HIS": "H", "ILE": "I",
    "LEU": "L", "LYS": "K", "MET": "M", "PHE": "F", "PRO": "P",
    "SER": "S", "THR": "T", "TRP": "W", "TYR": "Y", "VAL": "V",
}
STANDARD_AA = set(AA3_TO_1.keys()) | {"MSE", "SEP", "TPO", "PTR", "CSO", "KCX"}


def run_cmd(cmd: list[str], cwd: Path | None = None, env: dict | None = None, timeout: int = 600) -> tuple[int, str]:
    full_env = os.environ.copy()
    if env:
        full_env.update(env)
    try:
        proc = subprocess.run(
            cmd, cwd=str(cwd) if cwd else None, env=full_env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, timeout=timeout,
        )
        return proc.returncode, proc.stdout
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode("utf-8", errors="ignore") if isinstance(e.stdout, bytes) else (e.stdout or "")
        return 124, f"TIMEOUT({timeout}s)\n" + out[-1000:]
    except Exception as e:
        return 1, f"EXCEPTION: {type(e).__name__}: {e}"


def pdb_sequence(pdb_path: Path) -> str:
    st = gemmi.read_structure(str(pdb_path))
    seq = []
    for res in st[0][0]:
        if res.name in AA3_TO_1:
            seq.append(AA3_TO_1[res.name])
    return "".join(seq)


def load_receptor_atoms(pdb_path: Path) -> tuple[np.ndarray, list[tuple[int, str]]]:
    st = gemmi.read_structure(str(pdb_path))
    coords = []
    meta = []
    for res in st[0][0]:
        if res.name in STANDARD_AA:
            for a in res:
                if a.element != gemmi.Element("H"):
                    coords.append([a.pos.x, a.pos.y, a.pos.z])
                    meta.append((res.seqid.num, res.name))
    return (np.array(coords, dtype=float) if coords else np.zeros((0, 3))), meta


def pocket_residues_from_coords(
    lig_coords: np.ndarray, rec_coords: np.ndarray, rec_meta: list[tuple[int, str]], cutoff: float = 5.0
) -> list[str]:
    if len(lig_coords) == 0 or len(rec_coords) == 0:
        return []
    dists = np.linalg.norm(rec_coords[:, None, :] - lig_coords[None, :, :], axis=-1)
    hits = np.where(dists.min(axis=1) <= cutoff)[0]
    return sorted({f"{rec_meta[i][1]}:{rec_meta[i][0]}" for i in hits})


def sdf_heavy_coords(sdf_path: Path, idx: int = 0) -> np.ndarray:
    suppl = Chem.SDMolSupplier(str(sdf_path), removeHs=True, sanitize=False)
    if not suppl or len(suppl) <= idx or suppl[idx] is None:
        return np.zeros((0, 3))
    mol = suppl[idx]
    conf = mol.GetConformer()
    pts = []
    for a in mol.GetAtoms():
        if a.GetAtomicNum() > 1:
            p = conf.GetAtomPosition(a.GetIdx())
            pts.append([p.x, p.y, p.z])
    return np.array(pts, dtype=float)


# ---------------------------------------------------------------------------
# STAGE 2: MULTI-SOURCE POCKET HYPOTHESIS GENERATION
# ---------------------------------------------------------------------------

def run_p2rank(receptor_pdb: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / f"{receptor_pdb.name}_predictions.csv"
    if not csv_path.exists():
        rc, out = run_cmd([str(BIN / "prank"), "predict", "-f", str(receptor_pdb), "-o", str(out_dir), "-threads", "4"], timeout=180)
        (out_dir / "p2rank.log").write_text(out[-4000:])
        if rc != 0 or not csv_path.exists():
            return {"status": "failed", "rc": rc, "pockets": [], "log_tail": out[-400:]}

    pockets = []
    with csv_path.open() as f:
        reader = csv.DictReader(f)
        for row in reader:
            row = {k.strip(): v.strip() for k, v in row.items()}
            try:
                pockets.append({
                    "source": "p2rank",
                    "rank": int(row["rank"]),
                    "score": round(float(row["score"]), 3),
                    "probability": round(float(row.get("probability", 0.0)), 3),
                    "centroid": [
                        round(float(row["center_x"]), 3),
                        round(float(row["center_y"]), 3),
                        round(float(row["center_z"]), 3),
                    ],
                    "residue_ids": row.get("residue_ids", "").split()[:25],
                })
            except Exception:
                continue
            if len(pockets) >= 3:
                break
    return {"status": "ok", "pockets": pockets}


def run_fpocket(receptor_pdb: Path, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    work_pdb = out_dir / receptor_pdb.name
    shutil.copy2(receptor_pdb, work_pdb)
    fp_out_dir = out_dir / f"{work_pdb.stem}_out"
    info_txt = fp_out_dir / f"{work_pdb.stem}_info.txt"
    if not info_txt.exists():
        rc, out = run_cmd([str(BIN / "fpocket"), "-f", str(work_pdb)], cwd=out_dir, timeout=180)
        (out_dir / "fpocket.log").write_text(out[-4000:])
        if rc != 0 or not info_txt.exists():
            return {"status": "failed", "rc": rc, "pockets": [], "log_tail": out[-400:]}

    pockets = []
    txt = info_txt.read_text()
    blocks = re.split(r"Pocket\s+(\d+)\s*:", txt)[1:]
    for i in range(0, len(blocks), 2):
        pnum = int(blocks[i])
        body = blocks[i + 1]
        m_score = re.search(r"Score\s*:\s*([-\d.]+)", body)
        m_drug = re.search(r"Druggability Score\s*:\s*([-\d.]+)", body)
        m_vol = re.search(r"Volume\s*:\s*([-\d.]+)", body)
        atm_pdb = fp_out_dir / "pockets" / f"pocket{pnum}_atm.pdb"
        centroid = None
        if atm_pdb.exists():
            pts = []
            for line in atm_pdb.read_text().splitlines():
                if line.startswith(("ATOM", "HETATM")):
                    try:
                        pts.append([float(line[30:38]), float(line[38:46]), float(line[46:54])])
                    except Exception:
                        pass
            if pts:
                centroid = [round(float(x), 3) for x in np.mean(pts, axis=0)]
        if centroid is None:
            continue
        pockets.append({
            "source": "fpocket",
            "rank": pnum,
            "score": round(float(m_score.group(1)), 3) if m_score else None,
            "druggability": round(float(m_drug.group(1)), 3) if m_drug else None,
            "volume_A3": round(float(m_vol.group(1)), 1) if m_vol else None,
            "centroid": centroid,
        })
    # Sort ALL detected pockets by druggability then score before taking top 3
    pockets.sort(key=lambda x: (x.get("druggability") or 0.0, x.get("score") or 0.0), reverse=True)
    return {"status": "ok", "pockets": pockets[:3]}


def run_diffdock(receptor_pdb: Path, clean_smiles: str, qid: str, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    complex_dir = out_dir / qid
    rank1_files = list(complex_dir.glob("rank1_confidence*.sdf")) if complex_dir.exists() else []
    if not rank1_files:
        cmd = [
            str(DIFFDOCK_PY), "inference.py",
            "--config", "default_inference_args.yaml",
            "--complex_name", qid,
            "--protein_path", str(receptor_pdb),
            "--ligand_description", clean_smiles,
            "--out_dir", str(out_dir),
            "--samples_per_complex", "5",
            "--batch_size", "5",
            "--inference_steps", "15",
        ]
        rc, out = run_cmd(cmd, cwd=DIFFDOCK_REPO, timeout=600)
        (out_dir / "diffdock.log").write_text(out[-6000:])
        rank1_files = list(complex_dir.glob("rank1_confidence*.sdf")) if complex_dir.exists() else []
        if not rank1_files:
            # fallback: rank1.sdf
            rank1_files = list(complex_dir.glob("rank1*.sdf")) if complex_dir.exists() else []
        if not rank1_files:
            return {"status": "failed", "rc": rc, "log_tail": out[-500:]}

    poses = []
    for p in sorted(complex_dir.glob("rank*_confidence*.sdf")):
        m = re.search(r"rank(\d+)_confidence([-\d.]+)\.sdf", p.name)
        if not m:
            continue
        rank = int(m.group(1))
        conf = float(m.group(2))
        pts = sdf_heavy_coords(p)
        if len(pts) == 0:
            continue
        poses.append({
            "source": "diffdock_l",
            "rank": rank,
            "confidence": round(conf, 3),
            "sdf_path": str(p),
            "centroid": [round(float(x), 3) for x in pts.mean(axis=0)],
        })
    poses.sort(key=lambda x: x["rank"])
    return {"status": "ok" if poses else "failed", "top_poses": poses[:3]}


def extract_cofold_complex(cif_path: Path, out_prot_pdb: Path, out_lig_sdf: Path, ref_smiles: str) -> dict:
    """Extract protein chain A as standard PDB and ligand chain as SDF from Boltz-2 / Protenix mmCIF."""
    st = gemmi.read_structure(str(cif_path))
    model = st[0]

    # Protein chain = longest standard-AA chain
    prot_chain = None
    lig_res = None
    for ch in model:
        aa_count = sum(1 for r in ch if r.name in STANDARD_AA)
        if aa_count >= 20 and (prot_chain is None or aa_count > sum(1 for r in prot_chain if r.name in STANDARD_AA)):
            prot_chain = ch
    for ch in model:
        if ch is prot_chain:
            continue
        for r in ch:
            heavy = [a for a in r if a.element != gemmi.Element("H")]
            if len(heavy) >= 6:
                lig_res = (ch.name, r)
                break
        if lig_res:
            break

    if prot_chain is None or lig_res is None:
        return {"ok": False, "error": "Could not split protein and ligand chains from cofold CIF"}

    # Write clean protein PDB (chain A)
    p_st = gemmi.Structure()
    p_m = gemmi.Model("1")
    p_c = gemmi.Chain("A")
    for r in prot_chain:
        if r.name in STANDARD_AA:
            p_c.add_residue(r.clone())
    p_m.add_chain(p_c)
    p_st.add_model(p_m)
    p_st.write_pdb(str(out_prot_pdb))

    # Write ligand PDB block -> RDKit mol -> assign bond orders from reference SMILES -> SDF
    l_st = gemmi.Structure()
    l_m = gemmi.Model("1")
    l_c = gemmi.Chain("L")
    l_c.add_residue(lig_res[1].clone())
    l_m.add_chain(l_c)
    l_st.add_model(l_m)
    tmp_lig_pdb = out_lig_sdf.with_suffix(".pdb")
    l_st.write_pdb(str(tmp_lig_pdb))

    raw_mol = Chem.MolFromPDBFile(str(tmp_lig_pdb), removeHs=True, sanitize=False)
    ref_mol = Chem.MolFromSmiles(ref_smiles)
    final_mol = raw_mol
    if raw_mol is not None and ref_mol is not None:
        try:
            from rdkit.Chem import AllChem as _AC
            final_mol = _AC.AssignBondOrdersFromTemplate(ref_mol, raw_mol)
        except Exception:
            try:
                Chem.SanitizeMol(raw_mol)
                final_mol = raw_mol
            except Exception:
                final_mol = raw_mol

    if final_mol is None:
        return {"ok": False, "error": "RDKit failed to read ligand from cofold CIF"}
    w = Chem.SDWriter(str(out_lig_sdf))
    w.write(final_mol)
    w.close()

    pts = sdf_heavy_coords(out_lig_sdf)
    return {
        "ok": True,
        "protein_pdb": str(out_prot_pdb),
        "ligand_sdf": str(out_lig_sdf),
        "n_prot_residues": len(p_c),
        "n_lig_heavy": len(pts),
        "raw_ligand_centroid": [round(float(x), 3) for x in pts.mean(axis=0)] if len(pts) else None,
    }


def run_boltz2(seq: str, clean_smiles: str, qid: str, out_dir: Path, fallback_seq: str | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)

    def _run_once(use_seq: str, tag: str) -> tuple[bool, dict]:
        yaml_path = out_dir / f"{tag}.yaml"
        yaml_path.write_text(
            f"version: 1\n"
            f"sequences:\n"
            f"  - protein:\n"
            f"      id: A\n"
            f"      sequence: {use_seq}\n"
            f"      msa: empty\n"
            f"  - ligand:\n"
            f"      id: L\n"
            f"      smiles: '{clean_smiles}'\n"
            f"properties:\n"
            f"  - affinity:\n"
            f"      binder: L\n"
        )
        pred_root = out_dir / f"boltz_results_{tag}" / "predictions" / tag
        cifs = list(pred_root.glob(f"{tag}_model_*.cif")) if pred_root.exists() else []
        if not cifs:
            cmd = [
                str(BOLTZ_BIN), "predict", str(yaml_path),
                "--out_dir", str(out_dir),
                "--cache", str(ROOT / "cache/boltz"),
                "--model", "boltz2",
                "--accelerator", "gpu",
                "--recycling_steps", "3",
                "--sampling_steps", "50",
                "--diffusion_samples", "1",
                "--sampling_steps_affinity", "50",
                "--diffusion_samples_affinity", "1",
                "--num_workers", "2",
                "--override",
            ]
            rc, out = run_cmd(cmd, timeout=600)
            (out_dir / f"boltz_{tag}.log").write_text(out[-6000:])
            cifs = list(pred_root.glob(f"{tag}_model_*.cif")) if pred_root.exists() else []
            if not cifs:
                is_oom = "OutOfMemoryError" in out or "CUDA out of memory" in out
                return False, {"status": "oom" if is_oom else "failed", "rc": rc, "log_tail": out[-500:]}

        cif_path = sorted(cifs)[0]
        conf_jsons = list(pred_root.glob("confidence_*.json"))
        aff_jsons = list(pred_root.glob("affinity_*.json"))
        conf = json.loads(conf_jsons[0].read_text()) if conf_jsons else {}
        aff = json.loads(aff_jsons[0].read_text()) if aff_jsons else {}

        ext = extract_cofold_complex(
            cif_path, out_dir / f"boltz_{tag}_prot.pdb", out_dir / f"boltz_{tag}_lig.sdf", clean_smiles
        )
        return True, {
            "status": "ok",
            "tag": tag,
            "seq_len_used": len(use_seq),
            "cif_path": str(cif_path),
            "protein_pdb": ext.get("protein_pdb"),
            "ligand_sdf": ext.get("ligand_sdf"),
            "raw_ligand_centroid": ext.get("raw_ligand_centroid"),
            "confidence_score": conf.get("confidence_score"),
            "ptm": conf.get("ptm"),
            "iptm": conf.get("iptm"),
            "ligand_iptm": conf.get("ligand_iptm"),
            "complex_plddt": conf.get("complex_plddt"),
            "affinity_pred_value_log10uM": aff.get("affinity_pred_value"),
            "affinity_probability_binary": aff.get("affinity_probability_binary"),
        }

    # On 12 GB VRAM, sequences > 520 aa may OOM; try full sequence up to 550 aa, else log & use domain sequence
    if len(seq) <= 550:
        ok, res = _run_once(seq, qid)
        if ok:
            res["domain_cropped_for_vram"] = False
            return res
        if res.get("status") == "oom" and fallback_seq and len(fallback_seq) < len(seq):
            ok2, res2 = _run_once(fallback_seq, f"{qid}_domain")
            res2["full_length_oom"] = True
            res2["domain_cropped_for_vram"] = True
            return res2
        return res
    else:
        if fallback_seq and len(fallback_seq) <= 550:
            ok2, res2 = _run_once(fallback_seq, f"{qid}_domain")
            res2["full_length_skipped_vram_guard"] = f"len={len(seq)}>550 on 12GB GPU; used PDB domain len={len(fallback_seq)}"
            res2["domain_cropped_for_vram"] = True
            return res2
        ok, res = _run_once(seq, qid)
        return res


def run_protenix(seq: str, clean_smiles: str, qid: str, out_dir: Path, fallback_seq: str | None = None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)

    def _run_once(use_seq: str, tag: str) -> tuple[bool, dict]:
        inp_json = out_dir / f"{tag}_input.json"
        inp_json.write_text(json.dumps([{
            "name": tag,
            "sequences": [
                {"proteinChain": {"sequence": use_seq, "count": 1}},
                {"ligand": {"ligand": clean_smiles, "count": 1}},
            ],
        }], indent=2))
        pred_dir = out_dir / tag / "seed_101" / "predictions"
        cifs = list(pred_dir.glob(f"{tag}_sample_*.cif")) if pred_dir.exists() else []
        if not cifs:
            cmd = [
                str(PROTENIX_PY), "pred",
                "-n", "protenix-v2",
                "-i", str(inp_json),
                "-o", str(out_dir),
                "--use_msa", "false",
                "-c", "3",
                "-p", "50",
                "-e", "1",
                "-s", "101",
                "-d", "bf16",
            ]
            env = {
                "LAYERNORM_TYPE": "torch",
                "PROTENIX_ROOT_DIR": str(PROTENIX_ROOT),
            }
            rc, out = run_cmd(cmd, env=env, timeout=600)
            (out_dir / f"protenix_{tag}.log").write_text(out[-6000:])
            cifs = list(pred_dir.glob(f"{tag}_sample_*.cif")) if pred_dir.exists() else []
            if not cifs:
                is_oom = "OutOfMemoryError" in out or "CUDA out of memory" in out
                return False, {"status": "oom" if is_oom else "failed", "rc": rc, "log_tail": out[-500:]}

        cif_path = sorted(cifs)[0]
        conf_jsons = list(pred_dir.glob(f"{tag}_summary_confidence_sample_*.json"))
        conf = json.loads(conf_jsons[0].read_text()) if conf_jsons else {}
        ext = extract_cofold_complex(
            cif_path, out_dir / f"protenix_{tag}_prot.pdb", out_dir / f"protenix_{tag}_lig.sdf", clean_smiles
        )
        return True, {
            "status": "ok",
            "tag": tag,
            "seq_len_used": len(use_seq),
            "cif_path": str(cif_path),
            "protein_pdb": ext.get("protein_pdb"),
            "ligand_sdf": ext.get("ligand_sdf"),
            "raw_ligand_centroid": ext.get("raw_ligand_centroid"),
            "ranking_score": conf.get("ranking_score"),
            "ptm": conf.get("ptm"),
            "iptm": conf.get("iptm"),
            "plddt": conf.get("plddt"),
            "has_clash": conf.get("has_clash"),
        }

    if len(seq) <= 550:
        ok, res = _run_once(seq, qid)
        if ok:
            res["domain_cropped_for_vram"] = False
            return res
        if res.get("status") == "oom" and fallback_seq and len(fallback_seq) < len(seq):
            ok2, res2 = _run_once(fallback_seq, f"{qid}_domain")
            res2["full_length_oom"] = True
            res2["domain_cropped_for_vram"] = True
            return res2
        return res
    else:
        if fallback_seq and len(fallback_seq) <= 550:
            ok2, res2 = _run_once(fallback_seq, f"{qid}_domain")
            res2["full_length_skipped_vram_guard"] = f"len={len(seq)}>550 on 12GB GPU; used PDB domain len={len(fallback_seq)}"
            res2["domain_cropped_for_vram"] = True
            return res2
        ok, res = _run_once(seq, qid)
        return res


# ---------------------------------------------------------------------------
# STAGE 3: US-ALIGN + RESIDUE MAPPING + SPATIAL CLUSTERING -> POCKET A/B/C/D
# ---------------------------------------------------------------------------

def run_usalign_and_transform(pred_prot: Path, ref_prot: Path, pred_lig_sdf: Path, out_dir: Path, label: str) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    mat_file = out_dir / f"usalign_{label}_mat.txt"
    rc, out = run_cmd([str(BIN / "USalign"), str(pred_prot), str(ref_prot), "-m", str(mat_file)], timeout=120)
    (out_dir / f"usalign_{label}.log").write_text(out)
    if rc != 0 or not mat_file.exists():
        return {"ok": False, "error": out[-300:]}

    tm_scores = re.findall(r"TM-score=\s*([\d.]+)", out)
    m_rmsd = re.search(r"RMSD=\s*([\d.]+)", out)
    # Parse 3x4 transformation matrix: t + U * x
    t_vec = np.zeros(3)
    u_mat = np.eye(3)
    for line in mat_file.read_text().splitlines():
        parts = line.split()
        if len(parts) == 5 and parts[0] in ("0", "1", "2"):
            row = int(parts[0])
            t_vec[row] = float(parts[1])
            u_mat[row, 0] = float(parts[2])
            u_mat[row, 1] = float(parts[3])
            u_mat[row, 2] = float(parts[4])

    # Transform ligand heavy atom coordinates into reference receptor frame
    pts = sdf_heavy_coords(pred_lig_sdf)
    if len(pts) == 0:
        return {"ok": False, "error": "Empty ligand coordinates"}
    mapped_pts = (u_mat @ pts.T).T + t_vec[None, :]
    centroid = mapped_pts.mean(axis=0)
    return {
        "ok": True,
        "tm_score_norm_pred": float(tm_scores[0]) if len(tm_scores) >= 1 else None,
        "tm_score_norm_ref": float(tm_scores[1]) if len(tm_scores) >= 2 else None,
        "rmsd_A": float(m_rmsd.group(1)) if m_rmsd else None,
        "mapped_centroid": [round(float(x), 3) for x in centroid],
        "mapped_coords": mapped_pts,
    }


def integrate_pockets(hypotheses: list[dict], rec_coords: np.ndarray, rec_meta: list[tuple[int, str]]) -> dict:
    """Cluster all pocket hypotheses in reference receptor frame into Pocket A/B/C/D."""
    valid = [h for h in hypotheses if h.get("centroid") is not None]
    if not valid:
        return {"integrated_pockets": [], "source_consensus_summary": {"n_hypotheses": 0}}

    centers = np.array([h["centroid"] for h in valid], dtype=float)
    if len(valid) == 1:
        labels = [1]
    else:
        Z = linkage(pdist(centers), method="average")
        labels = fcluster(Z, t=8.0, criterion="distance").tolist()

    clusters: dict[int, list[dict]] = {}
    for h, lab in zip(valid, labels):
        clusters.setdefault(lab, []).append(h)

    # Rank clusters by distinct source-family support, then experimental holo priority, then count
    all_families = sorted({h["source_family"] for h in valid})
    ranked = []
    for lab, items in clusters.items():
        fams = sorted({x["source_family"] for x in items})
        pts = np.array([x["centroid"] for x in items], dtype=float)
        mean_c = pts.mean(axis=0)
        spread = float(np.max(np.linalg.norm(pts - mean_c[None, :], axis=1))) if len(pts) > 1 else 0.0
        # Find lining residues within 8.0 A of cluster centroid
        d_rec = np.linalg.norm(rec_coords - mean_c[None, :], axis=1) if len(rec_coords) else np.array([])
        res_set = sorted({f"{rec_meta[i][1]}:{rec_meta[i][0]}" for i in np.where(d_rec <= 8.0)[0]}) if len(d_rec) else []
        has_holo = "rcsb_holo" in fams
        ranked.append({
            "n_source_families": len(fams),
            "source_families": fams,
            "sources_detail": [x["source_tag"] for x in items],
            "has_experimental_holo": has_holo,
            "centroid": [round(float(x), 3) for x in mean_c],
            "intra_cluster_max_spread_A": round(spread, 2),
            "lining_residues_8A": res_set[:30],
            "n_lining_residues": len(res_set),
        })

    ranked.sort(key=lambda x: (x["n_source_families"], x["has_experimental_holo"], len(x["sources_detail"])), reverse=True)
    pocket_names = ["Pocket_A", "Pocket_B", "Pocket_C", "Pocket_D"]
    integrated = []
    for idx, item in enumerate(ranked[:4]):
        item["pocket_id"] = pocket_names[idx]
        integrated.append(item)

    # Pairwise spread among top-1 hypotheses from each source family
    top1_by_fam = {}
    for h in valid:
        fam = h["source_family"]
        if fam not in top1_by_fam:
            top1_by_fam[fam] = np.array(h["centroid"], dtype=float)
    fam_dists = {}
    fnames = sorted(top1_by_fam.keys())
    for i in range(len(fnames)):
        for j in range(i + 1, len(fnames)):
            d = float(np.linalg.norm(top1_by_fam[fnames[i]] - top1_by_fam[fnames[j]]))
            fam_dists[f"{fnames[i]}_vs_{fnames[j]}_A"] = round(d, 2)

    top_consensus = integrated[0]["n_source_families"] / max(1, len(all_families)) if integrated else 0.0
    return {
        "n_source_families_succeeded": len(all_families),
        "source_families_succeeded": all_families,
        "top_pocket_consensus_ratio": round(top_consensus, 3),
        "pairwise_top1_centroid_distances": fam_dists,
        "integrated_pockets": integrated,
    }


# ---------------------------------------------------------------------------
# STAGE 4: LOCAL POCKET KNOWLEDGE RETRIEVAL (FOLDSEEK + PROBIS)
# ---------------------------------------------------------------------------

def crop_pdb_by_resnums(src_pdb: Path, resnums: set[int], dst_pdb: Path) -> int:
    st = gemmi.read_structure(str(src_pdb))
    out_st = gemmi.Structure()
    out_m = gemmi.Model("1")
    out_c = gemmi.Chain("A")
    for res in st[0][0]:
        if res.seqid.num in resnums and res.name in STANDARD_AA:
            out_c.add_residue(res.clone())
    out_m.add_chain(out_c)
    out_st.add_model(out_m)
    out_st.write_minimal_pdb(str(dst_pdb))
    return len(out_c)


def superpose_pdb_to_ref(mobile_pdb: Path, ref_pdb: Path, out_pdb: Path, work_dir: Path) -> Path | None:
    """Superpose mobile_pdb onto ref_pdb using US-align transformation matrix so both share Pocket A coordinates."""
    work_dir.mkdir(parents=True, exist_ok=True)
    mat_file = work_dir / f"usalign_super_{mobile_pdb.stem}_mat.txt"
    rc, out = run_cmd([str(BIN / "USalign"), str(mobile_pdb), str(ref_pdb), "-m", str(mat_file)], timeout=120)
    if rc != 0 or not mat_file.exists():
        return None
    t_vec = np.zeros(3)
    u_mat = np.eye(3)
    for line in mat_file.read_text().splitlines():
        parts = line.split()
        if len(parts) == 5 and parts[0] in ("0", "1", "2"):
            row = int(parts[0])
            t_vec[row] = float(parts[1])
            u_mat[row, 0] = float(parts[2])
            u_mat[row, 1] = float(parts[3])
            u_mat[row, 2] = float(parts[4])
    st = gemmi.read_structure(str(mobile_pdb))
    for model in st:
        for ch in model:
            for res in ch:
                for atom in res:
                    v = u_mat @ np.array([atom.pos.x, atom.pos.y, atom.pos.z]) + t_vec
                    atom.pos = gemmi.Position(float(v[0]), float(v[1]), float(v[2]))
    st.write_pdb(str(out_pdb))
    return out_pdb


def run_stage4_foldseek_probis(receptor_pdb: Path, pocket_a: dict | None, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    if not FOLDSEEK_REF_DIR.exists():
        return {"status": "skipped", "reason": "Foldseek local reference DB missing"}

    tsv_out = out_dir / "foldseek_local.tsv"
    tmp_dir = out_dir / "tmp_fs"
    if not tsv_out.exists():
        cmd = [
            str(BIN / "foldseek"), "easy-search",
            str(receptor_pdb), str(FOLDSEEK_REF_DIR), str(tsv_out), str(tmp_dir),
            "--threads", "4", "--gpu", "0", "--alignment-type", "2",
            "--max-seqs", "20", "-e", "10",
            "--format-output", "query,target,qlen,tlen,qcov,tcov,qtmscore,ttmscore,evalue",
        ]
        rc, out = run_cmd(cmd, timeout=180)
        (out_dir / "foldseek.log").write_text(out[-3000:])
        if rc != 0 or not tsv_out.exists():
            return {"status": "failed", "rc": rc, "log_tail": out[-300:]}

    hits = []
    for line in tsv_out.read_text().splitlines():
        parts = line.strip().split("\t")
        if len(parts) < 9:
            continue
        hits.append({
            "target": parts[1],
            "qcov": round(float(parts[4]), 3),
            "tcov": round(float(parts[5]), 3),
            "qtmscore": round(float(parts[6]), 3),
            "ttmscore": round(float(parts[7]), 3),
            "evalue": float(parts[8]),
        })
    hits.sort(key=lambda h: min(h["qtmscore"], h["ttmscore"]), reverse=True)
    top_hits = hits[:5]

    # Run ProBiS local pocket comparison against top-2 Foldseek hits
    probis_results = []
    if pocket_a and pocket_a.get("lining_residues_8A") and top_hits:
        q_resnums = {int(x.split(":")[1]) for x in pocket_a["lining_residues_8A"] if ":" in x}
        q_pocket_pdb = out_dir / "query_pocket_A.pdb"
        n_q = crop_pdb_by_resnums(receptor_pdb, q_resnums, q_pocket_pdb)
        if n_q >= 5:
            for h in top_hits[:2]:
                t_name = h["target"].removesuffix("_A")
                ref_pdb = FOLDSEEK_REF_DIR / f"{t_name}.pdb"
                if not ref_pdb.exists():
                    ref_pdb = FOLDSEEK_REF_DIR / f"{h['target']}.pdb"
                if not ref_pdb.exists():
                    continue
                nosql_out = out_dir / f"probis_{t_name}.nosql"
                cmd = [
                    str(BIN / "probis"), "-compare", "-local", "-longnames", "-ncpu", "2",
                    "-f1", str(q_pocket_pdb), "-c1", "A",
                    "-f2", str(ref_pdb), "-c2", "A",
                    "-nosql", str(nosql_out),
                ]
                rc, out = run_cmd(cmd, cwd=out_dir, env={"LD_LIBRARY_PATH": PROBIS_LD}, timeout=60)
                if nosql_out.exists() and nosql_out.read_text().strip():
                    best = nosql_out.read_text().splitlines()[0].split("\t")
                    cm = re.search(r"\(([^()]*)\)", best[2]) if len(best) > 2 else None
                    rp = re.findall(r"\(([^()]*)\)", best[3]) if len(best) > 3 else []
                    if cm:
                        cl = cm.group(1).split(",")
                        probis_results.append({
                            "reference_holo": t_name,
                            "status": "alignment",
                            "aligned_residue_pairs": len(rp),
                            "ca_rmsd_A": round(float(cl[3]), 3),
                            "cluster_score": round(float(cl[8]), 3),
                        })
                        continue
                probis_results.append({"reference_holo": t_name, "status": "no_local_alignment"})

    return {
        "status": "ok",
        "n_foldseek_hits": len(hits),
        "top_foldseek_hits": top_hits,
        "probis_local_comparisons": probis_results,
    }


# ---------------------------------------------------------------------------
# STAGE 5: GNINA MULTI-POCKET ENSEMBLE DOCKING
# ---------------------------------------------------------------------------

def run_gnina_ensemble(
    receptors: list[tuple[str, Path]],
    pockets: list[dict],
    ligand_states: list[dict],
    out_dir: Path,
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    runs = []
    # Ensemble: up to 2 pockets x up to 2 receptor conformations x up to 2 ligand states
    for p in pockets[:2]:
        pid = p["pocket_id"]
        cx, cy, cz = p["centroid"]
        for r_idx, (r_label, r_pdb) in enumerate(receptors[:2]):
            # Only dock Pocket_B on primary receptor to keep runtime sharp & focused
            if pid != "Pocket_A" and r_idx > 0:
                continue
            for st in ligand_states[:2]:
                s_label = st["state_label"]
                tag = f"{pid}__{r_label}__{s_label}"
                out_sdf = out_dir / f"{tag}.sdf"
                if not out_sdf.exists():
                    cmd = [
                        str(BIN / "gnina"),
                        "-r", str(r_pdb),
                        "-l", st["sdf_path"],
                        "--center_x", str(cx), "--center_y", str(cy), "--center_z", str(cz),
                        "--size_x", "22", "--size_y", "22", "--size_z", "22",
                        "--exhaustiveness", "8",
                        "--num_modes", "3",
                        "--seed", "42",
                        "-o", str(out_sdf),
                    ]
                    rc, out = run_cmd(cmd, timeout=240)
                    (out_dir / f"{tag}.log").write_text(out[-2500:])
                    if rc != 0 or not out_sdf.exists():
                        runs.append({"tag": tag, "pocket_id": pid, "receptor": r_label, "ligand_state": s_label, "status": "failed", "rc": rc})
                        continue

                suppl = Chem.SDMolSupplier(str(out_sdf), removeHs=False, sanitize=False)
                modes = []
                for m_idx, mol in enumerate(suppl):
                    if mol is None:
                        continue
                    props = mol.GetPropsAsDict()
                    modes.append({
                        "mode": m_idx + 1,
                        "vina_affinity_kcal": round(float(props.get("minimizedAffinity", math.nan)), 3),
                        "cnn_score": round(float(props.get("CNNscore", math.nan)), 4),
                        "cnn_affinity_pK": round(float(props.get("CNNaffinity", math.nan)), 3),
                    })
                top = modes[0] if modes else {}
                runs.append({
                    "tag": tag,
                    "pocket_id": pid,
                    "receptor": r_label,
                    "ligand_state": s_label,
                    "status": "ok" if modes else "empty",
                    "sdf_path": str(out_sdf),
                    "top_vina_kcal": top.get("vina_affinity_kcal"),
                    "top_cnn_score": top.get("cnn_score"),
                    "top_cnn_affinity_pK": top.get("cnn_affinity_pK"),
                    "all_modes": modes,
                })

    ok_runs = [r for r in runs if r.get("status") == "ok" and r.get("top_cnn_affinity_pK") is not None]
    cnn_affs = [r["top_cnn_affinity_pK"] for r in ok_runs]
    cnn_scores = [r["top_cnn_score"] for r in ok_runs]
    vinas = [r["top_vina_kcal"] for r in ok_runs]
    best_run = max(ok_runs, key=lambda r: (r["top_cnn_score"], r["top_cnn_affinity_pK"])) if ok_runs else None

    return {
        "n_ensemble_runs": len(runs),
        "n_succeeded": len(ok_runs),
        "best_pose_tag": best_run["tag"] if best_run else None,
        "best_cnn_score": best_run["top_cnn_score"] if best_run else None,
        "best_cnn_affinity_pK": best_run["top_cnn_affinity_pK"] if best_run else None,
        "best_vina_kcal": best_run["top_vina_kcal"] if best_run else None,
        "ensemble_cnn_affinity_range": [min(cnn_affs), max(cnn_affs)] if cnn_affs else None,
        "ensemble_cnn_affinity_std": round(float(np.std(cnn_affs)), 3) if len(cnn_affs) > 1 else 0.0,
        "ensemble_vina_range": [min(vinas), max(vinas)] if vinas else None,
        "runs": runs,
    }


# ---------------------------------------------------------------------------
# STAGE 6: POSEBUSTERS POSE VALIDATION
# ---------------------------------------------------------------------------

def run_posebusters_batch(candidates: list[dict], out_dir: Path) -> list[dict]:
    """Validate candidate (pose_sdf, receptor_pdb) pairs with PoseBusters."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if not candidates:
        return []
    from posebusters import PoseBusters
    buster = PoseBusters(config="dock")
    results = []
    for c in candidates:
        sdf_path = Path(c["sdf_path"])
        rec_path = Path(c["receptor_pdb"])
        if not sdf_path.exists() or not rec_path.exists():
            results.append({"candidate": c["label"], "source": c["source"], "status": "missing_file"})
            continue
        # Extract rank-1 pose only into single-mol SDF so PoseBusters evaluates top pose cleanly
        suppl = Chem.SDMolSupplier(str(sdf_path), removeHs=False, sanitize=False)
        mol0 = suppl[0] if suppl and len(suppl) > 0 else None
        if mol0 is None:
            results.append({"candidate": c["label"], "source": c["source"], "status": "invalid_sdf"})
            continue
        single_sdf = out_dir / f"{c['label']}_top1.sdf"
        w = Chem.SDWriter(str(single_sdf))
        w.write(mol0)
        w.close()
        try:
            df = buster.bust([str(single_sdf)], None, str(rec_path))
            row = df.iloc[0].to_dict()
            bool_checks = {str(k): bool(v) for k, v in row.items() if isinstance(v, (bool, np.bool_))}
            failed = [k for k, v in bool_checks.items() if not v]
            results.append({
                "candidate": c["label"],
                "source": c["source"],
                "status": "ok",
                "posebusters_pass": len(failed) == 0 and len(bool_checks) > 0,
                "n_passed": sum(bool_checks.values()),
                "n_checks": len(bool_checks),
                "failed_checks": failed,
            })
        except Exception as e:
            results.append({"candidate": c["label"], "source": c["source"], "status": "error", "error": str(e)[:200]})
    return results


# ---------------------------------------------------------------------------
# ORCHESTRATOR
# ---------------------------------------------------------------------------

def process_pair(qid: str) -> dict:
    t0 = time.time()
    pdir = RUNS / qid
    s1 = json.loads((pdir / "stage1/stage1_manifest.json").read_text())
    rec_pdb = Path(s1["primary_receptor_pdb"])
    alt_pdb = Path(s1["alt_receptor_pdb"]) if s1.get("alt_receptor_pdb") else None
    seq = s1["sequence"]
    clean_smi = s1["ligand"]["clean_smiles"]
    domain_seq = pdb_sequence(rec_pdb)
    rec_coords, rec_meta = load_receptor_atoms(rec_pdb)

    print(f"\n================ {qid} (seq={len(seq)}aa, pdb_domain={len(domain_seq)}aa) ================", flush=True)

    # Stage 2A: RCSB holo pockets (already extracted in Stage 1)
    holo_pockets = s1["receptors"][0]["holo_pockets"] if s1["receptors"] else []

    # Stage 2B: P2Rank & Fpocket (CPU)
    print(f"  [Stage 2] P2Rank & Fpocket...", flush=True)
    p2r = run_p2rank(rec_pdb, pdir / "stage2/p2rank")
    fpo = run_fpocket(rec_pdb, pdir / "stage2/fpocket")
    print(f"    P2Rank: {p2r['status']} ({len(p2r.get('pockets', []))} pockets) | Fpocket: {fpo['status']} ({len(fpo.get('pockets', []))} pockets)", flush=True)

    # Stage 2C: DiffDock-L (GPU 1)
    print(f"  [Stage 2] DiffDock-L (blind docking)...", flush=True)
    dd = run_diffdock(rec_pdb, clean_smi, qid, pdir / "stage2/diffdock")
    print(f"    DiffDock-L: {dd['status']} (poses={len(dd.get('top_poses', []))})", flush=True)

    # Stage 2D: Boltz-2 (GPU 2)
    print(f"  [Stage 2] Boltz-2 (co-folding + affinity)...", flush=True)
    bz = run_boltz2(seq, clean_smi, qid, pdir / "stage2/boltz2", fallback_seq=domain_seq)
    print(f"    Boltz-2: {bz.get('status')} | iptm={bz.get('iptm')} | aff_log10uM={bz.get('affinity_pred_value_log10uM')} | prob={bz.get('affinity_probability_binary')}", flush=True)

    # Stage 2E: Protenix v2 (GPU 3)
    print(f"  [Stage 2] Protenix v2 (co-folding)...", flush=True)
    px = run_protenix(seq, clean_smi, qid, pdir / "stage2/protenix", fallback_seq=domain_seq)
    print(f"    Protenix v2: {px.get('status')} | ranking={px.get('ranking_score')} | iptm={px.get('iptm')}", flush=True)

    # Stage 3: US-align + Residue mapping + Spatial clustering -> Pocket A/B/C/D
    print(f"  [Stage 3] US-align & Pocket Integration...", flush=True)
    hypotheses = []
    for k, hp in enumerate(holo_pockets[:2]):
        hypotheses.append({"source_family": "rcsb_holo", "source_tag": f"rcsb_holo:{hp['pdb_id']}_{hp['ligand_ccd']}", "centroid": hp["centroid"]})
    for k, pp in enumerate(p2r.get("pockets", [])[:2]):
        hypotheses.append({"source_family": "p2rank", "source_tag": f"p2rank_rank{pp['rank']}(p={pp['probability']})", "centroid": pp["centroid"]})
    for k, fp in enumerate(fpo.get("pockets", [])[:2]):
        hypotheses.append({"source_family": "fpocket", "source_tag": f"fpocket_rank{fp['rank']}(drug={fp['druggability']})", "centroid": fp["centroid"]})
    for k, dp in enumerate(dd.get("top_poses", [])[:1]):
        hypotheses.append({"source_family": "diffdock_l", "source_tag": f"diffdock_rank{dp['rank']}(conf={dp['confidence']})", "centroid": dp["centroid"]})

    usalign_records = {}
    if bz.get("status") == "ok" and bz.get("protein_pdb") and bz.get("ligand_sdf"):
        ua_bz = run_usalign_and_transform(Path(bz["protein_pdb"]), rec_pdb, Path(bz["ligand_sdf"]), pdir / "stage3", "boltz2")
        if ua_bz.get("ok"):
            hypotheses.append({"source_family": "boltz2", "source_tag": f"boltz2(iptm={bz.get('iptm')})", "centroid": ua_bz["mapped_centroid"]})
            usalign_records["boltz2_vs_ref"] = {k: v for k, v in ua_bz.items() if k != "mapped_coords"}
    if px.get("status") == "ok" and px.get("protein_pdb") and px.get("ligand_sdf"):
        ua_px = run_usalign_and_transform(Path(px["protein_pdb"]), rec_pdb, Path(px["ligand_sdf"]), pdir / "stage3", "protenix")
        if ua_px.get("ok"):
            hypotheses.append({"source_family": "protenix", "source_tag": f"protenix(iptm={px.get('iptm')})", "centroid": ua_px["mapped_centroid"]})
            usalign_records["protenix_vs_ref"] = {k: v for k, v in ua_px.items() if k != "mapped_coords"}

    stage3 = integrate_pockets(hypotheses, rec_coords, rec_meta)
    stage3["usalign_superpositions"] = usalign_records
    print(f"    Integrated pockets: {len(stage3['integrated_pockets'])} | Top consensus: {stage3.get('top_pocket_consensus_ratio')}", flush=True)

    # Stage 4: Foldseek + ProBiS local pocket retrieval
    print(f"  [Stage 4] Foldseek & ProBiS local pocket retrieval...", flush=True)
    pocket_a = stage3["integrated_pockets"][0] if stage3["integrated_pockets"] else None
    stage4 = run_stage4_foldseek_probis(rec_pdb, pocket_a, pdir / "stage4")
    print(f"    Foldseek hits: {stage4.get('n_foldseek_hits')} | ProBiS checks: {len(stage4.get('probis_local_comparisons', []))}", flush=True)

    # Stage 5: GNINA multi-pocket ensemble docking (GPU 4)
    print(f"  [Stage 5] GNINA multi-pocket ensemble docking...", flush=True)
    rec_confs = [(f"exp_{s1['receptors'][0]['pdb_id']}", rec_pdb)]
    if alt_pdb and alt_pdb.exists():
        aligned_alt = pdir / "stage3" / f"{alt_pdb.stem}_aligned_to_ref.pdb"
        if not aligned_alt.exists():
            superpose_pdb_to_ref(alt_pdb, rec_pdb, aligned_alt, pdir / "stage3")
        if aligned_alt.exists():
            rec_confs.append((f"alt_{s1['receptors'][1]['pdb_id']}", aligned_alt))
    stage5 = run_gnina_ensemble(rec_confs, stage3["integrated_pockets"], s1["ligand"]["states"], pdir / "stage5/gnina")
    print(f"    GNINA runs: {stage5['n_succeeded']}/{stage5['n_ensemble_runs']} | best CNNscore={stage5['best_cnn_score']} CNNaff={stage5['best_cnn_affinity_pK']} Vina={stage5['best_vina_kcal']}", flush=True)

    # Stage 6: PoseBusters pose validation on ALL candidate poses
    print(f"  [Stage 6] PoseBusters validation...", flush=True)
    pb_candidates = []
    if dd.get("status") == "ok" and dd.get("top_poses"):
        pb_candidates.append({"label": "diffdock_rank1", "source": "diffdock_l", "sdf_path": dd["top_poses"][0]["sdf_path"], "receptor_pdb": str(rec_pdb)})
    if bz.get("status") == "ok" and bz.get("ligand_sdf") and bz.get("protein_pdb"):
        pb_candidates.append({"label": "boltz2_cofold", "source": "boltz2", "sdf_path": bz["ligand_sdf"], "receptor_pdb": bz["protein_pdb"]})
    if px.get("status") == "ok" and px.get("ligand_sdf") and px.get("protein_pdb"):
        pb_candidates.append({"label": "protenix_cofold", "source": "protenix", "sdf_path": px["ligand_sdf"], "receptor_pdb": px["protein_pdb"]})
    for r in stage5["runs"]:
        if r.get("status") == "ok" and r.get("sdf_path"):
            rec_for_run = dict(rec_confs).get(r["receptor"], rec_pdb)
            pb_candidates.append({"label": f"gnina_{r['tag']}", "source": "gnina", "sdf_path": r["sdf_path"], "receptor_pdb": str(rec_for_run)})

    stage6_list = run_posebusters_batch(pb_candidates, pdir / "stage6/posebusters")
    n_pb_pass = sum(1 for x in stage6_list if x.get("posebusters_pass") is True)
    stage6 = {
        "n_validated_poses": len(stage6_list),
        "n_passed": n_pb_pass,
        "pass_rate": round(n_pb_pass / max(1, len(stage6_list)), 3),
        "per_pose_validation": stage6_list,
    }
    print(f"    PoseBusters: {n_pb_pass}/{len(stage6_list)} PASS", flush=True)

    result = {
        "query_id": qid,
        "elapsed_sec": round(time.time() - t0, 1),
        "stage1_summary": {
            "sequence_length": len(seq),
            "uniprot": s1["uniprot"],
            "primary_pdb": s1["receptors"][0]["pdb_id"] if s1["receptors"] else None,
            "alt_pdb": s1["receptors"][1]["pdb_id"] if len(s1["receptors"]) > 1 else None,
            "ligand_has_r_flag": s1["ligand"]["has_cxsmiles_r_flag"],
            "ligand_unassigned_chiral": s1["ligand"]["n_unassigned_chiral"],
            "n_ligand_states_enumerated": len(s1["ligand"]["states"]),
        },
        "stage2_hypotheses": {
            "rcsb_holo_pockets": holo_pockets,
            "p2rank": p2r,
            "fpocket": fpo,
            "diffdock_l": dd,
            "boltz2": bz,
            "protenix_v2": px,
        },
        "stage3_integration": stage3,
        "stage4_local_pocket_retrieval": stage4,
        "stage5_gnina_ensemble": stage5,
        "stage6_posebusters_validation": stage6,
    }
    (pdir / "full_6stage_result.json").write_text(json.dumps(result, indent=2))
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--pairs", nargs="*", default=None, help="Specific query_ids to run (default: all from stage1_summary.json)")
    parser.add_argument("--out-jsonl", default=str(RUNS / "mode1_full_6stage_10.jsonl"), help="Output JSONL path")
    args = parser.parse_args()

    summary_path = RUNS / "stage1_summary.json"
    default_qids = [x["query_id"] for x in json.loads(summary_path.read_text())] if summary_path.exists() else []
    target_qids = args.pairs if args.pairs else default_qids
    order_qids = target_qids if args.pairs else default_qids

    out_jsonl = Path(args.out_jsonl)
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    existing = {}
    if out_jsonl.exists():
        for line in out_jsonl.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                existing[r["query_id"]] = r

    for qid in target_qids:
        res = process_pair(qid)
        existing[qid] = res
        # Rewrite JSONL in canonical order after every pair
        seen = set()
        ordered = []
        for q in list(existing.keys()) + list(order_qids):
            if q in existing and q not in seen:
                seen.add(q)
                ordered.append(q)
        with out_jsonl.open("w") as f:
            for q in ordered:
                f.write(json.dumps(existing[q]) + "\n")
    print(f"\nDONE! Saved {len(existing)} full 6-stage results to {out_jsonl}", flush=True)


if __name__ == "__main__":
    main()
