"""Export compact report inputs without raw predictions or training-pair tables."""

import argparse
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd


def summarize(source, output):
    source, output = Path(source), Path(output)
    output.mkdir(parents=True, exist_ok=True)
    names = [
        "metrics.csv",
        "split_summary.csv",
        "overlap.csv",
        "selected.csv",
        "tuning.csv",
        "volume.csv",
        "volume_decisions.csv",
        "training_curves.csv",
        "conditions.json",
    ]
    for name in names:
        if source.resolve() != output.resolve():
            shutil.copy2(source / name, output / name)
    scores = pd.read_csv(source / "metrics.csv")
    top = []
    test_sets = [
        "Testset1",
        "Testset2",
        "Native Ours",
        "Native Genesis",
        "Native Combined",
    ]
    for test in test_sets:
        for model in ["Ours", "Genesis matched", "Genesis full", "Combined"]:
            pred = pd.read_parquet(
                source
                / "classification"
                / model
                / f"{test.replace(' ', '_')}_predictions.parquet"
            )
            k = max(1, int(np.ceil(0.01 * len(pred))))
            cutoff = pred.prediction.nlargest(k).iloc[-1]
            above, tied = (
                pred[pred.prediction.gt(cutoff)],
                pred[pred.prediction.eq(cutoff)],
            )
            precision = (above.y.sum() + (k - len(above)) * tied.y.mean()) / k
            top.append(
                dict(
                    task="classification",
                    test_set=test,
                    model=model,
                    top_n=k,
                    precision_at_1pct=precision,
                    enrichment_at_1pct=precision / pred.y.mean(),
                )
            )
    scores = scores[scores.test_set.isin(test_sets)].merge(
        pd.DataFrame(top),
        on=["task", "test_set", "model"],
        how="left",
        validate="one_to_one",
    )
    scores.to_csv(output / "report_scores.csv", index=False)
    agreement = pd.read_parquet(source / "label_agreement_train.parquet")
    cls = agreement[agreement.task.eq("classification")].assign(
        disagrees=lambda d: d.delta.ne(0)
    )
    reg = agreement[agreement.task.eq("regression")].assign(
        abs_delta=lambda d: d.delta.abs(), over_one=lambda d: d.delta.abs().gt(1)
    )
    cls.groupby("endpoint").agg(
        pairs=("delta", "size"), disagreement=("disagrees", "mean")
    ).to_csv(output / "agreement_classification.csv")
    reg.groupby("endpoint").agg(
        pairs=("delta", "size"),
        mean_ours_minus_genesis=("delta", "mean"),
        median_abs_delta=("abs_delta", "median"),
        over_1_px=("over_one", "mean"),
    ).to_csv(output / "agreement_regression.csv")
    targets = reg.groupby("seq_key").agg(
        pairs=("delta", "size"), over_1_px=("over_one", "mean")
    )
    targets[targets.pairs.ge(20)].nlargest(10, "over_1_px").to_csv(
        output / "agreement_targets.csv"
    )
    bins = np.linspace(-4, 4, 81)
    hist = []
    for endpoint, group in reg.groupby("endpoint"):
        density, edges = np.histogram(group.delta, bins=bins, density=True)
        hist.extend(
            dict(endpoint=endpoint, left=left, right=right, density=value)
            for left, right, value in zip(edges[:-1], edges[1:], density)
        )
    pd.DataFrame(hist).to_csv(output / "agreement_histogram.csv", index=False)
    (output / "snapshot.json").write_text(
        json.dumps(
            {
                "description": "Aggregated saved run; no new training",
                "raw_predictions_included": False,
                "source_files": names,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summarize(args.source, args.output)
