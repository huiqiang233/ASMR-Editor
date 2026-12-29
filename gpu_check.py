"""Read-only CUDA validation using the already downloaded local model and generated silence."""
import argparse, ctypes, sys, traceback
from editor import CUDA_DLL_DIRS, resolve_model, load_model, RATE
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--model",default="large-v3")
    a=p.parse_args()
    try:
        import ctranslate2, numpy as np
        print("CTranslate2:",ctranslate2.__version__)
        print("Local CUDA DLL directories:",*(CUDA_DLL_DIRS or ["(none found)"]),sep="\n")
        if sys.platform=="win32":
            for name in ("cublas64_12.dll","cublasLt64_12.dll","cudart64_12.dll","cudnn64_9.dll","cudnn_ops64_9.dll"):
                try:
                    ctypes.WinDLL(name);print("DLL OK:",name)
                except OSError as e:print("DLL CHECK:",name,e)
        n=ctranslate2.get_cuda_device_count()
        print("CUDA device count:",n)
        if n<1: raise RuntimeError("CUDA device is not detected by CTranslate2.")
        path=resolve_model(a.model,offline=True)
        print("Using cached model:",path)
        m=load_model(path,"cuda")
        print("Loaded CUDA float16 model. Testing encoder AND actual inference (generated silence, no file upload)…")
        segments,_=m.transcribe(np.zeros(2*RATE,dtype=np.float32),language="en",beam_size=1,temperature=0.,vad_filter=False,word_timestamps=False,condition_on_previous_text=False)
        list(segments)
        print("PASS: CUDA model inference completed.")
        return 0
    except Exception as e:
        print("FAIL:",type(e).__name__,str(e),file=sys.stderr)
        traceback.print_exc()
        print("No CPU fallback was attempted. Model cache and source files unchanged.",file=sys.stderr)
        return 1
if __name__=="__main__": raise SystemExit(main())
