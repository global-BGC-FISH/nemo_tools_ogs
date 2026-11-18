import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

from postproc import plot_regional_total_chl_means as plotter


SCRIPT = Path(__file__).with_name("plot_regional_total_chl_means.py")


def create_csv(expdir, year, masktype="mean"):
    path = expdir / f"POST_mask_{masktype}_1m_{year}_CHL_TOT_means.csv"
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(range(1, 13))
        for region in range(1, 18):
            values = [int(year) + region * 100 + month for month in range(1, 13)]
            if region == 17:
                values[2] = ""
            writer.writerow(values)
    return path


class PlotRegionalTotalChlMeansTests(unittest.TestCase):
    def run_script(self, directory, year, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--expdir", str(directory), "--year", year, *args],
            capture_output=True, text=True,
        )

    def test_all_years_plot_data_and_use_stronger_color_for_latest_year(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            create_csv(expdir, "0010")
            create_csv(expdir, "0002")
            create_csv(expdir, "0009", "core")
            (expdir / "POST_mask_mean_00010101_00011231_monthly_CHL_TOT_means.csv").touch()
            (expdir / "POST_mask_mean_1m_002_CHL_TOT_means.csv").touch()
            (expdir / "POST_mask_mean_1m_0003_CHL_TOT_means.csv.bak").touch()
            files = plotter.collect_files(expdir, "mean", "all")
            self.assertEqual([year for year, _ in files], ["0002", "0010"])
            data = [plotter.read_means(path) for _, path in files]
            figure = plotter.make_figure([year for year, _ in files], data, "mean")
            try:
                self.assertEqual(len(figure.axes), 19)
                self.assertFalse(figure.axes[17].get_visible())
                for index in range(17):
                    ax = figure.axes[index]
                    self.assertEqual(ax.get_title(), f"Region {index + 1}")
                    self.assertEqual(len(ax.lines), 2)
                    self.assertEqual(ax.lines[0].get_label(), "NEMO-mean")
                    np.testing.assert_array_equal(ax.lines[0].get_xdata(), plotter.MONTH_POSITIONS)
                    np.testing.assert_equal(ax.lines[0].get_ydata(), data[0][index])
                    np.testing.assert_equal(ax.lines[1].get_ydata(), data[1][index])
                    self.assertEqual([tick.get_text() for tick in ax.get_xticklabels()], plotter.MONTHS)
                    self.assertGreater(ax.lines[0].get_color()[0:3].mean(),
                                       ax.lines[1].get_color()[0:3].mean())
                self.assertEqual(figure.legends[0].get_texts()[0].get_text(), "NEMO-mean")
                self.assertEqual(figure.axes[18].get_ylabel(), "Year")
                self.assertEqual([tick.get_text() for tick in figure.axes[18].get_yticklabels()],
                                 ["0002", "0010"])
            finally:
                plt.close(figure)
            result = self.run_script(expdir, "all", "--dispose", "overlap")
            self.assertEqual(result.returncode, 0, result.stderr)
            output = expdir / "POST_mask_mean_all_monthly_CHL_TOT_means_overlap.png"
            self.assertTrue(output.is_file())
            self.assertGreater(plt.imread(output).size, 0)

    def test_single_year_is_padded_and_mask_type_is_selected(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            create_csv(expdir, "0002", "core")
            create_csv(expdir, "0002", "mean")
            result = self.run_script(expdir, "2", "--masktype", "core")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((expdir / "POST_mask_core_0002_monthly_CHL_TOT_means.png").is_file())
            self.assertFalse((expdir / "POST_mask_mean_0002_monthly_CHL_TOT_means.png").exists())

    def test_concatenate_plots_one_ordered_line_per_region_with_year_ticks(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            create_csv(expdir, "0010")
            create_csv(expdir, "0002")
            files = plotter.collect_files(expdir, "mean", "all")
            years = [year for year, _ in files]
            data = [plotter.read_means(path) for _, path in files]
            figure = plotter.make_figure(years, data, "mean", "concatenate")
            try:
                self.assertEqual(len(figure.axes), 18)
                self.assertFalse(figure.axes[17].get_visible())
                for region in range(17):
                    ax = figure.axes[region]
                    self.assertEqual(len(ax.lines), 1)
                    line = ax.lines[0]
                    self.assertEqual(line.get_label(), "NEMO-mean")
                    np.testing.assert_array_equal(line.get_xdata(), np.arange(24) * 30 + 15)
                    np.testing.assert_equal(line.get_ydata(),
                                            np.concatenate([data[0][region], data[1][region]]))
                    np.testing.assert_array_equal(ax.get_xticks(), [180, 540])
                    self.assertEqual([tick.get_text() for tick in ax.get_xticklabels()], years)
                    np.testing.assert_allclose(line.get_color(), plt.get_cmap("Reds")(0.95))
            finally:
                plt.close(figure)
            result = self.run_script(expdir, "all", "--dispose", "concatenate")
            self.assertEqual(result.returncode, 0, result.stderr)
            output = expdir / "POST_mask_mean_all_monthly_CHL_TOT_means_concatenate.png"
            self.assertTrue(output.is_file())
            self.assertGreater(plt.imread(output).size, 0)

    def test_dispose_is_ignored_with_warning_for_single_year(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            create_csv(expdir, "0001")
            output = expdir / "POST_mask_mean_0001_monthly_CHL_TOT_means.png"
            baseline = self.run_script(expdir, "1")
            self.assertEqual(baseline.returncode, 0, baseline.stderr)
            expected = output.read_bytes()
            for dispose in ("overlap", "concatenate"):
                result = self.run_script(expdir, "1", "--dispose", dispose)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Warning: --dispose is ignored unless --year is all", result.stderr)
                self.assertEqual(output.read_bytes(), expected)
            self.assertNotEqual(self.run_script(expdir, "all", "--dispose", "invalid").returncode, 0)
            result = self.run_script(expdir, "all", "--dispose", "overlap")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((expdir / "POST_mask_mean_all_monthly_CHL_TOT_means_overlap.png").is_file())

    def test_invalid_arguments_missing_and_malformed_csv_report_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            for year in ("-1", "12345", "20a", "ALL"):
                self.assertNotEqual(self.run_script(expdir, year).returncode, 0)
            self.assertNotEqual(self.run_script(expdir, "1").returncode, 0)
            self.assertNotEqual(self.run_script(Path("relative"), "all").returncode, 0)
            self.assertNotEqual(self.run_script(expdir, "all", "--masktype", "other").returncode, 0)
            path = create_csv(expdir, "0001")
            path.write_text("invalid\n")
            result = self.run_script(expdir, "1")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("17 rows of 12 values", result.stderr)
            self.assertFalse((expdir / "POST_mask_mean_0001_monthly_CHL_TOT_means.png").exists())
            path.write_text(",".join(str(i) for i in range(1, 13)) + "\n"
                            + ("1,2,3,4,5,6,7,8,9,10,11,wrong\n" * 17))
            result = self.run_script(expdir, "1")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("non-numeric value", result.stderr)


if __name__ == "__main__":
    unittest.main()
