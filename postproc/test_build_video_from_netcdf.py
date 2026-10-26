import importlib.util
import tempfile
import unittest
from datetime import date
from pathlib import Path

SCRIPT_PATH = Path(__file__).with_name("build_video_from_netcdf.py")

spec = importlib.util.spec_from_file_location("build_video_from_netcdf", SCRIPT_PATH)
if spec is None or spec.loader is None:
    raise RuntimeError(f"Could not load script from {SCRIPT_PATH}")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class BuildVideoFromNetcdfTests(unittest.TestCase):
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
