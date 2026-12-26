"""Check prediction exports against the source partitions before handoff."""

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score


def verify(q, out, names):
    drugs = pd.read_csv(out / "drugs.csv", keep_default_na=False)
    proteins = pd.read_csv(out / "proteins.csv", keep_default_na=False)
    for split in names:
        folder = out / split
        scores = pd.read_csv(folder / "scores.csv")
        assert len(scores) == 24 and scores.probe.eq("original").sum() == 3
        for role in ("train", "cal", "test"):
            ref = q.loc[q[split] == role]
            if not len(ref):
                continue
            for model in (
                [""] if role == "train" else ["baseline", "metadata_only", "combined"]
            ):
                path = (
                    folder
                    / model
                    / (role + ("_predictions.csv" if model else "_reference.csv"))
                )
                pred = pd.read_csv(
                    path,
                    dtype={"query_id": str, "pAffinity": str},
                    keep_default_na=False,
                )
                assert np.array_equal(ref.query_id.astype(str), pred.query_id), path
                assert np.array_equal(ref.truth, pred.truth), path
                assert np.array_equal(
                    ref.smiles, drugs.smiles.to_numpy()[pred.drugs]
                ), path
                assert np.array_equal(
                    ref.sequence, proteins.sequence.to_numpy()[pred.proteins]
                ), path
                if model:
                    assert pred.prob_1.between(0, 1).all(), path
                    np.testing.assert_allclose(pred.prob_0 + pred.prob_1, 1, atol=1e-6)
                    np.testing.assert_allclose(
                        1 / (1 + np.exp(-pred.log_odds)), pred.prob_1, atol=1e-6
                    )
                    if role == "test":
                        value = scores.loc[
                            (scores.model == model) & (scores.probe == "original"),
                            "auroc",
                        ].item()
                        assert (
                            abs(value - roc_auc_score(pred.truth, pred.prob_1)) < 1e-6
                        ), path
        print(split, "verified")
