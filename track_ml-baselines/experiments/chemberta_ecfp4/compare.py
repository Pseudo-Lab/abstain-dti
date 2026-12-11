"""Frozen ChemBERTa/ECFP4 comparison. GPU workers train; notebook only reads results."""

import argparse, hashlib, json, os, subprocess, sys, time, zipfile
from pathlib import Path
import numpy as np
import pandas as pd

BASE = Path(__file__).absolute().parent
DATA_URL = "https://dataverse.harvard.edu/api/access/datafile/4742443"
REVISIONS = {
    "DeepChem/ChemBERTa-77M-MLM": "ed8a5374f2024ec8da53760af91a33fb8f6a15ff",
    "biohub/ESMC-600M": "5e366569e675ad5ae3512f66bf0b53ffe80ee83e",
}


def load_data(directory):
    directory.mkdir(parents=True, exist_ok=True)
    if not all((directory / f"{part}.csv").exists() for part in ["train_val", "test"]):
        import requests

        archive = directory / "tdc.zip"
        with requests.get(DATA_URL, stream=True, timeout=60) as response:
            response.raise_for_status()
            with archive.open("wb") as handle:
                for chunk in response.iter_content(1024 * 1024):
                    handle.write(chunk)
        with zipfile.ZipFile(archive) as bundle:
            for part in ["train_val", "test"]:
                matches = [
                    name
                    for name in bundle.namelist()
                    if name.endswith(f"/bindingdb_patent/{part}.csv")
                    and "__MACOSX" not in name
                ]
                if len(matches) != 1:
                    raise ValueError(f"Unexpected TDC archive layout: {part}")
                (directory / f"{part}.csv").write_bytes(bundle.read(matches[0]))
        (directory / "source.json").write_text(
            json.dumps(
                {
                    "url": DATA_URL,
                    "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
                },
                indent=2,
            )
        )
    parts = []
    for part in ["train_val", "test"]:
        frame = pd.read_csv(directory / f"{part}.csv")
        if frame[["Drug", "Target", "Y", "Year"]].isna().any().any():
            raise ValueError("Missing dataset values")
        frame["row_id"] = frame.index
        frame["part"] = part
        frame["Y_original"] = frame.Y
        # Current TDC artifact has ln(nM) values; record this explicit interpretation.
        frame["pIC50"] = 9 - frame.Y / np.log(10.0)
        parts.append(frame)
    return pd.concat(parts, ignore_index=True)


