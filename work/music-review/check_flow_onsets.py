"""Measure the source-side part of the pipe in decoded preview frames around picture cuts."""
import sys,json
import hashlib
from pathlib import Path
import numpy as np
from PIL import Image

root=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(root/'work/stage3/encoding'))
import cv2

def inspect(film,path):
    cap=cv2.VideoCapture(str(path)); out={}
    for c in film['cues']:
        if not c['id'].endswith('_flow'): continue
        t=c['start']
        for key,(x,y,w,h) in zip(c['segments'][0]['keys'],film['rects'][c['layout']]):
            index=root/'work/apple-polish-v3/atlas'/key/'index.json'
            a=json.loads(index.read_text(encoding='utf-8'))['samples'][0]['anchors']
            x,y,w,h=(n*2 for n in (x,y,w,h))
            route=a['routes'][0]; scale=np.array([w,h])/a['size']
            source=np.array(route['center'])*scale+[x,y]
            third=np.array(route['start'])*scale+[x,y]
            # Only the first quarter of the lumen, not moving levels or annotations.
            # Select pixels coloured by the native transfer render, excluding tank faces.
            left,top=np.minimum(source,third)-8; right,bottom=np.maximum(source,third)+10
            bx,by,ex,ey=map(round,(left,top,right,bottom))
            cap.set(cv2.CAP_PROP_POS_FRAMES,t-1)
            frames=[]
            for age in range(-1,40):
                ok,im=cap.read(); assert ok
                assert im.shape[:2]==(1920,1080)
                frames.append(im[by:ey,bx:ex].astype(np.int16))
            ox,oy=np.meshgrid(np.arange(bx,ex),np.arange(by,ey)); dxy=np.stack([ox-source[0],oy-source[1]],axis=-1)
            line=third-source; t1=dxy@line/(line@line); ortho=dxy-t1[:,:,None]*line
            lumen=(t1>=.13)&(t1<=.90)&(np.linalg.norm(ortho,axis=2)<max(12.,np.linalg.norm(line)*.15))
            initial=frames[0]; delta=frames[35]-initial
            lumen &= delta.max(axis=-1)>32
            assert lumen.any(),key
            def pct(f):return round(float(np.mean((f-initial)[lumen].max(axis=1)>18)),3)
            onset=next((i-1 for i,f in enumerate(frames[1:],1) if pct(f)>=.2),None)
            assert onset is not None, (key,'No visible flow in the measured frames')
            out[key]=dict(cue=c['id'], panel=key, entry_frame=t, observed_frame=t+onset,
                          delay_frames=onset, reference_pixels=int(lumen.sum()),
                          first_four_coverage=[pct(f) for f in frames[1:5]],capsule='capsule' in a)
    cap.release()
    return out

if __name__=='__main__':
    film=json.loads(Path(sys.argv[1]).read_text(encoding='utf-8'))['film']
    movie=Path(sys.argv[2]); panels=inspect(film,movie)
    reports={}
    for p in panels.values():
        reports.setdefault(p['cue'],[]).append(p['observed_frame'])
    report=dict(video_sha256=hashlib.sha256(movie.read_bytes()).hexdigest(), fps=film['fps'],
                frame_zero_based=True,method='Native 1080p encoded frames; source-side lumen only. '
                'In the illuminated reference at entry+34, select pixels >32 RGB code values brighter '
                'than the empty-pipe frame at entry-1. The first visible frame brightens at least '
                '20% of those pixels by >18 code values in at least one channel.',
                panels=panels,by_cue={c:dict(first_visible_frame=min(frames),last_branch_frame=max(frames))
                                      for c,frames in reports.items()})
    text=json.dumps(report,indent=2,ensure_ascii=False)
    if len(sys.argv)>3:
        out=Path(sys.argv[3]);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(text+'\n',encoding='utf-8')
    print(text)
