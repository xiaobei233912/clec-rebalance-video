"""Typeset native 1080 × 1920 film graphics on a 540 × 960 design grid."""
import argparse
import bisect
import csv
import json
import math
import re
import sys
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from tabular_fonts import tabular_bytes

ROOT = Path(__file__).resolve().parents[1]
SCALE = 2
SIZE = (540*SCALE, 960*SCALE)
PAPER, MUTED = "#F2F4F5", "#A6B0C0"
BLUE, GOLD, MINT = "#6FA8FF", "#F2B544", "#CFE8E0"
UP, DOWN = "#5FD49A", "#FF6B6B"
COLORS = {"QQQ": BLUE, "QLD": GOLD, "cash": MINT}
NAMES = {"QQQ": "QQQ", "QLD": "QLD", "cash": "现金"}
NUM = lambda v: f"{v:.1f}".rstrip("0").rstrip(".")
FONTFILES = {"han": ROOT/"assets/fonts/SourceHanSansSC-VF.otf",
             "roman": ROOT/"assets/fonts/Inter.ttf"}
LEFT, RIGHT = 38, 502
CAPTION_BOTTOM = 767


@lru_cache(maxsize=128)
def face(name, px, weight):
    source = FONTFILES[name]
    stream = BytesIO(tabular_bytes(source)) if name=="roman" else str(source)
    f = ImageFont.truetype(stream, round(px*SCALE), layout_engine=ImageFont.Layout.BASIC)
    f.set_variation_by_axes([weight] if name=="han" else [min(32,max(14,px)),weight])
    return f


def runs(text, size, weight):
    for s in re.findall(r"[\u2e80-\uffef]+|[^\u2e80-\uffef]+",text):
        yield s,face("han" if ord(s[0])>=0x2e80 else "roman", size, weight),0


@lru_cache(maxsize=4500)
def glyph(text,size,color,weight):
    parts = list(runs(text,size,weight))
    w = sum(f.getlength(t) for t,f,_ in parts)
    im = Image.new("RGBA",(math.ceil(w)+8*SCALE,round(size*3*SCALE)))
    draw = ImageDraw.Draw(im)
    base=round(size*2*SCALE)
    x=4*SCALE
    for t,f,offset in parts:
        draw.text((x,base+offset),t,anchor="ls",font=f,fill=color)
        x+=f.getlength(t)
    return im,w,base


@lru_cache(maxsize=3500)
def glyph_metrics(text, size, weight):
    """Physical pixels before compositing, including bearings and optical overhangs."""
    stamp, advance, base = glyph(text,size,PAPER,weight)
    return stamp.getchannel("A").getbbox(), advance, base


def stamp_origin(x,y,ink,advance,base,align):
    if align=="center":
        return round(x*SCALE-(ink[0]+ink[2])/2), round(y*SCALE-base)
    return round(x*SCALE-4*SCALE-(advance if align=="right" else 0)), round(y*SCALE-base)


def label(im,x,y,text,size=22,color=PAPER,weight=400,align="left"):
    if not text:
        return
    stamp,width,baseline=glyph(str(text),size,color,weight)
    bounds = glyph_metrics(str(text),size,weight)[0]
    if bounds:
        im.alpha_composite(stamp, stamp_origin(x,y,bounds,width,baseline,align))


@lru_cache(maxsize=3500)
def measure(text, size, weight=400):
    return sum(f.getlength(s) for s, f, _ in runs(text, size, weight))/SCALE


def pixels(coords):
    return tuple(round(v*SCALE) for v in coords)


def rule(im, coords, color, weight=1):
    ImageDraw.Draw(im).line(pixels(coords), fill=color, width=max(1,round(weight*SCALE)))


@lru_cache(maxsize=1024)
def wrap(text, width, size, weight=400):
    """Keep tickers, signed amounts and closing punctuation together at a line break."""
    result = []
    for paragraph in text.splitlines():
        line = ""
        for token in re.findall(r"[A-Za-z]+|[+−-]?\d+(?:[.,]\d+)*(?:%|万|年)?|\s+|.", paragraph):
            trial = (line + token).lstrip()
            if line and measure(trial, size, weight) > width:
                if token in "。，、：；！？）)]":
                    head = re.search(r"([A-Za-z]+|[+−-]?\d+(?:\.\d+)?(?:%|万|年)?|.)$", line.rstrip())
                    if head:
                        result.append(line[:head.start()].rstrip())
                        line = head.group() + token
                        continue
                result.append(line.rstrip())
                line = token.lstrip()
            else:
                line = trial
        if line.strip():
            result.append(line.rstrip())
    return tuple(result)


