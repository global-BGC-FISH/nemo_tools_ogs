#!/bin/bash
#SBATCH --job-name=manage-restart
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --threads-per-core=1
#SBATCH --mem=1GB
#SBATCH --time=15:00:00
#SBATCH --output=manage-restart-%j.out
#SBATCH --error=manage-restart-%j.err

#########################################################

# Add and adapt site-specific directives if your cluster requires them.
# Original values:
# #SBATCH --account=OGS_test2528_0
# #SBATCH --partition=dcgp_usr_prod
# #SBATCH --qos=normal

#########################################################

# Original template values:
# #SBATCH --job-name=nemo_concat
# #SBATCH --nodes=1
# #SBATCH --ntasks=1
# #SBATCH --cpus-per-task=1
# #SBATCH --threads-per-core=1
# #SBATCH --mem=1GB
# #SBATCH --time=15:00:00
# #SBATCH --output=nemo_concat.out
# #SBATCH --error=nemo_concat.err
# module load python/3.11.7
# Original manage_restart.py path:
# /leonardo_work/OGS23_PRACE_IT_1/vsciortino/nemo_tools_ogs/restarts-management/manage_restart.py
# --slurm-file submit_nemo_dtc.slurm
# --architecture auto_no_oasis
# --nemo-repo /leonardo_work/OGS23_PRACE_IT_1/NEMO_ROOT/nemo
# --experiment /leonardo_work/OGS23_PRACE_IT_1/NEMO_ROOT/nemo/cfgs/X3_ORCA2_ICE_PISCES/EXP01
# --iterations 25
# --poll-seconds 180

#########################################################

# Replace these placeholders with paths and settings for your installation.

PYTHON_MODULE="<PYTHON_MODULE>"
MANAGE_RESTART_SCRIPT="<PATH_TO_REPOSITORY>/restarts-management/manage_restart.py"
SLURM_FILE="submit_nemo_dtc.slurm"
ARCHITECTURE="auto"
NEMO_REPO="<PATH_TO_NEMO_REPOSITORY>"
EXPERIMENT="${NEMO_REPO}/cfgs/<CONFIGURATION>/<EXPERIMENT_NAME>"
ITERATIONS=10
POLL_SECONDS=300

#########################################################

module load "${PYTHON_MODULE}"
python3 "${MANAGE_RESTART_SCRIPT}" \
  --slurm-file "${SLURM_FILE}" \
  --architecture "${ARCHITECTURE}" \
  --nemo-repo "${NEMO_REPO}" \
  --experiment "${EXPERIMENT}" \
  --iterations "${ITERATIONS}" \
  --poll-seconds "${POLL_SECONDS}"