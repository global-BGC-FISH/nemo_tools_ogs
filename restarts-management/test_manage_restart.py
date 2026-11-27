import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import manage_restart


class SubmitJobTests(unittest.TestCase):
    def test_submit_renders_and_exports_zero_padded_run_index(self):
        with tempfile.TemporaryDirectory() as directory:
            experiment = Path(directory)
            slurm_file = experiment / "submit_nemo_dtc.slurm"
            slurm_file.write_text(
                "#SBATCH --job-name=nemo_@RUN_INDEX@\n"
                "#SBATCH --out=nemo_@RUN_INDEX@.out\n"
                "#SBATCH --err=nemo_@RUN_INDEX@.err\n",
                encoding="utf-8",
            )
            submitted_script = {}

            def submit(command, cwd, capture_output, text):
                submitted_script["content"] = (Path(cwd) / command[-1]).read_text(
                    encoding="utf-8"
                )
                submitted_script["command"] = command
                return SimpleNamespace(returncode=0, stdout="12345;cluster\n", stderr="")

            with patch.object(manage_restart.subprocess, "run", side_effect=submit):
                job_id = manage_restart.submit_job(slurm_file, experiment, 7)

            self.assertEqual(job_id, "12345")
            self.assertIn("--job-name=nemo_007", submitted_script["content"])
            self.assertIn("--out=nemo_007.out", submitted_script["content"])
            self.assertIn("--err=nemo_007.err", submitted_script["content"])
            self.assertIn("--export=ALL,RESTART_RUN_INDEX=007", submitted_script["command"])
            self.assertFalse(list(experiment.glob(".submit_nemo_dtc.007.*.slurm")))

    def test_submit_fails_when_template_has_no_run_index_placeholder(self):
        with tempfile.TemporaryDirectory() as directory:
            experiment = Path(directory)
            slurm_file = experiment / "submit.slurm"
            slurm_file.write_text("#SBATCH --job-name=static\n", encoding="utf-8")

            with patch.object(manage_restart.subprocess, "run") as submit:
                with self.assertRaisesRegex(RuntimeError, "missing the @RUN_INDEX@ placeholder"):
                    manage_restart.submit_job(slurm_file, experiment, 1)

            submit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
