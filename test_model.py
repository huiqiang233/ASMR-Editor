"""Optional end-to-end CPU model test; generates original synthetic speech/taps, no internet media.
Requires ffmpeg with libflite filter and downloaded tiny model (first run downloads weights).
"""
import tempfile
from pathlib import Path
import numpy as np
from editor import binpath, run, probe, merge_spans, detect, export, Span
def main():
    ff=binpath("ffmpeg")
    with tempfile.TemporaryDirectory(prefix="asmr-model-test-") as tmp:
        d=Path(tmp); starts=[2,7]; names=[]
        for i,phrase in enumerate(["Please close your eyes and breathe slowly","A quiet voice on the right side"]):
            p=d/f"voice{i}.wav";run([ff,"-v","error","-y","-f","lavfi","-i",f"flite=text='{phrase}':voice=slt","-ar","48000",p]);names.append(p)
        sr=48000; stereo=np.zeros((12*sr,2),dtype=np.float32)
        refs=[]
        for ch,p in enumerate(names):
            a=np.frombuffer(run([ff,"-v","error","-i",p,"-f","f32le","-"]),dtype="<f4")
            begin=starts[ch]*sr;stereo[begin:begin+len(a),ch]=a*(1 if ch==0 else .25)
            refs.append((starts[ch],starts[ch]+len(a)/sr))
        rng=np.random.default_rng(42)
        taps=[.5,5.45,10.7]
        for t in taps:
            begin=int(t*sr); n=int(.1*sr); burst=rng.standard_normal(n)*np.exp(-np.arange(n)/(n/8))*.10
            stereo[begin:begin+n,0]+=burst
            stereo[begin:begin+n,1]+=burst*.5
        raw=d/"test.f32";raw.write_bytes(stereo.astype("<f4").tobytes())
        wav=d/"test.wav";run([ff,"-v","error","-y","-f","f32le","-ar",sr,"-ac",2,"-i",raw,"-c:a","pcm_s24le",wav])
        m=probe(wav); spans=detect(wav,m,device="cpu",size="tiny",language="en",progress=print); cut=merge_spans([s for s in spans if s.cut],m.duration)
        for s in spans:print(f"{'CUT' if s.cut else 'REVIEW'} {s.start:.3f}..{s.end:.3f} {s.reason}")
        for a,b in refs:
            overlap=sum(max(0,min(b,s.end)-max(a,s.start)) for s in cut)
            print(f"speech {a:.3f}..{b:.3f}: {overlap/(b-a):.1%} interval coverage")
            assert overlap/(b-a)>.70, "synthetic speech interval not sufficiently covered"
        for t in taps: assert not any(s.start<=t+.1 and s.end>=t for s in cut),f"tap at {t}s falsely selected"
        length,output,report=export(wav,m,spans,d/"result.wav",progress=print)
        print(f"PASS: stereo speech/tap model+export, output {length:.3f}s; all 3 synthetic tap start regions preserved")
if __name__=="__main__": main()
