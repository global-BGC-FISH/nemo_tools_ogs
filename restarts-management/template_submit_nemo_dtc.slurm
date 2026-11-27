#!/bin/bash
# Copy this file into the selected experiment directory as `submit_nemo_dtc.slurm`:
# <NEMO_REPO>/cfgs/<CONFIGURATION>/<EXPERIMENT_NAME>/
# manage_restart.py looks for --slurm-file inside the experiment directory.
#
# Customize these cluster-specific settings for your Slurm site:
# --account, --partition, and --qos may have different names or may not be needed.
# Check the cluster limits and adjust --time and --mem for your job.
#
# Performance tuning:
# --ntasks and the MPI process counts below control the NEMO/XIOS rank split.
# Keep --ntasks equal to the sum of the mpirun -np counts (24 + 8 = 32 here).
# You may tune these counts, --cpus-per-task, and OMP settings for your run,
# while staying within the resources requested and supported by your configuration.
# The @RUN_INDEX@ token is replaced by manage_restart.py; keep it in the job/log names.

#SBATCH --job-name=nemo_dtc_@RUN_INDEX@
#SBATCH --nodes=1
#SBATCH --ntasks=32
#SBATCH --cpus-per-task=1
#SBATCH --threads-per-core=1
#SBATCH --mem=100GB
#SBATCH -t 01:00:00
#SBATCH --account=OGS_test2528_0
#SBATCH --partition=dcgp_usr_prod
#SBATCH --qos=normal
#SBATCH --out=nemo_dtc_@RUN_INDEX@.out
#SBATCH --err=nemo_dtc_@RUN_INDEX@.err

ROOTDIR="$(dirname "$(dirname "$(dirname "$(dirname "$(pwd -P)")")")")"
ulimit -s "unlimited"
echo "$SLURM_CPUS_PER_TASK"
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
export OMP_PROC_BIND=true
echo "Restart run index: ${RESTART_RUN_INDEX}"

module purge
source "$ROOTDIR/nemo_env_no_oasis.sh"
mpirun -np 24 ./nemo : -np 8 ./xios_server.exe