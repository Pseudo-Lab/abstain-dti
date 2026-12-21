"""Audit cold-drug leakage and evaluate double-cold models on two shared test sets."""

import argparse
import gc
from pathlib import Path

import numpy as np
import pandas as pd

import dti_xgb_runtime as rt
from esmc_features import normalized_sequence

TASKS = ("classification", "regression")
SOURCES = {"Ours": "agent", "Genesis": "genesis", "Combined": "combined"}
SEED = 42


def test_sets(ours, genesis, task):
    keys = ["pair_id", "endpoint", "feature_row"]
    both = ours[keys + ["y"]].merge(
        genesis[keys + ["y"]],
        on=keys,
        suffixes=("_ours", "_genesis"),
        validate="one_to_one",
    )
    shared = both.copy()
    if task == "classification":
        shared = shared[shared.y_ours.eq(shared.y_genesis)].copy()
    shared["y"] = (shared.y_ours + shared.y_genesis) / 2
    unique = pd.concat(
        [
            ours.loc[~ours.pair_id.isin(genesis.pair_id), keys + ["y"]].assign(
                source="Ours only"
            ),
            genesis.loc[~genesis.pair_id.isin(ours.pair_id), keys + ["y"]].assign(
                source="Genesis only"
            ),
        ]
    )
    # For shared pairs with discordant endpoints, the union retains the Kd row.
    different_endpoint = pd.concat(
        [
            ours.loc[
                ours.pair_id.isin(genesis.pair_id) & ~ours.pair_id.isin(both.pair_id)
            ],
            genesis.loc[
                genesis.pair_id.isin(ours.pair_id) & ~genesis.pair_id.isin(both.pair_id)
            ],
        ]
    )
    preferred = different_endpoint[different_endpoint.endpoint.eq("Kd")][keys + ["y"]]
    union = pd.concat(
        [
            unique,
            preferred.assign(source="Shared, different endpoint"),
            shared.assign(source="Shared, same endpoint"),
        ],
        ignore_index=True,
    )
    assert union.pair_id.is_unique and shared.pair_id.is_unique
    return {
        "Testset1": union.sort_values("feature_row"),
        "Testset2": shared.sort_values("feature_row"),
    }, {
        "shared_same_endpoint": len(both),
        "shared_different_endpoint": len(preferred),
        "excluded_label_disagreement": len(both) - len(shared),
    }


def audit_overlap(train, test, registry):
    left = registry.loc[train.feature_row]
    right = registry.loc[test.feature_row]
    drugs = set(left.mol_key)
    proteins = set(left.normalized_seq)
    pairs = set(zip(left.mol_key, left.normalized_seq))
    shared_pairs = right[["mol_key", "normalized_seq"]].apply(tuple, axis=1).isin(pairs)
    return {
        "test_rows": len(right),
        "drug_overlap": len(drugs.intersection(right.mol_key)),
        "protein_overlap": len(proteins.intersection(right.normalized_seq)),
        "pair_overlap_rows": int(shared_pairs.sum()),
        "rows_with_seen_protein": int(right.normalized_seq.isin(proteins).sum()),
    }


PARTS = ("train", "val", "cal", "test")
ROUNDS = (250, 500, 750)
SIZE_SEEDS = (42, 43, 44)
MARGINS = {"classification": 0.01, "regression": 0.02}


def axis_split(values, train=0.70, val=0.10, cal=0.10):
    order = np.random.default_rng(SEED).permutation(sorted(set(values)))
    boundaries = [
        int(len(order) * fraction)
        for fraction in (train, train + val, train + val + cal)
    ]
    return {
        value: part
        for part, chunk in zip(PARTS, np.split(order, boundaries))
        for value in chunk
    }


