"""Independent seed/head worker consuming shared frozen feature arrays."""

import argparse, json, time
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.stats import pearsonr, spearmanr
from sklearn.metrics import (
    average_precision_score,
    roc_auc_score,
    mean_squared_error,
    mean_absolute_error,
)


def split_indices(frame, seed):
    """TDC DTI-DG group split: reset the RNG for each patent year, 20% holdout."""
    tr, va = [], []
    source = frame[frame.part.eq("train_val")]
    for year in source.Year.unique():
        group = source[source.Year.eq(year)]
        mask = np.random.RandomState(seed).rand(len(group)) < 0.8
        tr.extend(group.index[mask])
        va.extend(group.index[~mask])
    groups = [
        np.asarray(tr),
        np.asarray(va),
        frame.index[frame.part.eq("test")].to_numpy(),
    ]
    if "included" in frame:
        groups = [
            ids[frame.loc[ids, "included"].to_numpy(dtype=bool)] for ids in groups
        ]
    if any(len(ids) == 0 for ids in groups):
        raise ValueError("An empty split remains after filtering")
    return tuple(groups)


def score(y, pred, cutoff=6.0):
    active = y >= cutoff
    fraction = float(active.mean())
    both = 0 < fraction < 1
    k = max(1, int(np.ceil(0.01 * len(y))))
    boundary = np.partition(pred, len(pred) - k)[len(pred) - k]
    above, tied = pred > boundary, pred == boundary
    precision = float(
        (active[above].sum() + (k - above.sum()) * active[tied].mean()) / k
    )
    ap = float(average_precision_score(active, pred)) if both else np.nan
    varying = len(y) > 1 and np.std(pred) > 1e-12 and np.std(y) > 1e-12
    return {
        "PCC": float(pearsonr(y, pred).statistic) if varying else np.nan,
        "Spearman": float(spearmanr(y, pred).statistic) if varying else np.nan,
        "RMSE": float(np.sqrt(mean_squared_error(y, pred))),
        "MAE": float(mean_absolute_error(y, pred)),
        "AUROC": float(roc_auc_score(active, pred)) if both else np.nan,
        "AUPRC": ap,
        "EP@1%": precision,
        "EF@1%": precision / fraction if both else np.nan,
        "AUPRC_N": (ap - fraction) / (1 - fraction) if both else np.nan,
        "active_fraction": fraction,
        "n": len(y),
    }


def run(job):
    import torch
    from models import train_head, predict

    root = Path(job["root"])
    config = json.loads((root / "config.json").read_text())
    frame = pd.read_parquet(root / "pairs.parquet")
    drug = np.load(root / f"{job['representation']}.npy", mmap_mode="r")
    protein = np.load(root / "protein.npy", mmap_mode="r")
    rows = []
    for seed in job["seeds"]:
        ids = split_indices(frame, seed)
        values = []
        for index in ids:
            subset = frame.loc[index]
            d = np.asarray(drug[subset.drug_index], dtype=np.float32)
            p = np.asarray(protein[subset.protein_index], dtype=np.float32)
            values.append([d, p, subset.pIC50.to_numpy(dtype=np.float32)])
        d_mean = values[0][0].mean(0)
        d_std = values[0][0].std(0).clip(min=1e-5)
        p_mean = values[0][1].mean(0)
        p_std = values[0][1].std(0).clip(min=1e-5)
        if job["representation"] == "ecfp4":
            d_mean = np.zeros(drug.shape[1])
            d_std = np.ones(drug.shape[1])
        for value in values:
            value[0] = np.clip((value[0] - d_mean) / d_std, -10, 10).astype(np.float32)
            value[1] = np.clip((value[1] - p_mean) / p_std, -10, 10).astype(np.float32)
        for head in job["heads"]:
            out = root / job["representation"] / f"seed_{seed}"
            out.mkdir(parents=True, exist_ok=True)
            start = time.perf_counter()
            if head == "lightgbm":
                from flaml import AutoML
                import joblib

                x = [np.concatenate([d, p], axis=1) for d, p, y in values]
                model = AutoML()
                model.fit(
                    X_train=x[0],
                    y_train=values[0][2],
                    X_val=x[1],
                    y_val=values[1][2],
                    task="regression",
                    metric="mse",
                    estimator_list=["lgbm"],
                    eval_method="holdout",
                    time_budget=config["automl_seconds"],
                    seed=seed,
                    n_jobs=job["cpu_jobs"],
                    verbose=0,
                    custom_hp={
                        "lgbm": {
                            "device_type": {"domain": "gpu"},
                            "gpu_platform_id": {"domain": job["opencl"]["platform"]},
                            "gpu_device_id": {"domain": job["opencl"]["device"]},
                            "log_max_bin": {"domain": 8},
                        }
                    }
                    if "opencl" in job
                    else None,
                )
                predictions = [model.predict(x[i]) for i in [1, 2]]
                joblib.dump(model, out / f"{head}.joblib")
                del x
            else:
                device = (
                    torch.device("cuda:0")
                    if torch.cuda.is_available()
                    else torch.device("cpu")
                )
                model, mean, std, history = train_head(
                    head, values[0], values[1], seed, device, config["epochs"]
                )
                predictions = [
                    predict(model, values[i][0], values[i][1], device, mean, std)
                    for i in [1, 2]
                ]
                torch.save(
                    {
                        "state_dict": model.cpu().state_dict(),
                        "drug_mean": d_mean,
                        "drug_std": d_std,
                        "protein_mean": p_mean,
                        "protein_std": p_std,
                        "y_mean": mean,
                        "y_std": std,
                        "drug_dim": drug.shape[1],
                        "protein_dim": protein.shape[1],
                        "target": "pIC50",
                    },
                    out / f"{head}.pt",
                )
                pd.DataFrame(history).to_csv(out / f"{head}_history.csv", index=False)
            for split, index, pred in zip(["valid", "test"], ids[1:], predictions):
                truth = frame.loc[index, "pIC50"].to_numpy()
                pred = np.asarray(pred, dtype=float)
                if not np.isfinite(pred).all():
                    raise ValueError("Nonfinite prediction")
                rows.append(
                    {
                        "representation": job["representation"],
                        "seed": seed,
                        "head": head,
                        "split": split,
                        "training_seconds": time.perf_counter() - start,
                        **score(truth, pred),
                    }
                )
                frame.loc[index, ["row_id", "part", "pIC50", "Y_original"]].assign(
                    prediction=pred
                ).to_parquet(out / f"{head}_{split}.parquet", index=False)
            del model
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
    pd.DataFrame(rows).to_csv(job["metrics"], index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("job", type=Path)
    args = parser.parse_args()
    run(json.loads(args.job.read_text()))
