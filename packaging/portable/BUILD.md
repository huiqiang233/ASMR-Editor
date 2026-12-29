# Reproduce public portable packages

The public profile intentionally does not redistribute CTranslate2, Intel OpenMP, FFmpeg or NVIDIA runtime binaries. The user's explicit Install-Dependencies.bat obtains the exact official archives listed in runtime-manifest.json. Original application code remains MIT; third-party dependencies retain their own terms.

Build requirements: CPython 3.12/3.13, Go 1.27.5 or compatible, disk space. Download CPython 3.13.17 x64 full runtime ZIP from https://www.python.org/ftp/python/3.13.17/python-3.13.17-amd64.zip (SHA256 b26ca4b4ee51e157836049934d2b8eabd55939be296f3130254251b6df96ec2f). Download the exact distributions in ../../licenses/DEPENDENCIES.tsv from their official PyPI release pages, excluding CTranslate2/PyAV. Each archive must retain its original filename and hash. Go release and source: https://go.dev/dl/.

From the repository root run:

    python packaging/portable/build_public.py --python-zip path/to/python-3.13.17-amd64.zip --wheels path/to/pinned-wheels --go /path/to/go --output release

The build script checks every input SHA256, verifies wheel RECORD entries, preserves licenses and applies the documented narrow faster-whisper lazy import patch. It builds portable CPU and GPU-Setup profiles, tests both ZIPs, reports SHA256 and bytes. No user data, model weights or cached environment are included. No network is contacted by the build script. The launcher is native Windows x64 GUI-subsystem and must be independently tested on native Windows.