def prepare(run_root, output):
    prepared = run_root / "prepared"
    registry = pd.read_parquet(prepared / "registry.parquet").set_index("feature_row")
    proteins = (
        pd.read_parquet(prepared / "proteins.parquet").set_index("seq_key").sequence
    )
    registry["seq"] = registry.seq_key.map(proteins)
    registry["normalized_seq"] = registry.seq.map(normalized_sequence)
    drug_parts = axis_split(registry.mol_key)
    protein_parts = axis_split(registry.normalized_seq)
    drug_labels = registry.mol_key.map(drug_parts)
    protein_labels = registry.normalized_seq.map(protein_parts)
    registry["split"] = drug_labels.where(drug_labels.eq(protein_labels), "excluded")
    registry[["mol_key", "seq_key", "split"]].to_parquet(
        output / "split_assignments.parquet"
    )
    split_rows = []
    experiments = {}
    for task in TASKS:
        frames = {}
        for model, source in SOURCES.items():
            cohort = pd.read_parquet(prepared / f"{task}_{source}.parquet")
            cohort["split"] = cohort.feature_row.map(registry.split)
            frames[model] = cohort
            for part, group in cohort.groupby("split"):
                identities = registry.loc[group.feature_row]
                split_rows.append(
                    {
                        "task": task,
                        "model": model,
                        "split": part,
                        "rows": len(group),
                        "drugs": identities.mol_key.nunique(),
                        "proteins": identities.normalized_seq.nunique(),
                    }
                )
        training = {
            name: frame[frame.split.eq("train")] for name, frame in frames.items()
        }
        evaluations = {}
        for part in PARTS[1:]:
            ours, genesis = (
                frames[name][frames[name].split.eq(part)]
                for name in ("Ours", "Genesis")
            )
            evaluations[part], _ = test_sets(ours, genesis, task)
            for label, frame in evaluations[part].items():
                assert len(frame) >= 4 and (
                    task != "classification" or frame.y.nunique() == 2
                )
                frame.to_parquet(output / f"{task}_{part}_{label}.parquet", index=False)
        experiments[task] = training, evaluations
    overlap = []
    for left_index, left in enumerate(PARTS):
        left_frame = registry[registry.split.eq(left)]
        for right in PARTS[left_index + 1 :]:
            right_frame = registry[registry.split.eq(right)]
            counts = audit_overlap(
                left_frame.reset_index(), right_frame.reset_index(), registry
            )
            assert (
                counts["drug_overlap"]
                == counts["protein_overlap"]
                == counts["pair_overlap_rows"]
                == 0
            )
            overlap.append({"left": left, "right": right, **counts})
    pd.DataFrame(split_rows).to_csv(output / "split_summary.csv", index=False)
    pd.DataFrame(overlap).to_csv(output / "overlap.csv", index=False)
    return registry, experiments


def sample(frame, rows, seed):
    if rows >= len(frame):
        return frame
    return frame.sample(n=rows, random_state=seed).sort_values("feature_row")


def point_losses(task, y, pred):
    if task == "classification":
        pred = np.clip(pred.astype(float), 1e-7, 1 - 1e-7)
        return -(y * np.log(pred) + (1 - y) * np.log1p(-pred))
    return (y - pred) ** 2


def endpoint_score(task, losses):
    means = losses.mean(axis=-1)
    return means if task == "classification" else np.sqrt(means)


def volume_decision(task, y, full_pred, matched_predictions, drugs):
    """Paired drug bootstrap of full-minus-matched validation loss."""
    full = point_losses(task, y, full_pred)
    matched = np.array([point_losses(task, y, pred) for pred in matched_predictions])
    indices, groups = pd.factorize(drugs)
    n = np.bincount(indices)
    sums = np.stack(
        [np.bincount(indices, weights=row) for row in np.vstack([full, matched])]
    )
    rng = np.random.default_rng(SEED)
    boot = []
    for _ in range(1000):
        ids = rng.integers(0, len(groups), len(groups))
        means = sums[:, ids].sum(axis=1) / n[ids].sum()
        scores = means if task == "classification" else np.sqrt(means)
        boot.append(scores[0] - scores[1:].mean())
    lower, upper = np.quantile(boot, [0.025, 0.975])
    margin = MARGINS[task]
    if lower >= -margin and upper <= margin:
        status = "equivalent"
    elif upper < -margin or lower > margin:
        status = "material_effect"
    else:
        status = "inconclusive"
    return {
        "task": task,
        "delta_full_minus_matched": float(
            endpoint_score(task, full) - endpoint_score(task, matched).mean()
        ),
        "ci_low": float(lower),
        "ci_high": float(upper),
        "equivalence_margin": margin,
        "status": status,
    }


