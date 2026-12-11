"""Agent / Genesis / deduplicated union, classification + regression, four-GPU XGBoost.

GPU imports are lazy: downloading, cleaning and splitting work on CPU; ESM-C encoding uses GPUs.
The default GPU entry point requires four distinct CUDA devices and never silently uses CPU.
"""

from __future__ import annotations

import gc
import hashlib
import importlib.metadata
import json
import math
import os
import platform
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

SOURCES = [
    dict(
        name="bindingdb_nochembl_queries.jsonl",
        drive_id="14bO6HeWlKjxJZ--3s4XLK3OiUhIwSX0v",
        bytes=102923689,
        sha256="da494f7b09af78acc4f425595da12c7a270700bbab9d28f179193aa537600b15",
    ),
    dict(
        name="bindingdb_nochembl_queries_meta.tsv",
        drive_id="1w5QA2uUxZcMUfmmyjtHZhfW8NH-xakPk",
        bytes=19087759,
        sha256="f0a32079ddb99ac367a7dbcb6ad77ad7b1be98746dbecbcf9f34a6ec83f2cd5f",
    ),
    dict(
        name="genesispotency_v2026.parquet",
        url="https://huggingface.co/datasets/genesisml/GenesisPotency/resolve/v2026/data/GenesisPotency-2026/data.parquet?download=true",
        bytes=214000327,
        sha256="b494807d2051af1b3d820d596c92b37a46962087539c4c9c933eddf7fa1c6df1",
    ),
]


@dataclass
class Config:
    root: str = "dti_xgb_esmc600m_cold_drug_runs"
    data_dir: str | None = None
    seed: int = 42
    train_fraction: float = 0.70
    cal_fraction: float = 0.15
    test_fraction: float = 0.15
    endpoints: tuple = ("Kd", "Ki")
    gray_low_px: float = 5.5
    gray_high_px: float = 6.5
    cutoff_px: float = 6.0
    weak_bound_px: float = 5.0
    protein_model: str = "esmc600m"
    esmc_repo: str = "biohub/ESMC-600M"
    esmc_revision: str = "5e366569e675ad5ae3512f66bf0b53ffe80ee83e"
    protein_window: int = 2046
    radius: int = 2
    n_bits: int = 2048
    cpu_jobs: int = 4
    n_gpus: int = 4
    threads_per_worker: int = 2
    chunk_rows: int = 8192
    num_boost_round: int = 500
    max_depth: int = 6
    learning_rate: float = 0.1
    max_bin: int = 256
    reuse_completed: bool = True

    @property
    def protein_dim(self):
        return 1152 if self.protein_model == "esmc600m" else 420

    @property
    def path(self) -> Path:
        return Path(self.root).expanduser().resolve()

    @property
    def data_path(self) -> Path:
        return (
            Path(self.data_dir).expanduser().resolve()
            if self.data_dir
            else self.path / "data"
        )

    def validate(self):
        assert math.isclose(
            self.train_fraction + self.cal_fraction + self.test_fraction, 1
        )
        assert min(self.train_fraction, self.cal_fraction, self.test_fraction) > 0
        assert self.endpoints == ("Kd", "Ki"), (
            "This baseline uses Kd/Ki with Kd priority."
        )
        assert self.n_gpus == 4, "The delivered experiment is configured for four GPUs."
        assert self.gray_low_px < self.cutoff_px < self.gray_high_px
        assert math.isclose(self.cal_fraction, self.test_fraction), (
            "Remaining drugs must be split cal:test = 1:1."
        )
        assert self.protein_model in ("esmc600m", "composition")
        assert 1 <= self.protein_window <= 2046
        for sub in ["prepared", "cache", "results", "audit"]:
            (self.path / sub).mkdir(parents=True, exist_ok=True)
        self.data_path.mkdir(parents=True, exist_ok=True)
        return self


def json_dump(obj, path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str))


def sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def fingerprint(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode()
    ).hexdigest()


