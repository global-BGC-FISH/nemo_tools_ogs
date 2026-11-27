#!/usr/bin/env python3
"""Prepare ORCA2 physical and PISCES initial-condition inputs for NEMO.
<NEMO_ROOT> directory must contain all the repositories
<NEMO_ROOT>/shared_sette_inputs is the directory of the shared input files
<NEMO_ROOT>/cfgs/<CONFIGURATION>/<EXPDIRNAME> is the experiment directory to be prepared
This script does the following steps:
1. Check that the experiment directory is valid and the SHARED directory contains the expected files
   (xml and namelist files of XIOS and NEMO input parameters).
   FUNCTION: _validate_experiment
2. Download and extract the ORCA2_ICE_v5.0.0 and ORCA2_INPUTS_PISCES_v5.0.0 archives 
   if they are not already present in the shared_sette_inputs directory.
   FUNCTION: _ensure_archives
3. Create symbolic links to the extracted files in the experiment directory, 
   in directories named ORCA2_ICE_v5.0.0 and ORCA2_INPUTS_PISCES_v5.0.0. 
   Four physical files (resto.nc, sali_ref_clim_monthly.nc, eddy_viscosity_3D.nc, eddy_viscosity_2D.nc) 
   need symbolic links in the experiment directory itself, not in the ORCA2_ICE_v5.0.0 subdirectory. 
   FUNCTION: _create_input_links
4. Replace symbolic links to shared xml and namelist files with actual copies of the files, for safety.
   FUNCTION: _replace_shared_symlinks
5. Update the domain_def_nemo.xml and axis_def_nemo.xml files to replace the XML tag names 
   zoom_domain and zoom_axis with the extract_domain and extract_axis, respectively
   (used in the last XIOS version).
   FUNCTION: _replace_xml_tokens
6. Write the NEMO input parameter files (namelist files) to set the cn_dir values to the correct directories,
   (modified files into the experiment directory): namelist_cfg, namelist_ref, namelist_pisces_ref, namelist_top_cfg
   FUNCTION: _build_namelist_updates, _commit_text_files
7. Check that the input configuration and cluster are supported by this script.
8. Create a link to xios_server.exe in the experiment directory, using the XIOS installation which is not compiled with OASIS support.
9. Create the content of the launcher script (file .slurm) depending on the configuration and cluster.
   FUNCTION: _launcher_content, _write_executable
10.Update the iodef.xml file to use the appropriate number of MPI processes for NEMO and XIOS, 
   to activate the second XIOS server and to deactivate the OASIS support.
   Update the file_def_nemo-oce.xml file to deactivate (disable) the diagnostic 2D and 3D maps 
   that use grid_ptr_T_2D, grid_ptr_T_3D, grid_ptr_W_3D
   (this avoids a known issue during XIOS initialization)
   FUNCTION: _update_iodef_filedef_oce_xml, _commit_text_files
FUNCTION prepare_initial_conditions - execute the points 1-6 in order and return a summary of the actions performed.
FUNCTION prepare_run_settings_launcher - execute the points 7-10 in order and return a summary of the actions performed.

   """

import argparse
import os
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path, PurePosixPath
from urllib.request import urlopen


SUPPORTED_CONFIGURATIONS = {"ORCA2_ICE_PISCES", "X3_ORCA2_ICE_PISCES"}
SUPPORTED_CLUSTERS = {"leonardo", "g100"}
ARCHIVES = {
    "ORCA2_ICE_v5.0.0": (
        "https://gws-access.jasmin.ac.uk/public/nemo/sette_inputs/"
        "r5.0.0/ORCA2_ICE_v5.0.0.tar.gz"
    ),
    "ORCA2_INPUTS_PISCES_v5.0.0": (
        "https://gws-access.jasmin.ac.uk/public/nemo/sette_inputs/extras/"
        "ORCA2_INPUTS_PISCES_v5.0.0.tar.gz"
    ),
}
PHYSICAL_CN_DIR_COMMENTS = (
    "root directory for the T-S data location",
    "root directory for the bulk data location",
    "root directory for the chlorophyl data location",
    "root directory for the location of the runoff files",
    "root directory for the waves data location",
    "root directory for the location of drag coefficient files",
    "root directory for the geothermal data location",
    "root directory for the iwm data location",
)
TRACER_ASSIGNMENTS = {
    "sn_trcdta": ((1, 2, 3, 5, 7, 10, 14, 23), (0, 3)),
    "sn_trcsbc": ((5, 7, 14, 23), (0,)),
    "sn_trccbc": ((1, 2, 5, 7, 10, 14, 23), (0,)),
}
MOVED_PHYSICAL_FILES = (
    "resto.nc",
    "sali_ref_clim_monthly.nc",
    "eddy_viscosity_3D.nc",
    "eddy_viscosity_2D.nc",
)


class InitializationError(Exception):
    """Raised when the initial-condition setup cannot be completed safely."""


def _validate_expdirname(expdirname):
    if (
        not isinstance(expdirname, str)
        or not expdirname
        or expdirname in {".", ".."}
        or "/" in expdirname
        or "\\" in expdirname
    ):
        raise InitializationError(
            "Il nome della directory esperimento deve essere un singolo nome senza separatori."
        )
    return expdirname


