"""Fetch real Mode 1 (Identity/Structure DBs + RDKit) and Mode 2 (+ Bioactivity/Literature DBs)
evidence for the 10 demo pairs from ONLY their raw (smiles, sequence) inputs.

Strict zero-leakage protocol:
  - Reads ONLY (query_id, smiles, sequence) from bindingdb_kdki_10.jsonl.
  - NEVER reads truth labels or bindingdb_kdki_10_meta.tsv.
  - Mode 1 tools: RDKit, RCSB PDB sequence search, UniProt REST API (exact span & mutation diff).
  - Mode 2 tools: Mode 1 + PubChem PUG REST, ChEMBL REST API (molecule + bioactivities), Europe PMC.
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from pathlib import Path
from rdkit import Chem
from rdkit.Chem import Descriptors, inchi

OUT_DIR = Path(__file__).resolve().parent
DEMO_JSONL = OUT_DIR.parents[2] / "data" / "bindingdb_kdki_10.jsonl"

HEADERS = {"User-Agent": "abstain-dti-mode12-research/1.0 (https://github.com/Pseudo-Lab/abstain-dti)"}


def http_json(url: str, data: dict | None = None, timeout: int = 20) -> dict | list | None:
    req_data = json.dumps(data).encode("utf-8") if data is not None else None
    hdrs = dict(HEADERS)
    if data is not None:
        hdrs["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=req_data, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        return {"_error": f"{type(e).__name__}: {e}"}


# ------------------------------------------------------------------
# MODE 1 TOOLS: RDKit + RCSB PDB Sequence Search + UniProt Alignment
# ------------------------------------------------------------------


def rdkit_analyze(smiles: str) -> dict:
    has_r = " |r|" in smiles or "|r|" in smiles
    base = smiles.split(" |")[0].strip()
    mol = Chem.MolFromSmiles(base)
    if mol is None:
        return {"error": "RDKit failed to parse SMILES"}
    can = Chem.MolToSmiles(mol, canonical=True, isomericSmiles=True)
    ik_3d = inchi.MolToInchiKey(mol)
    mol_flat = Chem.Mol(mol)
    Chem.RemoveStereochemistry(mol_flat)
    ik_2d = inchi.MolToInchiKey(mol_flat)
    chiral_all = Chem.FindMolChiralCenters(mol, includeUnassigned=True)
    assigned = [f"atom{idx}:{cfg}" for idx, cfg in chiral_all if cfg != "?"]
    unassigned = [f"atom{idx}:?" for idx, cfg in chiral_all if cfg == "?"]
    return {
        "canonical_smiles": can,
        "inchikey_3d": ik_3d,
        "inchikey_2d_flat": ik_2d,
        "inchikey_connectivity_block": ik_3d.split("-")[0],
        "formula": Chem.rdMolDescriptors.CalcMolFormula(mol),
        "mw": round(Descriptors.MolWt(mol), 2),
        "clogp": round(Descriptors.MolLogP(mol), 2),
        "tpsa": round(Descriptors.TPSA(mol), 1),
        "hbd": int(Descriptors.NumHDonors(mol)),
        "hba": int(Descriptors.NumHAcceptors(mol)),
        "rotatable_bonds": int(Descriptors.NumRotatableBonds(mol)),
        "assigned_chiral_centers": assigned,
        "unassigned_chiral_centers": unassigned,
        "cxsmiles_relative_stereo_r_flag": has_r,
    }


def align_query_to_canonical(query_seq: str, canon_seq: str) -> dict:
    """Find exact or near-exact ungapped alignment of query_seq inside canon_seq."""
    qlen, clen = len(query_seq), len(canon_seq)
    if qlen == 0 or clen == 0:
        return {"aligned": False}
    if query_seq == canon_seq:
        return {"aligned": True, "span": f"1-{clen}", "identity": 1.0, "mutations": []}
    idx = canon_seq.find(query_seq)
    if idx != -1:
        return {
            "aligned": True,
            "span": f"{idx + 1}-{idx + qlen}",
            "identity": 1.0,
            "mutations": [],
            "is_truncated_construct": qlen < clen,
        }
    # Slide window if query <= canon (find max identity ungapped offset)
    if qlen <= clen:
        best_matches = -1
        best_off = 0
        # Fast seed anchor search using 10-mers
        offsets = set()
        for pos in range(0, max(1, qlen - 10), max(1, qlen // 15)):
            kmer = query_seq[pos : pos + 10]
            start = 0
            while True:
                hit = canon_seq.find(kmer, start)
                if hit == -1:
                    break
                off = hit - pos
                if 0 <= off <= clen - qlen:
                    offsets.add(off)
                start = hit + 1
        if not offsets:
            offsets = {0}
        for off in offsets:
            m = sum(a == b for a, b in zip(query_seq, canon_seq[off : off + qlen]))
            if m > best_matches:
                best_matches = m
                best_off = off
        ident = best_matches / qlen
        if ident >= 0.85:
            muts = [
                f"{canon_seq[best_off + i]}{best_off + i + 1}{query_seq[i]}"
                for i in range(qlen)
                if query_seq[i] != canon_seq[best_off + i]
            ]
            return {
                "aligned": True,
                "span": f"{best_off + 1}-{best_off + qlen}",
                "identity": round(ident, 4),
                "mutations": muts[:15],
                "is_truncated_construct": qlen < clen,
            }
    return {"aligned": False, "query_len": qlen, "canonical_len": clen}


def rcsb_and_uniprot_search(sequence: str) -> dict:
    payload = {
        "query": {
            "type": "terminal",
            "service": "sequence",
            "parameters": {
                "evalue_cutoff": 1e-3,
                "identity_cutoff": 0.7,
                "sequence_type": "protein",
                "value": sequence,
            },
        },
        "return_type": "polymer_entity",
        "request_options": {"paginate": {"start": 0, "rows": 5}},
    }
    res = http_json("https://search.rcsb.org/rcsbsearch/v2/query", data=payload)
    pdb_hits = []
    uniprot_acc = None

    if isinstance(res, dict) and "result_set" in res:
        for hit in res["result_set"][:5]:
            eid = hit.get("identifier", "")  # e.g. "2GQG_1"
            score = round(float(hit.get("score", 0.0)), 3)
            if "_" not in eid:
                continue
            pdb_id, ent_id = eid.split("_", 1)
            ent = http_json(f"https://data.rcsb.org/rest/v1/core/polymer_entity/{pdb_id}/{ent_id}")
            entry = http_json(f"https://data.rcsb.org/rest/v1/core/entry/{pdb_id}")
            uniprots = []
            desc = ""
            if isinstance(ent, dict) and "_error" not in ent:
                uniprots = (
                    ent.get("rcsb_polymer_entity_container_identifiers", {}).get("uniprot_ids")
                    or []
                )
                desc = ent.get("rcsb_polymer_entity", {}).get("pdbx_description", "")
                if not uniprot_acc and uniprots:
                    uniprot_acc = uniprots[0]
            title = ""
            res_ang = None
            nonpoly = []
            if isinstance(entry, dict) and "_error" not in entry:
                title = entry.get("struct", {}).get("title", "")
                rlist = entry.get("rcsb_entry_info", {}).get("resolution_combined") or []
                res_ang = rlist[0] if rlist else None
                nonpoly = (
                    entry.get("rcsb_entry_container_identifiers", {}).get("non_polymer_entity_ids")
                    or []
                )
            pdb_hits.append({
                "pdb_entity": eid,
                "rcsb_score": score,
                "uniprot_ids": uniprots,
                "entity_description": desc,
                "resolution_A": res_ang,
                "n_nonpolymer_entities": len(nonpoly),
                "structure_title": title[:160],
            })
            time.sleep(0.15)

    uniprot_info = None
    if uniprot_acc:
        u = http_json(f"https://rest.uniprot.org/uniprotkb/{uniprot_acc}.json")
        if isinstance(u, dict) and "_error" not in u:
            pname = (
                u.get("proteinDescription", {})
                .get("recommendedName", {})
                .get("fullName", {})
                .get("value", "")
            )
            genes = [
                g.get("geneName", {}).get("value", "")
                for g in (u.get("genes") or [])
                if g.get("geneName")
            ]
            org = u.get("organism", {}).get("scientificName", "")
            cseq = u.get("sequence", {}).get("value", "")
            aln = align_query_to_canonical(sequence, cseq)
            domains = []
            for ft in u.get("features") or []:
                if ft.get("type") in ("Domain", "Chain", "Active site", "Binding site"):
                    loc = ft.get("location", {})
                    st = loc.get("start", {}).get("value")
                    en = loc.get("end", {}).get("value")
                    dtxt = ft.get("description", "")
                    if ft.get("type") in ("Domain", "Chain"):
                        domains.append(f"{ft['type']}: {dtxt} [{st}-{en}]")
            uniprot_info = {
                "accession": uniprot_acc,
                "protein_name": pname,
                "gene_names": genes[:3],
                "organism": org,
                "canonical_length": len(cseq),
                "query_alignment": aln,
                "domains_and_chains": domains[:10],
            }

    return {
        "rcsb_top_hits": pdb_hits,
        "uniprot_annotation": uniprot_info,
    }


# ------------------------------------------------------------------
# MODE 2 TOOLS: PubChem + ChEMBL Bioactivity + Europe PMC Literature
# ------------------------------------------------------------------


def pubchem_lookup(ik_3d: str, ik_2d_block: str) -> dict:
    # 1) Exact 3D InChIKey lookup
    url = f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/inchikey/{ik_3d}/cids/JSON"
    r = http_json(url)
    cids = (r or {}).get("IdentifierList", {}).get("CID", []) if isinstance(r, dict) else []
    match_type = "exact_3d_inchikey"

    if not cids:
        # 2) Fallback: search by 2D connectivity block via PubChem fast? No, PUG REST needs full IK or SMILES
        match_type = "not_found_exact_3d"

    synonyms = []
    iupac = None
    if cids:
        cid = cids[0]
        syn_r = http_json(
            f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/{cid}/synonyms/JSON"
        )
        if isinstance(syn_r, dict) and "InformationList" in syn_r:
            info = syn_r["InformationList"].get("Information", [{}])[0]
            synonyms = (info.get("Synonym") or [])[:8]
        prop_r = http_json(
            f"https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/{cid}/property/IUPACName,Title/JSON"
        )
        if isinstance(prop_r, dict) and "PropertyTable" in prop_r:
            p0 = prop_r["PropertyTable"].get("Properties", [{}])[0]
            iupac = p0.get("Title") or p0.get("IUPACName")
        return {
            "match_type": match_type,
            "cid": cid,
            "title": iupac,
            "synonyms": synonyms,
        }
    return {"match_type": match_type, "cid": None, "title": None, "synonyms": []}


def chembl_lookup(ik_3d: str, ik_conn: str, uniprot_acc: str | None) -> dict:
    # Try exact 3D InChIKey first, then connectivity prefix
    mol_r = http_json(
        f"https://www.ebi.ac.uk/chembl/api/data/molecule.json?molecule_structures__standard_inchi_key={ik_3d}&limit=3",
        timeout=30,
    )
    mols = (mol_r or {}).get("molecules", []) if isinstance(mol_r, dict) else []
    match_type = "exact_3d_inchikey"
    if not mols:
        mol_r2 = http_json(
            f"https://www.ebi.ac.uk/chembl/api/data/molecule.json?molecule_structures__standard_inchi_key__istartswith={ik_conn}&limit=3",
            timeout=30,
        )
        mols = (mol_r2 or {}).get("molecules", []) if isinstance(mol_r2, dict) else []
        match_type = "connectivity_block_only_stereo_differs" if mols else "not_found"

    if not mols:
        return {"match_type": "not_found", "molecule_chembl_id": None, "activities": []}

    m0 = mols[0]
    mcid = m0.get("molecule_chembl_id")
    pref_name = m0.get("pref_name")
    chembl_ik = (m0.get("molecule_structures") or {}).get("standard_inchi_key")

    # Resolve target_chembl_id if uniprot_acc is known
    target_chembl_id = None
    if uniprot_acc:
        t_r = http_json(
            f"https://www.ebi.ac.uk/chembl/api/data/target.json?target_components__accession={uniprot_acc}&limit=3"
        )
        ts = (t_r or {}).get("targets", []) if isinstance(t_r, dict) else []
        if ts:
            target_chembl_id = ts[0].get("target_chembl_id")

    # Fetch bioactivities for this molecule (filter Kd/Ki/IC50 case-insensitively in Python!)
    def _filter_acts(raw_resp, max_n: int) -> list[dict]:
        out = []
        for a in ((raw_resp or {}).get("activities") or []) if isinstance(raw_resp, dict) else []:
            st = str(a.get("standard_type") or "")
            if st.lower() not in ("kd", "ki", "ic50"):
                continue
            out.append({
                "target_pref_name": a.get("target_pref_name"),
                "target_chembl_id": a.get("target_chembl_id"),
                "standard_type": st,
                "relation": a.get("standard_relation"),
                "value": a.get("standard_value"),
                "units": a.get("standard_units"),
                "pchembl_value": a.get("pchembl_value"),
                "assay_description": (a.get("assay_description") or "")[:140],
                "document_year": a.get("document_year"),
            })
            if len(out) >= max_n:
                break
        return out

    acts_same_target = []
    if target_chembl_id:
        a_r = http_json(
            f"https://www.ebi.ac.uk/chembl/api/data/activity.json?"
            f"molecule_chembl_id={mcid}&target_chembl_id={target_chembl_id}&limit=40",
            timeout=30,
        )
        acts_same_target = _filter_acts(a_r, 6)

    acts_other = []
    if not acts_same_target:
        a_r2 = http_json(
            f"https://www.ebi.ac.uk/chembl/api/data/activity.json?"
            f"molecule_chembl_id={mcid}&limit=40",
            timeout=30,
        )
        acts_other = _filter_acts(a_r2, 5)

    return {
        "match_type": match_type,
        "molecule_chembl_id": mcid,
        "pref_name": pref_name,
        "chembl_inchikey": chembl_ik,
        "query_target_chembl_id": target_chembl_id,
        "activities_for_query_target": acts_same_target[:6],
        "activities_other_targets_if_none": acts_other[:5],
    }


def europepmc_search(ligand_name: str | None, target_name: str | None, gene: str | None) -> list[dict]:
    if not ligand_name or not (gene or target_name):
        return []
    # Keep clean short search term
    t_term = gene or (target_name.split()[0] if target_name else "")
    q = f'"{ligand_name}" AND "{t_term}"'
    url = (
        "https://www.ebi.ac.uk/europepmc/webservices/rest/search?"
        + urllib.parse.urlencode({"query": q, "format": "json", "resultType": "core", "pageSize": 3})
    )
    r = http_json(url)
    out = []
    if isinstance(r, dict):
        for art in (r.get("resultList", {}).get("result") or [])[:3]:
            out.append({
                "pmid": art.get("pmid"),
                "year": art.get("pubYear"),
                "journal": art.get("journalTitle"),
                "title": art.get("title"),
                "abstract_snippet": (art.get("abstractText") or "")[:500],
            })
    return out


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    q_rows = [json.loads(l) for l in DEMO_JSONL.read_text(encoding="utf-8").splitlines() if l.strip()]

    import concurrent.futures

    def process_one(q: dict) -> tuple[dict, dict]:
        qid = q["query_id"]
        smi = q["smiles"]
        seq = q["sequence"]
        rd = rdkit_analyze(smi)
        struct = rcsb_and_uniprot_search(seq)
        u_ann = struct.get("uniprot_annotation") or {}
        u_acc = u_ann.get("accession")
        u_pname = u_ann.get("protein_name")
        u_gene = (u_ann.get("gene_names") or [None])[0]

        m1 = {
            "query_id": qid,
            "mode": "mode1_structure_and_identity_only",
            "rdkit_ligand_prep": rd,
            "rcsb_pdb_sequence_search": struct["rcsb_top_hits"],
            "uniprot_annotation": u_ann,
        }

        pc = pubchem_lookup(rd["inchikey_3d"], rd["inchikey_connectivity_block"])
        ch = chembl_lookup(rd["inchikey_3d"], rd["inchikey_connectivity_block"], u_acc)
        lig_name = ch.get("pref_name") or (pc.get("synonyms")[0] if pc.get("synonyms") else pc.get("title"))
        if lig_name and len(lig_name) > 40:
            lig_name = None
        lit = europepmc_search(lig_name, u_pname, u_gene)

        m2 = {
            "query_id": qid,
            "mode": "mode2_with_bioactivity_and_literature_db",
            "rdkit_ligand_prep": rd,
            "rcsb_pdb_sequence_search": struct["rcsb_top_hits"],
            "uniprot_annotation": u_ann,
            "pubchem_lookup": pc,
            "chembl_bioactivity": ch,
            "europepmc_literature": lit,
        }
        print(
            f"[{qid:10s}] UniProt={u_acc} ({u_gene}) | PDB={len(struct['rcsb_top_hits'])} | "
            f"PubChem={pc['cid']} ({pc['match_type']}) | ChEMBL={ch['molecule_chembl_id']} "
            f"(same_acts={len(ch.get('activities_for_query_target', []))}, other_acts={len(ch.get('activities_other_targets_if_none', []))}) | Lit={len(lit)}",
            flush=True,
        )
        return m1, m2

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(process_one, q_rows))
    m1_rows = [r[0] for r in results]
    m2_rows = [r[1] for r in results]

    with open(OUT_DIR / "mode1_evidence_10.jsonl", "w", encoding="utf-8") as f1, open(
        OUT_DIR / "mode2_evidence_10.jsonl", "w", encoding="utf-8"
    ) as f2:
        for r in m1_rows:
            f1.write(json.dumps(r, ensure_ascii=False) + "\n")
        for r in m2_rows:
            f2.write(json.dumps(r, ensure_ascii=False) + "\n")

    print(f"Saved Mode 1 & Mode 2 real evidence for {len(q_rows)} pairs -> {OUT_DIR}")


if __name__ == "__main__":
    main()
