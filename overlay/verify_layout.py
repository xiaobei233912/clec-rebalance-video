"""Measure native, uncut glyph ink against interpolated glass on the actual film timeline."""
import itertools
import json
import re
import sys
from pathlib import Path
from unittest.mock import patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/"overlay"), str(ROOT/"scene")]
import movie
from atlas_sample import Atlas


def near(a, b, margin=2):
    return (a[0] < b[2]+margin and a[2]+margin > b[0] and
            a[1] < b[3]+margin and a[3]+margin > b[1])


def inspect(edit, atlas, stride=1):
    """Track source glyph bearings, native motion offsets and live projection for each draw."""
    canvas = Image.new("RGBA",movie.SIZE)
    marks = []
    extents = [540,960,0,0]
    min_grid_gap = float("inf")
    checked = 0

    def record(im,x,y,text,size=22,color=movie.PAPER,weight=400,align="left"):
        if text:
            ink, advance, base = movie.glyph_metrics(str(text), size, weight)
            if ink:
                dx,dy = movie.stamp_origin(x,y,ink,advance,base,align)
                box = tuple((v+(dx if i%2==0 else dy))/movie.SCALE for i,v in enumerate(ink))
                marks.append((text, box))

    def moved(labels, pose):
        dy,alpha = pose
        if alpha<=0:
            return []
        return [(text,(l,t+dy/movie.SCALE,r,b+dy/movie.SCALE)) for text,(l,t,r,b) in labels]

    # All text passes through label(), including native font positioning in badges.
    # The cached text planes are captured individually, then moved with exactly
    # the poses used by Movie.overlay. Atlas.geometry never opens a rendered PNG.
    with patch.object(movie,"label",record):
        for cue in edit.cues:
            key = cue["id"]
            if cue["layout"]=="split":
                immediate, delayed = cue.get("panel_status", []), cue["verdicts"]
                if bool(immediate)==bool(delayed) or len(immediate or delayed)!=2:
                    raise ValueError((key,"each comparison row needs one decision badge"))
            if key.endswith("_flow"):
                copy = cue["lines"] + [cue["formula"]] + cue.get("panel_status", [])
                if any(re.search(r"\d+(?:\.\d+)?\s*万", line) for line in copy):
                    raise ValueError((key,"a transfer amount is repeated outside the accounts"))
            layers = {}
            for name in ("header","body","formula","verdict"):
                marks.clear()
                draw = getattr(edit,name+"_layer")
                draw.__wrapped__(edit,key)
                layers[name] = marks.copy()
            if cue["layout"]=="split" and key.endswith("_flow"):
                labels = [text for text,_ in layers["body"]]
                for i,case_key in enumerate(cue["segments"][0]["keys"]):
                    case = edit.data["scenarios"][case_key]
                    available = case["before"]["cash"]
                    if case["method"]==3:
                        available -= case["transfer"]["amount"]
                    status = ("够用" if case["method"]==3 else "达标") if available>=case["h"] else "不足"
                    if status!=cue["panel_conditions"][i] or status not in labels:
                        raise ValueError((key,case_key,"wrong cash condition",status))
                if any("万" in text for text in labels):
                    raise ValueError((key,"opening balances remain above a moving account"))
            first_row = set()
            if cue["layout"]=="grid":
                for rect, article in zip(edit.film["rects"]["grid"][:2],cue["summary_cards"][:2]):
                    lines,_,_ = movie.fit_block(article,rect[2]-10,66,20,17,500)
                    first_row.update(lines)
            for frame in range(cue["start"],cue["end"],stride):
                checked += 1
                poses = edit.poses(frame,cue)
                placed = []
                for name,labels in layers.items():
                    placed.extend(moved(labels,poses[name]))
                if cue["layout"]=="card":
                    for text,(l,t,r,b) in placed:
                        if abs((l+r)/2-270)>.25:
                            raise ValueError((key,frame,text,"off optical center",l,r))
                if cue["layout"]=="grid" and poses["body"][1]>0:
                    rects = edit.film["rects"]["grid"]
                    divider = rects[2][1]-67+poses["body"][0]/movie.SCALE
                    first_bottom = max(b for text,(_,_,_,b) in placed if text in first_row)
                    gap = divider-first_bottom
                    if gap<24:
                        raise ValueError((key,frame,"grid row breathing space",gap))
                    min_grid_gap = min(min_grid_gap,gap)

                walls = []
                for panel in edit.state(frame)["panels"]:
                    info = atlas.geometry(panel["key"],panel["progress"])
                    x,y,w,h = panel["rect"]
                    aw,ah = info["size"]
                    panel_bottom = 0
                    for fund,v in info["vessels"].items():
                        (l,t),(r,b) = v["bounds"]
                        bottom = y+h*b/ah
                        walls.append((fund,(x+w*l/aw,y+h*t/ah,x+w*r/aw,bottom)))
                        panel_bottom = max(panel_bottom,bottom)
                    marks.clear()
                    edit.annotate(canvas,panel,info,cue)
                    if key.endswith("_flow") or key.startswith("recall_"):
                        if any(box[1]<panel_bottom-1 for _,box in marks):
                            raise ValueError((key,frame,"competing numerical label beside flowing glass"))
                        case = edit.data["scenarios"][panel["scenario"]]
                        expected = []
                        for fund,value in panel["balances"].items():
                            delta = round(value-case["before"][fund],1)
                            if delta:
                                expected.append(("+" if delta>0 else "−")+movie.NUM(abs(delta))+"万")
                        shown = [text for text,_ in marks if re.fullmatch(r"[+−]\d+(?:\.\d+)?万",text)]
                        if sorted(shown)!=sorted(expected):
                            raise ValueError((key,frame,"incorrect live transfer amounts",shown,expected))
                    placed.extend(moved(marks,poses["annotation"]))
                clock = []
                if cue["layout"]!="card":
                    marks.clear()
                    edit.draw_progress(canvas,frame)
                    clock = marks.copy()
                    placed.extend(clock)

                for text,box in placed:
                    l,t,r,b = box
                    extents = [min(extents[0],l),min(extents[1],t),max(extents[2],r),max(extents[3],b)]
                    is_clock = (text,box) in clock
                    lower_bound = 800 if is_clock else movie.CAPTION_BOTTOM
                    if not (movie.LEFT-4<=l<r<=movie.RIGHT+4 and 64<=t<b<=lower_bound):
                        raise ValueError((key,frame,text,"out of safe area",box))
                    for fund,wall in walls:
                        if near(box,wall,margin=1):
                            raise ValueError((key,frame,text,box,"covers "+fund,wall))
                for (a,ab),(b,bb) in itertools.combinations(placed,2):
                    if near(ab,bb):
                        raise ValueError((key,frame,"insufficient spacing",a,ab,b,bb))
    return checked,tuple(extents),min_grid_gap


def main(stride=1):
    data = json.loads((ROOT/"timeline.json").read_text(encoding="utf-8"))
    edit = movie.Movie(data)
    atlas = Atlas(ROOT/"work/apple-polish-v3/atlas")
    count,bounds,gap = inspect(edit,atlas,stride)
    print(f"{len(edit.cues)} cues, {count} frames; visible ink {bounds} on the 540 x 960 design grid; "
          f"minimum summary row clearance {gap:g} px.")


if __name__=="__main__":
    main()
