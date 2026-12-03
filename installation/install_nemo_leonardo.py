#!/usr/bin/env python3
"""
Installer automatico per OASIS3-MCT, XIOS3 e NEMO v5.0 su CINECA Leonardo.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import textwrap

# Dizionario dei moduli specifici per CINECA Leonardo
LEONARDO_MODULES = {
    "intel": "intel-oneapi-compilers/2024.1.0",
    "netcdf_c": "netcdf-c/4.9.2--intel-oneapi-mpi--2021.12.1--oneapi--2024.1.0",
    "netcdf_fortran": "netcdf-fortran/4.6.1--intel-oneapi-mpi--2021.12.1--oneapi--2024.1.0",
    "hdf5": "hdf5/1.14.3--intel-oneapi-mpi--2021.12.1--oneapi--2024.1.0",
    "binutils": "binutils/2.42"
}

def get_module_load_cmd(extra_modules=None):
    """Genera la stringa di comandi per caricare l'ambiente dei moduli su Leonardo."""
    mods = list(LEONARDO_MODULES.values())
    if extra_modules:
        mods.extend(extra_modules)
    
    cmd_list = [
        "source /etc/profile.d/modules.sh 2>/dev/null || source /usr/share/modules/init/bash 2>/dev/null || true",
        "module purge"
    ]
    for m in mods:
        cmd_list.append(f"module load {m}")
    return " && ".join(cmd_list)

def run_cmd(cmd, cwd=None, env_modules=True, extra_modules=None, check=True):
    """Esegue un comando bash con l'ambiente dei moduli caricato."""
    if env_modules:
        full_cmd = f"bash -c '{get_module_load_cmd(extra_modules)} && {cmd}'"
    else:
        full_cmd = f"bash -c '{cmd}'"
    
    print(f"\n[RUNNING]: {cmd}\n[DIR]: {cwd or os.getcwd()}")
    res = subprocess.run(full_cmd, shell=True, cwd=cwd)
    if check and res.returncode != 0:
        raise RuntimeError(f"Comando fallito con codice {res.returncode}: {cmd}")
    return res

