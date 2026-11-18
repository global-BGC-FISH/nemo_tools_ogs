#!/usr/bin/env python3
"""Generate monthly total chlorophyll NetCDF files from annual PISCES output."""

import argparse
import os
from pathlib import Path
import re
import sys
import tempfile

from netCDF4 import Dataset


INPUT_NAME = re.compile(r"ORCA2_1m_(?P<year>[0-9]{4})0101_(?P=year)1231_ptrc_T\.nc")
CHL_DIMS = ("time_counter", "deptht", "y", "x")
COORDINATES = (
    "nav_lat", "nav_lon", "deptht", "deptht_bounds",
    "time_centered", "time_centered_bounds", "time_counter", "time_counter_bounds",
)


def collect_files(expdir):
    files = []
    for path in sorted(expdir.iterdir()):
        if not path.is_file() or not INPUT_NAME.fullmatch(path.name):
            continue
        with Dataset(path) as source:
            missing = [name for name in ("NCHL", "DCHL") if name not in source.variables]
        if missing:
            print(f"Skipping {path}: missing {', '.join(missing)}", file=sys.stderr)
        else:
            files.append(path)
    return files


def copy_coordinate(source, target, name):
    variable = source.variables[name]
    attributes = {attr: variable.getncattr(attr) for attr in variable.ncattrs()}
    fill_value = attributes.pop("_FillValue", None)
    copied = target.createVariable(name, variable.datatype, variable.dimensions,
                                   fill_value=fill_value)
    copied.setncatts(attributes)
    # Copy raw data so packed coordinates are not scaled twice.
    variable.set_auto_maskandscale(False)
    copied.set_auto_maskandscale(False)
    copied[:] = variable[:]


def generate_file(input_path, output_path):
    with Dataset(input_path) as source:
        missing = [name for name in COORDINATES if name not in source.variables]
        missing_dims = [name for name in (*CHL_DIMS, "axis_nbounds")
                        if name not in source.dimensions]
        if missing or missing_dims:
            raise ValueError(f"{input_path}: missing variables {missing} or dimensions {missing_dims}")
        nano = source.variables["NCHL"]
        diatom = source.variables["DCHL"]
        if nano.dimensions != CHL_DIMS or diatom.dimensions != CHL_DIMS:
            raise ValueError(f"{input_path}: NCHL and DCHL must have dimensions {CHL_DIMS}")

        needed_dims = set(CHL_DIMS) | {"axis_nbounds"}
        for name in COORDINATES:
            needed_dims.update(source.variables[name].dimensions)

        # Replace an existing output only after the new file is complete.
        with tempfile.NamedTemporaryFile(prefix=".chl_tot_", suffix=".nc",
                                         dir=output_path.parent, delete=False) as temp:
            temp_path = Path(temp.name)
        try:
            with Dataset(temp_path, "w", format="NETCDF4") as target:
                target.setncatts({attr: source.getncattr(attr) for attr in source.ncattrs()})
                for name, dimension in source.dimensions.items():
                    if name in needed_dims:
                        size = None if name == "time_counter" or dimension.isunlimited() else len(dimension)
                        target.createDimension(name, size)
                for name in COORDINATES:
                    copy_coordinate(source, target, name)

                fill_value = nano.getncattr("_FillValue") if "_FillValue" in nano.ncattrs() else 1.e20
                total = target.createVariable("CHL_TOT", "f4", CHL_DIMS, fill_value=fill_value)
                # Packing and range attributes describe the input, not the scaled sum.
                excluded = {"_FillValue", "missing_value", "scale_factor", "add_offset",
                            "valid_min", "valid_max", "valid_range", "_Unsigned"}
                total.setncatts({attr: nano.getncattr(attr) for attr in nano.ncattrs()
                                 if attr not in excluded})
                total.setncatts({"long_name": "Total chlorophyl Concentration",
                                 "units": "mgChl/m3",
                                 "missing_value": total.getncattr("_FillValue")})
                for index in range(len(source.dimensions["time_counter"])):
                    total[index, :, :, :] = (nano[index, :, :, :] + diatom[index, :, :, :]) * 1000
            os.replace(temp_path, output_path)
        finally:
            temp_path.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expdir", required=True, help="Absolute path to the EXPNN experiment directory")
    parser.add_argument("--prefixout", required=True, help="Output filename prefix")
    args = parser.parse_args(argv)

    expdir = Path(args.expdir).expanduser()
    if not expdir.is_absolute() or not re.fullmatch(r"EXP[0-9]{2}", expdir.name):
        parser.error("--expdir must be an absolute path ending in EXPNN (two digits)")
    if not expdir.is_dir():
        parser.error(f"Experiment directory does not exist: {expdir}")
    if (args.prefixout in ("", ".", "..") or "/" in args.prefixout
            or "\\" in args.prefixout):
        parser.error("--prefixout must be a non-empty filename prefix, not a path")

    try:
        files = collect_files(expdir)
        if not files:
            raise ValueError(f"No matching files with NCHL and DCHL in {expdir}")
        for input_path in files:
            year = INPUT_NAME.fullmatch(input_path.name).group(1)
            output_path = expdir / f"{args.prefixout}_1m_{year}0101_{year}1231_CHL_TOT.nc"
            generate_file(input_path, output_path)
            print(f"Saved {output_path}")
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
