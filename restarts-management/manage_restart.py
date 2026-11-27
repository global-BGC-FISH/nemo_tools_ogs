#!/usr/bin/env python3
"""Run NEMO ORCA2_ICE_PISCES or X3_ORCA2_ICE_PISCES in a chain of Slurm jobs.

Intended to be run inside a Slurm job that uses one node and one processor
(`--nodes=1`, `--ntasks=1`, `--cpus-per-task=1`, `--threads-per-core=1`).

See `template_submit_manage_restart.slurm` for a job-script template.

For each of the N iterations (default 10):
1. submit the Slurm script (located in the experiment directory) with sbatch,
   replacing `@RUN_INDEX@` with the three-digit loop index and exporting it as
   `RESTART_RUN_INDEX`;
2. poll the job state at the configured interval (default 300 seconds);
3. if the job FAILED (any final state other than COMPLETED) exit the loop with an error;
4. if it COMPLETED, run restart_nemo.py to prepare the next continuation.

Arguments:
    --slurm-file (mandatory): Slurm script name located inside the experiment directory.
    --architecture (mandatory): NEMO architecture, typically `auto` or `auto_no_oasis`.
    --nemo-repo (mandatory): Path to the NEMO repository directory.
    --experiment (mandatory): Path to the experiment directory.
    --iterations (optional, default 10): Number of submit/wait/restart cycles.
    --poll-seconds (optional, default 300): Seconds between job-state checks.
"""

import argparse
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

POLL_SECONDS = 300
ITERATIONS = 10
RESTART_SCRIPT = Path(__file__).resolve().with_name("restart_nemo.py")

# Job states that mean the job is still queued/running (or about to be).
ACTIVE_STATES = {
    "PENDING", "RUNNING", "CONFIGURING", "COMPLETING", "SUSPENDED",
    "REQUEUED", "RESIZING", "SIGNALING", "STAGE_OUT", "STOPPED",
}


def log(message):
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {message}", flush=True)


def submit_job(slurm_file, experiment, run_index):
    """Submit the indexed job from the experiment directory and return its job id."""
    padded_index = f"{run_index:03d}"
    token = "@RUN_INDEX@"
    try:
        with slurm_file.open("r", encoding="utf-8", newline="") as stream:
            template = stream.read()
    except OSError as error:
        raise RuntimeError(f"Could not read Slurm template {slurm_file}: {error}") from error
    if token not in template:
        raise RuntimeError(f"Slurm template {slurm_file} is missing the {token} placeholder")

    temporary_script = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            suffix=".slurm",
            prefix=f".{slurm_file.stem}.{padded_index}.",
            dir=experiment,
            delete=False,
        ) as stream:
            temporary_script = Path(stream.name)
            stream.write(template.replace(token, padded_index))
    except OSError as error:
        if temporary_script is not None:
            try:
                temporary_script.unlink()
            except FileNotFoundError:
                pass
            except OSError as cleanup_error:
                raise RuntimeError(
                    f"Could not remove incomplete Slurm script {temporary_script}: {cleanup_error}"
                ) from cleanup_error
        raise RuntimeError(f"Could not prepare indexed Slurm script: {error}") from error

    try:
        try:
            result = subprocess.run(
                [
                    "sbatch",
                    "--parsable",
                    f"--export=ALL,RESTART_RUN_INDEX={padded_index}",
                    temporary_script.name,
                ],
                cwd=experiment,
                capture_output=True,
                text=True,
            )
        except OSError as error:
            raise RuntimeError(f"Could not run sbatch: {error}") from error
    finally:
        try:
            temporary_script.unlink()
        except OSError as error:
            raise RuntimeError(
                f"Could not remove temporary Slurm script {temporary_script}: {error}"
            ) from error
    if result.returncode != 0:
        raise RuntimeError(f"sbatch failed: {result.stderr.strip()}")
    return result.stdout.strip().split(";")[0]


def job_state(job_id):
    """Return the job state, or None if it cannot be determined right now."""
    result = subprocess.run(
        ["squeue", "-h", "-j", job_id, "-o", "%T"], capture_output=True, text=True
    )
    state = result.stdout.strip().splitlines()
    if result.returncode == 0 and state:
        return state[0].strip()
    # Job left the queue: ask the accounting database for the final state.
    result = subprocess.run(
        ["sacct", "-j", job_id, "-X", "-n", "-P", "-o", "State"],
        capture_output=True, text=True,
    )
    state = result.stdout.strip().splitlines()
    if result.returncode == 0 and state:
        return state[0].split()[0].strip()
    return None


def wait_for_job(job_id, poll_seconds):
    """Block until the job reaches a final state and return it."""
    while True:
        time.sleep(poll_seconds)
        state = job_state(job_id)
        log(f"Job {job_id} state: {state}")
        if state is not None and state not in ACTIVE_STATES:
            return state


def run_restart(args):
    restart_command = [
        "python3", str(RESTART_SCRIPT),
        "--architecture", args.architecture,
        "--nemo-repo", str(args.nemo_repo),
        "--experiment", str(args.experiment),
    ]
    command = [
        "bash", "-lc", 'module load python/3.11.7 && exec "$@"',
        "manage_restart", *restart_command,
    ]
    log("Running: " + " ".join(command))
    return subprocess.run(command).returncode


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--slurm-file", required=True,
                        help="Slurm script name (inside the experiment directory), e.g. submit_nemo_dtc.slurm")
    parser.add_argument("--architecture", required=True, help="e.g. auto_no_oasis")
    parser.add_argument("--nemo-repo", required=True, type=Path, help="NEMO repository directory")
    parser.add_argument("--experiment", required=True, type=Path, help="Experiment (EXP00) directory")
    parser.add_argument("--iterations", type=int, default=ITERATIONS, help="Number of loops (default 10)")
    parser.add_argument("--poll-seconds", type=int, default=POLL_SECONDS,
                        help="Seconds between job checks (default 300)")
    args = parser.parse_args(argv)

    if not args.nemo_repo.is_dir():
        parser.error(f"nemo-repo is not a directory: {args.nemo_repo}")
    if not args.experiment.is_dir():
        parser.error(f"experiment is not a directory: {args.experiment}")
    slurm_file = args.experiment / args.slurm_file
    if not slurm_file.is_file():
        parser.error(f"Slurm file not found: {slurm_file}")

    for i in range(1, args.iterations + 1):
        log(f"=== Iteration {i}/{args.iterations} ===")
        try:
            job_id = submit_job(slurm_file, args.experiment, i)
        except RuntimeError as exc:
            log(str(exc))
            return 1
        log(f"Submitted job {job_id}")

        state = wait_for_job(job_id, args.poll_seconds)
        if state != "COMPLETED":
            log(f"Job {job_id} ended with state {state}: exiting loop.")
            return 1

        if run_restart(args) != 0:
            log("restart_nemo.py failed: exiting loop.")
            return 1

    log("All iterations completed successfully.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
