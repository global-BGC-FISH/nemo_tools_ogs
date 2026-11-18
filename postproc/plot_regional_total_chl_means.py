#!/usr/bin/env python3
"""Plot monthly surface chlorophyll means for the 17 biome regions."""

import argparse
import csv
import os
from pathlib import Path
import re
import sys
import tempfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import Normalize
from matplotlib.cm import ScalarMappable


MONTHS = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]
MONTH_POSITIONS = np.arange(15, 360, 30)


def parse_year(value):
    if value == "all":
        return value
    if not re.fullmatch(r"[0-9]{1,4}", value):
        raise argparse.ArgumentTypeError("year must be 'all' or 1 to 4 digits")
    return value.zfill(4)


def collect_files(expdir, masktype, year):
    pattern = re.compile(
        rf"POST_mask_{masktype}_(?P<year>[0-9]{{4}})0101_"
        r"(?P=year)1231_monthly_CHL_TOT_means\.csv"
    )
    files = []
    for path in sorted(expdir.iterdir()):
        match = pattern.fullmatch(path.name)
        if path.is_file() and match and (year == "all" or match.group("year") == year):
            files.append((match.group("year"), path))
    return files


def read_means(path):
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.reader(stream))
    if (len(rows) != 18 or rows[0] != [str(month) for month in range(1, 13)]
            or any(len(row) != 12 for row in rows[1:])):
        raise ValueError(f"{path}: expected a header of months 1-12 and 17 rows of 12 values")
    try:
        return np.array([[float(value) if value.strip() else np.nan for value in row]
                         for row in rows[1:]], dtype=float)
    except ValueError as exc:
        raise ValueError(f"{path}: CSV contains a non-numeric value") from exc


def make_figure(years, data, masktype, dispose="overlap"):
    fig, axes = plt.subplots(6, 3, figsize=(20, 20))
    axes = axes.ravel()
    colors = plt.get_cmap("Reds")(np.linspace(0.45, 0.95, len(years)))
    if len(years) == 1:
        colors = plt.get_cmap("Reds")(np.array([0.95]))
    if dispose == "concatenate":
        month_positions = np.arange(len(years) * 12) * 30 + 15
        year_positions = np.arange(len(years)) * 360 + 180
    for region in range(17):
        ax = axes[region]
        if dispose == "concatenate":
            values = np.concatenate([year_data[region] for year_data in data])
            ax.plot(month_positions, values, color=plt.get_cmap("Reds")(0.95),
                    label="NEMO-mean")
            ax.set_xticks(np.arange(len(years) + 1) * 360, minor=True)
            ax.set_xticks(year_positions)
            ax.set_xticklabels(years)
            ax.set_xlim(0, len(years) * 360)
        else:
            for values, color in zip(data, colors):
                ax.plot(MONTH_POSITIONS, values[region], color=color, label="NEMO-mean")
            ax.set_xticks(np.arange(0, 390, 30), minor=True)
            ax.set_xticks(MONTH_POSITIONS)
            ax.set_xticklabels(MONTHS)
            ax.set_xlim(0, 360)
        ax.set_title(f"Region {region + 1}")
        ax.set_ylabel("CHL_TOT (mgChl/m3)")
    axes[17].set_visible(False)
    fig.legend([axes[0].lines[-1]], ["NEMO-mean"], loc="upper center",
               bbox_to_anchor=(0.5, 0.97))
    title = f"Monthly total chlorophyll: {masktype} mask"
    if len(years) == 1:
        title += f", {years[0]}"
    fig.suptitle(title, y=0.99)
    show_colorbar = dispose == "overlap" and len(years) > 1
    fig.subplots_adjust(left=0.06, right=0.88 if show_colorbar else 0.97,
                        bottom=0.04, top=0.93, hspace=0.45, wspace=0.3)
    if show_colorbar:
        colorbar_ax = fig.add_axes([0.91, 0.2, 0.015, 0.6])
        mappable = ScalarMappable(norm=Normalize(vmin=0, vmax=len(years) - 1),
                                  cmap=matplotlib.colors.LinearSegmentedColormap.from_list(
                                      "year_reds", colors))
        ticks = np.unique(np.linspace(0, len(years) - 1, min(len(years), 10), dtype=int))
        colorbar = fig.colorbar(mappable, cax=colorbar_ax, ticks=ticks)
        colorbar.ax.set_yticklabels([years[index] for index in ticks])
        colorbar.set_label("Year")
    return fig


def save_figure(fig, output):
    with tempfile.NamedTemporaryFile(prefix=".chl_plot_", suffix=".png",
                                     dir=output.parent, delete=False) as temp:
        temp_path = Path(temp.name)
    try:
        fig.savefig(temp_path, dpi=120)
        os.replace(temp_path, output)
    finally:
        temp_path.unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expdir", required=True, help="Absolute path to experiment directory")
    parser.add_argument("--masktype", choices=("mean", "core"), default="mean")
    parser.add_argument("--year", required=True, type=parse_year,
                        help="Year (1 to 4 digits) or 'all'")
    parser.add_argument("--dispose", choices=("overlap", "concatenate"),
                        help="With --year all, overlap (default) or concatenate years")
    args = parser.parse_args(argv)
    if args.year != "all" and args.dispose is not None:
        print("Warning: --dispose is ignored unless --year is all", file=sys.stderr)
    if args.year == "all" and args.dispose is None:
        parser.error("--dispose is required when --year is all")
    dispose = args.dispose if args.year == "all" else "overlap"
    expdir = Path(args.expdir).expanduser()
    if not expdir.is_absolute() or not expdir.is_dir():
        parser.error("--expdir must be an absolute path to an existing directory")
    try:
        files = collect_files(expdir, args.masktype, args.year)
        if not files:
            raise ValueError(f"No matching {args.masktype} mask CSV files for {args.year} in {expdir}")
        years = [year for year, _ in files]
        data = [read_means(path) for _, path in files]
        fig = make_figure(years, data, args.masktype, dispose)
        try:
            suffix = f"_{dispose}" if args.year == "all" else ""
            output = expdir / f"POST_mask_{args.masktype}_{args.year}_monthly_CHL_TOT_means{suffix}.png"
            save_figure(fig, output)
        finally:
            plt.close(fig)
        print(f"Saved {output}")
    except (OSError, ValueError, RuntimeError, csv.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