class GPUFit:
    def __init__(self, client, cfg, feature_path):
        from xgboost import dask as dxgb

        self.client, self.cfg, self.feature_path, self.dxgb = (
            client,
            cfg,
            feature_path,
            dxgb,
        )

    def matrix(self, frame):
        from distributed import wait

        x, y = rt.dask_xy(frame, self.feature_path, self.cfg, True)
        x, y = self.client.persist([x, y])
        wait([x, y])
        return x, y

    def train(self, task, frame, depth, eta, rounds, seed=SEED):
        x, y = self.matrix(frame.sort_values("feature_row"))
        matrix = self.dxgb.DaskQuantileDMatrix(self.client, x, y, max_bin=256)
        assert len(matrix.worker_map) == 4
        result = self.dxgb.train(
            self.client,
            {
                "objective": "binary:logistic"
                if task == "classification"
                else "reg:squarederror",
                "eval_metric": "logloss" if task == "classification" else "rmse",
                "tree_method": "hist",
                "device": "cuda",
                "max_depth": depth,
                "eta": eta,
                "max_bin": 256,
                "seed": seed,
                "nthread": 2,
            },
            matrix,
            num_boost_round=rounds,
            evals=[(matrix, "train")],
            verbose_eval=False,
        )
        del matrix, x, y
        gc.collect()
        return result

    def predict(self, fit, x, rounds=0):
        result = self.dxgb.inplace_predict(
            self.client, fit["booster"], x, iteration_range=(0, rounds)
        ).compute()
        return rt._as_numpy(result).reshape(-1)


def tune(gpu, task, model, train, val, x_val, rows):
    configs = []
    for depth in (4, 6):
        for eta in (0.05, 0.1):
            print(f"Tuning {task}/{model} depth={depth} eta={eta}", flush=True)
            fit = gpu.train(task, train, depth, eta, max(ROUNDS))
            for rounds in ROUNDS:
                pred = gpu.predict(fit, x_val, rounds)
                score = float(
                    endpoint_score(task, point_losses(task, val.y.to_numpy(), pred))
                )
                result = {
                    "task": task,
                    "model": model,
                    "depth": depth,
                    "eta": eta,
                    "rounds": rounds,
                    "val_loss": score,
                    "train_rows": len(train),
                }
                configs.append(result)
                rows.append(result)
    return min(configs, key=lambda item: item["val_loss"])


def _search_volume(gpu, task, genesis, val, x_val, registry, baseline, config, rows):
    predictions = {}
    sizes = {min(len(genesis), int(baseline * factor)) for factor in (0.5, 1, 1.5, 2)}
    sizes.update((min(baseline, len(genesis)), len(genesis)))
    for count in sorted(sizes):
        predictions[count] = []
        seeds = (SEED,) if count == len(genesis) else SIZE_SEEDS
        for seed in seeds:
            print(f"Volume {task}/Genesis n={count} seed={seed}", flush=True)
            fit = gpu.train(
                task,
                sample(genesis, count, seed),
                config["depth"],
                config["eta"],
                config["rounds"],
                seed=SEED,
            )
            pred = gpu.predict(fit, x_val)
            predictions[count].append(pred)
            rows.append(
                {
                    "task": task,
                    "model": "Genesis",
                    "train_rows": count,
                    "sample_seed": seed,
                    "val_loss": float(
                        endpoint_score(task, point_losses(task, val.y.to_numpy(), pred))
                    ),
                }
            )
    return volume_decision(
        task,
        val.y.to_numpy(),
        predictions[len(genesis)][0],
        predictions[min(baseline, len(genesis))],
        registry.loc[val.feature_row, "mol_key"],
    )


