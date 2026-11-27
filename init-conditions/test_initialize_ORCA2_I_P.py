import os
import io
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import initialize_ORCA2_I_P as initialize


class InitializeOrcaTests(unittest.TestCase):
    def _make_archive(self, destination, archive_name):
        with tarfile.open(destination, "w:gz") as archive:
            if archive_name == "ORCA2_ICE_v5.0.0":
                names = (
                    "forcing.dat",
                    "sali_ref_clim_monthly.nc",
                    "resto.nc",
                    "eddy_viscosity_3D.nc",
                    "eddy_viscosity_2D.nc",
                )
            else:
                names = ("data_DIC_nomask.nc", "weights_3D_r360x180_bilin.nc", "river.orca")
            for name in names:
                source = destination.parent / ("source_" + name)
                source.write_bytes(name.encode("ascii"))
                archive.add(source, arcname=name)
                source.unlink()

    def _make_experiment(self, root, configuration, expdirname="EXP00"):
        shared = root / "cfgs" / "SHARED"
        experiment = root / "cfgs" / configuration / expdirname
        shared.mkdir(parents=True)
        experiment.mkdir(parents=True)

        domain = "<domain>zoom_domain</domain>\n" * 128
        axis = "<axis>zoom_axis</axis>\n"
        cfg_lines = [
            "cn_domcfg = 'ORCA_R2_zps_domcfg' ! domain file\n",
        ]
        for marker in initialize.PHYSICAL_CN_DIR_COMMENTS:
            cfg_lines.append("cn_dir = './' ! {}\n".format(marker))
        ref_lines = [
            "cn_dir = './' ! root directory for the SST/SSS data location\n",
            "cn_sali = 'sali_ref_clim_monthly.nc' ! salinity climatology\n",
            "cn_resto = './resto.nc' ! restore data\n",
            "cn_visc3d = 'eddy_viscosity_3D.nc' ! viscosity\n",
            "cn_visc2d = 'eddy_viscosity_2D.nc' ! viscosity\n",
        ]
        pisces_lines = [
            "cn_dir = './' ! root directory for the location of the dynamical files\n"
            for _ in range(3)
        ]
        top_lines = []
        for base_name, (indices, path_indexes) in initialize.TRACER_ASSIGNMENTS.items():
            for index in indices:
                if base_name == "sn_trcdta":
                    top_lines.append(
                        "{}({}) = 'tracer_{}.nc', -1, 'tag', .true., .true., 'yearly', "
                        "'weights.nc', '', ''\n".format(base_name, index, index)
                    )
                else:
                    top_lines.append(
                        "{}({}) = 'forcing_{}.nc', -1, 'tag', .true., .true., 'yearly', '', '', ''\n".format(
                            base_name, index, index
                        )
                    )

        shared_files = {
            "domain_def_nemo.xml": domain,
            "axis_def_nemo.xml": axis,
            "namelist_cfg": "".join(cfg_lines),
            "namelist_ref": "".join(ref_lines),
            "namelist_pisces_ref": "".join(pisces_lines),
            "namelist_top_cfg": "".join(top_lines),
        }
        symlinks_supported = True
        for name, content in shared_files.items():
            source = shared / name
            source.write_text(content, encoding="utf-8", newline="")
            try:
                (experiment / name).symlink_to(source)
            except OSError:
                symlinks_supported = False
                (experiment / name).write_text(content, encoding="utf-8", newline="")
        return shared, experiment, shared_files, symlinks_supported

    @staticmethod
    def _portable_input_links(experiment, roots):
        created = 0
        for name, source_root in roots.items():
            destination_root = experiment / name
            destination_root.mkdir(parents=True, exist_ok=True)
            for source in source_root.rglob("*"):
                if not source.is_file():
                    continue
                destination = destination_root / source.relative_to(source_root)
                moved_destination = (
                    experiment / source.name
                    if name == "ORCA2_ICE_v5.0.0" and source.name in initialize.MOVED_PHYSICAL_FILES
                    else None
                )
                if moved_destination is not None and moved_destination.exists():
                    continue
                destination.parent.mkdir(parents=True, exist_ok=True)
                if destination.exists():
                    continue
                destination.write_bytes(source.read_bytes())
                if moved_destination is not None:
                    destination.replace(moved_destination)
                created += 1
        return created

    def _fake_download(self, calls):
        def download(url, destination):
            archive_name = destination.name[:-7]
            calls.append(destination.name)
            self._make_archive(destination, archive_name)

        return download

    def test_initializes_both_supported_configurations_and_is_idempotent(self):
        for configuration in sorted(initialize.SUPPORTED_CONFIGURATIONS):
            with self.subTest(configuration=configuration), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "nemo"
                root.mkdir()
                shared, experiment, shared_files, symlinks_supported = self._make_experiment(root, configuration)
                downloads = []

                if symlinks_supported:
                    result = initialize.prepare_initial_conditions(
                        configuration, root, downloader=self._fake_download(downloads)
                    )
                else:
                    with patch.object(
                        initialize, "_create_input_links", side_effect=self._portable_input_links
                    ):
                        result = initialize.prepare_initial_conditions(
                            configuration, root, downloader=self._fake_download(downloads)
                        )

                self.assertEqual(len(downloads), 2)
                self.assertEqual(result["domain_replacements"], 128)
                self.assertEqual(result["axis_replacements"], 1)
                physical_link = experiment / "ORCA2_ICE_v5.0.0" / "forcing.dat"
                pisces_link = experiment / "ORCA2_INPUTS_PISCES_v5.0.0" / "data_DIC_nomask.nc"
                if symlinks_supported:
                    self.assertTrue(physical_link.is_symlink())
                    self.assertTrue(pisces_link.is_symlink())
                else:
                    self.assertEqual(physical_link.read_text(encoding="ascii"), "forcing.dat")
                    self.assertEqual(pisces_link.read_text(encoding="ascii"), "data_DIC_nomask.nc")
                self.assertFalse((experiment / "namelist_cfg").is_symlink())
                self.assertIn("./ORCA2_ICE_v5.0.0/", (experiment / "namelist_cfg").read_text())
                self.assertIn(
                    "ORCA2_INPUTS_PISCES_v5.0.0/tracer_1.nc",
                    (experiment / "namelist_top_cfg").read_text(),
                )
                self.assertIn(
                    "ORCA2_INPUTS_PISCES_v5.0.0/weights.nc",
                    (experiment / "namelist_top_cfg").read_text(),
                )
                self.assertEqual((shared / "namelist_cfg").read_text(), shared_files["namelist_cfg"])
                for filename in initialize.MOVED_PHYSICAL_FILES:
                    moved_link = experiment / filename
                    self.assertTrue(moved_link.is_symlink() if symlinks_supported else moved_link.is_file())
                    self.assertFalse((experiment / "ORCA2_ICE_v5.0.0" / filename).exists())
                    self.assertIn(filename, (experiment / "namelist_ref").read_text(encoding="utf-8"))
                for filename in initialize.MOVED_PHYSICAL_FILES:
                    self.assertTrue(
                        (root / "shared_sette_inputs" / "ORCA2_ICE_v5.0.0" / filename).is_file()
                    )

                if symlinks_supported:
                    second = initialize.prepare_initial_conditions(
                        configuration,
                        root,
                        downloader=lambda url, destination: self.fail("Download duplicato"),
                    )
                else:
                    with patch.object(
                        initialize, "_create_input_links", side_effect=self._portable_input_links
                    ):
                        second = initialize.prepare_initial_conditions(
                            configuration,
                            root,
                            downloader=lambda url, destination: self.fail("Download duplicato"),
                        )
                self.assertEqual(second["downloaded"], [])
                self.assertEqual(second["extracted"], [])
                self.assertEqual(second["domain_replacements"], 0)
                self.assertEqual(second["axis_replacements"], 0)
                self.assertEqual(second["links_created"], 0)

    def test_custom_expdirname_is_used_for_initialization_and_run_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = base / "nemo"
            root.mkdir()
            _, experiment, _, _ = self._make_experiment(
                root, "ORCA2_ICE_PISCES", "EXP01"
            )
            result = initialize.prepare_initial_conditions(
                "ORCA2_ICE_PISCES",
                root,
                downloader=self._fake_download([]),
                expdirname="EXP01",
            )
            self.assertEqual(result["experiment"], experiment)

            executable = base / "xios_no_oasis" / "bin" / "xios_server.exe"
            executable.parent.mkdir(parents=True)
            executable.write_text("xios", encoding="ascii")
            with patch.object(
                initialize, "_update_iodef_filedef_oce_xml", return_value=({}, {})
            ):
                launcher_result = initialize.prepare_run_settings_launcher(
                    "ORCA2_ICE_PISCES", root, "leonardo", "EXP01"
                )

            self.assertEqual(launcher_result["experiment"], experiment)
            self.assertEqual(launcher_result["launcher"].parent, experiment)

    def test_expdirname_rejects_paths(self):
        for value in ("", ".", "..", "EXP/01", "EXP\\01"):
            with self.subTest(value=value), self.assertRaises(
                initialize.InitializationError
            ):
                initialize._validate_expdirname(value)

    def test_fortran_comment_parser_ignores_quoted_exclamation_marks(self):
        code, comment = initialize._split_fortran_comment(
            "cn_dir = 'folder!name' ! actual comment"
        )
        self.assertEqual(code, "cn_dir = 'folder!name' ")
        self.assertEqual(comment, "! actual comment")

    def test_parser_enumerates_repeated_assignments_by_comment(self):
        lines = [
            "cn_dir = './' ! root T-S data\n",
            "cn_dir = './' ! root bulk data\n",
        ]
        found = initialize._find_assignments(lines, Path("fixture"), "cn_dir")
        self.assertEqual(len(found), 2)
        self.assertEqual(found[1]["comment"], "! root bulk data")

    def test_input_link_creation_uses_relative_symbolic_link(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source_root = base / "source"
            source_root.mkdir()
            (source_root / "forcing.dat").write_text("forcing", encoding="utf-8")
            experiment = base / "cfgs" / "ORCA2_ICE_PISCES" / "EXP00"
            experiment.mkdir(parents=True)

            with patch.object(Path, "symlink_to") as create_symlink:
                count = initialize._create_input_links(
                    experiment, {"ORCA2_ICE_v5.0.0": source_root}
                )

            self.assertEqual(count, 1)
            self.assertEqual(
                create_symlink.call_args.args[0],
                os.path.relpath(
                    str(source_root / "forcing.dat"),
                    str(experiment / "ORCA2_ICE_v5.0.0"),
                ),
            )

    def test_input_link_creation_moves_existing_physical_symlink(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source_root = base / "source"
            source_root.mkdir()
            source = source_root / initialize.MOVED_PHYSICAL_FILES[0]
            source.write_text("physical input", encoding="ascii")
            experiment = base / "EXP00"
            destination_root = experiment / "ORCA2_ICE_v5.0.0"
            destination_root.mkdir(parents=True)
            nested_link = destination_root / source.name
            try:
                nested_link.symlink_to(os.path.relpath(str(source), str(destination_root)))
            except OSError:
                self.skipTest("Symbolic links are unavailable")

            count = initialize._create_input_links(
                experiment, {"ORCA2_ICE_v5.0.0": source_root}
            )

            moved_link = experiment / source.name
            self.assertEqual(count, 1)
            self.assertTrue(moved_link.is_symlink())
            self.assertEqual(moved_link.resolve(), source.resolve())
            self.assertFalse(nested_link.exists())

    def test_input_link_creation_preserves_conflicting_experiment_file(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source_root = base / "source"
            source_root.mkdir()
            filename = initialize.MOVED_PHYSICAL_FILES[0]
            (source_root / filename).write_text("archive input", encoding="ascii")
            experiment = base / "EXP00"
            experiment.mkdir()
            conflict = experiment / filename
            conflict.write_text("user data", encoding="ascii")

            with self.assertRaisesRegex(initialize.InitializationError, "non sovrascritto"):
                initialize._create_input_links(
                    experiment, {"ORCA2_ICE_v5.0.0": source_root}
                )

            self.assertEqual(conflict.read_text(encoding="ascii"), "user data")

    def test_archive_path_traversal_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            archive_path = base / "unsafe.tar.gz"
            outside = base / "outside.txt"
            source = base / "payload.txt"
            source.write_text("unsafe", encoding="utf-8")
            with tarfile.open(archive_path, "w:gz") as archive:
                archive.add(source, arcname="../outside.txt")
            destination = base / "unpacked"
            destination.mkdir()

            with self.assertRaises(initialize.InitializationError):
                initialize._extract_archive(archive_path, destination / "extract")
            self.assertFalse(outside.exists())

    def test_archive_symlink_to_internal_file_is_extracted_as_file(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            archive_path = base / "links.tar.gz"
            with tarfile.open(archive_path, "w:gz") as archive:
                data = b"dust data"
                target = tarfile.TarInfo("ORCA2_INPUTS_PISCES_v5.0.0/dust-data.nc")
                target.size = len(data)
                archive.addfile(target, io.BytesIO(data))
                link = tarfile.TarInfo("ORCA2_INPUTS_PISCES_v5.0.0/dust.orca.nc")
                link.type = tarfile.SYMTYPE
                link.linkname = "dust-data.nc"
                archive.addfile(link)

            destination = base / "unpacked" / "ORCA2_INPUTS_PISCES_v5.0.0"
            destination.parent.mkdir(parents=True)
            self.assertTrue(initialize._extract_archive(archive_path, destination))
            extracted_link = destination / "dust.orca.nc"
            self.assertTrue(extracted_link.is_file())
            self.assertFalse(extracted_link.is_symlink())
            self.assertEqual(extracted_link.read_bytes(), b"dust data")

    def test_archive_symlink_target_outside_archive_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            archive_path = base / "unsafe-link.tar.gz"
            with tarfile.open(archive_path, "w:gz") as archive:
                link = tarfile.TarInfo("ORCA2_INPUTS_PISCES_v5.0.0/dust.orca.nc")
                link.type = tarfile.SYMTYPE
                link.linkname = "../../outside.nc"
                archive.addfile(link)

            destination = base / "unpacked" / "ORCA2_INPUTS_PISCES_v5.0.0"
            destination.parent.mkdir(parents=True)
            with self.assertRaisesRegex(initialize.InitializationError, "fuori dall'archivio"):
                initialize._extract_archive(archive_path, destination)
            self.assertFalse(destination.exists())

    def test_conflicting_input_file_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            source_root = base / "source"
            source_root.mkdir()
            (source_root / "forcing.dat").write_text("archive", encoding="utf-8")
            experiment = base / "EXP00"
            experiment.mkdir()
            destination = experiment / "ORCA2_ICE_v5.0.0"
            destination.mkdir()
            conflict = destination / "forcing.dat"
            conflict.write_text("user data", encoding="utf-8")

            with self.assertRaisesRegex(initialize.InitializationError, "non sovrascritto"):
                initialize._create_input_links(experiment, {"ORCA2_ICE_v5.0.0": source_root})
            self.assertEqual(conflict.read_text(encoding="utf-8"), "user data")


if __name__ == "__main__":
    unittest.main()