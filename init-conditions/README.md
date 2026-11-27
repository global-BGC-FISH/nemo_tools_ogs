# NEMO initialization

Use `initialize_ORCA2_I_P.py` to prepare initial-condition inputs and run settings for one NEMO experiment. The script supports `ORCA2_ICE_PISCES` and `X3_ORCA2_ICE_PISCES` on the Leonardo and G100 CINECA clusters.

## Prerequisites

- Install NEMO and XIOS first. The NEMO repository must contain `cfgs/<CONFIGURATION>/<EXPDIRNAME>` and `cfgs/SHARED`; the experiment directory defaults to `EXP00`.
- The XIOS executable without OASIS support must be available at `ROOT_DIR/xios_no_oasis/bin/xios_server.exe`, next to the NEMO repository.
- Run the commands from the root of this repository. The initialization script needs Python 3 and access to the NEMO input archive URLs.

Replace `/absolute/path/to/ROOT_DIR` with the full path to the installation root. The `--nemo-repo` argument must point to its `nemo` directory.

## Leonardo

For either supported configuration, run:

```bash
python3 init-conditions/initialize_ORCA2_I_P.py \
  --nemo-repo /absolute/path/to/ROOT_DIR/nemo \
  --configuration ORCA2_ICE_PISCES \
  --cluster leonardo
```

To initialize the other configuration, set `--configuration` to `X3_ORCA2_ICE_PISCES`.

To initialize an experiment directory with a different name, pass `--expdirname`. It accepts a directory name only, without `/` or `\\`:

```bash
python3 init-conditions/initialize_ORCA2_I_P.py \
  --nemo-repo /absolute/path/to/ROOT_DIR/nemo \
  --configuration ORCA2_ICE_PISCES \
  --cluster leonardo \
  --expdirname EXP01
```

## G100

For either supported configuration, run:

```bash
python3 init-conditions/initialize_ORCA2_I_P.py \
  --nemo-repo /absolute/path/to/ROOT_DIR/nemo \
  --configuration ORCA2_ICE_PISCES \
  --cluster g100
```

To initialize the other configuration, set `--configuration` to `X3_ORCA2_ICE_PISCES`.

## What the script prepares

The script downloads the physical and PISCES input archives if they are not already cached, extracts them under `nemo/shared_sette_inputs/`, and links their files into the selected configuration's experiment directory. It then prepares independent copies of linked XML and namelist files and updates the input paths and XML elements for the selected experiment.

It also configures the XIOS run settings, links the no-OASIS XIOS executable, and writes the cluster-specific Slurm launcher in the selected experiment directory. The script reports download, extraction, link, XML, and namelist changes when it completes.
