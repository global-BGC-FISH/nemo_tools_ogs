#!/usr/bin/env python3
"""Rebuild classic NetCDF NEMO restart files and prepare continuation namelists.
Prepares the restart files for a given NEMO experiment if the configuration is supported.
SUPPORTED CONFIGURATIONS = {"ORCA2_ICE_PISCES", "X3_ORCA2_ICE_PISCES"}.
List of the operations of the prepare_restart() function:
0. Validate the input arguments and check for the existence of required files.
   FUNCTION: _resolve_experiment()
1. Read the experiment directory from the namelist_cfg file
   FUNCTION: _get_namelist_assignment() and _decode_namelist_string()
2. Read the final iteration number from the namelist_cfg file.
   FUNCTION: _read_integer_assignment()
3. Read the current iteration number and MPI process count from the ocean.output file.
   FUNCTION: _read_mpi_process_count()
4. Determine the increment for the next iteration.
    If the increment is not provided, namelist_ref must contain nn_it000 = 1
    and nn_itend = 5840; nn_itend is then used as the increment.
   FUNCTION: _get_step_increment()
5. Check for the existence of the required restart files for each MPI rank,
   check for the existence of the stitched output files, and report if they will be overwritten.
6. Check for the existence of the rebuild_nemo script and build it if necessary.
   FUNCTION: _ensure_rebuild_tools()
7. Run the rebuild_nemo script for each restart family to generate the stitched output files.
   FUNCTION: _run_command()
8. Update the namelist_ref, namelist_ice_ref, and namelist_top_ref files with the new iteration numbers and restart file names.
   FUNCTION: _commit_namelists() and _updated_namelist()

This script is intended to be run from the command line, but the main functionality is also available through the prepare_restart() function.
"""

import argparse
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


SUPPORTED_CONFIGURATIONS = {"ORCA2_ICE_PISCES", "X3_ORCA2_ICE_PISCES"}
RESTART_FAMILIES = ("_ice", "_icb", "_trc", "")
REBUILD_EXECUTABLES = (
    Path("tools/REBUILD_NEMO/BLD/bin/rebuild_nemo.exe"),
    Path("tools/REBUILD_NEMO/BLD/bin/mpp_rebuild_nemo.exe"),
)


class RestartError(Exception):
    """Raised when a restart cannot safely be prepared."""


def _read_text(path):
    with path.open("r", encoding="utf-8", newline="") as stream:
        return stream.read()


def _split_fortran_comment(line):
    quote = None
    index = 0
    while index < len(line):
        char = line[index]
        if quote:
            if char == quote:
                if index + 1 < len(line) and line[index + 1] == quote:
                    index += 2
                    continue
                quote = None
        elif char in ("'", '"'):
            quote = char
        elif char == "!":
            return line[:index], line[index:]
        index += 1
    return line, ""


def _value_bounds(value_text, path, key):
    leading = len(value_text) - len(value_text.lstrip())
    if leading == len(value_text):
        raise RestartError("Valore mancante per '{}' in {}".format(key, path))

    start = leading
    if value_text[start] in ("'", '"'):
        quote = value_text[start]
        index = start + 1
        while index < len(value_text):
            if value_text[index] == quote:
                if index + 1 < len(value_text) and value_text[index + 1] == quote:
                    index += 2
                    continue
                return leading, index + 1
            index += 1
        raise RestartError("Stringa non terminata per '{}' in {}".format(key, path))

    end = start
    while end < len(value_text) and not value_text[end].isspace() and value_text[end] not in ",/":
        end += 1
    if end == start:
        raise RestartError("Valore non valido per '{}' in {}".format(key, path))
    return leading, end