def _parse_expdirname(value):
    try:
        return _validate_expdirname(value)
    except InitializationError as error:
        raise argparse.ArgumentTypeError(str(error)) from error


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
        raise InitializationError("Valore mancante per '{}' in {}".format(key, path))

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
        raise InitializationError("Stringa non terminata per '{}' in {}".format(key, path))

    end = start
    while end < len(value_text) and not value_text[end].isspace() and value_text[end] not in ",/":
        end += 1
    if end == start:
        raise InitializationError("Valore non valido per '{}' in {}".format(key, path))
    return leading, end


def _line_parts(line):
    if line.endswith("\r\n"):
        return line[:-2], "\r\n"
    if line.endswith(("\n", "\r")):
        return line[:-1], line[-1]
    return line, ""


def _find_assignments(lines, path, key):
    """Find all assignments of a given key in a namelist file.
    Create a regex pattern that matches the key followed by an equals sign and a value 
    (see the two pairs of parentheses in the pattern).
    For each line of the file, 
    remove any trailing newline characters - function _line_parts,
    split the line into code and comment - function _split_fortran_comment, 
    check if the code matches the pattern - function re.match.
    If a match is found, 
    extract the value text and 
    extract the start and end positions - function _value_bounds.
    Return a list of dictionaries containing:
      line number,
      prefix,
      value text,
      start position,
      end position,
      token,
      comment,
      newline 
    for each assignment found."""
    pattern = re.compile(r"^(\s*{}\s*=\s*)(.*)$".format(re.escape(key)), re.IGNORECASE)
    found = []
    for line_number, line in enumerate(lines):
        line_content, newline = _line_parts(line)
        code, comment = _split_fortran_comment(line_content)
        match = pattern.match(code)
        if not match:
            continue
        value_text = match.group(2)
        start, end = _value_bounds(value_text, path, key)
        found.append(
            {
                "line_number": line_number,
                "prefix": match.group(1),
                "value_text": value_text,
                "start": start,
                "end": end,
                "token": value_text[start:end],
                "comment": comment,
                "newline": newline,
            }
        )
    return found


def _find_assignment(lines, path, key):
    """Find a single assignment of a given key in a namelist file.
    Call _find_assignments to get a list of all assignments of the key.
    If the list does not contain exactly one assignment, raise an InitializationError.
    Return the single assignment found (dictionary)."""
    found = _find_assignments(lines, path, key)
    if len(found) != 1:
        raise InitializationError(
            "Attesa una sola assegnazione per '{}' in {}; trovate {}".format(key, path, len(found))
        )
    return found[0]


def _decode_quoted(value, path, key):
    """Check that a value is a string with more than two characters,
    that the first and last characters are the same quote character,
    and that the quote character is either a single or double quote.
    If any of these conditions are not met, raise an InitializationError.
    Return the value with the first and last characters removed, 
    and any doubled quote characters replaced with a single quote character."""
    if len(value) < 2 or value[0] != value[-1] or value[0] not in ("'", '"'):
        raise InitializationError("'{}' deve essere una stringa tra virgolette in {}".format(key, path))
    quote = value[0]
    return value[1:-1].replace(quote * 2, quote)


def _quote_string(value, quote):
    """Return a string surrounded by quote characters,
    with any existing quote characters doubled."""
    return quote + value.replace(quote, quote * 2) + quote


def _assignment_line(assignment, value_text):
    """Assemble a line of a namelist file 
    from an assignment dictionary and a new value text.
    It uses the prefix (that includes the = sign and any whitespace),
    the new value text, the comment (if any), and the newline character(s) (if any)."""
    return (
        assignment["prefix"]
        + value_text
        + assignment["comment"]
        + assignment["newline"]
    )


def _replace_assignment_token(lines, assignment, replacement):
    """Use the replacement string to replace the token in the
    value_text of an assignment dictionary, 
    and update the corresponding line in the lines list.
    It uses the start and end position to replace the token in the value_text,
    the line_number to find the correct line of the list,
    and the _assignment_line function to assemble the new line."""
    value_text = assignment["value_text"]
    value_text = (
        value_text[: assignment["start"]]
        + replacement
        + value_text[assignment["end"] :]
    )
    lines[assignment["line_number"]] = _assignment_line(assignment, value_text)


def _comment_assignments(lines, path, key, marker, expected_count):
    matches = [
        assignment
        for assignment in _find_assignments(lines, path, key)
        if marker.casefold() in assignment["comment"].casefold()
    ]
    if len(matches) != expected_count:
        raise InitializationError(
            "Attese {} assegnazioni '{}' con commento '{}' in {}; trovate {}".format(
                expected_count, key, marker, path, len(matches)
            )
        )
    return matches


def _set_directory_value(lines, path, assignment, expected_directory):
    """Removes quotes from the token of an assignment dictionary,
    checks that the current value is either the expected directory or the experiment directory with or without a leading './',
    and replaces the token with the expected directory surrounded by the original quote character."""
    current = _decode_quoted(assignment["token"], path, "cn_dir")
    expected_without_dot = expected_directory[2:] if expected_directory.startswith("./") else expected_directory
    if current not in ("./", ".", expected_directory, expected_without_dot):
        raise InitializationError(
            "Percorso inatteso per '{}' in {}: {}".format("cn_dir", path, current)
        )
    quote = assignment["token"][0]
    _replace_assignment_token(lines, assignment, _quote_string(expected_directory, quote))


