#!/usr/bin/env python3
"""Transfer biome categories to a reference grid using nearest neighbours."""

import argparse
import sys
from pathlib import Path

import numpy as np
from netCDF4 import Dataset


FILL_VALUE = np.int32(-2147483648)


def read_coordinate(variable):
    """Read coordinates, dropping only leading singleton dimensions."""
    data = np.ma.asarray(variable[:], dtype=np.float64)
    dimensions = list(variable.dimensions)
    print(f"{variable.name} shape: {data.shape}, dims: {dimensions}, ndim: {data.ndim}")
    while data.ndim > 2 and data.shape[0] == 1:
        data = data[0]
        dimensions.pop(0)
    if data.ndim not in (1, 2):
        raise ValueError(f"{variable.name} must be a one- or two-dimensional coordinate")
    return np.ma.filled(data, np.nan), tuple(dimensions)


def read_grid(dataset):
    for lon_name, lat_name in (("nav_lon", "nav_lat"), ("lon", "lat")):
        if lon_name in dataset.variables and lat_name in dataset.variables:
            break
    else:
        raise ValueError("map must contain nav_lon and nav_lat, or lon and lat")

    lon, lon_dims = read_coordinate(dataset.variables[lon_name])
    print(f"lon shape: {lon.shape}, lon dims: {lon_dims}, lon ndim: {lon.ndim}")
    lat, lat_dims = read_coordinate(dataset.variables[lat_name])
    print(f"lat shape: {lat.shape}, lat dims: {lat_dims}, lat ndim: {lat.ndim}")
    if lon.ndim == lat.ndim == 1:
        if lon_dims == lat_dims:
            raise ValueError("longitude and latitude must use different dimensions")
        x_dim, y_dim = lon_dims[0], lat_dims[0]
        lon, lat = np.meshgrid(lon, lat)
    elif lon.ndim == lat.ndim == 2:
        if set(lon_dims) != set(lat_dims):
            raise ValueError("longitude and latitude dimensions do not match")
        if lon_dims != lat_dims:
            lat = lat.T
        if set(lon_dims) == {"x", "y"} and lon_dims == ("x", "y"):
            lon, lat = lon.T, lat.T
            y_dim, x_dim = "y", "x"
        else:
            y_dim, x_dim = lon_dims
        if lon.shape != lat.shape:
            raise ValueError("longitude and latitude shapes do not match")
    else:
        raise ValueError("longitude and latitude must both be 1D or both be 2D")
    if lon.size == 0:
        raise ValueError("map coordinates must not be empty")
    print(f"returning lon shape: {lon.shape}, lat shape: {lat.shape}, dims: ({y_dim}, {x_dim})")
    return lon, lat, (y_dim, x_dim)


def read_surface_tmask(dataset, grid_dims, grid_shape):
    if "tmask" not in dataset.variables:
        raise ValueError("reference map must contain tmask")
    variable = dataset.variables["tmask"]
    dimensions = variable.dimensions
    expected = ("time_counter", "nav_lev") + grid_dims
    if len(dimensions) != 4 or set(dimensions) != set(expected):
        raise ValueError("reference tmask dimensions must be time_counter, nav_lev and the grid dimensions")
    if len(dataset.dimensions["time_counter"]) != 1:
        raise ValueError("reference tmask must have exactly one time_counter value")
    if len(dataset.dimensions["nav_lev"]) == 0:
        raise ValueError("reference tmask must have at least one nav_lev level")
    selection = tuple(0 if dim in ("time_counter", "nav_lev") else slice(None) for dim in dimensions)
    surface = np.ma.asarray(variable[selection])
    horizontal_dims = tuple(dim for dim in dimensions if dim not in ("time_counter", "nav_lev"))
    if horizontal_dims != grid_dims:
        surface = surface.T
    if surface.shape != grid_shape:
        raise ValueError("reference tmask shape does not match its coordinates")
    return np.ma.filled(surface == 1, False)


def read_mask(dataset, grid_dims):
    name = next((name for name in ("MeanBiomes", "BiomesMask") if name in dataset.variables), None)
    if name is None:
        raise ValueError("wrong original map")
    variable = dataset.variables[name]
    dimensions = list(variable.dimensions)
    selection = []
    for dim in dimensions:
        if dim == "year":
            if len(dataset.dimensions[dim]) == 0:
                raise ValueError("original map has an empty year dimension")
            selection.append(0)
        else:
            selection.append(slice(None))
    data = np.ma.asarray(variable[tuple(selection)], dtype=np.float64)
    dimensions = [dim for dim in dimensions if dim != "year"]
    if len(dimensions) != 2 or set(dimensions) != set(grid_dims):
        raise ValueError("original mask dimensions must match its horizontal coordinates")
    if tuple(dimensions) != grid_dims:
        data = data.T
    values = np.ma.filled(data, np.nan)
    valid = np.isfinite(values)
    if np.any(np.isinf(values)):
        raise ValueError("original mask contains infinite values")
    test = values[valid] != np.floor(values[valid])
    if np.any(test):
        print(test)
        print(values[valid][test])
        print("WARNING: original mask contains non-integer biome values, approximately rounding to nearest integer")
        print(f"Number of non-integer biome values: {np.count_nonzero(test)}")
        values[valid] = np.rint(values[valid])
        new_test = values[valid] != np.floor(values[valid])
        print("new_test with rounded values (must be False):", np.any(new_test))
    if np.any((values[valid] <= FILL_VALUE) | (values[valid] > np.iinfo(np.int32).max)):
        raise ValueError("original mask contains values outside the supported integer range")
    result = np.full(values.shape, FILL_VALUE, dtype=np.int32)
    result[valid] = values[valid].astype(np.int32)
    return result


