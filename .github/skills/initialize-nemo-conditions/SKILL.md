---
name: initialize-nemo-conditions
description: 'Create, update, or test the NEMO initial-conditions setup script for ORCA2_ICE_PISCES and X3_ORCA2_ICE_PISCES, including SETTE forcing downloads, PISCES tracer maps, EXP00 links, and namelist path updates.'
argument-hint: 'Describe the NEMO repository, target configuration, and initialization issue.'
---

# NEMO Initial Conditions

## When to Use

- Implement or maintain `init-conditions/initialize_ORCA2_I_P.py`.
- Prepare initial physical forcing and PISCES tracer inputs for `ORCA2_ICE_PISCES` or `X3_ORCA2_ICE_PISCES`.
- Diagnose archive, symbolic-link, XML, or namelist path problems in the initialization workflow.

## Procedure

1. Read the repository instructions, `README.md`, nearby installation scripts, and `restarts-management/restart_nemo.py` plus its tests. Follow existing CLI, error-reporting, and Python conventions. Keep the new script in `init-conditions/` and accept exactly the two supported configuration names; resolve and validate the selected NEMO repository and its `cfgs/<configuration>/EXP00` directory before modifying it.

2. Reuse the Fortran-aware namelist parsing behavior from `restart_nemo.py`: `_split_fortran_comment` must distinguish `!` inside quoted strings from comments, and `_value_bounds` must preserve quoted values. `_find_assignment` currently requires exactly one matching assignment, so do not use it unchanged for repeated `cn_dir` entries. Extend or factor the parser to enumerate assignments and select by the associated comment text, preserving whitespace, quote style, inline comments, and line endings. Test repeated keys and comments containing punctuation before applying edits.

3. Create `nemo/shared_sette_inputs/`. The specification names two archives and provides these URLs; download an archive only when that archive file is absent:
   - `ORCA2_ICE_v5.0.0.tar.gz` from `https://gws-access.jasmin.ac.uk/public/nemo/sette_inputs/r5.0.0/ORCA2_ICE_v5.0.0.tar.gz`
   - `ORCA2_INPUTS_PISCES_v5.0.0.tar.gz` from `https://gws-access.jasmin.ac.uk/public/nemo/sette_inputs/extras/ORCA2_INPUTS_PISCES_v5.0.0.tar.gz`

   Extract each archive into its correspondingly named directory under `shared_sette_inputs`. Inspect archive members before extraction, prevent paths escaping the destination, handle command/network failures clearly, and make repeated runs safe. Do not invent a third archive if none is specified.

4. In the selected `EXP00`, create the two correspondingly named input directories. For every file in each extracted tree, create a symbolic link at the matching relative path in the corresponding `EXP00` directory. Preserve subdirectories when present. Existing links that already point to the intended source are a no-op; do not silently replace conflicting regular files or links.

5. For `*.xml` files and `namelist_*ref` entries in the selected `EXP00`, replace symbolic links with independent copies of same-named files from `cfgs/SHARED/`. Only act on symbolic links, verify the shared source exists, and ensure copying does not write through a link into `cfgs/SHARED`. Leave regular files alone.

6. Update only the selected configuration's `EXP00` files. In `domain_def_nemo.xml`, replace every `zoom_domain` with `extract_domain` and report the number changed; a pristine file is expected to contain 128 occurrences. In `axis_def_nemo.xml`, replace `zoom_axis` with `extract_axis` and report the number changed; a pristine file is expected to contain one occurrence. Make these substitutions idempotent; report zero on a rerun rather than duplicating or reverting the changes. Check expected pristine-file counts without rejecting an already-initialized experiment.

7. Update namelists by assignment name and Fortran comment, never by fixed line number or unrestricted text replacement:
   - In `namelist_cfg`, change the `cn_dir` value from `./` to `./ORCA2_ICE_v5.0.0/` for the eight physical-forcing comments specified in the request (T-S, bulk, chlorophyll, runoff, waves, drag coefficient, geothermal, and iwm data). Set `cn_domcfg` to `./ORCA2_ICE_v5.0.0/ORCA_R2_zps_domcfg`.
   - In `namelist_ref`, update the `cn_dir` assignment whose comment identifies the SST/SSS data location to `./ORCA2_ICE_v5.0.0/`.
   - In `namelist_pisces_ref`, update all three `cn_dir` assignments whose comment identifies the dynamical files location to `./ORCA2_INPUTS_PISCES_v5.0.0/`. Do not substitute edits to `namelist_pisces_cfg`; the requested source of truth is the reference file.
   - In `namelist_top_cfg`, prefix the file paths with `ORCA2_INPUTS_PISCES_v5.0.0/` for `sn_trcdta(1,2,3,5,7,10,14,23)`, `sn_trcsbc(5,7,14,23)`, and `sn_trccbc(1,2,5,7,10,14,23)`. For `sn_trcdta`, update both the data-file path and the weights path. Change only the relevant path fields and avoid adding the prefix twice on reruns.

8. For `sali_ref_clim_monthly.nc`, `resto.nc`, `eddy_viscosity_3D.nc`, and `eddy_viscosity_2D.nc`, inspect the actual archive contents and the selected experiment's `namelist_*ref` files to determine their intended source and path-setting assignment. Confirm whether each file belongs to the physical archive before editing paths. Keep the files in their original extracted archive; update only the matching reference-namelist paths to point into `./ORCA2_ICE_v5.0.0/` when that source is confirmed. Do not guess a variable name or modify `*_cfg` files for this step.

9. Keep runtime writes confined to `nemo/shared_sette_inputs/` and the chosen `cfgs/<configuration>/EXP00/`. Preserve the source archives and extracted originals. Validate prerequisites before making namelist edits; stage edits and replace files safely where practical. Report the selected configuration, downloads/extractions, link and file counts, XML replacement counts, namelist files changed, and actionable errors. Never modify the other configuration's `EXP00` or `cfgs/SHARED` source files.

## Validation

- Add focused tests using temporary NEMO repository fixtures for both supported configurations. Mock network/download and archive operations where needed; do not require access to JASMIN in unit tests.
- Verify missing archives are downloaded, existing archives are not, extraction destinations and symlink targets are correct, and rerunning the script does not duplicate paths or overwrite unrelated files.
- Verify replacement selection uses assignment names plus comments, handles repeated keys, quoted `!` characters, and preserves unrelated namelist text.
- Verify each XML replacement count and the four moved-file references, including that the archive copies remain in place.
- Verify a missing archive member, shared replacement source, or required assignment fails clearly without editing unrelated files.
- Run the focused initialization tests, then the existing restart tests (`python -m unittest discover -s restarts-management -p "test_*.py"`). Review the final diff to confirm runtime changes are limited to the selected experiment and shared input cache.