def _set_named_string(lines, path, key, expected_value):
    """Finds a single assignment of a given key in a namelist file,
    removes quotes from the token of the assignment,
    checks that the current value is either the expected value or the expected value without a leading './',
    and replaces the token with the expected value surrounded by the original quote character."""
    assignment = _find_assignment(lines, path, key)
    current = _decode_quoted(assignment["token"], path, key)
    expected_without_dot = expected_value[2:] if expected_value.startswith("./") else expected_value
    if current not in (expected_value, expected_without_dot, "ORCA_R2_zps_domcfg"):
        raise InitializationError("Valore inatteso per '{}' in {}: {}".format(key, path, current))
    _replace_assignment_token(
        lines,
        assignment,
        _quote_string(expected_value, assignment["token"][0]),
    )


def _string_literals(value_text, path, key):
    literals = []
    index = 0
    while index < len(value_text):
        if value_text[index] not in ("'", '"'):
            index += 1
            continue
        quote = value_text[index]
        start = index
        index += 1
        while index < len(value_text):
            if value_text[index] == quote:
                if index + 1 < len(value_text) and value_text[index + 1] == quote:
                    index += 2
                    continue
                index += 1
                raw = value_text[start:index]
                literals.append((start, index, _decode_quoted(raw, path, key), quote))
                break
            index += 1
        else:
            raise InitializationError("Stringa non terminata per '{}' in {}".format(key, path))
    return literals


def _prefix_path(value, directory):
    prefix = directory + "/"
    normalized = value[2:] if value.startswith("./") else value
    if normalized.startswith(prefix):
        return normalized
    return prefix + normalized


def _update_tracer_assignment(lines, path, key, path_indexes, directory):
    assignments = _find_assignments(lines, path, key)
    if len(assignments) != 1:
        raise InitializationError(
            "Attesa una sola assegnazione per '{}' in {}; trovate {}".format(
                key, path, len(assignments)
            )
        )
    assignment = assignments[0]
    literals = _string_literals(assignment["value_text"], path, key)
    if max(path_indexes) >= len(literals):
        raise InitializationError("Campi percorso mancanti per '{}' in {}".format(key, path))
    replacements = []
    for literal_index in path_indexes:
        start, end, current, quote = literals[literal_index]
        if current:
            replacements.append((start, end, _quote_string(_prefix_path(current, directory), quote)))
    value_text = assignment["value_text"]
    for start, end, replacement in reversed(replacements):
        value_text = value_text[:start] + replacement + value_text[end:]
    lines[assignment["line_number"]] = _assignment_line(assignment, value_text)


def _download_archive(url, destination):
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=".{}-".format(destination.name), dir=str(destination.parent)
    )
    try:
        with os.fdopen(descriptor, "wb") as output, urlopen(url, timeout=60) as response:
            shutil.copyfileobj(response, output)
        if os.path.getsize(temporary_name) == 0:
            raise InitializationError("Download vuoto da {}".format(url))
        os.replace(temporary_name, destination)
    except Exception:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise


def _safe_archive_members(archive, source):
    members = archive.getmembers()
    seen = set()
    for member in members:
        name = member.name
        if "\\" in name:
            raise InitializationError("Percorso non valido nell'archivio {}: {}".format(source, name))
        relative = PurePosixPath(name)
        if (
            relative.is_absolute()
            or any(part in ("..", "") for part in relative.parts)
            or re.match(r"^[A-Za-z]:", name)
        ):
            raise InitializationError("Percorso non sicuro nell'archivio {}: {}".format(source, name))
        normalized = relative.as_posix()
        if normalized in seen:
            raise InitializationError("Elemento duplicato nell'archivio {}: {}".format(source, name))
        seen.add(normalized)
        if not (member.isdir() or member.isfile() or member.issym() or member.islnk()):
            raise InitializationError(
                "Tipo di elemento non supportato nell'archivio {}: {}".format(source, name)
            )
    for member in members:
        if not (member.issym() or member.islnk()):
            continue
        linkname = member.linkname
        link_path = PurePosixPath(linkname)
        if (
            not linkname
            or "\\" in linkname
            or link_path.is_absolute()
            or re.match(r"^[A-Za-z]:", linkname)
        ):
            raise InitializationError(
                "Destinazione link non sicura nell'archivio {}: {} -> {}".format(
                    source, member.name, linkname
                )
            )
        target_parts = list(PurePosixPath(member.name).parent.parts) if member.issym() else []
        target_parts.extend(link_path.parts)
        normalized_parts = []
        for part in target_parts:
            if part in ("", "."):
                continue
            if part == "..":
                if not normalized_parts:
                    raise InitializationError(
                        "Destinazione link fuori dall'archivio {}: {} -> {}".format(
                            source, member.name, linkname
                        )
                    )
                normalized_parts.pop()
            else:
                normalized_parts.append(part)
        target_name = "/".join(normalized_parts)
        if target_name not in seen:
            raise InitializationError(
                "Destinazione link non presente nell'archivio {}: {} -> {}".format(
                    source, member.name, linkname
                )
            )
    return members


