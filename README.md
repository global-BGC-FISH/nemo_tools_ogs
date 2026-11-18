# nemo_tools_ogs
This repository contains tools to install NEMO Ocean Engine v5.0.1 on Leonardo and G100 CINECA Clusters, to download compressed archives containing NetCDF files of initial conditions for ORCA2_ICE_PISCES configuration and set the namelist files properly, to set the namelist files for restarting the ORCA2_ICE_PISCES configuration

## Generate monthly total chlorophyll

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

## Rescale a biome mask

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
