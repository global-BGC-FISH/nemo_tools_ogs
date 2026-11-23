#!/usr/bin/env python3
from pathlib import Path
import sys
import numpy as np
from netCDF4 import Dataset


FILL_VALUE = np.int32(-2147483648)  # Define a fill value for the output NetCDF file

def main(argv=None):
    input_file = Path("/leonardo_work/OGS23_PRACE_IT_1/vsciortino/Time_Varying_Biomes.MITgcm_2.8.nc")
    print(f"File exists: {input_file.exists()}")
    print(f"Reading NetCDF file: {input_file}")
    try:
        
        with Dataset(input_file, "r") as original_multiple_biome_masks:
            dims = original_multiple_biome_masks.dimensions
            print(f"Dimensions: {dims}")
            vars = original_multiple_biome_masks.variables
            print(f"Variables: {list(vars.keys())}")
            print(f"Variable details:")
            for var_name, var in vars.items():
                print(f"  {var_name}: {var.shape} {var.dtype}")
            mean_biomes = original_multiple_biome_masks.variables["MeanBiomes"][:]
            core_biomes = original_multiple_biome_masks.variables["CoreBiomes"][:]
            print(f"Mean Biomes shape: {mean_biomes.shape}")
            print(f"Core Biomes shape: {core_biomes.shape}")

            if "lon" not in vars or "lat" not in vars:
                print("Error: 'lon' or 'lat' variable not found in the NetCDF file.", file=sys.stderr)
                return 1
            lon = np.ma.asarray(vars['lon'][:], dtype=np.float64)
            lat = np.ma.asarray(vars['lat'][:], dtype=np.float64)
            print(f"Longitude shape: {lon.shape}, Latitude shape: {lat.shape}")
            print(f"Longitude range: {lon.min()} to {lon.max()}")
            print(f"Latitude range: {lat.min()} to {lat.max()}")
            print(f"lon: {lon.ndim} dimensions, lat: {lat.ndim} dimensions")

            dims_mb = list(vars['MeanBiomes'].dimensions)
            dims_cb = list(vars['CoreBiomes'].dimensions)
            print(f"Mean Biomes dimensions: {dims_mb}")
            print(f"Core Biomes dimensions: {dims_cb}")
            if dims_mb != dims_cb:
                print("Error: Mean Biomes and Core Biomes dimensions do not match.", file=sys.stderr)
                return 1
            if "year" in dims_mb and len(dims_mb) > 2 and "year" in dims_cb and len(dims_cb) > 2:
                print(f"Year dimension found in Mean Biomes dimensions")
                print(f"Year dimension found in Core Biomes dimensions")
                selection = []
                for dim in dims_mb:
                    print(f"Processing dimension: {dim}, size: {len(dims[dim])}")
                    if dim == "year":
                        print(f"Year dimension size: {len(dims[dim])}")
                        if len(dims[dim]) == 0:
                            raise ValueError("original map has an empty year dimension")
                        selection.append(0)
                    else:
                        print(f"Adding slice(None) for dimension: {dim}")
                        # None or slice(None) to select all indices along that dimension;
                        # they transform into slice(None,None,None) when converted to a tuple, which is what we want for slicing
                        selection.append(slice(None))
                #selection = selection[::-1]  # Reverse the selection to match the order of dimensions in the NetCDF file
                selection = tuple(selection)
                print(f"Selection for slicing: {selection}")
                mean_biomes_1yr = np.ma.asarray(mean_biomes[tuple(selection)], dtype=np.float64)
                core_biomes_1yr = np.ma.asarray(core_biomes[tuple(selection)], dtype=np.float64)
                print(f"Mean Biomes (1 year) shape: {mean_biomes_1yr.shape}")
                print(f"Core Biomes (1 year) shape: {core_biomes_1yr.shape}")
                
                print("MeanBiomes fill value:", mean_biomes_1yr.fill_value)

                fill_mean = 9.9690e36
                print(f"MeanBiomes fill value from attribute: {fill_mean}")
                mean_biomes_1yr_masked = np.ma.masked_where(mean_biomes_1yr > fill_mean, mean_biomes_1yr)
                mean = np.ma.masked_invalid(mean_biomes_1yr_masked)
                print("masked mean:", np.ma.count(mean.mask))
                print("mean > 1e30:", np.ma.count(mean > 1e30))

                fill = 1.e30
                count = np.ma.count(mean_biomes_1yr > mean_biomes_1yr.fill_value)
                print(f"Number of pixels higher than fill value {fill}: {count}")
                print("MeanBiomes masked count:", np.count_nonzero(np.ma.getmaskarray(mean_biomes_1yr)))
                
                print("CoreBiomes fill value:", core_biomes_1yr.fill_value)

                fill_core = 9.9690e36
                print(f"CoreBiomes fill value from attribute: {fill_core}")
                core_biomes_1yr_masked = np.ma.masked_where(core_biomes_1yr > fill_core, core_biomes_1yr)
                core = np.ma.masked_invalid(core_biomes_1yr_masked)
                print("masked core:", np.ma.count(core.mask))
                print("core > 1e30:", np.ma.count(core > 1e30))

                fill = 1.e30
                count = np.ma.count(core_biomes_1yr > core_biomes_1yr.fill_value)
                print(f"Number of pixels higher than fill value {fill}: {count}")
                print("CoreBiomes masked count:", np.count_nonzero(np.ma.getmaskarray(core_biomes_1yr)))

                sys.exit(0)

                same = np.ma.equal(mean_biomes_1yr, core_biomes_1yr)
                print("Are the arrays equal?", same)

                output_file = input_file.parent / "biomes_masks_1yr.nc"
                with Dataset(output_file, "w", format="NETCDF4") as dataset:
                    dataset.createDimension("y", mean_biomes_1yr.shape[0])
                    dataset.createDimension("x", mean_biomes_1yr.shape[1])
                    lon_var = dataset.createVariable("lon", "f8", ("y", "x"), fill_value=np.nan)
                    lat_var = dataset.createVariable("lat", "f8", ("y", "x"), fill_value=np.nan)

                    meanmask_var = dataset.createVariable("MeanMask", "i4", ("y", "x"), fill_value=FILL_VALUE)
                    coremask_var = dataset.createVariable("CoreMask", "i4", ("y", "x"), fill_value=FILL_VALUE)
                    lon_var.long_name = "Longitude"
                    lat_var.long_name = "Latitude"
                    meanmask_var.long_name = "Mean Biome Mask"
                    coremask_var.long_name = "Core Biome Mask"
                    meanmask_var.units = "1"
                    coremask_var.units = "1"
                    meanmask_var.coordinates = "lon lat"
                    coremask_var.coordinates = "lon lat"

                    lon_var.units = "degrees_east"
                    lat_var.units = "degrees_north"
                    meanmask_var.coordinates = "lon lat"
                    coremask_var.coordinates = "lon lat"
                    lon_var[:] = lon
                    lat_var[:] = lat
                    meanmask_var[:] = np.ma.masked_equal(mean_biomes_1yr, FILL_VALUE)
                    coremask_var[:] = np.ma.masked_equal(core_biomes_1yr, FILL_VALUE)

    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    sys.exit(main())