def encode(texts, model, kind, cache, gpu_ids):
    import transformers

    key = hashlib.sha256(
        json.dumps(
            [model, REVISIONS[model], kind, transformers.__version__, texts]
        ).encode()
        + (BASE / "encode.py").read_bytes()
        + (BASE.parent / "esmc600m/esmc_features.py").read_bytes()
    ).hexdigest()[:20]
    target = cache / f"{kind}_{key}.npy"
    if target.exists():
        return np.load(target, mmap_mode="r")
    shards = np.array_split(np.arange(len(texts)), min(len(texts), len(gpu_ids)))
    workers = []
    try:
        for rank, indices in enumerate(shards):
            out = cache / f"{key}_{rank}.npy"
            job = cache / f"{key}_{rank}.json"
            job.write_text(
                json.dumps(
                    {
                        "model": model,
                        "revision": REVISIONS[model],
                        "kind": kind,
                        "texts": [texts[i] for i in indices],
                        "output": str(out),
                    }
                )
            )
            env = os.environ.copy()
            env["CUDA_VISIBLE_DEVICES"] = gpu_ids[rank]
            log = (cache / f"{key}_{rank}.log").open("w")
            proc = subprocess.Popen(
                [sys.executable, str(BASE / "encode.py"), str(job)],
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            workers.append((proc, log, out))
        for proc, log, out in workers:
            if proc.wait():
                raise RuntimeError(f"Encoder failed; see {cache}/{key}_*.log")
        arrays = [np.load(out, mmap_mode="r") for proc, log, out in workers]
        result = np.lib.format.open_memmap(
            target.with_suffix(".partial.npy"),
            mode="w+",
            dtype="float16",
            shape=(len(texts), arrays[0].shape[1]),
        )
        start = 0
        for array in arrays:
            result[start : start + len(array)] = array
            start += len(array)
        result.flush()
        del result
        target.with_suffix(".partial.npy").replace(target)
    finally:
        for proc, log, out in workers:
            if proc.poll() is None:
                proc.terminate()
                proc.wait()
            log.close()
    return np.load(target, mmap_mode="r")


def prepare(frame, root, cache, gpu_ids):
    from rdkit import Chem, rdBase
    from rdkit.Chem import rdFingerprintGenerator
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    drugs = sorted(frame.Drug.unique())
    molecules = {}
    with rdBase.BlockLogs():
        for text in drugs:
            molecule = Chem.MolFromSmiles(text)
            if molecule is not None:
                molecules[text] = molecule
    valid = sorted(molecules)
    proteins = sorted(frame[frame.Drug.isin(valid)].Target.unique())
    frame["included"] = frame.Drug.isin(valid)
    frame.loc[~frame.included, ["row_id", "part", "Drug"]].to_csv(
        root / "excluded_smiles.csv", index=False
    )
    frame["drug_index"] = (
        frame.Drug.map({v: i for i, v in enumerate(valid)}).fillna(-1).astype(int)
    )
    frame["protein_index"] = (
        frame.Target.map({v: i for i, v in enumerate(proteins)}).fillna(-1).astype(int)
    )
    frame.to_parquet(root / "pairs.parquet", index=False)
    generator = rdFingerprintGenerator.GetMorganGenerator(
        radius=2, fpSize=2048, includeChirality=False
    )
    ecfp = np.lib.format.open_memmap(
        root / "ecfp4.npy", mode="w+", dtype="uint8", shape=(len(valid), 2048)
    )
    for i, text in enumerate(valid):
        ecfp[i] = generator.GetFingerprintAsNumPy(molecules[text])
    ecfp.flush()
    del ecfp
    for texts, model, kind, name in [
        (valid, "DeepChem/ChemBERTa-77M-MLM", "drug", "chemberta"),
        (proteins, "biohub/ESMC-600M", "protein", "protein"),
    ]:
        features = encode(texts, model, kind, cache, gpu_ids)
        np.save(root / f"{name}.npy", features)
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), layout="constrained")
    for part, subset in frame.groupby("part"):
        subset.head(5).to_csv(root / f"{part}_head5.csv", index=False)
        for ax, column in zip(axes, ["Y_original", "pIC50"]):
            ax.hist(subset[column], bins=60, density=True, histtype="step", label=part)
            ax.set_xlabel(column)
            ax.legend()
    fig.savefig(root / "data_distribution.png", dpi=140)
    plt.close(fig)
    # Diagnose unique entities in a shared train-fitted PCA space, first seed only.
    from train import split_indices
    from sklearn.decomposition import PCA
    from sklearn.preprocessing import normalize

    parts = split_indices(frame, 42)
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), layout="constrained")
    rng = np.random.default_rng(42)
    for ax, column, path in zip(
        axes, ["drug_index", "protein_index"], ["chemberta", "protein"]
    ):
        features = np.load(root / f"{path}.npy", mmap_mode="r")
        ids = [np.unique(frame.loc[index, column]) for index in parts]

        def sample(values, n):
            return values if len(values) <= n else rng.choice(values, n, replace=False)

        reference = sample(ids[0], 10000)
        if len(reference) < 2:
            continue
        projection = PCA(2, random_state=42).fit(
            normalize(features[reference].astype("float32"))
        )
        for label, values in zip(["train", "valid", "test"], ids):
            values = sample(values, 2000)
            xy = projection.transform(normalize(features[values].astype("float32")))
            ax.scatter(xy[:, 0], xy[:, 1], s=5, alpha=0.3, label=label)
        ax.set_title(path + " PCA (unique entities)")
        ax.legend()
    fig.savefig(root / "embedding_distribution.png", dpi=140)
    plt.close(fig)


