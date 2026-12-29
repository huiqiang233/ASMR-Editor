"""Synthetic A/B for grouping, optional CPU or NVENC; no user source files."""
import argparse,hashlib,json,tempfile,time
from pathlib import Path
from editor import binpath,run,probe,Span,intervals,export_groups,export
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--encoder",choices=["cpu","nvenc"],default="cpu")
    ap.add_argument("--width",type=int,default=960);ap.add_argument("--height",type=int,default=540)
    ap.add_argument("--pairs",type=int,default=30);ap.add_argument("--temp-parent",default=None)
    x=ap.parse_args()
    ff=binpath("ffmpeg");fp=binpath("ffprobe")
    # Each 2s block keeps 1.3..1.8 seconds; variable short cut gaps exercise grouping.
    duration=2*x.pairs
    with tempfile.TemporaryDirectory(prefix="asmr-v130-benchmark-",dir=x.temp_parent) as tmp:
        d=Path(tmp);p=d/"synthetic.mp4"
        run([ff,"-v","error","-y","-f","lavfi","-i",f"testsrc2=size={x.width}x{x.height}:rate=30:duration={duration}","-f","lavfi","-i",f"sine=frequency=431:sample_rate=48000:duration={duration}","-f","lavfi","-i",f"sine=frequency=719:sample_rate=48000:duration={duration}","-filter_complex","[1:a][2:a]amerge=inputs=2[a]","-map","0:v","-map","[a]","-c:v","libx264","-preset","ultrafast","-c:a","aac","-shortest",p])
        m=probe(p);cuts=[Span(2*i+1.3+(i%3)*.2,2*i+2,"cut") for i in range(x.pairs)]
        kept=intervals(cuts,m);expected=sum(b-a for a,b in kept)
        print("Source",duration,"s",x.width,x.height,"retained",expected,"s",len(kept),"pieces",len(export_groups(kept,m)),"groups",flush=True)
        sha=hashlib.sha256(p.read_bytes()).hexdigest()
        results={}
        for strategy in ("individual","auto"):
            out=d/(strategy+".mp4")
            msgs=[]
            t=time.perf_counter();length,_,report=export(p,m,cuts,out,encoder=x.encoder,strategy=strategy,progress=msgs.append)
            elapsed=time.perf_counter()-t
            streams=json.loads(run([fp,"-v","error","-show_streams","-of","json",out]))["streams"]
            v=next(q for q in streams if q["codec_type"]=="video")
            a=next(q for q in streams if q["codec_type"]=="audio")
            frames=int(v["nb_frames"]);outm=probe(out)
            assert frames==round(expected*30) and abs(float(v["duration"])-float(a["duration"]))<.1
            assert outm.sample_rate==48000 and outm.channels==2 and abs(length-expected)<.001
            assert hashlib.sha256(p.read_bytes()).hexdigest()==sha and report.read_bytes().startswith(b"\xef\xbb\xbf")
            results[strategy]=elapsed
            print(strategy,"elapsed",round(elapsed,3),"frames",frames,"A/V",v["duration"],a["duration"],[q for q in msgs if "策略：" in q or "失败" in q],flush=True)
        print("Measured speedup individual/auto:",round(results["individual"]/results["auto"],3),flush=True)
if __name__=="__main__":main()
