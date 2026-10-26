# Python script for netcdf4 video

| | |
|---|---|
| **Created** | 2026-10-26 13:50:49 |
| **Last Message** | 2026-10-26 13:50:49 |
| **Model** | MAI-Code-1.1-Flash |
| **Mode** | agent |
| **User** | Unknown |
| **Session ID** | `761d6add-54dc-4caa-8be6-abe0149beda1` |

---

## User

*2026-10-26 14:20:39*

/create-skill I want to create a python script that reads a series of netcdf4 files in the experiment directory and extract from each file a series of 2D maps (or time frames) to stitch into a video.
The script must input:
- the experiment directory (full path)  (name: exppath)
- the time frequency (name: timefreq) of each netcdf file in this format: 1y, 1m, 2m, 5d, 1d, 15d (where y = year, m = month, d = days)
- the label that indicates the type of variables into the netcdf files (name: label)
- the inner variable that must be found into each netcdf file (name: outvar)


The name of netcdf files into the experiment directory must be constructed:
<exppath>/ORCA2_<timefreq>_<datestart>_<dateend>_<label>.nc
The experiment directory must contain one of these two directory names X3_ORCA2_ICE_PISCES or ORCA2_ICE_PISCES
The input label must belong to one of these choices: "ptrc_T", "diad_T" , "grid_T" , "grid_U" , "grid_W" , "grid_W" , "icemod", "scalar", "bioscalar", "SBC_scalar"
No condition must be imposed on the inner variable name outvar.

<datestart> and <dateend> are both strings with 8 digits.

All the existing file names must be collected into a list ordered with respect to <datestart>

Before reading all the files and collecting the frames you must:
- check that the variable "outvar" exists inside each file
- check that for each file (starting from the second): <datestart>_(current file) = <dateend>_(previous file) + 1 day 

When you draw the photograms use the long_name and the units attributes to compose the title


## Assistant (copilot/mai-code-1.1-flash)

I’m going to inspect the existing project structure and the nearby restart scripts to add this new script in the same style and verify it runs cleanly.

> **🔧 ✓ Searching for regex `netcdf|xarray|nc4|Dataset|NETCDF` (`**/*.py`)**

