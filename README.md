# nemo_tools_ogs
This repository contains tools to install NEMO Ocean Engine v5.0.1 on Leonardo and G100 CINECA Clusters, to download compressed archives containing NetCDF files of initial conditions for ORCA2_ICE_PISCES configuration and set the namelist files properly, to set the namelist files for restarting the ORCA2_ICE_PISCES configuration

## Installation 

To install NEMO and the suite of packages necessary to run and compile it on Leonardo and G100 CINECA Clusters, follow the steps below.

The scripts in the installation directory do the following operations:
1. download and compile the OASIS3-MCT and XIOS3 packages
2. download the NEMO package
3. prepare the shell scripts (.env files) to load the modules needed for NEMO compilation
4. prepare the script containing paths and compilation flags (.fcm files) used during the NEMO compilation

### G100

1. deactivate the conda or miniconda or micromamba python environments, if previously activated
2. unload all modules with module purge
3. load the Leonardo-specific modules required by the installer
    (the script will also set up the environment for OASIS3-MCT, XIOS3 and NEMO): 
    module load anaconda3/2023.09-0
4. choose an installation directory and use the full path to launch the script install_nemo_g100.py
   python3 installation/install_nemo_g100.py --root-dir <ROOT_DIR>

### Leonardo

1. deactivate the conda or miniconda or micromamba python environments, if previously activated
2. unload all modules with module purge
3. load the Leonardo-specific modules required by the installer
    (the script will also set up the environment for OASIS3-MCT, XIOS3 and NEMO):
    module load python/3.11.7
4. choose an installation directory and use the full path to launch the script install_nemo_leonardo.py
   python3 installation/install_nemo_leonardo.py --root-dir <ROOT_DIR>

This installer configures the OASIS3-MCT, XIOS3 and NEMO v5.0 build environment for the CINECA Leonardo cluster, creates the `nemo_env.sh` and `nemo_env_no_oasis.sh` files and sets up the NEMO architecture files required for the ORCA2_ICE_PISCES configuration.

The installer prepares the architecture files needed to start the compilation of NEMO for one of these configurations:
- ORCA2_ICE_PISCES
- X3_ORCA2_ICE_PISCES

These files are saved in the <ROOT_DIR>/nemo/arch directory with extensions .env for modules and environment variables and .fcm for compilation flags and compiler paths.
arch-auto.env
arch-auto.fcm
arch-auto_no_oasis.env
arch-auto_no_oasis.fcm

To compile NEMO with one of the two configurations selected by the "-r" flag, launch the following command from the <ROOT_DIR>/nemo directory.

./makenemo -m <arch> -r <CONFIG> -n <EXPERIMENT_DIR>

- the "-m" flag selects the architecture
<arch> {auto, auto_no_oasis}
- the "-r" flag selects the configuration
<CONFIG> {ORCA2_ICE_PISCES, X3_ORCA2_ICE_PISCES}
- the "-n" flag selects the experiment directory

Select the "auto" architecture if and only if the <ROOT_DIR>/nemo/cfgs/<CONFIG>/cpp_<CONFIG>.fcm does not show the "key_oasis" key.

Examples

It will create a directory <ROOT_DIR>/nemo/ORCA2_ICE_PISCES/EXP00
 ./makenemo -r ORCA2_ICE_PISCES -m auto_no_oasis

 It will create a directory <ROOT_DIR>/nemo/cfgs/MY_OIP_2/EXP00
 ./makenemo -r ORCA2_ICE_PISCES -m auto_no_oasis -n MY_OIP_2

## Initialization

The initialization/initialize_ORCA2_I_P.py script initializes one of the two allowed configurations:
<CONFIG>  {ORCA2_ICE_PISCES, X3_ORCA2_ICE_PISCES}
<CLUSTER> {leonardo, g100}
It does the following operations:
- checks the existence of the <ROOT_DIR>/nemo/cfgs/<CONFIG>/EXP00  directory
- downloads and extract the ORCA2_ICE_v5.0.0 and ORCA2_INPUTS_PISCES_v5.0.0 archives (if they are not already present in the shared_sette_inputs directory)
- creates links to the archive files in the "experiment directory"
- updates several XML files to initialize XIOS
- updates several namelist files

Usage
python3 initialization/initialize_ORCA2_I_P.py --nemo-repo <ROOT_DIR>/nemo --configuration <CONFIG> --cluster <CLUSTER>

## Restart management

## Post-processing data

### Generate monthly total chlorophyll

`postproc/generate_monthly_total_chl.py` requires Python and netCDF4:

```text
python postproc/generate_monthly_total_chl.py --expdir /absolute/path/EXP00 --prefixout ORCA2
```

The experiment directory must exist and end in `EXPNN`, where `NN` is two
digits. For each `ORCA2_1m_YYYY0101_YYYY1231_ptrc_T.nc` containing both `NCHL`
and `DCHL`, the script writes
`PREFIX_1m_YYYY0101_YYYY1231_CHL_TOT.nc` in that directory, replacing any
existing output of that name. Missing input variables are reported and skipped;
if no eligible inputs are found, the command fails. `CHL_TOT` is the
element-wise sum multiplied by 1000, in mgChl/m3. Missing values in either
input remain missing in the output.

### Compute regional monthly total chlorophyll means

