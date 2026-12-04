"""Cross-check wetting-front onsets in a short H.264 test reel of the six 540p cuts."""
import json, subprocess, sys
from pathlib import Path
from PIL import Image
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/'overlay'),str(Path(__file__).resolve().parent)]
import build_animatic as b
from pipe_onset import light_inlet
from check_flow_onsets import inspect

out=ROOT/'work/music-review/visual'
tl=json.loads((ROOT/'timeline.json').read_text(encoding='utf-8'))
film=tl['film'];m=b.Movie(tl); a=b.Atlas(ROOT/'work/v3r2/anim');back=b.stage_background()
cuts=[c for c in film['cues'] if c['id'].endswith('_flow')]
reel=out/'flow-timing-test.mp4'
proc=subprocess.Popen([b.FF,'-loglevel','error','-y','-f','rawvideo','-pixel_format','rgb24','-video_size','540x960','-framerate','30','-i','pipe:0','-c:v','libx264','-pix_fmt','yuv420p','-crf','19',str(reel)],stdin=subprocess.PIPE)
examples=[]; at=0
for cue in cuts:
    for f in range(cue['start']-1,cue['start']+40):
        s=m.state(f);im=back.copy()
        for p in s['panels']:
            k=p['key'];u=p['progress'];img,anchor=a.get(k,u)
            if f>=cue['start'] and 'capsule' not in anchor and u<1/24:
                img=light_inlet(img,a,k,u,f-cue['start'])
            b.place(im,img,p['rect'])
        proc.stdin.write(im.tobytes())
    examples.append(dict(cue,start=at+1));at+=41
proc.stdin.close();assert proc.wait()==0
print(json.dumps(inspect(dict(cues=examples,rects=film['rects']),reel),indent=2))
