import argparse
import subprocess
from pathlib import Path
import pandas as pd
from prepare import bundle
from encode import encode
from experiment import features, run


def custom(args):
    frames = []
    for role, path in [("train", args.train), ("cal", args.cal), ("test", args.test)]:
        if not path:
            continue
        q = pd.read_csv(
            path,
            dtype={"query_id": str, "sequence": str, "smiles": str},
            keep_default_na=False,
            na_values={"ph": [""], "temp_c": [""]},
            sep="\t" if path.suffix == ".tsv" else ",",
        )
        if not {"smiles", "sequence", "query_id", "truth"} <= set(q):
            raise ValueError("Expected query_id, smiles, sequence, truth")
        if not q.truth.isin([0, 1]).all():
            raise ValueError("Expected binary truth")
        for col in ["measurement_type", "organism", "curation_source"]:
            if col not in q:
                q[col] = "unknown"
            q[col] = q[col].fillna("unknown")
        for col in ["temp_c", "ph", "pAffinity", "qualifier"]:
            if col not in q:
                q[col] = float("nan")
        frames.append(q.assign(custom=role))
    q = pd.concat(frames, ignore_index=True)
    if (
        q.query_id.duplicated().any()
        or q.groupby(["smiles", "sequence"]).custom.nunique().max() > 1
    ):
        raise ValueError("Repeated query ID or pair across partitions")
    return q, ["custom"]


def summary(out, names):
    scores = pd.concat([pd.read_csv(out / s / "scores.csv") for s in names])
    scores.to_csv(out / "scores.csv", index=False)
    original = scores.query("probe=='original'").set_index(["split", "model"])
    original.to_csv(out / "summary.csv")
    probes = scores.query("probe!='original'").copy()
    probes["auroc_drop"] = (
        probes.set_index(["split", "model"]).index.map(original.auroc) - probes.auroc
    )
    probes.groupby(["split", "model", "probe"])[["auroc_drop", "delta_p"]].agg(
        ["mean", "std"]
    ).to_csv(out / "probes.csv")
    print(original.drop(columns=["probe", "seed", "delta_p"]).round(4).to_string())


def main():
    p = argparse.ArgumentParser()
    for key in ["bundle", "train", "test", "cal"]:
        p.add_argument("--" + key, type=Path)
    p.add_argument("--out", type=Path, default=Path("bundle_results"))
    p.add_argument("--gpus", type=int, default=1)
    a = p.parse_args()
    if a.bundle and not (a.train or a.cal or a.test):
        q, names = bundle(a.bundle)
    elif not a.bundle and a.train and a.test:
        q, names = custom(a)
    else:
        p.error("Use --bundle DATA_ALL or --train PATH --test PATH [--cal PATH]")
    out = a.out.resolve()
    out.mkdir(parents=True)
    encode(q, out, a.gpus)
    if a.bundle and a.gpus == 4:
        q.to_pickle(out / "frame.pkl")
        subprocess.run(
            ["bash", Path(__file__).with_name("parallel.sh"), out],
            check=True,
            cwd=Path(__file__).parent,
        )
    else:
        base = features(q, out)
        for split in names:
            run(q, out, split, base, "cuda")
    from verify import verify

    verify(q, out, names)
    summary(out, names)
    from handoff import package

    package(out, names)


if __name__ == "__main__":
    main()
