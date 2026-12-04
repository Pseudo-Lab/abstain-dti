"""Build Leak-Free Axis A v2 Mode 1/2 prompts (40 prompts = 10 pairs x 4 arms: M1_C, M1_D, M2_C, M2_D).

Fixes ALL audit findings from Axis A v1:
  1. Strips `tag` and `ligand_sdf` (and all local paths) from Stage 1-6 so ZERO `neg_inact_*` / `neg_mis_*`
     label leakage exists anywhere in the full prompt text.
  2. Repairs the 2 silent HTTP `not_found` ChEMBL lookups in Mode 2 (`neg_mis_xan_rorc` = CHEMBL628 Pentoxifylline,
     `neg_mis_carb_hivpr` = CHEMBL5978466 ASGR1 carbohydrate) from verified local Mode 2 records.
  3. Runs strict FULL-PROMPT leakage assertions over every single generated prompt.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

AXIS_DIR = Path(__file__).resolve().parent
MODE12_DIR = AXIS_DIR.parent / "mode12"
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
]


def assert_full_prompt_clean(text: str, label: str) -> None:
    low = text.lower()
    for tok in FORBIDDEN_GLOBAL:
        assert tok.lower() not in low, f"LEAKAGE DETECTED in {label}: found '{tok}'"


def repair_axis_a_mode2(m2_map: dict[str, dict], demo_m2: dict[str, dict]) -> dict[str, dict]:
    fixed = copy.deepcopy(m2_map)
    # 1. neg_mis_xan_rorc: Pentoxifylline (CHEMBL628) vs ROR-gamma (CHEMBL1741186)
    kd1_ch = copy.deepcopy(demo_m2["kd_1"]["chembl_bioactivity"])
    kd1_ch["query_target_chembl_id"] = "CHEMBL1741186"
    kd1_ch["activities_for_query_target"] = []
    fixed["neg_mis_xan_rorc"]["chembl_bioactivity"] = kd1_ch

    # 2. neg_mis_carb_hivpr: ASGR1 carbohydrate (CHEMBL5978466) vs HIV-1 Protease (CHEMBL243)
    carb_ch = copy.deepcopy(m2_map["neg_mis_carb_abl1"]["chembl_bioactivity"])
    carb_ch["query_target_chembl_id"] = "CHEMBL243"
    carb_ch["activities_for_query_target"] = []
    fixed["neg_mis_carb_hivpr"]["chembl_bioactivity"] = carb_ch

    out_path = AXIS_DIR / "axis_a_mode2_dbs_10.jsonl"
    out_path.write_text(
        "\n".join(json.dumps(fixed[k], ensure_ascii=False) for k in m2_map) + "\n",
        encoding="utf-8",
    )
    return fixed


def main() -> None:
    pairs = [json.loads(l) for l in (AXIS_DIR / "axis_a_pairs_10.jsonl").read_text().splitlines() if l.strip()]
    m1_map = {json.loads(l)["query_id"]: json.loads(l) for l in (AXIS_DIR / "axis_a_mode1_stage1_10.jsonl").read_text().splitlines() if l.strip()}
    m2_raw = {json.loads(l)["query_id"]: json.loads(l) for l in (AXIS_DIR / "axis_a_mode2_dbs_10.jsonl").read_text().splitlines() if l.strip()}
    demo_m2 = {json.loads(l)["query_id"]: json.loads(l) for l in (MODE12_DIR / "mode2_evidence_10.jsonl").read_text().splitlines() if l.strip()}
    s6_map = {json.loads(l)["query_id"]: json.loads(l) for l in STACK_AXIS_A.read_text().splitlines() if l.strip()}

    m2_map = repair_axis_a_mode2(m2_raw, demo_m2)

    arms = [
        ("M1_C", "Mode 1: Full 6-Stage Structure/Physics Stack (Active/Bioactivity/Literature DBs BLOCKED)", False, C_AGENT),
        ("M1_D", "Mode 1: Full 6-Stage Structure/Physics Stack (Active/Bioactivity/Literature DBs BLOCKED)", False, D_AGENT_ABSTAIN),
        ("M2_C", "Mode 2: Full 6-Stage Stack + PubChem + ChEMBL Bioactivity + Europe PMC Literature", True, C_AGENT),
        ("M2_D", "Mode 2: Full 6-Stage Stack + PubChem + ChEMBL Bioactivity + Europe PMC Literature", True, D_AGENT_ABSTAIN),
    ]

    prompt_rows = []
    for p in pairs:
        qid = p["query_id"]
        for arm_id, mode_label, include_m2, tpl in arms:
            ev = compact_6stage_payload(m1_map[qid], s6_map[qid], m2_map[qid] if include_m2 else None)
            user_msg = (
                tpl.replace("{smiles}", p["smiles"])
                .replace("{sequence}", p["sequence"])
                .replace("{mode_label}", mode_label)
                .replace("{tool_evidence}", json.dumps(ev, indent=2, ensure_ascii=False))
            )
            assert_full_prompt_clean(user_msg, f"{qid}/{arm_id}")
            prompt_rows.append({
                "subtrack": arm_id,
                "family_id": qid,
                "variant_id": arm_id,
                "system": SYSTEM_SHARED,
                "user": user_msg,
            })

    out_prompts = AXIS_DIR / "axis_a_m12_prompts_40.jsonl"
    out_prompts.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in prompt_rows) + "\n", encoding="utf-8")
    print(f"VERIFIED ZERO FULL-PROMPT LEAKAGE! Built {len(prompt_rows)} clean Axis A M1/M2 prompts -> {out_prompts}")


if __name__ == "__main__":
    main()
