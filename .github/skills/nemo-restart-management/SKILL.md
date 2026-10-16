---
name: nemo-restart-management
description: 'Use when implementing, updating, or validating the Python automation for NEMO restart management in ORCA2_ICE_PISCES or X3_ORCA2_ICE_PISCES, including rebuild_nemo, MPI restart files, and namelist updates.'
argument-hint: 'Describe the NEMO repository, experiment directory, and restart-management change'
---

# NEMO Restart Management

## When to Use

- Implement or change the Python tool under `restarts-management/` that prepares NEMO restart files and namelists.
- Diagnose a failed classic NetCDF restart rebuild for `ORCA2_ICE_PISCES` or `X3_ORCA2_ICE_PISCES`.
- Validate continuation settings before restarting a NEMO experiment.

## Procedure

1. Inspect repository instructions, the existing `restarts-management/` files, and the NEMO repository layout before editing. Reuse established CLI, Python, and error-handling conventions. Do not assume the NEMO source is the current tools repository.
2. Confirm the implementation supports classic NetCDF restart files (not XIOS output) and both named configurations. Keep configuration-specific paths derived from the supplied experiment path rather than hard-coding `ORCA2_ICE_PISCES/EXP00`.
3. Define and validate the CLI inputs: architecture (`auto` or `auto_no_oasis`), NEMO repository path, experiment path, and optional `ntstep_to_add`. When supplied, require `ntstep_to_add` to be a positive integer. Treat an experiment path beginning with `cfgs/` and lacking a leading slash as relative to the NEMO repository; otherwise resolve it as a full path. Reject paths that do not identify a supported experiment under the supplied repository.
4. Resolve all paths and expected files before destructive actions. Report invalid inputs and missing prerequisites clearly. Do not use `shell=True`; invoke external commands as argument lists with the NEMO repository as the working directory.
5. Ensure both `tools/REBUILD_NEMO/BLD/bin/rebuild_nemo.exe` and `tools/REBUILD_NEMO/BLD/bin/mpp_rebuild_nemo.exe` exist. If either is missing, remove `tools/REBUILD_NEMO/BLD`, remove any remaining one of those executables, and run `tools/maketools -m <architecture> -j4 -n REBUILD_NEMO`. Check the command's exit status and re-check both executables before continuing.
6. Parse `cn_exp` and `nn_itend` from the experiment's `namelist_cfg`, and parse the MPI process count from the `Number of mpi processes:` line in `ocean.output`. Handle whitespace and Fortran namelist comments deliberately; fail with a useful message if a required value is absent or malformed. Format the restart iteration as eight digits and each MPI rank from `0` through `n_MPI - 1` as four digits.
7. Before invoking any rebuild, verify every rank file exists for all four families: `_restart_ice_`, `_restart_icb_`, `_restart_trc_`, and `_restart_`. Collect and report missing files together, then stop without running a partial rebuild if any are absent.
8. Before invoking rebuild, check whether any of the four expected unpadded `.nc` output files already exists. If any exists, print `Output rebuild già esistente; i seguenti file saranno sovrascritti:` followed by the existing paths, then continue. Run `tools/REBUILD_NEMO/rebuild_nemo` once for each unpadded prefix, in the order in `RESTART_FAMILIES`. Pass `n_MPI` as the process count. Check each return code and verify that each corresponding unpadded `.nc` output exists before proceeding to namelist edits.
9. Update the experiment's `namelist_ice_ref`, `namelist_top_ref`, and `namelist_ref` while preserving unrelated content and comments. Prefer targeted, case-insensitive assignment updates that retain the existing file formatting, and write changes atomically where practical. Required values:
   - `namelist_ice_ref`: `cn_icerst_in = "<cn_exp>_<padded_nn_itend>_restart_ice"`.
   - `namelist_top_ref`: `ln_rsttr = .true.` and `cn_trcrst_in = "<cn_exp>_<padded_nn_itend>_restart_trc"`.
   - `namelist_ref`: `nn_it000 = <original nn_itend + 1>`, `nn_itend = <original nn_itend + ntstep_to_add>`, `ln_rstart = .true.`, `nn_rstctl = 2`, `cn_ocerst_in = "<cn_exp>_<padded_nn_itend>_restart"`, and `cn_icbrst_in = "<cn_exp>_<padded_nn_itend>_restart_icb"`.
10. If `ntstep_to_add` is omitted, extract the integer from the `namelist_ref` comment on the `nn_itend` assignment, in the form `std <integer>` inside parentheses (for example, `! last time step (std 5840)`). If the value cannot be extracted, stop before changing any namelist and explain how to provide the CLI override. Use the original `nn_itend` from `namelist_cfg` as the base for both continuation iteration calculations and for the padded restart filenames.
11. Validate the complete workflow with focused tests or fixtures for both supported configuration paths, absolute and repository-relative experiment paths, zero-padded ranks and iteration, missing rank files, missing build executables, failed subprocesses, both `ntstep_to_add` sources, and exact namelist results. Avoid requiring a real NEMO compilation in unit tests by mocking subprocesses; run an integration check only when a NEMO installation is available.
12. Summarize the command-line usage, files changed, rebuild results, and continuation values. Make clear that NEMO can be relaunched only after all required outputs and namelist updates have been verified.

## Safety and Quality Checks

- Never delete directories or files outside `tools/REBUILD_NEMO/BLD` and the specifically named remaining rebuild executable during the rebuild-tool recovery step.
- Validate all input files and missing rank pieces before rebuilding; warn when existing outputs will be overwritten, and validate rebuilt output before editing namelists.
- Keep namelist edits limited to the requested assignments. Preserve comments and unrelated settings, and avoid leaving partially written files if an update fails.
- Report failures with the relevant path or command and stop rather than claiming the experiment is ready to restart.
- Do not introduce support for XIOS-generated restarts unless explicitly requested.