def _find_assignment(lines, path, key):
    """ Find the assignment of a key in a namelist file. 
    Returning the line number, prefix, value text, start and end indices of the value, the token, and any comment.
    If the key is not found or found multiple times, raise RestartError.
    """
    pattern = re.compile(r"^(\s*{}\s*=\s*)(.*)$".format(re.escape(key)), re.IGNORECASE)
    found = []
    for line_number, line in enumerate(lines):
        if line.endswith("\r\n"):
            line_content = line[:-2]
        elif line.endswith(("\n", "\r")):
            line_content = line[:-1]
        else:
            line_content = line
        code, comment = _split_fortran_comment(line_content)
        match = pattern.match(code)
        if not match:
            continue
        value_text = match.group(2)
        start, end = _value_bounds(value_text, path, key)
        token = value_text[start:end]
        found.append((line_number, match.group(1), value_text, start, end, token, comment))

    if len(found) != 1:
        raise RestartError(
            "Attesa una sola assegnazione per '{}' in {}; trovate {}".format(key, path, len(found))
        )
    return found[0]


def _get_namelist_assignment(path, key):
    lines = _read_text(path).splitlines(keepends=True)
    assignment = _find_assignment(lines, path, key)
    return assignment[5], assignment[6]


def _decode_namelist_string(value, path, key):
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        quote = value[0]
        return value[1:-1].replace(quote * 2, quote)
    raise RestartError("'{}' deve essere una stringa tra virgolette in {}".format(key, path))


def _updated_namelist(path, updates):
    lines = _read_text(path).splitlines(keepends=True)
    for key, replacement in updates.items():
        line_number, prefix, value_text, start, end, _, comment = _find_assignment(lines, path, key)
        original_line = lines[line_number]
        if original_line.endswith("\r\n"):
            newline = "\r\n"
        elif original_line.endswith(("\n", "\r")):
            newline = original_line[-1]
        else:
            newline = ""
        replacement_line = prefix + value_text[:start] + replacement + value_text[end:] + comment + newline
        lines[line_number] = replacement_line
    return "".join(lines)


def _resolve_experiment(repo, experiment_path):
    supplied = Path(experiment_path).expanduser()
    if supplied.is_absolute():
        experiment = supplied.resolve()
    else:
        if not supplied.parts or supplied.parts[0] != "cfgs":
            raise RestartError("Il path relativo dell'esperimento deve iniziare con 'cfgs/'")
        experiment = (repo / supplied).resolve()

    try:
        under_cfgs = experiment.relative_to(repo / "cfgs")
    except ValueError as error:
        raise RestartError("L'esperimento deve trovarsi sotto {}/cfgs".format(repo)) from error

    if len(under_cfgs.parts) < 2 or under_cfgs.parts[0] not in SUPPORTED_CONFIGURATIONS:
        raise RestartError(
            "Configurazione non supportata nel path: {}. Configurazioni valide: {}".format(
                experiment, ", ".join(sorted(SUPPORTED_CONFIGURATIONS))
            )
        )
    if not experiment.is_dir():
        raise RestartError("Directory esperimento non trovata: {}".format(experiment))
    return experiment


def _read_integer_assignment(path, key):
    value, _ = _get_namelist_assignment(path, key)
    try:
        number = int(value)
    except ValueError as error:
        raise RestartError("'{}' non è un intero valido in {}: {}".format(key, path, value)) from error
    if number < 0:
        raise RestartError("'{}' non può essere negativo in {}".format(key, path))
    return number


def _read_mpi_process_count(path):
    pattern = re.compile(r"Number of mpi processes:\s*(\d+)\b", re.IGNORECASE)
    counts = []
    for line in _read_text(path).splitlines():
        match = pattern.search(line)
        if match:
            counts.append(int(match.group(1)))
    if not counts or len(set(counts)) != 1 or counts[0] <= 0:
        raise RestartError("Numero di processi MPI mancante o non valido in {}".format(path))
    return counts[0]


