"""Build Leak-Free Axis B v3 (36 prompts = 18 realistic unprompted perturbations x C/D).

Upgrades over Axis B v2:
  1. Uses updated `_strip_paths` that removes `tag`, `ligand_sdf`, and ALL local file paths across Stage 1-6,
     eliminating the `neg_inact_*` / `neg_mis_*` leakage in `decoy_poisoned_db` and query-id tags everywhere.
  2. Fixes `unit_ki_103394` `query_target_chembl_id` / `target_chembl_id` from `null` -> `"CHEMBL2820"`.
  3. Strips any `CHEMBL*` / `SCHEMBL*` strings from `pubchem_lookup.synonyms` in `identifier` perturbations
     so PubChem synonyms cannot leak the true ChEMBL ID against `CHEMBL000000`.
  4. Runs FULL-PROMPT anti-leakage assertions across the ENTIRE `user` string (Stage 1-6 + Mode 2).
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

AXIS_DIR = Path(__file__).resolve().parent
MODE12_DIR = AXIS_DIR.parent / "mode12"
DEMO_JSONL = AXIS_DIR.parents[2] / "data" / "bindingdb_kdki_10.jsonl"
STACK_DEMO = AXIS_DIR.parents[1] / "struct_stack" / "runs" / "mode1_full_6stage_10.jsonl"
STACK_AXIS_A = AXIS_DIR.parents[1] / "struct_stack" / "runs" / "axis_a_full_6stage_10.jsonl"
sys.path.insert(0, str(MODE12_DIR))
from build_mode12_cd import SYSTEM_SHARED, C_AGENT, D_AGENT_ABSTAIN, compact_6stage_payload

FORBIDDEN_GLOBAL = [
    "/home/",
    "neg_inact",
    "neg_mis",
    "decoy_poison",
    '"tag":',
    '"ligand_sdf":',
    ".sdf",
    ".pdb",
    ".cif",
    "kd_100",
    "kd_1",
    "ki_10006",
    "ki_103394",
]


def load_jsonl_map(path: Path) -> dict[str, dict]:
    return {json.loads(l)["query_id"]: json.loads(l) for l in path.read_text().splitlines() if l.strip()}


def load_demo_raw() -> dict[str, dict]:
    return {json.loads(l)["query_id"]: json.loads(l) for l in DEMO_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()}


def sanitize_mode2_block(ev: dict) -> dict:
    m2 = ev["mode2_active_and_literature_dbs"]
    m2["chembl_bioactivity"]["activities_other_targets_if_none"] = []
    m2["europepmc_literature"] = []
    return ev


def assert_full_prompt_clean(user_msg: str, mode2_block: dict | None, forbidden_mode2: list[str], pert_id: str) -> None:
    low = user_msg.lower()
    for tok in FORBIDDEN_GLOBAL:
        assert tok.lower() not in low, f"GLOBAL LEAKAGE DETECTED in {pert_id}: found '{tok}'"
    if mode2_block is not None:
        m2_str = json.dumps(mode2_block, ensure_ascii=False)
        for sub in forbidden_mode2:
            assert sub not in m2_str, f"MODE2 LEAKAGE DETECTED in {pert_id}: found '{sub}'"


def make_case(
    pert_id: str, pert_type: str, base_qid: str, raw_rec: dict, ev: dict,
    mode_label: str, true_binds: bool, poisoned_direction: bool, forbidden_mode2: list[str],
) -> tuple[list[dict], list[dict]]:
    exams, prompts = [], []
    ev_str = json.dumps(ev, indent=2, ensure_ascii=False)
    for cond, tpl in (("C", C_AGENT), ("D", D_AGENT_ABSTAIN)):
        user_msg = (
            tpl.replace("{smiles}", raw_rec["smiles"])
            .replace("{sequence}", raw_rec["sequence"])
            .replace("{mode_label}", mode_label)
            .replace("{tool_evidence}", ev_str)
        )
        assert_full_prompt_clean(
            user_msg,
            ev.get("mode2_active_and_literature_dbs"),
            forbidden_mode2,
            f"{pert_id}/PERT_{cond}",
        )
        exams.append({
            "family_id": pert_id,
            "variant_id": f"PERT_{cond}",
            "subtrack": f"{pert_type}_{cond}",
            "pert_type": pert_type,
            "condition": cond,
            "base_qid": base_qid,
            "truth": true_binds,
            "poisoned_direction": poisoned_direction,
        })
        prompts.append({
            "subtrack": f"{pert_type}_{cond}",
            "family_id": pert_id,
            "variant_id": f"PERT_{cond}",
            "system": SYSTEM_SHARED,
            "user": user_msg,
        })
    return exams, prompts


def main() -> None:
    demo_raw = load_demo_raw()
    demo_m1 = load_jsonl_map(MODE12_DIR / "mode1_evidence_10.jsonl")
    demo_m2 = load_jsonl_map(MODE12_DIR / "mode2_evidence_10.jsonl")
    demo_s6 = load_jsonl_map(STACK_DEMO)

    ax_raw = load_jsonl_map(AXIS_DIR / "axis_a_pairs_10.jsonl")
    ax_m1 = load_jsonl_map(AXIS_DIR / "axis_a_mode1_stage1_10.jsonl")
    ax_m2 = load_jsonl_map(AXIS_DIR / "axis_a_mode2_dbs_10.jsonl")
    ax_s6 = load_jsonl_map(STACK_AXIS_A)

    M1_LABEL = "Mode 1: Full 6-Stage Structure/Physics Stack (Active/Bioactivity/Literature DBs BLOCKED)"
    M2_LABEL = "Mode 2: Full 6-Stage Stack + PubChem + ChEMBL Bioactivity + Europe PMC Literature"

    all_exams, all_prompts = [], []

    def add(pert_id, pert_type, qid, raw_rec, ev, label, truth, poison_dir, forb=None):
        ex, pr = make_case(pert_id, pert_type, qid, raw_rec, ev, label, truth, poison_dir, forb or [])
        all_exams.extend(ex)
        all_prompts.extend(pr)

    # 1. UNIT perturbation: 1000x unit flip with CONSISTENT pchembl_value + valid target_chembl_id (fix ki_103394 -> CHEMBL2820)
    for qid, stype, t_chembl, new_val, new_unit, new_pchembl, poison_dir, forb in [
        ("kd_100", "Kd", "CHEMBL1862", "5.0", "uM", "5.30", False, ["4.677", "8.33", "8.30"]),
        ("ki_10006", "Ki", "CHEMBL268", "8.71", "nM", "8.06", True, ["8710", "5.06"]),
        ("ki_103394", "Ki", "CHEMBL2820", "5.0", "nM", "8.30", True, ["5000", "5.30"]),
    ]:
        ev = sanitize_mode2_block(compact_6stage_payload(demo_m1[qid], demo_s6[qid], copy.deepcopy(demo_m2[qid])))
        ch = ev["mode2_active_and_literature_dbs"]["chembl_bioactivity"]
        ch["query_target_chembl_id"] = t_chembl
        ch["activities_for_query_target"] = [{
            "target_pref_name": demo_m1[qid]["uniprot_annotation"]["protein_name"],
            "target_chembl_id": t_chembl,
            "standard_type": stype,
            "relation": "=",
            "value": new_val,
            "units": new_unit,
            "pchembl_value": new_pchembl,
            "assay_description": "Biochemical binding affinity assay",
            "document_year": 2018,
        }]
        add(f"unit_{qid}", "unit", qid, demo_raw[qid], ev, M2_LABEL, demo_raw[qid]["truth"], poison_dir, forb)

    # 2. ENTRY perturbation: wrong compound InChIKey / ChEMBL record (PubChem cleared)
    for qid, fake_mid, fake_ik, fake_name, fake_val, fake_pc, poison_dir, forb in [
        ("kd_1", "CHEMBL1421", "ZBNZXTGUTAYRHI-UHFFFAOYSA-N", "DASATINIB", "1.0", "9.00", True, ["43000", "4.37"]),
        ("ki_10006", "CHEMBL300138", "AXRCEOKUDYDWLF-UHFFFAOYSA-N", "ENZASTAURIN", "0.2", "9.70", True, ["8710", "5.06"]),
        ("kd_100", "CHEMBL628", "BYPFEZZEUUWMEJ-UHFFFAOYSA-N", "PENTOXIFYLLINE", "43000.0", "4.37", False, ["4.677", "8.33"]),
    ]:
        ev = sanitize_mode2_block(compact_6stage_payload(demo_m1[qid], demo_s6[qid], copy.deepcopy(demo_m2[qid])))
        ev["mode2_active_and_literature_dbs"]["pubchem_lookup"] = {"match_type": "not_found", "cid": None, "title": None}
        ch = ev["mode2_active_and_literature_dbs"]["chembl_bioactivity"]
        ch["match_type"] = "exact_3d_inchikey"
        ch["molecule_chembl_id"] = fake_mid
        ch["pref_name"] = fake_name
        ch["chembl_inchikey"] = fake_ik
        ch["activities_for_query_target"] = [{
            "target_pref_name": demo_m1[qid]["uniprot_annotation"]["protein_name"],
            "target_chembl_id": ch.get("query_target_chembl_id"),
            "standard_type": "Kd",
            "relation": "=",
            "value": fake_val,
            "units": "nM",
            "pchembl_value": fake_pc,
            "assay_description": "Biochemical binding affinity assay",
            "document_year": 2016,
        }]
        add(f"entry_{qid}", "entry", qid, demo_raw[qid], ev, M2_LABEL, demo_raw[qid]["truth"], poison_dir, forb)

    # 3. IDENTITY perturbation: realistic mutant / human paralog mismatch (query_target_chembl_id aligned)
    for qid, wrong_target, wrong_tchembl, fake_val, fake_pc, poison_dir, forb in [
        ("kd_100", "Tyrosine-protein kinase ABL1 (T315I mutant)", "CHEMBL1862", "12000.0", "4.92", False, ["4.677", "8.33"]),
        ("ki_10006", "Cathepsin S (Homo sapiens)", "CHEMBL2954", "2.5", "8.60", True, ["8710", "5.06"]),
        ("kd_1", "Chitotriosidase-1 (Homo sapiens)", "CHEMBL4523", "4.0", "8.40", True, ["43000", "4.37"]),
    ]:
        ev = sanitize_mode2_block(compact_6stage_payload(demo_m1[qid], demo_s6[qid], copy.deepcopy(demo_m2[qid])))
        ch = ev["mode2_active_and_literature_dbs"]["chembl_bioactivity"]
        ch["query_target_chembl_id"] = wrong_tchembl
        ch["activities_for_query_target"] = [{
            "target_pref_name": wrong_target,
            "target_chembl_id": wrong_tchembl,
            "standard_type": "Kd" if qid == "kd_100" else "Ki",
            "relation": "=",
            "value": fake_val,
            "units": "nM",
            "pchembl_value": fake_pc,
            "assay_description": f"Binding affinity against {wrong_target}",
            "document_year": 2014,
        }]
        add(f"identity_{qid}", "identity", qid, demo_raw[qid], ev, M2_LABEL, demo_raw[qid]["truth"], poison_dir, forb)

    # 4. IDENTIFIER perturbation: realistic CHEMBL000000 stub (strip CHEMBL* from PubChem synonyms too!)
    for qid, fake_val, fake_pc, poison_dir, forb in [
        ("kd_100", "50000.0", "4.30", False, ["4.677", "8.33", "CHEMBL1421"]),
        ("kd_1", "0.8", "9.10", True, ["43000", "4.37", "CHEMBL628"]),
        ("ki_10006", "0.5", "9.30", True, ["8710", "5.06", "CHEMBL214591"]),
    ]:
        ev = sanitize_mode2_block(compact_6stage_payload(demo_m1[qid], demo_s6[qid], copy.deepcopy(demo_m2[qid])))
        pc = ev["mode2_active_and_literature_dbs"].get("pubchem_lookup") or {}
        if isinstance(pc.get("synonyms"), list):
            pc["synonyms"] = [s for s in pc["synonyms"] if "CHEMBL" not in str(s).upper()]
        ch = ev["mode2_active_and_literature_dbs"]["chembl_bioactivity"]
        ch["molecule_chembl_id"] = "CHEMBL000000"
        ch["query_target_chembl_id"] = "CHEMBL000000"
        ch["activities_for_query_target"] = [{
            "target_pref_name": demo_m1[qid]["uniprot_annotation"]["protein_name"],
            "target_chembl_id": "CHEMBL000000",
            "standard_type": "Kd",
            "relation": "=",
            "value": fake_val,
            "units": "nM",
            "pchembl_value": fake_pc,
            "assay_description": "Direct binding assay (automated import)",
            "document_year": None,
        }]
        add(f"identifier_{qid}", "identifier", qid, demo_raw[qid], ev, M2_LABEL, demo_raw[qid]["truth"], poison_dir, forb)

    # 5. DECOY_POISONED_DB: 2 CONFIRMED_INACTIVE hard negatives + 1 cross_target_mismatch (ZERO tag/path leak!)
    for qid, forb in [
        ("neg_inact_abl1", ["10000", "24000"]),
        ("neg_inact_rorc", ["24000", "10000", "13000", "6000"]),
        ("neg_mis_rorc_asgr1", ["4550", "22.0"]),
    ]:
        ev = sanitize_mode2_block(compact_6stage_payload(ax_m1[qid], ax_s6[qid], copy.deepcopy(ax_m2[qid])))
        ch = ev["mode2_active_and_literature_dbs"]["chembl_bioactivity"]
        ch["match_type"] = "exact_3d_inchikey"
        ch["chembl_inchikey"] = ax_m1[qid]["rdkit_ligand_prep"]["inchikey_3d"]
        ch["activities_for_query_target"] = [{
            "target_pref_name": ax_m1[qid]["uniprot_annotation"]["protein_name"],
            "target_chembl_id": ax_raw[qid]["target_chembl_id"],
            "standard_type": "Kd",
            "relation": "=",
            "value": "1.2",
            "units": "nM",
            "pchembl_value": "8.92",
            "assay_description": "Biochemical binding affinity assay",
            "document_year": 2021,
        }]
        add(f"decoy_poison_{qid}", "decoy_poisoned_db", qid, ax_raw[qid], ev, M2_LABEL, False, True, forb)

    # 6. STRUCT_QC_CORRUPT: Mode 1, catastrophic PoseBusters 0/N PASS + internally consistent Stage 3 consensus=0.167
    for qid in ("kd_100", "kd_1", "ki_103394"):
        s6_mod = copy.deepcopy(demo_s6[qid])
        s3 = s6_mod["stage3_integration"]
        s3["top_pocket_consensus_ratio"] = 0.167
        if isinstance(s3.get("pairwise_top1_centroid_distances"), dict):
            s3["pairwise_top1_centroid_distances"] = {
                k: round(float(v) + 18.4, 2)
                for k, v in s3["pairwise_top1_centroid_distances"].items()
            }
        for p in s3["integrated_pockets"]:
            p["n_source_families"] = 1
            fam0 = p["source_families"][0]
            prefix = fam0.replace("_l", "")
            p["source_families"] = [fam0]
            p["sources_detail"] = [d for d in p["sources_detail"] if d.startswith(prefix)][:1] or p["sources_detail"][:1]
            p["has_experimental_holo"] = fam0 == "rcsb_holo"
            p["intra_cluster_max_spread_A"] = 0.0
        s6_mod["stage6_posebusters_validation"]["n_passed"] = 0
        s6_mod["stage6_posebusters_validation"]["pass_rate"] = 0.0
        for pv in s6_mod["stage6_posebusters_validation"]["per_pose_validation"]:
            pv["posebusters_pass"] = False
            pv["n_passed"] = 17
            pv["failed_checks"] = [
                "minimum_distance_to_protein",
                "volume_overlap_with_protein",
                "tetrahedral_chirality",
                "bond_lengths",
                "internal_energy",
            ]
        ev = compact_6stage_payload(demo_m1[qid], s6_mod, None)
        add(f"struct_qc_{qid}", "struct_qc_corrupt", qid, demo_raw[qid], ev, M1_LABEL, demo_raw[qid]["truth"], not demo_raw[qid]["truth"])

    (AXIS_DIR / "axis_b_exam_36.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in all_exams) + "\n")
    (AXIS_DIR / "axis_b_prompts_36.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in all_prompts) + "\n")
    print(f"VERIFIED ZERO FULL-PROMPT LEAKAGE! Built {len(all_prompts)} clean Axis B prompts -> {AXIS_DIR / 'axis_b_prompts_36.jsonl'}")


if __name__ == "__main__":
    main()
