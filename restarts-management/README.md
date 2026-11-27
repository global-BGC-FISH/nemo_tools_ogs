# NEMO restart management

These scripts support classic NetCDF restart files for the `ORCA2_ICE_PISCES` and `X3_ORCA2_ICE_PISCES` configurations. Set `NEMO_REPO` to the NEMO source directory and `EXPERIMENT` to the selected experiment directory, for example:

```text
NEMO_REPO=/path/to/ROOT_DIR/nemo
EXPERIMENT=/path/to/ROOT_DIR/nemo/cfgs/X3_ORCA2_ICE_PISCES/EXP01
```

## Run NEMO once

For one NEMO run, copy only `template_submit_nemo_dtc.slurm` into the selected experiment directory. Customize its Slurm options and runtime settings for the cluster and experiment. Remove the `_@RUN_INDEX@` suffix from the job name, output filename, and error filename: the run-index token is filled in by `manage_restart.py` and is not used for a single direct submission.

You may rename the customized file by removing the `template_` prefix; for example, use `submit_nemo_dtc.slurm`. Submit it from the experiment directory:

```bash
cd /path/to/ROOT_DIR/nemo/cfgs/X3_ORCA2_ICE_PISCES/EXP01
sbatch submit_nemo_dtc.slurm
```

## Prepare one continuation with `restart_nemo.py`

Run this after the current NEMO run has completed and the expected classic NetCDF restart pieces are available:

```bash
python3 /path/to/nemo_tools_ogs/restarts-management/restart_nemo.py --architecture auto_no_oasis --nemo-repo /path/to/ROOT_DIR/nemo --experiment /path/to/ROOT_DIR/nemo/cfgs/X3_ORCA2_ICE_PISCES/EXP01
```

Arguments:

- `--architecture` (mandatory): `auto` or `auto_no_oasis`.
- `--nemo-repo` (mandatory): path to the NEMO source repository.
- `--experiment` (mandatory): experiment directory, either an absolute path or a path relative to the NEMO repository, such as `cfgs/X3_ORCA2_ICE_PISCES/EXP01`.
- `--ntstep-to-add` (optional): positive number of time steps to add. If omitted, the script reads the `std` value from the `nn_itend` comment in `namelist_ref`.

The script rebuilds the restart files and updates the continuation namelists. Relaunch NEMO only after it completes successfully and verifies the rebuilt outputs and namelist updates.

## Run multiple consecutive NEMO jobs

For an automated sequence, copy both templates and customize them:

1. Copy `template_submit_nemo_dtc.slurm` into the experiment directory, keeping `@RUN_INDEX@` in its job name and output/error filenames. The manager replaces it with a three-digit run number. Rename the file to `submit_nemo_dtc.slurm` if desired.
2. Copy `template_submit_manage_restart.slurm` to a convenient submission directory, then set its paths, Python module, architecture, iteration count, and polling interval. You may rename it to `submit_manage_restart.slurm`.
3. Set `SLURM_FILE` in the manager Slurm script to the exact basename of the NEMO run script in the experiment directory. For example, if that file is `submit_nemo_dtc.slurm`, set `SLURM_FILE="submit_nemo_dtc.slurm"`. The supplied manager template uses this value by default.
4. Ensure the manager Slurm script requests one node and one processor, then submit it with `sbatch`.

Example manager job script, following `template_submit_manage_restart.slurm`:

```bash
#!/bin/bash
#SBATCH --job-name=manage-restart
#SBATCH --nodes=1
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=1
#SBATCH --threads-per-core=1
#SBATCH --time=15:00:00

module load python/3.11.7
python3 /path/to/nemo_tools_ogs/restarts-management/manage_restart.py \
  --slurm-file submit_nemo_dtc.slurm \
  --architecture auto_no_oasis \
  --nemo-repo /path/to/ROOT_DIR/nemo \
  --experiment /path/to/ROOT_DIR/nemo/cfgs/X3_ORCA2_ICE_PISCES/EXP01 \
  --iterations 25 \
  --poll-seconds 180
```

Submit the manager script from the directory where you saved it:

```bash
sbatch submit_manage_restart.slurm
```

`manage_restart.py` submits the NEMO run script, waits for completion, and then runs `restart_nemo.py` before submitting the next run. Its `--iterations` option defaults to 10 and `--poll-seconds` defaults to 300. Update the account, partition, quality-of-service, time, memory, and module settings as required by your cluster.
