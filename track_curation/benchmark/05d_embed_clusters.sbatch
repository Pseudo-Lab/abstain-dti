#!/bin/bash
#SBATCH -J embed05d
#SBATCH -A rsc
#SBATCH -p cpu-core
#SBATCH -c 16
#SBATCH --mem=120G
#SBATCH -t 03:00:00
#SBATCH -o /data/hps/assoc/private/rsc/user/ybae/RSC/abstain-dti/track_curation/benchmark/logs/embed05d_%j.out
#SBATCH -e /data/hps/assoc/private/rsc/user/ybae/RSC/abstain-dti/track_curation/benchmark/logs/embed05d_%j.err

source ~/.bashrc
conda activate abstain-dti
export TMPDIR=/data/hps/assoc/private/rsc/user/ybae/tmp
export NUMBA_CACHE_DIR=/data/hps/assoc/private/rsc/user/ybae/tmp/numba_cache
cd /data/hps/assoc/private/rsc/user/ybae/RSC/abstain-dti/track_curation/benchmark
python 05d_embed_clusters.py --ligand-sample 10000 --protein-sample 0
