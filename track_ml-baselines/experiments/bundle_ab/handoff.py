"""Package local CP inputs without including trainable artifacts or caches."""

from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import pandas as pd


def package(out, names):
    with ZipFile(
        out / "cp_inputs.zip", "w", compression=ZIP_DEFLATED, compresslevel=2
    ) as archive:
        for key, column in [("drugs", "smiles"), ("proteins", "sequence")]:
            mapping = pd.read_csv(out / f"{key}.csv", keep_default_na=False)[[column]]
            mapping.index.name = key
            archive.writestr(key + ".csv", mapping.to_csv())
        for split in names:
            folder = out / split
            for path in [
                folder / "train_reference.csv",
                *folder.glob("*/*_predictions.csv"),
            ]:
                archive.write(path, path.relative_to(out))
        for file in ["summary.csv", "probes.csv", "scores.csv"]:
            archive.write(out / file, file)
        archive.write(Path(__file__).with_name("README.md"), "README.md")
