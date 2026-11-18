#!/usr/bin/env python3
"""Plot original and scaled biome masks side by side."""

import argparse
import os
from pathlib import Path
import sys
import tempfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
import numpy as np
from netCDF4 import Dataset


MASK_NAMES = {
    "mean": ("MeanMask", "MeanMaskScaled"),
    "core": ("CoreMask", "CoreMaskScaled"),
}


def read_mask(path, variable_name):
    with Dataset(path) as dataset:
        if variable_name not in dataset.variables:
            raise ValueError(f"{path}: missing variable {variable_name}")
        values = np.ma.masked_invalid(dataset.variables[variable_name][:])
    if values.ndim != 2:
        raise ValueError(f"{path}: {variable_name} must be a 2D mask")
    valid = values.compressed()
    if np.any(valid != np.floor(valid)):
        raise ValueError(f"{path}: {variable_name} contains non-integer region values")
    outside = (values < 1) | (values > 17)
    count = np.count_nonzero(np.ma.filled(outside, False))
    if count:
        print(f"Warning: {path}: excluding {count} values outside regions 1-17", file=sys.stderr)
    return np.ma.masked_where(outside, values)


def make_figure(original, scaled, masktype):
    cmap = ListedColormap(plt.get_cmap("tab20").colors[:17]).with_extremes(bad="white")
    norm = BoundaryNorm(np.arange(0.5, 18.5), cmap.N)
    fig, axes = plt.subplots(1, 2, figsize=(14, 6), constrained_layout=True)
    for ax, values, title in zip(axes, (original, scaled), ("Original", "Scaled")):
        image = ax.imshow(values, origin="lower", interpolation="nearest",
                          aspect="auto", cmap=cmap, norm=norm)
        ax.set_title(f"{title} {masktype} mask")
        ax.set_xlabel("x index")
        ax.set_ylabel("y index")
    colorbar = fig.colorbar(image, ax=axes, ticks=np.arange(1, 18), shrink=0.8)
    colorbar.set_label("Region")
    return fig


def save_figure(fig, output):
    with tempfile.NamedTemporaryFile(prefix=".plot_masks_", suffix=".png",
                                     dir=output.parent, delete=False) as temp:
        temp_path = Path(temp.name)
    try:
        fig.savefig(temp_path, dpi=150)
        os.replace(temp_path, output)
    finally:
        temp_path.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scaledmasks", required=True, help="Absolute path to scaled masks NetCDF file")
    parser.add_argument("--origmask", required=True, help="Absolute path to original masks NetCDF file")
    parser.add_argument("--masktype", required=True, choices=tuple(MASK_NAMES))
    args = parser.parse_args(argv)
    original_path = Path(args.origmask).expanduser()
    scaled_path = Path(args.scaledmasks).expanduser()
    for name, path in (("--origmask", original_path), ("--scaledmasks", scaled_path)):
        if not path.is_absolute() or not path.is_file():
            parser.error(f"{name} must be an absolute path to an existing file")
    original_name, scaled_name = MASK_NAMES[args.masktype]
    try:
        original = read_mask(original_path, original_name)
        scaled = read_mask(scaled_path, scaled_name)
        fig = make_figure(original, scaled, args.masktype)
        try:
            output = Path.cwd() / f"biome_masks_{args.masktype}.png"
            save_figure(fig, output)
        finally:
            plt.close(fig)
        print(f"Saved {output}")
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