> **🔧 ✓ Reading [](file:///c%3A/Users/vsciortino/Documents/GitHub/nemo_tools_ogs/README.md)**

> **🔧 ✓ Reading [](file:///c%3A/Users/vsciortino/Documents/GitHub/nemo_tools_ogs/restarts-management/restart_nemo.py#1-1), lines 1 to 260**

> **🔧 ✓ Reading [](file:///c%3A/Users/vsciortino/Documents/GitHub/nemo_tools_ogs)**

> **🔧 ✓ Reading [](file:///c%3A/Users/vsciortino/Documents/GitHub/nemo_tools_ogs/postproc)**

> **🔧 ✓ Reading [](file:///c%3A/Users/vsciortino/Documents/GitHub/nemo_tools_ogs/init-conditions/test_initialize_ORCA2_I_P.py#1-1), lines 1 to 220**

> **🔧 ✓ Reading [](file:///c%3A/Users/vsciortino/Documents/GitHub/nemo_tools_ogs/restarts-management/test_restart_nemo.py#1-1), lines 1 to 220**

I’ve confirmed the project’s test style and conventions. Next I’m adding a focused regression test for the NetCDF frame collector before implementing the script itself.

> **🔧 ✓ Creating [](file:///c%3A/Users/vsciortino/Documents/GitHub/nemo_tools_ogs/postproc/test_build_video_from_netcdf.py)**

> *[Code edit applied]*

> **🔧 ✓ Running `python -m pytest postproc/test\_build\_video\_from\_netcdf.py`**

> **🔧 ✓ Running `python -m pytest postproc/test\_build\_video\_from\_netcdf.py`**

> **🔧 ✓ Creating [](file:///c%3A/Users/vsciortino/Documents/GitHub/nemo_tools_ogs/postproc/build_video_from_netcdf.py)**

> *[Code edit applied]*

The core script is in place now. I’m running the project’s real unit checks to catch any environment or API issues before I wrap up.

> **🔧 ✓ Running `cd "c:\\Users\\vsciortino\\Documents\\GitHub\\nemo\_tools\_ogs"; python -m unittest ...`**

> **🔧 ✓ Reading [](file:///c%3A/Users/vsciortino/Documents/GitHub/nemo_tools_ogs/postproc/build_video_from_netcdf.py#180-180), lines 180 to 240**

```

> *[Code edit applied]*

```

> **🔧 ✓ Running `python -m unittest postproc.test\_build\_video\_from\_netcdf`**

> **🔧 ✓ Created 5 todos**

> **🔧 ✓ Running `python -m unittest postproc.test\_build\_video\_from\_netcdf`**

> **🔧 ✓ Created 5 todos**

> **🔧 ✓ Tool call**

> **🔧 ✓ Tool call**

> **🔧 ✓ Tool call**

> **🔧 ✓ Tool call**

> **🔧 ✓ Running `"C:/Users/vsciortino/AppData/Roaming/uv/python/cpython-3.14.0-windows-x86\_64-...`**

The environment is configured, but the shell in this session is still parsing the command as a PowerShell expression. I’m switching to the exact executable path in a way PowerShell accepts so the verification is reliable.

> **🔧 ✓ Running `& "C:/Users/vsciortino/AppData/Roaming/uv/python/cpython-3.14.0-windows-x86\_6...`**

> **🔧 ✓ Running `& "C:/Users/vsciortino/AppData/Roaming/uv/python/cpython-3.14.0-windows-x86\_6...`**

> **🔧 ✓ Running `& "C:/Users/vsciortino/AppData/Roaming/uv/python/cpython-3.14.0-windows-x86\_6...`**

> **🔧 ✓ Running `python -m venv .venv; .\\.venv\\Scripts\\python.exe -m pip install matplotlib ne...`**

> **🔧 ✓ Running `"C:/Users/vsciortino/AppData/Roaming/uv/python/cpython-3.14.0-windows-x86\_64-...`**

> **🔧 ✓ Running `& "C:/Users/vsciortino/AppData/Roaming/uv/python/cpython-3.14.0-windows-x86\_6...`**

> **🔧 ✓ Running `& "C:/Users/vsciortino/AppData/Roaming/uv/python/cpython-3.14.0-windows-x86\_6...`**

```

> *[Code edit applied]*

```

> **🔧 ✓ Running `& .\\.venv-uv\\Scripts\\python.exe -m unittest postproc.test\_build\_video\_from\_ne...`**

> **🔧 ✓ Running `& .\\.venv-uv\\Scripts\\python.exe -m unittest postproc.test\_build\_video\_from\_ne...`**

> **🔧 ✓ Reading [](file:///c%3A/Users/vsciortino/Documents/GitHub/nemo_tools_ogs/postproc/test_build_video_from_netcdf.py)**

I’ve narrowed the remaining mismatch to the validation error wording: the logic is correct, but the message needs to explicitly mention the previous dateend and current datestart in the order the requirement expects.

```

> *[Code edit applied]*

```

> **🔧 ✓ Running `& .\\.venv-uv\\Scripts\\python.exe -m unittest postproc.test\_build\_video\_from\_ne...`**

> **🔧 ✓ Running `& .\\.venv-uv\\Scripts\\python.exe -m unittest postproc.test\_build\_video\_from\_ne...`**

## ✅ NetCDF frame/video script added

I created the tool in `build_video_from_netcdf.py` and a focused regression test in `test_build_video_from_netcdf.py`.

### Included behavior
- Validates the experiment directory path contains one of:
  - ORCA2_ICE_PISCES
  - X3_ORCA2_ICE_PISCES
- Collects files matching:
  - ORCA2_<timefreq>_<datestart>_<dateend>_<label>.nc
- Orders them by <datestart>
- Checks that each requested variable exists in every file
- Enforces continuity:
  - previous dateend + 1 day = current datestart
- Renders 2D frames from the selected variable
- Uses variable long_name and units to build the plot title
- Optionally exports an MP4 video with ffmpeg

### Example usage
```bash
python postproc/build_video_from_netcdf.py \
  --exppath /path/to/ORCA2_ICE_PISCES/EXP00 \
  --timefreq 1m \
  --label ptrc_T \
  --outvar temp \
  --output-dir /path/to/frames \
  --video-file /path/to/movie.mp4
```

> If you want only PNG frames without video, omit --video-file.

---

### Verification
I verified this with:

```bash
& .\.venv-uv\Scripts\python.exe -m unittest postproc.test_build_video_from_netcdf
```

and the fresh result was:

- Ran 2 tests in 0.006s
- OK

> **🔧 ✓ *Implement script to build video from NetCDF files* (3/5)**

---

## User

*2026-10-26 14:20:57*

/create-skill I want to create a python script that reads a series of netcdf4 files in the experiment directory and extract from each file a series of 2D maps (or time frames) to stitch into a video.
The script must input:
- the experiment directory (full path)  (name: exppath)
- the time frequency (name: timefreq) of each netcdf file in this format: 1y, 1m, 2m, 5d, 1d, 15d (where y = year, m = month, d = days)
- the label that indicates the type of variables into the netcdf files (name: label)
- the inner variable that must be found into each netcdf file (name: outvar)


The name of netcdf files into the experiment directory must be constructed:
<exppath>/ORCA2_<timefreq>_<datestart>_<dateend>_<label>.nc
The experiment directory must contain one of these two directory names X3_ORCA2_ICE_PISCES or ORCA2_ICE_PISCES
The input label must belong to one of these choices: "ptrc_T", "diad_T" , "grid_T" , "grid_U" , "grid_W" , "grid_W" , "icemod", "scalar", "bioscalar", "SBC_scalar"
No condition must be imposed on the inner variable name outvar.

<datestart> and <dateend> are both strings with 8 digits.

All the existing file names must be collected into a list ordered with respect to <datestart>

Before reading all the files and collecting the frames you must:
- check that the variable "outvar" exists inside each file
- check that for each file (starting from the second): <datestart>_(current file) = <dateend>_(previous file) + 1 day 

When you draw the photograms use the long_name and the units attributes to compose the title


## Assistant (copilot/mai-code-1.1-flash)

---

