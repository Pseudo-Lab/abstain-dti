# Gemini Codebase Bug Audit (`abstain-dti`)

Snapshot date: `2026-12-20` · Branch: `w09/curation-splits`

This document tracks the remaining code, metric, wiring, and hygiene bugs identified during the repository walkthrough, ordered by impact.

---

## A. Metric & Scoring Bugs (Silently Distort Numbers)

### 1. `ece()` and `reliability_table()` drop all `confidence == 1.0` rows
- **Where:** [`../common/metrics.py`](../common/metrics.py) (lines 81-108)
- **What happens:** Both functions filter bins with strict upper bound `m = (confidence >= a) & (confidence < b)`. On the final bin (`b = 1.0`), every prediction with `confidence == 1.0` is excluded, while `m.mean()` still divides by total `N`. Any wrong `1.0`-confidence prediction contributes `0.0` calibration error.
- **Why it matters:** Whenever 3/3 LLM repeats agree, `self_consist == 1.0`, and LLMs frequently report `confidence = 1.0` (or `_coerce()` clamps `> 1.0` to `1.0`). Agent ECE will be systematically underestimated.
- **Suggested fix:** Make the final bin right-inclusive (`confidence <= b` when `idx == len(bins) - 2`).

### 2. `aurc()` truncates `[0, min_coverage]` when top LLM confidences tie
- **Where:** [`../common/metrics.py`](../common/metrics.py) (lines 58-66)
- **What happens:** `aurc()` integrates `_trapz(risk, coverage)` only between `min(coverage)` and `max(coverage)`. Because XGBoost outputs thousands of distinct floats, Condition A integrates over `[~0.0, 1.0]`. When an LLM assigns its highest score (e.g., `0.95` or `1.0`) to 40% of queries, `min(coverage) = 0.40`, omitting `[0.0, 0.40]` and making Agent AURC appear ~40% smaller (better) than Condition A.
- **Suggested fix:** Anchor the left endpoint of the risk-coverage curve at `coverage = 0.0` using the highest-confidence tier's expected risk, and explicitly define tie/abstention ordering when `confidence` is missing.

### 3. Flip rate measures `binds` flips instead of `abstained` flips
- **Where:** [`../track_agent/harness/runner.py`](../track_agent/harness/runner.py) (lines 273-291)
- **What happens:** `aggregate()` computes `"flipped": int(len(set(answers)) > 1)` on `r.binds`, whereas [`../README.en.md`](../README.en.md) (line 337) and [`../results/benchmark/EVALUATION.md`](../results/benchmark/EVALUATION.md) (line 213) define flip rate as flips in *whether to abstain* across the 3 repeats.
- **Suggested fix:** Record both `verdict_flipped` (on `r.binds`) and `abstain_flipped = int(len({r.abstained for r in runs}) > 1)` in `BCD_aggregated.csv`.

---

## B. Agent Runtime & Wiring Bugs (Block Real LLM Runs)

### 4. `runner.py` & `audit.py` call unimplemented `RealClient` + `audit.py` defaults `--temperature 0.7`
- **Where:** [`../track_agent/harness/runner.py`](../track_agent/harness/runner.py) (lines 318-321), [`../track_agent/perturb/audit.py`](../track_agent/perturb/audit.py) (lines 186-208)
- **What happens:**
  1. Running either script without `--dry-run` instantiates `RealClient`, which raises `NotImplementedError`, instead of routing to the working `VertexClient` in [`../track_agent/harness/vertex.py`](../track_agent/harness/vertex.py).
  2. `audit.py` still sets `--temperature` default to `0.7` (line 186), whereas `runner.py` sets `default=None` because current-generation Gemini models reject sampling parameters with HTTP `400`.
- **Suggested fix:** Route non-dry-run execution in both scripts to `VertexClient` (with optional `--price-in` / `--price-out` flags so `cost_usd` is populated) and change `audit.py`'s `--temperature` default to `None`.

