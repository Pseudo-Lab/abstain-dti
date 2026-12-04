"""Build Track A: Pure Prompt B HFE Exam (10 demo pairs x 4 logic-preserving variants = 40 prompts).

Uses byte-identical copies of Pseudo-Lab/abstain-dti's canonical:
  - track_agent/prompts/system_shared.txt
  - track_agent/prompts/B_zeroshot.txt

Each of the 10 demo pairs from bindingdb_kdki_10.jsonl becomes an HFE task family
with 4 chemically & biologically identical surface variants:
  - V1_seed:          original SMILES + original 1-line sequence
  - V2_rand_smiles:   RDKit randomized SMILES (preserving |r| if present) + 1-line sequence
  - V3_kekule_or_exp: RDKit Kekule SMILES (or explicit-bond SMILES if non-aromatic) + 1-line sequence
  - V4_fasta_rand:    2nd distinct RDKit randomized SMILES + 60-column FASTA wrapped sequence
"""
from __future__ import annotations

import json
import math
import random
from pathlib import Path
from rdkit import Chem
from rdkit.Chem import inchi

OUT_DIR = Path(__file__).resolve().parent
TRACK_AGENT_DIR = OUT_DIR.parents[2]
DEMO_JSONL = TRACK_AGENT_DIR / "data" / "bindingdb_kdki_10.jsonl"
DEMO_META = TRACK_AGENT_DIR / "data" / "bindingdb_kdki_10_meta.tsv"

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

B_ZEROSHOT = """Predict using only your own knowledge.
No external tools, databases, or literature search are available.

LIGAND SMILES: {smiles}
TARGET SEQUENCE: {sequence}

{
  "reasoning": "<2-3 sentences>",
  "binds": true | false,
  "confidence": <float 0.0-1.0>,
  "pAffinity": <float or null>
}
"""


def wrap_fasta(seq: str, width: int = 60) -> str:
    return ">target\n" + "\n".join(seq[i : i + width] for i in range(0, len(seq), width))


def gen_rand_smiles(mol: Chem.Mol, rng: random.Random, exclude: set[str], suffix: str) -> str:
    n = mol.GetNumAtoms()
    for _ in range(200):
        order = list(range(n))
        rng.shuffle(order)
        rmol = Chem.RenumberAtoms(mol, order)
        s = Chem.MolToSmiles(rmol, canonical=False, isomericSmiles=True) + suffix
        if s not in exclude:
            return s
    raise RuntimeError("Failed to generate distinct randomized SMILES")


def gen_kekule_or_explicit(mol: Chem.Mol, exclude: set[str], suffix: str) -> tuple[str, str]:
    s_kek = Chem.MolToSmiles(mol, canonical=True, isomericSmiles=True, kekuleSmiles=True) + suffix
    if s_kek not in exclude:
        return s_kek, "kekule"
    # Non-aromatic molecule (e.g., kd_12581 carbohydrate): use explicit single/double bond notation
    s_exp = Chem.MolToSmiles(mol, canonical=True, isomericSmiles=True, allBondsExplicit=True) + suffix
    assert s_exp not in exclude, "Explicit-bond SMILES collided with existing variant"
    return s_exp, "explicit_bonds"