def final_model(gpu, task, name, train, config, sets, registry, output, scores, curves):
    print(f"Final {task}/{name}: {len(train)} train rows", flush=True)
    fit = gpu.train(task, train, config["depth"], config["eta"], config["rounds"])
    folder = output / task / name
    folder.mkdir(parents=True, exist_ok=True)
    fit["booster"].save_model(folder / "model.ubj")
    for metric, loss in fit["history"]["train"].items():
        curves.extend(
            {"task": task, "model": name, "round": i, "metric": metric, "loss": val}
            for i, val in enumerate(loss, 1)
        )
    cal = sets["cal"]["Testset1"]
    x_cal, _ = gpu.matrix(cal)
    cal_delivery = rt._delivery_frame(
        cal.join(registry[["mol_key", "seq_key"]], on="feature_row"),
        registry.drop_duplicates("seq_key").set_index("seq_key").seq,
        gpu.predict(fit, x_cal),
        "cal",
    )
    del x_cal
    for label, test in sets["test"].items():
        x_test, _ = gpu.matrix(test)
        pred = gpu.predict(fit, x_test)
        del x_test
        scores.append(
            {
                "task": task,
                "model": name,
                "test_set": label,
                "train_rows": len(train),
                **rt.metrics(task, test.y.to_numpy(), pred),
            }
        )
        for source, indices in (
            test.groupby("source").indices.items() if "source" in test else ()
        ):
            scores.append(
                {
                    "task": task,
                    "model": name,
                    "test_set": f"{label} / {source}",
                    "train_rows": len(train),
                    **rt.metrics(task, test.y.to_numpy()[indices], pred[indices]),
                }
            )
        if label == "Testset2" and task == "regression":
            for source in ("ours", "genesis"):
                scores.append(
                    {
                        "task": task,
                        "model": name,
                        "test_set": f"{label} / {source} GT",
                        "train_rows": len(train),
                        **rt.metrics(task, test[f"y_{source}"].to_numpy(), pred),
                    }
                )
        test.assign(prediction=pred).to_parquet(
            folder / f"{label}_predictions.parquet", index=False
        )
        delivery = rt._delivery_frame(
            test.join(registry[["mol_key", "seq_key"]], on="feature_row"),
            registry.drop_duplicates("seq_key").set_index("seq_key").seq,
            pred,
            "test",
        )
        pd.concat([cal_delivery, delivery]).to_csv(
            folder / f"{label}_cal_test.csv", index=False
        )