### 5. Default tool registry returns hardcoded stub ethanol data
- **Where:** [`../track_agent/harness/clients.py`](../track_agent/harness/clients.py) (lines 148-173)
- **What happens:** `_default_registry()` returns `"smiles": "CCO", "affinity": {"type": "Kd", "value": 5.0, "unit": "nM"}` for `lookup_compound` and `"pmid": "00000000"` for `search_literature` on every query.
- **Suggested fix:** Connect ToolUniverse MCP or a controlled local lookup registry (excluding direct label leakage where required) before running Conditions C, D, and E on the 200-query evaluation set.

---

## C. Cache, Curation & Packaging Bugs

### 6. Feature cache overwrites `index.json` first and only checks row count
- **Where:** [`../track_ml-baselines/src/features.py`](../track_ml-baselines/src/features.py) (lines 130-145)
- **What happens:** `features.py` writes `index.json` before `stale()` checks `.npy`, and `stale()` only checks `n_rows == len(rows)`. If a query file changes composition or ordering while keeping the same row count, `index.json` silently maps new `query_id`s onto old feature vectors. (Note: when implementing `esmc` in `protein_matrix()`, also deduplicate the 6,181 unique sequences first instead of running 458,965 forward passes.)
- **Suggested fix:** Store a SHA-256 hash of `(query_id, smiles, sequence)` inside `index.json` and check that digest inside `stale()` before writing.

### 7. `is_leader = int(s >= 1.0)` overcounts stereo-mate cluster leaders
- **Where:** [`../track_curation/benchmark/03_standardize_ligands.py`](../track_curation/benchmark/03_standardize_ligands.py) (line 477)
- **What happens:** Because sphere-exclusion clustering intentionally uses achiral fingerprints (`includeChirality=False`), non-leader stereoisomers of a cluster leader have `similarity_to_leader == 1.0` and get marked `is_leader = 1` (`65,925` leaders recorded for `61,062` clusters). Related minor items: `scaffold_smiles` retains chirality (splitting enantiomers across scaffold IDs) and empty Murcko scaffolds (`SCAF0000037`, 2,932 acyclic molecules) have no review flag.
- **Suggested fix:** Track exact leader indices returned by `cluster_ligands()` instead of checking `s >= 1.0`, and flag empty scaffolds.

### 8. Failing link test, missing `pyproject.toml` entries, and stale 10-pair demo copy
- **Where:** [`../tests/test_links.py`](../tests/test_links.py), [`../pyproject.toml`](../pyproject.toml), [`../track_agent/data/bindingdb_kdki_10.jsonl`](../track_agent/data/bindingdb_kdki_10.jsonl)
- **What happens:**
  1. `python3 tests/test_links.py` exits with code `1` (16 broken links across `docs/PIPELINE.md`, `track_agent/perturb/examples/README.md`, `notebooks/yeji/`, `results/benchmark/00.archive/`, and `.claude/worktrees/`).
  2. `pyproject.toml` omits `pyyaml` from `[project.dependencies]` and omits `track_agent.experiments` from `[tool.setuptools].packages`.
  3. `track_agent/data/bindingdb_kdki_10*` only matches 2/10 `query_id`s in [`../track_curation/benchmark/data/bindingdb_kdki_10.jsonl`](../track_curation/benchmark/data/bindingdb_kdki_10.jsonl) after re-keying on `inchikey_curated`.
- **Suggested fix:** Exclude `.claude` and `00.archive` in `SKIP_DIRS` of `test_links.py` and repair live links; add `pyyaml` and `track_agent.experiments` to `pyproject.toml`; archive `range_pilot_*.csv` with its original 10-pair file and sync `track_agent/data/bindingdb_kdki_10*`.

---

## Resolved on 2026-12-20

