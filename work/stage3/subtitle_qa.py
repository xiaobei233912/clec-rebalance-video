from pathlib import Path
import bisect
import json
import runpy
import sys
from PIL import Image
root=Path.cwd()
mod=runpy.run_path(str(root/'overlay/movie.py'))
m=mod['Movie'](json.loads((root/'timeline.json').read_text(encoding='utf8')))
interpolate=runpy.run_path(str(root/'scene/atlas_sample.py'))['interpolate_metadata']
directory=root/'work/v3/anim'
maps={}
for d in directory.iterdir():
    if d.is_dir():
        objs=[]
        for p in sorted(d.glob('[0-9]*.json')):
            try:
                with p.open() as f: objs.append(json.load(f))
            except Exception:
                pass
        if objs:maps[d.name]=objs
bounds=(540,960,0,0)
issues=[]
missing=set()
for frame in range(0,7350,1 if '--all' in sys.argv else 3):
    s=m.state(frame)
    a={}
    for p in s['panels']:
        key=p['key']
        if key not in maps:
            missing.add(key)
            continue
        objs=maps[key]
        us=[o['u'] for o in objs]
        u=max(us[0],min(p['progress'],us[-1]))
        i=max(0,bisect.bisect_right(us,u)-1)
        if i==len(us)-1 or abs(u-us[i])<1e-7:
            a[key]=objs[i]['anchors']
        else:
            a[key]=interpolate(objs[i]['anchors'],objs[i+1]['anchors'],(u-us[i])/(us[i+1]-us[i]))
    i=m.overlay(frame,s,a)
    b=i.getchannel('A').getbbox()
    if b:
        bounds=(min(bounds[0],b[0]),min(bounds[1],b[1]),max(bounds[2],b[2]),max(bounds[3],b[3]))
        if b[0]<0 or b[1]<80 or b[2]>478 or b[3]>800:issues.append((frame,s['shot'],b))
print('Bounds',bounds, 'issues',len(issues), issues[:6], 'pending atlases',sorted(missing))
