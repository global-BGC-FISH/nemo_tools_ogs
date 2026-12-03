# NEMO installation

The scripts in this directory install and configure NEMO v5.0 and its dependencies, OASIS3-MCT and XIOS3, for the Leonardo and G100 CINECA clusters. They download and compile the packages and prepare the environment (`.env`) and architecture (`.fcm`) files needed to compile NEMO.

Replace `/absolute/path/to/ROOT_DIR` with the full path to the directory where you want NEMO installed.

## Install the NEMO tools repository

Run the following commands from the repository root on the target cluster. The optional step must come first; all required steps follow it in order. `ROOT_DIR` can contain both the `nemo_tools_ogs` repository cloned by these commands and the repositories of the installed softwares (such as NEMO, OASIS3-MCT, XIOS3, and their dependencies) cloned by the installer.

**Optional step:** if a conda, miniconda, or micromamba environment is active, deactivate it before proceeding. Skip this step if no such environment is active.

```bash
# Optional: deactivate a conda/mamba environment, if one is active
conda deactivate   # or: mamba deactivate
```

Required steps:

```bash
module purge
mkdir /absolute/or/relative/path/to/ROOT_DIR
cd /absolute/or/relative/path/to/ROOT_DIR
git clone https://github.com/global-BGC-FISH/nemo_tools_ogs.git
git switch 1-new-interface-of-build_arch-autosh
cd nemo_tools_ogs
```

## G100

Load the G100 installer module and run the installer:

```bash
module load anaconda3/2023.09-0
python3 installation/install_nemo_g100.py --root-dir /absolute/path/to/ROOT_DIR
```

## Leonardo

Load the Leonardo installer module and run the installer:

```bash
module load python/3.11.7
python3 installation/install_nemo_leonardo.py --root-dir /absolute/path/to/ROOT_DIR
```

The installer prepares the NEMO architecture files in `ROOT_DIR/nemo/arch`, including `arch-auto.env`, `arch-auto.fcm`, `arch-auto_no_oasis.env`, and `arch-auto_no_oasis.fcm`. These files configure modules and environment variables (`.env`), as well as compiler paths and build flags (`.fcm`), for the `ORCA2_ICE_PISCES` and `X3_ORCA2_ICE_PISCES` configurations.

## Compile NEMO

From the NEMO source directory, compile a configuration with `makenemo`:

```bash
cd /absolute/path/to/ROOT_DIR/nemo
./makenemo -m <ARCH> -r <CONFIG> -n <EXPERIMENT_DIR>
```

- `<ARCH>` is `auto` or `auto_no_oasis`.
- `<CONFIG>` is `ORCA2_ICE_PISCES` or `X3_ORCA2_ICE_PISCES`.
- `<EXPERIMENT_DIR>` is optional; omit `-n` to use the default `EXP00`.

Use the `auto` architecture only when `cfgs/<CONFIG>/cpp_<CONFIG>.fcm` does not contain the `key_oasis` key. For example, to compile the `ORCA2_ICE_PISCES` configuration without OASIS:

```bash
./makenemo -r ORCA2_ICE_PISCES -m auto_no_oasis
```

To select a named experiment directory:

```bash
./makenemo -r ORCA2_ICE_PISCES -m auto_no_oasis -n MY_OIP_2
```

The `-n` flag will use the argument to create a new configuration directory; for example, in this case it will create:

```
cfgs/MY_OIP_2
cfgs/MY_OIP_2/cpp_MY_OIP_2.fcm
cfgs/MY_OIP_2/BLD
cfgs/MY_OIP_2/EXP00
cfgs/MY_OIP_2/MY_SRC
cfgs/MY_OIP_2/WORK
```