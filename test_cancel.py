import tempfile, threading, time, unittest, sys
from pathlib import Path
from unittest.mock import patch
import editor
from editor import AnalysisCancelled, detect, run, probe, binpath

class FakeModel:
    def __init__(self): self.calls=0
    def transcribe(self,*args,**kw):
        self.calls+=1
        return iter(()),None

class CancelTests(unittest.TestCase):
    def test_interrupt_subprocess(self):
        ev=threading.Event()
        timer=threading.Timer(.15,ev.set);timer.start()
        t=time.monotonic()
        try:
            with self.assertRaises(AnalysisCancelled):
                run([sys.executable,"-c","import time;time.sleep(15)"],cancel=ev)
            self.assertLess(time.monotonic()-t,4)
        finally:timer.cancel()

    def test_window_cancel_cleanup_and_gpu_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            src=d/"test.wav"; run([binpath("ffmpeg"),"-v","error","-y","-f","lavfi","-i","anullsrc=r=16000:cl=stereo","-t","45",src])
            m=probe(src); ev=threading.Event(); fake=FakeModel(); progress=[]
            def cb(msg):
                progress.append(msg)
                if msg.startswith("识别 1/"):ev.set()
            def loader(path,dev):
                if dev=="cuda":raise RuntimeError("Library cublas64_12.dll is not found")
                return fake
            with patch.object(tempfile,"tempdir",tmp),patch.object(editor,"resolve_model",return_value="cached"),patch.object(editor,"load_model",side_effect=loader):
                with self.assertRaises(AnalysisCancelled):
                    detect(src,m,device="auto",progress=cb,cancel=ev)
                self.assertEqual(fake.calls,2)
                self.assertTrue(any("cublas64_12.dll" in x for x in progress))
                self.assertFalse(list(d.glob("asmr-analysis-*")))
                # Explicit CUDA must expose error; no hidden CPU fallback.
                with self.assertRaisesRegex(RuntimeError,"cublas64_12.dll"):
                    detect(src,m,device="cuda")
                self.assertEqual(fake.calls,2)
                self.assertFalse(list(d.glob("asmr-analysis-*")))
if __name__=="__main__":unittest.main(verbosity=2)
