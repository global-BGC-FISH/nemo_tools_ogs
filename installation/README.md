# NEMO installation

The scripts in this directory install and configure NEMO v5.0 and its dependencies, OASIS3-MCT and XIOS3, for the Leonardo and G100 CINECA clusters. They download and compile the packages and prepare the environment (`.env`) and architecture (`.fcm`) files needed to compile NEMO.

Run the commands below from the repository root on the target cluster. Replace `/absolute/path/to/ROOT_DIR` with the full path to the directory where you want NEMO installed. If a conda, miniconda, or micromamba environment is active, deactivate it before proceeding.

## G100

Load the G100 installer module and run the installer:

```bash
module purge
module load anaconda3/2023.09-0
python3 installation/install_nemo_g100.py --root-dir /absolute/path/to/ROOT_DIR
```

## Leonardo

Load the Leonardo installer module and run the installer:

```bash
module purge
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