import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from netCDF4 import Dataset

from postproc import plot_masks


SCRIPT = Path(__file__).with_name("plot_masks.py")


def create_mask(path, variable_name, values, dimensions=("y", "x")):
    values = np.asarray(values, dtype="f4")
    with Dataset(path, "w") as dataset:
        for dim, size in zip(dimensions, values.shape):
            dataset.createDimension(dim, size)
        variable = dataset.createVariable(variable_name, "f4", dimensions, fill_value=-9999)
        variable[:] = values


class PlotMasksTests(unittest.TestCase):
    def run_script(self, directory, original, scaled, masktype):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--origmask", str(original),
             "--scaledmasks", str(scaled), "--masktype", masktype],
            cwd=directory, capture_output=True, text=True,
        )

    def test_mask_pairs_produce_png_with_original_and_scaled_grids(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            for masktype, original_name, scaled_name in (
                ("mean", "MeanMask", "MeanMaskScaled"),
                ("core", "CoreMask", "CoreMaskScaled"),
            ):
                original = directory / f"{masktype}_original.nc"
                scaled = directory / f"{masktype}_scaled.nc"
                create_mask(original, original_name, [[1, 2, 17], [4, -9999, 0]])
                create_mask(scaled, scaled_name, [[17, 1], [3, 4], [2, 1]])
                result = self.run_script(directory, original, scaled, masktype)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("excluding 1 values outside regions 1-17", result.stderr)
                output = directory / f"biome_masks_{masktype}.png"
                self.assertTrue(output.is_file())
                self.assertGreater(plt.imread(output).size, 0)
                orig_data = plot_masks.read_mask(original, original_name)
                scaled_data = plot_masks.read_mask(scaled, scaled_name)
                self.assertTrue(orig_data.mask[1, 1])
                self.assertTrue(orig_data.mask[1, 2])
                figure = plot_masks.make_figure(orig_data, scaled_data, masktype)
                try:
                    self.assertEqual(len(figure.axes), 3)
                    left, right, colorbar = figure.axes
                    self.assertIn("Original", left.get_title())
                    self.assertIn("Scaled", right.get_title())
                    np.testing.assert_array_equal(left.images[0].get_array(), orig_data)
                    np.testing.assert_array_equal(right.images[0].get_array(), scaled_data)
                    self.assertIs(left.images[0].norm, right.images[0].norm)
                    self.assertIs(left.images[0].cmap, right.images[0].cmap)
                    self.assertEqual(len(np.unique(left.images[0].cmap(np.arange(17)), axis=0)), 17)
                    np.testing.assert_array_equal(left.images[0].norm(np.arange(1, 18)),
                                                  np.arange(17))
                    np.testing.assert_array_equal(colorbar.get_yticks(), np.arange(1, 18))
                finally:
                    plt.close(figure)

    def test_missing_paths_and_selected_variables_are_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original = directory / "original.nc"
            scaled = directory / "scaled.nc"
            create_mask(original, "MeanMask", [[1]])
            create_mask(scaled, "MeanMaskScaled", [[1]])
            result = self.run_script(directory, directory / "missing.nc", scaled, "mean")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("--origmask", result.stderr)
            result = self.run_script(directory, original, directory / "missing.nc", "mean")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("--scaledmasks", result.stderr)
            result = self.run_script(directory, original, scaled, "core")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("CoreMask", result.stderr)
            create_mask(original, "CoreMask", [[1]])
            result = self.run_script(directory, original, scaled, "core")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("CoreMaskScaled", result.stderr)
            self.assertNotEqual(self.run_script(directory, original, scaled, "other").returncode, 0)

    def test_bad_mask_dimensions_and_fractional_regions_are_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original = directory / "original.nc"
            scaled = directory / "scaled.nc"
            create_mask(scaled, "MeanMaskScaled", [[1, 2]])
            create_mask(original, "MeanMask", [[[1, 2]]], dimensions=("time", "y", "x"))
            result = self.run_script(directory, original, scaled, "mean")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("must be a 2D mask", result.stderr)
            create_mask(original, "MeanMask", [[1, 2.5]])
            result = self.run_script(directory, original, scaled, "mean")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("non-integer region values", result.stderr)
            self.assertFalse((directory / "biome_masks_mean.png").exists())


if __name__ == "__main__":
    unittest.main()
