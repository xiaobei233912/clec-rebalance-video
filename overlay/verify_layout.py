"""Audit the actual glyph ink and interpolated glass bounds on every review frame."""
import bisect
import itertools
import json
import sys
from functools import lru_cache
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"overlay"), str(ROOT/"scene")]
import movie
from atlas_sample import Atlas, interpolate_metadata


@lru_cache(maxsize=3000)
def ink(text, size, weight):
    stamp, width, base = movie.glyph(text, size, movie.PAPER, weight)
    return stamp.getchannel("A").getbbox(), width, base


def near(a, b, margin=2):
    return (a[0] < b[2]+margin and a[2]+margin > b[0] and
            a[1] < b[3]+margin and a[3]+margin > b[1])


def geometry(atlas, key, progress):
    units, samples = atlas.index(key)
    i = max(0, bisect.bisect_right(units, progress)-1)
    if i==len(units)-1 or progress<=units[i]+1e-7:
        return samples[i]["anchors"]
    mix = (progress-units[i])/(units[i+1]-units[i])
    return interpolate_metadata(samples[i]["anchors"],samples[i+1]["anchors"],mix)


def main():
    data = json.loads((ROOT/"timeline.json").read_text(encoding="utf-8"))
    edit = movie.Movie(data)
    base = Atlas(ROOT/"work/v3r2/anim")
    grid = Atlas(ROOT/"work/stage3-r3/anim")
    canvas = Image.new("RGBA",movie.SIZE)
    marks = []

    def record(im,x,y,text,size=22,color=movie.PAPER,weight=400,align="left"):
        if not text:
            return
        bounds, width, baseline = ink(text,size,weight)
        dx = round(x-{"left":0, "center":width/2, "right":width}[align]-4)
        dy = round(y-baseline)
        marks.append((text,(dx+bounds[0],dy+bounds[1],dx+bounds[2],dy+bounds[3])))

    with patch.object(movie,"label",record):
        for cue in edit.cues:
            if cue["layout"]=="split":
                immediate, delayed = cue.get("panel_status", []), cue["verdicts"]
                if bool(immediate)==bool(delayed) or len(immediate or delayed)!=2:
                    raise ValueError((cue["id"],"each comparison row needs one decision badge"))
            marks.clear()
            edit.copy_layer(cue["id"])
            static = marks.copy()
            for frame in range(cue["start"],cue["end"]):
                marks[:] = static
                walls = []
                for p in edit.state(frame)["panels"]:
                    key, rect = p["key"],p["rect"]
                    atlas = grid if cue["layout"]=="grid" and (grid.root/key/"index.json").is_file() else base
                    info = geometry(atlas,key,p["progress"])
                    edit.annotate(canvas,p,info,cue)
                    if cue["layout"]!="full":
                        x,y,w,h = rect
                        aw,ah = info["size"]
                        for fund,v in info["vessels"].items():
                            (l,t),(r,b) = v["bounds"]
                            walls.append((fund,(x+w*l/aw,y+h*t/ah,x+w*r/aw,y+h*b/ah)))
                for text,bounds in marks:
                    l,t,r,b = bounds
                    if not (0<=l<r<=540 and 0<=t<b<=movie.CAPTION_BOTTOM):
                        raise ValueError((cue["id"],frame,text,"out of bounds",bounds))
                    for fund,wall in walls:
                        if near(bounds,wall,margin=1):
                            raise ValueError((cue["id"],frame,text,bounds,"covers "+fund,wall))
                for (a,ab),(b,bb) in itertools.combinations(marks,2):
                    if near(ab,bb):
                        raise ValueError((cue["id"],frame,"insufficient spacing",a,ab,b,bb))
    print(f"{len(edit.cues)} cues, {edit.film['total_frames']} frames: ink, glass and time ruler clear.")


if __name__=="__main__":
    main()
