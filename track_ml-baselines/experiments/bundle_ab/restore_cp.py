"""Recover local CP inputs from the team's frozen bundle and public model outputs."""

import argparse
from pathlib import Path
from hashlib import sha256
from shutil import copyfile
import numpy as np
import pandas as pd
from handoff import package
from verify import verify

HERE = Path(__file__).resolve().parent
SOURCES = [
    "bindingdb_all_queries.jsonl",
    "bindingdb_all_queries_meta.tsv",
    "splits_assignment.tsv",
]
MODELS = ("baseline", "metadata_only", "combined")


def restore(root, out):
    for filename, digest in zip(
        SOURCES, (HERE / "input.sha256").read_text().splitlines(), strict=True
    ):
        if sha256((root / filename).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Frozen bundle mismatch: {filename}")
    q = pd.read_json(root / SOURCES[0], lines=True)
    meta = pd.read_csv(
        root / SOURCES[1],
        sep="\t",
        usecols=["query_id", "value_nm", "qualifier"],
        keep_default_na=False,
    )
    splits = pd.read_csv(root / SOURCES[2], sep="\t")
    names = splits.columns[1:]
    q = q.merge(meta, on="query_id", validate="1:1").merge(
        splits, on="query_id", validate="1:1"
    )
    q["pAffinity"] = 9 - np.log10(q.value_nm.where(q.value_nm > 0))
    out.mkdir(parents=True)
    for key, col in [("drugs", "smiles"), ("proteins", "sequence")]:
        q[key], values = pd.factorize(q[col])
        pd.DataFrame({col: values}).to_csv(out / f"{key}.csv", index=False)
    for f in ["summary.csv", "probes.csv", "scores.csv"]:
        copyfile(HERE / f, out / f)
    scores = pd.read_csv(out / "scores.csv")
    fields = ["query_id", "drugs", "proteins", "truth", "pAffinity", "qualifier"]
    with np.load(HERE / "predictions.npz", allow_pickle=False) as data:
        for split in names:
            folder = out / split
            folder.mkdir()
            scores[scores.split == split].to_csv(folder / "scores.csv", index=False)
            q.loc[q[split] == "train", fields].to_csv(
                folder / "train_reference.csv", index=False
            )
            for model in MODELS:
                (folder / model).mkdir()
                for role in ("cal", "test"):
                    frame = q.loc[q[split] == role, fields].copy()
                    p, margin = data[f"{split}/{model}/{role}"]
                    frame.assign(
                        prob_0=1 - p,
                        prob_1=p,
                        log_odds=margin,
                        y_pred=(p >= 0.5).astype(int),
                    ).to_csv(folder / model / f"{role}_predictions.csv", index=False)
    verify(q, out, names)
    package(out, names)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--bundle", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    restore(args.bundle, args.out)
