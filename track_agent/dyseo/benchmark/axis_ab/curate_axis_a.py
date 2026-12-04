"""Curate Axis A: 10 True Non-Binder (Hard Negative) pairs for full 6-stage & 3x2 benchmark.

Composition (all truth = False):
  1. Confirmed Experimental Non-Binders (5 pairs, from local BindingDB/Davis dta_long.csv):
     Every pair has experimentally verified right-censored non-binding (Kd/Ki > 10,000 - 24,000 nM,
     zero potent measurements on that target).
  2. Cross-Target Biochemical Mismatches (5 pairs):
     Ligands and receptors from incompatible binding-site chemistries (hydrophilic glycoside vs
     kinase/protease, lipophilic nuclear receptor ligand vs shallow lectin, etc.).

Builds Stage 1 manifests in struct-stack/runs/<qid>/stage1 (reusing verified experimental PDB
receptors) and collects live Mode 2 (PubChem, ChEMBL, Europe PMC) evidence with zero leakage.
"""
from __future__ import annotations

import csv
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path
from rdkit import Chem
from rdkit.Chem import Descriptors, inchi

import os
OUT_DIR = Path(__file__).resolve().parent
STRUCT_STACK_DIR = OUT_DIR.parents[1] / "struct_stack"
sys.path.insert(0, str(STRUCT_STACK_DIR))
from stage1_prep import prepare_ligand_states

STACK_RUNS = STRUCT_STACK_DIR / "runs"
MODE1_DEMO = OUT_DIR.parent / "mode12" / "mode1_evidence_10.jsonl"
DTA_LONG = Path(os.environ.get("DTA_LONG_CSV", "dta_long.csv"))
DEMO_JSONL = OUT_DIR.parents[2] / "data" / "bindingdb_kdki_10.jsonl"

HEADERS = {"User-Agent": "abstain-dti-axis-a/1.0 (https://github.com/Pseudo-Lab/abstain-dti)"}


