"""ASMR replay speech cut: local detection, editable plan, safe export."""
from __future__ import annotations
import argparse, csv, dataclasses, json, math, os, shutil, subprocess, sys, sysconfig, tempfile, time, re, threading
from pathlib import Path
from fractions import Fraction
from runtime_support import APP_VERSION, device_label, hardware_names

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("HF_HOME", str(ROOT / "models" / "hub"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
# Native NVIDIA libraries are added only to this process, before importing CTranslate2.
# Keep add_dll_directory handles alive for delay-loaded cuBLAS and cuDNN.
_DLL_HANDLES=[]
def configure_cuda_dlls():
    if os.name != "nt":
        return []
    roots=[ROOT/"bin"/"cuda"]
    packages=Path(sysconfig.get_paths()["purelib"])/"nvidia"
    roots += [packages/name for name in ("cublas","cudnn","cuda_runtime")]
    dirs=[]
    for root in roots:
        if root.is_dir():
            for dll in root.rglob("*.dll"):
                parent=str(dll.parent.resolve())
                if parent not in dirs:
                    dirs.append(parent)
    for d in dirs:
        _DLL_HANDLES.append(os.add_dll_directory(d))
    if dirs:
        os.environ["PATH"]=os.pathsep.join(dirs+[os.environ.get("PATH","")])
    return dirs
CUDA_DLL_DIRS=configure_cuda_dlls()
RATE=16000
PRESETS={
    "conservative":(.67,.80,-.60,.65),
    "balanced":(.48,.69,-.95,.80),
    "strict":(.33,.55,-1.25,.90),
    "extreme":(.20,.40,-1.50,.96),
}
@dataclasses.dataclass
class Span:
    start: float
    end: float
    reason: str
    score: float = 0.
    cut: bool = True
@dataclasses.dataclass
class Media:
    duration: float
    sample_rate: int
    channels: int
    video: bool
    fps: float = 0.
    fps_expr: str = ""
    width: int = 0
    height: int = 0

def binpath(name):
    ext=".exe" if os.name=="nt" else ""
    for p in [ROOT/"bin"/(name+ext), ROOT/"bin"/"ffmpeg"/(name+ext)]:
        if p.is_file(): return str(p)
    v=shutil.which(name)
    if not v: raise RuntimeError(f"未找到 {name}。请参照 README 安装 FFmpeg，或放到 bin/。")
    return v

class AnalysisCancelled(Exception):
    """User-requested cancellation acknowledged by the analysis worker."""

def check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise AnalysisCancelled("已取消任务。")

def run(cmd,cancel=None):
    check_cancel(cancel)
    if cancel is None:
        p=subprocess.run([str(x) for x in cmd],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        if p.returncode: raise RuntimeError(p.stderr.decode("utf-8",errors="replace")[-3500:])
        return p.stdout
    # FFmpeg PCM extraction can be interrupted immediately, unlike a native model call.
    with subprocess.Popen([str(x) for x in cmd],stdout=subprocess.PIPE,stderr=subprocess.PIPE) as p:
        try:
            while True:
                check_cancel(cancel)
                try:
                    out,err=p.communicate(timeout=.25)
                    break
                except subprocess.TimeoutExpired:
                    pass
        except AnalysisCancelled:
            if p.poll() is None:
                try: p.terminate()
                except ProcessLookupError: pass
            try: p.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                p.kill(); p.communicate()
            raise
        check_cancel(cancel)
        if p.returncode:
            raise RuntimeError(err.decode("utf-8",errors="replace")[-3500:])
        return out

def source_path(path):
    p=Path(path).expanduser().resolve()
    if not p.is_file(): raise ValueError("请选择真实存在的本地文件（不支持链接）。")
    return p

def num(x,default=0.):
    try: 
        n=float(x)
        return n if math.isfinite(n) else default
    except (TypeError,ValueError): return default

def probe(path):
    p=source_path(path)
    data=json.loads(run([binpath("ffprobe"),"-v","error","-show_streams","-show_format","-of","json",p]))
    audio=next((s for s in data["streams"] if s["codec_type"]=="audio"),None)
    video=next((s for s in data["streams"] if s["codec_type"]=="video" and not s.get("disposition",{}).get("attached_pic")),None)
    if not audio: raise ValueError("文件中没有音频。")
    ch=int(audio["channels"])
    if ch not in (1,2): raise ValueError("V1 支持单声道、双声道；不自动降混多声道。")
    sr=int(audio["sample_rate"])
    fmt=data.get("format",{})
    duration=num(fmt.get("duration"))
    ad=num(audio.get("duration"))
    vd=num(video.get("duration")) if video else 0
    ds=[x for x in (duration,ad,vd) if x>0]
    if not ds: raise ValueError("无法确定时长，请先修复源文件。")
    duration=min(ds)
    if video:
        if abs(num(video.get("start_time"))-num(audio.get("start_time")))>0.15:
            raise ValueError("音视频起始偏移超过 150ms，V1 不自动处理，请先校正时间轴。")
        try: rate=Fraction(video.get("avg_frame_rate","0/0"))
        except (ValueError, ZeroDivisionError): rate=Fraction(30,1)
        if not 1<=float(rate)<=120: rate=Fraction(30,1)
        return Media(duration,sr,ch,True,float(rate),str(rate),int(video["width"]),int(video["height"]))
    return Media(duration,sr,ch,False)

def clip_spans(spans,duration):
    out=[]
    for s in spans:
        if not (math.isfinite(s.start) and math.isfinite(s.end)): continue
        a=max(0.,min(duration,s.start)); b=max(0.,min(duration,s.end))
        if b>a: out.append(dataclasses.replace(s,start=a,end=b))
    return out

def merge_spans(spans,duration,gap=0.0):
    out=[]
    for s in sorted(clip_spans(spans,duration),key=lambda x:x.start):
        if out and s.start <= out[-1].end+gap and s.cut==out[-1].cut:
            prev=out[-1]
            reasons=sorted(set(prev.reason.split(" + ")+s.reason.split(" + ")))
            out[-1]=Span(prev.start,max(prev.end,s.end)," + ".join(reasons),max(prev.score,s.score),s.cut)
        else: out.append(dataclasses.replace(s))
    return out

def normalize_spans(spans,duration):
    """Selected union has priority. Split only unselected intervals around it.
    Do not introduce any new selected time or remove any selected time.
    """
    selected=merge_spans([dataclasses.replace(s) for s in spans if s.cut],duration)
    uncertain=merge_spans([dataclasses.replace(s,cut=False) for s in spans if not s.cut],duration)
    remaining=[]; i=0
    for u in uncertain:
        pos=u.start
        while i<len(selected) and selected[i].end<=pos:i+=1
        j=i
        while j<len(selected) and selected[j].start<u.end:
            cut=selected[j]
            if cut.start>pos:
                remaining.append(dataclasses.replace(u,start=pos,end=min(u.end,cut.start)))
            pos=max(pos,cut.end)
            if pos>=u.end:break
            j+=1
        if pos<u.end:remaining.append(dataclasses.replace(u,start=pos,end=u.end))
        i=j
    return sorted(selected+remaining,key=lambda s:(s.start,not s.cut))

def select_all_suspects(spans,duration):
    """Select current candidates without new inference; return new objects."""
    return normalize_spans([dataclasses.replace(s,cut=True) for s in spans],duration)

def copy_spans(spans):
    return [dataclasses.replace(s) for s in spans]

def interval_match(spans,anchor,prefer_cut=None):
    """Map an old time interval to the best current row after normalization."""
    if not spans or anchor is None:return None
    center=(anchor.start+anchor.end)/2
    def rank(item):
        i,s=item
        overlap=max(0.,min(s.end,anchor.end)-max(s.start,anchor.start))
        distance=max(0.,s.start-anchor.end,anchor.start-s.end)
        match=int(prefer_cut is not None and s.cut==prefer_cut)
        return (overlap,-distance,match,-abs((s.start+s.end)/2-center),-i)
    return max(enumerate(spans),key=rank)[0]

_FILLER_PHRASES=("哈姆","嗯哼","姆姆","ハム","ふふ","ああ","うん","ええ","うーん","んー","mhm","mmhm","uhhuh")
_FILLER_CHARS=set("嗯啊唔哦呃额哈嘿哼唉呀诶欸喔姆咦噢呜哇呵咳んあぁえぇうぅおぉはふっー")
def linguistic_text(text):
    """Conservative lexical cue; not a language/speech classifier or certainty claim."""
    if not isinstance(text,str) or not text.strip():return False
    cleaned=text.casefold().strip()
    annotation=cleaned.strip("[]()（）【】 <>")
    if annotation in ("mouth sound","mouth sounds","breathing","breath","laugh","sigh","moan","murmur","口腔音","呼吸声","咂嘴","摩擦声","喘息","笑声","音效"):
        return False
    for phrase in _FILLER_PHRASES:cleaned=cleaned.replace(phrase," ")
    words=re.findall(r"[a-z]+",cleaned)
    for word in words:
        if word in ("ham","hum","humm","ahm","hmm") or re.fullmatch(r"(h+m+|m+|a+h*|u+h+|u+m+|e+r+|h+a+|o+h+|h+e+h+|h+u+h+)",word):continue
        if len(word)>1 or word=="i":return True
    # CJK/Kana/Hangul substantive characters unlike common isolated oral fillers;
    # other languages retain a conservative alphabetic cue.
    for c in cleaned:
        if c in _FILLER_CHARS:continue
        if c.isalpha() and not ("a"<=c<="z") and not ("A"<=c<="Z"):return True
    return any(c.isdigit() for c in cleaned)

def build_plan(vad,asr,duration,preset,pre,post,preserve_mouth=False):
    # Separate high-confidence cut decisions from the lower-confidence review list.
    # Overlap between ASR and VAD strengthens evidence; either detector is independent.
    hard,soft,_,_=PRESETS[preset]
    selected=[]; uncertain=[]
    for s in vad:
        corroborated=any(t.start<s.end+.12 and t.end>s.start-.12 and t.score>=soft for t in asr)
        mark=not preserve_mouth and (preset=="extreme" or s.score>=hard or corroborated)
        (selected if mark else uncertain).append(dataclasses.replace(s,cut=mark))
    for s in asr:
        mark=(s.reason.startswith("ASR语言/") and s.score>=soft) if preserve_mouth else (preset=="extreme" or s.score>=soft)
        (selected if mark else uncertain).append(dataclasses.replace(s,cut=mark))
    def pad(ss): return [dataclasses.replace(s,start=s.start-pre,end=s.end+post) for s in ss]
    kept=merge_spans(pad(selected),duration,.12)
    unsure=merge_spans(pad(uncertain),duration,.08)
    return normalize_spans(kept+unsure,duration)

def intervals(spans,media,min_keep=.10):
    epsilon=1e-7
    cut=merge_spans([s for s in spans if s.cut],media.duration)
    # Snap outward to frames so each video segment has a shared nominal audio/video duration.
    if media.video:
        f=media.fps
        d=math.floor(media.duration*f+epsilon)/f
        cut=merge_spans([dataclasses.replace(s,start=math.floor(s.start*f+epsilon)/f,end=math.ceil(s.end*f-epsilon)/f) for s in cut],d)
    else:
        d=math.floor(media.duration*media.sample_rate+epsilon)/media.sample_rate
        cut=merge_spans([dataclasses.replace(s,start=math.floor(s.start*media.sample_rate+epsilon)/media.sample_rate,end=math.ceil(s.end*media.sample_rate-epsilon)/media.sample_rate) for s in cut],d)
    keep=[]; pos=0.
    for s in cut:
        if s.start-pos>=min_keep: keep.append((pos,s.start))
        pos=max(pos,s.end)
    if d-pos>=min_keep: keep.append((pos,d))
    if not keep: raise ValueError("所选区间会删掉全部可保留内容。请调整或取消部分候选。")
    return keep

def resolve_model(size,offline=False):
    from faster_whisper.utils import download_model
    cache=str(ROOT/"models"/"whisper")
    try:
        return download_model(size,cache_dir=cache,local_files_only=True)
    except Exception:
        if offline: raise
        return download_model(size,cache_dir=cache)

def load_model(model_path,device):
    from faster_whisper import WhisperModel
    return WhisperModel(model_path,device=device,compute_type="float16" if device=="cuda" else "int8",
                        cpu_threads=min(8,os.cpu_count() or 4))

def error_reason(exc):
    return f"{type(exc).__name__}: {exc}"[:1600]

def detect(path,media,preset="balanced",size="small",device="auto",language=None,pre=.40,post=.25,progress=lambda x:None,cancel=None,timing=None,preserve_mouth=False):
    check_cancel(cancel)
    import numpy as np
    from faster_whisper.vad import get_speech_timestamps, VadOptions
    if preset not in PRESETS: raise ValueError("未知严格度")
    hard,soft,log_threshold,no_speech_max=PRESETS[preset]
    if not (0<=pre<=5 and 0<=post<=5): raise ValueError("前后缓冲须为 0–5 秒。")
    vad=[]; asr=[]
    with tempfile.TemporaryDirectory(prefix="asmr-analysis-") as tmp:
        raw=Path(tmp)/"audio.f32"
        progress("正在抽取分析音频（原音频保持不变）…")
        run([binpath("ffmpeg"),"-nostdin","-v","error","-y","-i",path,"-map","0:a:0","-vn","-ac",media.channels,
             "-ar",RATE,"-af","aresample=async=1:first_pts=0","-f","f32le",raw],cancel=cancel)
        count=raw.stat().st_size//(4*media.channels)
        if count==0: raise ValueError("抽取音频为空。")
        duration=min(media.duration,count/RATE)
        samples=np.memmap(raw,dtype="<f4",mode="r",shape=(count,media.channels))
        # independent ASR on every overlapping window and every actual channel: never hard-gate by VAD.
        try:
            check_cancel(cancel)
            progress("正在加载语音模型（首次可能需要下载；取消会等下载/模型调用返回）…")
            model_path=resolve_model(size)
            check_cancel(cancel)
            actual="cuda" if device=="auto" else device
            fallback_reason=None
            try:
                model=load_model(model_path,actual)
            except Exception as exc:
                check_cancel(cancel)
                if device!="auto": raise
                fallback_reason=error_reason(exc)
                progress(f"设备：{device_label('cpu')} int8（CUDA 初始化失败：{fallback_reason}）")
                actual="cpu"; model=load_model(model_path,actual)
            check_cancel(cancel)
            if not fallback_reason:
                reason=" · 自动选择" if device=="auto" else " · 手动选择"
                progress(f"设备：{device_label(actual)} {'float16' if actual=='cuda' else 'int8'}{reason}")
            win,step=25*RATE,20*RATE
            starts=list(range(0,min(count,int(duration*RATE)),step))
            for k,start in enumerate(starts):
                check_cancel(cancel)
                end=min(count,start+win)
                window_start=time.monotonic();window_device=actual
                for channel in range(media.channels):
                    check_cancel(cancel)
                    arr=np.array(samples[start:end,channel],dtype=np.float32,copy=True,order="C")
                    if arr.size<512: continue
                    channelname="左" if channel==0 and media.channels==2 else ("右" if media.channels==2 else "单")
                    # A low threshold supplies review candidates; higher thresholds auto-select via a second VAD call.
                    opts=VadOptions(threshold=max(.16,hard-.20),min_speech_duration_ms=110,min_silence_duration_ms=140,speech_pad_ms=0)
                    high=VadOptions(threshold=hard,min_speech_duration_ms=110,min_silence_duration_ms=140,speech_pad_ms=0)
                    for r in get_speech_timestamps(arr,opts):
                        vad.append(Span((start+r["start"])/RATE,(start+r["end"])/RATE,"VAD疑似/"+channelname,max(.05,hard-.15),False))
                    check_cancel(cancel)
                    for r in get_speech_timestamps(arr,high):
                        vad.append(Span((start+r["start"])/RATE,(start+r["end"])/RATE,"VAD明确/"+channelname,hard,True))
                    def scan(m):
                        check_cancel(cancel)
                        segments,_=m.transcribe(arr,language=language,beam_size=2,temperature=0.,
                          vad_filter=False,word_timestamps=True,condition_on_previous_text=False,
                          log_prob_threshold=None,no_speech_threshold=None,
                          compression_ratio_threshold=2.4)
                        values=[]
                        for segment in segments:
                            check_cancel(cancel)
                            values.append(segment)
                        check_cancel(cancel)
                        return values
                    try: segs=scan(model)
                    except AnalysisCancelled:
                        raise
                    except Exception as exc:
                        check_cancel(cancel)
                        if device!="auto" or actual!="cuda": raise
                        del model
                        fallback_reason=error_reason(exc)
                        progress(f"设备：{device_label('cpu')} int8（CUDA 推理失败：{fallback_reason}；重试当前窗口）")
                        actual="cpu"; model=load_model(model_path,actual)
                        check_cancel(cancel)
                        segs=scan(model)
                    for seg in segs:
                        check_cancel(cancel)
                        txt=seg.text.strip()
                        if not txt: continue
                        # Confidence is heuristic, not calibrated probability.
                        lg=float(seg.avg_logprob); ns=float(seg.no_speech_prob)
                        invalid=(not any(c.isalnum() for c in txt) or ns>.97 or lg<-2.2 or seg.compression_ratio>2.8)
                        if invalid:
                            if preserve_mouth and seg.end>seg.start:
                                asr.append(Span(start/RATE+seg.start,start/RATE+seg.end,"ASR非语言或弱文本待复核/"+channelname,soft-.01,False))
                            continue
                        confident=lg>=log_threshold and ns<=no_speech_max and seg.compression_ratio<=2.4
                        if preserve_mouth:
                            # Require stronger confidence and substantive linguistic text; keep every weaker candidate for review.
                            confident=(confident and lg>=-.95 and ns<=.75 and linguistic_text(txt))
                        words=[w for w in (seg.words or []) if w.word.strip() and any(c.isalnum() for c in w.word)]
                        if words:
                            for w in words:
                                p=float(w.probability)
                                supported=confident and p>=soft-.12
                                if preserve_mouth:supported=supported and p>=.60 and linguistic_text(w.word)
                                score=max(soft,.80) if supported else min(soft-.01,max(0.,p))
                                reason=("ASR语言/" if supported else "ASR口腔音或弱文本待复核/") if preserve_mouth else "ASR/"
                                # eliminate impossible zero durations rather than inventing long cuts
                                if w.end>w.start: asr.append(Span(start/RATE+w.start,start/RATE+w.end,reason+channelname,score,score>=soft))
                        elif seg.end>seg.start:
                            asr.append(Span(start/RATE+seg.start,start/RATE+seg.end,"ASR待复核/"+channelname,soft-.01,False))
                elapsed=time.monotonic()-window_start
                if timing is not None:
                    timing(k+1,len(starts),elapsed if window_device==actual else None,actual)
                progress(f"识别 {k+1}/{len(starts)} 窗口 · {min(duration,end/RATE):.1f}/{duration:.1f}s · {device_label(actual)}")
                check_cancel(cancel)
        finally:
            # Windows cannot remove temporary memory-mapped files that are open.
            del samples
    check_cancel(cancel)
    return build_plan(vad,asr,media.duration,preset,pre,post,preserve_mouth=preserve_mouth)

def file_identity(path):
    p=source_path(path); st=p.stat()
    return {"source":str(p),"size":st.st_size,"mtime_ns":st.st_mtime_ns}

def save_plan(path,source,media,spans):
    p=Path(path).resolve()
    if p==source_path(source) or (p.exists() and p.samefile(source_path(source))): raise ValueError("计划不能覆盖原文件。")
    obj={"version":1,"app_version":APP_VERSION,"source_identity":file_identity(source),"media":dataclasses.asdict(media),"spans":[dataclasses.asdict(s) for s in normalize_spans(spans,media.duration)]}
    p.write_text(json.dumps(obj,ensure_ascii=False,indent=2),encoding="utf-8")

def load_plan(path,source,duration=None):
    obj=json.loads(Path(path).read_text(encoding="utf-8"))
    if obj.get("version")!=1: raise ValueError("不支持此计划版本。")
    stored=obj["source_identity"]; actual=file_identity(source)
    if any(stored.get(k)!=actual[k] for k in ("size","mtime_ns")):
        raise ValueError("源文件与计划不符（大小/修改时间不同）。")
    return normalize_spans([Span(**s) for s in obj["spans"]],probe(source).duration if duration is None else duration)

NVENC_SETTINGS=["-c:v","h264_nvenc","-preset","p5","-tune","hq","-rc","vbr","-cq","19","-b:v","0","-pix_fmt","yuv420p"]

def probe_nvenc(ff):
    """Check actual hardware encoding, not just listing the codec. Generated black frames only."""
    kwargs={"stdout":subprocess.PIPE,"stderr":subprocess.PIPE,"timeout":15}
    if os.name=="nt":kwargs["creationflags"]=getattr(subprocess,"CREATE_NO_WINDOW",0)
    try:
        listed=subprocess.run([ff,"-hide_banner","-encoders"],**kwargs)
        if listed.returncode or b"h264_nvenc" not in listed.stdout:
            return False,"FFmpeg 未列出 h264_nvenc 视频编码器"
        result=subprocess.run([ff,"-nostdin","-hide_banner","-v","error","-f","lavfi","-i",
            "color=c=black:s=320x240:r=30:d=0.2","-an",*NVENC_SETTINGS,"-f","null","-"],**kwargs)
        if result.returncode:
            return False,result.stderr.decode("utf-8",errors="replace")[-1200:].strip() or f"FFmpeg 返回 {result.returncode}"
        return True,"生成测试画面实际 NVENC 编码通过"
    except (OSError,subprocess.SubprocessError) as exc:
        return False,error_reason(exc)

def run_export_progress(cmd,callback=None,cancel=None):
    """Read measured output time; monitor cancel even when FFmpeg emits no output."""
    check_cancel(cancel)
    if callback is None:
        run(cmd,cancel=cancel)
        return
    argv=[str(cmd[0]),"-progress","pipe:1","-nostats",*[str(x) for x in cmd[1:]]]
    kwargs={"stdout":subprocess.PIPE,"text":True,"encoding":"utf-8","errors":"replace"}
    if os.name=="nt":kwargs["creationflags"]=getattr(subprocess,"CREATE_NO_WINDOW",0)
    with tempfile.TemporaryFile() as log:
        with subprocess.Popen(argv,stderr=log,**kwargs) as proc:
            done=threading.Event()
            def watch_cancel():
                while not done.wait(.10):
                    if cancel is not None and cancel.is_set():
                        if proc.poll() is None:
                            try:proc.terminate()
                            except OSError:pass
                        try:proc.wait(timeout=3)
                        except subprocess.TimeoutExpired:
                            try:proc.kill()
                            except OSError:pass
                        return
            monitor=threading.Thread(target=watch_cancel,daemon=True) if cancel is not None else None
            if monitor:monitor.start()
            try:
                for line in proc.stdout:
                    check_cancel(cancel)
                    key,sep,value=line.strip().partition("=")
                    if not sep or key not in ("out_time_us","out_time_ms"):continue
                    try:position=max(0.,int(value)/1_000_000)
                    except ValueError:continue
                    callback(position)
                code=proc.wait()
                check_cancel(cancel)
            except BaseException:
                if proc.poll() is None:
                    try:proc.terminate()
                    except OSError:pass
                try:proc.wait(timeout=3)
                except subprocess.TimeoutExpired:proc.kill();proc.wait()
                raise
            finally:
                done.set()
                if monitor:monitor.join(timeout=4)
        if code:
            log.seek(0,os.SEEK_END);log.seek(max(0,log.tell()-3500))
            raise RuntimeError(log.read().decode("utf-8",errors="replace"))

def export_groups(keep,media,strategy="auto"):
    """Bound decoded spans and the audio-only split graph. Video uses a single select path."""
    if strategy not in ("auto","grouped","individual"):raise ValueError("未知导出处理策略")
    if strategy=="individual":return [[piece] for piece in keep]
    groups=[];current=[]
    for piece in keep:
        if not current:current=[piece];continue
        candidate=current+[piece]
        gap=piece[0]-current[-1][1]
        envelope=piece[1]-current[0][0]
        retained=sum(b-a for a,b in candidate)
        # At most six audio branches, 150s source extent, worst-case
        # 8 bytes per channel/sample budget ~384 MiB; no video split buffers.
        audio_bound=envelope*media.sample_rate*media.channels*8*len(candidate)
        if (gap<=10.0 and envelope<=150.0 and len(candidate)<=6
            and retained/envelope>=.66 and audio_bound<=384*1024**2):
            current=candidate
        else:groups.append(current);current=[piece]
    if current:groups.append(current)
    return groups

def encode_args(chosen):
    return NVENC_SETTINGS if chosen=="nvenc" else ["-c:v","libx264","-preset","fast","-crf","19","-pix_fmt","yuv420p"]

def grouped_command(ff,path,media,segments,piece,chosen,fade):
    """Single video decode path with CFR frame selection; sample-accurate audio cuts."""
    origin=segments[0][0]; extent=segments[-1][1]-origin
    total=sum(b-a for a,b in segments)
    fmt=lambda v:f"{v:.9f}"
    n=len(segments)
    if n<2:raise ValueError("分组需至少两个保留段")
    margin=max(.05,2/media.fps) if media.video else .05
    cmd=[ff,"-nostdin","-v","error","-y","-ss",fmt(origin),"-t",fmt(extent+margin),"-i",path]
    graph=[]
    if media.video:
        ranges=[]
        for a,b in segments:
            start=round((a-origin)*media.fps);count=round((b-a)*media.fps)
            if count<=0:raise ValueError("分组包含不足一帧的保留区间")
            ranges.append((start,start+count))
        end_frame=ranges[-1][1]
        expr="+".join(f"between(n,{a},{b-1})" for a,b in ranges)
        # Frame grid begins at the already snapped group start. A single select
        # preserves chronological order and never allocates one video path per cut.
        graph.append(f"[0:V:0]fps={media.fps_expr}:start_time=0,trim=end_frame={end_frame},select='{expr}',setpts=N/(({media.fps_expr})*TB),pad=ceil(iw/2)*2:ceil(ih/2)*2[vout]")
    sample_ranges=[]
    for a,b in segments:
        begin=round((a-origin)*media.sample_rate)
        length=round((b-a)*media.sample_rate)
        sample_ranges.append((begin,begin+length))
    end_sample=max(b for _,b in sample_ranges)
    graph.append(f"[0:a:0]aresample={media.sample_rate}:async=1:first_pts=0,apad,atrim=end_sample={end_sample},asplit={n}"+''.join(f"[src{i}]" for i in range(n)))
    for i,((a,b),(first,last)) in enumerate(zip(segments,sample_ranges)):
        length=b-a
        filt=[f"atrim=start_sample={first}:end_sample={last}","asetpts=PTS-STARTPTS"]
        fd=min(fade,length/3)
        if fd>0:
            if a>1e-5:filt.append(f"afade=t=in:st=0:d={fmt(fd)}")
            if b<media.duration-1e-5:filt.append(f"afade=t=out:st={fmt(length-fd)}:d={fmt(fd)}")
        graph.append(f"[src{i}]"+",".join(filt)+f"[a{i}]")
    graph.append(''.join(f"[a{i}]" for i in range(n))+f"concat=n={n}:v=0:a=1[aout]")
    cmd+=["-filter_complex",";".join(graph),"-t",fmt(total),"-map","[aout]","-ar",media.sample_rate,"-ac",media.channels]
    if media.video:cmd+=["-map","[vout]",*encode_args(chosen),"-c:a","pcm_s24le"]
    else:cmd+=["-vn","-c:a","pcm_s24le","-rf64","auto"]
    return cmd+[piece]

def publish_complete(src,dst):
    """Publish a completed file on the same volume without clobbering existing files."""
    if os.name=="nt":
        # Windows rename refuses existing destination. Same-volume temp directory.
        os.rename(src,dst)
    else:
        # Atomic hard link creation fails if destination exists; no partial file.
        os.link(src,dst)

def export(path,media,spans,output,fade=.025,progress=lambda x:None,encoder="auto",timing=None,strategy="auto",cancel=None):
    check_cancel(cancel)
    path=source_path(path); output=Path(output).expanduser().resolve()
    required=".mp4" if media.video else ".wav"
    if output.suffix.lower()!=required: raise ValueError(f"请输出为 {required}")
    report=output.with_suffix(".timeline.csv")
    if output==path or report==path or output.exists() or report.exists(): raise ValueError("目标已经存在或是源文件，请选择新的文件名。")
    if not 0<=fade<=1: raise ValueError("淡入淡出应在 0–1 秒内。")
    if encoder not in ("auto","cpu","nvenc"):raise ValueError("未知导出编码器")
    output.parent.mkdir(parents=True,exist_ok=True)
    spans=normalize_spans(spans,media.duration)
    keep=intervals(spans,media)
    expected=sum(b-a for a,b in keep)
    groups=export_groups(keep,media,strategy)
    ff=binpath("ffmpeg")
    fmt=lambda v:f"{v:.9f}"
    gpu_name=hardware_names().get("cuda","") if media.video and encoder!="cpu" else ""
    labels={"nvenc":"NVENC H.264"+(f" ({gpu_name})" if gpu_name else ""),"cpu":"CPU libx264 H.264","wav":"CPU PCM WAV"}
    actual="wav" if not media.video else "cpu"
    fallback=None
    if media.video and encoder!="cpu":
        progress("正在验证 NVENC（仅使用生成测试画面）…")
        ok,detail=probe_nvenc(ff)
        check_cancel(cancel)
        if ok:actual="nvenc"
        elif encoder=="nvenc":
            raise RuntimeError(f"显式 NVENC 不可用：{detail}。未回退 CPU，未创建成品。")
        else:fallback=f"NVENC 探测失败：{detail}"
    measured={}
    def notify(phase,position,chosen):
        if timing is not None:
            key=(phase,chosen)
            value=max(measured.get(key,0.),max(0.,min(expected,position)))
            measured[key]=value
            timing(phase,value,expected,labels[chosen])
    def execute(cmd,callback):
        check_cancel(cancel)
        if cancel is None:run_export_progress(cmd,callback)
        else:run_export_progress(cmd,callback,cancel=cancel)
        check_cancel(cancel)
    def attempt(d,chosen):
        d.mkdir()
        parts=[];base=0.;counter=0;finished=0
        notify("分段编码",0.,chosen)
        def one(a,b):
            nonlocal base,counter,finished
            length=b-a;counter+=1
            piece=d/f"part{counter:06d}.{'mkv' if media.video else 'wav'}"
            filt=["aresample=async=1:first_pts=0","apad",f"atrim=duration={fmt(length)}"]
            fd=min(fade,length/3)
            if fd>0:
                if a>1e-5:filt.append(f"afade=t=in:st=0:d={fmt(fd)}")
                if b<media.duration-1e-5:filt.append(f"afade=t=out:st={fmt(length-fd)}:d={fmt(fd)}")
            cmd=[ff,"-nostdin","-v","error","-y","-ss",fmt(a),"-i",path,"-t",fmt(length),"-map","0:a:0","-af",",".join(filt),"-ar",media.sample_rate,"-ac",media.channels]
            if media.video:
                vf=f"fps={media.fps_expr},pad=ceil(iw/2)*2:ceil(ih/2)*2"
                cmd+=["-map","0:V:0","-vf",vf,*encode_args(chosen),"-c:a","pcm_s24le"]
            else:cmd+=["-vn","-c:a","pcm_s24le","-rf64","auto"]
            progress(f"剪辑片段 {finished+1}/{len(keep)} · {labels[chosen]}（保留 {length:.2f}s）")
            cb=(lambda pos:notify("分段编码",base+min(length,pos),chosen)) if timing is not None else None
            execute(cmd+[piece],cb)
            parts.append((piece,length));base+=length;finished+=1
            notify("分段编码",base,chosen)
        for idx,group in enumerate(groups):
            check_cancel(cancel)
            if len(group)==1:
                one(*group[0]);continue
            total=sum(b-a for a,b in group);counter+=1
            piece=d/f"group{counter:06d}.{'mkv' if media.video else 'wav'}"
            progress(f"分组 {idx+1}/{len(groups)} · {len(group)} 段（原片段 {finished+1}–{finished+len(group)}/{len(keep)}） · {labels[chosen]}（保留 {total:.2f}s）")
            try:
                cmd=grouped_command(ff,path,media,group,piece,chosen,fade)
                cb=(lambda pos:notify("分段编码",base+min(total,pos),chosen)) if timing is not None else None
                execute(cmd,cb)
                # Validate grouped result before concat, so a failed group can be
                # replaced by legacy pieces without wasting all prior groups.
                test=probe(piece)
                tol=max(.08,2/media.fps if media.video else .02)
                if abs(test.duration-total)>tol or test.channels!=media.channels or test.sample_rate!=media.sample_rate or test.video!=media.video:
                    raise RuntimeError(f"分组时长/声道验收失败（{test.duration:.3f}s，预期 {total:.3f}s）")
            except AnalysisCancelled:
                raise
            except Exception as exc:
                check_cancel(cancel)
                piece.unlink(missing_ok=True)
                progress(f"分组 {idx+1} 失败，当前组从头按原逐段重试：{error_reason(exc)}")
                # Restore actual completed time; ETA resets on a genuine rewind.
                measured[("分段编码",chosen)]=base
                notify("分段编码",base,chosen)
                for a,b in group:one(a,b)
            else:
                parts.append((piece,total));base+=total;finished+=len(group)
                notify("分段编码",base,chosen)
        concat=d/"concat.txt"
        concat.write_text("ffconcat version 1.0\n"+"".join(f"file '{p.name}'\nduration {fmt(n)}\n" for p,n in parts),encoding="ascii")
        result=d/("result"+required)
        cmd=[ff,"-nostdin","-v","error","-y","-f","concat","-safe","1","-i",concat]
        if media.video:cmd+=["-map","0:v:0","-map","0:a:0","-c:v","copy","-c:a","aac","-b:a","320k","-movflags","+faststart"]
        else:cmd+=["-map","0:a:0","-c:a","pcm_s24le","-rf64","auto"]
        progress("正在合并片段并编码音频；完成后验证输出…")
        notify("最终合并",0.,chosen)
        cb=(lambda pos:notify("最终合并",pos,chosen)) if timing is not None else None
        execute(cmd+[result],cb)
        notify("最终合并",expected,chosen)
        check_cancel(cancel)
        checked=probe(result)
        tolerance=max(.15,2/media.fps if media.video else .02)
        if abs(checked.duration-expected)>tolerance:
            raise RuntimeError(f"验收失败：输出 {checked.duration:.3f}s，预期 {expected:.3f}s。未保存异常成品。")
        if checked.channels!=media.channels or checked.sample_rate!=media.sample_rate or checked.video!=media.video:
            raise RuntimeError("验收失败：输出音频声道/采样率或视频流异常。")
        if media.video:
            streams=json.loads(run([binpath("ffprobe"),"-v","error","-show_streams","-of","json",result]))["streams"]
            durations=[num(q.get("duration")) for q in streams if q.get("codec_type") in ("video","audio")]
            if len(durations)!=2 or min(durations)<=0 or max(durations)-min(durations)>tolerance:
                raise RuntimeError("验收失败：输出音视频轨时长不一致。")
        check_cancel(cancel)
        return result
    with tempfile.TemporaryDirectory(prefix=".asmr-export-",dir=output.parent) as tmp:
        d=Path(tmp)
        progress("导出编码器："+labels[actual]+(f"（{fallback}，自动回退）" if fallback else ""))
        progress(f"导出策略：{'传统逐段' if len(groups)==len(keep) else '小间隔分组'} · {len(keep)} 保留段 / {len(groups)} 批次")
        try:
            result=attempt(d/"attempt",actual)
        except AnalysisCancelled:
            raise
        except Exception as exc:
            check_cancel(cancel)
            if actual!="nvenc" or encoder!="auto":raise
            # Discard every intermediate NVENC segment before restarting with one codec;
            # never concatenate mixed encoders, never write an incomplete user output.
            shutil.rmtree(d/"attempt")
            actual="cpu"
            progress(f"导出编码器：{labels[actual]}（NVENC 导出失败：{error_reason(exc)}；清理中间文件并从头重试）")
            result=attempt(d/"attempt-cpu",actual)
        progress("成品音画、采样率和声道验证通过，正在写入新文件…")
        r=d/"timeline.csv"
        with r.open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.writer(f);w.writerow(["类型","原起点秒","原终点秒","输出起点秒","输出终点秒","说明"])
            t=0.
            for a,b in keep:
                w.writerow(["保留",f"{a:.6f}",f"{b:.6f}",f"{t:.6f}",f"{t+b-a:.6f}","边缘短淡化（不重叠）"])
                t+=b-a
            for s in spans:
                if s.cut:w.writerow(["选择剪除",f"{s.start:.6f}",f"{s.end:.6f}","","",s.reason])
        # Check cancellation before publishing complete files. Publication is a
        # short same-volume atomic operation, not an interruptible file copy.
        check_cancel(cancel)
        created=[]
        try:
            for dest,srcpath in ((output,result),(report,r)):
                publish_complete(srcpath,dest)
                created.append(dest)
        except BaseException:
            for f in created:f.unlink(missing_ok=True)
            raise
    return expected,output,report

def main():
    ap=argparse.ArgumentParser(description=f"Local ASMR speech-cut editor {APP_VERSION}")
    ap.add_argument("--version",action="version",version=APP_VERSION)
    sub=ap.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("analyze"); a.add_argument("source"); a.add_argument("plan")
    a.add_argument("--preset",choices=PRESETS,default="balanced"); a.add_argument("--model",choices=["tiny","base","small","medium","large-v3","turbo"],default="small")
    a.add_argument("--device",choices=["auto","cpu","cuda"],default="auto")
    a.add_argument("--language",default=None); a.add_argument("--pre",type=float,default=.40); a.add_argument("--post",type=float,default=.25); a.add_argument("--preserve-mouth",action="store_true")
    e=sub.add_parser("export"); e.add_argument("source"); e.add_argument("plan"); e.add_argument("output"); e.add_argument("--fade",type=float,default=.025); e.add_argument("--encoder",choices=["auto","cpu","nvenc"],default="auto"); e.add_argument("--strategy",choices=["auto","grouped","individual"],default="auto")
    b=sub.add_parser("batch"); b.add_argument("output_dir"); b.add_argument("sources",nargs="+")
    b.add_argument("--preset",choices=PRESETS,default="balanced"); b.add_argument("--model",choices=["tiny","base","small","medium","large-v3","turbo"],default="small")
    b.add_argument("--device",choices=["auto","cpu","cuda"],default="auto"); b.add_argument("--language",default=None)
    b.add_argument("--pre",type=float,default=.40); b.add_argument("--post",type=float,default=.25); b.add_argument("--fade",type=float,default=.025); b.add_argument("--encoder",choices=["auto","cpu","nvenc"],default="auto"); b.add_argument("--strategy",choices=["auto","grouped","individual"],default="auto"); b.add_argument("--preserve-mouth",action="store_true")
    b.add_argument("--apply",action="store_true",help="直接自动剪辑各文件的选中候选（不人工复核）")
    g=sub.add_parser("gui")
    x=ap.parse_args()
    if x.cmd=="gui":
        from gui import launch
        launch(); return
    if x.cmd=="batch":
        outdir=Path(x.output_dir).resolve();outdir.mkdir(parents=True,exist_ok=True); failures=0
        for raw in x.sources:
            try:
                p=source_path(raw); m=probe(p)
                plan=outdir/(p.name+".plan.json"); out=outdir/(p.stem+"_no_talking"+(".mp4" if m.video else ".wav"))
                if plan.exists() or (x.apply and (out.exists() or out.with_suffix(".timeline.csv").exists())):raise ValueError("已有同名计划或输出，请选择新的输出目录。")
                print(f"正在处理：{p.name}")
                spans=detect(p,m,x.preset,x.model,x.device,x.language,x.pre,x.post,print,preserve_mouth=x.preserve_mouth)
                save_plan(plan,p,m,spans)
                if x.apply: print(export(p,m,spans,out,x.fade,print,encoder=x.encoder,strategy=x.strategy))
            except Exception as exc:
                failures+=1; print(f"失败：{raw}: {exc}",file=sys.stderr)
        if failures:raise SystemExit(1)
        return
    p=source_path(x.source); m=probe(p)
    if x.cmd=="analyze":
        spans=detect(p,m,x.preset,x.model,x.device,x.language,x.pre,x.post,print,preserve_mouth=x.preserve_mouth)
        save_plan(x.plan,p,m,spans); print(f"{len(spans)} 候选；{sum(s.cut for s in spans)} 已选择剪除")
    else: print(export(p,m,load_plan(x.plan,p),x.output,x.fade,print,encoder=x.encoder,strategy=x.strategy))
if __name__=="__main__": main()