def _extract_archive(source, destination):
    if destination.exists():
        if destination.is_symlink():
            print("[INFO] La destinazione di estrazione è un link simbolico: {}".format(destination))
            destination.unlink()
        elif not destination.is_dir():
            print("[INFO] La destinazione esiste ma non è una directory: {}".format(destination))
            destination.unlink()
        elif ((destination / destination.name).is_dir() or (destination / destination.name).is_symlink()):
            print("[INFO] Rilevate due directory annidate con nome '{}': {}".format(
                destination.name, destination.resolve()
            ))
            shutil.rmtree(destination)
        else:
            return False

    staging = Path(tempfile.mkdtemp(prefix=".{}-".format(destination.name), dir=str(destination.parent)))
    try:
        with tarfile.open(source, "r:gz") as archive:
            members = _safe_archive_members(archive, source)
            for member in members:
                relative_parts = PurePosixPath(member.name).parts
                if relative_parts and relative_parts[0] == destination.name:
                    relative_parts = relative_parts[1:]
                if not relative_parts:
                    continue
                target = staging.joinpath(*relative_parts)
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                extracted = archive.extractfile(member)
                if extracted is None:
                    raise InitializationError("Impossibile leggere {} da {}".format(member.name, source))
                with extracted, target.open("wb") as output:
                    shutil.copyfileobj(extracted, output)
                os.chmod(target, stat.S_IMODE(member.mode))
        os.replace(staging, destination)
    except (OSError, tarfile.TarError) as error:
        shutil.rmtree(staging, ignore_errors=True)
        raise InitializationError("Estrazione fallita per {}: {}".format(source, error)) from error
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return True


def _ensure_archives(repo, downloader=None):
    shared_inputs = repo / "shared_sette_inputs"
    if shared_inputs.is_symlink():
        raise InitializationError("La cache degli input non può essere un link: {}".format(shared_inputs))
    shared_inputs.mkdir(parents=True, exist_ok=True)
    download = downloader or _download_archive
    downloaded = []
    extracted = []
    roots = {}
    for name, url in ARCHIVES.items():
        archive_path = shared_inputs / (name + ".tar.gz")
        if not archive_path.is_file():
            try:
                download(url, archive_path)
            except Exception as error:
                raise InitializationError("Download di {} fallito: {}".format(archive_path.name, error)) from error
            if not archive_path.is_file() or archive_path.stat().st_size == 0:
                raise InitializationError("Download non valido: {}".format(archive_path))
            downloaded.append(archive_path.name)
        destination = shared_inputs / name
        if _extract_archive(archive_path, destination):
            extracted.append(name)
        roots[name] = destination
    return shared_inputs, roots, downloaded, extracted


def _create_input_links(experiment, roots):
    created = 0
    for name, source_root in roots.items():
        destination_root = experiment / name
        if destination_root.is_symlink():
            raise InitializationError("Directory input non può essere un link: {}".format(destination_root))
        destination_root.mkdir(parents=True, exist_ok=True)
        for source in sorted(source_root.rglob("*")):
            if source.is_dir():
                continue
            if not source.is_file():
                raise InitializationError("Elemento input non regolare: {}".format(source))
            relative = source.relative_to(source_root)
            destination = destination_root / relative
            move_to_experiment = name == "ORCA2_ICE_v5.0.0" and source.name in MOVED_PHYSICAL_FILES
            moved_destination = experiment / source.name if move_to_experiment else None
            if move_to_experiment:
                if moved_destination.is_symlink():
                    if moved_destination.resolve() != source.resolve():
                        raise InitializationError(
                            "Link esistente con destinazione diversa: {}".format(moved_destination)
                        )
                    if destination.is_symlink():
                        if destination.resolve() != source.resolve():
                            raise InitializationError(
                                "Link esistente con destinazione diversa: {}".format(destination)
                            )
                        destination.unlink()
                    elif destination.exists():
                        raise InitializationError(
                            "File esistente, non sovrascritto: {}".format(destination)
                        )
                    continue
                if moved_destination.exists():
                    raise InitializationError(
                        "File esistente, non sovrascritto: {}".format(moved_destination)
                    )
            current = destination_root
            for part in relative.parts[:-1]:
                current = current / part
                if current.is_symlink():
                    raise InitializationError("Directory input non può essere un link: {}".format(current))
                current.mkdir(exist_ok=True)
            if destination.is_symlink():
                if destination.resolve() == source.resolve():
                    if move_to_experiment:
                        moved_target = os.path.relpath(str(source), str(experiment))
                        try:
                            moved_destination.symlink_to(moved_target)
                            destination.unlink()
                        except OSError as error:
                            raise InitializationError(
                                "Impossibile spostare il link simbolico {} in {}: {}".format(
                                    destination, moved_destination, error
                                )
                            ) from error
                        created += 1
                    continue
                raise InitializationError("Link esistente con destinazione diversa: {}".format(destination))
            if destination.exists():
                raise InitializationError("File esistente, non sovrascritto: {}".format(destination))
            target = os.path.relpath(str(source), str(destination.parent))
            try:
                destination.symlink_to(target)
            except OSError as error:
                raise InitializationError("Impossibile creare il link simbolico {}: {}".format(destination, error)) from error
            created += 1
            if move_to_experiment:
                moved_target = os.path.relpath(str(source), str(experiment))
                try:
                    moved_destination.symlink_to(moved_target)
                    destination.unlink()
                except OSError as error:
                    raise InitializationError(
                        "Impossibile spostare il link simbolico {} in {}: {}".format(
                            destination, moved_destination, error
                        )
                    ) from error
    return created


def _replace_shared_symlinks(experiment, shared):
    replaced = []
    candidates = list(experiment.glob("*.xml")) + list(experiment.glob("namelist_*ref"))
    for path in sorted(set(candidates)):
        if not path.is_symlink():
            continue
        source = shared / path.name
        if not source.is_file():
            raise InitializationError("File condiviso richiesto non trovato: {}".format(source))
        descriptor, temporary_name = tempfile.mkstemp(prefix=".{}-".format(path.name), dir=str(path.parent))
        os.close(descriptor)
        try:
            shutil.copy2(source, temporary_name)
            os.replace(temporary_name, path)
        except OSError as error:
            try:
                os.unlink(temporary_name)
            except OSError:
                pass
            raise InitializationError("Sostituzione del link {} fallita: {}".format(path, error)) from error
        replaced.append(path.name)
    return replaced


