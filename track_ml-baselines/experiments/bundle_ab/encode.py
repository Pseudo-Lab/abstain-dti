from pathlib import Path
from types import SimpleNamespace
import sys
import pandas as pd
import numpy as np
from rdkit import Chem
from rdkit.Chem import rdFingerprintGenerator

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "esmc600m"))
from esmc_features import build_esmc600m_embeddings


def encode(frame, out, gpus):
    seqs = pd.Series(frame.sequence.unique(), name="sequence").to_frame()
    seqs["protein_id"] = np.arange(len(seqs))
    cfg = SimpleNamespace(
        path=out,
        n_gpus=gpus,
        protein_window=2046,
        esmc_repo="biohub/ESMC-600M",
        esmc_revision="5e366569e675ad5ae3512f66bf0b53ffe80ee83e",
    )
    build_esmc600m_embeddings(cfg, seqs)
    seqs.to_csv(out / "proteins.csv", index=False)
    smiles = frame.smiles.unique()
    gen = rdFingerprintGenerator.GetMorganGenerator(radius=2, fpSize=2048)
    fp = np.empty((len(smiles), 2048), dtype="uint8")
    for i, s in enumerate(smiles):
        mol = Chem.MolFromSmiles(s)
        if mol is None:
            raise ValueError(s)
        fp[i] = gen.GetFingerprintAsNumPy(mol)
    np.save(out / "drug.npy", fp)
    pd.DataFrame({"smiles": smiles}).to_csv(out / "drugs.csv", index=False)


if __name__ == "__main__":
    root, out = map(Path, sys.argv[1:3])
    out.mkdir(exist_ok=True, parents=True)
    encode(
        pd.read_json(root / "bindingdb_all_queries.jsonl", lines=True),
        out,
        int(sys.argv[3]),
    )
