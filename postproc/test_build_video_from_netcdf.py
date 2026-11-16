import importlib.util
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

SCRIPT_PATH = Path(__file__).with_name("build_video_from_netcdf.py")

spec = importlib.util.spec_from_file_location("build_video_from_netcdf", SCRIPT_PATH)
if spec is None or spec.loader is None:
    raise RuntimeError(f"Could not load script from {SCRIPT_PATH}")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class BuildVideoFromNetcdfTests(unittest.TestCase):
    def test_main_adds_validated_depth_suffix_to_default_output_directory(self):
        self._assert_main_output_directory(depth=None, validated_depth_level=None, suffix="dlev000")

    def test_main_adds_nonzero_validated_depth_suffix_to_default_output_directory(self):
        self._assert_main_output_directory(depth=12, validated_depth_level=12, suffix="dlev012")

    def test_main_keeps_three_digits_for_highest_supported_depth(self):
        self._assert_main_output_directory(depth=999, validated_depth_level=999, suffix="dlev999")

    def test_main_uses_the_generated_directory_for_video_output(self):
        self._assert_main_output_directory(
            depth=4,
            validated_depth_level=4,
            suffix="dlev004",
            video=True,
        )

    def test_parse_args_rejects_removed_output_dir_option(self):
        with self.assertRaises(SystemExit):
            module.parse_args([
                "--exppath", "/tmp/ORCA2_ICE_PISCES/EXP00",
                "--timefreq", "1m",
                "--label", "ptrc_T",
                "--outvar", "temp",
                "--output-dir", "/tmp/frames",
            ])

    def test_main_rejects_depth_levels_that_cannot_fit_three_digits(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            exppath = Path(tmpdir) / "ORCA2_ICE_PISCES" / "EXP00"
            exppath.mkdir(parents=True)
            (exppath / "ORCA2_1m_20240101_20240131_ptrc_T.nc").touch()
            args = [
                "--exppath", str(exppath),
                "--timefreq", "1m",
                "--label", "ptrc_T",
                "--outvar", "temp",
                "--depth", "1000",
            ]

            with patch.object(module, "validate_file_sequence"), \
                    patch.object(module, "build_slices_dict", return_value={"file": {"depth_level": 1000}}):
                with self.assertRaisesRegex(ValueError, "cannot be represented as a three-digit output suffix"):
                    module.main(args)

    def _assert_main_output_directory(self, depth, validated_depth_level, suffix, video=False):
        with tempfile.TemporaryDirectory() as tmpdir:
            exppath = Path(tmpdir) / "ORCA2_ICE_PISCES" / "EXP00"
            exppath.mkdir(parents=True)
            input_file = exppath / "ORCA2_1m_20240101_20240131_ptrc_T.nc"
            input_file.touch()
            slices = {"file": {"depth_level": validated_depth_level}}
            captured = {}

            def capture_frames(slices_by_file, output_dir, outvar, vmin=None, vmax=None):
                captured["output_dir"] = output_dir
                return []

            def capture_video(frames, output_dir, timefreq, label, outvar, fps=4):
                captured["video_output_dir"] = output_dir
                return output_dir / f"{timefreq}_{label}_{outvar}.mp4"

            argv = [
                "--exppath", str(exppath),
                "--timefreq", "1m",
                "--label", "ptrc_T",
                "--outvar", "temp",
            ]
            if depth is not None:
                argv.extend(["--depth", str(depth)])
            if video:
                argv.append("--video-file")

            with patch.object(module, "validate_file_sequence"), \
                    patch.object(module, "build_slices_dict", return_value=slices) as build_slices, \
                    patch.object(module, "_determine_global_color_range", return_value=(0.0, 1.0)), \
                    patch.object(module, "build_frames", side_effect=capture_frames), \
                    patch.object(module, "build_video", side_effect=capture_video):
                self.assertEqual(module.main(argv), 0)

            expected_output_dir = exppath / f"video_frames_1m_ptrc_T_temp_{suffix}"
            self.assertEqual(captured["output_dir"], expected_output_dir)
            self.assertTrue(captured["output_dir"].is_dir())
            if video:
                self.assertEqual(captured["video_output_dir"], expected_output_dir)
            self.assertEqual(build_slices.call_args.kwargs["depth"], depth)

    def test_collect_matching_files_orders_by_datestart_and_ignores_non_matching_names(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            exppath = Path(tmpdir) / "ORCA2_ICE_PISCES" / "EXP00"
            exppath.mkdir(parents=True)
            files = [
                exppath / "ORCA2_1m_20240101_20240131_ptrc_T.nc",
                exppath / "noise.nc",
                exppath / "ORCA2_1m_20240201_20240229_ptrc_T.nc",
                exppath / "ORCA2_1m_20231201_20231231_ptrc_T.nc",
                exppath / "ORCA2_1d_20240101_20240102_ptrc_T.nc",
            ]
            for name in files:
                name.touch()

            collected = module.collect_matching_files(exppath, "1m", "ptrc_T")

            self.assertEqual(
                [path.name for path in collected],
                [
                    "ORCA2_1m_20231201_20231231_ptrc_T.nc",
                    "ORCA2_1m_20240101_20240131_ptrc_T.nc",
                    "ORCA2_1m_20240201_20240229_ptrc_T.nc",
                ],
            )

    def test_validate_file_sequence_checks_continuity_and_variable_presence(self):
        class FakeDataset:
            def __init__(self, variable_names):
                self.variables = {name: object() for name in variable_names}

        files = [
            Path("/tmp/ORCA2_1m_20240101_20240131_ptrc_T.nc"),
            Path("/tmp/ORCA2_1m_20240201_20240229_ptrc_T.nc"),
            Path("/tmp/ORCA2_1m_20240301_20240331_ptrc_T.nc"),
        ]

        def loader(path):
            return FakeDataset(["temp", "salinity"])

        self.assertIsNone(module.validate_file_sequence(files, "salinity", loader=loader))

        bad_files = files[:2]
        bad_files[1] = Path("/tmp/ORCA2_1m_20240302_20240331_ptrc_T.nc")

        with self.assertRaisesRegex(ValueError, "dateend.*datestart"):
            module.validate_file_sequence(bad_files, "salinity", loader=loader)

        with self.assertRaisesRegex(ValueError, "does not contain variable"):
            module.validate_file_sequence(files, "velocity", loader=loader)


if __name__ == "__main__":
    unittest.main()
