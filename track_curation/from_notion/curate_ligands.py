"""Curate ligands in an interaction table or join it to an existing ligand audit."""

import argparse
import csv
import gzip
import hashlib
import json
import os
import platform
import random
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cache
from itertools import zip_longest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
DELIMITERS = {".csv": ",", ".tsv": "\t", ".tab": "\t"}
CURATED_COLUMNS = ("curated_smiles", "curated_inchi", "curated_inchikey")
JOIN_ADDITIONS = (*CURATED_COLUMNS, "curation_status")
LIGAND_COLUMNS = (
    "ligand_id", "original_smiles", "canonical_original_smiles", "original_inchi",
    "original_inchikey", "original_inchi_message", "original_fragment_count",
    "original_formal_charge", "original_specified_stereo", "original_unspecified_stereo",
    "normalized_smiles", "normalization_changed", "normalized_fragment_count",
    "parent_smiles", "fragments_removed", "removed_fragment_smiles", "curated_smiles", "curated_inchi",
    "curated_inchikey", "curated_inchi_message", "curated_connectivity_block",
    "curated_formal_charge", "curated_specified_stereo", "curated_unspecified_stereo",
    "structure_changed", "inchikey_changed", "status", "curation_flags", "review_reasons",
    "processing_error",
)
GROUP_FIELDS = {
    "canonical_original_smiles": "original_graph",
    "original_inchikey": "original_inchikey",
    "curated_smiles": "curated_graph",
    "curated_inchikey": "curated_inchikey",
    "curated_connectivity_block": "curated_connectivity",
}
GROUP_COLUMNS = tuple(f"{name}_group_size" for name in GROUP_FIELDS.values()) + (
    "curated_inchikey_distinct_graphs", "curated_connectivity_distinct_inchikeys",
)
MAPPING_ADDITIONS = (
    "source_row", "ligand_id", "curated_smiles", "curated_inchikey", "curation_status",
    "curated_inchi", "curation_review_reasons",
)


@dataclass(frozen=True)
class Source:
    path: Path
    delimiter: str
    columns: tuple[str, ...]
    smiles_index: int

    @property
    def name(self):
        return uncompressed_path(self.path).stem


# Element ranges include alkali, alkaline earth, transition and post-transition metals.
METALS = (
    {3, 4, 11, 12, 13, 19, 20, 31, 37, 38, 49, 50, 55, 56, 81, 82, 83, 84, 87, 88}
    | set(range(21, 31)) | set(range(39, 49)) | set(range(57, 81)) | set(range(89, 117))
)
# Disconnected common salt ions may be removed only if the RDKit fragment catalog agrees.
COUNTERION_METALS = {3, 11, 12, 19, 20}
# Exact fragment graphs observed in the pilot, including acid and anion forms.
SUPPLEMENTAL_COUNTERION_SMILES = (
    "CC(O)C(=O)O", "CC(O)C(=O)[O-]",  # lactate
    "O=S(=O)(O)c1ccccc1", "O=S(=O)([O-])c1ccccc1",  # besylate
    "Cc1ccc(S(=O)(=O)O)cc1", "Cc1ccc(S(=O)(=O)[O-])cc1",  # tosylate
)


@cache
def smiles_parser():
    from rdkit import Chem

    params = Chem.SmilesParserParams()
    params.parseName = False
    params.strictCXSMILES = True
    return params


@cache
def parent_selection_tools():
    from rdkit import Chem
    from rdkit.Chem.MolStandardize import rdMolStandardize

    remover = rdMolStandardize.FragmentRemover("", False)
    params = rdMolStandardize.CleanupParameters()
    params.preferOrganic = True
    counterions = {
        Chem.MolToSmiles(Chem.MolFromSmiles(smiles), isomericSmiles=False)
        for smiles in SUPPLEMENTAL_COUNTERION_SMILES
    }
    basic_nitrogen = Chem.MolFromSmarts(
        "[nH0+0,nH1+1,$([N+;!H0]),$([N+0;!$(N-[C,S,P]=[O,S,N])])]"
    )
    return remover, params, counterions, basic_nitrogen


