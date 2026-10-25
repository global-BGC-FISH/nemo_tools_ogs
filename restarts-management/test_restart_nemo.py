import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import restart_nemo


class RestartNemoTests(unittest.TestCase):
    def make_repository(self, configuration="ORCA2_ICE_PISCES", with_tools=True, mpi_processes=2):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        repo = Path(temporary.name) / "nemo"
        experiment = repo / "cfgs" / configuration / "EXP00"
        experiment.mkdir(parents=True)

        (experiment / "namelist_cfg").write_text(
            "cn_exp = 'EXP00'\nnn_it000 = 1\nnn_itend = 120\n", encoding="utf-8"
        )
        (experiment / "ocean.output").write_text(
            "Number of mpi processes: {}\n".format(mpi_processes), encoding="utf-8"
        )
        (experiment / "namelist_ref").write_text(
            "nn_it000 = 1\nnn_itend = 120 ! last time step (std 40)\n"
            "ln_rstart = .false.\nnn_rstctl = 0\n"
            "cn_ocerst_in = 'old'\ncn_icbrst_in = 'old'\n! keep this comment\n",
            encoding="utf-8",
        )
        (experiment / "namelist_ice_ref").write_text(
            "cn_icerst_in = 'old'\n", encoding="utf-8"
        )
        (experiment / "namelist_top_ref").write_text(
            "ln_rsttr = .false.\ncn_trcrst_in = 'old'\n", encoding="utf-8"
        )

        iteration = "00000120"
        for suffix in restart_nemo.RESTART_FAMILIES:
            for rank in range(mpi_processes):
                restart = experiment / "EXP00_{}_restart{}_{}.nc".format(
                    iteration, suffix, "{:04d}".format(rank)
                )
                restart.touch()

        tools = repo / "tools/REBUILD_NEMO"
        tools.mkdir(parents=True)
        (tools / "rebuild_nemo").touch()
        (repo / "tools/maketools").touch()
        if with_tools:
            binaries = tools / "BLD/bin"
            binaries.mkdir(parents=True)
            for relative in restart_nemo.REBUILD_EXECUTABLES:
                (repo / relative).touch()
        return repo, experiment

    @staticmethod
    def successful_runner(repo, calls):
        def run(command, cwd, capture_output, text):
            calls.append(command)
            if command[0] == "./tools/maketools":
                binary_dir = repo / "tools/REBUILD_NEMO/BLD/bin"
                binary_dir.mkdir(parents=True, exist_ok=True)
                for relative in restart_nemo.REBUILD_EXECUTABLES:
                    (repo / relative).touch()
            elif command[0] == "bash" and command[1] == "-c":
                (repo / (command[5] + ".nc")).write_text("rebuilt", encoding="utf-8")
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        return run

    def test_full_restart_supports_relative_path_and_updates_namelists(self):
        repo, experiment = self.make_repository(configuration="X3_ORCA2_ICE_PISCES")
        calls = []
        kept_trajectory = experiment / "trajectory_icebergs_00010101-00020101_0000.nc"
        removed_trajectory = experiment / "trajectory_icebergs_00010101-00020101_0001.nc"
        removed_trajectory_other_dates = experiment / "trajectory_icebergs_19990101-20000101_0001.nc"
        out_of_range_trajectory = experiment / "trajectory_icebergs_00010101-00020101_0002.nc"
        for trajectory in (
            kept_trajectory,
            removed_trajectory,
            removed_trajectory_other_dates,
            out_of_range_trajectory,
        ):
            trajectory.touch()

        result = restart_nemo.prepare_restart(
            "auto_no_oasis",
            repo,
            "cfgs/X3_ORCA2_ICE_PISCES/EXP00",
            25,
            runner=self.successful_runner(repo, calls),
        )

        self.assertEqual(result["restart_iteration"], "00000120")
        self.assertEqual(result["new_nn_it000"], 121)
        self.assertEqual(result["new_nn_itend"], 145)
        self.assertEqual(result["mpi_processes"], 2)
        self.assertTrue(kept_trajectory.is_file())
        self.assertFalse(removed_trajectory.exists())
        self.assertFalse(removed_trajectory_other_dates.exists())
        self.assertTrue(out_of_range_trajectory.is_file())
        rebuild_calls = [call for call in calls if call[0] == "bash" and call[1] == "-c"]
        self.assertEqual(len(rebuild_calls), 4)
        self.assertEqual(
            [call[2] for call in rebuild_calls],
            ['source ./arch/arch-auto_no_oasis.env && exec "$@"'] * 4,
        )
        self.assertEqual(
            [call[5].rsplit("_restart", 1)[-1] for call in rebuild_calls],
            ["_ice", "_icb", "_trc", ""],
        )
        self.assertTrue((experiment / "EXP00_00000120_restart.nc").is_file())
        for suffix in restart_nemo.RESTART_FAMILIES:
            for rank in range(2):
                self.assertFalse(
                    (
                        experiment
                        / "EXP00_00000120_restart{}_{}.nc".format(
                            suffix, "{:04d}".format(rank)
                        )
                    ).exists()
                )
        self.assertEqual(
            (experiment / "namelist_ref").read_text(encoding="utf-8"),
            "nn_it000 = 1\nnn_itend = 120 ! last time step (std 40)\n"
            "ln_rstart = .true.\nnn_rstctl = 2\n"
            'cn_ocerst_in = "EXP00_00000120_restart"\n'
            'cn_icbrst_in = "EXP00_00000120_restart_icb"\n! keep this comment\n',
        )
        self.assertEqual(
            (experiment / "namelist_cfg").read_text(encoding="utf-8"),
            "cn_exp = 'EXP00'\nnn_it000 = 121\nnn_itend = 145\n",
        )
        self.assertEqual(
            (experiment / "namelist_ice_ref").read_text(encoding="utf-8"),
            'cn_icerst_in = "EXP00_00000120_restart_ice"\n',
        )
        self.assertEqual(
            (experiment / "namelist_top_ref").read_text(encoding="utf-8"),
            'ln_rsttr = .true.\ncn_trcrst_in = "EXP00_00000120_restart_trc"\n',
        )

    def test_absolute_path_and_fixed_namelist_step_increment(self):
        repo, experiment = self.make_repository(mpi_processes=1)
        namelist_ref = experiment / "namelist_ref"
        namelist_ref.write_text(
            "nn_it000 = 1\nnn_itend = 5840 ! comment value std 40 is ignored\n"
            "ln_rstart = .false.\nnn_rstctl = 0\n"
            "cn_ocerst_in = 'old'\ncn_icbrst_in = 'old'\n! keep this comment\n",
            encoding="utf-8",
        )
        calls = []

        result = restart_nemo.prepare_restart(
            "auto", repo, experiment, runner=self.successful_runner(repo, calls)
        )

        self.assertEqual(result["ntstep_to_add"], 5840)
        self.assertEqual(result["new_nn_itend"], 5960)
        self.assertEqual((experiment / "tstep_increment_ref").read_text(encoding="utf-8"), "5840\n")

    def test_existing_increment_ref_is_used_and_must_equal_5840(self):
        repo, experiment = self.make_repository(mpi_processes=1)
        namelist_ref = experiment / "namelist_ref"
        increment_ref = experiment / "tstep_increment_ref"
        increment_ref.write_text("5840\n", encoding="utf-8")

        self.assertEqual(restart_nemo._get_step_increment(None, namelist_ref), 5840)

        increment_ref.write_text("40\n", encoding="utf-8")
        with self.assertRaisesRegex(restart_nemo.RestartError, "richiesto 5840"):
            restart_nemo._get_step_increment(None, namelist_ref)

    def test_existing_increment_ref_must_contain_one_integer_row(self):
        repo, experiment = self.make_repository(mpi_processes=1)
        namelist_ref = experiment / "namelist_ref"
        increment_ref = experiment / "tstep_increment_ref"
        increment_ref.write_text("5840\nextra\n", encoding="utf-8")

        with self.assertRaisesRegex(restart_nemo.RestartError, "una sola riga"):
            restart_nemo._get_step_increment(None, namelist_ref)

    def test_default_increment_rejects_unexpected_namelist_values(self):
        repo, experiment = self.make_repository(mpi_processes=1)
        runner = Mock()

        with self.assertRaisesRegex(restart_nemo.RestartError, "nn_it000 = 1 e nn_itend = 5840"):
            restart_nemo.prepare_restart(
                "auto", repo, experiment, runner=runner
            )

        runner.assert_not_called()

    def test_rebuild_commands_run_from_nemo_repository(self):
        repo, experiment = self.make_repository(mpi_processes=1)
        calls = []
        working_directories = []
        successful_runner = self.successful_runner(repo, calls)

        def runner(command, cwd, capture_output, text):
            working_directories.append(Path(cwd))
            return successful_runner(command, cwd, capture_output, text)

        restart_nemo.prepare_restart(
            "auto", repo, "cfgs/ORCA2_ICE_PISCES/EXP00", 10, runner=runner
        )

        self.assertTrue(working_directories)
        self.assertTrue(all(directory == repo.resolve() for directory in working_directories))

    def test_missing_rank_file_stops_before_running_commands(self):
        repo, experiment = self.make_repository(mpi_processes=1)
        (experiment / "EXP00_00000120_restart_trc_0000.nc").unlink()
        runner = Mock()

        with self.assertRaisesRegex(restart_nemo.RestartError, "restart_trc_0000.nc"):
            restart_nemo.prepare_restart(
                "auto", repo, "cfgs/ORCA2_ICE_PISCES/EXP00", 10, runner=runner
            )

        runner.assert_not_called()

    def test_existing_rebuilt_output_is_reported_and_overwritten(self):
        repo, experiment = self.make_repository(mpi_processes=1)
        output = experiment / "EXP00_00000120_restart_ice.nc"
        output.write_text("preserve", encoding="utf-8")
        calls = []
        runner = self.successful_runner(repo, calls)
        stdout = io.StringIO()

        with contextlib.redirect_stdout(stdout):
            restart_nemo.prepare_restart(
                "auto", repo, "cfgs/ORCA2_ICE_PISCES/EXP00", 10, runner=runner
            )

        self.assertIn(
            "Output rebuild già esistente; i seguenti file saranno sovrascritti:",
            stdout.getvalue(),
        )
        self.assertIn(output.name, stdout.getvalue())
        self.assertEqual(len([call for call in calls if call[0] == "bash" and call[1] == "-c"]), 4)
        self.assertEqual(output.read_text(encoding="utf-8"), "rebuilt")

    def test_missing_build_binary_rebuilds_toolchain(self):
        repo, experiment = self.make_repository(with_tools=False, mpi_processes=1)
        build_dir = repo / "tools/REBUILD_NEMO/BLD"
        build_dir.mkdir()
        remaining = repo / restart_nemo.REBUILD_EXECUTABLES[0]
        remaining.parent.mkdir(parents=True)
        remaining.touch()
        calls = []

        result = restart_nemo.prepare_restart(
            "auto", repo, "cfgs/ORCA2_ICE_PISCES/EXP00", 10,
            runner=self.successful_runner(repo, calls),
        )

        self.assertTrue(result["rebuilt_tools"])
        self.assertEqual(calls[0], ["./tools/maketools", "-m", "auto", "-j4", "-n", "REBUILD_NEMO"])
        self.assertTrue(all((repo / relative).is_file() for relative in restart_nemo.REBUILD_EXECUTABLES))

    def test_failed_rebuild_does_not_edit_namelists(self):
        repo, experiment = self.make_repository(mpi_processes=1)
        original = (experiment / "namelist_ref").read_text(encoding="utf-8")

        def failed_runner(command, cwd, capture_output, text):
            return SimpleNamespace(returncode=2, stdout="", stderr="rebuild failed")

        with self.assertRaisesRegex(restart_nemo.RestartError, "rebuild failed"):
            restart_nemo.prepare_restart(
                "auto", repo, "cfgs/ORCA2_ICE_PISCES/EXP00", 10, runner=failed_runner
            )

        self.assertEqual((experiment / "namelist_ref").read_text(encoding="utf-8"), original)

    def test_nonpositive_increment_is_rejected(self):
        with self.assertRaisesRegex(restart_nemo.RestartError, "intero positivo"):
            restart_nemo._get_step_increment(0, Path("namelist_ref"))

    def test_increment_accepts_leading_zeroes(self):
        self.assertEqual(restart_nemo._get_step_increment("010", Path("namelist_ref")), 10)


if __name__ == "__main__":
    unittest.main()