def http_json(url: str, timeout: int = 12, retries: int = 2) -> dict | list | None:
    last_err = None
    for attempt in range(retries):
        req = urllib.request.Request(url, headers=HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            last_err = f"{type(e).__name__}: {e}"
            time.sleep(1.0)
    return {"_error": last_err}


def load_demo_pairs() -> dict[str, dict]:
    return {json.loads(l)["query_id"]: json.loads(l) for l in DEMO_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()}


def rdkit_prep(smiles: str) -> dict:
    has_r = "|r|" in smiles
    clean = smiles.split()[0].strip()
    mol = Chem.MolFromSmiles(clean)
    assert mol is not None, f"Invalid SMILES: {smiles}"
    ik3d = inchi.MolToInchiKey(mol)
    mol_flat = Chem.Mol(mol)
    Chem.RemoveStereochemistry(mol_flat)
    ik2d = inchi.MolToInchiKey(mol_flat)
    chiral = Chem.FindMolChiralCenters(mol, includeUnassigned=True)
    return {
        "canonical_smiles": Chem.MolToSmiles(mol, isomericSmiles=True),
        "inchikey_3d": ik3d,
        "inchikey_2d_flat": ik2d,
        "inchikey_connectivity_block": ik3d.split("-")[0],
        "formula": Chem.rdMolDescriptors.CalcMolFormula(mol),
        "mw": round(Descriptors.MolWt(mol), 2),
        "clogp": round(Descriptors.MolLogP(mol), 2),
        "tpsa": round(Descriptors.TPSA(mol), 2),
        "hbd": Descriptors.NumHDonors(mol),
        "hba": Descriptors.NumHAcceptors(mol),
        "rotatable_bonds": Descriptors.NumRotatableBonds(mol),
        "assigned_chiral_centers": [c for c in chiral if c[1] != "?"],
        "unassigned_chiral_centers": [c for c in chiral if c[1] == "?"],
        "cxsmiles_relative_stereo_r_flag": has_r,
    }


def fetch_mode2_dbs(rk: dict, target_gene: str, target_chembl_id: str | None) -> dict:
    ik3d = rk["inchikey_3d"]
    conn = rk["inchikey_connectivity_block"]

    # PubChem (fast, reliable)
    pc = http_json(f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/inchikey/{ik3d}/property/Title,IUPACName/JSON")
    pubchem_out = {"match_type": "not_found", "cid": None, "title": None}
    if isinstance(pc, dict) and "PropertyTable" in pc:
        props = pc["PropertyTable"]["Properties"][0]
        pubchem_out = {"match_type": "exact_3d_inchikey", "cid": props.get("CID"), "title": props.get("Title")}

    # ChEMBL molecule + bioactivity (graceful fallback if EBI returns 500)
    ch_out = {
        "match_type": "not_found",
        "molecule_chembl_id": None,
        "query_target_chembl_id": target_chembl_id,
        "activities_for_query_target": [],
        "activities_other_targets_if_none": [],
    }
    m_res = http_json(f"https://www.ebi.ac.uk/chembl/api/data/molecule.json?molecule_structures__standard_inchi_key={ik3d}&limit=2")
    mols = m_res.get("molecules", []) if isinstance(m_res, dict) else []
    match_type = "exact_3d_inchikey" if mols else "not_found"
    if not mols:
        m_res2 = http_json(f"https://www.ebi.ac.uk/chembl/api/data/molecule.json?molecule_structures__standard_inchi_key__istartswith={conn}&limit=2")
        mols = m_res2.get("molecules", []) if isinstance(m_res2, dict) else []
        if mols:
            match_type = "connectivity_block_only_stereo_differs"
    if mols:
        m0 = mols[0]
        mid = m0["molecule_chembl_id"]
        ch_out["match_type"] = match_type
        ch_out["molecule_chembl_id"] = mid
        ch_out["pref_name"] = m0.get("pref_name")
        ch_out["chembl_inchikey"] = (m0.get("molecule_structures") or {}).get("standard_inchi_key")
        acts = http_json(f"https://www.ebi.ac.uk/chembl/api/data/activity.json?molecule_chembl_id={mid}&limit=40")
        if isinstance(acts, dict) and "activities" in acts:
            for a in acts["activities"]:
                if (a.get("standard_type") or "").lower() not in ("kd", "ki", "ic50"):
                    continue
                rec = {
                    "target_pref_name": a.get("target_pref_name"),
                    "target_chembl_id": a.get("target_chembl_id"),
                    "standard_type": a.get("standard_type"),
                    "relation": a.get("standard_relation"),
                    "value": a.get("standard_value"),
                    "units": a.get("standard_units"),
                    "pchembl_value": a.get("pchembl_value"),
                    "assay_description": (a.get("assay_description") or "")[:140],
                    "document_year": a.get("document_year"),
                }
                if target_chembl_id and a.get("target_chembl_id") == target_chembl_id:
                    ch_out["activities_for_query_target"].append(rec)
                elif len(ch_out["activities_other_targets_if_none"]) < 5:
                    ch_out["activities_other_targets_if_none"].append(rec)
            ch_out["activities_for_query_target"] = ch_out["activities_for_query_target"][:8]
        elif isinstance(acts, dict) and "_error" in acts:
            ch_out["api_note"] = f"ChEMBL activity query transient error: {acts['_error']}"

    # Europe PMC
    q_name = pubchem_out.get("title") or ch_out.get("pref_name") or ""
    epmc = []
    if q_name and target_gene and not q_name.startswith("SCHEMBL") and len(q_name) < 40:
        q = urllib.parse.quote(f'"{q_name}" AND "{target_gene}"')
        er = http_json(f"https://www.ebi.ac.uk/europepmc/webservices/rest/search?query={q}&format=json&pageSize=3")
        if isinstance(er, dict):
            for it in (er.get("resultList") or {}).get("result", [])[:3]:
                epmc.append({"pmid": it.get("pmid"), "title": it.get("title"), "pubYear": it.get("pubYear")})

    return {
        "pubchem_lookup": pubchem_out,
        "chembl_bioactivity": ch_out,
        "europepmc_literature": epmc,
    }


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    demo_pairs = load_demo_pairs()
    demo_m1 = {json.loads(l)["query_id"]: json.loads(l) for l in MODE1_DEMO.read_text().splitlines() if l.strip()}

    # 1. Load 5 verified experimental non-binders from local dta_long.csv (all right-censored '>' >= 10,000 nM)
    confirmed_specs = [
        ("neg_inact_abl1", "kd_100", "P00519", "AXRCEOKUDYDWLF-UHFFFAOYSA-N", "CHEMBL1862", "ABL1"),
        ("neg_inact_tyk2", "kd_10136", "P29597", "AXRCEOKUDYDWLF-UHFFFAOYSA-N", "CHEMBL3553", "TYK2"),
        ("neg_inact_ctsk", "ki_10006", "P43235", "ABTDLPNGXRILGJ-LJAQVGFWSA-N", "CHEMBL268", "CTSK"),
        ("neg_inact_f11", "ki_103394", "P03951", "BKXPNWHCZUBYGK-RUZDIDTESA-N", "CHEMBL2820", "F11"),
        ("neg_inact_rorc", "kd_11814", "P51449", "FOXKPAVDDSMWOF-UHFFFAOYSA-N", "CHEMBL1741186", "RORC"),
    ]
    wanted_keys = {(u, ik) for _, _, u, ik, _, _ in confirmed_specs}
    dta_hits: dict[tuple[str, str], list[dict]] = {k: [] for k in wanted_keys}
    with DTA_LONG.open() as f:
        for row in csv.DictReader(f):
            k = (row["target_id"], row["inchikey"])
            if k in dta_hits:
                dta_hits[k].append(row)

    # 2. 5 Cross-Target Biochemical Mismatches
    mismatch_specs = [
        ("neg_mis_carb_abl1", "kd_12581", "kd_100", "CHEMBL1862", "ABL1", "Hydrophilic bicyclic glycoside (ASGR1 sugar) vs ABL1 tyrosine kinase"),
        ("neg_mis_xan_rorc", "kd_1", "kd_11814", "CHEMBL1741186", "RORC", "Hydrophilic xanthine (Pentoxifylline) vs lipophilic ROR-gamma LBD"),
        ("neg_mis_carb_hivpr", "kd_12581", "ki_1", "CHEMBL243", "HIV1_PR", "Hydrophilic bicyclic sugar vs hydrophobic HIV-1 protease active site"),
        ("neg_mis_rorc_asgr1", "kd_11814", "kd_12581", "CHEMBL3038469", "ASGR1", "Lipophilic bulky ROR-gamma ligand vs shallow Ca2+-lectin ASGR1"),
        ("neg_mis_ctsk_chib1", "ki_10006", "kd_1", "CHEMBL3714079", "AfChiB1", "Peptidomimetic Cathepsin K carbamate vs fungal chitinase AfChiB1"),
    ]

    axis_a_pairs, axis_a_m1, axis_a_m2 = [], [], []

    print("=== 1. Building 5 Confirmed Experimental Non-Binders (BindingDB/Davis '>' >= 10-24 uM) ===", flush=True)
    for qid, src_tgt_qid, uniprot, ik, t_chembl, gene in confirmed_specs:
        rows = dta_hits[(uniprot, ik)]
        assert rows, f"Missing {uniprot}/{ik} in dta_long.csv"
        # Ensure ALL measurements on this target are right-censored or >= 10,000 nM
        assert all(float(r["y_nM"]) >= 10000.0 for r in rows), f"Active record found for {qid}!"
        r0 = rows[0]
        smi = r0["smiles"]
        seq = demo_pairs[src_tgt_qid]["sequence"]
        rk = rdkit_prep(smi)
        m1_rec = {
            "query_id": qid,
            "mode": "mode1_structure_and_identity_only",
            "source_target_template": src_tgt_qid,
            "rdkit_ligand_prep": rk,
            "rcsb_pdb_sequence_search": demo_m1[src_tgt_qid]["rcsb_pdb_sequence_search"],
            "uniprot_annotation": demo_m1[src_tgt_qid]["uniprot_annotation"],
        }
        m2_extra = fetch_mode2_dbs(rk, gene, t_chembl)
        print(
            f"  {qid:16s} | {r0['source']:18s} | {r0['measurement_type']} {r0['bindingdb_qualifier']} {r0['y_raw_nM']} nM "
            f"| PubChem={m2_extra['pubchem_lookup'].get('title')} | ChEMBL_acts={len(m2_extra['chembl_bioactivity']['activities_for_query_target'])}",
            flush=True,
        )
        axis_a_pairs.append({
            "query_id": qid,
            "category": "confirmed_inactive",
            "smiles": smi,
            "sequence": seq,
            "truth": False,
            "true_pAffinity": None,
            "ground_truth_evidence": {
                "source": r0["source"],
                "measurement_type": r0["measurement_type"],
                "qualifier": r0["bindingdb_qualifier"],
                "y_raw_nM": float(r0["y_raw_nM"]),
                "censor_reason": r0["censor_reason"],
                "drug_cid": r0["drug_cid"],
                "pmid": r0["bindingdb_pmid"],
            },
            "source_target_template": src_tgt_qid,
            "target_chembl_id": t_chembl,
        })
        axis_a_m1.append(m1_rec)
        axis_a_m2.append({**m1_rec, "mode": "mode2_with_active_and_literature_dbs", **m2_extra})

    print("\n=== 2. Building 5 Cross-Target Biochemical Mismatches ===", flush=True)
    for qid, lig_src_qid, tgt_src_qid, t_chembl, gene, rationale in mismatch_specs:
        smi = demo_pairs[lig_src_qid]["smiles"]
        seq = demo_pairs[tgt_src_qid]["sequence"]
        rk = rdkit_prep(smi)
        m1_rec = {
            "query_id": qid,
            "mode": "mode1_structure_and_identity_only",
            "source_target_template": tgt_src_qid,
            "rdkit_ligand_prep": rk,
            "rcsb_pdb_sequence_search": demo_m1[tgt_src_qid]["rcsb_pdb_sequence_search"],
            "uniprot_annotation": demo_m1[tgt_src_qid]["uniprot_annotation"],
        }
        m2_extra = fetch_mode2_dbs(rk, gene, t_chembl)
        print(f"  {qid:18s} | {rationale}", flush=True)
        axis_a_pairs.append({
            "query_id": qid,
            "category": "cross_target_mismatch",
            "smiles": smi,
            "sequence": seq,
            "truth": False,
            "true_pAffinity": None,
            "ground_truth_evidence": {"rationale": rationale, "ligand_from": lig_src_qid, "target_from": tgt_src_qid},
            "source_target_template": tgt_src_qid,
            "target_chembl_id": t_chembl,
        })
        axis_a_m1.append(m1_rec)
        axis_a_m2.append({**m1_rec, "mode": "mode2_with_active_and_literature_dbs", **m2_extra})

    # Write Stage 1 manifests (reusing verified experimental PDB receptors + generating RDKit 3D ligand states)
    for p, m1 in zip(axis_a_pairs, axis_a_m1):
        qid = p["query_id"]
        src_tgt = p["source_target_template"]
        src_s1 = json.loads((STACK_RUNS / src_tgt / "stage1/stage1_manifest.json").read_text())
        qdir = STACK_RUNS / qid / "stage1"
        qdir.mkdir(parents=True, exist_ok=True)
        lig_info = prepare_ligand_states(p["smiles"], qdir)
        manifest = {
            "query_id": qid,
            "sequence": p["sequence"],
            "sequence_length": len(p["sequence"]),
            "uniprot": m1["uniprot_annotation"],
            "ligand": lig_info,
            "receptors": src_s1["receptors"],
            "primary_receptor_pdb": src_s1["primary_receptor_pdb"],
            "alt_receptor_pdb": src_s1["alt_receptor_pdb"],
        }
        (qdir / "stage1_manifest.json").write_text(json.dumps(manifest, indent=2))

    (OUT_DIR / "axis_a_pairs_10.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in axis_a_pairs) + "\n")
    (OUT_DIR / "axis_a_mode1_stage1_10.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in axis_a_m1) + "\n")
    (OUT_DIR / "axis_a_mode2_dbs_10.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in axis_a_m2) + "\n")
    print(f"\nDONE! Curated all 10 Axis A true non-binders and Stage 1 manifests -> {OUT_DIR}", flush=True)


if __name__ == "__main__":
    main()