`postproc/compute_regional_total_chl_means.py` requires Python, NumPy, pandas
and netCDF4:

```text
python postproc/compute_regional_total_chl_means.py --expdir /absolute/path/EXP00 --bmaskspath /absolute/path/biomes_masks_scaled.nc --masktype mean
```

`--masktype` is `mean` (the default) or `core`. The mask file must contain both
`MeanMaskScaled` and `CoreMaskScaled`. The script processes
`POST_1m_YYYY_CHL_TOT.nc` files with `CHL_TOT` and matching y/x
sizes. It reports and skips files missing the variable or with mismatched
sizes; if none qualify, it fails. Each selected file must contain exactly 12
time records and at least one depth.

The output `POST_mask_MASKTYPE_1m_YYYY_CHL_TOT_means.csv`
is written in the experiment directory, replacing an existing file. Its 17
rows correspond in order to regions 1 through 17, and its 12 columns, headed
1 through 12, correspond to the months. Means are unweighted across valid
surface pixels (`deptht` index 0). Masked and non-finite chlorophyll values
are excluded; a region/month without valid pixels is blank.

### Plot regional monthly total chlorophyll means

`postproc/plot_regional_total_chl_means.py` requires Python, NumPy and
Matplotlib:

```text
python postproc/plot_regional_total_chl_means.py --expdir /absolute/path/EXP00 --masktype mean --year all --dispose overlap
```

`--masktype` defaults to `mean` and also accepts `core`. `--year` is `all`
or a 1- to 4-digit year (padded with zeros). The script reads matching
`POST_mask_MASKTYPE_1m_YYYY_CHL_TOT_means.csv` files and writes
`POST_mask_MASKTYPE_1m_YEAR_CHL_TOT_means.png` in the experiment
directory, replacing an existing image. With `--year all`, `--dispose` is
required: `overlap` overlays the years using progressively darker red for
later years, while `concatenate`
places the available years consecutively in chronological order, with
year labels on the x-axis. The concatenated plot is saved separately as
`POST_mask_MASKTYPE_1m_all_CHL_TOT_means_concatenate.png`. No intervals
are inserted for years without a CSV file. `--dispose` cannot be used with a
specific year; if supplied, it is ignored with a warning. Each figure contains
17 region plots; missing CSV values
appear as gaps. No map insets are drawn.

For a single year or overlapping years, `--satcompare /absolute/path/satellite.csv`
adds a blue CMEMS line to each region plot. The CSV must have region headers
`1` through `17` and 357 daily data rows. Daily positions follow the template:
0 through 356 on the 360-day axis. The option is ignored with a warning in
concatenate mode.

`--bfmcompare /absolute/path/bfm.csv` similarly adds a green BFM line to
single-year and overlapping plots. Its CSV must have region headers `1`
through `17` and 12 monthly data rows. The option is ignored with a warning
in concatenate mode. Output names include `_satcmp` and/or `_bfmcmp` when
the corresponding comparisons are plotted.

### Plot original and scaled biome masks

`postproc/plot_masks.py` requires Python, NumPy, Matplotlib and netCDF4:

```text
python postproc/plot_masks.py --origmask /absolute/path/original.nc --scaledmasks /absolute/path/scaled.nc --masktype mean
```

`--masktype` is `mean` or `core`. The corresponding `MeanMask` and
`MeanMaskScaled` or `CoreMask` and `CoreMaskScaled` variables must be present
and two-dimensional. The script writes `biome_masks_MASKTYPE.png` in the
current directory, replacing an existing image. The original grid is on the
left and the scaled grid on the right, shown by grid index with a shared
discrete palette for regions 1–17. Missing and out-of-range values are blank;
out-of-range values generate a warning.

### Rescale a biome mask

`postproc/scale_mesh_mask.py` transfers the 17 biome categories from an
original NetCDF map onto a reference grid. It requires Python, NumPy and
netCDF4:

```text
python postproc/scale_mesh_mask.py --originalmap ORIGINAL_MAP.nc --referencemap REFERENCE_MAP.nc
```

The original must contain `MeanBiomes` or `BiomesMask`. If a `year` dimension
exists, the first year is used and written to `original_mesh_mask.nc` without
the year dimension. Both maps must contain either `lon` and `lat`, or
`nav_lon` and `nav_lat`; coordinates may be 1D axes or 2D grids. The result,
`scaled_mesh_mask.nc`, contains 2D `lon`, `lat` and integer `BiomesMask`
variables on the reference grid. These output files are written in the current
directory and existing outputs are overwritten; input files are never overwritten.

The reference must contain `tmask` with `time_counter`, `nav_lev`, and horizontal
grid dimensions. Its only time record and surface level (`nav_lev` index 0)
select the reference cells: biome values are computed only where `tmask == 1`.
Other cells, including missing `tmask` values, are missing in `BiomesMask`;
the output coordinates retain the complete reference grid.

On a rectilinear original grid, the nearest longitude and latitude are selected
independently. On a curvilinear grid, the nearest source coordinate pair is
selected by Euclidean distance in degrees of longitude and latitude. Longitude
distances wrap at 360 degrees in both cases. Missing source categories remain
missing, as do reference cells with invalid coordinates. The script warns
separately when the original and reference x or y sizes are equal. Fractional
biome values are rounded to the nearest integer; exact half-integers are
rounded to the nearest even integer.