def _replace_xml_tokens(path, old, new, expected_count):
    content = _read_text(path)
    count = content.count(old)
    if count:
        if count != expected_count:
            raise InitializationError(
                "Attese {} occorrenze di '{}' in {}; trovate {}".format(expected_count, old, path, count)
            )
        return content.replace(old, new), count
    if content.count(new) == expected_count:
        return content, 0
    raise InitializationError(
        "Né il conteggio atteso di '{}' né quello di '{}' è presente in {}".format(old, new, path)
    )


def _stage_text(path, content):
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


def _commit_text_files(contents):
    originals = {path: _read_text(path) for path in contents}
    staged = {}
    replaced = []
    try:
        for path, content in contents.items():
            staged[path] = _stage_text(path, content)
        for path, temporary in staged.items():
            os.replace(temporary, path)
            replaced.append(path)
    except OSError as error:
        rollback_errors = []
        for path in reversed(replaced):
            try:
                restore = _stage_text(path, originals[path])
                os.replace(restore, path)
            except OSError as restore_error:
                rollback_errors.append("{}: {}".format(path, restore_error))
        detail = "; rollback incompleto: {}".format(", ".join(rollback_errors)) if rollback_errors else ""
        raise InitializationError("Aggiornamento file fallito: {}{}".format(error, detail)) from error
    finally:
        for temporary in staged.values():
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass


def _xml_context(root, context_id, path):
    contexts = [node for node in root.findall("context") if node.get("id") == context_id]
    if len(contexts) != 1:
        raise InitializationError(
            "Atteso un solo context id='{}' in {}; trovati {}".format(
                context_id, path, len(contexts)
            )
        )
    return contexts[0]


def _xml_child(parent, tag, attribute, value, path):
    matches = [node for node in parent.findall(tag) if node.get(attribute) == value]
    if len(matches) != 1:
        raise InitializationError(
            "Atteso un solo elemento <{} {}='{}'> in {}; trovati {}".format(
                tag, attribute, value, path, len(matches)
            )
        )
    return matches[0]


def _load_xml(path):
    try:
        content = _read_text(path)
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
        root = ET.fromstring(content, parser=parser)
    except (OSError, ET.ParseError) as error:
        raise InitializationError("XML non leggibile o non valido in {}: {}".format(path, error)) from error
    return content, root


def _serialize_xml(content, root):
    serialized = ET.tostring(root, encoding="unicode")
    prefix = re.match(
        r"\A\s*(?:<\?xml[^?]*\?>\s*)?(?:<!--.*?-->\s*)*",
        content,
        flags=re.DOTALL,
    )
    return (prefix.group(0) if prefix else "") + serialized


def _set_xml_text(element, value):
    if (element.text or "").strip() == value:
        return False
    element.text = value
    return True


def _ensure_xml_variable(variable_definition, variable_id, variable_type, value, path):
    matches = [
        node for node in variable_definition.findall("variable")
        if node.get("id") == variable_id
    ]
    if len(matches) > 1:
        raise InitializationError(
            "Variabile '{}' duplicata in {}".format(variable_id, path)
        )
    if matches:
        variable = matches[0]
        if variable.get("type") != variable_type:
            raise InitializationError(
                "Tipo inatteso per la variabile '{}' in {}".format(variable_id, path)
            )
        return int(_set_xml_text(variable, value))

    variable = ET.Element("variable", {"id": variable_id, "type": variable_type})
    variable.text = value
    children = list(variable_definition)
    if children:
        variable.tail = children[-1].tail or "\n      "
    else:
        variable_definition.text = (variable_definition.text or "") + "\n      "
        variable.tail = "\n      "
    variable_definition.append(variable)
    return 1


