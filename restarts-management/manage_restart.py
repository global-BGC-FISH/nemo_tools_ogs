#!/usr/bin/env python3
"""Run NEMO ORCA2_ICE_PISCES or X3_ORCA2_ICE_PISCES in a chain of Slurm jobs.

Intended to be run inside a `screen` session. For each of the N iterations (default 10):
1. submit the Slurm script (located in the experiment directory) with sbatch;
2. poll the job state every 10 minutes;
3. if the job FAILED (any final state other than COMPLETED) exit the loop with an error;
4. if it COMPLETED, run restart_nemo.py to prepare the next continuation.

Example:
    screen -S x3oip
    python3 manage_restart.py --slurm-file submit_nemo_dtc.slurm \
        --architecture auto_no_oasis \
        --nemo-repo /leonardo_work/OGS23_PRACE_IT_1/NEMO_ROOT/nemo \
        --experiment /leonardo_work/OGS23_PRACE_IT_1/NEMO_ROOT/nemo/cfgs/X3_ORCA2_ICE_PISCES/EXP00

    screen -S oip
    python3 manage_restart.py --slurm-file submit_nemo.slurm \
        --architecture auto_no_oasis \
        --nemo-repo /leonardo_work/OGS23_PRACE_IT_1/NEMO_ROOT/nemo \
        --experiment /leonardo_work/OGS23_PRACE_IT_1/NEMO_ROOT/nemo/cfgs/ORCA2_ICE_PISCES/EXP00
"""

import argparse
import subprocess
import sys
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


def submit_job(slurm_file, experiment):
    """Submit the job from the experiment directory and return the job id."""
    result = subprocess.run(
        ["sbatch", "--parsable", slurm_file.name],
        cwd=experiment, capture_output=True, text=True,
    )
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
            job_id = submit_job(slurm_file, args.experiment)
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