def graph_smiles(mol):
    from rdkit import Chem

    if mol.GetStereoGroups():
        return Chem.MolToCXSmiles(
            mol, Chem.SmilesWriteParams(), Chem.CXSmilesFields.CX_ENHANCEDSTEREO
        )
    return Chem.MolToSmiles(mol, isomericSmiles=True)


def identifiers(mol):
    from rdkit.Chem import rdinchi

    inchi, code, message, _, _ = rdinchi.MolToInchi(mol)
    if code in (0, 1) and inchi:
        key = rdinchi.InchiToInchiKey(inchi)
        if key:
            return inchi, key, message
    return "", "", message or f"InChI return code {code}"


def stereo_counts(mol):
    from rdkit import Chem

    units = Chem.FindPotentialStereo(mol)
    specified = sum(unit.specified == Chem.StereoSpecified.Specified for unit in units)
    return specified, len(units) - specified


def safe_parent(mol):
    """Accept one catalog-supported organic parent, or give a reason for review."""
    from rdkit import Chem
    from rdkit.Chem.MolStandardize import rdMolStandardize

    fragments = Chem.GetMolFrags(mol, asMols=True)
    if len(fragments) == 1:
        return fragments[0], False, ""
    if any(atom.GetIsotope() for atom in mol.GetAtoms()):
        return None, False, "isotopically_labeled_multicomponent"
    remover, params, counterions, basic_nitrogen = parent_selection_tools()
    retained = remover.remove(mol)
    used_supplement = False
    if len(Chem.GetMolFrags(retained)) > 1:
        remaining = Chem.GetMolFrags(retained, asMols=True)
        candidates = [fragment for fragment in remaining
                      if Chem.MolToSmiles(fragment, isomericSmiles=False)
                      not in counterions]
        if len(candidates) == 1 and candidates[0].HasSubstructMatch(basic_nitrogen):
            retained = candidates[0]
            used_supplement = True
    if not retained.GetNumAtoms():
        # The catalog can also classify a small organic ion as a removable salt.
        # Recover it only when every other component is inorganic and all match.
        organic = [fragment for fragment in fragments
                   if any(atom.GetAtomicNum() == 6 for atom in fragment.GetAtoms())]
        if len(organic) != 1 or not Chem.GetFormalCharge(organic[0]):
            return None, False, "ambiguous_multicomponent"
        retained = organic[0]
    if len(Chem.GetMolFrags(retained)) != 1:
        return None, False, "ambiguous_multicomponent"
    if not any(atom.GetAtomicNum() == 6 for atom in retained.GetAtoms()):
        return None, False, "multicomponent_without_organic_parent"
    parent = rdMolStandardize.FragmentParent(mol, params, skipStandardize=True)
    if graph_smiles(parent) != graph_smiles(retained):
        return None, False, "fragment_selection_disagreement"
    return parent, used_supplement, ""


def audit_and_curate(smiles):
    from rdkit import Chem, rdBase

    row = {
        "ligand_id": "smi_" + hashlib.sha256(smiles.encode("utf-8")).hexdigest(),
        "original_smiles": smiles,
    }
    flags, review = [], []
    with rdBase.BlockLogs():
        try:
            text = smiles.strip()
            if not text:
                row["status"] = "missing"
                review.append("missing_smiles")
            else:
                mol = Chem.MolFromSmiles(text, smiles_parser())
                if mol is None or mol.GetNumAtoms() == 0:
                    row["status"] = "invalid"
                    review.append("invalid_smiles")
                else:
                    curate_molecule(mol, row, flags, review)
        except (ValueError, RuntimeError, OverflowError) as error:
            review.append("processing_error")
            row["processing_error"] = f"{type(error).__name__}: {error}"
    row.setdefault("status", "review" if review else "curated")
    row["curation_flags"] = "|".join(flags)
    row["review_reasons"] = "|".join(review)
    return row