def _update_iodef_filedef_oce_xml(configuration, experiment):
    iodef_path = experiment / "iodef.xml"
    file_def_path = experiment / "file_def_nemo-oce.xml"
    for path in (iodef_path, file_def_path):
        if path.is_symlink() or not path.is_file():
            raise InitializationError(
                "File XML mancante o link non sicuro in EXP00: {}".format(path)
            )

    iodef_content, iodef_root = _load_xml(iodef_path)
    xios_context = _xml_context(iodef_root, "xios", iodef_path)
    variable_definitions = xios_context.findall("variable_definition")
    if len(variable_definitions) != 1:
        raise InitializationError(
            "Atteso un solo <variable_definition> nel context xios in {}; trovati {}".format(
                iodef_path, len(variable_definitions)
            )
        )
    variable_definition = variable_definitions[0]
    xml_changes = {}

    if configuration == "ORCA2_ICE_PISCES":
        oasis_variables = [
            node for node in variable_definition.findall("variable")
            if node.get("id") == "oasis_codes_id"
        ]
        if len(oasis_variables) > 1:
            raise InitializationError("Variabile 'oasis_codes_id' duplicata in {}".format(iodef_path))
        if oasis_variables:
            oasis_variable = oasis_variables[0]
            children = list(variable_definition)
            index = children.index(oasis_variable)
            if index:
                previous = children[index - 1]
                previous.tail = (previous.tail or "") + (oasis_variable.tail or "")
            else:
                variable_definition.text = (variable_definition.text or "") + (oasis_variable.tail or "")
            variable_definition.remove(oasis_variable)
            xml_changes["oasis_codes_id_removed"] = 1
        else:
            xml_changes["oasis_codes_id_removed"] = 0

        xml_changes["variables_updated"] = sum(
            (
                _ensure_xml_variable(variable_definition, "print_file", "bool", "true", iodef_path),
                _ensure_xml_variable(variable_definition, "log_memory", "bool", "true", iodef_path),
            )
        )
    else:
        parameter_groups = [
            node for node in variable_definition.findall("variable_group")
            if node.get("id") == "parameters"
        ]
        if len(parameter_groups) != 1:
            raise InitializationError(
                "Atteso un solo variable_group id='parameters' in {}; trovati {}".format(
                    iodef_path, len(parameter_groups)
                )
            )
        server_variable = _xml_child(
            parameter_groups[0], "variable", "id", "using_server2", iodef_path
        )
        if server_variable.get("type") != "bool":
            raise InitializationError("using_server2 deve essere di tipo bool in {}".format(iodef_path))
        xml_changes["using_server2"] = int(_set_xml_text(server_variable, "true"))

        pool_definitions = xios_context.findall("pool_definition")
        if len(pool_definitions) != 1:
            raise InitializationError(
                "Atteso un solo <pool_definition> nel context xios in {}; trovati {}".format(
                    iodef_path, len(pool_definitions)
                )
            )
        pool = _xml_child(pool_definitions[0], "pool", "name", "Opool", iodef_path)
        xml_changes["nprocs"] = int(pool.get("nprocs") != "8")
        pool.set("nprocs", "8")
        gatherer_changes = 0
        for service_name in ("tgatherer", "igatherer", "ugatherer", "pgatherer"):
            service = _xml_child(pool, "service", "name", service_name, iodef_path)
            gatherer_changes += int(service.get("nprocs") != "1")
            service.set("nprocs", "1")
        xml_changes["gatherer_nprocs"] = gatherer_changes

    file_def_content, file_def_root = _load_xml(file_def_path)
    monthly_group = _xml_child(file_def_root, "file_group", "id", "oce_1m", file_def_path)
    enablement_changes = 0
    for tag, element_id in (("file_group", "oce_1m"), ("file", "file11"), ("file", "file12")):
        if tag == "file_group":
            element = monthly_group
        else:
            element = _xml_child(monthly_group, tag, "id", element_id, file_def_path)
        enablement_changes += int(element.get("enabled") != ".FALSE.")
        element.set("enabled", ".FALSE.")
    xml_changes["file_enablement"] = enablement_changes

    contents = {}
    updated_iodef = _serialize_xml(iodef_content, iodef_root)
    updated_file_def = _serialize_xml(file_def_content, file_def_root)
    if updated_iodef != iodef_content:
        contents[iodef_path] = updated_iodef
    if updated_file_def != file_def_content:
        contents[file_def_path] = updated_file_def
    return contents, xml_changes


def _launcher_content(configuration, cluster):
    account, partition = {
        "leonardo": ("OGS23_PRACE_IT_1", "dcgp_usr_prod"),
        "g100": ("OGS23_PRACE_IT", "g100_usr_prod"),
    }[cluster]
    if configuration == "ORCA2_ICE_PISCES":
        return """#!/bin/bash
#SBATCH --job-name=nemo_4cpu
#SBATCH --nodes=1
#SBATCH --ntasks=4
#SBATCH --cpus-per-task=1
#SBATCH --threads-per-core=1
#SBATCH --mem=100GB
#SBATCH -t 03:00:00
#SBATCH --account={account}
#SBATCH --partition={partition}
#SBATCH --qos=normal
#SBATCH --out=nemo_4cpu.out
#SBATCH --err=nemo_4cpu.err

ROOTDIR="$(dirname "$(dirname "$(dirname "$(dirname "$(pwd -P)")")")")"
ulimit -s "unlimited"
echo "$SLURM_CPUS_PER_TASK"
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
export OMP_PROC_BIND=true

module purge
source "$ROOTDIR/nemo_env_no_oasis.sh"
mpirun -n 4 ./nemo
""".format(account=account, partition=partition)
    return """#!/bin/bash
#SBATCH --job-name=nemo_32cpu_dtc
#SBATCH --nodes=1
#SBATCH --ntasks=32
#SBATCH --cpus-per-task=1
#SBATCH --threads-per-core=1
#SBATCH --mem=100GB
#SBATCH -t 01:00:00
#SBATCH --account={account}
#SBATCH --partition={partition}
#SBATCH --qos=normal
#SBATCH --out=nemo_32cpu_dtc.out
#SBATCH --err=nemo_32cpu_dtc.err

ROOTDIR="$(dirname "$(dirname "$(dirname "$(dirname "$(pwd -P)")")")")"
ulimit -s "unlimited"
echo "$SLURM_CPUS_PER_TASK"
export OMP_NUM_THREADS=$SLURM_CPUS_PER_TASK
export OMP_PROC_BIND=true

module purge
source "$ROOTDIR/nemo_env_no_oasis.sh"
mpirun -np 24 ./nemo : -np 8 ./xios_server.exe
""".format(account=account, partition=partition)


