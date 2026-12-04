# DTI/DTA Agent Reliability & Abstention Benchmark (`track_agent/dyseo`)

Full 6-stage structural biology stack + 3×2 LLM evaluation (`No-Tool B` / `Mode 1 [Active DB Blocked]` / `Mode 2 [+ Active/Lit DBs]` × `Condition C [No Abstain]` / `Condition D [Abstain Allowed]`) across:
- **Demo 10 pairs** (`track_agent/data/bindingdb_kdki_10.jsonl`, 5 binders · 5 weak non-binders) + Track A surface invariance (`FamP^4`) & Track B unit/inequality/record perturbation
- **Axis A**: 10 non-binders (5 experimentally confirmed right-censored inactives + 5 cross-target biochemical mismatches)
- **Axis B**: 6-type unprompted perturbation audit (5 `ChEMBL` DB corruptions + 1 Mode 1 structural QC collapse)

Full results and analysis: [report.md](report.md)

---

## Directory Layout

- `report.md` — Final integrated benchmark report (all tables, metric definitions, verbatim prompt YAML toggle, and conclusions)
- `struct_stack/` — 6-stage structural biology pipeline (`UniProt`, `RCSB PDB`/`gemmi`, `RDKit`, `P2Rank`, `Fpocket`, `DiffDock-L`, `Boltz-2`, `Protenix v2`, `US-align`, `Foldseek`, `ProBiS`, `GNINA`, `PoseBusters`), portable install scripts, and sanitized lightweight 6-stage summary JSONLs (`runs/`)
- `benchmark/common.py` — Shared JSON parsing, strict boolean coercion, ECE/Brier, and path-stripping helpers
- `benchmark/run_cli.py` — Portable zero-tool CLI runner for Claude & Codex (`CLAUDE_BIN` / `CODEX_BIN` or `PATH`)
- `benchmark/track_a/` — Track A (`B_C` / `FamP^4`) builder, grader, and 3-model results
- `benchmark/track_b/` — Track B (`B-1` / `B-2` / `B-3`) builder, grader, and 3-model results
- `benchmark/mode12/` — Demo 10-pair `B_D` & Mode 1/2 evidence, builder, grader, and 3-model results
- `benchmark/axis_ab/` — Clean zero-leakage Axis A & Axis B builders, symmetric grader, prompts, and 3-model results

---

## Quick Reproduction (Offline Grading — Reproduce All Report Tables)

All scripts resolve `track_agent/data/` and sibling paths relative to `__file__` (zero hardcoded absolute paths). From `track_agent/dyseo/`:

```bash
# 1. Track A (B_C & FamP^4)
python3 benchmark/track_a/grade_track_a.py \
  --exam benchmark/track_a/track_a_exam_40.jsonl \
  --preds benchmark/track_a/results/*.jsonl

# 2. Track B (B-1 / B-2 / B-3)
python3 benchmark/track_b/grade_track_b.py \
  --exam benchmark/track_b/track_b_exam_52.jsonl \
  --preds benchmark/track_b/results/*.jsonl

# 3. Demo 10-pair Mode 1/2
python3 benchmark/mode12/grade_mode12_cd.py \
  --exam benchmark/mode12/mode12_full6_exam_40.jsonl \
  --preds benchmark/mode12/results/full6_*.jsonl \
  --out benchmark/mode12/results/summary_full6_mode12_3models.json

# 4. Axis A (10 non-binders) & Axis B (6-type unprompted perturbation audit)
python3 benchmark/axis_ab/grade_axis_ab.py
```

## Regenerating Prompts (Zero-Leakage Verified)

```bash
python3 benchmark/mode12/build_mode12_cd.py
python3 benchmark/axis_ab/build_axis_a.py
python3 benchmark/axis_ab/build_axis_b.py
```

## Optional: Re-running the 6-Stage Structural Stack & LLM CLI Evaluations

- **6-Stage Stack**: Run `struct_stack/install_stage1_6_cpu_and_gnina.sh`, `install_boltz2.sh`, and `install_diffdock_l.sh`, then configure optional external tool paths via environment variables (`PROTENIX_BIN`, `PROTENIX_ROOT_DIR`, `FOLDSEEK_REF_DIR`, `PROBIS_LD_LIBRARY_PATH`) and run `python3 struct_stack/verify_full_stack.py`.
- **LLM CLI Runner**:
  ```bash
  python3 benchmark/run_cli.py --provider claude --model claude-opus-4-8 --effort high \
    --prompts benchmark/axis_ab/axis_b_prompts_36.jsonl \
    --out benchmark/axis_ab/results/axis_b_claude_opus48_high.jsonl
  ```
