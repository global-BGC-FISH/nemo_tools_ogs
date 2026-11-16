import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from netCDF4 import Dataset


SCRIPT = Path(__file__).with_name("scale_mesh_mask.py")


def create_map(path, lon, lat, mask=None, variable="MeanBiomes", year=False, nav=False):
    lon = np.asarray(lon, dtype=float)
    lat = np.asarray(lat, dtype=float)
    with Dataset(path, "w", format="NETCDF4") as dataset:
        dataset.createDimension("y", lon.shape[0])
        dataset.createDimension("x", lon.shape[1])
        if year:
            dataset.createDimension("year", 2)
        lon_name, lat_name = ("nav_lon", "nav_lat") if nav else ("lon", "lat")
        dataset.createVariable(lon_name, "f8", ("y", "x"))[:] = lon
        dataset.createVariable(lat_name, "f8", ("y", "x"))[:] = lat
        if mask is not None:
            dims = ("year", "y", "x") if year else ("y", "x")
            values = np.asarray(mask, dtype=float)
            dataset.createVariable(variable, "f8", dims, fill_value=np.nan)[:] = (
                np.stack([values, values + 1]) if year else values
            )


class ScaleMeshMaskTests(unittest.TestCase):
    def run_script(self, directory, original, reference):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--originalmap", str(original),
             "--referencemap", str(reference)],
            cwd=directory, text=True, capture_output=True,
        )

    def test_year_map_upsampling_wrap_missing_and_netcdf4(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original, reference = directory / "input.nc", directory / "reference.nc"
            create_map(original, [[0, 180], [0, 180]], [[-30, -30], [30, 30]],
                       [[1, np.nan], [16, 17]], year=True)
            create_map(reference, [[359, 170, 2], [359, 170, np.nan], [0, 180, 0]],
                       [[-31, -31, -31], [29, 29, 29], [0, 0, 0]], nav=True)
            result = self.run_script(directory, original, reference)
            self.assertEqual(result.returncode, 0, result.stderr)
            with Dataset(directory / "original_mesh_mask.nc") as saved:
                self.assertEqual(saved.data_model, "NETCDF4")
                self.assertNotIn("year", saved.dimensions)
                np.testing.assert_array_equal(saved["BiomesMask"][:].filled(-999),
                                              [[1, -999], [16, 17]])
            with Dataset(directory / "scaled_mesh_mask.nc") as saved:
                self.assertEqual(saved.data_model, "NETCDF4")
                self.assertEqual(saved["BiomesMask"].dtype, np.dtype("int32"))
                self.assertEqual(saved["BiomesMask"].dimensions, ("y", "x"))
                np.testing.assert_array_equal(saved["BiomesMask"][:].filled(-999),
                                              [[1, -999, 1], [16, 17, -999], [1, -999, 1]])
                np.testing.assert_array_equal(saved["lon"][:].filled(np.nan),
                                              [[359, 170, 2], [359, 170, np.nan], [0, 180, 0]])

    def test_existing_biomes_mask_downsampling_and_equal_size_warnings(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original, reference = directory / "input.nc", directory / "reference.nc"
            create_map(original, [[0, 90, 180], [0, 90, 180]], [[0, 0, 0], [20, 20, 20]],
                       [[1, 2, 3], [4, 5, 6]], variable="BiomesMask")
            create_map(reference, [[175, 3], [175, 3]], [[19, 19], [1, 1]])
            result = self.run_script(directory, original, reference)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("y sizes are equal", result.stderr)
            self.assertNotIn("x sizes are equal", result.stderr)
            self.assertFalse((directory / "original_mesh_mask.nc").exists())
            with Dataset(directory / "scaled_mesh_mask.nc") as saved:
                np.testing.assert_array_equal(saved["BiomesMask"][:], [[6, 4], [3, 1]])

    def test_curvilinear_grid_uses_nearest_coordinate_pair(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original, reference = directory / "input.nc", directory / "reference.nc"
            create_map(original, [[0, 10], [4, 14]], [[0, 0], [10, 10]], [[1, 2], [3, 4]])
            create_map(reference, [[3, 15], [359, 10]], [[9, 9], [0, 0]])
            result = self.run_script(directory, original, reference)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("x sizes are equal", result.stderr)
            self.assertIn("y sizes are equal", result.stderr)
            with Dataset(directory / "scaled_mesh_mask.nc") as saved:
                np.testing.assert_array_equal(saved["BiomesMask"][:], [[3, 4], [1, 2]])

    def test_one_dimensional_coordinates_and_reversed_mask_dimensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original, reference = directory / "input.nc", directory / "reference.nc"
            with Dataset(original, "w") as dataset:
                dataset.createDimension("x", 2)
                dataset.createDimension("y", 3)
                dataset.createVariable("lon", "f8", ("x",))[:] = [0, 180]
                dataset.createVariable("lat", "f8", ("y",))[:] = [-20, 0, 20]
                dataset.createVariable("MeanBiomes", "i4", ("x", "y"))[:] = [[1, 2, 3], [4, 5, 6]]
            create_map(reference, [[179, 1]], [[19, -19]])
            result = self.run_script(directory, original, reference)
            self.assertEqual(result.returncode, 0, result.stderr)
            with Dataset(directory / "scaled_mesh_mask.nc") as saved:
                np.testing.assert_array_equal(saved["BiomesMask"][:], [[6, 1]])

    def test_transposed_grids_singleton_time_and_year_in_middle(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original, reference = directory / "input.nc", directory / "reference.nc"
            with Dataset(original, "w") as dataset:
                for dim, size in (("x", 2), ("y", 3), ("year", 2)):
                    dataset.createDimension(dim, size)
                dataset.createVariable("lon", "f8", ("x", "y"))[:] = [[0, 0, 0], [180, 180, 180]]
                dataset.createVariable("lat", "f8", ("x", "y"))[:] = [[-20, 0, 20], [-20, 0, 20]]
                mask = dataset.createVariable("BiomesMask", "i4", ("x", "year", "y"))
                mask[:, 0, :] = [[1, 2, 3], [4, 5, 6]]
                mask[:, 1, :] = [[7, 8, 9], [10, 11, 12]]
            with Dataset(reference, "w") as dataset:
                for dim, size in (("time", 1), ("x", 2), ("y", 1)):
                    dataset.createDimension(dim, size)
                dataset.createVariable("nav_lon", "f8", ("time", "x", "y"))[:] = [[[179], [1]]]
                dataset.createVariable("nav_lat", "f8", ("time", "y", "x"))[:] = [[[19, -19]]]
            result = self.run_script(directory, original, reference)
            self.assertEqual(result.returncode, 0, result.stderr)
            with Dataset(directory / "scaled_mesh_mask.nc") as saved:
                np.testing.assert_array_equal(saved["BiomesMask"][:], [[6, 1]])
            with Dataset(directory / "original_mesh_mask.nc") as saved:
                np.testing.assert_array_equal(saved["BiomesMask"][:], [[1, 4], [2, 5], [3, 6]])

    def test_missing_mask_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original, reference = directory / "input.nc", directory / "reference.nc"
            create_map(original, [[0]], [[0]])
            create_map(reference, [[0]], [[0]])
            result = self.run_script(directory, original, reference)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("wrong original map", result.stderr)

    def test_fractional_biomes_are_rounded_and_missing_values_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original, reference = directory / "input.nc", directory / "reference.nc"
            lon = [[0, 30, 60, 90, 120, 150]]
            lat = [[0, 0, 0, 0, 0, 0]]
            create_map(original, lon, lat, [[1.1, 1.9, 2.5, 3.5, -1.6, np.nan]], year=True)
            create_map(reference, lon, lat)
            result = self.run_script(directory, original, reference)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("WARNING: original mask contains non-integer biome values", result.stdout)
            self.assertIn("Number of non-integer biome values: 5", result.stdout)
            for name in ("original_mesh_mask.nc", "scaled_mesh_mask.nc"):
                with Dataset(directory / name) as saved:
                    np.testing.assert_array_equal(
                        saved["BiomesMask"][:].filled(-999), [[1, 2, 2, 4, -2, -999]]
                    )

    def test_rounded_value_must_fit_integer_range_and_not_equal_fill_value(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original, reference = directory / "input.nc", directory / "reference.nc"
            create_map(reference, [[0]], [[0]])
            for value in (2147483647.6, -2147483647.6):
                with self.subTest(value=value):
                    create_map(original, [[0]], [[0]], [[value]])
                    result = self.run_script(directory, original, reference)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("outside the supported integer range", result.stderr)

    def test_output_must_not_overwrite_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original, reference = directory / "scaled_mesh_mask.nc", directory / "reference.nc"
            create_map(original, [[0]], [[0]], [[1]])
            create_map(reference, [[0]], [[0]])
            result = self.run_script(directory, original, reference)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("overwrite an input", result.stderr)
            with Dataset(original) as saved:
                self.assertIn("MeanBiomes", saved.variables)


if __name__ == "__main__":
    unittest.main()
