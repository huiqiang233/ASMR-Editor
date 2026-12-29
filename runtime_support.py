"""Local app settings, hardware labels and progress estimates. No media paths stored."""
from __future__ import annotations
import datetime as dt
import csv
import ctypes
import functools
import json
import math
import os
import platform
import re
import shutil
import subprocess
import tempfile
import time
from collections import deque
from pathlib import Path

ROOT=Path(__file__).resolve().parent
APP_VERSION="V1.4.0"
MODELS=("tiny","base","small","medium","large-v3","turbo")
PRESET_LABELS={"conservative":"conservative 保守","balanced":"balanced 均衡","strict":"strict 严格","extreme":"extreme 极严格"}
LANGUAGES=("auto","zh","ja","en","ko")
DEVICES=("auto","cpu","cuda")
EXPORT_STRATEGY_LABELS={"auto":"auto（安全分组）","grouped":"分组（有界小间隔）","individual":"传统逐段（兼容 / 对比）"}
EXPORT_ENCODER_LABELS={"auto":"auto（优先 NVENC，失败用 CPU）","cpu":"CPU · H.264 (libx264)","nvenc":"NVIDIA NVENC · H.264"}
DEFAULT_SETTINGS={"model":"small","preset":"balanced","device":"auto","language":"auto","pre":.40,"post":.25,"fade":.025,"export_encoder":"auto","export_strategy":"auto","preserve_mouth":False}
SETTINGS_PATH=ROOT/"settings.json"

def validated_settings(values, fallback=None):
    values=values if isinstance(values,dict) else {}
    baseline=dict(DEFAULT_SETTINGS)
    if fallback is not None:
        baseline=validated_settings(fallback)
    choices={"model":MODELS,"preset":tuple(PRESET_LABELS),"device":DEVICES,"language":LANGUAGES,"export_encoder":tuple(EXPORT_ENCODER_LABELS),"export_strategy":tuple(EXPORT_STRATEGY_LABELS)}
    for key,allowed in choices.items():
        val=values.get(key)
        if isinstance(val,str) and val in allowed:baseline[key]=val
    mouth=values.get("preserve_mouth")
    if isinstance(mouth,bool):baseline["preserve_mouth"]=mouth
    for key,limit in (("pre",5),("post",5),("fade",1)):
        val=values.get(key)
        if isinstance(val,bool):continue
        try:
            n=float(val)
            if math.isfinite(n) and 0<=n<=limit:baseline[key]=n
        except (ValueError,TypeError,OverflowError):pass
    return baseline

def load_settings(path=SETTINGS_PATH):
    try:
        obj=json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError,ValueError,UnicodeError):
        return dict(DEFAULT_SETTINGS)
    return validated_settings(obj)

