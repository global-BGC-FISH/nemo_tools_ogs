#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
    printf 'Usage: %s EXPERIMENT_DIR MPI_PROCESSES\n' "$0" >&2
    exit 2
fi

experiment_dir=$1
mpi_processes=$2

if [[ ! -d $experiment_dir ]]; then
    printf 'Experiment directory not found: %s\n' "$experiment_dir" >&2
    exit 2
fi

if [[ ! $mpi_processes =~ ^[1-9][0-9]*$ ]]; then
    printf 'MPI_PROCESSES must be a positive integer: %s\n' "$mpi_processes" >&2
    exit 2
fi

shopt -s nullglob
for ((rank = 1; rank < mpi_processes; rank++)); do
    printf -v rank_label '%04d' "$rank"
    pattern="^trajectory_icebergs_[0-9]{8}-[0-9]{8}_${rank_label}\\.nc$"
    for file in "$experiment_dir"/trajectory_icebergs_????????-????????_"$rank_label".nc; do
        if [[ ${file##*/} =~ $pattern ]]; then
            rm -- "$file"
            printf 'Removed %s\n' "$file"
        fi
    done
done