def curate_molecule(mol, row, flags, review):
    from rdkit import Chem
    from rdkit.Chem.MolStandardize import rdMolStandardize

    original = graph_smiles(mol)
    inchi, key, inchi_message = identifiers(mol)
    specified, unspecified = stereo_counts(mol)
    original_fragments = len(Chem.GetMolFrags(mol))
    row.update(
        canonical_original_smiles=original,
        original_inchi=inchi, original_inchikey=key, original_inchi_message=inchi_message,
        original_fragment_count=original_fragments,
        original_formal_charge=Chem.GetFormalCharge(mol),
        original_specified_stereo=specified, original_unspecified_stereo=unspecified,
    )
    if not key:
        flags.append("original_inchi_unavailable")
    if unspecified:
        flags.append("original_unspecified_stereo")
    if original_fragments > 1:
        flags.append("original_multicomponent")

    for atom in mol.GetAtoms():
        number = atom.GetAtomicNum()
        if number in METALS and (
            atom.GetDegree() or number not in COUNTERION_METALS or original_fragments == 1
        ):
            review.append("metal_or_coordination_complex")
            break
    if any(atom.GetAtomicNum() == 0 or atom.HasQuery() for atom in mol.GetAtoms()):
        review.append("dummy_or_query_atom")
    if any(atom.GetNumRadicalElectrons() for atom in mol.GetAtoms()):
        review.append("radical")
    if review:
        return

    clean = rdMolStandardize.Cleanup(mol)
    normalized = graph_smiles(clean)
    clean_fragments = len(Chem.GetMolFrags(clean))
    row.update(
        normalized_smiles=normalized, normalization_changed=int(normalized != original),
        normalized_fragment_count=clean_fragments,
    )
    if clean_fragments != original_fragments:
        review.append("cleanup_changed_fragment_count")
        return
    original_parent, original_supplement, reason = safe_parent(mol)
    if reason:
        review.append(reason)
        return
    parent, clean_supplement, reason = safe_parent(clean)
    if reason:
        review.append(reason)
        return

    parent_smiles = graph_smiles(parent)
    parent_charge = Chem.GetFormalCharge(parent)
    parent_specified, parent_unspecified = stereo_counts(parent)
    row["parent_smiles"] = parent_smiles
    if parent_charge != Chem.GetFormalCharge(original_parent):
        review.append("cleanup_changed_parent_charge")
    if (parent_specified != stereo_counts(original_parent)[0]
            or len(parent.GetStereoGroups()) != len(original_parent.GetStereoGroups())):
        review.append("cleanup_changed_parent_stereo")
    if review:
        return
    if parent_smiles != original:
        inchi, curated_key, inchi_message = identifiers(parent)
    else:
        curated_key = key
    if not curated_key:
        review.append("curated_inchi_unavailable")
        row["curated_inchi_message"] = inchi_message
        return
    if clean_fragments > 1:
        flags.append("removed_counterions_or_solvents")
        removed = [graph_smiles(fragment) for fragment in Chem.GetMolFrags(clean, asMols=True)]
        removed.remove(parent_smiles)
        row["removed_fragment_smiles"] = ".".join(sorted(removed))
    if original_supplement or clean_supplement:
        flags.append("supplemental_counterion_removed")
    if parent_unspecified:
        flags.append("curated_unspecified_stereo")
    row.update(
        fragments_removed=clean_fragments - 1,
        curated_smiles=parent_smiles, curated_inchi=inchi, curated_inchikey=curated_key,
        curated_inchi_message=inchi_message, curated_connectivity_block=curated_key[:14],
        curated_formal_charge=parent_charge, curated_specified_stereo=parent_specified,
        curated_unspecified_stereo=parent_unspecified,
        structure_changed=int(parent_smiles != original),
        inchikey_changed=int(curated_key != key) if key else "",
    )


def uncompressed_path(path):
    return path.with_suffix("") if path.suffix.lower() == ".gz" else path


