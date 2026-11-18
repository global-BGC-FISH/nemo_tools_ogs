import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from netCDF4 import Dataset


SCRIPT = Path(__file__).with_name("compute_regional_total_chl_means.py")


def create_mask(path, missing=None, transposed=False):
    with Dataset(path, "w") as dataset:
        dataset.createDimension("y", 2)
        dataset.createDimension("x", 4)
        dims = ("x", "y") if transposed else ("y", "x")
        for name, values in (
            ("MeanMaskScaled", [[1, 1, 2, -2147483648], [17, 0, 2, 3]]),
            ("CoreMaskScaled", [[2, 1, 1, -2147483648], [17, 0, 2, 3]]),
        ):
            if name != missing:
                variable = dataset.createVariable(name, "i4", dims, fill_value=-2147483648)
                variable[:] = np.array(values).T if transposed else values


def create_chl(path, months=12, nx=4, missing=False, bad_dimensions=False):
    with Dataset(path, "w") as dataset:
        for name, size in (("time_counter", months), ("deptht", 2), ("y", 2), ("x", nx)):
            dataset.createDimension(name, size)
        if missing:
            return
        dims = (("time_counter", "deptht", "x", "y") if bad_dimensions
                else ("time_counter", "deptht", "y", "x"))
        chl = dataset.createVariable("CHL_TOT", "f4", dims, fill_value=1.e20)
        chl[:] = 9999
        if nx == 4 and not bad_dimensions:
            for month in range(months):
                chl[month, 0] = [[month + 1, month + 3, month + 10, 999],
                                 [month + 100, 500, month + 14, np.nan]]
            chl[0, 0, 0, 1] = chl._FillValue
            chl[0, 0, 0, 2] = np.nan


def read_csv(path):
    with path.open(newline="") as stream:
        return list(csv.reader(stream))


class RegionalChlorophyllMeansTests(unittest.TestCase):
    def run_script(self, expdir, mask, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--expdir", str(expdir),
             "--bmaskspath", str(mask), *args],
            capture_output=True, text=True,
        )

    def test_mean_and_core_masks_produce_17_regions_by_12_months(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp) / "EXP00"
            expdir.mkdir()
            mask = Path(tmp) / "mask.nc"
            create_mask(mask)
            for year in ("0003", "2002"):
                create_chl(expdir / f"POST_1m_{year}_CHL_TOT.nc")
            for args, masktype in (((), "mean"), (("--masktype", "core"), "core")):
                result = self.run_script(expdir, mask, *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                for year in ("0003", "2002"):
                    output = expdir / f"POST_mask_{masktype}_1m_{year}_CHL_TOT_means.csv"
                    rows = read_csv(output)
                    self.assertEqual(len(rows), 18)
                    self.assertEqual(rows[0], [str(month) for month in range(1, 13)])
                    self.assertTrue(all(len(row) == 12 for row in rows))
                    self.assertEqual(rows[3], [""] * 12)
                    self.assertEqual(rows[4], [""] * 12)
                    self.assertEqual(float(rows[17][0]), 100)
                    self.assertEqual(float(rows[17][11]), 111)
                    if masktype == "mean":
                        self.assertEqual(float(rows[1][0]), 1)
                        self.assertEqual(float(rows[1][11]), 13)
                        self.assertEqual(float(rows[2][0]), 14)
                        self.assertEqual(float(rows[2][11]), 23)
                    else:
                        self.assertEqual(rows[1][0], "")
                        self.assertEqual(float(rows[1][11]), 17.5)
                        self.assertEqual(float(rows[2][0]), 7.5)
                        self.assertEqual(float(rows[2][11]), 18.5)

    def test_ineligible_files_are_skipped_and_bad_filenames_are_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            mask = expdir / "mask.nc"
            create_mask(mask)
            create_chl(expdir / "POST_1m_2001_CHL_TOT.nc")
            create_chl(expdir / "POST_1m_2002_CHL_TOT.nc", missing=True)
            create_chl(expdir / "POST_1m_2003_CHL_TOT.nc", nx=3)
            create_chl(expdir / "POST_1m_20040101_20041231_CHL_TOT.nc")
            create_chl(expdir / "POST_1m_123_CHL_TOT.nc")
            create_chl(expdir / "POST_1m_20ab_CHL_TOT.nc")
            create_chl(expdir / "POST_1m_2004_CHL_TOT.nc.bak")
            result = self.run_script(expdir, mask)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("missing CHL_TOT", result.stderr)
            self.assertIn("dimensions do not match", result.stderr)
            self.assertEqual(len(list(expdir.glob("*.csv"))), 1)

    def test_bad_paths_and_masks_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            mask = expdir / "mask.nc"
            create_mask(mask, missing="CoreMaskScaled")
            self.assertIn("CoreMaskScaled", self.run_script(expdir, mask).stderr)
            self.assertNotEqual(self.run_script(expdir, expdir / "missing.nc").returncode, 0)
            self.assertNotEqual(self.run_script(Path("relative"), mask).returncode, 0)
            mask.unlink()
            create_mask(mask, transposed=True)
            result = self.run_script(expdir, mask)
            self.assertIn("must have dimensions (y, x)", result.stderr)
            self.assertNotEqual(result.returncode, 0)

    def test_bad_time_count_or_dimension_order_never_replaces_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            mask = expdir / "mask.nc"
            create_mask(mask)
            input_path = expdir / "POST_1m_2001_CHL_TOT.nc"
            output = expdir / "POST_mask_mean_1m_2001_CHL_TOT_means.csv"
            output.write_text("existing output")
            for options, message in (({"months": 11}, "12 months"),
                                     ({"months": 13}, "12 months"),
                                     ({"bad_dimensions": True}, "must have dimensions")):
                create_chl(input_path, **options)
                result = self.run_script(expdir, mask)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertEqual(output.read_text(), "existing output")


if __name__ == "__main__":
    unittest.main()
