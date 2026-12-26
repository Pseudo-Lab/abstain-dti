import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn import metrics as sk
from sklearn.preprocessing import OneHotEncoder
import pickle


def metrics(y, p):
    h = p >= 0.5
    bins = np.minimum((p * 10).astype(int), 9)
    return dict(
        auroc=sk.roc_auc_score(y, p),
        auprc=sk.average_precision_score(y, p),
        accuracy=sk.accuracy_score(y, h),
        f1=sk.f1_score(y, h, zero_division=0),
        mcc=sk.matthews_corrcoef(y, h),
        brier=sk.brier_score_loss(y, p),
        nll=sk.log_loss(y, p, labels=[0, 1]),
        ece=sum(abs((y - p)[bins == i].sum()) for i in range(10)) / len(y),
    )


def features(q, out):
    for name, col in [("drugs", "smiles"), ("proteins", "sequence")]:
        lookup = pd.read_csv(out / f"{name}.csv", keep_default_na=False)[col]
        q[name] = pd.Index(lookup).get_indexer(q[col])
        if q[name].min() < 0:
            raise ValueError("stale cache")
    return {
        "drug": np.load(out / "drug.npy", mmap_mode="r")[q.drugs],
        "protein": np.load(out / "cache/esmc600m/protein_embeddings.npy")[q.proteins],
    }


def run(q, out, split, base, device, rounds=500):
    dest = out / split
    dest.mkdir(exist_ok=True)
    train, cal, test = [np.flatnonzero(q[split] == s) for s in ("train", "cal", "test")]
    y = q.truth.to_numpy(dtype=int)
    ids = ["query_id", "drugs", "proteins", "truth", "pAffinity", "qualifier"]
    q.iloc[train][ids].to_csv(dest / "train_reference.csv", index=False)
    cols = ["measurement_type", "organism", "curation_source"]
    enc = OneHotEncoder(
        handle_unknown="ignore",
        min_frequency=100,
        sparse_output=False,
        dtype=np.float32,
    )
    enc.fit(q.iloc[train][cols])
    with open(dest / "encoder.pkl", "wb") as f:
        pickle.dump(enc, f)
    meta = np.column_stack([enc.transform(q[cols]), q[["ph", "temp_c"]].values]).astype(
        "f"
    )
    if device == "cuda":
        import cupy as cp

        if not cp.cuda.runtime.getDeviceCount():
            raise RuntimeError("No CUDA device")
        base = {k: cp.asarray(v) for k, v in base.items()}
        meta = cp.asarray(meta)
    xp = cp if device == "cuda" else np
    rows = []
    for name, blocks in [
        ("baseline", base),
        ("metadata_only", {"meta": meta}),
        ("combined", dict(**base, meta=meta)),
    ]:
        folder = dest / name
        folder.mkdir(exist_ok=True)
        print(split, name, len(train), len(test), flush=True)

        def matrix(idx, shuffle=None, seed=42):
            rng = np.random.default_rng(seed)
            return xp.concatenate(
                [
                    v[rng.permutation(idx) if shuffle in (k, "all") else idx]
                    for k, v in blocks.items()
                ],
                axis=1,
            )

        params = dict(
            objective="binary:logistic",
            tree_method="hist",
            device=device,
            max_depth=6,
            eta=0.1,
            max_bin=256,
            seed=42,
            nthread=4,
        )
        dm = xgb.QuantileDMatrix(matrix(train), label=y[train], nthread=4)
        model = xgb.train(params, dm, num_boost_round=rounds)
        del dm
        model.save_model(folder / "model.ubj")

        def predict(x, **kwargs):
            value = model.inplace_predict(x, **kwargs)
            return value.get() if device == "cuda" else value

        for role, idx in [("cal", cal), ("test", test)]:
            if not len(idx):
                continue
            x = matrix(idx)
            p = predict(x)
            logits = predict(x, predict_type="margin")
            q.iloc[idx][ids].assign(
                prob_0=1 - p, prob_1=p, log_odds=logits, y_pred=(p >= 0.5).astype(int)
            ).to_csv(folder / f"{role}_predictions.csv", index=False)
            del x

        def record(probe, seed, pred):
            rows.append(
                dict(
                    split=split,
                    model=name,
                    probe=probe,
                    seed=seed,
                    n_train=len(train),
                    n_cal=len(cal),
                    n_test=len(test),
                    delta_p=np.abs(pred - p).mean(),
                    **metrics(y[test], pred),
                )
            )

        record("original", 42, p)
        if name != "metadata_only":
            for probe in [*blocks, "all"]:
                for seed in (42, 43, 44):
                    record(probe, seed, predict(matrix(test, probe, seed)))
        pd.DataFrame(rows).to_csv(dest / "scores.csv", index=False)
    return rows


if __name__ == "__main__":
    import sys
    from pathlib import Path

    out = Path(sys.argv[1])
    q = pd.read_pickle(out / "frame.pkl")
    base = features(q, out)
    for split in sys.argv[2:]:
        run(q, out, split, base, "cuda")
