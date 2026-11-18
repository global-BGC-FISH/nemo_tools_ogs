#!/usr/bin/env python3
"""Compute monthly surface chlorophyll means for each biome region."""

import argparse
import os
from pathlib import Path
import re
import sys
import tempfile

import numpy as np
import pandas as pd
from netCDF4 import Dataset


INPUT_NAME = re.compile(r"POST_1m_(?P<year>[0-9]{4})0101_(?P=year)1231_CHL_TOT\.nc")
CHL_DIMS = ("time_counter", "deptht", "y", "x")
MASK_NAMES = {"mean": "MeanMaskScaled", "core": "CoreMaskScaled"}


def load_mask(path, masktype):
    with Dataset(path) as dataset:
        missing = [name for name in MASK_NAMES.values() if name not in dataset.variables]
        if missing:
            raise ValueError(f"{path}: missing mask variables: {', '.join(missing)}")
        if any(name not in dataset.dimensions for name in ("y", "x")):
            raise ValueError(f"{path}: missing y or x dimension")
        variable = dataset.variables[MASK_NAMES[masktype]]
        if variable.dimensions != ("y", "x"):
            raise ValueError(f"{path}: {variable.name} must have dimensions (y, x)")
        shape = (len(dataset.dimensions["y"]), len(dataset.dimensions["x"]))
        return variable[:], shape


def collect_files(expdir, shape):
    files = []
    for path in sorted(expdir.iterdir()):
        if not path.is_file() or not INPUT_NAME.fullmatch(path.name):
            continue
        with Dataset(path) as dataset:
            if "CHL_TOT" not in dataset.variables:
                print(f"Skipping {path}: missing CHL_TOT", file=sys.stderr)
                continue
            if (any(name not in dataset.dimensions for name in ("y", "x"))
                    or (len(dataset.dimensions["y"]), len(dataset.dimensions["x"])) != shape):
                print(f"Skipping {path}: y and x dimensions do not match mask", file=sys.stderr)
                continue
        files.append(path)
    return files


def compute_means(path, mask):
    means = np.full((17, 12), np.nan, dtype=np.float64)
    regions = [np.ma.filled(mask == region, False) for region in range(1, 18)]
    with Dataset(path) as dataset:
        chl = dataset.variables["CHL_TOT"]
        if chl.dimensions != CHL_DIMS:
            raise ValueError(f"{path}: CHL_TOT must have dimensions {CHL_DIMS}")
        if chl.shape[0] != 12 or chl.shape[1] < 1:
            raise ValueError(f"{path}: CHL_TOT must have 12 months and at least one depth")
        for month in range(12):
            surface = np.ma.masked_invalid(chl[month, 0, :, :])
            for region, selected in enumerate(regions):
                values = surface[selected].compressed()
                if values.size:
                    means[region, month] = np.mean(values, dtype=np.float64)
    return means


def save_means(path, means):
    dataframe = pd.DataFrame(means, columns=[str(month) for month in range(1, 13)])
    with tempfile.NamedTemporaryFile(prefix=".chl_means_", suffix=".csv",
                                     dir=path.parent, delete=False) as temp:
        temp_path = Path(temp.name)
    try:
        dataframe.to_csv(temp_path, index=False)
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expdir", required=True, help="Absolute path to experiment directory")
    parser.add_argument("--bmaskspath", required=True, help="Absolute path to biome masks NetCDF file")
    parser.add_argument("--masktype", choices=tuple(MASK_NAMES), default="mean")
    args = parser.parse_args(argv)

    expdir = Path(args.expdir).expanduser()
    bmaskspath = Path(args.bmaskspath).expanduser()
    if not expdir.is_absolute() or not expdir.is_dir():
        parser.error("--expdir must be an absolute path to an existing directory")
    if not bmaskspath.is_absolute() or not bmaskspath.is_file():
        parser.error("--bmaskspath must be an absolute path to an existing file")

    try:
        mask, shape = load_mask(bmaskspath, args.masktype)
        files = collect_files(expdir, shape)
        if not files:
            raise ValueError(f"No matching CHL_TOT files with the mask grid size in {expdir}")
        for path in files:
            year = INPUT_NAME.fullmatch(path.name).group("year")
            output = expdir / f"POST_mask_{args.masktype}_{year}0101_{year}1231_monthly_CHL_TOT_means.csv"
            save_means(output, compute_means(path, mask))
            print(f"Saved {output}")
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