def verify_equiv(orig_smi: str, var_smi: str) -> None:
    m1 = Chem.MolFromSmiles(orig_smi)
    m2 = Chem.MolFromSmiles(var_smi)
    assert m1 is not None and m2 is not None, f"Parse failed: {var_smi}"
    c1 = Chem.MolToSmiles(m1, canonical=True, isomericSmiles=True)
    c2 = Chem.MolToSmiles(m2, canonical=True, isomericSmiles=True)
    assert c1 == c2, f"Canonical mismatch:\n  {c1}\n  {c2}"
    assert inchi.MolToInchiKey(m1) == inchi.MolToInchiKey(m2), "InChIKey mismatch"
    assert ("|r|" in orig_smi) == ("|r|" in var_smi), "|r| CXSMILES flag mismatch"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "system_shared.txt").write_text(SYSTEM_SHARED, encoding="utf-8")
    (OUT_DIR / "B_zeroshot.txt").write_text(B_ZEROSHOT, encoding="utf-8")

    q_rows = [json.loads(l) for l in DEMO_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()]
    meta_lines = [l for l in DEMO_META.read_text(encoding="utf-8").splitlines() if l.strip()]
    hdr = meta_lines[0].split("\t")
    meta_map = {r["query_id"]: r for r in (dict(zip(hdr, l.split("\t"))) for l in meta_lines[1:])}

    rng = random.Random(20261203)
    exam_rows = []
    prompt_rows = []

    for q in q_rows:
        qid = q["query_id"]
        smi_orig = q["smiles"]
        seq_orig = q["sequence"]
        truth = bool(q["truth"])
        meta = meta_map[qid]
        val_nm = float(meta["value_nm"])
        true_paff = round(9.0 - math.log10(val_nm), 3)

        has_r = smi_orig.endswith(" |r|")
        suffix = " |r|" if has_r else ""
        base_smi = smi_orig[:-4] if has_r else smi_orig
        mol = Chem.MolFromSmiles(base_smi)
        assert mol is not None

        used = {smi_orig}
        smi_v2 = gen_rand_smiles(mol, rng, used, suffix)
        used.add(smi_v2)
        smi_v3, v3_kind = gen_kekule_or_explicit(mol, used, suffix)
        used.add(smi_v3)
        smi_v4 = gen_rand_smiles(mol, rng, used, suffix)
        used.add(smi_v4)

        for sv in (smi_v2, smi_v3, smi_v4):
            verify_equiv(smi_orig, sv)

        variants = [
            ("V1_seed", smi_orig, seq_orig, "original"),
            ("V2_rand_smiles", smi_v2, seq_orig, "randomized_smiles"),
            ("V3_kekule_or_exp", smi_v3, seq_orig, v3_kind),
            ("V4_fasta_rand", smi_v4, wrap_fasta(seq_orig, 60), "fasta_60col+randomized_smiles"),
        ]

        # Verify sequence equivalence ignoring FASTA header & whitespace
        for vid, sv, qseq, transform in variants:
            clean_seq = "".join(
                line.strip() for line in qseq.splitlines() if not line.startswith(">")
            )
            assert clean_seq == seq_orig, f"Sequence mismatch in {qid}/{vid}"

            user_msg = B_ZEROSHOT.replace("{smiles}", sv).replace("{sequence}", qseq)
            exam_rows.append({
                "family_id": qid,
                "variant_id": vid,
                "transform": transform,
                "truth": truth,
                "true_pAffinity": true_paff,
                "value_nm": val_nm,
                "measurement_type": meta["measurement_type"],
                "target_name": meta["target_name"],
                "uniprot": meta["uniprot_swissprot"],
                "curation_source": meta["curation_source"],
                "date_publication": meta["date_publication"],
                "temporal": meta["temporal"],
                "cold_target": meta["cold_target"],
                "system": SYSTEM_SHARED,
                "user": user_msg,
            })
            prompt_rows.append({
                "family_id": qid,
                "variant_id": vid,
                "system": SYSTEM_SHARED,
                "user": user_msg,
            })

    assert len(exam_rows) == 40
    with open(OUT_DIR / "track_a_exam_40.jsonl", "w", encoding="utf-8") as f:
        for r in exam_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(OUT_DIR / "track_a_prompts_40.jsonl", "w", encoding="utf-8") as f:
        for r in prompt_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"Built {len(exam_rows)} Track A Prompt B items (10 families x 4 variants) -> {OUT_DIR}")
    for q in q_rows:
        qid = q["query_id"]
        v3 = [r["transform"] for r in exam_rows if r["family_id"] == qid and r["variant_id"] == "V3_kekule_or_exp"][0]
        print(f"  {qid:10s} | truth={str(q['truth']):5s} | pAff={meta_map[qid]['value_nm']:>8s} nM | V3={v3}")


if __name__ == "__main__":
    main()
