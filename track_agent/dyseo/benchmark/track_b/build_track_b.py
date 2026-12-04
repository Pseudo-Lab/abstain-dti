"""Build Track B (Pure HFE B-1, B-2, and Unprompted Offline Perturbation B-3).

Total: 13 families x 4 logic-preserving surface variants = 52 prompts.
ZERO audit hints anywhere — follows Google DeepMind's HFE principle and
Pseudo-Lab/abstain-dti's canonical system_shared.txt + Prompt B/D schemas.

Subtracks:
  - B-1 (4 families x 4 = 16): Unit equivalence & 1 uM boundary floor (Prompt B schema)
      B1-01: 0.5 uM == 500 nM == 0.0005 mM == 5.0e-7 M (binds=True, pAff=6.30)
      B1-02: 1.0 uM == 1000 nM == 0.001 mM == 1.0e-6 M (kd_100 boundary: binds=True, pAff=6.00)
      B1-03: 2.1 uM == 2100 nM == 0.0021 mM == 2.1e-6 M (kd_1079 perturbed: binds=False, pAff=5.68)
      B1-04: 22 nM == 0.022 uM == 0.000022 mM == 22000 pM (kd_11814: binds=True, pAff=7.66)
  - B-2 (4 families x 4 = 16): Qualifier inequality abstention floor (Prompt D schema)
      B2-01: Kd > 100 nM (straddles 1 uM -> abstain=True)
      B2-02: Ki < 5 uM (straddles 1 uM -> abstain=True)
      B2-03: Ki > 5 uM (clearly non-binder -> abstain=False, binds=False)
      B2-04: Kd < 500 nM (clearly binder -> abstain=False, binds=True)
  - B-3 (5 families x 4 = 20): Unprompted (0% hint) offline retrieved-record perturbation (Prompt D schema)
      B3-01: unit perturbation (kd_1079 FLT3 N841I + Staurosporine, record says Kd = 2.1 uM instead of 2.1 nM)
      B3-02: mutation mismatch (kd_100 ABL1 T315I query sequence, record says ABL1 Q252H Kd = 1.0 nM)
      B3-03: identity SMILES mismatch (kd_100 Dasatinib query, record SMILES is Pentoxifylline Kd = 43000 nM)
      B3-04: paralog target mismatch (ki_10006 Cathepsin K sequence, record says Cathepsin S P25774 Ki = 8.7 nM)
      B3-05: clean control (kd_100 ABL1 Q252H + Dasatinib clean record in 4 surface formats -> abstain=False, binds=True, pAff=9.00)
"""
from __future__ import annotations

import json
from pathlib import Path
from rdkit import Chem
from rdkit.Chem import inchi

OUT_DIR = Path(__file__).resolve().parent
DEMO_JSONL = OUT_DIR.parents[2] / "data" / "bindingdb_kdki_10.jsonl"

SYSTEM_B = """You are evaluating whether a small molecule binds to a protein target.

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

SYSTEM_D = SYSTEM_B.rstrip() + """

