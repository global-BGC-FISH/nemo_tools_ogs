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


def create_satellite_csv(path):
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        regions = list(range(17, 0, -1))
        writer.writerow(regions)
        for day in range(357):
            writer.writerow([region * 1000 + day for region in regions])
    return path


def create_bfm_csv(path):
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        regions = list(range(17, 0, -1))
        writer.writerow(regions)
        for month in range(12):
            writer.writerow([region * 100 + month for region in regions])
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
            output = expdir / "POST_mask_mean_1m_all_CHL_TOT_means_overlap.png"
            self.assertTrue(output.is_file())
            self.assertGreater(plt.imread(output).size, 0)

    def test_single_year_is_padded_and_mask_type_is_selected(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            create_csv(expdir, "0002", "core")
            create_csv(expdir, "0002", "mean")
            result = self.run_script(expdir, "2", "--masktype", "core")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((expdir / "POST_mask_core_1m_0002_CHL_TOT_means.png").is_file())
            self.assertFalse((expdir / "POST_mask_mean_1m_0002_CHL_TOT_means.png").exists())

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
            output = expdir / "POST_mask_mean_1m_all_CHL_TOT_means_concatenate.png"
            self.assertTrue(output.is_file())
            self.assertGreater(plt.imread(output).size, 0)

    def test_dispose_is_ignored_with_warning_for_single_year(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            create_csv(expdir, "0001")
            output = expdir / "POST_mask_mean_1m_0001_CHL_TOT_means.png"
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
            self.assertTrue((expdir / "POST_mask_mean_1m_all_CHL_TOT_means_overlap.png").is_file())

    def test_satellite_data_plotted_by_region_for_single_and_overlapping_years(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            create_csv(expdir, "0001")
            create_csv(expdir, "0002")
            satpath = create_satellite_csv(expdir / "satellite.csv")
            satellite = plotter.read_satellite(satpath)
            for years in (["0001"], ["0001", "0002"]):
                data = [plotter.read_means(expdir / f"POST_mask_mean_1m_{year}_CHL_TOT_means.csv")
                        for year in years]
                figure = plotter.make_figure(years, data, "mean", satellite=satellite)
                try:
                    self.assertEqual([text.get_text() for text in figure.legends[0].get_texts()],
                                     ["NEMO-mean", "CMEMS-values"])
                    for region in range(17):
                        lines = figure.axes[region].lines
                        self.assertEqual(len(lines), len(years) + 1)
                        satline = lines[-1]
                        self.assertEqual(satline.get_color(), "blue")
                        self.assertEqual(satline.get_label(), "CMEMS-mean")
                        np.testing.assert_array_equal(satline.get_xdata(), np.arange(357))
                        np.testing.assert_array_equal(satline.get_ydata(),
                                                      (region + 1) * 1000 + np.arange(357))
                finally:
                    plt.close(figure)
            for year, args in (("1", ()), ("all", ("--dispose", "overlap"))):
                result = self.run_script(expdir, year, *args, "--satcompare", str(satpath))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("CMEMS sat values will be plotted", result.stdout)

    def test_satellite_concatenation_is_ignored_and_invalid_csv_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            create_csv(expdir, "0001")
            satpath = expdir / "satellite.csv"
            result = self.run_script(expdir, "all", "--dispose", "concatenate",
                                     "--satcompare", str(satpath))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("--satcompare is ignored", result.stderr)
            self.assertNotIn("CMEMS sat values will be plotted", result.stdout)

            for value in (str(satpath), "relative.csv", ""):
                result = self.run_script(expdir, "1", "--satcompare", value)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("--satcompare must be an absolute path", result.stderr)
            satpath.write_text("1,2\n3,4\n")
            result = self.run_script(expdir, "1", "--satcompare", str(satpath))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("357 rows of 17 values", result.stderr)
            create_satellite_csv(satpath)
            with satpath.open("a", newline="") as stream:
                csv.writer(stream).writerow([0] * 17)
            result = self.run_script(expdir, "1", "--satcompare", str(satpath))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("357 rows of 17 values", result.stderr)

    def test_bfm_line_and_legends_for_comparison_combinations(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            bfm = plotter.read_bfm(create_bfm_csv(expdir / "bfm.csv"))
            satellite = plotter.read_satellite(create_satellite_csv(expdir / "satellite.csv"))
            years = ["0001", "0002"]
            data = [np.full((17, 12), value) for value in (1, 2)]
            for bfm_values, satellite_values in ((None, None), (bfm, None),
                                                  (None, satellite), (bfm, satellite)):
                figure = plotter.make_figure(years, data, "mean",
                                             satellite=satellite_values, bfm=bfm_values)
                try:
                    labels = ["NEMO-mean"]
                    if bfm_values is not None:
                        labels.append("BFM-mean")
                    if satellite_values is not None:
                        labels.append("CMEMS-values")
                    legend = figure.legends[0]
                    self.assertEqual([text.get_text() for text in legend.get_texts()], labels)
                    for region in range(17):
                        lines = figure.axes[region].lines
                        self.assertEqual(len(lines), 2 + len(labels) - 1)
                        if bfm_values is not None:
                            line = lines[2]
                            self.assertEqual(line.get_color(), "green")
                            np.testing.assert_array_equal(line.get_xdata(), plotter.MONTH_POSITIONS)
                            np.testing.assert_array_equal(line.get_ydata(),
                                                          (region + 1) * 100 + np.arange(12))
                        if satellite_values is not None:
                            self.assertEqual(lines[-1].get_color(), "blue")
                    handles = legend.legend_handles
                    np.testing.assert_array_equal(handles[0].get_color(),
                                                  figure.axes[0].lines[1].get_color())
                    if bfm_values is not None:
                        self.assertEqual(handles[1].get_color(), "green")
                    if satellite_values is not None:
                        self.assertEqual(handles[-1].get_color(), "blue")
                finally:
                    plt.close(figure)

    def test_bfm_cli_suffixes_ignored_mode_and_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            expdir = Path(tmp)
            create_csv(expdir, "0001")
            bfmpath = create_bfm_csv(expdir / "bfm.csv")
            satpath = create_satellite_csv(expdir / "satellite.csv")
            result = self.run_script(expdir, "1", "--bfmcompare", str(bfmpath))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("BFM values will be plotted", result.stdout)
            self.assertTrue((expdir / "POST_mask_mean_1m_0001_CHL_TOT_means_bfmcmp.png").is_file())
            result = self.run_script(expdir, "all", "--dispose", "overlap",
                                     "--bfmcompare", str(bfmpath), "--satcompare", str(satpath))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((expdir / "POST_mask_mean_1m_all_CHL_TOT_means_overlap_satcmp_bfmcmp.png").is_file())
            result = self.run_script(expdir, "all", "--dispose", "concatenate",
                                     "--bfmcompare", str(expdir / "missing.csv"))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("--bfmcompare is ignored", result.stderr)
            self.assertNotIn("BFM values will be plotted", result.stdout)
            self.assertTrue((expdir / "POST_mask_mean_1m_all_CHL_TOT_means_concatenate.png").is_file())
            self.assertFalse((expdir / "POST_mask_mean_1m_all_CHL_TOT_means_concatenate_bfmcmp.png").exists())
            for value in (str(expdir / "missing.csv"), "relative.csv", ""):
                result = self.run_script(expdir, "1", "--bfmcompare", value)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("--bfmcompare must be an absolute path", result.stderr)
            bfmpath.write_text("1,2\n3,4\n")
            result = self.run_script(expdir, "1", "--bfmcompare", str(bfmpath))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("12 rows of 17 values", result.stderr)
            create_bfm_csv(bfmpath)
            with bfmpath.open(newline="") as stream:
                rows = list(csv.reader(stream))
            rows[1][0] = "invalid"
            with bfmpath.open("w", newline="") as stream:
                csv.writer(stream).writerows(rows)
            result = self.run_script(expdir, "1", "--bfmcompare", str(bfmpath))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("BFM CSV contains a non-numeric value", result.stderr)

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
            self.assertFalse((expdir / "POST_mask_mean_1m_0001_CHL_TOT_means.png").exists())
            path.write_text(",".join(str(i) for i in range(1, 13)) + "\n"
                            + ("1,2,3,4,5,6,7,8,9,10,11,wrong\n" * 17))
            result = self.run_script(expdir, "1")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("non-numeric value", result.stderr)


if __name__ == "__main__":
    unittest.main()