def schedule(root, seeds, gpu_ids, cpu_budget):
    from gpu_devices import opencl_mapping

    mapping = opencl_mapping(gpu_ids)
    jobs = []
    for representation in ["chemberta", "ecfp4"]:
        for seed in seeds:
            for heads in [["two_tower", "fusion"], ["lightgbm"]]:
                jobs.append(
                    {
                        "representation": representation,
                        "seeds": [seed],
                        "heads": heads,
                        "gpu": "pending",
                        "cpu_jobs": max(1, cpu_budget // len(gpu_ids)),
                    }
                )
    free = list(gpu_ids)
    pending = []
    running = []
    done = []
    for job in jobs:
        name = f"{job['representation']}_{job['heads'][0]}_{job['seeds'][0]}"
        metrics = root / f"{name}_metrics.csv"
        if metrics.exists():
            saved = pd.read_csv(metrics)
            if len(saved) == 2 * len(job["heads"]) and set(saved["head"]) == set(
                job["heads"]
            ):
                done.append(saved)
                print("Reusing completed:", name, flush=True)
                continue
        pending.append(job)
    try:
        while pending or running:
            for job in list(pending):
                is_gpu = job["gpu"] is not None
                if (is_gpu and not free) or (
                    not is_gpu and sum(j["gpu"] is None for p, h, j in running) >= 2
                ):
                    continue
                job["gpu"] = free.pop() if is_gpu else None
                name = f"{job['representation']}_{job['heads'][0]}_{job['seeds'][0]}"
                job["opencl"] = mapping[job["gpu"]]
                job.update(root=str(root), metrics=str(root / f"{name}_metrics.csv"))
                path = root / f"{name}_job.json"
                path.write_text(json.dumps(job))
                env = os.environ.copy()
                env.update(
                    CUDA_VISIBLE_DEVICES=job["gpu"] or "",
                    OMP_NUM_THREADS="1",
                    MKL_NUM_THREADS="1",
                    OPENBLAS_NUM_THREADS="1",
                )
                handle = (root / f"{name}.log").open("w")
                process = subprocess.Popen(
                    [sys.executable, str(BASE / "train.py"), str(path)],
                    env=env,
                    stdout=handle,
                    stderr=subprocess.STDOUT,
                )
                print("Started", name, "GPU", job["gpu"], flush=True)
                running.append((process, handle, job))
                pending.remove(job)
            for process, handle, job in list(running):
                status = process.poll()
                if status is None:
                    continue
                handle.close()
                running.remove((process, handle, job))
                if status:
                    raise RuntimeError(f"Training failed: {job}; see saved log")
                if job["gpu"] is not None:
                    free.append(job["gpu"])
                done.append(pd.read_csv(job["metrics"]))
                print(
                    "Finished",
                    job["representation"],
                    job["heads"],
                    job["seeds"],
                    flush=True,
                )
            time.sleep(0.3)
    finally:
        for process, handle, job in running:
            if process.poll() is None:
                process.terminate()
                process.wait()
            handle.close()
    results = pd.concat(done, ignore_index=True)
    if (
        results.duplicated(["representation", "seed", "head", "split"]).any()
        or len(results) != 2 * len(seeds) * 3 * 2
    ):
        raise ValueError("Incomplete results")
    results.to_csv(root / "metrics.csv", index=False)
    table = (
        results[results.split.eq("test")]
        .groupby(["head", "representation"])[["PCC", "AUROC", "AUPRC", "RMSE", "MAE"]]
        .agg(["mean", "std"])
    )
    table.to_csv(root / "test_summary.csv")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 3, figsize=(13, 4), layout="constrained")
    for ax, metric in zip(axes, ["PCC", "AUROC", "AUPRC"]):
        for offset, rep in zip([-0.18, 0.18], ["chemberta", "ecfp4"]):
            sub = table.xs(rep, level="representation")
            ax.bar(
                np.arange(len(sub)) + offset,
                sub[metric]["mean"],
                yerr=sub[metric]["std"],
                width=0.34,
                capsize=3,
                label=rep,
            )
        ax.set(
            title=metric, ylim=(0, 1.05), xticks=range(len(sub)), xticklabels=sub.index
        )
        ax.legend()
    fig.savefig(root / "test_comparison.png", dpi=150)
    plt.close(fig)
    (root / "COMPLETED.json").write_text(json.dumps({"status": "complete"}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--resume-dir", type=Path)
    parser.add_argument("--data-dir", type=Path, default=BASE / "data")
    parser.add_argument("--root", type=Path, default=BASE / "runs")
    parser.add_argument("--gpus", type=int, default=4)
    parser.add_argument("--seeds", nargs="+", type=int, default=[42, 43, 44])
    parser.add_argument("--epochs", type=int, default=45)
    parser.add_argument("--automl-seconds", type=int, default=300)
    args = parser.parse_args()
    if (
        args.gpus < 1
        or args.epochs < 1
        or args.automl_seconds < 1
        or not args.seeds
        or len(set(args.seeds)) != len(args.seeds)
    ):
        parser.error("Invalid GPU/epoch/time/seed configuration")
    import torch, transformers
    from rdkit import rdBase

    if torch.cuda.device_count() < args.gpus:
        raise RuntimeError("Reserve the requested number of CUDA GPUs first")
    declared = os.environ.get("CUDA_VISIBLE_DEVICES", "")
    gpu_ids = (
        declared.split(",")[: args.gpus]
        if declared
        else [str(i) for i in range(args.gpus)]
    )
    root = (
        args.resume_dir.absolute()
        if args.resume_dir
        else args.root.absolute() / str(time.time_ns())
    )
    root.mkdir(parents=True, exist_ok=True)
    cache = args.root.absolute() / "encoder_cache"
    cache.mkdir(exist_ok=True)
    config = {
        "seeds": args.seeds,
        "epochs": args.epochs,
        "automl_seconds": args.automl_seconds,
        "target": "pIC50",
        "source_scale_assumption": "ln(nM)",
        "model_revisions": REVISIONS,
        "active_cutoff": 6,
        "lightgbm_backend": "OpenCL GPU; PCI-mapped; max_bin=255",
        "rdkit": rdBase.rdkitVersion,
        "transformers": transformers.__version__,
        "torch": torch.__version__,
        "protein_pooling": "residue mean; full sequence in 2046-residue windows",
        "status": "running",
    }
    (root / "config.json").write_text(json.dumps(config, indent=2))
    if args.resume_dir:
        required = ["pairs.parquet", "ecfp4.npy", "chemberta.npy", "protein.npy"]
        if not all((root / name).exists() for name in required):
            raise RuntimeError("Resume features incomplete")
    else:
        frame = load_data(args.data_dir)
        prepare(frame, root, cache, gpu_ids)
    schedule(root, args.seeds, gpu_ids, 16)
    config["status"] = "completed"
    (root / "config.json").write_text(json.dumps(config, indent=2))
    (args.root / "latest.json").write_text(json.dumps({"run_dir": str(root)}, indent=2))
    print(root)


if __name__ == "__main__":
    main()