def table_delimiter(path):
    delimiter = DELIMITERS.get(uncompressed_path(path).suffix.lower())
    if delimiter is None:
        raise ValueError(f"Expected a CSV, TSV, or TAB file, optionally gzip-compressed: {path}")
    return delimiter


def open_table(path, mode):
    opener = gzip.open if path.suffix.lower() == ".gz" else open
    encoding = "utf-8-sig" if mode == "rt" else "utf-8"
    return opener(path, mode, encoding=encoding, newline="")


@contextmanager
def table_rows(path, delimiter):
    with open_table(path, "rt") as handle:
        reader = csv.reader(handle, delimiter=delimiter, strict=True)
        columns = tuple(next(reader, ()))
        if (not columns or len(set(columns)) != len(columns)
                or any(not column.strip() for column in columns)):
            raise ValueError(f"Input requires unique, nonblank headers: {path}")

        def records():
            try:
                for number, row in enumerate(reader, 1):
                    if len(row) != len(columns):
                        raise ValueError(
                            f"Expected {len(columns)} fields, got {len(row)} "
                            f"in {path}, source row {number}"
                        )
                    yield row
            except csv.Error as error:
                raise ValueError(f"{path}, near line {reader.line_num}: {error}") from error

        yield columns, records()


def read_source(path, delimiter, smiles_column, reserved_columns=MAPPING_ADDITIONS):
    with table_rows(path, delimiter) as (columns, _):
        if smiles_column not in columns:
            raise ValueError(f"Missing SMILES column {smiles_column!r} in {path}")
        reserved = set(columns).intersection(reserved_columns)
        if reserved:
            raise ValueError(f"Source already contains curation columns: {sorted(reserved)}")
        return Source(path, delimiter, columns, columns.index(smiles_column))


@contextmanager
def source_rows(source):
    with table_rows(source.path, source.delimiter) as (columns, rows):
        if columns != source.columns:
            raise ValueError(f"Unexpected header in {source.path}")
        yield rows


def load_ligand_audit(path, curated_columns):
    ligands = {}
    with table_rows(path, table_delimiter(path)) as (columns, rows):
        required = ("original_smiles", *curated_columns, "status")
        missing = set(required).difference(columns)
        if missing:
            raise ValueError(f"Missing columns in {path}: {', '.join(sorted(missing))}")
        key_index, *value_indices = [columns.index(name) for name in required]
        for number, row in enumerate(rows, 1):
            original = row[key_index]
            if original in ligands:
                raise ValueError(f"{path}, source row {number}: repeated original_smiles {original!r}")
            ligands[original] = tuple(row[index] for index in value_indices)
    return ligands


def join_interactions(source, ligand_audit, output, omit_inchi=False):
    if output.exists():
        raise FileExistsError(f"Choose a new output file: {output}")
    delimiter = table_delimiter(output)
    curated_columns = tuple(name for name in CURATED_COLUMNS
                            if not omit_inchi or name != "curated_inchi")
    ligands = load_ligand_audit(ligand_audit, curated_columns)
    missing_values = ("",) * len(curated_columns) + ("unmatched",)
    counts = Counter()
    output.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(dir=output.parent, prefix=".ligand-join-") as temp:
        staging = Path(temp) / output.name
        with source_rows(source) as rows, open_table(staging, "wt") as handle:
            writer = csv.writer(handle, delimiter=delimiter)
            writer.writerow((*source.columns, *curated_columns, "curation_status"))
            for row in rows:
                curated = ligands.get(row[source.smiles_index], missing_values)
                counts[curated[-1]] += 1
                writer.writerow([*row, *curated])
        # Windows rename refuses to replace a destination that already exists.
        if os.name == "nt":
            staging.rename(output)
        else:
            output.hardlink_to(staging)

    print(f"Wrote {counts.total():,} interaction rows to {output}", flush=True)
    for status, count in sorted(counts.items()):
        print(f"  {status}: {count:,}", flush=True)