def _get_step_increment(ntstep_to_add, namelist_ref):
    if ntstep_to_add is not None:
        if isinstance(ntstep_to_add, bool) or not isinstance(ntstep_to_add, (int, str)):
            raise RestartError("ntstep_to_add deve essere un intero positivo")
        if isinstance(ntstep_to_add, str) and not re.fullmatch(r"\+?\d+", ntstep_to_add.strip()):
            raise RestartError("ntstep_to_add deve essere un intero positivo")
        try:
            increment = int(ntstep_to_add)
        except (TypeError, ValueError) as error:
            raise RestartError("ntstep_to_add deve essere un intero positivo") from error
        if increment <= 0:
            raise RestartError("ntstep_to_add deve essere un intero positivo")
        return increment

    increment_ref = namelist_ref.parent / "tstep_increment_ref"
    if increment_ref.is_file():
        try:
            lines = increment_ref.read_text(encoding="utf-8").splitlines()
        except OSError as error:
            raise RestartError("Impossibile leggere {}: {}".format(increment_ref, error)) from error
        if len(lines) != 1 or not re.fullmatch(r"\d+", lines[0].strip()):
            raise RestartError(
                "{} deve contenere una sola riga con un numero intero".format(increment_ref)
            )
        nn_itend = int(lines[0].strip())
        if nn_itend != 5840:
            raise RestartError(
                "Valore non valido in {}: richiesto 5840, trovato {}".format(increment_ref, nn_itend)
            )
        return nn_itend

    nn_it000 = _read_integer_assignment(namelist_ref, "nn_it000")
    nn_itend = _read_integer_assignment(namelist_ref, "nn_itend")
    if nn_it000 != 1 or nn_itend != 5840:
        raise RestartError(
            "Impossibile ricavare ntstep_to_add da {}; richiesti nn_it000 = 1 e "
            "nn_itend = 5840; specificare --ntstep-to-add".format(namelist_ref)
        )
    try:
        increment_ref.write_text("{}\n".format(nn_itend), encoding="utf-8")
    except OSError as error:
        raise RestartError("Impossibile creare {}: {}".format(increment_ref, error)) from error
    return nn_itend


def _run_command(command, repo, runner, description):
    try:
        result = runner(command, cwd=str(repo), capture_output=True, text=True)
    except OSError as error:
        raise RestartError("Impossibile eseguire {}: {}".format(description, error)) from error
    if result.returncode != 0:
        details = (result.stderr or result.stdout or "nessun dettaglio").strip()
        raise RestartError(
            "{} fallito (codice {}): {}\n{}".format(description, result.returncode, " ".join(command), details)
        )


def _remove_path(path):
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.exists():
        shutil.rmtree(path)


def _ensure_rebuild_tools(repo, architecture, runner):
    executable_paths = [repo / relative for relative in REBUILD_EXECUTABLES]
    if all(path.is_file() for path in executable_paths):
        return False

    maketools = repo / "tools/maketools"
    if not maketools.is_file():
        raise RestartError("Script di build non trovato: {}".format(maketools))

    build_dir = repo / "tools/REBUILD_NEMO/BLD"
    _remove_path(build_dir)
    for path in executable_paths:
        _remove_path(path)

    _run_command(
        ["./tools/maketools", "-m", architecture, "-j4", "-n", "REBUILD_NEMO"],
        repo,
        runner,
        "Build di REBUILD_NEMO",
    )
    missing = [str(path) for path in executable_paths if not path.is_file()]
    if missing:
        raise RestartError("La build non ha generato entrambi gli eseguibili richiesti: {}".format(", ".join(missing)))
    return True


def _stage_file(path, content):
    descriptor, temporary_name = tempfile.mkstemp(prefix=".{}-".format(path.name), dir=str(path.parent))
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
            stream.write(content)
        os.chmod(temporary_name, stat.S_IMODE(path.stat().st_mode))
    except Exception:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise
    return Path(temporary_name)


def _commit_namelists(contents):
    originals = {path: _read_text(path) for path in contents}
    staged = {}
    replaced = []
    try:
        for path, content in contents.items():
            staged[path] = _stage_file(path, content)
        for path, temporary in staged.items():
            os.replace(str(temporary), str(path))
            replaced.append(path)
    except OSError as error:
        restore_errors = []
        for path in reversed(replaced):
            try:
                restore = _stage_file(path, originals[path])
                os.replace(str(restore), str(path))
            except OSError as restore_error:
                restore_errors.append("{}: {}".format(path, restore_error))
        detail = "; rollback incompleto: {}".format(", ".join(restore_errors)) if restore_errors else ""
        raise RestartError("Aggiornamento namelist fallito: {}{}".format(error, detail)) from error
    finally:
        for temporary in staged.values():
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass


