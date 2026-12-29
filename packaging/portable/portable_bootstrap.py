"""Portable ASMR entry point. Confines runtime settings to the extracted folder."""
import os,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def prepare():
    runtime=ROOT/"runtime"
    if Path(sys.prefix).resolve()!=runtime.resolve():
        raise RuntimeError("Please launch ASMREditor.exe with its bundled Python runtime.")
    os.chdir(ROOT);sys.path.insert(0,str(ROOT))
    local=ROOT/"models"/"hub"
    os.environ.update(TCL_LIBRARY=str(runtime/"tcl"/"tcl8.6"),TK_LIBRARY=str(runtime/"tcl"/"tk8.6"),HF_HOME=str(local),HF_HUB_CACHE=str(local/"hub"),HF_XET_CACHE=str(local/"xet"),HF_HUB_DISABLE_IMPLICIT_TOKEN="1",HF_HUB_DISABLE_TELEMETRY="1")
    os.environ.pop("HF_TOKEN",None)
    os.environ.pop("HUGGING_FACE_HUB_TOKEN",None)
if __name__=="__main__":
    prepare()
    if not (ROOT/"runtime-ready.json").is_file():
        raise RuntimeError("First run: please launch Install-Dependencies.bat to explicitly install the official pinned runtime files.")
    from gui import launch
    launch()