def fit_block(text, width, height, preferred, minimum, weight=400):
    for size in range(preferred, minimum-1, -1):
        lines = wrap(text, width, size, weight)
        step = size + 6
        if len(lines)*step <= height and all(measure(s,size,weight) <= width for s in lines):
            return lines, size, step
    raise ValueError(f"Text does not fit {width}×{height}: {text}")


def badge(im, box, text, color, *, size=17, minimum=15):
    left, top, right, bottom = map(round, box)
    w, h = right-left, bottom-top
    rgb = ImageColor.getrgb(color)
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle(pixels((left,top,right,bottom)), radius=round(h/2*SCALE),
                           fill=(*rgb,23), outline=(*rgb,85), width=1)
    lines, size, step = fit_block(text, w-20, h-2, size, minimum, 550)
    middle = (top+bottom)/2
    first = middle + size*.35 - (len(lines)-1)*step/2
    # Pale ink keeps thin strokes distinct after mobile H.264 chroma subsampling.
    ink = tuple(round(channel + (255-channel)*.30) for channel in rgb)
    for i, line in enumerate(lines):
        label(im,(left+right)/2,first+i*step,line,size,ink,550,"center")


def split_badge_box(rect):
    bottom = rect[1]-7
    return LEFT+111,bottom-40,RIGHT,bottom


def ease(x):
    # cubic-bezier(0.65,0,0.35,1), inverted on x to avoid frame-rate dependence.
    if x<=0 or x>=1: return max(0.,min(1.,x))
    low,high=0.,1.
    for _ in range(12):
        t=(low+high)*.5
        curve=3*(1-t)**2*t*.65+3*(1-t)*t*t*.35+t**3
        if curve<x:low=t
        else:high=t
    return 3*(1-t)*t*t+t**3


def scenario_for(key):
    for suffix in ("_market","_grow","_release"):
        if key.endswith(suffix):return key[:-len(suffix)]
    return key


def verdict_text(v):
    return v.get("label","") + v["text"]