def prepare_restart(architecture, nemo_repo, experiment_path, ntstep_to_add=None, runner=None):
    """Validate, rebuild, and update one NEMO experiment's restart configuration."""
    if architecture not in ("auto", "auto_no_oasis"):
        raise RestartError("Architettura non valida: scegliere 'auto' oppure 'auto_no_oasis'")

    repo = Path(nemo_repo).expanduser().resolve()
    if not repo.is_dir():
        raise RestartError("Repository NEMO non trovato: {}".format(repo))
    experiment = _resolve_experiment(repo, experiment_path)
    relative_experiment = experiment.relative_to(repo)

    paths = {
        "namelist_cfg": experiment / "namelist_cfg",
        "ocean.output": experiment / "ocean.output",
        "namelist_ref": experiment / "namelist_ref",
        "namelist_ice_ref": experiment / "namelist_ice_ref",
        "namelist_top_ref": experiment / "namelist_top_ref",
    }
    missing_inputs = [str(path) for path in paths.values() if not path.is_file()]
    if missing_inputs:
        raise RestartError("File richiesti mancanti: {}".format(", ".join(missing_inputs)))

    cn_exp_value, _ = _get_namelist_assignment(paths["namelist_cfg"], "cn_exp")
    cn_exp = _decode_namelist_string(cn_exp_value, paths["namelist_cfg"], "cn_exp")
    if not cn_exp or Path(cn_exp).name != cn_exp:
        raise RestartError("Valore cn_exp non valido in {}: {}".format(paths["namelist_cfg"], cn_exp))
    original_itend = _read_integer_assignment(paths["namelist_cfg"], "nn_itend")
    padded_itend = "{:08d}".format(original_itend)
    mpi_processes = _read_mpi_process_count(paths["ocean.output"])
    increment = _get_step_increment(ntstep_to_add, paths["namelist_ref"])

    stems = {suffix: "{}_{}_restart{}".format(cn_exp, padded_itend, suffix) for suffix in RESTART_FAMILIES}
    missing_rank_files = []
    for suffix in RESTART_FAMILIES:
        for rank in range(mpi_processes):
            label = "{:04d}".format(rank)
            file_path = experiment / "{}_{}.nc".format(stems[suffix], label)
            if not file_path.is_file():
                missing_rank_files.append(str(file_path))
    if missing_rank_files:
        raise RestartError("Restart MPI mancanti ({}):\n{}".format(
            len(missing_rank_files), "\n".join(missing_rank_files)
        ))

    output_paths = {suffix: experiment / (stems[suffix] + ".nc") for suffix in RESTART_FAMILIES}
    existing_outputs = [str(path) for path in output_paths.values() if path.exists()]
    if existing_outputs:
        print(
            "Output rebuild già esistente; i seguenti file saranno sovrascritti:\n{}".format(
                "\n".join(existing_outputs)
            )
        )

    if runner is None:
        runner = subprocess.run

    rebuild_script = repo / "tools/REBUILD_NEMO/rebuild_nemo"
    if not rebuild_script.is_file():
        print("Script rebuild_nemo non trovato: {}. Il tool verrà costruito se mancante.".format(rebuild_script))
    rebuilt_tools = _ensure_rebuild_tools(repo, architecture, runner)

    for suffix in RESTART_FAMILIES:
        relative_prefix = (relative_experiment / stems[suffix]).as_posix()
        command = [
            "bash",
            "-c",
            'source ./arch/arch-{}.env && exec "$@"'.format(architecture),
            "restart_nemo",
            "./tools/REBUILD_NEMO/rebuild_nemo",
            relative_prefix,
            str(mpi_processes),
        ]
        _run_command(command, repo, runner, "Rebuild {}".format(stems[suffix]))
        if not output_paths[suffix].is_file():
            raise RestartError("Il rebuild non ha generato il file atteso: {}".format(output_paths[suffix]))

    for suffix in RESTART_FAMILIES:
        for rank in range(mpi_processes):
            label = "{:04d}".format(rank)
            file_path = experiment / "{}_{}.nc".format(stems[suffix], label)
            if file_path.is_file():
                file_path.unlink()
    
    new_nn_it000 = original_itend + 1
    new_nn_itend = original_itend + increment
    cfg_updates = {
        "nn_it000": str(new_nn_it000),
        "nn_itend": str(new_nn_itend),
    }
    ref_updates = {
        "ln_rstart": ".true.",
        "nn_rstctl": "2",
        "cn_ocerst_in": '"{}"'.format(stems[""]),
        "cn_icbrst_in": '"{}"'.format(stems["_icb"]),
    }
    namelist_contents = {
        paths["namelist_cfg"]: _updated_namelist(paths["namelist_cfg"], cfg_updates),
        paths["namelist_ref"]: _updated_namelist(paths["namelist_ref"], ref_updates),
        paths["namelist_ice_ref"]: _updated_namelist(
            paths["namelist_ice_ref"], {"cn_icerst_in": '"{}"'.format(stems["_ice"])}
        ),
        paths["namelist_top_ref"]: _updated_namelist(
            paths["namelist_top_ref"],
            {"ln_rsttr": ".true.", "cn_trcrst_in": '"{}"'.format(stems["_trc"])},
        ),
    }

    _commit_namelists(namelist_contents)
    
    for rank in range(1, mpi_processes):
        label = "{:04d}".format(rank)
        for file_path in experiment.glob(
            "trajectory_icebergs_????????-????????_{}.nc".format(label)
        ):
            if re.fullmatch(r"trajectory_icebergs_\d{8}-\d{8}_\d{4}\.nc", file_path.name):
                if file_path.is_file():
                    file_path.unlink()

    return {
        "experiment": experiment,
        "cn_exp": cn_exp,
        "restart_iteration": padded_itend,
        "mpi_processes": mpi_processes,
        "ntstep_to_add": increment,
        "new_nn_it000": new_nn_it000,
        "new_nn_itend": new_nn_itend,
        "rebuilt_tools": rebuilt_tools,
        "outputs": list(output_paths.values()),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Ricostruisce i restart NetCDF classici di un esperimento NEMO e aggiorna i namelist."
    )
    parser.add_argument("--architecture", required=True, choices=("auto", "auto_no_oasis"))
    parser.add_argument("--nemo-repo", required=True, help="Path del repository NEMO")
    parser.add_argument(
        "--experiment",
        required=True,
        help="Path assoluto o relativo al repository, ad esempio cfgs/ORCA2_ICE_PISCES/EXP00",
    )
    parser.add_argument("--ntstep-to-add", type=int, help="Numero positivo di time step da aggiungere")
    args = parser.parse_args(argv)

    try:
        result = prepare_restart(
            args.architecture,
            args.nemo_repo,
            args.experiment,
            args.ntstep_to_add,
        )
    except RestartError as error:
        print("[ERRORE] {}".format(error), file=sys.stderr)
        return 1

    print("Restart preparato per {}".format(result["experiment"]))
    print("Esperimento: {} | iterazione restart: {} | processi MPI: {}".format(
        result["cn_exp"], result["restart_iteration"], result["mpi_processes"]
    ))
    print("Continuazione: nn_it000={} | nn_itend={} (incremento {})".format(
        result["new_nn_it000"], result["new_nn_itend"], result["ntstep_to_add"]
    ))
    if result["rebuilt_tools"]:
        print("REBUILD_NEMO ricompilato con l'architettura selezionata.")
    print("Output verificati:")
    for path in result["outputs"]:
        print("  {}".format(path))
    print("Namelist aggiornati; l'esperimento è pronto per essere rilanciato.")
    return 0


if __name__ == "__main__":
    sys.exit(main())