"""Measure earliest visible glyph contrast in decoded title, verdict and recall crops."""
import json,sys
from pathlib import Path
import numpy as np
from PIL import Image

root=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(root/'overlay'),str(root/'work/stage3/encoding')]
import cv2
from movie import Movie

def extract(cap,n):
    cap.set(cv2.CAP_PROP_POS_FRAMES,n);ok,im=cap.read();assert ok
    return cv2.cvtColor(im,cv2.COLOR_BGR2RGB).astype(float)

def inspect(movie_file):
    m=Movie(json.loads((root/'timeline.json').read_text('utf-8')))
    cap=cv2.VideoCapture(str(movie_file)); rows=[]
    for e in m.film['events']:
        c=m.byid[e['cue']];key=c['id'];kind=e['kind']
        if key=='drop' or kind not in ('章节入点','片头标题入点','判断揭晓','回顾卡入点'):continue
        age=c['reveal_delay_frames'] if kind=='判断揭晓' else 0
        start=c['start']+age
        layer=m.verdict_layer(key) if kind=='判断揭晓' else m.body_layer(key)
        mask=np.array(layer.getchannel('A'))>242
        if kind=='判断揭晓':
            # Restrict to ✓/× glyphs (including both split cases), not accompanying equations.
            x0=433 if key!='cash77' else 440
            mask[:,:x0]=False
        elif key!='opening_title' and key!='recall_down':
            mask[:119,:]=False;mask[171:,:]=False
        assert np.count_nonzero(mask)>20,key
        before=extract(cap,start)[mask]; color=np.asarray(layer)[:,:,:3][mask]
        after=extract(cap,start+13)[mask];assert (np.linalg.norm(after-color,axis=1)<90).mean()>.85,key
        measures=[]
        for i in range(1,5):
            close=extract(cap,start+i)[mask]
            d=np.abs(close-before).max(axis=1)
            measures.append(dict(frame=start+i,over5=round(float((d>5).mean()),3),over10=round(float((d>10).mean()),3)))
        readable=next(x['frame'] for x in measures if x['over5']>=.1)
        rows.append(dict(cue=key,kind=kind,entry=start,encoded_measured=readable,editorial=e['frame'],measures=measures))
    return rows

if __name__=='__main__':
    rows=inspect(Path(sys.argv[1]));out=Path(sys.argv[2]);out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(rows,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    for r in rows:print(r['cue'],r['encoded_measured']-r['editorial'])