class Movie:
    def __init__(self,timeline):
        self.data=timeline
        self.film=timeline["film"]
        self.cues=self.film["cues"]
        self.starts=[c["start"] for c in self.cues]
        self.byid={c["id"]:c for c in self.cues}
        self.progress_accents = sorted(set(self.film["chapter_starts"][:-1] +
                                      [c["end"] for c in self.cues if c["layout"]=="card"]))

    def visual_identity(self, cue):
        keys = cue["segments"][0]["keys"]
        cases = tuple(scenario_for(k) for k in keys)
        first = self.data["scenarios"].get(cases[0]) if cases else None
        header = (cue["layout"],cue["chapter"],cue["heading"],first and first["annual_pct"])
        return header, (cue["layout"],cases)

    def state(self,frame):
        index=bisect.bisect_right(self.starts,frame)-1
        if not 0<=frame<self.film["total_frames"]:raise IndexError(frame)
        cue=self.cues[index]
        seg=next(s for s in cue["segments"] if frame<s["end"])
        t=ease((frame-seg["start"])/max(1,seg["end"]-seg["start"]-1))
        u=seg["u0"]+(seg["u1"]-seg["u0"])*t
        rects=self.film["rects"][cue["layout"]]
        panels=[]
        for key,rect in zip(seg["keys"],rects):
            scenario=scenario_for(key)
            p=self.data["scenarios"].get(scenario)
            amounts={}
            if p:
                a,b=p["before"],p["after"]
                progress=u
                if key.endswith("_market"):
                    a,b=p["opening"],p["before"]
                elif key.endswith("_grow"):progress=0
                elif key.endswith("_release"):progress=1
                amounts={k:a[k]+(b[k]-a[k])*progress for k in a}
                # The two account labels share one rounded transaction amount.
                # At exact half-tenths independent rounding would add 0.1 to the visible total.
                if not key.endswith("_market"):
                    tx=p["transfer"]
                    tenths=math.floor(tx["amount"]*progress*10+.5+1e-9)
                    amounts[tx["source"]]=a[tx["source"]]-tenths/10
                    amounts[tx["destination"]]=a[tx["destination"]]+tenths/10
            panels.append(dict(key=key,progress=u,rect=rect,scenario=scenario,balances=amounts))
        return dict(shot=cue["id"],cue=cue,panels=panels)

    def audit_content(self,c):
        if c["layout"]=="card":
            return [(role, text) for role,text in [("眉题", c["eyebrow"]),
                    ("标题", c["heading"]), *(("副标题", line) for line in c["lines"])] if text]
        items = [("正文", text) for text in c["lines"]]
        if c["formula"]:
            items.append(("公式", c["formula"]))
        if c.get("note"):
            items.append(("注释", c["note"]))
        items.extend(("分屏条件", text) for text in c.get("panel_conditions", []))
        items.extend(("分屏判定", text) for text in c.get("panel_status", []))
        if not c["retained_verdicts"]:
            items.extend(("判断", verdict_text(v)) for v in c["verdicts"])
        if c["layout"] == "grid":
            items.extend(("总结", text) for text in c["summary_cards"])
            items.append(("现金刻度", c["cash_reference_label"]))
        return items

    @lru_cache(maxsize=64)
    def caption_plan(self, key):
        c = self.byid[key]
        if c["layout"]=="card":
            return []
        split = c["layout"] == "split"
        top = 704 if split else 613
        # Baselines are shared by the body and delayed layers. Wrapping the
        # body therefore also moves every subsequent formula and note.
        roles = [("body", line, 22, PAPER, 450) for line in c["lines"]]
        if c["formula"]:
            roles.append(("formula", c["formula"], 21, MINT, 550))
        if c.get("note"):
            roles.append(("note", c["note"], 17, MUTED, 400))
        for reduction in range(5):
            cursor, plan = top, []
            for role, text, preferred, color, weight in roles:
                size = max(16,preferred-reduction)
                for line in wrap(text, RIGHT-LEFT, size, weight):
                    cursor += size
                    plan.append((role, cursor, line, size, color, weight))
                    cursor += 5
                cursor += 2
            if cursor <= CAPTION_BOTTOM:
                return plan
        raise ValueError(f"Caption crosses the time ruler: {key} {roles}")

    def card_layer(self, cue, im):
        """Center each line by its visible ink; center the entire lockup optically."""
        title_size = 47 if cue["id"]=="opening_title" else 42
        titles, size, step = fit_block(cue["heading"], 476, 132, title_size, 32, 660)
        rows = []
        if cue["eyebrow"]:
            rows.append((cue["eyebrow"], 18, "#B7CBC5", 520, 0))
        for i, title in enumerate(titles):
            gap = 24 if i==0 and rows else 9 if i else 0
            rows.append((title, size, "#F6F7F8", 660, gap))
        for line in cue["lines"]:
            body, size, _ = fit_block(line, 454, 91, 22, 18, 420)
            for i,s in enumerate(body):
                rows.append((s, size, "#B7BDC5", 420, 24 if i==0 else 8))
        baselines, bottom = [], 0
        for text, size, color, weight, gap in rows:
            bounds, _, base = glyph_metrics(text, size, weight)
            top = bottom + gap
            baselines.append(top+(base-bounds[1])/SCALE)
            bottom = top+(bounds[3]-bounds[1])/SCALE
        for row, baseline in zip(rows, baselines):
            text,size,color,weight,_ = row
            label(im,270,458-bottom/2+baseline,text,size,color,weight,"center")
        return im

    @lru_cache(maxsize=4)
    def header_layer(self,key):
        c = self.byid[key]
        layout = c["layout"]
        if layout=="card":
            return None
        im = Image.new("RGBA",SIZE)
        chapter = c["chapter"]
        kicker = ("资产与规则" if chapter==1 else "四种策略对照" if chapter==6
                  else f"方法 {chapter-1} / 4")
        label(im,LEFT,88 if layout=="grid" else 101,kicker,16,MUTED,500)
        p = self.data["scenarios"].get(scenario_for(c["segments"][0]["keys"][0]))
        if p:
            pct = p["annual_pct"]
            text = f"{'上涨年' if pct>0 else '下跌年'} · QQQ {'+' if pct>0 else '−'}{NUM(abs(pct))}%"
            bw = math.ceil(measure(text,17,550))+24
            badge(im,(RIGHT-bw,75,RIGHT,109),text,UP if pct>0 else DOWN)
        title_top, title_height, preferred = (101 if layout=="grid" else 119), 72, 32
        lines, size, step = fit_block(c["heading"], RIGHT-LEFT, title_height, preferred, 26, 550)
        for i, line in enumerate(lines):
            label(im,LEFT,title_top+size+i*step,line,size,PAPER,550)
        return im

    @lru_cache(maxsize=6)
    def body_layer(self,key):
        c = self.byid[key]
        im = Image.new("RGBA",SIZE)
        if key=="drop":
            return im
        layout = c["layout"]
        if layout=="card":
            return self.card_layer(c, im)
        if layout=="grid":
            for i,(x,y,w,h) in enumerate(self.film["rects"]["grid"]):
                rule(im,(x+5,y-67,x+w-6,y-67),(138,147,163,83),.5)
                label(im,x+5,y-35,f"方法 {i+1}",17,MUTED,500)
                lines, size, step = fit_block(c["summary_cards"][i], w-10, 66, 20, 17, 500)
                for j, line in enumerate(lines):
                    label(im,x+5,y+h+16+j*step,line,size,PAPER if j==0 else MINT,500)
        elif layout=="split":
            panels = zip(c["segments"][0]["keys"], self.film["rects"]["split"], strict=True)
            for index,(key,r) in enumerate(panels):
                p = self.data["scenarios"][scenario_for(key)]
                if c.get("panel_conditions"):
                    label(im,LEFT,r[1]-20,c["panel_conditions"][index],20,PAPER,500)
                else:
                    label(im,LEFT,r[1]-32,"调仓前现金",15,MUTED,450)
                    label(im,LEFT,r[1]-9,f"{NUM(p['before']['cash'])}万",20,PAPER,500)
                if c.get("panel_status"):
                    cash = p["before"]["cash"]
                    available = cash-p["transfer"]["amount"] if p["method"]==3 else cash
                    color = UP if available>=p["h"] else GOLD
                    badge(im,split_badge_box(r),c["panel_status"][index],color)
        elif layout=="single":
            rule(im,(LEFT,595,RIGHT,595),(138,147,163,56),.5)
        for role,y,line,size,color,weight in self.caption_plan(c["id"]):
            if role=="body":
                label(im,LEFT,y,line,size,color,weight)
        return im

    @lru_cache(maxsize=6)
    def formula_layer(self,key):
        c = self.byid[key]
        if not (c["formula"] or c.get("note")):
            return None
        im = Image.new("RGBA",SIZE)
        for role,y,line,size,color,weight in self.caption_plan(key):
            if role!="body":
                label(im,LEFT,y,line,size,color,weight)
        return im

    @lru_cache(maxsize=6)
    def verdict_layer(self,key):
        c=self.byid[key]
        if not c["verdicts"]:
            return None
        im=Image.new("RGBA",SIZE)
        for index,v in enumerate(c["verdicts"]):
            color = UP if v["result"] else GOLD
            if c["id"]=="cash77":
                top = 611 + index*75
                label(im,LEFT,top+27,v["label"],19,PAPER,500)
                box = (LEFT+88,top,RIGHT,top+48)
            else:
                box = split_badge_box(self.film["rects"]["split"][index])
            badge(im,box,v["text"],color,size=17)
        return im

    def copy_layer(self,key):
        """Reference copy at full opacity, used by the decoded movie audit."""
        image=self.body_layer(key).copy()
        for layer in (self.header_layer(key),self.formula_layer(key),self.verdict_layer(key)):
            if layer is not None:image.alpha_composite(layer)
        return image

    def reveal_offset(self, age):
        t = min(1., max(0., age/self.film["fade_frames"]))
        return round(12*SCALE*(1-t)**3)

    def poses(self, frame, cue):
        """Vertical translation in native pixels and opacity of each compositing layer."""
        age = frame-cue["start"]
        remaining = cue["end"]-1-frame
        exit_length = cue["exit_frames"]
        exit_t = min(1., remaining/max(1,exit_length-1))
        exit_alpha = 1-(1-exit_t)**2
        exit_shift = -round(2*SCALE*(1-exit_t)**2)

        def pose(start_age, retained=False, continues=False):
            t = 1. if retained else min(1., max(0., start_age/self.film["fade_frames"]))
            dy = 0 if retained else self.reveal_offset(start_age)
            return (dy+(0 if continues else exit_shift),
                    (1-(1-t)**2)*(1 if continues else exit_alpha))

        detail_age = age-cue["reveal_delay_frames"]
        next_i = bisect.bisect_right(self.starts, frame)
        continues = next_i<len(self.cues) and self.cues[next_i]["retained_verdicts"]
        idx = next_i-1
        previous = self.visual_identity(self.cues[idx-1]) if idx else (None,None)
        following = self.visual_identity(self.cues[next_i]) if next_i<len(self.cues) else (None,None)
        header, vessels = self.visual_identity(cue)
        # Keep a common title and account readouts in place across subtitle cuts.
        header_pose = pose(age, header==previous[0], header==following[0])
        anchor_pose = pose(age, vessels==previous[1], vessels==following[1])
        return {"body": pose(age), "header": header_pose, "formula": pose(detail_age),
                "verdict": pose(detail_age, cue["retained_verdicts"], continues),
                "annotation": (0, anchor_pose[1])}

    @staticmethod
    def composite(target, layer, pose):
        dy, alpha = pose
        if layer is None or alpha<=0:
            return
        if alpha<1:
            layer = layer.copy()
            layer.putalpha(layer.getchannel("A").point(lambda v: round(v*alpha)))
        target.alpha_composite(layer, (0,dy))

    def annotate(self,im,panel,info,c):
        key, case_key = panel["key"],panel["scenario"]
        x,y,w,h = panel["rect"]
        vessels = info.get("vessels",{}) if info else {}
        aw,ah = info.get("size",(w,h)) if info else (w,h)
        def point(fund, mark):
            p = vessels.get(fund,{}).get(mark)
            return (x+w*p[0]/aw,y+h*p[1]/ah) if p is not None else None

        def leader(points,color):
            rule(im, [v for pt in points for v in pt], color, .75)

        if c["layout"]=="grid":
            if key=="summary4" and point("cash","h_front"):
                actual, floor = c["cash_reference_label"].splitlines()
                # Align both readings with their cash vessel. Its two surfaces are
                # too close to carry independent in-glass labels at phone size.
                cx,_ = point("cash","rim")
                label(im,cx,y-15,actual,15,MINT,500,"center")
                label(im,cx,y+7,floor,15,MUTED,500,"center")
            return
        if c["id"]=="drop":
            return
        split = c["layout"]=="split"
        balances = panel["balances"]
        case = self.data["scenarios"].get(case_key)
        is_flow = case and not key.endswith(("_market","_grow")) and (
            key.endswith("_release") or panel["progress"]>0)
        if key=="cash77":
            # The two cases share one glass. Label the actual surface and
            # floor on opposite sides so a two-wan gap can still be seen.
            if not point("cash","level_right") or not point("cash","h"):
                return
            now = self.film["cash_reference_example"]
            floor = self.data["parameters"]["H"]
            sx,sy = point("cash","level_right")
            cx,_ = point("cash","level")
            left = 2*cx-sx
            hx,hy = point("cash","h")
            leader([(left,sy),(left-10,sy-6),(left-20,sy-6)],MINT)
            label(im,left-24,sy,f"现金 {NUM(now)}万",18,MINT,500,"right")
            leader([(hx,hy),(hx+10,hy+7),(hx+20,hy+7)],GOLD)
            label(im,hx+24,hy+13,f"{NUM(floor)}万 底线",18,GOLD,500)
            return
        if key=="opening_full" and panel["progress"]<.97:
            return
        funds = [f for f in ("QQQ","QLD","cash") if f in (balances or vessels)]
        for fund in funds:
            base = point(fund,"base")
            if not base or not 24<=base[0]<=RIGHT:
                continue
            xx = base[0]
            target = {"asset_qqq":"QQQ","asset_qld":"QLD","asset_cash":"cash"}.get(c["id"])
            color = MUTED if target and target!=fund else COLORS[fund]
            name = NAMES[fund]
            if case_key.startswith("smart_") and fund=="QQQ" and not split:
                name += " 不动"
                color = MUTED
            val = NUM(round(balances[fund]+1.e-7,1))+"万" if fund in balances else ""
            if split:
                # Three mid-sized vessels have 99 px centre spacing. Spread
                # the outside columns just enough for "QQQ 122.5万" and a gap.
                xx += {"QQQ": -16, "cash": 16}.get(fund,0)
                label(im,xx,y+h+5,name+" "+val,16,color,500,"center")
                delta_y = y+h+25
            else:
                label(im,xx,522,name,18,color,500,"center")
                if val:
                    label(im,xx,550,val,23,PAPER,550,"center")
                delta_y = 577
            if is_flow and fund in (case["transfer"]["source"],case["transfer"]["destination"]):
                delta = round(balances[fund]-case["before"][fund],1)
                if delta:
                    change = ("+" if delta>0 else "−")+NUM(abs(delta))+"万"
                    label(im,xx,delta_y,change,16 if split else 18,
                          UP if delta>0 else GOLD,550,"center")

        # The transfer itself has a single numeric focus: balances and deltas.
        if c["id"].endswith("_flow") or c["id"].startswith("recall_"):
            return
        if case_key in ("ratio_up","ratio_down") and c["id"].endswith("_target") and point("QQQ","target"):
            tx,ty = point("QQQ","target")
            weight = self.data["parameters"]["qqq_target_weight"]*100
            label(im,tx-12,ty-7,NUM(weight)+"%",16,BLUE,550,"right")
            label(im,tx-12,ty+13,"目标线",16,BLUE,500,"right")
            leader([(tx-7,ty),(tx-3,ty)],BLUE)
            difference = round(balances["QQQ"]-case["after"]["QQQ"],1)
            if difference:
                rx,ry = point("QQQ","level_right")
                text = ("超出 +" if difference>0 else "缺口 −")+NUM(abs(difference))+"万"
                label(im,rx+12,ry-8,text,17,BLUE,550)
        if c["id"]=="smart_profit" and point("QLD","rim"):
            gain = balances["QLD"]-case["opening"]["QLD"]
            if gain>0:
                cx,rim_y = point("QLD","rim")
                label(im,cx,rim_y-14,"本年利润 +"+NUM(gain)+"万",17,GOLD,550,"center")
        if point("cash","h"):
            hx,hy = point("cash","h")
            text = NUM(self.data["parameters"]["H"])+"万 底线"
            size = 15 if split else 17
            width = measure(text,size,500)
            if hx+16+width<=RIGHT:
                # A disconnected horizontal tick here reads as a minus sign.
                label(im,hx+12,hy+size*.34,text,size,MINT,500)
            else:
                _,rim_y = point("cash","rim")
                label(im,min(RIGHT,hx+7),rim_y-14,text,size,MINT,500,"right")

    def draw_progress(self, im, frame):
        fps = self.film["fps"]
        seconds = frame//fps
        distance = min(abs(frame-f) for f in self.progress_accents)
        accent = max(0.,1-distance/fps)**2
        # Keep the settled ruler at one physical pixel and avoid busy chapter ticks.
        tail = max(0,self.film["total_frames"]-1-frame)
        gain = min(1,tail/self.cues[-1]["exit_frames"])
        if gain<=0:
            return
        alpha = round((58+46*accent)*gain)
        label(im,LEFT,794,f"{seconds//60}:{seconds%60:02d}",13,(180,190,200,alpha),460)
        start = 88
        tip = start+(RIGHT-start)*frame/(self.film["total_frames"]-1)
        rule(im,(start,789,RIGHT,789),(180,190,200,round((29+22*accent)*gain)),.5)
        rule(im,(start,789,tip,789),(205,223,217,alpha),.5)

    def overlay(self,frame,state=None,anchors=None):
        state = self.state(frame) if state is None else state
        cue = state["cue"]
        key = cue["id"]
        poses = self.poses(frame, cue)
        im = Image.new("RGBA",SIZE)
        self.composite(im,self.body_layer(key),poses["body"])
        if cue["layout"]=="card":
            return im
        self.composite(im,self.header_layer(key),poses["header"])
        annotation_alpha = poses["annotation"][1]
        if annotation_alpha>0:
            annotations = im if annotation_alpha==1 else Image.new("RGBA",SIZE)
            for index,panel in enumerate(state["panels"]):
                if isinstance(anchors,dict):
                    info = anchors.get(panel["key"],{})
                else:
                    info = anchors[index] if anchors and index<len(anchors) else {}
                self.annotate(annotations,panel,info.get("anchors",info),cue)
            if annotations is not im:
                self.composite(im,annotations,poses["annotation"])
        self.composite(im,self.formula_layer(key),poses["formula"])
        self.composite(im,self.verdict_layer(key),poses["verdict"])
        self.draw_progress(im,frame)
        return im