def _write_executable(path, content):
    if path.is_file() and _read_text(path) == content:
        if os.access(str(path), os.X_OK):
            return False
        os.chmod(path, 0o755)
        return True

    descriptor, temporary_name = tempfile.mkstemp(prefix=".{}-".format(path.name), dir=str(path.parent))
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="") as stream:
            stream.write(content)
        os.chmod(temporary_name, 0o755)
        os.replace(temporary_name, path)
    except OSError as error:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise InitializationError("Impossibile creare launcher {}: {}".format(path, error)) from error
    return True


def prepare_run_settings_launcher(configuration, nemo_repo, cluster, expdirname="EXP00"):
    """Prepare XIOS XML settings, the server link, and a cluster launcher."""
    if configuration not in SUPPORTED_CONFIGURATIONS:
        raise InitializationError("Configurazione non supportata: {}".format(configuration))
    if cluster not in SUPPORTED_CLUSTERS:
        raise InitializationError(
            "Cluster non supportato: {}. Scegliere {}".format(
                cluster, ", ".join(sorted(SUPPORTED_CLUSTERS))
            )
        )
    expdirname = _validate_expdirname(expdirname)
    repo = Path(nemo_repo).expanduser().resolve()
    if not repo.is_dir():
        raise InitializationError("Repository NEMO non trovato: {}".format(repo))
    experiment = repo / "cfgs" / configuration / expdirname
    if not experiment.is_dir() or experiment.is_symlink():
        raise InitializationError("Directory esperimento non trovata o non sicura: {}".format(experiment))

    executable = repo.parent / "xios_no_oasis" / "bin" / "xios_server.exe"
    if not executable.is_file():
        raise InitializationError("Eseguibile XIOS senza OASIS non trovato: {}".format(executable))
    executable_link = experiment / "xios_server.exe"
    link_target = "../../../../xios_no_oasis/bin/xios_server.exe"
    if executable_link.is_symlink():
        current_target = (experiment / os.readlink(executable_link)).resolve()
        if current_target != executable.resolve():
            print("Link esistente punta a un eseguibile diverso: {}".format(executable_link))
        print("Il link esistente verrà sovrascritto: {}".format(executable_link))
        executable_link.unlink()
    if executable_link.is_file():
        print("Il file esistente verrà sovrascritto: {}".format(executable_link))
        executable_link.unlink()

    launcher_name = (
        "submit_nemo.slurm" if configuration == "ORCA2_ICE_PISCES" else "submit_nemo_dtc.slurm"
    )
    launcher_path = experiment / launcher_name
    if launcher_path.is_symlink() or (launcher_path.exists() and not launcher_path.is_file()):
        print("Percorso launcher esistente non sicuro: {}".format(launcher_path))
        launcher_path.unlink()
    launcher_text = _launcher_content(configuration, cluster)
    
    xml_contents, xml_changes = _update_iodef_filedef_oce_xml(configuration, experiment)

    try:
        executable_link.symlink_to(link_target)
        launcher_updated = _write_executable(launcher_path, launcher_text)
        link_created = executable_link.is_symlink()
        if xml_contents:
            _commit_text_files(xml_contents)
    except OSError as error:
        raise InitializationError("Impossibile preparare i file di esecuzione: {}".format(error)) from error

    return {
        "experiment": experiment,
        "cluster": cluster,
        "xios_link_created": link_created,
        "launcher": launcher_path,
        "launcher_updated": launcher_updated,
        "xml_changes": xml_changes,
    }


def _build_namelist_updates(experiment):
    contents = {}

    cfg_path = experiment / "namelist_cfg"
    cfg_lines = _read_text(cfg_path).splitlines(keepends=True)
    for marker in PHYSICAL_CN_DIR_COMMENTS:
        assignments = _comment_assignments(cfg_lines, cfg_path, "cn_dir", marker, 1)
        _set_directory_value(cfg_lines, cfg_path, assignments[0], "./ORCA2_ICE_v5.0.0/")
    _set_named_string(cfg_lines, cfg_path, "cn_domcfg", "./ORCA2_ICE_v5.0.0/ORCA_R2_zps_domcfg")
    contents[cfg_path] = "".join(cfg_lines)

    ref_path = experiment / "namelist_ref"
    ref_lines = _read_text(ref_path).splitlines(keepends=True)
    assignments = _comment_assignments(
        ref_lines, ref_path, "cn_dir", "root directory for the SST/SSS data location", 1
    )
    _set_directory_value(ref_lines, ref_path, assignments[0], "./ORCA2_ICE_v5.0.0/")
    contents[ref_path] = "".join(ref_lines)

    pisces_path = experiment / "namelist_pisces_ref"
    pisces_lines = _read_text(pisces_path).splitlines(keepends=True)
    assignments = _comment_assignments(
        pisces_lines,
        pisces_path,
        "cn_dir",
        "root directory for the location of the dynamical files",
        3,
    )
    for assignment in assignments:
        _set_directory_value(pisces_lines, pisces_path, assignment, "./ORCA2_INPUTS_PISCES_v5.0.0/")
    contents[pisces_path] = "".join(pisces_lines)

    top_path = experiment / "namelist_top_cfg"
    top_lines = _read_text(top_path).splitlines(keepends=True)
    for base_name, (indices, path_indexes) in TRACER_ASSIGNMENTS.items():
        for index in indices:
            _update_tracer_assignment(
                top_lines,
                top_path,
                "{}({})".format(base_name, index),
                path_indexes,
                "ORCA2_INPUTS_PISCES_v5.0.0",
            )
    contents[top_path] = "".join(top_lines)

    return contents


