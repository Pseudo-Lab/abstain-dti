"""Frozen ESM-C 600M, residue-mean embeddings, one inference process per GPU."""

from __future__ import annotations
import hashlib, json, multiprocessing as mp, os, time, traceback, importlib.metadata
from pathlib import Path
import numpy as np


def normalized_sequence(sequence):
    return "".join(sequence.split()).upper()


def residue_mean(hidden, attention_mask, special_tokens_mask):
    """Exclude BOS/EOS/padding using tokenizer masks, never average special tokens."""
    mask = attention_mask.bool() & ~special_tokens_mask.bool()
    count = int(mask.sum().item())
    if count == 0:
        raise ValueError("No residue tokens.")
    total = (hidden.float() * mask.unsqueeze(-1)).sum(dim=1).sum(dim=0)
    return total, count


def embed_one(model, tokenizer, sequence, device, window=2046):
    import torch

    sequence = normalized_sequence(sequence)
    if not sequence:
        raise ValueError("Empty sequence.")
    total = np.zeros(1152, dtype=np.float64)
    n = 0
    with torch.inference_mode():
        for start in range(0, len(sequence), window):
            fragment = sequence[start : start + window]
            batch = tokenizer(
                fragment,
                return_tensors="pt",
                return_special_tokens_mask=True,
                truncation=False,
            )
            specials = batch.pop("special_tokens_mask").to(device)
            batch.pop("token_type_ids", None)
            batch = {key: value.to(device) for key, value in batch.items()}
            if batch["input_ids"].shape[1] > 2048:
                raise ValueError("ESM-C context limit exceeded.")
            output = model(**batch)
            value, count = residue_mean(
                output.last_hidden_state, batch["attention_mask"], specials
            )
            if count != len(fragment):
                raise ValueError(
                    f"Tokenization is not one token per residue: {count} vs {len(fragment)}"
                )
            total += value.cpu().numpy()
            n += count
    result = (total / n).astype(np.float32)
    assert result.shape == (1152,) and np.isfinite(result).all() and n == len(sequence)
    return result


def _worker(rank, snapshot, rows, window, output_path, signature):
    import torch
    from transformers import AutoModel, AutoTokenizer

    torch.set_num_threads(2)
    torch.cuda.set_device(rank)
    device = torch.device(f"cuda:{rank}")
    target = Path(output_path)
    try:
        tokenizer = AutoTokenizer.from_pretrained(
            snapshot, local_files_only=True, trust_remote_code=False
        )
        model = (
            AutoModel.from_pretrained(
                snapshot,
                local_files_only=True,
                trust_remote_code=False,
                dtype=torch.bfloat16,
            )
            .to(device)
            .eval()
        )
        assert model.config.hidden_size == 1152
        ids = []
        vectors = []
        for i, (protein_id, sequence) in enumerate(rows):
            ids.append(protein_id)
            vectors.append(embed_one(model, tokenizer, sequence, device, window))
            if (i + 1) % 50 == 0:
                print(f"ESM-C GPU {rank}: {i + 1}/{len(rows)} proteins", flush=True)
        features = np.stack(vectors) if vectors else np.empty((0, 1152), np.float32)
        tmp = target.with_suffix(".tmp.npz")
        np.savez(
            tmp,
            protein_ids=np.asarray(ids, dtype=np.int64),
            features=features,
            signature=signature,
        )
        tmp.replace(target)
    except BaseException:
        target.with_suffix(".error.txt").write_text(traceback.format_exc())
        raise


def build_esmc600m_embeddings(cfg, proteins):
    """All source sequences, no labels or fine-tuning; preserve the protein_id order."""
    from huggingface_hub import snapshot_download
    import torch

    folder = cfg.path / "cache/esmc600m"
    folder.mkdir(parents=True, exist_ok=True)
    sequence_hash = hashlib.sha256(
        "\n".join(
            f"{r.protein_id}\t{r.sequence}" for r in proteins.itertuples()
        ).encode()
    ).hexdigest()
    metadata = {
        "repo": cfg.esmc_repo,
        "revision": cfg.esmc_revision,
        "sequence_hash": sequence_hash,
        "window": cfg.protein_window,
        "dimension": 1152,
        "pooling": "mean_residues_exclude_specials_length_weighted_windows",
        "normalization": "uppercase_remove_whitespace",
        "torch": torch.__version__,
        "transformers": importlib.metadata.version("transformers"),
        "inference_dtype": "bfloat16",
        "implementation": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }
    signature = hashlib.sha256(
        json.dumps(metadata, sort_keys=True).encode()
    ).hexdigest()
    full = folder / "protein_embeddings.npy"
    meta_path = folder / "metadata.json"
    if (
        full.exists()
        and meta_path.exists()
        and json.loads(meta_path.read_text()) == metadata
    ):
        result = np.load(full)
        assert result.shape == (len(proteins), 1152)
        return result
    if not torch.cuda.is_available() or torch.cuda.device_count() < cfg.n_gpus:
        raise RuntimeError(
            "ESM-C feature extraction needs four visible CUDA GPUs. No composition fallback is used."
        )
    # Download once, pin the model revision, and do not execute repository-supplied Python code.
    snapshot = snapshot_download(
        cfg.esmc_repo,
        revision=cfg.esmc_revision,
        allow_patterns=[
            "config.json",
            "model.safetensors",
            "tokenizer.json",
            "tokenizer_config.json",
            "special_tokens_map.json",
        ],
    )
    costs = [0] * cfg.n_gpus
    shards = [[] for _ in range(cfg.n_gpus)]
    rows = sorted(
        [(int(r.protein_id), str(r.sequence)) for r in proteins.itertuples()],
        key=lambda x: len(x[1]),
        reverse=True,
    )
    for protein_id, sequence in rows:
        rank = int(np.argmin(costs))
        shards[rank].append((protein_id, sequence))
        length = len(normalized_sequence(sequence))
        costs[rank] += sum(
            min(cfg.protein_window, length - i) ** 2
            for i in range(0, length, cfg.protein_window)
        )
    ctx = mp.get_context("spawn")
    processes = []
    for rank, shard in enumerate(shards):
        path = folder / f"gpu_{rank}.npz"
        if path.exists():
            with np.load(path) as old:
                if str(old["signature"]) == signature:
                    continue
        process = ctx.Process(
            target=_worker,
            args=(rank, str(snapshot), shard, cfg.protein_window, str(path), signature),
        )
        process.start()
        processes.append(process)
    try:
        while any(p.is_alive() for p in processes):
            failed = [p for p in processes if p.exitcode not in (None, 0)]
            if failed:
                raise RuntimeError(
                    "ESM-C worker failed; see cache/esmc600m/*.error.txt"
                )
            time.sleep(0.5)
        for process in processes:
            process.join()
            if process.exitcode != 0:
                raise RuntimeError(
                    "ESM-C worker failed; see cache/esmc600m/*.error.txt"
                )
    finally:
        for process in processes:
            if process.is_alive():
                process.terminate()
                process.join()
    result = np.zeros((len(proteins), 1152), np.float32)
    seen = []
    for rank in range(cfg.n_gpus):
        with np.load(folder / f"gpu_{rank}.npz") as shard:
            assert str(shard["signature"]) == signature
            ids = shard["protein_ids"]
            result[ids] = shard["features"]
            seen.extend(ids.tolist())
    assert sorted(seen) == list(range(len(proteins))) and np.isfinite(result).all()
    tmp = full.with_suffix(".tmp.npy")
    np.save(tmp, result)
    tmp.replace(full)
    meta_path.write_text(json.dumps(metadata, indent=2))
    return result
