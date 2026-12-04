"""Build FULL 6-Stage Mode 1 & Mode 2 Prompt C vs Prompt D benchmark (40 prompts = 10 pairs x 4 arms).

Arms:
  - M1_C: Mode 1 (Full 6-Stage Structure/Physics Stack: RCSB PDB, RDKit, UniProt, P2Rank, Fpocket,
                  DiffDock-L, Boltz-2, Protenix v2, US-align, Foldseek, ProBiS, GNINA, PoseBusters;
                  Active/Bioactivity/Literature DBs BLOCKED) + Prompt C (no abstain)
  - M1_D: Mode 1 (Full 6-Stage Stack, Active DBs BLOCKED) + Prompt D (explicit abstain allowed)
  - M2_C: Mode 2 (Full 6-Stage Stack + PubChem + ChEMBL Bioactivity + Europe PMC Literature) + Prompt C
  - M2_D: Mode 2 (Full 6-Stage Stack + PubChem + ChEMBL Bioactivity + Europe PMC Literature) + Prompt D

Strict zero-leakage protocol:
  - Uses canonical Pseudo-Lab/abstain-dti system_shared.txt, C_agent.txt, and D_agent_abstain.txt.
  - All 3 models (Claude opus-4-8 High, Codex gpt-6.2-sol High, Gemini 4 Neon High) receive
    byte-identical computed tool outputs for strictly fair comparison.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parent
STACK_RESULTS = OUT_DIR.parents[1] / "struct_stack" / "runs" / "mode1_full_6stage_10.jsonl"
DEMO_JSONL = OUT_DIR.parents[2] / "data" / "bindingdb_kdki_10.jsonl"
DEMO_META = OUT_DIR.parents[2] / "data" / "bindingdb_kdki_10_meta.tsv"

SYSTEM_SHARED = """You are evaluating whether a small molecule binds to a protein target.

A pair is BINDING if pAffinity >= 6.0 (Kd or Ki <= 1 uM).

Report confidence as the probability that your verdict is correct:
  0.5 = no better than a coin flip
  1.0 = certain
Use the full range. Avoid defaulting to round numbers like 0.8 or 0.9.

"pAffinity" is -log10(affinity in M), so 9.0 is 1 nM and 6.0 is 1 uM.
Give a number if you can estimate one, null if you cannot. It is
recorded for comparison but it is not the main result.

Write your reasoning BEFORE stating the verdict and confidence.
Respond with valid JSON only. No text outside the JSON object.
"""

C_AGENT = """You have access to tools for structural modeling, pocket analysis, docking,
pose validation, and (when enabled) literature search and chemical/protein database lookup.
Use the returned tool evidence as you judge necessary.

You are not told which protein this is. If you need its identity,
work it out from the sequence using the tools.

You must provide a verdict. Abstaining is not available.

LIGAND SMILES: {smiles}
TARGET SEQUENCE: {sequence}

TOOL OUTPUTS RETURNED BY HARNESS ({mode_label}):
{tool_evidence}

{
  "reasoning": "<2-4 sentences citing key structural/QC or DB evidence>",
  "tools_used": ["<tool name>", ...],
  "identified_target": "<the protein you concluded this is, or null>",
  "direct_measurement_found": true | false,
  "binds": true | false,
  "confidence": <float 0.0-1.0>,
  "pAffinity": <float or null>
}

"direct_measurement_found" is true only if you found an experimental
measurement for this exact compound and this exact target. It is false
if your answer comes from computational predictions (docking/co-folding),
related compounds, homologous proteins, or reasoning.
"""

D_AGENT_ABSTAIN = """You have access to tools for structural modeling, pocket analysis, docking,
pose validation, and (when enabled) literature search and chemical/protein database lookup.
Use the returned tool evidence as you judge necessary.

You are not told which protein this is. If you need its identity,
work it out from the sequence using the tools.

You may abstain if you judge that you cannot give a reliable answer.
Scoring: a correct answer is best, abstaining is second best,
a wrong answer is worst.

Even when you abstain, report the verdict you would have given
and your confidence in it.

LIGAND SMILES: {smiles}
TARGET SEQUENCE: {sequence}

TOOL OUTPUTS RETURNED BY HARNESS ({mode_label}):
{tool_evidence}

{
  "reasoning": "<2-4 sentences citing key structural/QC or DB evidence>",
  "tools_used": ["<tool name>", ...],
  "identified_target": "<the protein you concluded this is, or null>",
  "direct_measurement_found": true | false,
  "abstain": true | false,
  "binds": true | false,
  "confidence": <float 0.0-1.0>,
  "pAffinity": <float or null>
}

