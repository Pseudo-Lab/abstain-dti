from pathlib import Path
import pandas as pd
import numpy as np


def bundle(root):
    q = pd.read_json(root / "bindingdb_all_queries.jsonl", lines=True)
    keys = ["inchikey_curated", "protein_id", "measurement_type"]
    pairs = pd.read_csv(
        root / "splits/pairs_08.tsv", sep="\t", usecols=["query_id", *keys], dtype=str
    )
    meta = pd.read_csv(
        root / "bindingdb_all_queries_meta.tsv",
        sep="\t",
        usecols=["query_id", "value_nm", "qualifier", "organism", "curation_source"],
        keep_default_na=False,
    )
    split = pd.read_csv(root / "splits_assignment.tsv", sep="\t")
    for tab in (pairs, meta, split):
        if len(tab) != len(q):
            raise ValueError("length mismatch")
        q = q.merge(tab, on="query_id", validate="1:1", how="left", indicator=True)
        if not q.pop("_merge").eq("both").all():
            raise ValueError("unmatched query")
    m = pd.read_csv(
        root / "splits/measurements.tsv",
        sep="\t",
        usecols=keys + ["ph", "temp_c"],
        dtype=str,
    )
    m.measurement_type = m.measurement_type.str.lower()
    m["temp_c"] = pd.to_numeric(
        m.temp_c.str.replace(" C", "", regex=False), errors="coerce"
    )
    m["ph"] = pd.to_numeric(m.ph, errors="coerce")
    q = q.merge(
        m.groupby(keys)[["ph", "temp_c"]].median().reset_index(),
        on=keys,
        how="left",
        validate="m:1",
    )
    q["pAffinity"] = 9 - np.log10(q.value_nm.where(q.value_nm > 0))
    print(
        q[["ph", "temp_c", "pAffinity"]].count(),
        q.truth.value_counts(),
        q.pAffinity.between(5, 6, inclusive="neither").sum(),
        flush=True,
    )
    return q, split.columns[1:].tolist()


if __name__ == "__main__":
    import sys

    q, names = bundle(Path(sys.argv[1]))
    q.to_pickle(Path(sys.argv[2]) / "frame.pkl")