def nearest_axis(source, target, longitude=False):
    # Chunking bounds temporary memory even for large reference grids.
    result = np.empty(target.size, dtype=np.intp)
    for start in range(0, target.size, 1024):
        delta = np.abs(target[start:start + 1024, None] - source[None, :])
        if longitude:
            delta = np.abs((delta + 180.0) % 360.0 - 180.0)
        result[start:start + 1024] = np.argmin(delta, axis=1)
    return result


def scale_mask(source_lon, source_lat, mesh_mask, target_lon, target_lat, target_wet):
    if mesh_mask.shape != source_lon.shape:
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
        i = nearest_axis(source_lon[0], x, longitude=True)
        j = nearest_axis(source_lat[:, 0], y)
        result[target_valid] = mesh_mask[j, i]
    else:
        # A curvilinear grid has no independent longitude and latitude axes.
        lon = source_lon[source_valid]
        lat = source_lat[source_valid]
        values = mesh_mask[source_valid]
        matched = np.empty(x.size, dtype=np.int32)
        chunk_size = max(1, min(256, 1000000 // lon.size))
        for start in range(0, x.size, chunk_size):
            dx = np.abs((x[start:start + chunk_size, None] - lon + 180.0) % 360.0 - 180.0)
            dy = y[start:start + chunk_size, None] - lat
            matched[start:start + chunk_size] = values[np.argmin(dx * dx + dy * dy, axis=1)]
        result[target_valid] = matched
    return result


def write_mask(path, lon, lat, mask):
    with Dataset(path, "w", format="NETCDF4") as dataset:
        dataset.createDimension("y", mask.shape[0])
        dataset.createDimension("x", mask.shape[1])
        lon_var = dataset.createVariable("lon", "f8", ("y", "x"), fill_value=np.nan)
        lat_var = dataset.createVariable("lat", "f8", ("y", "x"), fill_value=np.nan)
        mask_var = dataset.createVariable("BiomesMask", "i4", ("y", "x"), fill_value=FILL_VALUE)
        lon_var.units = "degrees_east"
        lat_var.units = "degrees_north"
        mask_var.coordinates = "lon lat"
        lon_var[:] = lon
        lat_var[:] = lat
        mask_var[:] = np.ma.masked_equal(mask, FILL_VALUE)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--originalmap", type=Path, help="original biome map NetCDF file")
    parser.add_argument("--referencemap", type=Path, help="reference grid NetCDF file")
    args = parser.parse_args(argv)
    original_output = Path("original_mesh_mask.nc")
    scaled_output = Path("scaled_mesh_mask.nc")
    try:
        with Dataset(args.originalmap) as original:
            if not any(name in original.variables for name in ("MeanBiomes", "BiomesMask")):
                raise ValueError("wrong original map")
            
            print(f"Reading original map: {args.originalmap}")
            source_lon, source_lat, source_dims = read_grid(original)
            print(f"Source grid: lon shape: {source_lon.shape}, lat shape: {source_lat.shape}, dims: {source_dims}")

            print(f"Reading original mask from: {args.originalmap}")
            mesh_mask = read_mask(original, source_dims)
            print(f"Source mask: shape: {mesh_mask.shape}, dims: {source_dims}")

            has_year = "year" in original.dimensions
            if has_year and len(original.dimensions["year"]) == 0:
                raise ValueError("original map has an empty year dimension")
        with Dataset(args.referencemap) as reference:
            target_lon, target_lat, target_dims = read_grid(reference)
            target_wet = read_surface_tmask(reference, target_dims, target_lon.shape)

        outputs = [scaled_output]
        if has_year:
            outputs.append(original_output)
            print(f"Writing original mask to: {original_output}")
        
        inputs = {args.originalmap.resolve(), args.referencemap.resolve()}
        if any(output.resolve() in inputs for output in outputs):
            raise ValueError("an output file would overwrite an input file")

        print(f"Comparing original grid sizes to reference grid sizes.")
        for axis, original_size, reference_size in (
            ("x", source_lon.shape[1], target_lon.shape[1]),
            ("y", source_lon.shape[0], target_lon.shape[0]),
        ):
            if original_size == reference_size:
                print(f"Warning: original and reference {axis} sizes are equal ({original_size})", file=sys.stderr)


        if has_year:
            print(f"Writing original mask to: {original_output}")
            write_mask(original_output, source_lon, source_lat, mesh_mask)
            with Dataset(original_output) as saved_original:
                mesh_mask = read_mask(saved_original, ("y", "x"))

        print(f"Scaling mask from original grid to reference grid.")
        scaled = scale_mask(source_lon, source_lat, mesh_mask, target_lon, target_lat, target_wet)

        print(f"Writing scaled mask to: {scaled_output}")
        write_mask(scaled_output, target_lon, target_lat, scaled)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