def _validate_experiment(repo, configuration, expdirname="EXP00"):
    """Check that the configuration is supported by the script;
    check that the experiment directory an its two parent directories are not symlinks;
    check that the SHARED directory is not a symlink;
    check that the experiment directory exists and contains the required files;
    check that the SHARED directory exists."""
    if configuration not in SUPPORTED_CONFIGURATIONS:
        raise InitializationError(
            "Configurazione non supportata: {}. Scegliere {}".format(
                configuration, ", ".join(sorted(SUPPORTED_CONFIGURATIONS))
            )
        )
    expdirname = _validate_expdirname(expdirname)
    experiment = repo / "cfgs" / configuration / expdirname
    shared = repo / "cfgs" / "SHARED"
    for path in (repo / "cfgs", repo / "cfgs" / configuration, experiment):
        if path.is_symlink():
            raise InitializationError("Il percorso dell'esperimento non può contenere link: {}".format(path))
    if shared.is_symlink():
        raise InitializationError("La directory SHARED non può essere un link: {}".format(shared))
    if not experiment.is_dir():
        raise InitializationError("Directory esperimento non trovata: {}".format(experiment))
    required = (
        "domain_def_nemo.xml",
        "axis_def_nemo.xml",
        "namelist_cfg",
        "namelist_ref",
        "namelist_pisces_ref",
        "namelist_top_cfg",
    )
    missing = [name for name in required if not (experiment / name).is_file()]
    if missing:
        raise InitializationError("File richiesti mancanti in {}: {}".format(experiment, ", ".join(missing)))
    if not shared.is_dir():
        raise InitializationError("Directory condivisa non trovata: {}".format(shared))
    return experiment, shared


def prepare_initial_conditions(configuration, nemo_repo, downloader=None, expdirname="EXP00"):
    """Download, extract, link, and configure one supported NEMO experiment."""
    if configuration not in SUPPORTED_CONFIGURATIONS:
        raise InitializationError(
            "Configurazione non supportata: {}. Scegliere {}".format(
                configuration, ", ".join(sorted(SUPPORTED_CONFIGURATIONS))
            )
        )
    expdirname = _validate_expdirname(expdirname)
    repo = Path(nemo_repo).expanduser().resolve()
    if not repo.is_dir():
        raise InitializationError("Repository NEMO non trovato: {}".format(repo))
    experiment, shared = _validate_experiment(repo, configuration, expdirname)
    shared_inputs, roots, downloaded, extracted = _ensure_archives(repo, downloader)

    links_created = _create_input_links(experiment, roots)
    shared_files_replaced = _replace_shared_symlinks(experiment, shared)

    domain_path = experiment / "domain_def_nemo.xml"
    axis_path = experiment / "axis_def_nemo.xml"
    domain_content, domain_replacements = _replace_xml_tokens(
        domain_path, "zoom_domain", "extract_domain", 128
    )
    axis_content, axis_replacements = _replace_xml_tokens(axis_path, "zoom_axis", "extract_axis", 1)
    contents = _build_namelist_updates(experiment)
    contents[domain_path] = domain_content
    contents[axis_path] = axis_content
    _commit_text_files(contents)
    return {
        "configuration": configuration,
        "experiment": experiment,
        "shared_inputs": shared_inputs,
        "downloaded": downloaded,
        "extracted": extracted,
        "links_created": links_created,
        "shared_files_replaced": shared_files_replaced,
        "domain_replacements": domain_replacements,
        "axis_replacements": axis_replacements,
        "namelists_updated": [path.name for path in contents if path.name.startswith("namelist_")],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Scarica e configura gli input iniziali ORCA2_ICE_PISCES per NEMO."
    )
    parser.add_argument("--nemo-repo", required=True, help="Percorso del repository NEMO")
    parser.add_argument("--configuration", required=True, choices=sorted(SUPPORTED_CONFIGURATIONS))
    parser.add_argument("--cluster", required=True, choices=sorted(SUPPORTED_CLUSTERS))
    parser.add_argument(
        "--expdirname",
        type=_parse_expdirname,
        default="EXP00",
        help="Nome della directory esperimento (default: EXP00)",
    )
    args = parser.parse_args(argv)
    try:
        result = prepare_initial_conditions(
            args.configuration, args.nemo_repo, expdirname=args.expdirname
        )
        launcher_result = prepare_run_settings_launcher(
            args.configuration, args.nemo_repo, args.cluster, args.expdirname
        )
    except InitializationError as error:
        print("[ERRORE] {}".format(error), file=sys.stderr)
        return 1

    print("Input iniziali preparati per {}".format(result["experiment"]))
    print("Configurazione: {}".format(result["configuration"]))
    print("Download: {} | estrazioni: {}".format(
        len(result["downloaded"]), len(result["extracted"])
    ))
    print("Link input creati: {} | link SHARED sostituiti: {}".format(
        result["links_created"], len(result["shared_files_replaced"])
    ))
    print("Sostituzioni XML: zoom_domain={} | zoom_axis={}".format(
        result["domain_replacements"], result["axis_replacements"]
    ))
    print("Namelist aggiornati: {}".format(", ".join(result["namelists_updated"])))
    print("Cluster: {}".format(launcher_result["cluster"]))
    print("Link XIOS creato: {}".format(launcher_result["xios_link_created"]))
    print("Launcher aggiornato: {}".format(launcher_result["launcher"]))
    print("Modifiche XML launcher: {}".format(launcher_result["xml_changes"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())