import unittest, tempfile, math, hashlib, json, subprocess, sys
from pathlib import Path
import numpy as np
from editor import Span, Media, intervals, merge_spans, build_plan, probe, save_plan, load_plan, export, run, binpath
class Core(unittest.TestCase):
    def test_interval_coverage(self):
        m=Media(10,48000,2,False)
        self.assertEqual(intervals([Span(2,3,"x"),Span(2.8,4,"y"),Span(6,7,"z",cut=False)],m),[(0.,2.),(4.,10.)])
    def test_full_cut_rejected(self):
        with self.assertRaises(ValueError): intervals([Span(0,5,"x")],Media(5,48000,2,False))
    def test_frame_snap(self):
        m=Media(10,48000,2,True,30,"30")
        self.assertEqual(intervals([Span(1.01,1.99,"x")],m),[(0.,1.),(2.,10.)])
    def test_uncertainty(self):
        r=build_plan([Span(1,2,"vad",.3)],[],10,"balanced",.1,.1)
        self.assertEqual(len(r),1);self.assertFalse(r[0].cut)
        r=build_plan([], [Span(6,7,"asr",.8)],10,"balanced",.1,.1)
        self.assertTrue(r[0].cut)
    def test_clip(self):
        r=merge_spans([Span(-1,1,"a"),Span(.5,2,"b"),Span(8,11,"c")],10)
        self.assertEqual([(s.start,s.end) for s in r],[(0,2),(8,10)])
    def test_audio_and_video_export(self):
        ff=binpath("ffmpeg")
        with tempfile.TemporaryDirectory() as t:
            d=Path(t); src=d/"原始 双声道.wav"
            # Original non-musical test tones, unequal L/R frequencies to check channel preservation.
            run([ff,"-v","error","-y","-f","lavfi","-i","sine=frequency=431:sample_rate=48000:duration=8","-f","lavfi","-i","sine=frequency=719:sample_rate=48000:duration=8","-filter_complex","[0:a][1:a]amerge=inputs=2[a]","-map","[a]","-c:a","pcm_s24le",src])
            orig=hashlib.sha256(src.read_bytes()).hexdigest()
            m=probe(src); ss=[Span(1.2,2.4,"speech"),Span(4.6,5.8,"speech")]
            plan=d/"plan.json";save_plan(plan,src,m,ss);self.assertEqual(load_plan(plan,src),ss)
            out=d/"成品.wav";duration,_,csv=export(src,m,ss,out)
            self.assertAlmostEqual(duration,5.6,places=5);self.assertAlmostEqual(probe(out).duration,5.6,places=4)
            raw=run([ff,"-v","error","-i",out,"-f","f32le","-"])
            data=np.frombuffer(raw,dtype="<f4").reshape(-1,2)
            self.assertEqual(len(data),int(48000*5.6))
            for channel,hz in [(0,431),(1,719)]:
                x=data[8000:20000,channel]; spec=np.abs(np.fft.rfft(x)); peak=np.argmax(spec)*48000/len(x)
                self.assertLess(abs(peak-hz),4)
            self.assertTrue(csv.read_bytes().startswith(b"\xef\xbb\xbf"))
            self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(),orig)
            with self.assertRaises(ValueError):export(src,m,ss,out)
            video=d/"原始 视频.mp4"
            run([ff,"-v","error","-y","-f","lavfi","-i","testsrc2=size=320x240:rate=30:duration=8","-i",src,"-c:v","libx264","-c:a","aac","-shortest",video])
            vm=probe(video); outv=d/"视频成品.mp4";duration,_,csv=export(video,vm,ss,outv)
            actual=probe(outv);self.assertAlmostEqual(duration,5.6,places=2)
            self.assertLess(abs(actual.duration-duration),.05);self.assertEqual(actual.channels,2);self.assertEqual(actual.sample_rate,48000)
            streams=json.loads(run([binpath("ffprobe"),"-v","error","-show_streams","-of","json",outv]))["streams"]
            durations=[float(s["duration"]) for s in streams if s["codec_type"] in ("video","audio")]
            self.assertLess(max(durations)-min(durations),.05)
if __name__=="__main__":unittest.main(verbosity=2)
