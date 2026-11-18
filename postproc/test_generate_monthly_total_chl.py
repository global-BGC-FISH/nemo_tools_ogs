import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from netCDF4 import Dataset


SCRIPT = Path(__file__).with_name("generate_monthly_total_chl.py")


def create_input(path, missing=None, bad_dimensions=False):
    with Dataset(path, "w") as ds:
        for name, size in (("axis_nbounds", 2), ("x", 3), ("y", 2),
                           ("deptht", 2), ("time_counter", 2)):
            ds.createDimension(name, size)
        ds.title = "original experiment"
        dimensions = {
            "nav_lat": ("y", "x"), "nav_lon": ("y", "x"),
            "deptht": ("deptht",), "deptht_bounds": ("deptht", "axis_nbounds"),
            "time_centered": ("time_counter",),
            "time_centered_bounds": ("time_counter", "axis_nbounds"),
            "time_counter": ("time_counter",),
            "time_counter_bounds": ("time_counter", "axis_nbounds"),
        }
        for index, (name, dims) in enumerate(dimensions.items()):
            variable = ds.createVariable(name, "f4", dims, fill_value=-999)
            variable.units = f"unit-{index}"
            values = np.arange(np.prod(variable.shape), dtype="f4").reshape(variable.shape)
            variable[:] = values + index
        # Exercise copying packed coordinate values without double scaling.
        ds["deptht"].scale_factor = np.float32(0.5)
        for name in ("NCHL", "DCHL"):
            if name == missing:
                continue
            dims = ("time_counter", "deptht", "x", "y") if bad_dimensions else (
                "time_counter", "deptht", "y", "x")
            var = ds.createVariable(name, "f4", dims, fill_value=1.e20)
            var.units = "gChl/m3"
            var.long_name = name
            var.coordinates = "time_centered nav_lat nav_lon"
            var.cell_methods = "time: mean"
            values = np.arange(np.prod(var.shape), dtype="f4").reshape(var.shape) / 1000
            values += 0.01 if name == "NCHL" else 0.02
            var[:] = values
            var[0, 0, 0, 0 if name == "NCHL" else 1] = var._FillValue


class GenerateMonthlyChlTests(unittest.TestCase):
    def run_script(self, expdir, prefix="result"):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--expdir", str(expdir), "--prefixout", prefix],
            capture_output=True, text=True,
        )

    def test_outputs_match_each_year_and_preserve_coordinates_and_masks(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp) / "EXP01"
            expdir.mkdir()
            for year in (2001, 2002):
                create_input(expdir / f"ORCA2_1m_{year}0101_{year}1231_ptrc_T.nc")
            create_input(expdir / "ORCA2_1m_20030101_20031231_ptrc_T.nc", missing="DCHL")
            create_input(expdir / "ORCA2_1m_20040101_20051231_ptrc_T.nc")
            result = self.run_script(expdir)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("missing DCHL", result.stderr)
            self.assertEqual(len(list(expdir.glob("result*.nc"))), 2)
            for year in (2001, 2002):
                with Dataset(expdir / f"ORCA2_1m_{year}0101_{year}1231_ptrc_T.nc") as src:
                    with Dataset(expdir / f"result_1m_{year}0101_{year}1231_CHL_TOT.nc") as dst:
                        self.assertTrue(dst.dimensions["time_counter"].isunlimited())
                        self.assertEqual(set(dst.dimensions), set(src.dimensions))
                        self.assertEqual(dst.title, src.title)
                        total = dst["CHL_TOT"]
                        self.assertEqual(total.dimensions, ("time_counter", "deptht", "y", "x"))
                        self.assertEqual(total.dtype, np.dtype("f4"))
                        self.assertEqual(total.units, "mgChl/m3")
                        self.assertEqual(total.long_name, "Total chlorophyl Concentration")
                        self.assertEqual(total.cell_methods, "time: mean")
                        expected = (src["NCHL"][:] + src["DCHL"][:]) * 1000
                        np.testing.assert_array_equal(np.ma.getmaskarray(total[:]),
                                                      np.ma.getmaskarray(expected))
                        np.testing.assert_allclose(total[:].compressed(), expected.compressed())
                        for name in ("nav_lat", "nav_lon", "deptht", "deptht_bounds",
                                     "time_centered", "time_centered_bounds",
                                     "time_counter", "time_counter_bounds"):
                            self.assertEqual(dst[name].dimensions, src[name].dimensions)
                            self.assertEqual(dst[name].units, src[name].units)
                            np.testing.assert_array_equal(dst[name][:], src[name][:])

    def test_invalid_inputs_and_no_eligible_files_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            expdir = root / "EXP01"
            expdir.mkdir()
            for path in (root, root / "EXP1", root / "EXP02", Path("EXP01")):
                self.assertNotEqual(self.run_script(path).returncode, 0)
            self.assertNotEqual(self.run_script(expdir, "../bad").returncode, 0)
            self.assertNotEqual(self.run_script(expdir).returncode, 0)
            create_input(expdir / "ORCA2_1m_20010101_20011231_ptrc_T.nc", missing="NCHL")
            result = self.run_script(expdir)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("missing NCHL", result.stderr)

    def test_invalid_dimensions_do_not_replace_existing_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp) / "EXP00"
            expdir.mkdir()
            create_input(expdir / "ORCA2_1m_20010101_20011231_ptrc_T.nc", bad_dimensions=True)
            output = expdir / "result_1m_20010101_20011231_CHL_TOT.nc"
            output.write_bytes(b"existing output")
            result = self.run_script(expdir)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("must have dimensions", result.stderr)
            self.assertEqual(output.read_bytes(), b"existing output")

    def test_packed_inputs_are_unpacked_before_calculation(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp) / "EXP00"
            expdir.mkdir()
            source = expdir / "ORCA2_1m_20010101_20011231_ptrc_T.nc"
            create_input(source)
            with Dataset(source, "a") as ds:
                for name in ("NCHL", "DCHL"):
                    ds[name].scale_factor = np.float32(0.5)
                    ds[name].add_offset = np.float32(0.001)
                    ds[name].valid_range = np.array([0, 1], dtype="f4")
            result = self.run_script(expdir)
            self.assertEqual(result.returncode, 0, result.stderr)
            with Dataset(source) as src:
                with Dataset(expdir / "result_1m_20010101_20011231_CHL_TOT.nc") as dst:
                    total = dst["CHL_TOT"]
                    self.assertNotIn("scale_factor", total.ncattrs())
                    self.assertNotIn("add_offset", total.ncattrs())
                    self.assertNotIn("valid_range", total.ncattrs())
                    expected = (src["NCHL"][:] + src["DCHL"][:]) * 1000
                    np.testing.assert_array_equal(np.ma.getmaskarray(total[:]),
                                                  np.ma.getmaskarray(expected))
                    np.testing.assert_allclose(total[:].compressed(), expected.compressed())


if __name__ == "__main__":
    unittest.main()
