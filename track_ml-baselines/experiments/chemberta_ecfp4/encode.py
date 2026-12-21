"""Frozen encoding subprocess, one allocated GPU per shard."""

import argparse, json, sys
from pathlib import Path
import numpy as np
import torch
from transformers import AutoTokenizer, AutoModel


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("job", type=Path)
    args = parser.parse_args()
    job = json.loads(args.job.read_text())
    torch.set_num_threads(2)
    device = torch.device("cuda:0")
    tokenizer = AutoTokenizer.from_pretrained(
        job["model"], revision=job["revision"], trust_remote_code=False
    )
    model = (
        AutoModel.from_pretrained(
            job["model"],
            revision=job["revision"],
            dtype=torch.bfloat16,
            trust_remote_code=False,
        )
        .to(device)
        .eval()
    )
    if job["kind"] == "protein":
        # Shared audited residue pooling/windowing implementation; no copied encoder code.
        sys.path.insert(0, str(Path(__file__).absolute().parent.parent / "esmc600m"))
        from esmc_features import embed_one

        output = np.stack(
            [embed_one(model, tokenizer, text, device, 2046) for text in job["texts"]]
        )
    else:
        parts = []
        with torch.inference_mode():
            for start in range(0, len(job["texts"]), 64):
                batch = tokenizer(
                    job["texts"][start : start + 64],
                    padding=True,
                    truncation=True,
                    max_length=256,
                    return_tensors="pt",
                )
                batch = {k: v.to(device) for k, v in batch.items()}
                hidden = model(**batch).last_hidden_state
                mask = batch["attention_mask"].unsqueeze(-1).to(hidden.dtype)
                parts.append(
                    ((hidden * mask).sum(1) / mask.sum(1).clamp(min=1))
                    .float()
                    .cpu()
                    .numpy()
                )
        output = np.concatenate(parts)
    if not np.isfinite(output).all():
        raise ValueError("Nonfinite encoder features")
    np.save(job["output"], output.astype("float16"))


if __name__ == "__main__":
    main()