def versions():
    result = {"python": platform.python_version(), "platform": platform.platform()}
    for name in [
        "numpy",
        "pandas",
        "pyarrow",
        "duckdb",
        "rdkit",
        "scikit-learn",
        "xgboost",
        "dask",
        "distributed",
        "dask-cuda",
        "cupy-cuda12x",
    ]:
        try:
            result[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            pass
    return result


def download_sources(cfg: Config):
    import requests
    import gdown

    cfg.validate()
    for item in SOURCES:
        target = cfg.data_path / item["name"]
        if not target.exists():
            tmp = Path(str(target) + ".part")
            if "drive_id" in item:
                gdown.download(id=item["drive_id"], output=str(tmp), quiet=False)
            else:
                with requests.get(item["url"], stream=True, timeout=(30, 180)) as r:
                    r.raise_for_status()
                    with tmp.open("wb") as f:
                        for block in r.iter_content(1024 * 1024):
                            f.write(block)
            if tmp.stat().st_size != item["bytes"] or sha256(tmp) != item["sha256"]:
                raise ValueError(f"Downloaded snapshot differs: {item['name']}")
            tmp.replace(target)
        if target.stat().st_size != item["bytes"] or sha256(target) != item["sha256"]:
            raise ValueError(f"Input snapshot differs: {target}")
        print("Verified", target.name, flush=True)
    json_dump(
        {"files": SOURCES, "versions": versions()}, cfg.path / "audit/sources.json"
    )


def _q(value):
    return "'" + str(value).replace("'", "''") + "'"


def _canonical_batch(smiles):
    from rdkit import Chem, RDLogger

    RDLogger.DisableLog("rdApp.*")
    out = []
    for smi in smiles:
        try:
            mol = Chem.MolFromSmiles(smi)
            key = (
                Chem.MolToSmiles(mol, canonical=True, isomericSmiles=True)
                if mol is not None and mol.GetNumAtoms() > 0
                else None
            )
        except Exception:
            key = None
        out.append((smi, key))
    return out


def _molecule_mapping(smiles, cfg):
    from joblib import Parallel, delayed
    from tqdm.auto import tqdm

    meta = {
        "inputs": fingerprint(smiles),
        "rdkit": importlib.metadata.version("rdkit"),
        "method": "canonical_isomeric_no_salt_or_tautomer_standardization_v1",
    }
    path = cfg.path / "cache/molecules_map.parquet"
    meta_path = path.with_suffix(".json")
    if (
        path.exists()
        and meta_path.exists()
        and json.loads(meta_path.read_text()) == meta
    ):
        return pd.read_parquet(path)
    # Reuse the earlier comparison cache when it contains the identical pinned inputs.
    earlier = cfg.data_path.parent / "cache" / f"smiles_rdkit_{meta['rdkit']}.parquet"
    if earlier.exists():
        old = pd.read_parquet(earlier, columns=["smiles", "mol_key"])
        result = old[old.smiles.isin(set(smiles))].copy()
        if set(result.smiles) == set(smiles):
            result.to_parquet(path, index=False)
            json_dump(meta, meta_path)
            return result
    batches = [smiles[i : i + 2000] for i in range(0, len(smiles), 2000)]
    iterator = Parallel(n_jobs=cfg.cpu_jobs, return_as="generator")(
        delayed(_canonical_batch)(batch) for batch in batches
    )
    rows = [
        row
        for batch in tqdm(iterator, total=len(batches), desc="Canonical molecules")
        for row in batch
    ]
    result = pd.DataFrame(rows, columns=["smiles", "mol_key"])
    result.to_parquet(path, index=False)
    json_dump(meta, meta_path)
    return result


def _aggregate(c, table, task, source, audit_dir):
    # Match the existing Agent pipeline: choose Kd if an eligible Kd exists, else Ki.
    c.execute(f"""CREATE OR REPLACE TEMP VIEW selected_rows AS SELECT * FROM {table}
        QUALIFY dense_rank() OVER(PARTITION BY mol_key,seq_key
            ORDER BY CASE endpoint WHEN 'Kd' THEN 0 ELSE 1 END)=1""")
    conflict = (
        c.execute("""SELECT mol_key,seq_key,endpoint,count(*) AS n,min(y) AS y_min,max(y) AS y_max
        FROM selected_rows GROUP BY ALL HAVING min(y)<>max(y)""").fetchdf()
        if task == "classification"
        else pd.DataFrame()
    )
    if task == "classification":
        conflict.to_parquet(
            audit_dir / f"{source}_{task}_internal_conflicts.parquet", index=False
        )
        having = "HAVING min(y)=max(y)"
    else:
        having = ""
    df = c.execute(f"""SELECT mol_key,seq_key,endpoint,median(y) AS y,count(*) AS n_measurements,
        min(y) AS y_min,max(y) AS y_max FROM selected_rows GROUP BY mol_key,seq_key,endpoint {having}""").fetchdf()
    df["pair_id"] = [
        hashlib.sha256((str(m) + "\x1f" + str(p)).encode()).hexdigest()
        for m, p in zip(df.mol_key, df.seq_key)
    ]
    df["label_source"] = source
    if task == "classification":
        df["y"] = df.y.astype(np.int8)
    else:
        df["y"] = df.y.astype(np.float32)
    assert df.pair_id.is_unique and np.isfinite(df.y).all()
    return df, len(conflict)


def _cohort_config(cfg):
    return {
        k: v
        for k, v in asdict(cfg).items()
        if k
        in [
            "seed",
            "train_fraction",
            "cal_fraction",
            "test_fraction",
            "endpoints",
            "gray_low_px",
            "gray_high_px",
            "cutoff_px",
            "weak_bound_px",
        ]
    }


def assign_cold_drug_parts(registry, cfg):
    """Sample drugs, never rows: train first, then cal/test from remaining drugs."""
    drugs = np.array(sorted(registry.mol_key.unique()), dtype=object)
    if len(drugs) < 3:
        raise ValueError("At least three distinct drugs are required.")
    order = np.random.default_rng(cfg.seed).permutation(len(drugs))
    n_train = int(len(drugs) * cfg.train_fraction)
    if n_train < 1 or len(drugs) - n_train < 2:
        raise ValueError("Not enough held-out drugs for cal/test.")
    train = drugs[order[:n_train]]
    cal, test = np.array_split(drugs[order[n_train:]], 2)
    assignments = pd.DataFrame(
        {
            "mol_key": np.concatenate([train, cal, test]),
            "part": ["train"] * len(train) + ["cal"] * len(cal) + ["test"] * len(test),
        }
    )
    assert assignments.mol_key.is_unique
    assert (
        set(train).isdisjoint(cal)
        and set(train).isdisjoint(test)
        and set(cal).isdisjoint(test)
    )
    assert abs(len(cal) - len(test)) <= 1
    parts = registry.mol_key.map(assignments.set_index("mol_key").part)
    assert parts.notna().all()
    return parts.to_numpy(), assignments.sort_values("mol_key").reset_index(drop=True)


def prepare_cohorts(cfg: Config, verify_inputs=True):
    """Prepare all six cohorts; create a single global split and source-priority union."""
    cfg.validate()
    if verify_inputs:
        download_sources(cfg)
    prep = cfg.path / "prepared"
    audit = cfg.path / "audit"
    prep_signature = fingerprint(
        {
            "config": _cohort_config(cfg),
            "sources": SOURCES,
            "rdkit": importlib.metadata.version("rdkit"),
            "runtime": sha256(__file__),
        }
    )
    manifest_path = prep / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text())
        if manifest.get("signature") == prep_signature:
            for task in ["classification", "regression"]:
                for source in ["agent", "genesis", "combined"]:
                    assert (prep / f"{task}_{source}.parquet").exists()
            validate_splits(cfg)
            print("Reusing prepared cohorts and frozen splits.", flush=True)
            return pd.read_csv(prep / "split_summary.csv")
    c = duckdb.connect()
    c.execute("SET memory_limit='3GB'")
    c.execute("SET threads=4")
    c.execute(f"SET temp_directory={_q(cfg.path / 'cache/duckdb_temp')}")
    c.execute(
        f"CREATE VIEW q AS SELECT * FROM read_json_auto({_q(cfg.data_path / SOURCES[0]['name'])})"
    )
    c.execute(
        f"CREATE VIEW meta AS SELECT * FROM read_csv({_q(cfg.data_path / SOURCES[1]['name'])},delim='\t',header=true,all_varchar=true)"
    )
    c.execute(
        f"CREATE VIEW gs AS SELECT * FROM read_parquet({_q(cfg.data_path / SOURCES[2]['name'])})"
    )
    assert c.execute("SELECT count(*) FROM q").fetchone()[0] == 136733
    assert c.execute("SELECT count(*) FROM gs").fetchone()[0] == 5410616
    assert (
        c.execute(
            "SELECT count(*) FROM q FULL JOIN meta USING(query_id) WHERE q.query_id IS NULL OR meta.query_id IS NULL"
        ).fetchone()[0]
        == 0
    )
    assert c.execute("SELECT count(*)=count(DISTINCT query_id) FROM meta").fetchone()[0]
    strings = (
        c.execute("""SELECT smiles FROM q WHERE smiles IS NOT NULL UNION
        SELECT smiles FROM gs WHERE task='regression' AND readout IN ('Kd','Ki') AND smiles IS NOT NULL
        ORDER BY smiles""")
        .fetchnumpy()["smiles"]
        .tolist()
    )
    mapping = _molecule_mapping(strings, cfg)
    c.register("mol_map", mapping)
    mapping[mapping.mol_key.isna()].to_parquet(
        audit / "invalid_smiles.parquet", index=False
    )
    c.execute("""CREATE TABLE sequences AS SELECT DISTINCT sequence,md5(sequence) AS seq_key FROM (
        SELECT sequence FROM q UNION SELECT target_sequence AS sequence FROM gs
        WHERE task='regression' AND readout IN ('Kd','Ki')) WHERE sequence IS NOT NULL AND sequence<>''""")
    assert c.execute(
        "SELECT count(*)=count(DISTINCT seq_key) FROM sequences"
    ).fetchone()[0]
    c.execute("""CREATE TABLE ar AS SELECT q.query_id,m.mol_key,md5(q.sequence) AS seq_key,
        CASE lower(meta.measurement_type) WHEN 'kd' THEN 'Kd' WHEN 'ki' THEN 'Ki' END AS endpoint,
        q.truth::INTEGER AS truth,try_cast(meta.value_nm AS DOUBLE) AS value_nm,
        coalesce(meta.qualifier,'') AS qualifier,meta.label_source
        FROM q JOIN meta USING(query_id) JOIN mol_map m ON q.smiles=m.smiles
        JOIN sequences p ON q.sequence=p.sequence WHERE m.mol_key IS NOT NULL""")
    c.execute("""CREATE TABLE gr AS SELECT row_id,m.mol_key,s.target_sequence_md5 AS seq_key,
        s.readout AS endpoint,s.pX AS px,s.label_relation AS relation,s.pX_is_clipped,
        s.duplicate_of_row_id FROM gs s JOIN mol_map m ON s.smiles=m.smiles
        JOIN sequences p ON s.target_sequence=p.sequence
        WHERE s.task='regression' AND s.readout IN ('Kd','Ki') AND m.mol_key IS NOT NULL""")
    assert c.execute(
        "SELECT bool_and(target_sequence_md5=md5(target_sequence)) FROM gs WHERE task='regression' AND readout IN ('Kd','Ki')"
    ).fetchone()[0]
    c.execute(
        "CREATE VIEW a_class AS SELECT *,truth AS y FROM ar WHERE endpoint IS NOT NULL"
    )
    c.execute("""CREATE VIEW a_reg AS SELECT *,9-log10(value_nm) AS y FROM ar
        WHERE endpoint IS NOT NULL AND qualifier='' AND label_source='exact'
            AND value_nm>0 AND isfinite(value_nm)""")
    base = "duplicate_of_row_id IS NULL AND NOT pX_is_clipped AND isfinite(px)"
    c.execute(
        f"CREATE VIEW g_reg AS SELECT *,px AS y FROM gr WHERE {base} AND relation='='"
    )
    c.execute(f"""CREATE VIEW g_class AS SELECT *,
        CASE WHEN relation='=' AND NOT(px>{cfg.gray_low_px} AND px<{cfg.gray_high_px})
                  THEN CASE WHEN px>={cfg.cutoff_px} THEN 1 ELSE 0 END
             WHEN relation IN ('>','>=') AND px>={cfg.cutoff_px} THEN 1
             WHEN relation IN ('<','<=') AND px<={cfg.weak_bound_px} THEN 0
        END AS y FROM gr WHERE {base}""")
    c.execute("CREATE VIEW g_class_valid AS SELECT * FROM g_class WHERE y IS NOT NULL")
    diagnostics = {
        "label_policy": "Kd/Ki only; Kd priority; agent truth for classification; common 1uM criterion for Genesis",
        "regression_policy": "exact-labelled, finite pX only; no regression gray-zone removal",
        "union_duplicate_policy": "agent_priority",
        "internal_class_conflicts": "drop within source after Kd priority",
    }
    diagnostics["input_counts"] = {
        name: int(c.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
        for name, table in [
            ("agent_valid_molecule_rows", "ar"),
            ("genesis_kdki_rows", "gr"),
            ("agent_class_rows", "a_class"),
            ("agent_reg_rows", "a_reg"),
            ("genesis_class_eligible_rows", "g_class_valid"),
            ("genesis_reg_eligible_rows", "g_reg"),
        ]
    }
    cohorts = {}
    tasks = ["classification", "regression"]
    for task in tasks:
        for source, table in [
            ("agent", "a_class" if task == "classification" else "a_reg"),
            ("genesis", "g_class_valid" if task == "classification" else "g_reg"),
        ]:
            df, conflicts = _aggregate(c, table, task, source, audit)
            cohorts[(task, source)] = df
            diagnostics[f"{task}_{source}_internal_conflict_pairs"] = conflicts
        aa, gg = cohorts[(task, "agent")], cohorts[(task, "genesis")]
        overlap = aa.merge(
            gg, on="pair_id", suffixes=("_agent", "_genesis"), validate="one_to_one"
        )
        overlap["abs_y_difference"] = np.abs(overlap.y_agent - overlap.y_genesis)
        overlap.to_parquet(
            audit / f"{task}_cross_source_duplicate_values.parquet", index=False
        )
        diagnostics[f"{task}_cross_source_shared_pairs"] = len(overlap)
        diagnostics[f"{task}_cross_source_different_values"] = int(
            overlap.abs_y_difference.gt(0 if task == "classification" else 0.01).sum()
        )
        combined = (
            pd.concat([aa, gg], ignore_index=True)
            .drop_duplicates("pair_id", keep="first")
            .reset_index(drop=True)
        )
        assert len(combined) == len(aa) + len(gg) - len(overlap)
        cohorts[(task, "combined")] = combined
    sequence_df = c.execute("SELECT seq_key,sequence FROM sequences").fetchdf()
    c.close()
    registry = pd.concat([cohorts[(t, "combined")] for t in tasks], ignore_index=True)
    registry = (
        registry.drop_duplicates("pair_id")
        .sort_values("pair_id")
        .reset_index(drop=True)
    )
    assert registry.pair_id.is_unique
    assert not registry.duplicated(["mol_key", "seq_key"]).any()
    registry["feature_row"] = np.arange(len(registry), dtype=np.int64)
    registry["part"], drug_assignments = assign_cold_drug_parts(registry, cfg)
    drug_assignments.to_parquet(prep / "drug_split_assignments.parquet", index=False)
    molecules = pd.DataFrame({"mol_key": sorted(registry.mol_key.unique())})
    molecules["mol_id"] = np.arange(len(molecules))
    proteins = (
        sequence_df[sequence_df.seq_key.isin(registry.seq_key.unique())]
        .sort_values("seq_key")
        .reset_index(drop=True)
    )
    proteins["protein_id"] = np.arange(len(proteins))
    registry = (
        registry.merge(molecules, on="mol_key", validate="many_to_one")
        .merge(
            proteins[["seq_key", "protein_id"]], on="seq_key", validate="many_to_one"
        )
        .sort_values("feature_row")
    )
    registry = registry[
        ["pair_id", "mol_key", "seq_key", "feature_row", "mol_id", "protein_id", "part"]
    ]
    registry.to_parquet(prep / "registry.parquet", index=False)
    registry[["pair_id", "part"]].to_parquet(
        prep / "global_split_assignments.parquet", index=False
    )
    molecules.to_parquet(prep / "molecules.parquet", index=False)
    proteins.to_parquet(prep / "proteins.parquet", index=False)
    summaries = []
    for (task, source), df in cohorts.items():
        df = df.merge(
            registry[["pair_id", "feature_row", "part"]],
            on="pair_id",
            validate="one_to_one",
        )
        df = df.sort_values("feature_row").reset_index(drop=True)
        df.to_parquet(prep / f"{task}_{source}.parquet", index=False)
        for split, sub in df.groupby("part"):
            if task == "classification":
                assert sub.y.nunique() == 2, f"Single class: {source}/{split}"
            summaries.append(
                {
                    "task": task,
                    "dataset": source,
                    "part": split,
                    "rows": len(sub),
                    "drugs": sub.mol_key.nunique(),
                    "positive_fraction": sub.y.mean()
                    if task == "classification"
                    else np.nan,
                    "mean_px": sub.y.mean() if task == "regression" else np.nan,
                }
            )
    summary = pd.DataFrame(summaries).sort_values(["task", "dataset", "part"])
    summary.to_csv(prep / "split_summary.csv", index=False)
    diagnostics.update(
        {
            "global_unique_pairs": len(registry),
            "unique_molecules": len(molecules),
            "unique_proteins": len(proteins),
            "split_note": "Global cold-drug split: unique canonical drugs assigned to train first; remaining drugs split cal/test 1:1. Drug sets are disjoint across all datasets/tasks.",
        }
    )
    json_dump(diagnostics, audit / "cleaning_report.json")
    json_dump(
        {
            "signature": prep_signature,
            "config": asdict(cfg),
            "policy": diagnostics,
            "versions": versions(),
        },
        manifest_path,
    )
    validate_splits(cfg)
    print(
        "Prepared all six cohorts:", len(registry), "global unique pairs.", flush=True
    )
    return summary


def validate_splits(cfg):
    prep = cfg.path / "prepared"
    registry = pd.read_parquet(prep / "registry.parquet")
    assert registry.pair_id.is_unique and registry.feature_row.is_unique
    assert registry.sort_values("feature_row").feature_row.tolist() == list(
        range(len(registry))
    )
    partition = registry.set_index("pair_id").part
    assert registry.groupby("mol_key").part.nunique().eq(1).all(), (
        "A drug crosses partitions."
    )
    drug_sets = {
        p: set(registry.loc[registry.part.eq(p), "mol_key"])
        for p in ["train", "cal", "test"]
    }
    assert drug_sets["train"].isdisjoint(drug_sets["cal"])
    assert drug_sets["train"].isdisjoint(drug_sets["test"])
    assert drug_sets["cal"].isdisjoint(drug_sets["test"])
    assert abs(len(drug_sets["cal"]) - len(drug_sets["test"])) <= 1
    all_train = set()
    all_holdout = set()
    counts = {}
    for task in ["classification", "regression"]:
        for source in ["agent", "genesis", "combined"]:
            df = pd.read_parquet(prep / f"{task}_{source}.parquet")
            assert df.pair_id.is_unique and np.isfinite(df.y).all()
            assert df.part.eq(df.pair_id.map(partition)).all()
            assert set(df.part) == {"train", "cal", "test"}
            if task == "classification":
                assert set(df.y.unique()) == {0, 1}
            all_train.update(df.loc[df.part.eq("train"), "pair_id"])
            all_holdout.update(df.loc[~df.part.eq("train"), "pair_id"])
            counts[f"{task}/{source}"] = len(df)
    assert all_train.isdisjoint(all_holdout), (
        "Cross-dataset leakage: held-out pair present in a training set."
    )
    report = {
        "passed": True,
        "split": "cold_drug",
        "global_train_pairs": len(all_train),
        "global_holdout_pairs": len(all_holdout),
        "global_drug_counts": {p: len(x) for p, x in drug_sets.items()},
        "drug_intersections": {"train_cal": 0, "train_test": 0, "cal_test": 0},
        "cohorts": counts,
    }
    json_dump(report, cfg.path / "audit/split_validation.json")
    return report


def _morgan_batch(smiles, radius, n_bits):
    from rdkit import Chem, RDLogger
    from rdkit.Chem import rdFingerprintGenerator

    RDLogger.DisableLog("rdApp.*")
    gen = rdFingerprintGenerator.GetMorganGenerator(
        radius=radius, fpSize=n_bits, includeChirality=False
    )
    out = np.zeros((len(smiles), n_bits), dtype=np.uint8)
    for i, s in enumerate(smiles):
        mol = Chem.MolFromSmiles(s)
        if mol is None or mol.GetNumAtoms() == 0:
            raise ValueError(f"Invalid canonical molecule: {s}")
        out[i] = gen.GetFingerprintAsNumPy(mol)
    return out


def protein_composition(sequences):
    aa = "ACDEFGHIKLMNPQRSTVWY"
    lookup = np.full(256, -1, dtype=np.int16)
    for i, a in enumerate(aa):
        lookup[ord(a)] = i
    out = np.zeros((len(sequences), 420), dtype=np.float32)
    for i, sequence in enumerate(sequences):
        x = lookup[
            np.frombuffer(
                sequence.strip().upper().encode("ascii", errors="ignore"),
                dtype=np.uint8,
            )
        ]
        valid = x >= 0
        if valid.any():
            out[i, :20] = np.bincount(x[valid], minlength=20) / valid.sum()
        if len(x) > 1:
            ok = valid[:-1] & valid[1:]
            if ok.any():
                out[i, 20:] = (
                    np.bincount((x[:-1] * 20 + x[1:])[ok], minlength=400) / ok.sum()
                )
    return out


def build_features(cfg):
    from joblib import Parallel, delayed
    from tqdm.auto import tqdm

    prep = cfg.path / "prepared"
    cache = cfg.path / "cache"
    registry = pd.read_parquet(prep / "registry.parquet").sort_values("feature_row")
    molecules = pd.read_parquet(prep / "molecules.parquet").sort_values("mol_id")
    proteins = pd.read_parquet(prep / "proteins.parquet").sort_values("protein_id")
    meta = {
        "registry_sha256": sha256(prep / "registry.parquet"),
        "radius": cfg.radius,
        "bits": cfg.n_bits,
        "protein_dim": cfg.protein_dim,
        "chirality": False,
        "rdkit": importlib.metadata.version("rdkit"),
        "rows": len(registry),
        "columns": cfg.n_bits + cfg.protein_dim,
        "dtype": "float32",
        "protein_model": cfg.protein_model,
        "esmc_repo": cfg.esmc_repo if cfg.protein_model == "esmc600m" else None,
        "esmc_revision": cfg.esmc_revision if cfg.protein_model == "esmc600m" else None,
        "esmc_implementation": sha256(Path(__file__).with_name("esmc_features.py"))
        if cfg.protein_model == "esmc600m"
        else None,
        "pooling": "residue_mean_exclude_specials",
        "window": cfg.protein_window,
        "runtime_sha256": sha256(__file__),
    }
    path = cache / "X.npy"
    mp = cache / "feature_manifest.json"
    if path.exists() and mp.exists() and json.loads(mp.read_text()) == meta:
        x = np.load(path, mmap_mode="r")
        assert (
            x.shape == (len(registry), cfg.n_bits + cfg.protein_dim)
            and x.dtype == np.float32
        )
        return meta
    tmp = cache / "ligand.tmp.npy"
    ligand = np.lib.format.open_memmap(
        tmp, mode="w+", dtype=np.uint8, shape=(len(molecules), cfg.n_bits)
    )
    smiles = molecules.mol_key.tolist()
    batches = [smiles[i : i + 1000] for i in range(0, len(smiles), 1000)]
    iterator = Parallel(n_jobs=cfg.cpu_jobs, return_as="generator")(
        delayed(_morgan_batch)(b, cfg.radius, cfg.n_bits) for b in batches
    )
    pos = 0
    for block in tqdm(iterator, total=len(batches), desc="Morgan fingerprints"):
        ligand[pos : pos + len(block)] = block
        pos += len(block)
    ligand.flush()
    del ligand
    tmp.replace(cache / "ligand.npy")
    ligand = np.load(cache / "ligand.npy", mmap_mode="r")
    if cfg.protein_model == "esmc600m":
        from esmc_features import build_esmc600m_embeddings

        protein = build_esmc600m_embeddings(cfg, proteins)
    else:
        protein = protein_composition(proteins.sequence.tolist())
    assert protein.shape == (len(proteins), cfg.protein_dim)
    np.save(cache / "protein.npy", protein)
    tmp = cache / "X.tmp.npy"
    x = np.lib.format.open_memmap(
        tmp,
        mode="w+",
        dtype=np.float32,
        shape=(len(registry), cfg.n_bits + cfg.protein_dim),
    )
    for start in tqdm(range(0, len(registry), 4096), desc="Pair feature matrix"):
        sub = registry.iloc[start : start + 4096]
        x[start : start + len(sub), : cfg.n_bits] = ligand[sub.mol_id.to_numpy()]
        x[start : start + len(sub), cfg.n_bits :] = protein[sub.protein_id.to_numpy()]
        assert np.isfinite(x[start : start + len(sub)]).all()
    x.flush()
    del x
    tmp.replace(path)
    json_dump(meta, mp)
    print(
        "Feature matrix:",
        (len(registry), cfg.n_bits + cfg.protein_dim),
        f"{path.stat().st_size / 1e9:.2f} GB",
        flush=True,
    )
    return meta


def _load_xy_batch(feature_path, rows, labels, on_gpu):
    # Each worker reads only its own batch from shared local SSD, not a full client-side matrix.
    x = np.ascontiguousarray(
        np.load(feature_path, mmap_mode="r")[np.asarray(rows, dtype=np.int64)],
        dtype=np.float32,
    )
    y = np.asarray(labels, dtype=np.float32)
    if on_gpu:
        import cupy as cp

        return cp.asarray(x), cp.asarray(y)
    return x, y


def dask_xy(df, feature_path, cfg, on_gpu, n_workers=4):
    import dask.array as da
    from dask import delayed

    if len(df) < n_workers:
        raise ValueError("Too few rows for all distributed workers.")
    size = min(cfg.chunk_rows, max(1, len(df) // (n_workers * 2)))
    cols = cfg.n_bits + cfg.protein_dim
    xx = []
    yy = []
    if on_gpu:
        import cupy as cp

        meta_x = cp.empty((0, cols), dtype=cp.float32)
        meta_y = cp.empty((0,), dtype=cp.float32)
    else:
        meta_x = np.empty((0, cols), np.float32)
        meta_y = np.empty((0,), np.float32)
    for start in range(0, len(df), size):
        sub = df.iloc[start : start + size]
        task = delayed(_load_xy_batch)(
            str(Path(feature_path).resolve()),
            sub.feature_row.to_numpy(),
            sub.y.to_numpy(),
            on_gpu,
        )
        xx.append(
            da.from_delayed(
                task[0], shape=(len(sub), cols), dtype=np.float32, meta=meta_x
            )
        )
        yy.append(
            da.from_delayed(task[1], shape=(len(sub),), dtype=np.float32, meta=meta_y)
        )
    return da.concatenate(xx, axis=0), da.concatenate(yy, axis=0)


def _as_numpy(value):
    return np.asarray(value.get() if hasattr(value, "get") else value)


def metrics(task, y, p):
    from sklearn.metrics import (
        accuracy_score,
        average_precision_score,
        balanced_accuracy_score,
        brier_score_loss,
        f1_score,
        log_loss,
        mean_absolute_error,
        mean_squared_error,
        r2_score,
        roc_auc_score,
    )

    y = np.asarray(y)
    p = np.asarray(p)
    assert y.shape == p.shape and np.isfinite(p).all()
    result = {"n": len(y)}
    if task == "classification":
        p = np.clip(p, 1e-7, 1 - 1e-7)
        pred = p >= 0.5
        ece = 0.0
        for lo, hi in zip(np.linspace(0, 1, 16)[:-1], np.linspace(0, 1, 16)[1:]):
            mask = (p >= lo) & (p < hi if hi < 1 else p <= hi)
            if mask.any():
                ece += mask.mean() * abs(y[mask].mean() - p[mask].mean())
        result.update(
            positive_fraction=float(y.mean()),
            accuracy=accuracy_score(y, pred),
            balanced_accuracy=balanced_accuracy_score(y, pred),
            f1=f1_score(y, pred, zero_division=0),
            auroc=roc_auc_score(y, p) if len(np.unique(y)) > 1 else np.nan,
            auprc=average_precision_score(y, p) if y.sum() > 0 else np.nan,
            brier=brier_score_loss(y, p),
            logloss=log_loss(y, p, labels=[0, 1]),
            ece15=ece,
        )
    else:
        from scipy.stats import spearmanr

        variable = len(y) > 1 and np.std(y) > 0 and np.std(p) > 0
        result.update(
            rmse=float(np.sqrt(mean_squared_error(y, p))),
            mae=mean_absolute_error(y, p),
            r2=r2_score(y, p) if len(y) > 1 else np.nan,
            pearson=float(np.corrcoef(y, p)[0, 1]) if variable else np.nan,
            spearman=float(spearmanr(y, p).statistic) if variable else np.nan,
        )
    return result


def _worker_gpu_info():
    import cupy as cp

    dev = cp.cuda.Device()
    props = cp.cuda.runtime.getDeviceProperties(dev.id)
    name = props["name"]
    name = name.decode() if isinstance(name, bytes) else str(name)
    return {
        "pid": os.getpid(),
        "name": name,
        "pci_bus_id": cp.cuda.runtime.deviceGetPCIBusId(dev.id),
        "memory_gb": props["totalGlobalMem"] / 1e9,
        "visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
    }


def gpu_preflight(cfg):
    if platform.system() != "Linux" or platform.machine() not in ["x86_64", "AMD64"]:
        raise RuntimeError(
            "Four-GPU training requires a Linux x86_64 compute node. CPU preparation is supported here."
        )
    import cupy as cp
    import xgboost as xgb

    count = cp.cuda.runtime.getDeviceCount()
    if count < cfg.n_gpus:
        raise RuntimeError(
            f"Need {cfg.n_gpus} visible GPUs; found {count}. Request all four in the same node."
        )
    build = xgb.build_info()
    if not build.get("USE_CUDA", False):
        raise RuntimeError("This XGBoost installation is not CUDA enabled.")
    if not build.get("USE_NCCL", False):
        raise RuntimeError(
            "Four-GPU training requires an XGBoost build with NCCL support."
        )
    info = {
        "versions": versions(),
        "visible_gpus": count,
        "CUDA_VISIBLE_DEVICES": os.environ.get("CUDA_VISIBLE_DEVICES"),
        "xgboost_build": build,
        "nvidia_smi": subprocess.check_output(["nvidia-smi"], text=True),
    }
    json_dump(info, cfg.path / "audit/gpu_preflight.json")
    return info


def _predict_distributed(client, booster, df, cfg, on_gpu):
    from xgboost import dask as dxgb
    from distributed import wait

    x, _ = dask_xy(
        df,
        cfg.path / "cache/X.npy",
        cfg,
        on_gpu,
        len(client.scheduler_info()["workers"]),
    )
    x = client.persist(x)
    wait(x)
    prediction = _as_numpy(dxgb.inplace_predict(client, booster, x).compute()).reshape(
        -1
    )
    del x
    gc.collect()
    assert len(prediction) == len(df)
    return prediction


def _delivery_frame(frame, sequences, prediction, split):
    seq = frame.seq_key.map(sequences)
    if seq.isna().any():
        raise ValueError("Missing protein sequence in prediction export.")
    return pd.DataFrame(
        {
            "smiles": frame.mol_key.to_numpy(),
            "seq": seq.to_numpy(),
            "prediction": prediction,
            "gt": frame.y.to_numpy(),
            "split": split,
        }
    )


def run_one(client, cfg, task, dataset, seed=42, on_gpu=True):
    """Same tree model as XGBClassifier/Regressor, using the distributed native API."""
    from xgboost import dask as dxgb
    from distributed import wait

    output = cfg.path / "results" / task / dataset / f"seed_{seed}"
    output.mkdir(parents=True, exist_ok=True)
    signature = fingerprint(
        {
            "prepared": json.loads((cfg.path / "prepared/manifest.json").read_text())[
                "signature"
            ],
            "features": json.loads(
                (cfg.path / "cache/feature_manifest.json").read_text()
            ),
            "model": {
                k: v
                for k, v in asdict(cfg).items()
                if k in ["num_boost_round", "max_depth", "learning_rate", "max_bin"]
            },
            "task": task,
            "dataset": dataset,
            "seed": seed,
            "backend": "cuda" if on_gpu else "cpu",
        }
    )
    if cfg.reuse_completed and (output / "metrics.json").exists():
        old = json.loads((output / "metrics.json").read_text())
        complete = all(
            (output / name).exists()
            for name in [
                "model.ubj",
                "history.json",
                "native_test_predictions.parquet",
                "common_agent_test_predictions.parquet",
                "cal_predictions.parquet",
                "metrics_by_endpoint.csv",
                "agent_cal_test_predictions.csv",
            ]
        )
        if old.get("signature") == signature and complete:
            print("Reusing completed", task, dataset, seed, flush=True)
            return old
    cohort = pd.read_parquet(cfg.path / "prepared" / f"{task}_{dataset}.parquet")
    train = cohort[cohort.part.eq("train")].sort_values("feature_row")
    cal = cohort[cohort.part.eq("cal")].sort_values("feature_row")
    test = cohort[cohort.part.eq("test")].sort_values("feature_row")
    workers = len(client.scheduler_info()["workers"])
    xtr, ytr = dask_xy(train, cfg.path / "cache/X.npy", cfg, on_gpu, workers)
    xtr, ytr = client.persist([xtr, ytr])
    wait([xtr, ytr])
    dtrain = dxgb.DaskQuantileDMatrix(client, xtr, ytr, max_bin=cfg.max_bin)
    assert len(dtrain.worker_map) == workers, (
        "Training partitions did not reach every worker."
    )
    params = {
        "objective": "binary:logistic"
        if task == "classification"
        else "reg:squarederror",
        "eval_metric": "logloss" if task == "classification" else "rmse",
        "tree_method": "hist",
        "device": "cuda" if on_gpu else "cpu",
        "max_depth": cfg.max_depth,
        "eta": cfg.learning_rate,
        "max_bin": cfg.max_bin,
        "seed": seed,
        "nthread": cfg.threads_per_worker,
        "verbosity": 1,
    }
    print(
        f"Training {task}/{dataset}: train={len(train):,}, cal={len(cal):,}, GPUs/workers={workers}",
        flush=True,
    )
    start = time.time()
    # cal is reserved: no early stopping, model selection or fitting uses cal/test.
    out = dxgb.train(
        client,
        params,
        dtrain,
        num_boost_round=cfg.num_boost_round,
        evals=[(dtrain, "train")],
        verbose_eval=25,
    )
    booster = out["booster"]
    num_trees = booster.num_boosted_rounds()
    assert num_trees == cfg.num_boost_round
    booster.save_model(output / "model.ubj")
    json_dump(out["history"], output / "history.json")
    del dtrain, xtr, ytr
    gc.collect()
    cal_prediction = _predict_distributed(client, booster, cal, cfg, on_gpu)
    cal_output = cal[["pair_id", "mol_key", "endpoint", "y", "feature_row"]].copy()
    cal_output["prediction"] = cal_prediction
    cal_output.to_parquet(output / "cal_predictions.parquet", index=False)
    reference = pd.read_parquet(cfg.path / "prepared" / f"{task}_agent.parquet")
    agent_cal = reference[reference.part.eq("cal")].sort_values("feature_row")
    agent_test = reference[reference.part.eq("test")].sort_values("feature_row")
    sequences = (
        pd.read_parquet(cfg.path / "prepared/proteins.parquet")
        .set_index("seq_key")
        .sequence
    )
    agent_cal_prediction = (
        cal_prediction
        if dataset == "agent"
        else _predict_distributed(client, booster, agent_cal, cfg, on_gpu)
    )
    delivery_cal = _delivery_frame(agent_cal, sequences, agent_cal_prediction, "cal")
    train_metric = params["eval_metric"]
    train_curve = out["history"]["train"][train_metric]
    result = {
        "signature": signature,
        "task": task,
        "dataset": dataset,
        "seed": seed,
        "backend": "cuda" if on_gpu else "cpu",
        "workers": workers,
        "num_trees": num_trees,
        "selection": "fixed_rounds_cal_and_test_not_used",
        "train_rows": len(train),
        "cal_rows": len(cal),
        "parameters": params,
        "elapsed_seconds": time.time() - start,
        "train_metric": train_metric,
        "train_first": train_curve[0],
        "train_last": train_curve[-1],
    }
    endpoint_metrics = []
    for name, frame in [("common_agent_test", agent_test), ("native_test", test)]:
        if name == "common_agent_test" or dataset != "agent":
            pred = _predict_distributed(client, booster, frame, cfg, on_gpu)
        if name == "common_agent_test":
            delivery_test = _delivery_frame(frame, sequences, pred, "test")
        result[name] = metrics(task, frame.y.to_numpy(), pred)
        saved = frame[["pair_id", "endpoint", "y", "feature_row"]].copy()
        saved["prediction"] = pred
        saved.to_parquet(output / f"{name}_predictions.parquet", index=False)
        for endpoint, sub in saved.groupby("endpoint"):
            endpoint_metrics.append(
                {
                    "evaluation": name,
                    "endpoint": endpoint,
                    **metrics(task, sub.y.to_numpy(), sub.prediction.to_numpy()),
                }
            )
    pd.DataFrame(endpoint_metrics).to_csv(
        output / "metrics_by_endpoint.csv", index=False
    )
    delivery_path = output / "agent_cal_test_predictions.csv"
    delivery_tmp = delivery_path.with_suffix(".tmp")
    pd.concat([delivery_cal, delivery_test], ignore_index=True).to_csv(
        delivery_tmp, index=False
    )
    delivery_tmp.replace(delivery_path)
    json_dump(result, output / "metrics.json")
    print("Completed", task, dataset, "trees", num_trees, flush=True)
    return result


def run_all_gpu(
    cfg,
    tasks=("classification", "regression"),
    datasets=("agent", "genesis", "combined"),
    seeds=(42,),
):
    """All four A100s train one model together; six experiments run sequentially."""
    gpu_preflight(cfg)
    validate_splits(cfg)
    assert (cfg.path / "cache/X.npy").exists(), "Run build_features first."
    from dask_cuda import LocalCUDACluster
    from distributed import Client

    completed = []
    with LocalCUDACluster(
        n_workers=cfg.n_gpus,
        threads_per_worker=cfg.threads_per_worker,
        memory_limit="auto",
        device_memory_limit=0.8,
        protocol="tcp",
        local_directory=str(cfg.path / "cache/dask"),
    ) as cluster:
        with Client(cluster) as client:
            client.wait_for_workers(cfg.n_gpus)
            devices = client.run(_worker_gpu_info)
            assert len(devices) == cfg.n_gpus
            assert (
                len({str(x["pci_bus_id"]) for x in devices.values()}) == cfg.n_gpus
            ), "Workers share a GPU."
            json_dump(devices, cfg.path / "audit/four_gpu_workers.json")
            print("Dask dashboard:", client.dashboard_link, flush=True)
            for task in tasks:
                for dataset in datasets:
                    for seed in seeds:
                        completed.append(
                            run_one(client, cfg, task, dataset, seed, on_gpu=True)
                        )
    return results_table(cfg, completed)


def results_table(cfg, completed=None):
    if completed is None:
        completed = [
            json.loads(path.read_text())
            for path in sorted((cfg.path / "results").glob("*/*/seed_*/metrics.json"))
        ]
    rows = []
    for obj in completed:
        for name in ["native_test", "common_agent_test"]:
            rows.append(
                {
                    k: obj[k]
                    for k in [
                        "task",
                        "dataset",
                        "seed",
                        "backend",
                        "workers",
                        "num_trees",
                    ]
                }
                | {k: obj.get(k) for k in ["train_metric", "train_first", "train_last"]}
                | {"evaluation": name}
                | obj[name]
            )
    result = pd.DataFrame(rows)
    if len(result):
        result.to_csv(cfg.path / "results/summary.csv", index=False)
    return result
