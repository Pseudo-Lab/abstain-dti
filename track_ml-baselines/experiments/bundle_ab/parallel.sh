#!/usr/bin/env bash
set -eu
out=$1
pids=()
for group in 'random cold_both cold_both_cluster' 'cold_drug cold_drug_cluster' 'cold_target cold_target_cluster' 'temporal cold_scaffold'; do
    gpu=${#pids[@]}
    CUDA_VISIBLE_DEVICES=$gpu python -u experiment.py "$out" $group > "$out/worker_$gpu.log" 2>&1 &
    pids+=($!)
done
status=0
for pid in "${pids[@]}"; do wait "$pid" || status=1; done
exit "$status"