def run(args):
    from dask_cuda import LocalCUDACluster
    from distributed import Client

    args.output.mkdir(parents=True, exist_ok=True)
    registry, experiments = prepare(args.run_root, args.output)
    rt.json_dump(
        {
            "seed": SEED,
            "size_seeds": SIZE_SEEDS,
            "part_fractions_per_axis": [0.70, 0.10, 0.10, 0.10],
            "equivalence_margins": MARGINS,
            "rounds_grid": ROUNDS,
            "selection_metric": {"classification": "logloss", "regression": "rmse"},
        },
        args.output / "conditions.json",
    )
    if args.audit_only:
        return
    cfg = rt.Config(root=str(args.output)).validate()
    rt.gpu_preflight(cfg)
    tune_rows, size_rows, decisions, selected, scores, curves = [], [], [], [], [], []
    with LocalCUDACluster(
        n_workers=4,
        threads_per_worker=2,
        protocol="tcp",
        device_memory_limit=0.8,
        local_directory=str(args.output / "cache"),
    ) as cluster:
        with Client(cluster) as client:
            client.wait_for_workers(4)
            devices = client.run(rt._worker_gpu_info)
            assert len({str(d["pci_bus_id"]) for d in devices.values()}) == 4
            gpu = GPUFit(client, cfg, args.run_root / "cache/X.npy")
            final = {}
            for task, (training, sets) in experiments.items():
                val = sets["val"]["Testset1"]
                x_val, _ = gpu.matrix(val)
                baseline = len(training["Ours"])
                genesis = training["Genesis"]
                matched = sample(genesis, baseline, SEED)
                genesis_config = tune(
                    gpu, task, "Genesis", matched, val, x_val, tune_rows
                )
                decision = _search_volume(
                    gpu,
                    task,
                    genesis,
                    val,
                    x_val,
                    registry,
                    baseline,
                    genesis_config,
                    size_rows,
                )
                decisions.append(decision)
                final_train = {
                    "Ours": training["Ours"],
                    "Genesis matched": matched,
                    "Genesis full": genesis,
                    "Combined": training["Combined"],
                }
                for row in tune_rows:
                    if row["task"] == task and row["model"] == "Genesis":
                        row["model"] = "Genesis matched"
                config = {}
                for name, train in final_train.items():
                    config[name] = (
                        {**genesis_config, "model": name}
                        if name == "Genesis matched"
                        else tune(gpu, task, name, train, val, x_val, tune_rows)
                    )
                    selected.append({**config[name], "final_train_rows": len(train)})
                final[task] = (final_train, config, sets)
                del x_val
                for filename, rows in (
                    ("tuning", tune_rows),
                    ("volume", size_rows),
                    ("volume_decisions", decisions),
                    ("selected", selected),
                ):
                    pd.DataFrame(rows).to_csv(
                        args.output / f"{filename}.csv", index=False
                    )
            # Both tasks' settings are locked before the first final test prediction.
            for task, (training, config, sets) in final.items():
                for name, train in training.items():
                    final_model(
                        gpu,
                        task,
                        name,
                        train,
                        config[name],
                        sets,
                        registry,
                        args.output,
                        scores,
                        curves,
                    )
                    pd.DataFrame(scores).to_csv(
                        args.output / "metrics.csv", index=False
                    )
                    pd.DataFrame(curves).to_csv(
                        args.output / "training_curves.csv", index=False
                    )


def evaluate_native(run_root, output):
    """Score all saved models on each source's unchanged double-cold test labels."""
    import xgboost as xgb

    assignments = pd.read_parquet(
        output / "split_assignments.parquet", columns=["split"]
    )
    test_ids = assignments.index[assignments.split.eq("test")]
    features = np.load(run_root / "cache/X.npy", mmap_mode="r")
    existing = pd.read_csv(output / "metrics.csv")
    existing = existing[~existing.test_set.str.startswith("Native ")]
    selected = pd.read_csv(output / "selected.csv")
    rows = []
    for task in TASKS:
        models = {}
        for choice in selected[selected.task.eq(task)].itertuples():
            model = xgb.Booster(model_file=output / task / choice.model / "model.ubj")
            model.set_param({"device": "cpu", "nthread": 4})
            models[choice.model] = model, choice.final_train_rows
        for source, disk in SOURCES.items():
            cohort = pd.read_parquet(run_root / "prepared" / f"{task}_{disk}.parquet")
            test = cohort[cohort.feature_row.isin(test_ids)].sort_values("feature_row")
            assert len(test) and test.feature_row.is_unique
            x = np.ascontiguousarray(features[test.feature_row.to_numpy()])
            for name, (model, train_rows) in models.items():
                prediction = model.inplace_predict(x)
                test[["pair_id", "endpoint", "feature_row", "y"]].assign(
                    prediction=prediction
                ).to_parquet(
                    output / task / name / f"Native_{source}_predictions.parquet",
                    index=False,
                )
                rows.append(
                    {
                        "task": task,
                        "model": name,
                        "test_set": f"Native {source}",
                        "train_rows": train_rows,
                        **rt.metrics(task, test.y.to_numpy(), prediction),
                    }
                )
    result = pd.concat([existing, pd.DataFrame(rows)], ignore_index=True)
    temporary = output / "metrics.tmp.csv"
    result.to_csv(temporary, index=False)
    temporary.replace(output / "metrics.csv")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("double_cold_results"))
    parser.add_argument("--audit-only", action="store_true")
    parser.add_argument("--native-only", action="store_true")
    args = parser.parse_args()
    if args.native_only:
        evaluate_native(args.run_root, args.output)
    else:
        run(args)
        if not args.audit_only:
            evaluate_native(args.run_root, args.output)
