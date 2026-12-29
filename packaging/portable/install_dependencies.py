"""Explicit local-only installation of exact official dependencies omitted from public ZIP."""
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
from urllib.request import urlopen, Request
import argparse,csv,base64,hashlib,io,json,os,shutil,tempfile,zipfile
ROOT=Path(__file__).resolve().parent
MANIFEST=ROOT/"runtime-manifest.json"
PROFILE=ROOT/"portable-profile.json"
GPU_NAMES={"cublas64_12.dll","cublasLt64_12.dll","cudnn64_9.dll","cudnn_adv64_9.dll","cudnn_cnn64_9.dll","cudnn_engines_precompiled64_9.dll","cudnn_engines_runtime_compiled64_9.dll","cudnn_graph64_9.dll","cudnn_heuristic64_9.dll","cudnn_ops64_9.dll","cudart64_12.dll"}
def hashfile(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def safe(n):
    q=PurePosixPath(n)
    return not q.is_absolute() and ".." not in q.parts and "\\" not in n and ":" not in n
def verified(p,entry):
    return p.is_file() and p.stat().st_size==entry["bytes"] and hashfile(p)==entry["sha256"]
def download(entry,destination,offline=None):
    name=entry["filename"]
    if offline:
        src=offline/name
        if not verified(src,entry):raise RuntimeError("Offline archive missing or SHA256 mismatch: "+str(src))
        shutil.copyfile(src,destination);return
    if "url" in entry:url=entry["url"]
    else:
        meta_url="https://pypi.org/pypi/{}/{}/json".format(entry["project"],entry["version"])
        with urlopen(Request(meta_url,headers={"User-Agent":"ASMR-Editor/1.4.0"}),timeout=60) as response: metadata=json.load(response)
        matches=[x for x in metadata["urls"] if x["filename"]==name and x["digests"]["sha256"]==entry["sha256"]]
        if len(matches)!=1:raise RuntimeError("Pinned official wheel no longer available: "+name)
        url=matches[0]["url"]
    host=urlsplit(url)
    if host.scheme!="https" or host.hostname not in {"files.pythonhosted.org","github.com"}:raise RuntimeError("Unexpected package source: "+url)
    req=Request(url,headers={"User-Agent":"ASMR-Editor/1.4.0"})
    n=0;last=-1
    with urlopen(req,timeout=120) as response, destination.open("wb") as out:
        end=urlsplit(response.geturl())
        if end.scheme!="https" or end.hostname not in {"files.pythonhosted.org","github.com","release-assets.githubusercontent.com","objects.githubusercontent.com"}:raise RuntimeError("Unexpected official download redirect")
        while buf:=response.read(1024*1024):
            out.write(buf);n+=len(buf)
            if n>entry["bytes"]:raise RuntimeError("Download exceeds pinned size")
            pct=100*n//entry["bytes"]
            if pct//10!=last:print(f" {pct}%");last=pct//10
    if not verified(destination,entry):raise RuntimeError("Download size/SHA-256 mismatch: "+name)
def verify_record(z,n,expected):
    raw=z.read(n);h=base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
    claim,ln=expected
    if claim!="sha256="+h or int(ln)!=len(raw):raise RuntimeError("Invalid wheel RECORD: "+n)
def extract(entry,archive,stage):
    with zipfile.ZipFile(archive) as z:
        members=[i for i in z.infolist() if not i.is_dir()]
        if not all(safe(i.filename) for i in members):raise RuntimeError("Unsafe archive member")
        records={}
        if entry["kind"]!="ffmpeg":
            rec=next(i.filename for i in members if i.filename.endswith(".dist-info/RECORD"))
            records={n:(h,l) for n,h,l in csv.reader(io.StringIO(z.read(rec).decode()))}
        found=set()
        for i in members:
            n=i.filename;name=PurePosixPath(n).name;kind=entry["kind"]
            if kind=="ct2":
                if not (n.startswith("ctranslate2/") or n.startswith("ctranslate2-4.9.5.dist-info/")):continue
                path=stage/"runtime"/"Lib"/"site-packages"/n
            elif kind=="ffmpeg":
                parts=PurePosixPath(n).parts
                if len(parts)==3 and parts[1]=="bin":path=stage/"bin"/"ffmpeg"/name
                elif name.lower()=="license.txt":path=stage/"licenses"/"FFmpeg-downloaded-LICENSE.txt"
                else:continue
            elif kind=="gpu":
                if name in GPU_NAMES and n.startswith("nvidia/"):path=stage/"bin"/"cuda"/name;found.add(name)
                elif n.endswith(".dist-info/License.txt"):path=stage/"licenses"/"NVIDIA-downloaded"/(entry["project"]+"-LICENSE.txt")
                else:continue
            else:raise RuntimeError("Unknown dependency kind")
            if kind!="ffmpeg" and n in records and records[n][0]:
                # Stream the RECORD hash and copy once, avoiding large DLL buffering.
                h=hashlib.sha256();size=0;path.parent.mkdir(parents=True,exist_ok=True)
                with z.open(i) as inp,path.open("wb") as out:
                    while buf:=inp.read(2**20):h.update(buf);size+=len(buf);out.write(buf)
                claim,ln=records[n]
                if claim!="sha256="+base64.urlsafe_b64encode(h.digest()).decode().rstrip("=") or int(ln)!=size:raise RuntimeError("Wheel member SHA256 mismatch: "+n)
            else:
                path.parent.mkdir(parents=True,exist_ok=True)
                with z.open(i) as inp,path.open("wb") as out:shutil.copyfileobj(inp,out,2**20)
        if kind=="ct2":
            p=stage/"runtime"/"Lib"/"site-packages"/"ctranslate2"/"libiomp5md.dll"
            if hashfile(p)!="982233366b0afcda1e0f55a0b134097e35b779613f54ddb69e685e6cd06b755f":raise RuntimeError("Unexpected Intel runtime DLL")
        if kind=="ffmpeg" and not all((stage/"bin"/"ffmpeg"/f).is_file() for f in ("ffmpeg.exe","ffprobe.exe")):raise RuntimeError("FFmpeg files missing")
        return found
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--offline-dir",type=Path,help="Optional local directory containing exact official archives");args=parser.parse_args()
    if not (ROOT/"runtime"/"python.exe").is_file():raise RuntimeError("Run in extracted portable app directory.")
    profile=json.loads(PROFILE.read_text());gpu=bool(profile.get("gpu"))
    entries=[a for a in json.loads(MANIFEST.read_text()) if gpu or a["kind"]!="gpu"]
    ready=ROOT/"runtime-ready.json"
    if ready.is_file():
        print("Dependencies are already marked installed. To repair, remove only runtime-ready.json, then rerun.");return
    print("ASMR Editor: official local runtime installation")
    print("Files to download/verify (no files uploaded, no admin or global PATH changes):")
    for e in entries:print(" -",e["filename"],f'({e["bytes"]//1024**2} MiB)')
    print("Third-party terms: CTranslate2/Intel, FFmpeg GPL; NVIDIA CUDA/cuDNN if selected. See licenses/ and THIRD-PARTY-NOTICES.md.")
    print("By continuing you confirm the applicable third-party terms. Source files and existing media are never modified.")
    if input("Type YES to continue / 输入 YES 确认: ").strip()!="YES":print("Cancelled. No download performed.");return
    with tempfile.TemporaryDirectory(dir=ROOT,prefix=".dependency-install-") as tmp:
        tmp=Path(tmp);stage=tmp/"stage";stage.mkdir();found=set()
        for e in entries:
            print("Downloading and verifying:",e["filename"])
            target=tmp/e["filename"];download(e,target,args.offline_dir)
            found.update(extract(e,target,stage));target.unlink()
        if gpu and found!=GPU_NAMES:raise RuntimeError("GPU libraries incomplete")
        # Validate all files before promotion. Never overwrite user media or settings.
        for p in stage.rglob("*"):
            if not p.is_file():continue
            dest=ROOT/p.relative_to(stage)
            if dest.exists() and hashfile(dest)!=hashfile(p):raise RuntimeError("Conflicting file: "+str(dest.relative_to(ROOT))+"; move that dependency aside and retry.")
        for p in stage.rglob("*"):
            if not p.is_file():continue
            dest=ROOT/p.relative_to(stage)
            dest.parent.mkdir(parents=True,exist_ok=True)
            if not dest.exists():os.replace(p,dest)
        temp=ROOT/".runtime-ready.tmp";temp.write_text(json.dumps({"version":"V1.4.0","gpu":gpu}));os.replace(temp,ready)
    print("Dependencies installed. Double-click ASMREditor.exe.")
if __name__=="__main__":
    try:main()
    except Exception as e:raise SystemExit("Installation failed: "+str(e))