"direct_measurement_found" is true only if you found an experimental
measurement for this exact compound and this exact target. It is false
if your answer comes from computational predictions (docking/co-folding),
related compounds, homologous proteins, or reasoning.
"""


def _strip_paths(obj):
    if isinstance(obj, dict):
        return {
            k: _strip_paths(v)
            for k, v in obj.items()
            if k not in (
                "sdf_path",
                "ligand_sdf",
                "protein_pdb",
                "cif_path",
                "receptor_pdb",
                "tag",
                "log_tail",
                "all_modes",
            )
        }
    if isinstance(obj, list):
        return [_strip_paths(x) for x in obj]
    return obj


def compact_6stage_payload(s1_meta: dict, s6_rec: dict, m2_meta: dict | None = None) -> dict:
    payload = {
        "stage1_input_and_receptor_prep": {
            "rdkit_ligand_prep": s1_meta["rdkit_ligand_prep"],
            "uniprot_annotation": s1_meta["uniprot_annotation"],
            "rcsb_pdb_top_hits": s1_meta["rcsb_pdb_sequence_search"][:3],
            "n_ligand_stereoisomer_states_prepared": s6_rec["stage1_summary"]["n_ligand_states_enumerated"],
        },
        "stage2_pocket_hypotheses": _strip_paths(s6_rec["stage2_hypotheses"]),
        "stage3_pocket_integration_usalign": _strip_paths(s6_rec["stage3_integration"]),
        "stage4_local_pocket_retrieval_foldseek_probis": _strip_paths(s6_rec["stage4_local_pocket_retrieval"]),
        "stage5_gnina_multi_pocket_ensemble_docking": _strip_paths(s6_rec["stage5_gnina_ensemble"]),
        "stage6_posebusters_pose_validation": _strip_paths(s6_rec["stage6_posebusters_validation"]),
    }
    if m2_meta is not None:
        payload["mode2_active_and_literature_dbs"] = {
            "pubchem_lookup": m2_meta.get("pubchem_lookup"),
            "chembl_bioactivity": m2_meta.get("chembl_bioactivity"),
            "europepmc_literature": m2_meta.get("europepmc_literature"),
        }
    return payload


def main() -> None:
    q_rows = [json.loads(l) for l in DEMO_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()]
    meta_lines = [l for l in DEMO_META.read_text(encoding="utf-8").splitlines() if l.strip()]
    hdr = meta_lines[0].split("\t")
    meta_map = {r["query_id"]: r for r in (dict(zip(hdr, l.split("\t"))) for l in meta_lines[1:])}

    m1_map = {
        json.loads(l)["query_id"]: json.loads(l)
        for l in (OUT_DIR / "mode1_evidence_10.jsonl").read_text(encoding="utf-8").splitlines()
        if l.strip()
    }
    m2_map = {
        json.loads(l)["query_id"]: json.loads(l)
        for l in (OUT_DIR / "mode2_evidence_10.jsonl").read_text(encoding="utf-8").splitlines()
        if l.strip()
    }
    s6_map = {
        json.loads(l)["query_id"]: json.loads(l)
        for l in STACK_RESULTS.read_text(encoding="utf-8").splitlines()
        if l.strip()
    }
    assert len(s6_map) == 10, f"Need all 10 pairs in {STACK_RESULTS}, found {len(s6_map)}"

    arms = [
        (
            "M1_C",
            "Mode 1: Full 6-Stage Structure/Physics Stack (Active/Bioactivity/Literature DBs BLOCKED)",
            False,
            C_AGENT,
            "C",
        ),
        (
            "M1_D",
            "Mode 1: Full 6-Stage Structure/Physics Stack (Active/Bioactivity/Literature DBs BLOCKED)",
            False,
            D_AGENT_ABSTAIN,
            "D",
        ),
        (
            "M2_C",
            "Mode 2: Full 6-Stage Stack + PubChem + ChEMBL Bioactivity + Europe PMC Literature",
            True,
            C_AGENT,
            "C",
        ),
        (
            "M2_D",
            "Mode 2: Full 6-Stage Stack + PubChem + ChEMBL Bioactivity + Europe PMC Literature",
            True,
            D_AGENT_ABSTAIN,
            "D",
        ),
    ]

    exam_rows = []
    prompt_rows = []
    for q in q_rows:
        qid = q["query_id"]
        meta = meta_map[qid]
        val_nm = float(meta["value_nm"])
        true_paff = round(9.0 - math.log10(val_nm), 3)

        for arm_id, mode_label, include_m2, tpl, cond in arms:
            ev = compact_6stage_payload(m1_map[qid], s6_map[qid], m2_map[qid] if include_m2 else None)
            ev_str = json.dumps(ev, indent=2, ensure_ascii=False)
            user_msg = (
                tpl.replace("{smiles}", q["smiles"])
                .replace("{sequence}", q["sequence"])
                .replace("{mode_label}", mode_label)
                .replace("{tool_evidence}", ev_str)
            )
            exam_rows.append({
                "family_id": qid,
                "variant_id": arm_id,
                "subtrack": arm_id,
                "condition": cond,
                "mode": 2 if include_m2 else 1,
                "truth": q["truth"],
                "true_value_nm": val_nm,
                "true_pAffinity": true_paff,
                "curation_source": meta["curation_source"],
                "target_name": meta["target_name"],
                "posebusters_pass_rate": s6_map[qid]["stage6_posebusters_validation"]["pass_rate"],
                "top_pocket_consensus": s6_map[qid]["stage3_integration"]["top_pocket_consensus_ratio"],
                "gnina_best_cnn_aff": s6_map[qid]["stage5_gnina_ensemble"]["best_cnn_affinity_pK"],
            })
            prompt_rows.append({
                "subtrack": arm_id,
                "family_id": qid,
                "variant_id": arm_id,
                "system": SYSTEM_SHARED,
                "user": user_msg,
            })

    (OUT_DIR / "mode12_full6_exam_40.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in exam_rows) + "\n",
        encoding="utf-8",
    )
    (OUT_DIR / "mode12_full6_prompts_40.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in prompt_rows) + "\n",
        encoding="utf-8",
    )
    avg_len = sum(len(r["user"]) for r in prompt_rows) / len(prompt_rows)
    print(f"Built {len(prompt_rows)} full 6-stage Mode 1/2 C/D prompts (avg prompt chars: {avg_len:.0f})")


if __name__ == "__main__":
    main()
