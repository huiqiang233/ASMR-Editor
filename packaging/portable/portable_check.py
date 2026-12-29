from portable_bootstrap import prepare,ROOT
prepare()
import importlib.util,tempfile,hashlib
from pathlib import Path
import tkinter as tk
import numpy,ctranslate2,onnxruntime,faster_whisper
from editor import binpath,run,probe,export,Span
assert importlib.util.find_spec("av") is None
w=tk.Tk();w.withdraw();w.update();w.destroy()
print("Python GUI, native imports: OK")
ff=binpath("ffmpeg")
for exe in ("ffmpeg","ffprobe"):
    print(run([binpath(exe),"-version"]).decode().splitlines()[0])
enc=run([ff,"-hide_banner","-encoders"]).decode();assert "libx264" in enc and "h264_nvenc" in enc
with tempfile.TemporaryDirectory(prefix="portable-check-") as td:
    d=Path(td);p=d/"test.mp4";o=d/"result.mp4"
    run([ff,"-v","error","-f","lavfi","-i","testsrc2=size=320x240:rate=30","-f","lavfi","-i","anullsrc=r=48000:cl=stereo","-t","3","-c:v","libx264","-c:a","aac",p])
    before=hashlib.sha256(p.read_bytes()).hexdigest()
    m=probe(p);length,result,report=export(p,m,[Span(1,2,"synthetic",1,True)],o,encoder="cpu")
    dest=probe(result);assert dest.channels==2 and dest.sample_rate==48000 and abs(dest.duration-2)<.15
    assert hashlib.sha256(p.read_bytes()).hexdigest()==before
print("Synthetic stereo CPU video export and original checksum: PASS")
