"""V1.2.0: real FFmpeg CPU export, simulated NVENC fallback, selection/ETA/policy regressions."""
import dataclasses, hashlib, json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import editor, gui, runtime_support as rs
from editor import Span,Media,probe,binpath,run,export,linguistic_text,build_plan,interval_match

class FakeTree:
    def __init__(self,spans,selected,focus,top):
        self.rows=[str(i) for i in range(len(spans))];self.ids=tuple(str(i) for i in selected);self.f=str(focus)
        self.frac=top/len(spans)
    def selection(self):return self.ids
    def focus(self,i=None):
        if i is not None:self.f=i
        else:return self.f
    def yview(self):return (self.frac,min(1,self.frac+.4))
    def bbox(self,i):return bool(i)
    def get_children(self):return self.rows.copy()
    def delete(self,*args):self.rows=[];self.ids=();self.f=""
    def insert(self,*args,**kwargs):self.rows.append(kwargs["iid"])
    def update_idletasks(self):pass
    def yview_moveto(self,f):self.frac=f
    def selection_set(self,*ids):self.ids=tuple(ids)
    def see(self,i):pass

class V120(unittest.TestCase):
    def test_interval_matching_and_ui_toggle(self):
        # Selected gray rows merge with their chosen neighbors; preserve meaningful time anchor.
        ss=[Span(i,i+1,str(i),.5,i%2==0) for i in range(12)]
        x=gui.Editor.__new__(gui.Editor);x.source="file";x.media=Media(12,48000,2,False);x.busy=False
        x.spans=ss;x.bulk_snapshot=None;x.bulk_view=None;x.undo_button=Mock();x.stats=Mock()
        x.tree=FakeTree(ss,[5,7],5,4)
        x.toggle()
        chosen=[x.spans[int(i)] for i in x.tree.selection()]
        self.assertTrue(any(q.start<=5 and q.end>=8 and q.cut for q in chosen))
        self.assertEqual(len(chosen),1)
        self.assertEqual(x.tree.focus(),x.tree.selection()[0])
        top=x.spans[round(x.tree.frac*len(x.spans))]
        self.assertTrue(top.start<=4<top.end)
        self.assertEqual(interval_match([Span(0,2,"a"),Span(2,6,"b")],Span(1,4,"old")),1)
        self.assertEqual(interval_match([Span(0,1,"a"),Span(3,4,"b")],Span(1.9,2.5,"deleted")),1)
    def test_preserve_mouth_plan_and_evidence(self):
        for txt in ("哈姆","哈姆哈姆","嗯嗯","啊","hmm","ham","[mouth sounds]","うん","ふふ"):
            self.assertFalse(linguistic_text(txt),txt)
        for txt in ("明天见","我在说话","こんばんは","hello everyone","test"):
            self.assertTrue(linguistic_text(txt),txt)
        vad=[Span(.5,3,"VAD明确/左",.48),Span(4,6,"VAD明确/左",.48)]
        asr=[Span(1,2,"ASR口腔音或弱文本待复核/左",.1,False),Span(4.5,5.5,"ASR语言/左",.8,True)]
        ordinary=build_plan(vad,asr,8,"extreme",0,0)
        special=build_plan(vad,asr,8,"extreme",0,0,preserve_mouth=True)
        self.assertTrue(all(s.cut for s in ordinary))
        self.assertEqual([(s.start,s.end) for s in special if s.cut],[(4.5,5.5)])
        self.assertTrue(any(not s.cut and s.start<=.5 and s.end>=3 for s in special))
        self.assertTrue(any(not s.cut and s.start==4 for s in special))
    def test_preserve_mouth_detect_classification(self):
        def word(a,b,t,p=.95):return SimpleNamespace(start=a,end=b,word=t,probability=p)
        def seg(a,b,t,w,lg=-.2):return SimpleNamespace(start=a,end=b,text=t,words=w,avg_logprob=lg,no_speech_prob=.1,compression_ratio=1.1)
        candidates=[seg(1,2,"哈姆",[word(1,2,"哈姆")]),seg(3,4,"明天见",[word(3,4,"明天见")]),seg(5,6,"弱词",[word(5,6,"弱词",.2)]),seg(7,8,"[mouth sounds]",[],lg=-2.4)]
        fake=SimpleNamespace(transcribe=lambda *a,**kw:(iter(candidates),None))
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"silence.wav";run([binpath("ffmpeg"),"-v","error","-y","-f","lavfi","-i","anullsrc=r=16000:cl=mono","-t","10",p])
            with patch.object(editor,"resolve_model",return_value="cached"),patch.object(editor,"load_model",return_value=fake):
                out=editor.detect(p,probe(p),preset="extreme",device="cpu",pre=0,post=0,preserve_mouth=True)
                default=editor.detect(p,probe(p),preset="extreme",device="cpu",pre=0,post=0)
            self.assertEqual([(s.start,s.end) for s in out if s.cut],[(3,4)])
            self.assertEqual([(s.start,s.end) for s in out if not s.cut],[(1,2),(5,6),(7,8)])
            self.assertTrue(any(s.cut and s.start==1 for s in default))
    def test_export_eta_settings(self):
        t=rs.ExportETA()
        self.assertIn("等待",t.label(now=0,wall=0))
        t.observe("分段编码",0,100,"NVENC",now=1)
        t.observe("分段编码",20,100,"NVENC",now=11)
        self.assertIn("20.0%",t.label(now=11,wall=0));self.assertIn("40秒",t.label(now=11,wall=0))
        self.assertIn("不含后续合并",t.label(now=11,wall=0))
        t.observe("分段编码",0,100,"CPU",now=15)
        self.assertIn("等待",t.label(now=15,wall=0))
        t.observe("分段编码",100,100,"CPU",now=55)
        self.assertIn("尚未写入",t.label(now=55,wall=0))
        t.observe("最终合并",10,100,"CPU",now=56)
        self.assertIn("等待",t.label(now=56,wall=0))
        self.assertEqual(rs.validated_settings({"export_encoder":"nvenc","preserve_mouth":True})["preserve_mouth"],True)
        self.assertEqual(rs.validated_settings({"export_encoder":"bad","preserve_mouth":"yes"})["export_encoder"],"auto")
        self.assertFalse(rs.validated_settings({"preserve_mouth":"yes"})["preserve_mouth"])
    def test_real_cpu_export_and_auto_nvenc_failure(self):
        ff=binpath("ffmpeg")
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp);src=d/"测试 源.mp4"; out=d/"cpu.mp4"
            run([ff,"-v","error","-y","-f","lavfi","-i","testsrc2=size=320x240:rate=30:duration=4","-f","lavfi","-i","sine=frequency=431:sample_rate=48000:duration=4","-f","lavfi","-i","sine=frequency=719:sample_rate=48000:duration=4","-filter_complex","[1:a][2:a]amerge=inputs=2[a]","-map","0:v","-map","[a]","-c:v","libx264","-c:a","aac","-shortest",src])
            media=probe(src);spans=[Span(1,2,"cut")]
            before=hashlib.sha256(src.read_bytes()).hexdigest()
            events=[];msgs=[]
            length,_,csv=export(src,media,spans,out,encoder="cpu",timing=lambda *v:events.append(v),progress=msgs.append)
            self.assertAlmostEqual(length,3.0,places=3)
            actual=probe(out);self.assertEqual(actual.channels,2);self.assertEqual(actual.sample_rate,48000)
            streams=json.loads(run([binpath("ffprobe"),"-v","error","-show_streams","-of","json",out]))["streams"]
            durations=[float(s["duration"]) for s in streams if s["codec_type"] in ("audio","video")]
            self.assertLess(max(durations)-min(durations),.05)
            self.assertEqual(hashlib.sha256(src.read_bytes()).hexdigest(),before)
            self.assertTrue(csv.read_bytes().startswith(b"\xef\xbb\xbf"))
            self.assertTrue(any(v[0]=="分段编码" and 0<v[1]<v[2] for v in events))
            self.assertTrue(any(v[0]=="最终合并" and v[1]==v[2] for v in events))
            self.assertTrue(all("CPU" in v[3] for v in events))
            # A hardware probe is only a preliminary check. Simulate later NVENC failure with a partial intermediate.
            real=editor.run_export_progress
            def flaky(cmd,callback=None):
                if "h264_nvenc" in cmd:
                    Path(cmd[-1]).write_bytes(b"partial")
                    raise RuntimeError("simulated NVENC encode failure after partial")
                self.assertFalse((Path(cmd[-1]).parent.parent/"attempt"/"part000000.mkv").exists())
                return real(cmd,callback)
            events=[];msgs=[]
            with patch.object(editor,"probe_nvenc",return_value=(True,"synthetic probe ok")),patch.object(editor,"run_export_progress",side_effect=flaky):
                fallback=d/"fallback.mp4"
                length,_,_=export(src,media,spans,fallback,encoder="auto",timing=lambda *v:events.append(v),progress=msgs.append)
                self.assertAlmostEqual(length,3.0,places=3)
                self.assertTrue(any("simulated NVENC" in v and "CPU" in v for v in msgs))
                self.assertEqual(probe(fallback).channels,2)
                bad=d/"bad.mp4"
                with self.assertRaisesRegex(RuntimeError,"simulated NVENC"):
                    export(src,media,spans,bad,encoder="nvenc")
                self.assertFalse(bad.exists());self.assertFalse(bad.with_suffix(".timeline.csv").exists())
            self.assertFalse(list(d.glob(".asmr-export-*")))
            with patch.object(editor,"probe_nvenc",return_value=(False,"mock unavailable")):
                with self.assertRaisesRegex(RuntimeError,"显式 NVENC"):
                    export(src,media,spans,d/"missing.mp4",encoder="nvenc")
            self.assertFalse((d/"missing.mp4").exists())
if __name__=="__main__":unittest.main(verbosity=2)
