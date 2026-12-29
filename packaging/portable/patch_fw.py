from pathlib import Path
import sys,difflib,csv,hashlib,base64,io
p=Path(sys.argv[1]); f=p/'faster_whisper/audio.py'; old=f.read_text(); new=old.replace('\nimport av\n','\n',1).replace('    resampler = av.audio.resampler.AudioResampler(','''    try:
        import av
    except ModuleNotFoundError as exc:
        raise RuntimeError("This ASMR portable build accepts NumPy PCM from its bundled FFmpeg; optional direct PyAV decoding is not bundled.") from exc
    resampler = av.audio.resampler.AudioResampler(''',1).replace('def _ignore_invalid_frames(frames):\n','def _ignore_invalid_frames(frames):\n    import av\n',1).replace('def _group_frames(frames, num_samples=None):\n','def _group_frames(frames, num_samples=None):\n    import av\n',1)
assert new!=old and '\nimport av\n' not in new
f.write_text(new)
m=next(p.glob('faster_whisper-*.dist-info/METADATA')); mo=m.read_text(); mn=mo.replace('Requires-Dist: av>=11','Provides-Extra: direct-file-decoding\nRequires-Dist: av>=11; extra == "direct-file-decoding"',1); assert mn!=mo; m.write_text(mn)
r=m.parent/'RECORD'; rows=list(csv.reader(r.open(newline='')))
for row in rows:
    if row[0] in (f.relative_to(p).as_posix(),m.relative_to(p).as_posix()):
        b=(p/row[0]).read_bytes(); row[1]='sha256='+base64.urlsafe_b64encode(hashlib.sha256(b).digest()).decode().rstrip('='); row[2]=str(len(b))
with r.open('w',newline='') as out:csv.writer(out).writerows(rows)
if len(sys.argv)>2:
    Path(sys.argv[2]).write_text(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='upstream/faster_whisper/audio.py',tofile='portable/faster_whisper/audio.py'))+''.join(difflib.unified_diff(mo.splitlines(True),mn.splitlines(True),fromfile='upstream/METADATA',tofile='portable/METADATA')))
