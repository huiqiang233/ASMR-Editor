"""Create CPU and GPU-profile public portable archives from official local inputs.

Build only with a fresh workspace. This never distributes CTranslate2, FFmpeg or NVIDIA runtime binaries.
"""
from pathlib import Path
import argparse,csv,hashlib,base64,io,json,os,shutil,subprocess,sys,tempfile,zipfile
P=Path(__file__).resolve().parent; PROJECT=P.parent.parent
PY_HASH="b26ca4b4ee51e157836049934d2b8eabd55939be296f3130254251b6df96ec2f"
def digest(f):
    with f.open("rb") as s:return hashlib.file_digest(s,"sha256").hexdigest()
def extract(z,root):
    for i in z.infolist():
        if i.is_dir():continue
        n=Path(i.filename)
        if n.is_absolute() or ".." in n.parts or "\\" in i.filename or ":" in i.filename:raise ValueError("Unsafe ZIP path")
        out=root/n;out.parent.mkdir(parents=True,exist_ok=True)
        with z.open(i) as inp,out.open("wb") as dest:shutil.copyfileobj(inp,dest)
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--python-zip",type=Path,required=True);ap.add_argument("--wheels",type=Path,required=True);ap.add_argument("--go",required=True);ap.add_argument("--output",type=Path,required=True);args=ap.parse_args()
    if digest(args.python_zip)!=PY_HASH:raise ValueError("CPython archive SHA256 mismatch")
    args.output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output,prefix="staging-") as tmp:
        r=Path(tmp)/"ASMR-Editor-Portable-V1.4.0";r.mkdir()
        with zipfile.ZipFile(args.python_zip) as z:extract(z,r/"runtime")
        site=r/"runtime"/"Lib"/"site-packages"
        with (PROJECT/"licenses"/"DEPENDENCIES.tsv").open() as f:
            for row in csv.DictReader(f,delimiter="\t"):
                if row["Name"].lower() in ("ctranslate2","av"):continue
                wheel=args.wheels/row["Original wheel"]
                if digest(wheel)!=row["SHA256"]:raise ValueError("Wheel SHA256 mismatch: "+wheel.name)
                with zipfile.ZipFile(wheel) as z:
                    record=next(n for n in z.namelist() if n.endswith(".dist-info/RECORD"))
                    for n,claim,length in csv.reader(io.StringIO(z.read(record).decode())):
                        if claim:
                            b=z.read(n)
                            if claim!="sha256="+base64.urlsafe_b64encode(hashlib.sha256(b).digest()).decode().rstrip("=") or int(length)!=len(b):raise ValueError("Wheel record hash mismatch: "+n)
                    if any(".data/" in n for n in z.namelist()):raise ValueError("Unexpected wheel data directory")
                    extract(z,site)
        shutil.copytree(PROJECT/"licenses",r/"licenses")
        subprocess.run([sys.executable,str(P/"patch_fw.py"),str(site),str(r/"licenses"/"faster-whisper-portable.patch")],check=True)
        for n in ("editor.py","gui.py","runtime_support.py","gpu_check.py","README.md","TEST-RESULTS.txt","LICENSE","THIRD-PARTY-NOTICES.md","RELEASE-NOTES.md"):shutil.copy2(PROJECT/n,r/n)
        p=r/"editor.py";s=p.read_text();s=s.replace("    if cancel is None:\n        p=subprocess.run([str(x) for x in cmd],stdout=subprocess.PIPE,stderr=subprocess.PIPE)","    hidden={\"creationflags\":getattr(subprocess,\"CREATE_NO_WINDOW\",0)} if os.name==\"nt\" else {}\n    if cancel is None:\n        p=subprocess.run([str(x) for x in cmd],stdout=subprocess.PIPE,stderr=subprocess.PIPE,**hidden)",1).replace("with subprocess.Popen([str(x) for x in cmd],stdout=subprocess.PIPE,stderr=subprocess.PIPE) as p:","with subprocess.Popen([str(x) for x in cmd],stdout=subprocess.PIPE,stderr=subprocess.PIPE,**hidden) as p:",1);p.write_text(s)
        for n in ("portable_bootstrap.py","portable_check.py","diagnostic.bat","Install-Dependencies.bat","install_dependencies.py","runtime-manifest.json","README_PORTABLE.txt"):shutil.copy2(P/n,r/n)
        shutil.copy2(P/"launcher.go",r/"licenses"/"launcher.go")
        env=dict(os.environ,GOOS="windows",GOARCH="amd64",CGO_ENABLED="0",GOTOOLCHAIN="local")
        subprocess.run([args.go,"build","-trimpath","-buildvcs=false","-ldflags=-H=windowsgui -s -w","-o",str(r/"ASMREditor.exe"),str(P/"launcher.go")],env=env,check=True)
        assert not (site/"ctranslate2").exists() and not (site/"av").exists() and not (r/"bin").exists()
        for gpu in (False,True):
            (r/"portable-profile.json").write_text(json.dumps({"gpu":gpu})+"\n")
            profile="GPU-Setup" if gpu else "CPU"
            out=args.output/f"ASMR-Editor-Portable-V1.4.0-Public-{profile}.zip"
            with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED,compresslevel=1) as z:
                for f in sorted(r.rglob("*")):
                    if f.is_file():z.write(f,f.relative_to(r.parent).as_posix())
            with zipfile.ZipFile(out) as z:assert z.testzip() is None
            print(out.name,out.stat().st_size,digest(out),flush=True)
if __name__=="__main__":main()
