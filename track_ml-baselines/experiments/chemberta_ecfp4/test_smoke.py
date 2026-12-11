"""CPU-only correctness checks; does not download data or load encoders."""

import json
import tempfile
import unittest
from pathlib import Path
import numpy as np
import pandas as pd
import torch
from train import split_indices, score, run


class ComparisonSmokeTest(unittest.TestCase):
    def test_split_and_ranking(self):
        frame = pd.DataFrame(
            {
                "part": ["train_val"] * 100 + ["test"] * 20,
                "Year": [2017] * 50 + [2018] * 50 + [2019] * 20,
                "included": [True] * 120,
            }
        )
        frame.loc[1, "included"] = False
        for seed in [42, 43, 44]:
            train, valid, test = split_indices(frame, seed)
            self.assertFalse(set(train) & set(valid))
            self.assertEqual(len(train) + len(valid), 99)
            self.assertEqual(test.tolist(), list(range(100, 120)))
            self.assertNotIn(1, train)
            self.assertNotIn(1, valid)
        y = np.array([4.0, 5.0, 7.0, 8.0])
        self.assertEqual(score(y, y)["AUPRC"], 1.0)
        self.assertEqual(score(y, y)["AUROC"], 1.0)
        self.assertEqual(score(y, np.zeros(4))["EF@1%"], 1.0)

    def test_worker_roundtrip(self):
        torch.set_num_threads(1)
        rng = np.random.default_rng(42)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "config.json").write_text(
                json.dumps({"epochs": 1, "automl_seconds": 1})
            )
            frame = pd.DataFrame(
                {
                    "part": ["train_val"] * 100 + ["test"] * 20,
                    "Year": [2018] * 100 + [2019] * 20,
                    "included": [True] * 120,
                    "drug_index": np.arange(120) % 32,
                    "protein_index": np.arange(120) % 5,
                    "pIC50": np.tile(np.linspace(4.0, 8.0, 20), 6),
                    "Y_original": 0.0,
                    "row_id": np.arange(120),
                }
            )
            frame.to_parquet(root / "pairs.parquet", index=False)
            np.save(
                root / "ecfp4.npy", rng.integers(0, 2, size=(32, 2048), dtype=np.uint8)
            )
            np.save(root / "protein.npy", rng.normal(size=(5, 6)).astype("float16"))
            metrics = root / "metrics.csv"
            run(
                {
                    "root": str(root),
                    "representation": "ecfp4",
                    "seeds": [42],
                    "heads": ["lightgbm", "two_tower", "fusion"],
                    "cpu_jobs": 1,
                    "metrics": str(metrics),
                }
            )
            result = pd.read_csv(metrics)
            self.assertEqual(len(result), 6)
            for head in ["lightgbm", "two_tower", "fusion"]:
                pred = pd.read_parquet(root / "ecfp4/seed_42" / f"{head}_test.parquet")
                self.assertEqual(len(pred), 20)
                self.assertTrue(np.isfinite(pred.prediction).all())


if __name__ == "__main__":
    unittest.main()