def get_cmd_output(cmd, cwd=None, extra_modules=None):
    """Esegue un comando e restituisce il suo output stdout."""
    full_cmd = f"bash -c '{get_module_load_cmd(extra_modules)} && {cmd}'"
    res = subprocess.run(full_cmd, shell=True, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Errore durante l'esecuzione di: {cmd}\nSTDERR: {res.stderr}")
    return res.stdout.strip()

def validate_root_dir(path_str):
    """Verifica che il percorso fornito sia valido e assoluto."""
    path_str = path_str.strip()
    if not path_str.startswith("/"):
        raise ValueError(f"Il percorso '{path_str}' non è valido. Deve essere un path assoluto e iniziare con '/'.")
    return os.path.abspath(path_str)

def main():
    parser = argparse.ArgumentParser(description="Installer per OASIS3-MCT, XIOS3 e NEMO v5.0 su Leonardo CINECA")
    parser.add_argument("--root-dir", type=str, help="Path completo della ROOT_DIR (deve iniziare con '/')")
    args = parser.parse_args()

    root_dir_input = args.root_dir
    if not root_dir_input:
        root_dir_input = input("Inserisci il path completo della ROOT_DIR (es. /leonardo_work/.../nemo_main_dir): ")

    try:
        root_dir = validate_root_dir(root_dir_input)
    except ValueError as e:
        print(f"[ERRORE]: {e}")
        sys.exit(1)

    os.makedirs(root_dir, exist_ok=True)
    print(f"\n=== INIZIO INSTALLAZIONE IN ROOT_DIR: {root_dir} ===")

    # ---------------------------------------------------------------------------
    # 1. Installazione OASIS3-MCT
    # ---------------------------------------------------------------------------
    print("\n--- 1. Installazione OASIS3-MCT ---")
    psmile_obj_dir = os.path.join(root_dir, "oasis3-mct", "INSTALL_OASIS.leonardo", "build-static", "lib", "psmile.MPI1")
    oasis_lib_dir = os.path.join(root_dir, "oasis3-mct", "INSTALL_OASIS.leonardo", "lib")
    if not (
        os.path.exists(oasis_lib_dir)
        and os.path.exists(psmile_obj_dir)
        and len(os.listdir(oasis_lib_dir)) >= 18
        and len(os.listdir(psmile_obj_dir)) >= 55
    ):
        oasis_dir = os.path.join(root_dir, "oasis3-mct")
        if not os.path.exists(oasis_dir):
            run_cmd("git clone --recurse-submodules https://gitlab.com/cerfacs/oasis3-mct.git", cwd=root_dir)
            run_cmd("git pull --recurse-submodules", cwd=oasis_dir)
        
        oasis_make_dir = os.path.join(oasis_dir, "util", "make_dir")

        # Creazione setup_env_leonardo.sh con riferimenti alle chiavi del dizionario
        setup_env_path = os.path.join(oasis_make_dir, "setup_env_leonardo.sh")
        setup_env_content = f"""module purge > /dev/null 2>&1
            module load {LEONARDO_MODULES['intel']} > /dev/null 2>&1
            module load {LEONARDO_MODULES['netcdf_c']}
            module load {LEONARDO_MODULES['netcdf_fortran']}
            module load {LEONARDO_MODULES['hdf5']}
            module load {LEONARDO_MODULES['binutils']}
            echo 'We work on LEONARDO'
            echo `which mpirun`
            export MPIRUN=mpirun
            export corespn=128
            export OASIS_COUPLE={oasis_dir}
            export OASIS_ENV=leonardo
        """
        with open(setup_env_path, "w") as f:
            f.write(setup_env_content)

        # Copia di make.leonardo dal file di template originale belenos
        template_make = os.path.join(oasis_make_dir, "make.belenos_intel2023.2.0_intelmpi2021.10.0")
        make_leonardo_path = os.path.join(oasis_make_dir, "make.leonardo")

        if not os.path.exists(template_make):
            raise FileNotFoundError(f"Impossibile trovare il file template: {template_make}")

        shutil.copy(template_make, make_leonardo_path)

        with open(make_leonardo_path, "r") as f:
            make_content = f.read()

        # SPIEGAZIONE DETTAGLIATA REGEX PER LE VARIABILI IN make.leonardo:
        # r'...'          -> Raw String literal: evita che Python interpreti '\' come escape di stringa.
        # ^               -> Ancoraggio di inizio riga (abilitato dal flag re.MULTILINE).
        # (NOME_VAR\s*=)  -> Primo gruppo di cattura tra parentesi (...): coincide con il nome variabile seguito da 0 o più spazi e '='.
        #                    Questa parte memorizzata diventa il Backreference '\1'.
        # \s*             -> '\' escapa 's' indicando caratteri di spaziatura (spazi/tab); '*' indica 0 o più spazi.
        # =               -> Match letterale del carattere uguale.
        # .*              -> '.' indica qualsiasi carattere (tranne newline); '*' lo ripete fino a fine riga ($).
        # $               -> Ancoraggio di fine riga (abilitato dal flag re.MULTILINE).
        # \1              -> BACKREFERENCE 1: Rappresenta esattamente il testo catturato dal 1° gruppo tra parentesi (es. "MPIDIR   =").
        #                    Consente di riscrivere la parte iniziale mantenendo il formato e sostituendo solo il valore dopo '='.

        # 1. Sostituzione MPIDIR
        make_content = re.sub(
            r'^(MPIDIR\s*=).*$',
            r'MPIDIR           = $(INTEL_ONEAPI_MPI_HOME)/mpi/2021.12',
            make_content,
            flags=re.MULTILINE
        )

        # 2. Sostituzione NETCDFF_DIR
        make_content = re.sub(
            r'^(NETCDFF_DIR\s*=).*$',
            r'NETCDFF_DIR    = $(nf-config --prefix)',
            make_content,
            flags=re.MULTILINE
        )

        # 3. Sostituzione NETCDFC_DIR
        make_content = re.sub(
            r'^(NETCDFC_DIR\s*=).*$',
            r'NETCDFC_DIR    = $(nc-config --prefix)',
            make_content,
            flags=re.MULTILINE
        )

        # 4. Sostituzione CC
        make_content = re.sub(
            r'^(CC\s*=).*$',
            r'CC          = $(MPIBIN)/mpiicx',
            make_content,
            flags=re.MULTILINE
        )

        with open(make_leonardo_path, "w") as f:
            f.write(make_content)

        # Compilazione OASIS3-MCT
        run_cmd("source setup_env_leonardo.sh && gmake -f TopMakefileOasis3", cwd=oasis_make_dir)
    else:
        print("\n--- OASIS3-MCT già installato correttamente ---")
        oasis_dir = os.path.join(root_dir, "oasis3-mct")
    print(f"OASIS3-MCT installato in: {oasis_dir}")
    # ---------------------------------------------------------------------------
    # Recupero percorsi dinamici NetCDF ed HDF5
    # ---------------------------------------------------------------------------
    print("\n--- Recupero percorsi dinamici NetCDF ed HDF5 ---")
    netcdf_prefix = get_cmd_output("nc-config --prefix")
    print(f"NetCDFc : {netcdf_prefix}")
    netcdff_prefix = get_cmd_output("nf-config --prefix")
    print(f"NetCDFf : {netcdff_prefix}")
    hdf5_prefix = get_cmd_output(""" h5pcc --showconfig | head -n 1 | sed "s#/[^/]*\\$##" """)
    print(f"HDF5    : {hdf5_prefix}")
    # ---------------------------------------------------------------------------
    # 2. Installazione XIOS3 (con OASIS)
    # ---------------------------------------------------------------------------
    print("\n--- 2. Installazione XIOS3 (con OASIS3-MCT) ---")
    xios_bin_dir = os.path.join(root_dir, "xios", "bin")
    xios_server_exe = os.path.join(xios_bin_dir, "xios_server.exe")
    generic_testcase_exe = os.path.join(xios_bin_dir, "generic_testcase.exe")
    if not (os.path.exists(xios_bin_dir) and
            os.path.exists(xios_server_exe) and
            os.path.exists(generic_testcase_exe) and
            len(os.listdir(xios_bin_dir)) >= 3
            ):

        xios_dir = os.path.join(root_dir, "xios")
        if not os.path.exists(xios_dir):
            run_cmd("git clone https://gitlab.in2p3.fr/ipsl/projets/xios-projects/xios.git", cwd=root_dir)

        xios_arch_dir = os.path.join(xios_dir, "arch")

        # arch-ifort_LEONARDO.env con riferimenti alle chiavi del dizionario
        with open(os.path.join(xios_arch_dir, "arch-ifort_LEONARDO.env"), "w") as f:
            f.write(textwrap.dedent(f"""\
                module purge
                module load {LEONARDO_MODULES['intel']}
                module load {LEONARDO_MODULES['netcdf_c']}
                module load {LEONARDO_MODULES['netcdf_fortran']}
                module load {LEONARDO_MODULES['hdf5']}
                module load {LEONARDO_MODULES['binutils']}
            """))

        # arch-ifort_LEONARDO.fcm
        with open(os.path.join(xios_arch_dir, "arch-ifort_LEONARDO.fcm"), "w") as f:
            f.write(textwrap.dedent("""\
                %CCOMPILER           mpiicx
                %FCOMPILER           mpiifx
                %LINKER              mpiifx
                %BASE_CFLAGS
                %PROD_CFLAGS    -O3 -D BOOST_DISABLE_ASSERTS
                %DEV_CFLAGS     -g
                %DEBUG_CFLAGS   -DBZ_DEBUG -g -fno-inline
                %BASE_FFLAGS    -D__NONE__
                %PROD_FFLAGS    -O3
                %DEV_FFLAGS     -g -O2 -traceback
                %DEBUG_FFLAGS   -g -traceback
                %BASE_INC       -D__NONE__
                %BASE_LD        -lstdc++
                %CPP            mpiicx -EP
                %FPP            cpp -P
                %MAKE           gmake
            """))

        # arch-ifort_LEONARDO.path (con OASIS)
        with open(os.path.join(xios_arch_dir, "arch-ifort_LEONARDO.path"), "w") as f:
            f.write(textwrap.dedent(f"""\
                NETCDF_INCDIR="-I {netcdf_prefix}/include"
                NETCDF_LIBDIR="-L{netcdf_prefix}/lib"
                NETCDF_LIB="-lnetcdf -lnetcdff"
                HDF5_INCDIR="-I {hdf5_prefix}/include"
                HDF5_LIBDIR="-L{hdf5_prefix}/lib"
                HDF5_LIB="-lhdf5_hl -lhdf5 -lz -lcurl"
                OASIS_INCDIR="-I {oasis_dir}/INSTALL_OASIS.leonardo/build-static/lib/psmile.MPI1"
                OASIS_LIBDIR="-L{oasis_dir}/INSTALL_OASIS.leonardo/lib"
                OASIS_LIB="-lpsmile.MPI1 -lscrip -lmct -lmpeu -Wl,--start-group -lyac_utils -lyac_core -lyac_clapack -lyaxt -lyaxt_c -Wl,--end-group"
            """))

        run_cmd("./make_xios --arch ifort_LEONARDO --full --use_oasis oasis3_mct --job 4", cwd=xios_dir)
    else:
        print("\n--- XIOS3 già installato correttamente ---")
        xios_dir = os.path.join(root_dir, "xios")
        xios_arch_dir = os.path.join(xios_dir, "arch")
    print(f"XIOS3 installato in: {xios_dir}")
    # ---------------------------------------------------------------------------
    # 3. Installazione XIOS3 (senza OASIS)
    # ---------------------------------------------------------------------------
    print("\n--- 3. Installazione XIOS3 (senza OASIS3-MCT) ---")
    xios_no_oasis_bin_dir = os.path.join(root_dir, "xios_no_oasis", "bin")
    xios_no_oasis_server_exe = os.path.join(xios_no_oasis_bin_dir, "xios_server.exe")
    generic_testcase_no_oasis_exe = os.path.join(xios_no_oasis_bin_dir, "generic_testcase.exe")
    if not (os.path.exists(xios_no_oasis_bin_dir) and
            os.path.exists(xios_no_oasis_server_exe) and
            os.path.exists(generic_testcase_no_oasis_exe) and
            len(os.listdir(xios_no_oasis_bin_dir)) >= 3
            ):
        xios_no_oasis_dir = os.path.join(root_dir, "xios_no_oasis")
        if not os.path.exists(xios_no_oasis_dir):
            run_cmd("git clone https://gitlab.in2p3.fr/ipsl/projets/xios-projects/xios.git xios_no_oasis", cwd=root_dir)

        xios_no_oasis_arch_dir = os.path.join(xios_no_oasis_dir, "arch")

        shutil.copy(os.path.join(xios_arch_dir, "arch-ifort_LEONARDO.env"), os.path.join(xios_no_oasis_arch_dir, "arch-ifort_LEONARDO.env"))
        shutil.copy(os.path.join(xios_arch_dir, "arch-ifort_LEONARDO.fcm"), os.path.join(xios_no_oasis_arch_dir, "arch-ifort_LEONARDO.fcm"))

        # arch-ifort_LEONARDO.path (senza OASIS)
        with open(os.path.join(xios_no_oasis_arch_dir, "arch-ifort_LEONARDO.path"), "w") as f:
            f.write(textwrap.dedent(f"""\
                NETCDF_INCDIR="-I {netcdf_prefix}/include"
                NETCDF_LIBDIR="-L{netcdf_prefix}/lib"
                NETCDF_LIB="-lnetcdf -lnetcdff"
                HDF5_INCDIR="-I {hdf5_prefix}/include"
                HDF5_LIBDIR="-L{hdf5_prefix}/lib"
                HDF5_LIB="-lhdf5_hl -lhdf5 -lz -lcurl"
            """))
        run_cmd("./make_xios --arch ifort_LEONARDO --full --job 4", cwd=xios_no_oasis_dir)
    else:
        print("\n--- XIOS3 (senza OASIS) già installato correttamente ---")
        xios_no_oasis_dir = os.path.join(root_dir, "xios_no_oasis")
    print(f"XIOS3 (senza OASIS) installato in: {xios_no_oasis_dir}")

    # ---------------------------------------------------------------------------
    # 4. Clone dei repository FABM e FABM-PISCES
    # ---------------------------------------------------------------------------
    print("\n--- 4. Clone dei repository FABM e FABM-PISCES ---")
    fabm_pisces_dir = os.path.join(root_dir, "fabm-pisces-4.2")
    if not os.path.exists(fabm_pisces_dir):
        run_cmd("git clone https://gitlab.mercator-ocean.fr/pub/neccton/fabm-pisces.git fabm-pisces-4.2", cwd=root_dir)
    else:
        print(f"La directory {fabm_pisces_dir} esiste già.")

    fabm_dir = os.path.join(root_dir, "fabm")
    if not os.path.exists(fabm_dir):
        run_cmd("git clone https://github.com/fabm-model/fabm.git", cwd=root_dir)
    else:
        print(f"La directory {fabm_dir} esiste già.")

    compile_script = os.path.join(root_dir, "fabm-pisces-4.2", "testcases", "compile_fabm_BGCModel.sh")
    build_dir = os.path.join(root_dir, "build")
    local_dir = os.path.join(root_dir, "local")
    fabm_prefix = os.path.join(root_dir, "local", "fabm", "nemo")
    expected_fabm_lib = os.path.join(root_dir, "build", "fabm", "libfabm.a")
    expected_nemo_lib = os.path.join(fabm_prefix, "lib64", "libfabm.a")
    include_dir = os.path.join(fabm_prefix, "include")

    should_compile_fabm_pisces = (
        (
            not os.path.exists(build_dir)
            or not os.path.exists(local_dir)
            or not os.path.exists(expected_fabm_lib)
            or not os.path.exists(expected_nemo_lib)
        )
        and os.path.exists(compile_script)
        and os.path.exists(fabm_dir)
        and os.path.exists(fabm_pisces_dir)
    )
    if should_compile_fabm_pisces:
        if os.path.exists(compile_script):
            with open(compile_script, "r") as f:
                compile_lines = f.readlines()

            filtered_lines = []
            for line in compile_lines:
                stripped = line.strip()
                if stripped.startswith("module purge"):
                    continue
                if stripped.startswith("export MODULEPATH="):
                    continue
                if stripped.startswith("module load prgenv/intel"):
                    continue
                filtered_lines.append(line)

            for idx, line in enumerate(filtered_lines):
                if line.lstrip().startswith("compiler="):
                    filtered_lines[idx] = 'compiler="mpiifort"\n'
                    break

            updated_lines = []
            inserted_path_echo = False
            inserted_model_path_echo = False
            inserted_compiler_echo = False
            inserted_compiled_path_echo = False
            for line in filtered_lines:
                updated_lines.append(line)
                if not inserted_path_echo and re.match(r"^\s*path_to_fabm\s*=", line):
                    updated_lines.append('echo "path_to_fabm: $path_to_fabm"\n')
                    inserted_path_echo = True
                if not inserted_model_path_echo and re.match(r"^\s*path_to_model\s*=", line):
                    updated_lines.append('echo "path_to_model: $path_to_model"\n')
                    inserted_model_path_echo = True
                if not inserted_compiler_echo and re.match(r'^\s*compiler\s*=', line):
                    updated_lines.append('echo "compiler: $compiler"\n')
                    updated_lines.append('echo "path: $(which $compiler)"\n')
                    inserted_compiler_echo = True
                if not inserted_compiled_path_echo and re.match(r"^\s*path_compiled_fabm\s*=", line):
                    updated_lines.append('echo "path_compiled_fabm: $path_compiled_fabm"\n')
                    inserted_compiled_path_echo = True

            with open(compile_script, "w") as f:
                f.writelines(updated_lines)

            os.chmod(compile_script, 0o755)

        print("\n--- Compilazione FABM-PISCES ---")
        run_cmd("./fabm-pisces-4.2/testcases/compile_fabm_BGCModel.sh", cwd=root_dir, extra_modules=["cmake/3.27.9"])
    else:
        print("\n--- FABM-PISCES già compilato correttamente ---")

    # ---------------------------------------------------------------------------
    # 5. Creazione dei file d'ambiente nemo_env.sh e nemo_env_no_oasis.sh
    # ---------------------------------------------------------------------------
    print("\n--- 5. Creazione dei file di ambiente nemo_env*.sh ---")

    nemo_env_path = os.path.join(root_dir, "nemo_env.sh")
    if not os.path.exists(nemo_env_path):
        print(f"Creazione del file {nemo_env_path}")
        nemo_env_content = textwrap.dedent(f"""
            module purge
            export LD_LIBRARY_PATH=""
            module load {LEONARDO_MODULES['intel']}
            module load {LEONARDO_MODULES['netcdf_c']}
            module load {LEONARDO_MODULES['netcdf_fortran']}
            module load {LEONARDO_MODULES['hdf5']}
            module load {LEONARDO_MODULES['binutils']}
            module load python/3.11.7
            OASIS3_DIR={oasis_dir}
            XIOS_DIR={xios_dir}
            XIOS_NO_OASIS_DIR={xios_no_oasis_dir}
            export LD_LIBRARY_PATH=$(echo "$LD_LIBRARY_PATH" | tr ':' '\\n' | grep -vx "${{XIOS_NO_OASIS_DIR}}/lib/" | paste -sd:)
            export LD_LIBRARY_PATH={fabm_prefix}/lib64/:$OASIS3_DIR/INSTALL_OASIS.leonardo/lib/:$XIOS_DIR/lib/:${{LD_LIBRARY_PATH}}
        """)
        with open(nemo_env_path, "w") as f:
            f.write(nemo_env_content)
    else:
        print(f"Il file {nemo_env_path} è già esistente.")

    nemo_env_no_oasis_path = os.path.join(root_dir, "nemo_env_no_oasis.sh")
    if not os.path.exists(nemo_env_no_oasis_path):
        print(f"Creazione del file {nemo_env_no_oasis_path}")
        nemo_env_no_oasis_content = textwrap.dedent(f"""
            module purge
            export LD_LIBRARY_PATH=""
            module load {LEONARDO_MODULES['intel']}
            module load {LEONARDO_MODULES['netcdf_c']}
            module load {LEONARDO_MODULES['netcdf_fortran']}
            module load {LEONARDO_MODULES['hdf5']}
            module load {LEONARDO_MODULES['binutils']}
            module load python/3.11.7
            OASIS3_DIR={oasis_dir}
            XIOS_DIR={xios_dir}
            XIOS_NO_OASIS_DIR={xios_no_oasis_dir}
            export LD_LIBRARY_PATH=$(echo "$LD_LIBRARY_PATH" | tr ':' '\\n' | grep -vx "${{XIOS_DIR}}/lib/" | paste -sd:)
            export LD_LIBRARY_PATH={fabm_prefix}/lib64/:$OASIS3_DIR/INSTALL_OASIS.leonardo/lib/:$XIOS_NO_OASIS_DIR/lib/:${{LD_LIBRARY_PATH}}
        """)
        with open(nemo_env_no_oasis_path, "w") as f:
            f.write(nemo_env_no_oasis_content)
    else:
        print(f"Il file {nemo_env_no_oasis_path} è già esistente.")

    # ---------------------------------------------------------------------------
    # 6. Clone NEMO v5.0 e setup PSyclone
    # ---------------------------------------------------------------------------
    print("\n--- 6. Setup NEMO v5.0 e PSyclone ---")
    nemo_dir = os.path.join(root_dir, "nemo")
    if not os.path.exists(nemo_dir):
        run_cmd("git clone https://forge.nemo-ocean.eu/nemo/nemo.git", cwd=root_dir)
        run_cmd("git switch 843-implement-fabm-coupler-interface", cwd=nemo_dir)

    # Setup PSyclone
    psyclone_env_dir = os.path.join(nemo_dir, "PSyclone")
    run_cmd("python -m venv --upgrade-deps ./PSyclone", cwd=nemo_dir, extra_modules=["python/3.11.7"])
    run_cmd("source ./PSyclone/bin/activate && python -m pip install psyclone==2.5.0 --require-virtualenv", cwd=nemo_dir, extra_modules=["python/3.11.7"])

    # ---------------------------------------------------------------------------
    # 7. Configurazione e generazione architetture NEMO
    # ---------------------------------------------------------------------------
    print("\n--- 7. Configurazione File Architettura NEMO ---")
    nemo_arch_dir = os.path.join(nemo_dir, "arch")
    build_arch_auto_path = os.path.join(nemo_arch_dir, "build_arch-auto.sh")
    build_arch_auto_mod_path = os.path.join(nemo_arch_dir, "build_arch-auto_mod.sh")

    with open(build_arch_auto_path, "r") as f:
        arch_script_content = f.readlines()

    print("Modifica a build_arch-auto.sh script per creare i files .fcm con FABM include e library files")
    fabm_arch_lines = [
        "%FABM_INC            -I$FABM_INC\n",
        "%FABM_LIB            -L$FABM_LIB -lfabm\n",
    ]
    fabm_option_line = "       --fabm_prefix)    FABM_prefix=${2}      ; shift ;;\n"
    fabm_section_lines = [
        "#\n",
        "#-----------------------------------------------------\n",
        "# FABM\n",
        "#-----------------------------------------------------\n",
        "#\n",
        "FABM_prefix=${FABM_prefix:-notdef}\n",
        'if [ "$FABM_prefix" != "no" ]\n',
        "then\n",
        "    FABM_INC=$FABM_prefix/include/\n",
        "    FABM_LIB=$FABM_prefix/lib64/\n",
        "else\n",
        '    FABM_INC=""\n',
        '    FABM_LIB=""\n',
        "fi\n",
    ]

    updated_arch_lines = []
    for line in arch_script_content:
        if re.match(r'^\s*OASIS_INC="-I%OASIS_PREFIX/', line):
            indentation = line[:len(line) - len(line.lstrip())]
            updated_arch_lines.append(
                f'{indentation}OASIS_INC="-I%OASIS_PREFIX/build-static/lib/mct '
                '-I%OASIS_PREFIX/build-static/lib/psmile.MPI1"\n'
            )
        elif re.match(r"^%CPP(?=[ \t]|$)", line) and "%FABM_INC" not in line:
            updated_arch_lines.append(f"{line.rstrip()} %FABM_INC\n")
        elif re.match(r"^%USER_INC(?=[ \t]|$)", line) and "%FABM_INC" not in line:
            updated_arch_lines.append(f"{line.rstrip()} %FABM_INC\n")
        elif re.match(r"^%LDFLAGS(?=[ \t]|$)", line) and "%FABM_LIB" not in line:
            updated_arch_lines.append(f"{line.rstrip()} %FABM_LIB\n")
        else:
            updated_arch_lines.append(line)

    arch_script_content_mod = []
    has_fabm_option = fabm_option_line in updated_arch_lines
    has_fabm_section = any(
        line.strip() == "# FABM" for line in updated_arch_lines
    )
    for index, line in enumerate(updated_arch_lines):
        if (
            re.match(r"^%FABM_INC(?=[ \t]|$)", line)
            or re.match(r"^%FABM_LIB(?=[ \t]|$)", line)
        ):
            continue
        if (
            not has_fabm_section
            and line.strip() == "#"
            and index + 2 < len(updated_arch_lines)
            and updated_arch_lines[index + 1].strip()
            == "#-----------------------------------------------------"
            and updated_arch_lines[index + 2].strip() == "# PSyclone"
        ):
            arch_script_content_mod.extend(fabm_section_lines)
            has_fabm_section = True

        arch_script_content_mod.append(line)
        if line.startswith("%OASIS_LIB"):
            arch_script_content_mod.extend(fabm_arch_lines)
        if not has_fabm_option and line.startswith("       --oasis_prefix)"):
            arch_script_content_mod.append(fabm_option_line)
            has_fabm_option = True

    with open(build_arch_auto_mod_path, "w") as f:
        f.writelines(arch_script_content_mod)

    os.chmod(build_arch_auto_mod_path, 0o755)

    print(f"Modificato build_arch-auto.sh e creato build_arch-auto_mod.sh in {nemo_arch_dir}")

    # Esecuzione build_arch-auto.sh (con OASIS)
    cmd_arch_oasis = (
        f"source {os.path.join(root_dir, 'nemo_env.sh')} && "
        f"source {os.path.join(psyclone_env_dir, 'bin', 'activate')} && "
        f"./build_arch-auto_mod.sh "
        f"--archname arch-auto.fcm "
        f"--NETCDF_C_prefix {netcdf_prefix} "
        f"--NETCDF_F_prefix {netcdff_prefix} "
        f"--HDF5_prefix {hdf5_prefix} "
        f"--XIOS_prefix {xios_dir} "
        f"--OASIS_prefix {oasis_dir}/INSTALL_OASIS.leonardo "
        f"--fabm_prefix {fabm_prefix}"
    )
    run_cmd(cmd_arch_oasis, cwd=nemo_arch_dir, env_modules=False)

    # Esecuzione build_arch-auto_no_oasis.sh (senza OASIS)
    cmd_arch_no_oasis = (
        f"source {os.path.join(root_dir, 'nemo_env_no_oasis.sh')} && "
        f"source {os.path.join(psyclone_env_dir, 'bin', 'activate')} && "
        f"./build_arch-auto_mod.sh "
        f"--archname arch-auto_no_oasis.fcm "
        f"--NETCDF_C_prefix {netcdf_prefix} "
        f"--NETCDF_F_prefix {netcdff_prefix} "
        f"--HDF5_prefix {hdf5_prefix} "
        f"--XIOS_prefix {xios_no_oasis_dir} "
        f"--fabm_prefix {fabm_prefix}"
    )
    run_cmd(cmd_arch_no_oasis, cwd=nemo_arch_dir, env_modules=False)

    print(f"FABM include e library aggiunti alle configurazioni .fcm in {nemo_arch_dir}")

    # ---------------------------------------------------------------------------
    # 8. Copy of the shell scripts to load modules and set environment variables for NEMO compilation
    #    in the <nemo_dir>/arch directory, for use with the compilation of NEMO or the REBUILD_NEMO tool.
    # ---------------------------------------------------------------------------

    shutil.copy(nemo_env_path, os.path.join(nemo_arch_dir, "arch-auto.env"))
    shutil.copy(nemo_env_no_oasis_path, os.path.join(nemo_arch_dir, "arch-auto_no_oasis.env"))

    # ---------------------------------------------------------------------------
    # 9. Aggiunta flag key_xios3 per le configurazioni ORCA2_ICE_PISCES
    #    e ORCA2_FABM_PISCES (se mancante)
    #    e aggiunta della configurazione X3_ORCA2_ICE_PISCES in ref_cfgs.txt (se mancante)
    # ---------------------------------------------------------------------------

    cpp_file = os.path.join(
        nemo_dir, "cfgs", "ORCA2_ICE_PISCES", "cpp_ORCA2_ICE_PISCES.fcm"
    )
    with open(cpp_file, "r", newline="") as f:
        cpp_lines = f.readlines()
    if len(cpp_lines) != 1:
        raise RuntimeError("Expected exactly one line in {}".format(cpp_file))
    if "key_xios3" not in cpp_lines[0].split():
        line_ending = "\r\n" if cpp_lines[0].endswith("\r\n") else (
            "\n" if cpp_lines[0].endswith("\n") else ""
        )
        cpp_lines[0] = cpp_lines[0].rstrip("\r\n") + " key_xios3" + line_ending
        with open(cpp_file, "w", newline="") as f:
            f.writelines(cpp_lines)

    cpp_file = os.path.join(
        nemo_dir, "cfgs", "ORCA2_FABM_PISCES", "cpp_ORCA2_FABM_PISCES.fcm"
    )
    with open(cpp_file, "r", newline="") as f:
        cpp_lines = f.readlines()
    if len(cpp_lines) != 1:
        raise RuntimeError("Expected exactly one line in {}".format(cpp_file))
    if "key_xios3" not in cpp_lines[0].split():
        line_ending = "\r\n" if cpp_lines[0].endswith("\r\n") else (
            "\n" if cpp_lines[0].endswith("\n") else ""
        )
        cpp_lines[0] = cpp_lines[0].rstrip("\r\n") + " key_xios3" + line_ending
        with open(cpp_file, "w", newline="") as f:
            f.writelines(cpp_lines)

    ref_cfgs_file = os.path.join(nemo_dir, "cfgs", "ref_cfgs.txt")
    with open(ref_cfgs_file, "r") as f:
        ref_cfg_lines = f.readlines()
    ref_cfg_names = []
    for line in ref_cfg_lines:
        fields = line.split()
        if fields:
            ref_cfg_names.append(fields[0])
    if "X3_ORCA2_ICE_PISCES" not in ref_cfg_names:
        with open(ref_cfgs_file, "a") as f:
            if ref_cfg_lines and not ref_cfg_lines[-1].endswith(("\n", "\r")):
                f.write(os.linesep)
            f.write("X3_ORCA2_ICE_PISCES OCE TOP ICE NST ABL" + os.linesep)

    print("\n=========================================================================")
    print("INSTALLAZIONE E CONFIGURAZIONE ARCHITETTURE COMPLETATA CON SUCCESSO!")
    print("I seguenti file .env servono all'installazione del tool REBUILD_NEMO con il comando maketools:")
    print(f" -> {os.path.join(nemo_arch_dir, 'arch-auto.env')}")
    print(f" -> {os.path.join(nemo_arch_dir, 'arch-auto_no_oasis.env')}")
    print("I seguenti file di architettura sono stati generati correttamente in:")
    print(f" -> {os.path.join(nemo_arch_dir, 'arch-auto.fcm')}")
    print(f" -> {os.path.join(nemo_arch_dir, 'arch-auto_no_oasis.fcm')}")
    print("=========================================================================")
    print("Per compilare una qualsiasi configurazione di NEMO,"
           " eseguire uno di questi due comandi a scelta:")
    print(f"  source {nemo_env_path}")
    print(f"  source {nemo_env_no_oasis_path}")
    print("=========================================================================")

if __name__ == "__main__":
    main()