"""Bounded group correctness, actual media samples/frames, and cancellation."""
import hashlib,json,tempfile,threading,time,unittest,wave
from pathlib import Path
from unittest.mock import patch
import numpy as np
import editor
import runtime_support as rs
from editor import (Span,Media,AnalysisCancelled,binpath,run,probe,intervals,
                    export_groups,export,run_export_progress)

def make_audio(p,seconds=4,sr=48000):
    rng=np.random.default_rng(123)
    a=rng.integers(-25000,25000,size=(int(seconds*sr),2),dtype=np.int16)
    with wave.open(str(p),"wb") as w:
        w.setnchannels(2);w.setsampwidth(2);w.setframerate(sr);w.writeframes(a.astype("<i2").tobytes())
    return a

class V130(unittest.TestCase):
    def test_group_planner_bounds(self):
        m=Media(300,48000,2,True,30,"30",1920,1080)
        dense=[(2*i,2*i+1.5) for i in range(30)]
        g=export_groups(dense,m)
        self.assertEqual([q for x in g for q in x],dense)
        self.assertLess(len(g),len(dense));self.assertTrue(all(len(x)<=6 for x in g))
        distant=[(20*i,20*i+.5) for i in range(12)]
        self.assertEqual(export_groups(distant,m),[[s] for s in distant])
        self.assertEqual(export_groups(dense,m,"individual"),[[s] for s in dense])
        high=Media(300,192000,2,True,60,"60",3840,2160)
        large=export_groups([(i*25,i*25+24) for i in range(10)],high)
        for group in large:
            if len(group)>1:
                extent=group[-1][1]-group[0][0]
                self.assertLessEqual(extent*192000*2*8*len(group),384*1024**2)
        self.assertEqual(rs.validated_settings({"export_strategy":"individual"})["export_strategy"],"individual")
    def test_grouped_exact_stereo_samples(self):
        ff=binpath("ffmpeg")
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);p=d/"sample 源.wav";data=make_audio(p)
            spans=[Span(0,.111123,"drop"),Span(.789087,.9001,"drop"),Span(1.50,1.7253,"drop"),Span(2.30,2.60,"drop")]
            m=probe(p);kept=intervals(spans,m);self.assertLess(len(export_groups(kept,m)),len(kept))
            expected=np.concatenate([data[round(a*m.sample_rate):round(b*m.sample_rate)] for a,b in kept])
            actual={}
            for strategy in ("individual","auto"):
                out=d/(strategy+".wav");msgs=[]
                length,_,_=export(p,m,spans,out,fade=0,encoder="cpu",strategy=strategy,progress=msgs.append)
                actual[strategy]=np.frombuffer(run([ff,"-v","error","-i",out,"-f","s16le","-"]),dtype="<i2").reshape(-1,2)
                self.assertFalse(any("分组" in q and "失败" in q for q in msgs),msgs)
                self.assertEqual(actual[strategy].shape,expected.shape)
                self.assertTrue(np.array_equal(actual[strategy],expected),f"{strategy}: sample mismatch")
    def test_grouped_video_exact_frame_order(self):
        ff=binpath("ffmpeg")
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);p=d/"frames.mkv"
            run([ff,"-v","error","-y","-f","lavfi","-i","nullsrc=s=64x64:r=10:d=8,geq=lum='16+2*N':cb=128:cr=128","-f","lavfi","-i","sine=frequency=431:sample_rate=48000:duration=8","-f","lavfi","-i","sine=frequency=719:sample_rate=48000:duration=8","-filter_complex","[1:a][2:a]amerge=inputs=2[a]","-map","0:v","-map","[a]","-c:v","ffv1","-c:a","pcm_s16le","-shortest",p])
            m=probe(p)
            spans=[Span(0,.5,"cut"),Span(1.3,1.7,"cut"),Span(2.4,2.8,"cut"),Span(4,4.5,"cut")]
            kept=intervals(spans,m)
            dec=lambda path:np.frombuffer(run([ff,"-v","error","-i",path,"-map","0:v:0","-pix_fmt","gray","-f","rawvideo","-"]),dtype=np.uint8).reshape(-1,64*64).mean(axis=1)
            original=dec(p);expected=np.concatenate([original[round(a*10):round(b*10)] for a,b in kept])
            old=d/"old.mp4";new=d/"new.mp4";messages=[]
            export(p,m,spans,old,encoder="cpu",strategy="individual")
            export(p,m,spans,new,encoder="cpu",strategy="auto",progress=messages.append)
            self.assertFalse(any("分组" in q and "失败" in q for q in messages),messages)
            o=dec(old);n=dec(new)
            self.assertEqual(len(o),len(expected));self.assertEqual(len(n),len(expected))
            self.assertLess(np.max(np.abs(n-expected)),4)
            self.assertLess(np.max(np.abs(o-n)),4)
            self.assertEqual(probe(new).channels,2);self.assertEqual(probe(new).sample_rate,48000)
    def test_fractional_frame_rate(self):
        ff=binpath("ffmpeg")
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);p=d/"ntsc.mp4"
            run([ff,"-v","error","-y","-f","lavfi","-i","testsrc2=size=160x90:rate=30000/1001:duration=8","-f","lavfi","-i","sine=frequency=431:sample_rate=44100:duration=8","-f","lavfi","-i","sine=frequency=719:sample_rate=44100:duration=8","-filter_complex","[1:a][2:a]amerge=inputs=2[a]","-map","0:v","-map","[a]","-c:v","libx264","-c:a","aac","-shortest",p])
            m=probe(p);spans=[Span(.7,.951,"cut"),Span(2.234,2.498,"cut"),Span(5.123,5.418,"cut")]
            kept=intervals(spans,m);expected=sum(b-a for a,b in kept);out=d/"output.mp4";msgs=[]
            export(p,m,spans,out,encoder="cpu",strategy="auto",progress=msgs.append)
            self.assertFalse(any("分组" in q and "失败" in q for q in msgs),msgs)
            info=json.loads(run([binpath("ffprobe"),"-v","error","-show_streams","-of","json",out]))["streams"]
            v=next(q for q in info if q["codec_type"]=="video");a=next(q for q in info if q["codec_type"]=="audio")
            self.assertEqual(int(v["nb_frames"]),round(expected*m.fps));self.assertTrue(abs(float(v["duration"])-float(a["duration"]))<.05)
            self.assertEqual(probe(out).channels,2);self.assertEqual(probe(out).sample_rate,44100)
    def test_group_failure_local_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);p=d/"tone.wav";make_audio(p);out=d/"result.wav"
            orig=editor.run_export_progress
            def fail_group(cmd,cb=None,cancel=None):
                if "-filter_complex" in cmd:
                    Path(cmd[-1]).write_bytes(b"partial-group")
                    raise RuntimeError("simulated filter failure")
                return orig(cmd,cb,cancel)
            msgs=[]
            with patch.object(editor,"run_export_progress",side_effect=fail_group):
                export(p,probe(p),[Span(1,1.2,"cut")],out,encoder="cpu",strategy="auto",progress=msgs.append)
            self.assertTrue(out.exists());self.assertTrue(any("当前组从头按原逐段重试" in s for s in msgs))
            self.assertFalse(list(d.glob(".asmr-export-*")))
    def test_cancel_real_ffmpeg_and_cleanup(self):
        event=threading.Event();t=threading.Timer(.35,event.set);t.start()
        before=time.monotonic()
        try:
            with self.assertRaises(AnalysisCancelled):
                run_export_progress([binpath("ffmpeg"),"-v","error","-re","-f","lavfi","-i","color=s=64x64:r=10:d=20","-f","null","-"],lambda pos:None,cancel=event)
            self.assertLess(time.monotonic()-before,5)
        finally:t.cancel()
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);p=d/"source.wav";make_audio(p);m=probe(p);sha=hashlib.sha256(p.read_bytes()).hexdigest()
            ev=threading.Event();out=d/"cancelled.wav"
            def timing(phase,pos,total,enc):
                if phase=="分段编码" and pos>0:ev.set()
            with self.assertRaises(AnalysisCancelled):
                export(p,m,[Span(.4,.5,"cut")],out,encoder="cpu",strategy="auto",timing=timing,cancel=ev)
            self.assertFalse(out.exists());self.assertFalse(out.with_suffix(".timeline.csv").exists())
            self.assertFalse(list(d.glob(".asmr-export-*")));self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),sha)
            ev.clear()
            def on_progress(msg):
                if msg.startswith("成品音画"):ev.set()
            with self.assertRaises(AnalysisCancelled):
                export(p,m,[Span(.4,.5,"cut")],out,encoder="cpu",progress=on_progress,cancel=ev)
            self.assertFalse(out.exists());self.assertFalse(out.with_suffix(".timeline.csv").exists())
            self.assertFalse(list(d.glob(".asmr-export-*")))
    def test_atomic_does_not_clobber(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);p=d/"source.wav";make_audio(p);out=d/"out.wav";report=out.with_suffix(".timeline.csv")
            orig=editor.publish_complete
            def race(src,dst):
                if dst==report:report.write_bytes(b"preexisting")
                return orig(src,dst)
            with patch.object(editor,"publish_complete",side_effect=race):
                with self.assertRaises(FileExistsError):export(p,probe(p),[],out,encoder="cpu")
            self.assertFalse(out.exists());self.assertEqual(report.read_bytes(),b"preexisting")
if __name__=="__main__":unittest.main(verbosity=2)
