#!/usr/bin/env python3
import argparse
from pathlib import Path
import sys
import numpy as np
from netCDF4 import Dataset

FILL_VALUE = np.int32(-2147483648)


def nearest_axis(source, target, longitude=False):
    """Find the indices of the nearest points in the source array for each point in the target array.
    Parameters:
        source (numpy.ndarray): The source array of coordinates.
        target (numpy.ndarray): The target array of coordinates.
        longitude (bool): If True, treat the coordinates as longitudes and wrap around at 360 degrees.
    Returns:
        numpy.ndarray: The indices of the nearest points in the source array for each point in the target array."""
    # Use a chunked approach to avoid excessive memory usage for large arrays.
    result = np.empty(target.size, dtype=np.intp)
    for start in range(0, target.size, 1024):
        delta = np.abs(target[start:start + 1024, None] - source[None, :])
        if longitude:
            delta = np.abs((delta + 180.0) % 360.0 - 180.0)
        result[start:start + 1024] = np.argmin(delta, axis=1)
    return result


def scale_mask(source_lon, source_lat, source_mask, target_lon, target_lat, target_wet):
    """Scale a mask from a source mesh to a target mesh using nearest neighbor mapping.
    Parameters:
        source_lon (numpy.ndarray): The longitude coordinates of the source mesh.
        source_lat (numpy.ndarray): The latitude coordinates of the source mesh.
        source_mask (numpy.ndarray): The mask values of the source mesh.
        target_lon (numpy.ndarray): The longitude coordinates of the target mesh.
        target_lat (numpy.ndarray): The latitude coordinates of the target mesh.
        target_wet (numpy.ndarray): A boolean array indicating which points in the target mesh are wet.
    Returns:
        numpy.ndarray: The scaled mask values for the target mesh."""
    if source_mask.shape != source_lon.shape:
        raise ValueError("original mask shape does not match its coordinates")
    result = np.full(target_lon.shape, FILL_VALUE, dtype=np.int32)
    target_valid = target_wet
    source_valid = np.isfinite(source_lon) & np.isfinite(source_lat)
    if not np.any(source_valid):
        raise ValueError("original map has no valid coordinates")
    x = target_lon[target_valid]
    y = target_lat[target_valid]
    if (np.all(source_valid)
            and np.array_equal(source_lon, np.broadcast_to(source_lon[0:1, :], source_lon.shape))
            and np.array_equal(source_lat, np.broadcast_to(source_lat[:, 0:1], source_lat.shape))):
        # The source mesh is a regular grid, so we can use a more efficient nearest neighbor search.
        # Find the indices of the nearest points in the source grid.
        i = nearest_axis(source_lon[0], x, longitude=True)
        j = nearest_axis(source_lat[:, 0], y)
        result[target_valid] = source_mask[j, i]
    else:
        lon = source_lon[source_valid]
        lat = source_lat[source_valid]
        values = source_mask[source_valid]
        matched = np.empty(x.size, dtype=np.int32)
        chunk_size = max(1, min(256, 1000000 // lon.size))
        # Use a chunked approach to avoid excessive memory usage for large arrays.
        for start in range(0, x.size, chunk_size):
            dx = np.abs((x[start:start + chunk_size, None] - lon + 180.0) % 360.0 - 180.0)
            dy = y[start:start + chunk_size, None] - lat
            matched[start:start + chunk_size] = values[np.argmin(dx * dx + dy * dy, axis=1)]
        result[target_valid] = matched
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Scale biome masks onto a reference mesh.")
    parser.add_argument("--inputdir", type=Path, help="Path to the masks_reg_biomes directory or its parent directory")
    args = parser.parse_args(argv)

    current_dir = Path(__file__).resolve().parents[0]
    repo_dir = Path(__file__).resolve().parents[1]
    workspace_dir = Path(__file__).resolve().parents[2]
    candidate_dirs = []
    if args.inputdir is not None:
        candidate_dirs.append(args.inputdir)
    candidate_dirs.extend((current_dir, repo_dir, workspace_dir))

    for base_dir in candidate_dirs:
        mask_dir = base_dir if base_dir.name == "masks_reg_biomes" else base_dir / "masks_reg_biomes"
        init_file = mask_dir / "biomes_masks_1yr_2.nc"
        final_file = mask_dir / "mesh_mask.nc"
        if init_file.exists() and final_file.exists():
            dir_path = mask_dir
            mesh_init_res_file = init_file
            mesh_final_res_file = final_file
            break
    else:
        searched = ", ".join(str(path) for path in candidate_dirs)
        print(f"Error: input files not found in any directory under {searched}. Expected biomes_masks_1yr_2.nc and mesh_mask.nc in a masks_reg_biomes directory.", file=sys.stderr)
        return 1
    try:
        with Dataset(mesh_init_res_file, "r") as init_ds, Dataset(mesh_final_res_file, "r") as final_ds:
            if "lon" not in init_ds.variables or "lat" not in init_ds.variables:
                raise ValueError("initial mesh must contain lon and lat")
            if "MeanMask" not in init_ds.variables or "CoreMask" not in init_ds.variables:
                raise ValueError("initial mesh must contain MeanMask and CoreMask")
            if "nav_lon" not in final_ds.variables or "nav_lat" not in final_ds.variables:
                raise ValueError("final mesh must contain nav_lon and nav_lat")
            if "tmask" not in final_ds.variables:
                raise ValueError("final mesh must contain tmask")

            lon = np.asarray(init_ds.variables["lon"][:], dtype=np.float64)
            lat = np.asarray(init_ds.variables["lat"][:], dtype=np.float64)
            mean_mask = np.asarray(init_ds.variables["MeanMask"][:], dtype=np.int32)
            core_mask = np.asarray(init_ds.variables["CoreMask"][:], dtype=np.int32)

            nav_lon = np.asarray(final_ds.variables["nav_lon"][:], dtype=np.float64)
            nav_lat = np.asarray(final_ds.variables["nav_lat"][:], dtype=np.float64)
            tmask = np.asarray(final_ds.variables["tmask"][:], dtype=np.int8)

            if tmask.ndim == 4:
                water = np.asarray(tmask[0, 0, :, :] == 1)
            elif tmask.ndim == 3:
                water = np.asarray(tmask[0, :, :] == 1)
            elif tmask.ndim == 2:
                water = np.asarray(tmask == 1)
            else:
                raise ValueError(f"unsupported tmask shape {tmask.shape}")

            valid = np.isfinite(lon) & np.isfinite(lat)
            if not np.any(valid):
                raise ValueError("initial mesh lon/lat arrays contain no valid points")

            lon_valid = lon[valid]
            lat_valid = lat[valid]
            mean_valid = mean_mask[valid]
            core_valid = core_mask[valid]

            target_lon = nav_lon[water]
            target_lat = nav_lat[water]
            mean_scaled = np.full(water.shape, FILL_VALUE, dtype=np.int32)
            core_scaled = np.full(water.shape, FILL_VALUE, dtype=np.int32)

            if target_lon.size > 0:
                dlon = np.abs((target_lon[:, None] - lon_valid[None, :] + 180.0) % 360.0 - 180.0)
                dlat = np.abs(target_lat[:, None] - lat_valid[None, :])
                dist2 = dlon * dlon + dlat * dlat
                nearest_idx = np.argmin(dist2, axis=1)
                mean_scaled[water] = mean_valid[nearest_idx].astype(np.int32)
                core_scaled[water] = core_valid[nearest_idx].astype(np.int32)

            output_file = dir_path / "biomes_masks_scaled.nc"
            with Dataset(output_file, "w", format="NETCDF4") as out_ds:
                out_ds.createDimension("y", nav_lon.shape[0])
                out_ds.createDimension("x", nav_lon.shape[1])

                y_dim, x_dim = nav_lon.shape
                if water.shape != (y_dim, x_dim):
                    raise ValueError("tmask horizontal mask does not match final nav_lon/nav_lat shape")

                tmask_var = out_ds.createVariable("tmask", "i1", ("y", "x"), fill_value=0)
                nav_lon_var = out_ds.createVariable("nav_lon", "f8", ("y", "x"), fill_value=np.nan)
                nav_lat_var = out_ds.createVariable("nav_lat", "f8", ("y", "x"), fill_value=np.nan)
                mean_scaled_var = out_ds.createVariable("MeanMaskScaled", "i4", ("y", "x"), fill_value=FILL_VALUE)
                core_scaled_var = out_ds.createVariable("CoreMaskScaled", "i4", ("y", "x"), fill_value=FILL_VALUE)

                tmask_var[:] = water.astype(np.int8)
                nav_lon_var[:] = nav_lon
                nav_lat_var[:] = nav_lat
                mean_scaled_var[:] = mean_scaled
                core_scaled_var[:] = core_scaled

                tmask_var.long_name = "water mask"
                nav_lon_var.long_name = "longitude"
                nav_lat_var.long_name = "latitude"
                mean_scaled_var.long_name = "biome mean mask mapped to final mesh"
                core_scaled_var.long_name = "biome core mask mapped to final mesh"

                print(f"Saved scaled biome masks to {output_file}")

    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