def audit(movie,path):
    path.parent.mkdir(exist_ok=True,parents=True)
    fps=movie.film["fps"]; fade=movie.film["fade_frames"]
    rows=[]
    def timecode(frame):
        sec,ff=divmod(frame,fps)
        mm,ss=divmod(sec,60)
        return f"{mm:02d}:{ss:02d}:{ff:02d}"
    previous=[]
    for c in movie.cues:
        for _,y,line,size,_,weight in movie.caption_plan(c["id"]):
            assert measure(line,size,weight)<=RIGHT-LEFT and y+4<=CAPTION_BOTTOM,(c["id"],line)
        assert c["retained_verdicts"]==bool(c["verdicts"] and c["verdicts"]==previous)
        previous=c["verdicts"]
        components=movie.audit_content(c)
        if not components:continue
        retained="\n".join(verdict_text(v) for v in previous) if c["retained_verdicts"] else ""
        content="\n".join(value for role,value in components)
        count=len("".join(content.split()))
        has_detail = bool(c["formula"] or (c["verdicts"] and not c["retained_verdicts"]))
        required=round(max(3.,count*.30+(1.2 if has_detail else 0.),
                           6. if c["layout"] in ("split","grid") else 0.),2)
        if c["layout"]=="card":
            required = round(max(3.,count*.16),2)
        assert count==c["new_characters"] and abs(c["required_seconds"]-required)<1e-8
        formula_entry=c["start"]+c["reveal_delay_frames"]
        last_opaque=formula_entry+fade
        opaque_end=c["end"]-c["exit_frames"]
        full=(opaque_end-last_opaque)/fps
        rows.append((c["id"],timecode(c["start"]),timecode(c["end"]),content,retained,count,
                     f"{required:.3f}",c["start"],c["start"] if c["lines"] else "",
                     formula_entry if has_detail else "",f"{c['reveal_delay_frames']/fps:.3f}",
                     last_opaque,opaque_end,c["end"],f"{(c['end']-c['start'])/fps:.3f}",f"{full:.3f}",
                     "通过" if full+1e-7>=required else "需调整"))
    bad=[r for r in rows if r[-1]!="通过"]
    if bad:raise ValueError(bad)
    with path.open("w",encoding="utf-8-sig",newline="") as out:
        writer=csv.writer(out)
        writer.writerow(("字幕编号","入点（分:秒:帧）","出点（分:秒:帧）","同屏新增文字","原样保留判断式",
                         "同屏新字数","合并所需秒","入帧（含）","正文入帧","公式判断入帧","公式判断延迟秒",
                         "最迟完全显现帧","有效阅读截止帧（不含）","出帧（不含）","停留秒","有效合并停留秒","结果"))
        writer.writerows(rows)
    return rows


if __name__=="__main__":
    data=json.loads((ROOT/"timeline.json").read_text(encoding="utf-8"))
    m=Movie(data)
    rows=audit(m,ROOT/"deliverables"/"apple-polish-v3"/"字幕停留时长自查.csv")
    print("Cues",len(m.cues),"audited text groups",len(rows),"frames",m.film["total_frames"])
