#!/usr/bin/env python3
"""Build a frame sequence and optional video from NetCDF outputs.

The script scans an experiment directory for NetCDF files matching the pattern
ORCA2_<timefreq>_<datestart>_<dateend>_<label>.nc, validates the ordering and
presence of the requested variable, and renders 2D maps from each time slice.

INPUTS:
- exppath: Full path to the experiment directory containing NetCDF files.
- timefreq: Time frequency of the NetCDF files (e.g., '1y', '1m', '1d').
- label: Label of the NetCDF files (e.g., 'ptrc_T', 'diad_T').
- outvar: Name of the variable to be plotted from the NetCDF files.
- video-file: Flag to indicate whether to generate an MP4 video from the frames (optional, default is False).
- fps: Frames per second for the MP4 video (optional, default is 4).
- depth: Optional depth index for variables with a depth-like dimension. 
  If None, the script uses the surface level (0) for depth-aware variables and leaves the title unset for variables without a depth axis.

The generated frames are saved as PNG files in the specified output directory, and
an optional MP4 video can be created using ffmpeg if requested.

The script supports the following configurations (last directory level of exppath), labels, time frequencies:
- Configurations: X3_ORCA2_ICE_PISCES, ORCA2_ICE_PISCES
- Labels: ptrc_T, diad_T, grid_T, grid_U, grid_W, icemod, scalar, bioscalar, SBC_scalar
- Time frequencies: 1y, 1m, 2m, 5d, 1d, 15d
The presence of the variable name outvar in the NetCDF files is validated, and the script will raise an error if it is not found.

The script uses matplotlib for rendering the maps and optionally cmocean for colormaps if available.
The generated frames are saved in the specified output directory, and an optional MP4 video can be created using ffmpeg if requested.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from netCDF4 import Dataset

try:
    import cmocean
except ImportError:  # pragma: no cover - optional dependency
    cmocean = None

SUPPORTED_CONFIGURATIONS = ("X3_ORCA2_ICE_PISCES", "ORCA2_ICE_PISCES")
SUPPORTED_TIMEFREQS = {"1y", "1m", "2m", "5d", "1d", "15d"}
SUPPORTED_LABELS = (
    "ptrc_T",
    "diad_T",
    "grid_T",
    "grid_U",
    "grid_W",
    "icemod",
    "scalar",
    "bioscalar",
    "SBC_scalar",
)
# Regular expression to match the expected NetCDF file naming pattern
# The pattern captures the time frequency, start date, end date, and label.
FILENAME_RE = re.compile(
    r"^ORCA2_(?P<timefreq>[^_]+)_(?P<datestart>\d{8})_(?P<dateend>\d{8})_(?P<label>.+)\.nc$"
)
TIME_LIKE_DIM_NAMES = {"time", "time_counter", "t", "record", "nitime", "nt", "time_counter"}
DEPTH_DIM_NAMES = {"depth", "deptht", "z", "z_t", "nav_lev", "nz", "depthu", "depthw"}
SPATIAL_DIM_NAMES = {"x", "y", "longitude", "latitude", "lon", "lat", "nav_lon", "nav_lat", "nx", "ny"}


def parse_date_yyyymmdd(value):
    try:
        return date(int(value[0:4]), int(value[4:6]), int(value[6:8]))
    except ValueError as exc:  # pragma: no cover - defensive validation
        raise ValueError(f"Invalid date value {value!r}; expected YYYYMMDD") from exc


def validate_experiment_path(exppath):
    exppath = Path(exppath).expanduser().resolve()
    if not exppath.is_dir():
        raise FileNotFoundError(f"Experiment directory does not exist: {exppath}")
    if not any(part in SUPPORTED_CONFIGURATIONS for part in exppath.parts):
        raise ValueError(
            "Experiment directory path must contain one of: "
            + ", ".join(SUPPORTED_CONFIGURATIONS)
        )
    return exppath


def collect_matching_files(exppath, timefreq, label):
    if timefreq not in SUPPORTED_TIMEFREQS:
        raise ValueError(f"Unsupported time frequency: {timefreq}. Allowed values: {sorted(SUPPORTED_TIMEFREQS)}")
    if label not in SUPPORTED_LABELS:
        raise ValueError(f"Unsupported label: {label}. Allowed values: {SUPPORTED_LABELS}")

    files = []
    for path in sorted(Path(exppath).iterdir()):
        if not path.is_file() or path.suffix.lower() != ".nc":
            continue
        match = FILENAME_RE.fullmatch(path.name)
        if match is None:
            continue
        if match.group("timefreq") != timefreq or match.group("label") != label:
            continue
        files.append(path)

    files.sort(key=lambda item: parse_date_yyyymmdd(FILENAME_RE.fullmatch(item.name).group("datestart")))
    return files


def dataset_loader(path):
    return Dataset(path, mode="r")


def validate_file_sequence(files, outvar, loader=dataset_loader):
    if not files:
        raise ValueError("No NetCDF files matched the requested experiment/timefreq/label combination.")

    previous_end = None
    previous_path = None
    previous_end_value = None
    for index, path in enumerate(files):
        dataset = loader(path)
        try:
            if outvar not in dataset.variables:
                raise ValueError(f"File {path.name} does not contain variable {outvar!r}.")
        finally:
            if hasattr(dataset, "close"):
                dataset.close()

        match = FILENAME_RE.fullmatch(path.name)
        if match is None:
            raise ValueError(f"File name is not in the expected pattern: {path.name}")
        datestart_value = match.group("datestart")
        dateend_value = match.group("dateend")

        if index > 0:
            current_start = parse_date_yyyymmdd(datestart_value)
            expected_previous_end = previous_end + timedelta(days=1)
            if current_start != expected_previous_end:
                raise ValueError(
                    "File sequence continuity check failed: "
                    f"previous dateend {previous_end_value} + 1 day must equal current datestart "
                    f"{datestart_value}; got {path.name} after {previous_path.name}."
                )

        previous_end = parse_date_yyyymmdd(dateend_value)
        previous_end_value = dateend_value
        previous_path = path

    return None


def _infer_spatial_slice(array, dims):
    """Return one or more 2D slices suitable for plotting a variable."""
    array = np.asarray(array)

    # A 2D field is already spatial and does not need any further reduction.
    if array.ndim == 2:
        return array

    # For time-aware variables, build one 2D map per time step.
    time_index = None
    for axis, dim in enumerate(dims):
        dim_name = dim.lower()
        if dim_name in TIME_LIKE_DIM_NAMES or "time" in dim_name:
            time_index = axis
            break

    if time_index is not None:
        time_slices = []
        for index in range(array.shape[time_index]):
            # np.take extracts the selected index along a given axis without
            # reshaping the full array, so we can work on one time step at a time.
            selection = np.take(array, index, axis=time_index)
            selected = np.asarray(selection)
            if selected.ndim == 2:
                time_slices.append(selected)
                continue
            # np.squeeze removes singleton dimensions so a 1-frame slice becomes
            # a plain 2D spatial field for plotting.
            time_slices.append(np.squeeze(selected))
        return time_slices

    # When a variable has more than two dimensions but no clear time/depth axis,
    # reduce the first non-spatial axis until the array collapses to 2D.
    if array.ndim >= 3:
        selection = np.asarray(array)
        # If the array has more than 2 dimensions and no time-like dimension,
        # we attempt to reduce it to 2D by taking the first slice along any non-spatial axis. 
        # This is a common approach when dealing with multi-dimensional data.
        for axis in range(selection.ndim):
            if axis not in (selection.ndim - 2, selection.ndim - 1):
                # np.take keeps a single slice along the non-spatial axis while
                # leaving the data array aligned with the remaining dimensions.
                selection = np.take(selection, 0, axis=axis)
                break
        return np.squeeze(selection)

    # Default fallback for any remaining singleton dimensions.
    # np.squeeze removes length-1 dimensions so a one-element time or depth
    # axis collapses to a standard array before plotting.
    return np.squeeze(array)


def _validate_depth_selection(array, dims, depth):
    """Validate the requested depth and reduce the array to the selected level.

    Parameters
    ----------
    array : numpy.ndarray
        Raw variable data, including the depth axis when present.
    dims : list[str]
        Dimension names associated with the array, in order.
    depth : int | None
        Requested depth level. ``None`` means no depth value was specified by
        the caller; if a depth dimension exists, this resolves to the surface
        level (0). Invalid or out-of-range values also resolve to 0.

    Returns
    -------
    tuple[numpy.ndarray, list[str], int | None]
        The array after optional depth reduction, the remaining dimension names,
        and the effective depth level used for plotting. When no depth dimension
        exists, the returned depth level is ``None``.
    """
    dims = [str(dim) for dim in dims]
    depth_level = None

    if depth is not None:
        print(f"Requested depth level: {depth}")
        try:
            depth_level = int(depth)
        except (TypeError, ValueError):
            depth_level = 0

    depth_index = None
    for axis, dim in enumerate(dims):
        dim_name = dim.lower()
        if dim_name in DEPTH_DIM_NAMES or "depth" in dim_name:
            depth_index = axis
            break

    if depth_index is not None:
        level_count = array.shape[depth_index]
        if depth_level is None or level_count <= 0 or depth_level < 0 or depth_level >= level_count:
            depth_level = 0

        print(f"Available depth levels: 0 to {level_count - 1}")
        print(f"Selected depth level: {depth_level}")

        reduced = np.take(array, depth_level, axis=depth_index)
        array = reduced
        dims = [dim for axis, dim in enumerate(dims) if axis != depth_index]
    else:
        depth_level = None
        print(f"Variable has no depth dimension; using full 2D slice.")

    return array, dims, depth_level


def _format_title(variable, long_name, units, datestart, dateend, depth_level=None):
    long_name = str(long_name).strip() if long_name else variable
    units = str(units).strip() if units else "unknown"
    title = f"{long_name} [{units}] ({datestart} -> {dateend})"
    if depth_level is not None:
        title = f"{title} [depth {depth_level}]"
    return title


def render_map(array, title, out_path, cmap="viridis", vmin=None, vmax=None):
    plt.figure(figsize=(10, 6), facecolor="white")
    ax = plt.axes()
    image = ax.imshow(
        np.ma.masked_invalid(np.asarray(array)),
        cmap=cmap,
        origin="lower",
        vmin=vmin,
        vmax=vmax,
    )
    ax.set_title(title)
    ax.set_xlabel("x")
    ax.set_ylabel("y")
    plt.colorbar(image, ax=ax, shrink=0.8)
    plt.tight_layout()
    plt.savefig(out_path, dpi=200, bbox_inches="tight")
    plt.close()


def _select_colormap_for_long_name(long_name):
    long_name = str(long_name).lower()
    if cmocean is not None:
        cmap_options = {
            "temperature": (cmocean.cm.thermal,),
            "salinity": (cmocean.cm.haline,),
        }
    else:
        cmap_options = {
            "temperature": (plt.get_cmap("RdYlBu_r"),),
            "salinity": (plt.get_cmap("YlGnBu"),),
        }

    for keyword, options in cmap_options.items():
        if keyword in long_name:
            return options[0]
    return "cividis"


def build_slices_dict(exppath, timefreq, label, outvar, depth=None):
    slices_by_file = {}
    for file_path in collect_matching_files(exppath, timefreq, label):
        with Dataset(file_path, mode="r") as dataset:
            if outvar not in dataset.variables:
                raise ValueError(f"File {file_path.name} does not contain variable {outvar!r}.")
            variable = dataset.variables[outvar]
            long_name = getattr(variable, "long_name", "")
            units = getattr(variable, "units", "")

            match = FILENAME_RE.fullmatch(file_path.name)
            if match is None:
                raise ValueError(f"File name is not valid: {file_path.name}")
            datestart = match.group("datestart")
            dateend = match.group("dateend")

            array = np.asarray(variable[:])
            if array.ndim == 0:
                raise ValueError(f"Variable {outvar!r} in {file_path.name} is scalar and cannot be rendered as a 2D map.")

            # If the variable has a vertical dimension, pick the requested level.
            # This is needed for fields like (time, deptht, y, x), where we want a map
            # at a specific depth instead of the full 3D cube. If the depth dimension is
            # missing or the user value is invalid, fall back to the surface layer.

            dims = list(getattr(variable, "dimensions", ()))
            array, dims, depth_level = _validate_depth_selection(array, dims, depth)

            slices = _infer_spatial_slice(array, dims)
            if isinstance(slices, np.ndarray):
                slices = [slices]

            slices_by_file[file_path.stem] = {
                "datestart": datestart,
                "dateend": dateend,
                "long_name": long_name,
                "units": units,
                "depth_level": depth_level,
                "slices": {index: np.asarray(slice_data) for index, slice_data in enumerate(slices)},
            }

    return slices_by_file


def _determine_global_color_range(slices_by_file):
    """Determine the global minimum and maximum values across all slices for consistent color mapping.
    This function flattens all the slices into a single array, filters out non-finite values,
    and computes the minimum and maximum values. If no valid values are found, it returns a default range of (0.0, 1.0)."""
    flattened = []
    for file_entry in slices_by_file.values():
        for slice_data in file_entry["slices"].values():
            flattened.append(np.asarray(slice_data, dtype=float).ravel())

    if not flattened:
        raise ValueError("No slices were generated from the input files.")

    valid_values = np.concatenate([values for values in flattened if values.size > 0])
    # This filters out any non-finite values (NaN, inf) to ensure that the min and max calculations are accurate.
    # The np.isfinite function returns a boolean array indicating which values are finite, and we use this to index into valid_values (as a mask).
    valid_values = valid_values[np.isfinite(valid_values)]
    if valid_values.size == 0:
        return 0.0, 1.0
    return float(valid_values.min()), float(valid_values.max())


def build_frames(slices_by_file, output_dir, outvar, vmin=None, vmax=None):
    if not slices_by_file:
        raise ValueError("No slices were generated from the input files.")

    sample_entry = next(iter(slices_by_file.values()))
    long_name = sample_entry["long_name"]
    cmap = _select_colormap_for_long_name(long_name)
    print(f"Building frames for variable long_name: {long_name}")
    print(f"Using colormap: {cmap}")

    frames = []
    for file_stem, file_entry in slices_by_file.items():
        ncount = 0
        slices = file_entry["slices"]
        datestart = file_entry["datestart"]
        dateend = file_entry["dateend"]
        long_name = file_entry["long_name"]
        units = file_entry["units"]

        depth_level = file_entry.get("depth_level")
        for index, slice_data in slices.items():
            frame_name = f"{file_stem}_{index:03d}.png"
            frame_path = output_dir / frame_name
            frames.append(frame_path)
            title = _format_title(outvar, long_name, units, datestart, dateend, depth_level=depth_level)
            if len(slices) > 1:
                title = f"{title} [time {index}]"
            render_map(slice_data, title, frame_path, cmap=cmap, vmin=vmin, vmax=vmax)
            ncount += 1
            if ncount % 10 == 0:
                print(f"Saved {ncount} frames from {file_stem}")

    return frames


def _ffmpeg_available():
    try:
        subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, check=False)
        return True
    except OSError:
        return False


def build_video(frames, output_dir, timefreq, label, outvar, fps=4):
    if not frames:
        raise ValueError("No frames were generated. Nothing to compile into a video.")
    if not _ffmpeg_available():
        raise RuntimeError("ffmpeg is required to create an MP4 video from the generated frames.")

    list_path = output_dir / f"{timefreq}_{label}_{outvar}_frames.list"
    if list_path.exists():
        list_path.unlink()

    duration = 1.0 / max(fps, 1)
    with list_path.open("w", encoding="utf-8") as list_file:
        for frame in frames:
            frame_path = str(Path(frame).resolve())
            list_file.write(f"file '{frame_path}'\nduration {duration}\n")
        list_file.write(f"file '{str(Path(frames[-1]).resolve())}'\n")

    output_video = output_dir / f"{timefreq}_{label}_{outvar}.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_path),
            "-vf",
            f"fps={fps},pad=ceil(iw/2)*2:ceil(ih/2)*2",
            "-frames:v",
            str(len(frames)),
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-pix_fmt",
            "yuv420p",
            str(output_video),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return output_video


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.strip())
    parser.add_argument("--exppath", required=True, help="Full path to the experiment directory")
    parser.add_argument("--timefreq", required=True, help="Sampling interval, e.g. 1y, 1m, 2m, 5d, 1d, 15d")
    parser.add_argument("--label", required=True, help="NetCDF family label, e.g. ptrc_T")
    parser.add_argument("--outvar", required=True, help="Variable to extract from each file")
    parser.add_argument("--video-file", action="store_true", help="Generate the MP4 video in the output directory")
    parser.add_argument("--fps", type=int, default=4, help="Frames-per-second used for the MP4 export")
    parser.add_argument("--depth", type=int, default=None, help="Depth level to extract for variables with a depth-like dimension; defaults to 0 (surface layer)")
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    exppath = validate_experiment_path(args.exppath)
    files = collect_matching_files(exppath, args.timefreq, args.label)
    validate_file_sequence(files, args.outvar)

    slices_by_file = build_slices_dict(exppath, args.timefreq, args.label, args.outvar, depth=args.depth)
    depth_level = next(iter(slices_by_file.values()), {}).get("depth_level")
    depth_value = depth_level if depth_level is not None else 0
    if not 0 <= depth_value <= 999:
        raise ValueError(f"Depth level {depth_value} cannot be represented as a three-digit output suffix.")
    padded_depth_level = f"{depth_value:03d}"
    output_dir = exppath / f"video_frames_{args.timefreq}_{args.label}_{args.outvar}_dlev{padded_depth_level}"
    output_dir.mkdir(parents=True, exist_ok=True)
    print(f"Output directory: {output_dir.resolve()}")
    vmin, vmax = _determine_global_color_range(slices_by_file)
    frames = build_frames(slices_by_file, output_dir, args.outvar, vmin=vmin, vmax=vmax)

    if args.video_file:
        video_path = build_video(frames, output_dir, args.timefreq, args.label, args.outvar, fps=args.fps)
    else:
        video_path = None

    print(f"Collected {len(files)} input files from {exppath}")
    print(f"Generated {len(frames)} frames in {output_dir}")
    if video_path is not None:
        print(f"Video saved to {video_path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # pragma: no cover - CLI error handling
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1)
