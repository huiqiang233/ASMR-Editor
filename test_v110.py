"""Regression tests for V1.1.0: selected union, UI bulk undo, ETA and local settings."""
import dataclasses
import datetime as dt
import json
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
import editor
import gui
import runtime_support as rs
from editor import Span, Media, normalize_spans, intervals, build_plan, select_all_suspects, copy_spans
def independent_union(spans,duration,selected=True):
    pairs=sorted((max(0,s.start),min(duration,s.end)) for s in spans if (not selected or s.cut) and s.end>0 and s.start<duration and s.end>s.start)
    out=[]
    for a,b in pairs:
        if a>=b:continue
        if out and a<=out[-1][1]:out[-1]=(out[-1][0],max(b,out[-1][1]))
        else:out.append((a,b))
    return out

class V110(unittest.TestCase):
    def test_user_overlap(self):
        ss=[Span(225.920,227.250,"gray",.2,False),Span(227.184,233.018,"selected",.8,True)]
        out=normalize_spans(ss,240)
        self.assertEqual([(s.start,s.end,s.cut) for s in out],[(225.920,227.184,False),(227.184,233.018,True)])
        self.assertEqual(independent_union(ss,240),independent_union(out,240))
    def test_split_and_random_union(self):
        ss=[Span(0,10,"gray",.2,False),Span(3,4,"a"),Span(6,8,"b"),Span(6.5,7,"nested",0.,False)]
        out=normalize_spans(ss,10)
        self.assertEqual([(s.start,s.end,s.cut) for s in out],[(0,3,False),(3,4,True),(4,6,False),(6,8,True),(8,10,False)])
        rng=random.Random(7110)
        for _ in range(250):
            ss=[Span((a:=rng.uniform(-1,10)),a+rng.uniform(0,4),str(i),rng.random(),rng.choice([True,False])) for i in range(rng.randint(1,50))]
            n=normalize_spans(ss,10)
            self.assertEqual(independent_union(ss,10),independent_union(n,10))
            self.assertEqual(independent_union(ss,10,False),independent_union(n,10,False))
            self.assertTrue(all(a.end<=b.start for a,b in zip(n,n[1:])))
            self.assertEqual(n,normalize_spans(n,10))
    def test_old_plan_and_export_union(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp); src=d/"raw.wav";src.write_bytes(b"unchanged")
            p=d/"old.json";out=d/"new.json"
            m=Media(10,48000,2,True,30,"30")
            ss=[Span(.3,4,"gray",.1,False),Span(1.5,2.9,"a"),Span(2.6,4.2,"b"),Span(8,9,"c")]
            p.write_text(json.dumps({"version":1,"source_identity":editor.file_identity(src),"media":dataclasses.asdict(m),"spans":[dataclasses.asdict(s) for s in ss]}),encoding="utf-8")
            loaded=editor.load_plan(p,src,10)
            self.assertEqual(intervals(ss,m),intervals(loaded,m))
            editor.save_plan(out,src,m,loaded)
            new=editor.load_plan(out,src,10)
            self.assertEqual(loaded,new)
            self.assertEqual(independent_union(ss,10),independent_union(new,10))
            self.assertEqual(json.loads(out.read_text())["version"],1)
    def test_extreme_and_bulk_undo(self):
        vad=[Span(1,2,"gray vad",.16,False)]
        asr=[Span(3,4,"gray asr",.15,False)]
        n=build_plan(vad,asr,8,"extreme",0,0)
        self.assertTrue(all(s.cut for s in n));self.assertEqual(len(n),2)
        original=[Span(.5,1.2,"手工调整",1.,True),Span(1.2,2.1,"gray",.25,False)]
        x=gui.Editor.__new__(gui.Editor);x.source="file";x.media=Media(3,48000,2,False);x.busy=False
        x.spans=copy_spans(original);x.bulk_snapshot=None;x.status=Mock();x.undo_button=Mock()
        x.refresh=lambda:None
        with patch.object(gui.messagebox,"askyesno",return_value=True):
            x.select_suspects()
        self.assertEqual(independent_union(x.spans,3),[(.5,2.1)])
        self.assertEqual(x.bulk_snapshot,original)
        x.undo_select_suspects()
        self.assertEqual(x.spans,original);self.assertIsNone(x.bulk_snapshot)
        with patch.object(gui.messagebox,"askyesno",return_value=True):x.select_suspects()
        x.selected=lambda:[0]
        x.toggle() # subsequent hand-edit disables old broad undo rather than reverting manual edits
        self.assertIsNone(x.bulk_snapshot)
    def test_settings_valid_invalid_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"settings.json"
            initial=rs.load_settings(p);self.assertEqual(initial,rs.DEFAULT_SETTINGS)
            good=rs.save_settings({"model":"large-v3","preset":"extreme","device":"cuda","language":"ja","pre":.7,"post":.1,"fade":.07,"source":"private.wav"},p)
            self.assertNotIn("source",p.read_text())
            self.assertEqual(rs.load_settings(p),good)
            prior=p.read_bytes()
            with patch.object(rs.os,"replace",side_effect=OSError("simulated failure")):
                with self.assertRaises(OSError):rs.save_settings({"model":"tiny"},p)
            self.assertEqual(p.read_bytes(),prior);self.assertFalse(list(p.parent.glob(".settings-*")))
            p.write_text("{invalid",encoding="utf-8");self.assertEqual(rs.load_settings(p),rs.DEFAULT_SETTINGS)
            p.write_text(json.dumps({"device":"bogus","pre":float("nan"),"fade":2,"model":"medium","post":-.1}),encoding="utf-8")
            r=rs.load_settings(p);self.assertEqual(r["device"],"auto");self.assertEqual(r["pre"],.4);self.assertEqual(r["fade"],.025);self.assertEqual(r["model"],"medium")
    def test_eta_rolling_and_degradation(self):
        x=rs.WindowETA(history=2)
        self.assertIn("等待",x.label(now=0,wall=0))
        x.observe(1,10,5,"cuda",now=100)
        self.assertIn("45秒",x.label(now=100,wall=0));self.assertIn("预计完成",x.label(now=100,wall=0))
        self.assertIn("43秒",x.label(now=102,wall=2))
        self.assertIn("超过估计",x.label(now=106,wall=6))
        x.observe(2,10,None,"cpu",now=107)
        self.assertIn("等待",x.label(now=107,wall=7))
        x.observe(3,10,10,"cpu",now=117);x.observe(4,10,20,"cpu",now=137)
        self.assertIn("1分30秒",x.label(now=137,wall=37))
        x.observe(5,10,30,"cpu",now=167)
        self.assertIn("2分05秒",x.label(now=167,wall=67))
        x.observe(10,10,15,"cpu",now=182);self.assertIn("识别完成",x.label(now=182,wall=82))
        x.reset();self.assertIn("等待",x.label(now=183,wall=83))
    def test_hardware_fallback(self):
        self.assertEqual(rs.clean_hardware_name(" Intel(R) Core(TM) Ultra 7 265KF  "),"Intel Core Ultra 7 265KF")
        labels=rs.device_labels({"cpu":"Intel Core Ultra 7 265KF","cuda":"NVIDIA GeForce RTX 5070"})
        self.assertEqual(labels["cuda"],"CUDA (NVIDIA GeForce RTX 5070)")
        self.assertEqual(labels["cpu"],"CPU (Intel Core Ultra 7 265KF)")
        rs.hardware_names.cache_clear()
        try:
            with patch.object(rs,"_cpu_name",side_effect=OSError),patch.object(rs,"_gpu_name",side_effect=OSError):
                fallback=rs.device_labels()
                self.assertEqual(fallback["cuda"],"CUDA");self.assertEqual(fallback["cpu"],"CPU")
        finally:rs.hardware_names.cache_clear()
        with patch.object(rs.shutil,"which",return_value="/missing"),patch.object(rs.subprocess,"run",side_effect=rs.subprocess.TimeoutExpired("nvidia-smi",2)):
            self.assertEqual(rs._gpu_name(),"")
    def test_detection_eta_events(self):
        class Fake:
            def transcribe(self,*a,**b):return iter(()),None
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"silence.wav";editor.run([editor.binpath("ffmpeg"),"-v","error","-y","-f","lavfi","-i","anullsrc=r=16000:cl=mono","-t","45",p])
            events=[]
            with patch.object(editor,"resolve_model",return_value="cached"),patch.object(editor,"load_model",return_value=Fake()):
                editor.detect(p,editor.probe(p),device="cpu",timing=lambda *v:events.append(v))
            self.assertEqual([v[:2] for v in events],[(1,3),(2,3),(3,3)])
            self.assertTrue(all(v[2]>0 and v[3]=="cpu" for v in events))
if __name__=="__main__":unittest.main(verbosity=2)