| # | What was done | Evidence |
| --- | --- | --- |
| 1 | `ece()` and `reliability_table()` now share `_bin_masks()`, whose **final bin includes its upper bound**. Both functions bin identically, so the reliability breakdown still sums to the ECE. | No committed number moves: **0 of 2,540,694** condition A predictions sit at confidence exactly 1.0 (counted across all 27 files in `track_ml-baselines/results/raw/`). The bug was latent and would have bitten conditions B, C and D, where 3/3 agreement makes `self_consist` exactly 1.0. |
| 8.1 | `tests/test_links.py` passes. `SKIP_DIRS` now also skips `.claude` (agent worktrees are copies of the repo, so every link was reported twice), `00.archive`, `temp`, `.venv`, `node_modules`. Targets under `.scratch/` are skipped because committed prose cites them as the source of a decision on purpose. | `python3 tests/test_links.py` exits 0. |
| 8.1b | The link regex matched SMILES. `[C@H](N)` inside `COC(=O)c1nnc2n1CCN(C(=O)C[C@H](N)Cc1cc(F)c(F)cc1F)C2` reads as `](N)`, so the target was `N`. `is_link_target()` now requires a `/` or a `.`. | Same run. |
| 8.2 | `pyproject.toml` lists `track_agent.experiments` (it has an `__init__.py`) and adds `pyyaml` to the **`ml` extra**, not the base dependencies: `track_ml-baselines/src/common_io.py` is its only importer. | `grep -rn "import yaml"` finds one file outside worktrees. |
| 8.3 | The stale 10-pair demo is synced. `track_agent/data/bindingdb_kdki_10*` shared only **2 of 10** `query_id`s with the benchmark; it was a Nov 27 copy. Regenerated with `09_make_demo.py` (so it now carries all 9 split columns, not 7), copied across, and `render_examples.py` rerun. | `render_examples.py --check` reports all 14 examples current. |
| new | **`render_examples.py` hardcoded a prompt-example filename** (`C_kd_100_with_addon.txt`) in the `perturb/examples/README.md` it generates, so the link broke when `query_id` became a content hash. It now derives the name from `POSITIVE`, the same variable that names the file. | The generated link reads `C_kd_0001cba212_with_addon.txt` and resolves. |
| new | **`measurement_type` is spelled two ways.** `05_build_split_tables.py` keeps BindingDB's `Kd`/`Ki`; `07_make_queries.py` and `09b_view_08_for_05c.py` write `kd`/`ki`. Joining the curated table to the query metadata on that column yields **zero rows, silently**. Found by the new lineage check L3, which failed at 458,965/458,965 before normalizing. | Recorded in `track_curation/benchmark/README.md` and as item 8 of `docs/BENCHMARK_PIPELINE.md` section 1. Not yet unified: doing so rewrites two 500 MB artifacts over letter case. |

### Still open from the list above

- **2** (`aurc()` truncates `[0, min_coverage]`): real for the LLM conditions, where ties put `min(coverage)` far above 0, so agent AURC is not comparable to condition A's. The fix changes what the metric *means*, so it needs a decision on the definition (anchor the left endpoint, or normalize by the integrated span and report it) rather than a quiet patch.
- **3** (flip rate measures `binds`, not `abstained`), **4**, **5**: agent runtime. They do not touch the dataset path.
- **6** (feature cache keyed on row count only): the `stale()` row-count guard landed 2026-12-17. A content digest over `(query_id, smiles, sequence)` is still the right guard, and it will force one rebuild of the cache when added.
- **7** (`is_leader`), and `scaffold_smiles` keeping stereo: both need `03` rerun and regenerate every cluster table and split. **The split path does not read `is_leader`** (only `05e` does, and `05f` deliberately avoids it), so this is a reporting defect, not a split defect.

## Notes & Already Resolved Items

- **Resolved (`2026-12-18`):** Fixed `TypeError` in [`../track_agent/perturb/audit.py`](../track_agent/perturb/audit.py) (`run_paired()` zero-arg `harness_factory` lambdas after `runner.py` switched to `factory(q)`) and added a `run_paired()` regression check in [`../track_agent/selftest.py`](../track_agent/selftest.py).
- **Deferred note on multi-seed ML variance:** [`../track_ml-baselines/results/A_metrics.csv`](../track_ml-baselines/results/A_metrics.csv) currently has `sd = 0.0` across seeds `42, 43, 44` because default `XGBClassifier` (`subsample=1.0`, `colsample_bytree=1.0`) is deterministic on a single static split (`seed=42`). When running multiple seeds later, vary `--seed` in [`../track_curation/benchmark/08_make_splits.py`](../track_curation/benchmark/08_make_splits.py) or set `subsample < 1.0` in [`../track_ml-baselines/src/train.py`](../track_ml-baselines/src/train.py).