def sha256_file(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def inventory(source, source_digest):
    sequence_indices = [source.columns.index(name) for name in ("X2", "target_sequence")
                        if name in source.columns]
    type_index = (source.columns.index("measurement_type")
                  if "measurement_type" in source.columns else None)
    counts, observed, sequences, measurement_types = Counter(), set(), {}, Counter()
    with source_rows(source) as rows:
        for row in rows:
            counts[row[source.smiles_index]] += 1
            for index in sequence_indices:
                row[index] = sequences.setdefault(row[index], row[index])
            observed.add(tuple(row))
            if type_index is not None:
                measurement_types[row[type_index]] += 1
    total_rows = counts.total()
    details = {
        "filename": source.path.name,
        "sha256": source_digest,
        "rows": total_rows,
        "exact_duplicate_source_rows": total_rows - len(observed),
        "path": str(source.path),
        "columns": source.columns,
        "smiles_column": source.columns[source.smiles_index],
    }
    if type_index is not None:
        details["rows_by_measurement_type"] = dict(measurement_types)
    print(f"{source.name}: {total_rows:,} source rows, {len(counts):,} SMILES values",
          flush=True)
    return counts, details


def annotate_groups(ligands):
    counters = {
        field: Counter(row[field] for row in ligands.values() if row.get(field))
        for field in GROUP_FIELDS
    }
    graphs_by_key, keys_by_connectivity = defaultdict(set), defaultdict(set)
    for row in ligands.values():
        if row["status"] == "curated":
            key = row["curated_inchikey"]
            graphs_by_key[key].add(row["curated_smiles"])
            keys_by_connectivity[row["curated_connectivity_block"]].add(key)
    for row in ligands.values():
        for field, name in GROUP_FIELDS.items():
            value = row.get(field)
            if value:
                row[f"{name}_group_size"] = counters[field][value]
        if row["status"] == "curated":
            row["curated_inchikey_distinct_graphs"] = len(
                graphs_by_key[row["curated_inchikey"]]
            )
            row["curated_connectivity_distinct_inchikeys"] = len(
                keys_by_connectivity[row["curated_connectivity_block"]]
            )


def qc(ligands, counts):
    rows = [ligands[smiles] for smiles in counts]
    curated = [row for row in rows if row["status"] == "curated"]
    statuses = Counter(row["status"] for row in rows)
    mapped_statuses = Counter()
    review_reasons = Counter()
    flags = Counter()
    for row in rows:
        mapped_statuses[row["status"]] += counts[row["original_smiles"]]
        review_reasons.update(filter(None, row["review_reasons"].split("|")))
        flags.update(filter(None, row["curation_flags"].split("|")))
    original_keys = defaultdict(set)
    for row in curated:
        if row.get("original_inchikey"):
            original_keys[row["curated_inchikey"]].add(row["original_inchikey"])
    curated_keys = {row["curated_inchikey"] for row in curated}
    curated_graphs = {row["curated_smiles"] for row in curated}
    graphs_by_key = defaultdict(set)
    keys_by_connectivity = defaultdict(set)
    for row in curated:
        graphs_by_key[row["curated_inchikey"]].add(row["curated_smiles"])
        keys_by_connectivity[row["curated_connectivity_block"]].add(row["curated_inchikey"])
    return {
        "source_rows": counts.total(),
        "unique_original_smiles": len(rows) - statuses["missing"],
        "curated": statuses["curated"],
        "missing": statuses["missing"],
        "invalid": statuses["invalid"],
        "review": statuses["review"],
        "rows_by_status": dict(mapped_statuses),
        "normalized_changed": sum(row.get("normalization_changed", 0) for row in rows),
        "curated_changed": sum(row["structure_changed"] for row in curated),
        "inchikey_changed": sum(row["inchikey_changed"] == 1 for row in curated),
        "original_multicomponent": flags["original_multicomponent"],
        "counterions_or_solvents_removed": flags["removed_counterions_or_solvents"],
        "original_unspecified_stereo": flags["original_unspecified_stereo"],
        "curated_unspecified_stereo": flags["curated_unspecified_stereo"],
        "unique_original_inchikeys": len({
            row["original_inchikey"] for row in rows if row.get("original_inchikey")
        }),
        "unique_curated_inchikeys": len(curated_keys),
        "unique_curated_graphs": len(curated_graphs),
        "extra_smiles_per_curated_inchikey": len(curated) - len(curated_keys),
        "extra_smiles_per_curated_graph": len(curated) - len(curated_graphs),
        "curated_keys_joining_distinct_original_keys": sum(
            len(keys) > 1 for keys in original_keys.values()
        ),
        "curated_keys_with_multiple_graphs": sum(
            len(graphs) > 1 for graphs in graphs_by_key.values()
        ),
        "connectivity_blocks_with_multiple_curated_keys": sum(
            len(keys) > 1 for keys in keys_by_connectivity.values()
        ),
        "review_reasons": dict(review_reasons),
        "flags": dict(flags),
    }


def write_ligands(out, ligands, dataset, counts):
    count_column = f"{dataset}_rows"
    columns = LIGAND_COLUMNS + GROUP_COLUMNS + (count_column,)
    with (gzip.open(out / "ligands.csv.gz", "wt", encoding="utf-8", newline="",
                    compresslevel=3) as master,
          gzip.open(out / "review_queue.csv.gz", "wt", encoding="utf-8", newline="",
                    compresslevel=3) as review):
        master_writer, review_writer = (csv.DictWriter(handle, columns)
                                        for handle in (master, review))
        master_writer.writeheader()
        review_writer.writeheader()
        for smiles, row in ligands.items():
            record = {**row, count_column: counts[smiles]}
            master_writer.writerow(record)
            if row["status"] != "curated":
                review_writer.writerow(record)


def write_and_verify_mapping(out, source, ligands, expected_rows, omit_inchi=False):
    destination = out / f"{source.name}_curated.csv.gz"
    additions = tuple(name for name in MAPPING_ADDITIONS
                      if not omit_inchi or name != "curated_inchi")
    output_columns = source.columns + additions

    def mapping(row, number):
        ligand = ligands.get(row[source.smiles_index])
        if ligand is None:
            raise ValueError(f"Source changed during the run: {source.path}, row {number}")
        metadata = {
            "source_row": str(number),
            "curation_status": ligand["status"],
            "curation_review_reasons": ligand["review_reasons"],
        }
        return row + [metadata.get(name, ligand.get(name, "")) for name in additions]

    with (source_rows(source) as rows,
          gzip.open(destination, "wt", encoding="utf-8", newline="",
                    compresslevel=3) as handle):
        writer = csv.writer(handle)
        writer.writerow(output_columns)
        writer.writerows(mapping(row, number) for number, row in enumerate(rows, 1))

    verified = 0
    with (source_rows(source) as rows,
          gzip.open(destination, "rt", encoding="utf-8", newline="") as handle):
        reader = csv.reader(handle, strict=True)
        if tuple(next(reader)) != output_columns:
            raise ValueError(f"Unexpected mapping header in {destination}")
        for number, (raw, mapped) in enumerate(zip_longest(rows, reader), 1):
            if raw is None or mapped != mapping(raw, number):
                raise ValueError(f"Mapping mismatch in {destination}, row {number}")
            verified += 1
    if verified != expected_rows:
        raise ValueError(f"Source changed during the run: {source.path}")
    print(f"{source.name}: verified all {verified:,} exported rows against the source",
          flush=True)
    return {"mapping": destination.name, "verified_rows": verified}


def run(input_path, out, workers, pilot_size, *, delimiter, smiles_column, omit_inchi=False):
    from rdkit import rdBase

    if out.exists():
        raise FileExistsError(f"Choose a new output directory: {out}")
    source_digest = sha256_file(input_path)
    source = read_source(input_path, delimiter, smiles_column)
    dataset = source.name
    counts, source_details = inventory(source, source_digest)
    if pilot_size:
        rng = random.Random(20261120)
        sampled = rng.sample(sorted(counts), min(pilot_size, len(counts)))
        counts = Counter({smiles: counts[smiles] for smiles in sampled})
    ligand_strings = sorted(counts)
    ligands = {}
    with ProcessPoolExecutor(max_workers=workers) as executor:
        for number, row in enumerate(
            executor.map(audit_and_curate, ligand_strings, chunksize=128), 1
        ):
            ligands[row["original_smiles"]] = row
            if number % 10000 == 0 or number == len(ligand_strings):
                print(f"Processed {number:,}/{len(ligand_strings):,} unique values", flush=True)
    annotate_groups(ligands)
    metrics = qc(ligands, counts)
    summary = {
        "rdkit_version": rdBase.rdkitVersion,
        "python_version": platform.python_version(),
        "pilot_size": pilot_size,
        "sources": {dataset: source_details},
        "qc": {dataset: metrics},
        "combined": metrics,
        "curated_graph_overlap": {dataset: {dataset: metrics["unique_curated_graphs"]}},
        "curated_inchikey_overlap": {dataset: {dataset: metrics["unique_curated_inchikeys"]}},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent, prefix=".curation-") as temp:
        staging = Path(temp) / "output"
        staging.mkdir()
        write_ligands(staging, ligands, dataset, counts)
        if not pilot_size:
            summary["row_verification"] = {
                dataset: write_and_verify_mapping(
                    staging, source, ligands, source_details["rows"], omit_inchi
                )
            }
        (staging / "qc_summary.json").write_text(
            json.dumps(summary, indent=2) + "\n", encoding="utf-8"
        )
        if sha256_file(source.path) != source_digest:
            raise ValueError(f"Source changed during the run: {source.path}")
        staging.rename(out)
    print(f"Results saved to {out}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    input_options = parser.add_mutually_exclusive_group(required=True)
    input_options.add_argument("--input", type=Path,
                               help="Local .csv, .tsv, or .tab file, optionally ending in .gz.")
    input_options.add_argument("--input-tsv", type=Path, help="Local tab-delimited file.")
    parser.add_argument("--smiles-column", default="ligand_smiles",
                        help="Header of the SMILES column (default: %(default)s).")
    parser.add_argument("--ligands", type=Path, metavar="AUDIT",
                        help="Join the input to an existing ligand audit such as ligands.csv.gz.")
    parser.add_argument("--output", type=Path,
                        help="New curation output directory, or a new table file when joining.")
    parser.add_argument("--omit-inchi", action="store_true",
                        help="Omit full InChI from the interaction export.")
    parser.add_argument("--workers", type=int)
    parser.add_argument("--pilot-size", type=int, default=0,
                        help="Sample this many distinct SMILES values and skip the row export.")
    args = parser.parse_args()
    if (args.workers is not None and args.workers < 1) or args.pilot_size < 0:
        parser.error("Use at least one worker and a nonnegative pilot size.")
    if args.ligands and args.output is None:
        parser.error("--output is required when joining with --ligands.")
    if args.ligands and (args.workers is not None or args.pilot_size):
        parser.error("--workers and --pilot-size apply only when curating ligands.")

    input_path = (args.input or args.input_tsv).absolute()
    try:
        delimiter = "\t" if args.input_tsv else table_delimiter(input_path)
        if args.ligands:
            source = read_source(input_path, delimiter, args.smiles_column, JOIN_ADDITIONS)
            join_interactions(source, args.ligands, args.output, args.omit_inchi)
        else:
            out = args.output or ROOT / f"{uncompressed_path(input_path).stem}_structural_curation"
            workers = args.workers or min(8, os.cpu_count() or 1)
            run(input_path, out, workers, args.pilot_size, delimiter=delimiter,
                smiles_column=args.smiles_column, omit_inchi=args.omit_inchi)
    except (OSError, EOFError, ValueError, csv.Error) as error:
        parser.exit(1, f"{parser.prog}: {error}\n")
    except ModuleNotFoundError as error:
        if error.name == "rdkit":
            parser.exit(1, f"{parser.prog}: RDKit is required to curate ligands.\n")
        raise


if __name__ == "__main__":
    main()