def save_settings(values,path=SETTINGS_PATH):
    path=Path(path)
    clean=validated_settings(values)
    tmp=None
    try:
        # Same-directory temp file and atomic replace: interruption preserves previous valid JSON.
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",dir=path.parent,prefix=".settings-",suffix=".tmp",delete=False) as f:
            tmp=Path(f.name)
            json.dump(clean,f,ensure_ascii=False,indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    return clean

def clean_hardware_name(name):
    if not isinstance(name,str):return ""
    name=re.sub(r"\((R|TM)\)", "",name,flags=re.I)
    name=re.sub(r"\s+"," ",name).strip()
    # Hardware labels are displayed in the UI; avoid unusual/overlong strings.
    return name[:95] if name and not any(ord(c)<32 for c in name) else ""

def _cpu_name():
    if os.name=="nt":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",0,winreg.KEY_READ) as key:
                name,_=winreg.QueryValueEx(key,"ProcessorNameString")
            if clean_hardware_name(name):return clean_hardware_name(name)
        except (OSError,ImportError,AttributeError):pass
    return clean_hardware_name(platform.processor())

def _nvidia_smi_path():
    path=shutil.which("nvidia-smi")
    if not path and os.name=="nt":
        for base in (Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32",
                     Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"NVIDIA Corporation"/"NVSMI"):
            p=base/"nvidia-smi.exe"
            if p.is_file():
                path=str(p);break
    return path

def _gpu_name():
    path=_nvidia_smi_path()
    if not path:return ""
    try:
        kwargs={"capture_output":True,"text":True,"encoding":"utf-8","errors":"replace","timeout":2.0}
        if os.name=="nt":kwargs["creationflags"]=getattr(subprocess,"CREATE_NO_WINDOW",0)
        r=subprocess.run([path,"--query-gpu=name","--format=csv,noheader,nounits"],**kwargs)
        if r.returncode:return ""
        names=[clean_hardware_name(line) for line in r.stdout.splitlines() if clean_hardware_name(line)]
        return (names[0] + (f"（共{len(names)}张）" if len(names)>1 else "")) if names else ""
    except (OSError,subprocess.SubprocessError,ValueError):
        return ""

@functools.lru_cache(maxsize=1)
def hardware_names():
    try:cpu=_cpu_name()
    except Exception:cpu=""
    try:gpu=_gpu_name()
    except Exception:gpu=""
    return {"cpu":cpu or "", "cuda":gpu or ""}

def device_labels(names=None):
    names=hardware_names() if names is None else names
    return {"auto":"auto（优先 CUDA，失败转 CPU）",
            "cpu":"CPU"+(f" ({names.get('cpu')})" if names.get("cpu") else ""),
            "cuda":"CUDA"+(f" ({names.get('cuda')})" if names.get("cuda") else "")}

def device_label(device,names=None):
    return device_labels(names).get(device,device)

def _system_ram():
    """Total and currently available physical GiB, no file/content inspection."""
    if os.name=="nt":
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_=[("dwLength",ctypes.c_ulong),("dwMemoryLoad",ctypes.c_ulong),
                       ("ullTotalPhys",ctypes.c_ulonglong),("ullAvailPhys",ctypes.c_ulonglong),
                       ("ullTotalPageFile",ctypes.c_ulonglong),("ullAvailPageFile",ctypes.c_ulonglong),
                       ("ullTotalVirtual",ctypes.c_ulonglong),("ullAvailVirtual",ctypes.c_ulonglong),
                       ("ullAvailExtendedVirtual",ctypes.c_ulonglong)]
        try:
            status=MEMORYSTATUSEX();status.dwLength=ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return status.ullTotalPhys/1024**3,status.ullAvailPhys/1024**3
        except (AttributeError,OSError,ValueError):pass
    else:
        try:
            page=os.sysconf("SC_PAGE_SIZE")
            return page*os.sysconf("SC_PHYS_PAGES")/1024**3,page*os.sysconf("SC_AVPHYS_PAGES")/1024**3
        except (OSError,ValueError,AttributeError):pass
    return None,None

def _parse_gpus(text):
    gpus=[]
    for row in csv.reader(text.splitlines(),skipinitialspace=True):
        if len(row)!=5:continue
        index,uuid,name,total,free=[x.strip() for x in row]
        def mem(x):
            try:
                n=float(x)
                return n/1024 if math.isfinite(n) and n>=0 else None
            except ValueError:return None
        if clean_hardware_name(name):
            gpus.append({"index":index,"uuid":uuid,"name":clean_hardware_name(name),"vram":mem(total),"free":mem(free)})
    return gpus

def _gpu_memory_info():
    path=_nvidia_smi_path()
    if not path:return []
    try:
        kwargs={"capture_output":True,"text":True,"encoding":"utf-8","errors":"replace","timeout":2.0}
        if os.name=="nt":kwargs["creationflags"]=getattr(subprocess,"CREATE_NO_WINDOW",0)
        r=subprocess.run([path,"--query-gpu=index,uuid,name,memory.total,memory.free","--format=csv,noheader,nounits"],**kwargs)
        return _parse_gpus(r.stdout) if r.returncode==0 else []
    except (OSError,subprocess.SubprocessError,ValueError):return []

def recommendation_hardware():
    try:cpu=_cpu_name()
    except Exception:cpu=""
    try:total,available=_system_ram()
    except Exception:total=available=None
    try:gpus=_gpu_memory_info()
    except Exception:gpus=[]
    return {"cpu":cpu,"ram":total,"available_ram":available,"gpus":gpus,
            "visible":os.environ.get("CUDA_VISIBLE_DEVICES")}

def _recommendation_gpu(gpus,visible):
    """The app uses CUDA visible device 0; resolve explicit masks, conservatively handle multiple cards."""
    if visible is not None:
        token=str(visible).split(",")[0].strip()
        if not token or token=="-1":return None,"CUDA_VISIBLE_DEVICES 禁用 GPU"
        matches=[g for g in gpus if token==str(g.get("index")) or str(g.get("uuid","")).startswith(token) and token.startswith("GPU-")]
        if len(matches)==1:return matches[0],"对应 CUDA_VISIBLE_DEVICES 第一设备"
        return None,"未能匹配 CUDA_VISIBLE_DEVICES"
    if not gpus:return None,"未探测到 NVIDIA GPU 显存"
    if len(gpus)==1:return gpus[0],"检测到单张 NVIDIA GPU"
    # CUDA device ordering and nvidia-smi indices can differ; do not choose an
    # optimistic larger card when the actual default device is not confirmed.
    known=[g for g in gpus if g.get("vram") is not None]
    if len(known)!=len(gpus):return None,"多卡且部分显存未知，无法安全假定默认设备"
    return min(known,key=lambda g:g["vram"]),"多卡默认设备未确认，按最小显存保守建议"

def recommend_model(current_device="auto",hardware=None):
    """Heuristic model guidance only; never download or start model inference."""
    info=recommendation_hardware() if hardware is None else hardware
    cpu=info.get("cpu") or "CPU"
    ram=info.get("ram");available=info.get("available_ram")
    gpu,gpu_note=_recommendation_gpu(info.get("gpus") or [],info.get("visible"))
    vram=gpu.get("vram") if gpu else None
    hardware_text=f"{cpu} · 内存 "+(f"{ram:.1f} GiB" if ram is not None else "未知")
    if gpu:
        hardware_text+=f" · {gpu['name']} 显存 "+(f"{vram:.1f} GiB" if vram is not None else "未知")
    else:hardware_text+=" · GPU 未确认"
    use_gpu=current_device in ("auto","cuda") and vram is not None and vram>=2.0
    note=""
    if use_gpu:
        device="cuda" if current_device=="cuda" else "auto"
        if vram>=10:
            model,alt,reason="large-v3","turbo","显存留有较好的大模型空间，优先尝试完整 large-v3 的识别质量；turbo 更偏速度。"
        elif vram>=6:
            model,alt,reason="medium","small","中档显存，优先给模型和其他程序留出余量；small 可更快。"
        elif vram>=4:
            model,alt,reason="small","base","中小显存，small 权衡识别与内存；base 更轻。"
        else:
            model,alt,reason="base","tiny","显存较少，先用轻量模型试短素材。"
        note=gpu_note+"。实际 CUDA 库/驱动仍以程序检测为准，自动模式可回退 CPU。"
        free=gpu.get("free")
        if free is not None and free < vram*.55:
            note+=f" 当前空闲显存约 {free:.1f} GiB，建议关闭其他 GPU 程序或先用较小模型。"
    else:
        device="cpu"
        if ram is None:
            model,alt,reason="base","tiny","内存信息未知，先保守选择轻量模型。"
        elif ram>=24 and (available is None or available>=12):
            model,alt,reason="small","medium","CPU 模式优先 small 兼顾时间；若愿意等待且内存充裕可试 medium。"
        elif ram>=8 and (available is None or available>=4):
            model,alt,reason="small","base","普通内存配置用 small 起步，较慢时切 base。"
        elif ram>=4 and (available is None or available>=2):
            model,alt,reason="base","tiny","可用内存有限，先用 base；tiny 更轻但识别可能变弱。"
        else:
            model,alt,reason="tiny","base","内存或空闲内存紧张，只推荐最轻量模型试运行。"
        note="已尊重你手动选择的 CPU；不擅自切换 GPU。" if current_device=="cpu" else gpu_note+("，显存不足以放心优先 CUDA；建议 CPU。" if vram is not None else "，推荐先 CPU；GPU 驱动/显存信息恢复后可重新推荐。")
        if available is not None:note+=f" 当前可用内存约 {available:.1f} GiB。"
    return {"model":model,"device":device,"alternative":alt,"hardware":hardware_text,"reason":reason,"note":note,
            "disclaimer":"仅按硬件的保守经验建议，不是精确显存需求或速度/ASMR 准确率保证；先试短素材。"}

def model_labels(recommendation):
    """Explicit stable model-ID mapping (annotation is presentation only)."""
    best=recommendation.get("model") if isinstance(recommendation,dict) else None
    if best not in MODELS:best="base"
    return {model:model+("（推荐）" if model==best else "") for model in MODELS}

def time_text(seconds):
    n=max(0,int(math.ceil(seconds)))
    h,n=divmod(n,3600);m,s=divmod(n,60)
    return (f"{h}小时{m:02d}分{s:02d}秒" if h else f"{m}分{s:02d}秒" if m else f"{s}秒")

class WindowETA:
    """Estimate from completed full windows on the same backend, not download/decode time."""
    def __init__(self,history=8):
        self.samples=deque(maxlen=history)
        self.device=None
        self.completed=0
        self.total=0
        self.last=None
    def reset(self):
        self.samples.clear();self.device=None;self.completed=0;self.total=0;self.last=None
    def observe(self,completed,total,seconds,device,now=None):
        if self.device!=device:
            self.samples.clear();self.device=device
        self.completed=completed;self.total=total
        self.last=time.monotonic() if now is None else now
        if seconds is not None and math.isfinite(seconds) and seconds>0:
            self.samples.append(seconds)
    def label(self,now=None,wall=None):
        if self.total and self.completed>=self.total:return "预计剩余：0秒 · 识别完成"
        if not self.samples or self.last is None:return "预计剩余：等待首个完整识别窗口完成"
        now=time.monotonic() if now is None else now
        wall=time.time() if wall is None else wall
        avg=sum(self.samples)/len(self.samples)
        elapsed=max(0.,now-self.last)
        windows=max(0,self.total-self.completed)
        if elapsed>=avg:
            # Do not promise zero while a slow native call is still running.
            return f"预计剩余：当前窗口超过估计，完成后更新（还剩 {windows} 窗口）"
        remaining=max(1.,windows*avg-elapsed)
        finish=dt.datetime.fromtimestamp(wall+remaining)
        today=dt.datetime.fromtimestamp(wall).date()
        fmt="%H:%M:%S" if finish.date()==today else "%m-%d %H:%M:%S"
        return f"预计剩余：{time_text(remaining)} · 预计完成：{finish.strftime(fmt)}（基于近 {len(self.samples)} 个窗口）"

class ExportETA:
    """Measured output-media seconds per real time per stage, not segment count."""
    def __init__(self,history=12):
        self.samples=deque(maxlen=history)
        self.reset()
    def reset(self):
        self.samples.clear();self.phase=None;self.encoder=None;self.done=0.;self.total=0.;self.last=None
    def observe(self,phase,done,total,encoder,now=None):
        now=time.monotonic() if now is None else now
        if not all(math.isfinite(x) for x in (done,total)) or total<=0:return
        done=max(0.,min(total,done))
        if self.phase!=phase or self.encoder!=encoder or done < self.done-1e-6:
            self.samples.clear();self.phase=phase;self.encoder=encoder;self.last=now;self.done=done
        elif self.last is None:
            self.last=now;self.done=done
        elif done>self.done and now>self.last:
            self.samples.append((done-self.done,now-self.last))
            self.done=done;self.last=now
        self.total=total
    def label(self,now=None,wall=None):
        if not self.phase or not self.total:return "导出预计：等待编码器检测及首个实际进度"
        stage_note="（不含后续合并）" if self.phase=="分段编码" else ""
        percent=min(100.,100*self.done/self.total)
        prefix=f"{self.phase} {percent:.1f}% · {self.encoder}"
        if self.done>=self.total-1e-6:return prefix+" · 正在结束当前阶段，尚未写入最终成品"
        if not self.samples or self.last is None:return prefix+" · 等待实际速度"
        now=time.monotonic() if now is None else now;wall=time.time() if wall is None else wall
        rate=sum(q[0] for q in self.samples)/sum(q[1] for q in self.samples)
        elapsed=max(0.,now-self.last)
        remaining=(self.total-self.done)/rate-elapsed
        if remaining<=0:return prefix+" · 当前进度较预期慢，等待下一次 FFmpeg 更新"
        end=dt.datetime.fromtimestamp(wall+remaining)
        fmt="%H:%M:%S" if end.date()==dt.datetime.fromtimestamp(wall).date() else "%m-%d %H:%M:%S"
        return prefix+f" · 当前阶段预计剩余 {time_text(remaining)}，预计 {end.strftime(fmt)} 完成{stage_note}"
