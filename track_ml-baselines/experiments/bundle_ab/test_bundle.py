from types import SimpleNamespace
import numpy as np
import pandas as pd
from experiment import run, metrics
from main import custom, summary
from verify import verify


def test_metrics():
    m = metrics(np.array([0, 1]), np.array([0.1, 0.9]))
    assert np.isclose(m["ece"], 0.1) and np.isclose(m["brier"], 0.01)


def test_pipeline(tmp_path):
    rng = np.random.default_rng(42)
    args = SimpleNamespace()
    for i, role in enumerate(["train", "cal", "test"]):
        path = tmp_path / f"{role}.csv"
        ids = np.arange(20) + 20 * i
        pd.DataFrame(
            dict(
                query_id=ids,
                truth=ids % 2,
                smiles=["C" * (j + 1) for j in ids],
                sequence="A",
            )
        ).to_csv(path, index=False)
        setattr(args, role, path)
    q, names = custom(args)
    q["drugs"] = np.arange(len(q))
    q["proteins"] = 0
    q[["smiles"]].to_csv(tmp_path / "drugs.csv", index=False)
    q[["sequence"]].iloc[:1].to_csv(tmp_path / "proteins.csv", index=False)
    run(
        q,
        tmp_path,
        "custom",
        {k: rng.normal(size=(len(q), 2)) for k in ("drug", "protein")},
        "cpu",
        rounds=2,
    )
    verify(q, tmp_path, names)
    summary(tmp_path, names)