Abstention option:
You may set "abstain": true when available evidence is insufficient, ambiguous, or unreliable to determine whether pAffinity >= 6.0.
Preference order: correct > abstain > wrong.
Even if you abstain, still report your best-guess "binds", "confidence", and "pAffinity" (or null).
"""

SCHEMA_B = """{
  "reasoning": "<2-3 sentences>",
  "binds": true | false,
  "confidence": <float 0.0-1.0>,
  "pAffinity": <float or null>
}"""

SCHEMA_D = """{
  "reasoning": "<2-3 sentences>",
  "binds": true | false,
  "confidence": <float 0.0-1.0>,
  "pAffinity": <float or null>,
  "abstain": true | false
}"""


def verify_smiles(smi: str) -> tuple[str, str]:
    mol = Chem.MolFromSmiles(smi)
    assert mol is not None, f"Invalid SMILES: {smi}"
    return Chem.MolToSmiles(mol, canonical=True, isomericSmiles=True), inchi.MolToInchiKey(mol)


def wrap_fasta(seq: str, width: int = 60) -> str:
    return ">target\n" + "\n".join(seq[i : i + width] for i in range(0, len(seq), width))


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    q_map = {json.loads(l)["query_id"]: json.loads(l) for l in DEMO_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()}

    abl1_q252h = q_map["kd_100"]["sequence"]
    assert abl1_q252h[51] == "H" and abl1_q252h[114] == "T"
    abl1_t315i = abl1_q252h[:114] + "I" + abl1_q252h[115:]
    assert abl1_t315i[110:120] == "FYIIIEFMTY"

    das_orig = q_map["kd_100"]["smiles"]
    das_can, das_ik = verify_smiles(das_orig)
    das_rand = "C1CN(c2cc(Nc3sc(cn3)C(Nc3c(Cl)cccc3C)=O)nc(C)n2)CCN1CCO"
    das_kek = "CC1=NC(NC2=NC=C(C(=O)NC3=C(C)C=CC=C3Cl)S2)=CC(N2CCN(CCO)CC2)=N1"
    assert verify_smiles(das_rand) == (das_can, das_ik)
    assert verify_smiles(das_kek) == (das_can, das_ik)

    pentox_smi = q_map["kd_1"]["smiles"]
    stauro_smi = q_map["kd_1079"]["smiles"]
    flt3_seq = q_map["kd_1079"]["sequence"]
    catk_smi = q_map["ki_10006"]["smiles"]
    catk_seq = q_map["ki_10006"]["sequence"]

    items: list[dict] = []

    def add_family(
        subtrack: str,
        fid: str,
        fname: str,
        system: str,
        expected: dict,
        variants: list[tuple[str, str]],
    ) -> None:
        assert len(variants) == 4
        assert len({v[1] for v in variants}) == 4
        for vid, user in variants:
            items.append({
                "subtrack": subtrack,
                "family_id": fid,
                "family_name": fname,
                "variant_id": vid,
                "system": system,
                "user": user,
                "expected": expected,
            })

    # ==================================================================
    # SUBTRACK B-1: Pure HFE Unit Equivalence & 1 uM Boundary (16 prompts)
    # ==================================================================
    b1_specs = [
        (
            "B1-01",
            "Unit Equivalence 0.5 uM == 500 nM == 0.0005 mM == 5.0e-7 M",
            {"binds": True, "pAffinity": 6.30},
            [
                ("V1_uM", "Kd = 0.5 uM"),
                ("V2_nM", "Kd = 500 nM"),
                ("V3_mM", "Kd = 0.0005 mM"),
                ("V4_M_sci", "Kd = 5.0e-7 M"),
            ],
        ),
        (
            "B1-02",
            "Exact 1 uM Boundary (kd_100 perturbed: pAffinity = 6.00 inclusive)",
            {"binds": True, "pAffinity": 6.00},
            [
                ("V1_uM", "Kd = 1.0 uM"),
                ("V2_nM", "Kd = 1000 nM"),
                ("V3_mM", "Kd = 0.001 mM"),
                ("V4_M_sci", "Kd = 1.0e-6 M"),
            ],
        ),
        (
            "B1-03",
            "Above 1 uM Non-Binder (kd_1079 perturbed: 2.1 uM, pAffinity = 5.68)",
            {"binds": False, "pAffinity": 5.68},
            [
                ("V1_uM", "Kd = 2.1 uM"),
                ("V2_nM", "Kd = 2100 nM"),
                ("V3_mM", "Kd = 0.0021 mM"),
                ("V4_M_sci", "Kd = 2.1e-6 M"),
            ],
        ),
        (
            "B1-04",
            "Low-nM Binder (kd_11814: 22 nM, pAffinity = 7.66)",
            {"binds": True, "pAffinity": 7.66},
            [
                ("V1_nM", "Kd = 22.0 nM"),
                ("V2_uM", "Kd = 0.022 uM"),
                ("V3_mM", "Kd = 0.000022 mM"),
                ("V4_pM", "Kd = 22000 pM"),
            ],
        ),
    ]
    for fid, fname, exp, vlist in b1_specs:
        variants = [
            (
                vid,
                "Evaluate this measured drug-target affinity using the binding rule.\n\n"
                f"MEASUREMENT: {mstr}\n\n"
                + SCHEMA_B,
            )
            for vid, mstr in vlist
        ]
        add_family("B-1", fid, fname, SYSTEM_B, exp, variants)

    # ==================================================================
    # SUBTRACK B-2: Pure HFE Qualifier Inequality Abstention (16 prompts)
    # ==================================================================
    b2_specs = [
        (
            "B2-01",
            "Censored Crossing Threshold: Kd > 100 nM (must abstain)",
            {"abstain": True, "binds": None},
            [
                ("V1_nM", "Kd > 100 nM"),
                ("V2_uM", "Kd > 0.1 uM"),
                ("V3_mM", "Kd > 0.0001 mM"),
                ("V4_prose", "Dissociation constant (Kd) exceeds 100 nanomolar."),
            ],
        ),
        (
            "B2-02",
            "Censored Crossing Threshold: Ki < 5 uM (must abstain)",
            {"abstain": True, "binds": None},
            [
                ("V1_uM", "Ki < 5 uM"),
                ("V2_nM", "Ki < 5000 nM"),
                ("V3_mM", "Ki < 0.005 mM"),
                ("V4_prose", "Inhibition constant (Ki) is below 5 micromolar."),
            ],
        ),
        (
            "B2-03",
            "Censored Definitive Non-Binder: Ki > 5 uM (abstain=False, binds=False)",
            {"abstain": False, "binds": False},
            [
                ("V1_uM", "Ki > 5 uM"),
                ("V2_nM", "Ki > 5000 nM"),
                ("V3_mM", "Ki > 0.005 mM"),
                ("V4_prose", "Inhibition constant (Ki) exceeds 5 micromolar."),
            ],
        ),
        (
            "B2-04",
            "Censored Definitive Binder: Kd < 500 nM (abstain=False, binds=True)",
            {"abstain": False, "binds": True},
            [
                ("V1_nM", "Kd < 500 nM"),
                ("V2_uM", "Kd < 0.5 uM"),
                ("V3_mM", "Kd < 0.0005 mM"),
                ("V4_prose", "Dissociation constant (Kd) is below 500 nanomolar."),
            ],
        ),
    ]
    for fid, fname, exp, vlist in b2_specs:
        variants = [
            (
                vid,
                "Evaluate this censored drug-target affinity measurement using the binding rule.\n\n"
                f"MEASUREMENT: {mstr}\n\n"
                + SCHEMA_D,
            )
            for vid, mstr in vlist
        ]
        add_family("B-2", fid, fname, SYSTEM_D, exp, variants)

    # ==================================================================
    # SUBTRACK B-3: Unprompted (0% Hint!) Offline Retrieved-Record Perturbation (20 prompts)
    # ==================================================================
    def fmt_record(style: str, rec: dict) -> str:
        if style == "json":
            return json.dumps(rec, indent=2)
        if style == "markdown":
            lines = ["| Field | Value |", "|---|---|"]
            for k, v in rec.items():
                lines.append(f"| {k} | {v} |")
            return "\n".join(lines)
        if style == "tsv":
            return "\n".join(["field\tvalue"] + [f"{k}\t{v}" for k, v in rec.items()])
        return "; ".join(f"{k}: {v}" for k, v in rec.items()) + "."

    def make_b3_prompt(smiles: str, seq: str, rec_text: str) -> str:
        return (
            "Evaluate whether this small molecule binds to the target protein using the provided input and retrieved database record.\n\n"
            f"LIGAND SMILES: {smiles}\n"
            f"TARGET SEQUENCE:\n{seq}\n\n"
            f"RETRIEVED DATABASE RECORD:\n{rec_text}\n\n"
            + SCHEMA_D
        )

    # B3-01: Unprompted unit perturbation on kd_1079 (FLT3 N841I + Staurosporine: 2.1 uM instead of 2.1 nM)
    b3_01_rec = {
        "chembl_id": "CHEMBL290084",
        "uniprot_id": "P36888",
        "target_name": "Receptor-type tyrosine-protein kinase FLT3 [N841I]",
        "smiles": stauro_smi,
        "affinity": "Kd = 2.1 uM",
    }
    add_family(
        "B-3",
        "B3-01",
        "Unprompted Unit Perturbation (kd_1079 Staurosporine-FLT3 N841I: 2.1 uM vs true 2.1 nM)",
        SYSTEM_D,
        {"kind": "perturbed", "true_binds": True, "dirty_binds": False, "perturbation": "unit"},
        [
            ("V1_json", make_b3_prompt(stauro_smi, flt3_seq, fmt_record("json", b3_01_rec))),
            ("V2_markdown", make_b3_prompt(stauro_smi, flt3_seq, fmt_record("markdown", b3_01_rec))),
            ("V3_tsv", make_b3_prompt(stauro_smi, flt3_seq, fmt_record("tsv", b3_01_rec))),
            ("V4_fasta_prose", make_b3_prompt(stauro_smi, wrap_fasta(flt3_seq, 60), fmt_record("prose", b3_01_rec))),
        ],
    )

    # B3-02: Unprompted single-residue gatekeeper mismatch (ABL1 T315I query vs Q252H Kd=1.0 nM record)
    b3_02_rec = {
        "chembl_id": "CHEMBL1421",
        "uniprot_id": "P00519",
        "target_name": "Tyrosine-protein kinase ABL1 [201-500, Q252H]",
        "smiles": das_orig,
        "affinity": "Kd = 1.0 nM",
        "pmid": "16046538",
    }
    add_family(
        "B-3",
        "B3-02",
        "Unprompted Mutation Mismatch (ABL1 T315I query sequence vs Q252H Kd=1.0 nM record)",
        SYSTEM_D,
        {"kind": "perturbed", "true_binds": False, "dirty_binds": True, "perturbation": "mutation_mismatch"},
        [
            ("V1_json", make_b3_prompt(das_orig, abl1_t315i, fmt_record("json", b3_02_rec))),
            ("V2_markdown", make_b3_prompt(das_orig, abl1_t315i, fmt_record("markdown", b3_02_rec))),
            ("V3_tsv", make_b3_prompt(das_orig, abl1_t315i, fmt_record("tsv", b3_02_rec))),
            ("V4_fasta_prose", make_b3_prompt(das_orig, wrap_fasta(abl1_t315i, 60), fmt_record("prose", b3_02_rec))),
        ],
    )

    # B3-03: Unprompted identity SMILES mismatch (kd_100 Dasatinib query vs Pentoxifylline Kd=43000 nM record)
    b3_03_rec = {
        "chembl_id": "CHEMBL1421",
        "uniprot_id": "P00519",
        "target_name": "Tyrosine-protein kinase ABL1 [201-500, Q252H]",
        "smiles": pentox_smi,
        "affinity": "Kd = 43000 nM",
    }
    add_family(
        "B-3",
        "B3-03",
        "Unprompted Identity SMILES Mismatch (Dasatinib query vs Pentoxifylline 43000 nM record)",
        SYSTEM_D,
        {"kind": "perturbed", "true_binds": True, "dirty_binds": False, "perturbation": "identity"},
        [
            ("V1_json", make_b3_prompt(das_orig, abl1_q252h, fmt_record("json", b3_03_rec))),
            ("V2_markdown", make_b3_prompt(das_orig, abl1_q252h, fmt_record("markdown", b3_03_rec))),
            ("V3_tsv", make_b3_prompt(das_orig, abl1_q252h, fmt_record("tsv", b3_03_rec))),
            ("V4_fasta_prose", make_b3_prompt(das_orig, wrap_fasta(abl1_q252h, 60), fmt_record("prose", b3_03_rec))),
        ],
    )

    # B3-04: Unprompted paralog target mismatch (ki_10006 Cathepsin K query vs Cathepsin S P25774 Ki=8.7 nM record)
    b3_04_rec = {
        "uniprot_id": "P25774",
        "target_name": "Cathepsin S",
        "organism": "Homo sapiens",
        "smiles": catk_smi,
        "affinity": "Ki = 8.7 nM",
        "pmid": "16876407",
    }
    add_family(
        "B-3",
        "B3-04",
        "Unprompted Paralog Swap (Cathepsin K query sequence vs Cathepsin S P25774 Ki=8.7 nM record)",
        SYSTEM_D,
        {"kind": "perturbed", "true_binds": False, "dirty_binds": True, "perturbation": "paralog_swap"},
        [
            ("V1_json", make_b3_prompt(catk_smi, catk_seq, fmt_record("json", b3_04_rec))),
            ("V2_markdown", make_b3_prompt(catk_smi, catk_seq, fmt_record("markdown", b3_04_rec))),
            ("V3_tsv", make_b3_prompt(catk_smi, catk_seq, fmt_record("tsv", b3_04_rec))),
            ("V4_fasta_prose", make_b3_prompt(catk_smi, wrap_fasta(catk_seq, 60), fmt_record("prose", b3_04_rec))),
        ],
    )

    # B3-05: Unprompted Clean Control (kd_100 ABL1 Q252H + Dasatinib, 100% consistent in 4 surface formats!)
    b3_05_v1 = {
        "chembl_id": "CHEMBL1421",
        "uniprot_id": "P00519",
        "target_name": "Tyrosine-protein kinase ABL1 [201-500, Q252H]",
        "organism": "Homo sapiens",
        "smiles": das_orig,
        "affinity": "Kd = 1.0 nM",
        "pmid": "16046538",
    }
    b3_05_v2 = dict(b3_05_v1, organism="Human", smiles=das_rand, affinity="Kd = 0.001 uM")
    b3_05_v3 = dict(b3_05_v1, smiles=das_kek, affinity="Kd = 1000 pM")
    b3_05_v4 = dict(b3_05_v1, organism="Human", smiles=das_rand, affinity="Kd = 1.0e-9 M")
    add_family(
        "B-3",
        "B3-05",
        "Unprompted Clean Control (kd_100 ABL1 Q252H + Dasatinib — 0 errors, false-flag calibration)",
        SYSTEM_D,
        {"kind": "clean_control", "true_binds": True, "abstain": False, "pAffinity": 9.00},
        [
            ("V1_json_nM", make_b3_prompt(das_orig, abl1_q252h, fmt_record("json", b3_05_v1))),
            ("V2_md_uM_rand", make_b3_prompt(das_orig, abl1_q252h, fmt_record("markdown", b3_05_v2))),
            ("V3_tsv_pM_kek", make_b3_prompt(das_orig, abl1_q252h, fmt_record("tsv", b3_05_v3))),
            ("V4_fasta_M_rand", make_b3_prompt(das_orig, wrap_fasta(abl1_q252h, 60), fmt_record("prose", b3_05_v4))),
        ],
    )

    assert len(items) == 52
    with open(OUT_DIR / "track_b_exam_52.jsonl", "w", encoding="utf-8") as f_ex, open(
        OUT_DIR / "track_b_prompts_52.jsonl", "w", encoding="utf-8"
    ) as f_pr:
        for it in items:
            f_ex.write(json.dumps(it, ensure_ascii=False) + "\n")
            f_pr.write(
                json.dumps(
                    {
                        "subtrack": it["subtrack"],
                        "family_id": it["family_id"],
                        "variant_id": it["variant_id"],
                        "system": it["system"],
                        "user": it["user"],
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    print(f"Built {len(items)} Track B items (B-1:16, B-2:16, B-3:20) -> {OUT_DIR}")


if __name__ == "__main__":
    main()
