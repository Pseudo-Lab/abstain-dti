"""Stage 1: Input & Receptor Preparation (RCSB PDB + RDKit + UniProt)
Zero truth leakage: reads ONLY (query_id, smiles, sequence) and Stage 1 public DB metadata.
Downloads experimental PDB structures, extracts matching receptor chains and holo pockets,
and generates 3D ligand conformers (plus stereoisomer states for |r| / unassigned chiral centers).
"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path
import numpy as np
import gemmi
from rdkit import Chem
from rdkit.Chem import AllChem
from rdkit.Chem.EnumerateStereoisomers import EnumerateStereoisomers, StereoEnumerationOptions

HERE = Path(__file__).resolve().parent
RAW_DEMO_FILE = HERE.parents[1] / "data" / "bindingdb_kdki_10.jsonl"
MODE1_META_FILE = HERE.parent / "benchmark" / "mode12" / "mode1_evidence_10.jsonl"
OUT_ROOT = HERE / "runs"

# Common crystallographic additives / solvents / ions to exclude as "drug-like holo ligands"
SOLVENT_AND_ADDITIVES = {
    "HOH", "WAT", "DOD", "SO4", "PO4", "GOL", "EDO", "DMS", "DMSO", "ACT", "ACE",
    "CL", "NA", "K", "MG", "ZN", "CA", "FE", "MN", "CU", "NI", "CO", "BR", "IOD",
    "PEG", "PGE", "PE4", "1PE", "P6G", "MPD", "TRS", "MES", "HEP", "EPE", "CIT",
    "FMT", "NO3", "SCN", "BME", "DTT", "IMD", "NAG", "BMA", "MAN", "FUC", "GAL",
    "SIA", "NHE", "UNX", "UNL", "ACY", "TAR", "MLA", "FLC", "IPA", "EOH", "MOH",
}

STANDARD_AA = {
    "ALA", "ARG", "ASN", "ASP", "CYS", "GLN", "GLU", "GLY", "HIS", "ILE",
    "LEU", "LYS", "MET", "PHE", "PRO", "SER", "THR", "TRP", "TYR", "VAL",
    "MSE", "SEP", "TPO", "PTR", "CSO", "KCX",
}

AA3_TO_1 = {
    "ALA": "A", "ARG": "R", "ASN": "N", "ASP": "D", "CYS": "C",
    "GLN": "Q", "GLU": "E", "GLY": "G", "HIS": "H", "ILE": "I",
    "LEU": "L", "LYS": "K", "MET": "M", "PHE": "F", "PRO": "P",
    "SER": "S", "THR": "T", "TRP": "W", "TYR": "Y", "VAL": "V",
    "MSE": "M", "SEP": "S", "TPO": "T", "PTR": "Y",
}


def load_demo_pairs() -> list[dict]:
    pairs = []
    with RAW_DEMO_FILE.open() as f:
        for line in f:
            s = line.strip()
            if s.startswith('{"query_id":') and '"smiles":' in s and '"sequence":' in s:
                obj = json.loads(s)
                pairs.append({
                    "query_id": obj["query_id"],
                    "smiles": obj["smiles"],
                    "sequence": obj["sequence"],
                })
            if len(pairs) == 10:
                break
    assert len(pairs) == 10, f"Expected 10 pairs, got {len(pairs)}"
    return pairs


def load_mode1_meta() -> dict[str, dict]:
    meta = {}
    with MODE1_META_FILE.open() as f:
        for line in f:
            r = json.loads(line)
            meta[r["query_id"]] = r
    return meta


def download_cif(pdb_id: str, dest: Path) -> bool:
    if dest.exists() and dest.stat().st_size > 1000:
        return True
    url = f"https://files.rcsb.org/download/{pdb_id.upper()}.cif"
    req = urllib.request.Request(url, headers={"User-Agent": "struct-stack-6stage/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            dest.write_bytes(resp.read())
        return True
    except Exception as e:
        print(f"  [WARN] Failed to download {url}: {e}")
        return False


def chain_seq_similarity(chain: gemmi.Chain, query_seq: str) -> tuple[float, int]:
    seq = "".join(AA3_TO_1.get(r.name, "X") for r in chain if r.name in STANDARD_AA)
    if len(seq) < 20:
        return 0.0, 0
    # Quick k-mer overlap (k=6) to select the matching protein chain
    k = 6
    q_kmers = {query_seq[i:i+k] for i in range(max(1, len(query_seq) - k + 1))}
    c_kmers = {seq[i:i+k] for i in range(max(1, len(seq) - k + 1))}
    if not c_kmers:
        return 0.0, len(seq)
    return len(q_kmers & c_kmers) / len(c_kmers), len(seq)


def extract_receptor_and_holo_pockets(cif_path: Path, query_seq: str, out_receptor_pdb: Path) -> dict:
    st = gemmi.read_structure(str(cif_path))
    st.setup_entities()
    model = st[0]

    # Pick protein chain with best k-mer match to query_seq
    best_chain = None
    best_score = (-1.0, -1)
    for ch in model:
        sim, length = chain_seq_similarity(ch, query_seq)
        if (sim, length) > best_score:
            best_score = (sim, length)
            best_chain = ch

    if best_chain is None or best_score[1] < 20:
        return {"ok": False, "error": "No matching protein chain found"}

    # Build clean single-chain protein PDB (standard amino acids only, chain A)
    clean_st = gemmi.Structure()
    clean_st.cell = st.cell
    clean_model = gemmi.Model("1")
    clean_chain = gemmi.Chain("A")
    prot_atoms = []
    for res in best_chain:
        if res.name in STANDARD_AA:
            r_copy = res.clone()
            # Keep only first altloc if alternate conformers exist
            seen = set()
            keep_atoms = []
            for a in r_copy:
                if a.name not in seen and a.element != gemmi.Element("H"):
                    a.altloc = "\0"
                    keep_atoms.append(a)
                    seen.add(a.name)
                    prot_atoms.append((res.seqid.num, res.name, np.array([a.pos.x, a.pos.y, a.pos.z])))
            if keep_atoms:
                new_res = gemmi.Residue()
                is_mse = res.name == "MSE"
                new_res.name = "MET" if is_mse else res.name
                new_res.seqid = res.seqid
                for a in keep_atoms:
                    if is_mse and (a.name.strip() == "SE" or a.element == gemmi.Element("Se")):
                        a.name = "SD"
                        a.element = gemmi.Element("S")
                    new_res.add_atom(a)
                clean_chain.add_residue(new_res)
    clean_model.add_chain(clean_chain)
    clean_st.add_model(clean_model)
    clean_st.write_pdb(str(out_receptor_pdb))

    # Extract experimental holo ligands (heavy atoms >= 8, not in solvent/additives) within 5.0 A of best_chain
    prot_coords = np.array([x[2] for x in prot_atoms]) if prot_atoms else np.zeros((0, 3))
    holo_pockets = []
    for ch in model:
        for res in ch:
            if res.name in STANDARD_AA or res.name in SOLVENT_AND_ADDITIVES:
                continue
            heavy = [a for a in res if a.element != gemmi.Element("H")]
            if len(heavy) < 8:
                continue
            lig_coords = np.array([[a.pos.x, a.pos.y, a.pos.z] for a in heavy])
            if len(prot_coords) == 0:
                continue
            # Min distance to protein chain
            dists = np.linalg.norm(prot_coords[:, None, :] - lig_coords[None, :, :], axis=-1)
            min_per_prot_atom = dists.min(axis=1)
            contact_mask = min_per_prot_atom <= 5.0
            if not np.any(contact_mask):
                continue
            contact_res = sorted({f"{prot_atoms[i][1]}:{prot_atoms[i][0]}" for i in np.where(contact_mask)[0]})
            if len(contact_res) < 4:
                continue
            centroid = lig_coords.mean(axis=0).tolist()
            holo_pockets.append({
                "source": "rcsb_holo",
                "pdb_id": cif_path.stem.upper(),
                "ligand_ccd": res.name,
                "ligand_chain": ch.name,
                "ligand_heavy_atoms": len(heavy),
                "centroid": [round(c, 3) for c in centroid],
                "pocket_residues_5A": contact_res,
                "n_residues": len(contact_res),
            })

    return {
        "ok": True,
        "pdb_id": cif_path.stem.upper(),
        "selected_chain": best_chain.name,
        "kmer_similarity": round(best_score[0], 3),
        "n_residues_extracted": len(clean_chain),
        "receptor_pdb": str(out_receptor_pdb),
        "holo_pockets": holo_pockets,
    }


def prepare_ligand_states(raw_smiles: str, out_dir: Path) -> dict:
    # Strip CXSMILES extension (e.g. " |r|") before RDKit parsing
    has_rel_stereo = "|r|" in raw_smiles
    clean_smi = raw_smiles.split()[0].strip()
    mol = Chem.MolFromSmiles(clean_smi)
    assert mol is not None, f"Invalid SMILES: {raw_smiles}"
    chiral_all = Chem.FindMolChiralCenters(mol, includeUnassigned=True)
    assigned = [c for c in chiral_all if c[1] != "?"]
    unassigned = [c for c in chiral_all if c[1] == "?"]

    states = []

    def embed_and_write(m: Chem.Mol, label: str, fname: str) -> dict | None:
        m_h = Chem.AddHs(m)
        params = AllChem.ETKDGv3()
        params.randomSeed = 42
        rc = AllChem.EmbedMolecule(m_h, params)
        if rc != 0:
            params.useRandomCoords = True
            rc = AllChem.EmbedMolecule(m_h, params)
        if rc != 0:
            return None
        try:
            AllChem.MMFFOptimizeMolecule(m_h, maxIters=500)
        except Exception:
            pass
        sdf_path = out_dir / fname
        w = Chem.SDWriter(str(sdf_path))
        m_h.SetProp("_Name", label)
        w.write(m_h)
        w.close()
        return {
            "state_label": label,
            "smiles": Chem.MolToSmiles(Chem.RemoveHs(m_h), isomericSmiles=True),
            "sdf_path": str(sdf_path),
            "n_heavy_atoms": m.GetNumHeavyAtoms(),
        }

    # Always generate primary input state
    s0 = embed_and_write(mol, "input_stereo", "ligand_state_0.sdf")
    if s0:
        states.append(s0)

    # If |r| relative stereo flag -> also generate mirror-image enantiomer (invert all assigned chiral centers)
    if has_rel_stereo and assigned:
        mol_inv = Chem.Mol(mol)
        for idx, _ in assigned:
            atom = mol_inv.GetAtomWithIdx(idx)
            tag = atom.GetChiralTag()
            if tag == Chem.ChiralType.CHI_TETRAHEDRAL_CW:
                atom.SetChiralTag(Chem.ChiralType.CHI_TETRAHEDRAL_CCW)
            elif tag == Chem.ChiralType.CHI_TETRAHEDRAL_CCW:
                atom.SetChiralTag(Chem.ChiralType.CHI_TETRAHEDRAL_CW)
        Chem.AssignStereochemistry(mol_inv, force=True, cleanIt=True)
        s1 = embed_and_write(mol_inv, "enantiomer_mirror_r_flag", "ligand_state_1.sdf")
        if s1 and s1["smiles"] != (s0["smiles"] if s0 else ""):
            states.append(s1)
    elif unassigned:
        opts = StereoEnumerationOptions(onlyUnassigned=True, maxIsomers=2, unique=True)
        isomers = list(EnumerateStereoisomers(mol, options=opts))
        for k, iso in enumerate(isomers[:2]):
            smi_iso = Chem.MolToSmiles(iso, isomericSmiles=True)
            if any(st["smiles"] == smi_iso for st in states):
                continue
            sk = embed_and_write(iso, f"unassigned_isomer_{k}", f"ligand_state_{len(states)}.sdf")
            if sk:
                states.append(sk)

    return {
        "raw_smiles": raw_smiles,
        "clean_smiles": clean_smi,
        "has_cxsmiles_r_flag": has_rel_stereo,
        "n_assigned_chiral": len(assigned),
        "n_unassigned_chiral": len(unassigned),
        "states": states,
    }


def main():
    OUT_ROOT.mkdir(parents=True, exist_ok=True)
    pairs = load_demo_pairs()
    meta = load_mode1_meta()

    summary = []
    for p in pairs:
        qid = p["query_id"]
        qdir = OUT_ROOT / qid / "stage1"
        qdir.mkdir(parents=True, exist_ok=True)
        print(f"=== Stage 1 Prep: {qid} (len={len(p['sequence'])}) ===")

        # 1. Ligand 3D prep
        lig_info = prepare_ligand_states(p["smiles"], qdir)
        print(f"  Ligand states: {[s['state_label'] for s in lig_info['states']]}")

        # 2. Download up to 2 experimental PDBs (prefer one with holo ligand + one alternate)
        hits = meta[qid]["rcsb_pdb_sequence_search"]
        # Sort candidate PDBs: prefer holo (n_nonpolymer_entities >= 1) and high resolution
        seen_pdbs = []
        for h in hits:
            pdb_id = h["pdb_entity"].split("_")[0].upper()
            if pdb_id not in seen_pdbs:
                seen_pdbs.append(pdb_id)

        receptors = []
        for pdb_id in seen_pdbs[:3]:
            cif_path = qdir / f"{pdb_id}.cif"
            if not download_cif(pdb_id, cif_path):
                continue
            rec_pdb = qdir / f"receptor_{pdb_id}.pdb"
            info = extract_receptor_and_holo_pockets(cif_path, p["sequence"], rec_pdb)
            if info.get("ok"):
                receptors.append(info)
                print(
                    f"  PDB {pdb_id}: chain {info['selected_chain']} ({info['n_residues_extracted']} res, "
                    f"kmer={info['kmer_similarity']}), holo_pockets={len(info['holo_pockets'])}"
                )
            if len(receptors) >= 2 and any(r["holo_pockets"] for r in receptors):
                break

        # Primary receptor: prefer one with holo pockets, else first
        receptors.sort(key=lambda r: (len(r["holo_pockets"]) > 0, r["kmer_similarity"], r["n_residues_extracted"]), reverse=True)

        rec_out = {
            "query_id": qid,
            "sequence": p["sequence"],
            "sequence_length": len(p["sequence"]),
            "uniprot": meta[qid]["uniprot_annotation"],
            "ligand": lig_info,
            "receptors": receptors,
            "primary_receptor_pdb": receptors[0]["receptor_pdb"] if receptors else None,
            "alt_receptor_pdb": receptors[1]["receptor_pdb"] if len(receptors) > 1 else None,
        }
        (qdir / "stage1_manifest.json").write_text(json.dumps(rec_out, indent=2))
        summary.append({
            "query_id": qid,
            "n_receptors": len(receptors),
            "primary_pdb": receptors[0]["pdb_id"] if receptors else None,
            "n_holo_pockets": sum(len(r["holo_pockets"]) for r in receptors),
            "n_ligand_states": len(lig_info["states"]),
        })

    (OUT_ROOT / "stage1_summary.json").write_text(json.dumps(summary, indent=2))
    print("\n=== Stage 1 Complete ===")
    for row in summary:
        print(row)


if __name__ == "__main__":
    main()
