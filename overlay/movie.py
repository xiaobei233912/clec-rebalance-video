"""Draw the editable 540 × 960 editorial overlay and audit its actual frame holds."""
import argparse
import bisect
import csv
import json
import math
import re
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageFilter


ROOT = Path(__file__).resolve().parents[1]
SIZE = (540, 960)
PAPER, MUTED = "#EDEFF3", "#8A93A3"
BLUE, GOLD, MINT = "#6FA8FF", "#F2B544", "#CFE8E0"
UP, DOWN = "#5FD49A", "#FF6B6B"
COLORS = {"QQQ": BLUE, "QLD": GOLD, "cash": MINT}
NAMES = {"QQQ": "QQQ", "QLD": "QLD", "cash": "现金"}
NUM = lambda v: f"{v:.1f}".rstrip("0").rstrip(".")
FONTFILES = {"han": ROOT/"assets/fonts/SourceHanSansSC-VF.otf",
             "roman": ROOT/"work/fonts/Inter.ttf", "italic": ROOT/"work/fonts/Inter-Italic.ttf"}
SUMMARY = ("恢复 70/30 比例", "涨转利润，跌补定额", "现金不足，QQQ 补", "现金够，利润转 QQQ")


@lru_cache(maxsize=128)
def face(name, px, weight):
    f = ImageFont.truetype(str(FONTFILES[name]),px)
    f.set_variation_by_axes([weight] if name=="han" else [min(32,max(14,px)),weight])
    return f


def runs(text, size, weight):
    # Store a real U+2080 in the copy. Render it as an unslashed regular 0 at
    # 60% em with a lowered baseline; a pre-sized subscript glyph would shrink twice.
    for s in re.findall(r"₀|[\u2e80-\uffef]+|[A-Za-z]+|[^A-Za-z\u2e80-\uffef₀]+",text):
        if s=="₀":
            yield "0",face("roman",round(22*.6),400),round(size*.16)
        elif ord(s[0])>=0x2e80:
            yield s,face("han",size,weight),0
        else:
            yield s,face("italic" if s in ("A","C","D","E","H","P","S","T") else "roman",size,weight),0


@lru_cache(maxsize=4500)
def glyph(text,size,color,weight):
    parts = list(runs(text,size,weight))
    w = sum(f.getlength(t) for t,f,_ in parts)
    im = Image.new("RGBA",(int(math.ceil(w))+8,size*3))
    draw = ImageDraw.Draw(im)
    base=size*2
    x=4
    for t,f,offset in parts:
        draw.text((x,base+offset),t,anchor="ls",font=f,fill=color)
        x+=f.getlength(t)
    return im,w,base


def label(im,x,y,text,size=22,color=PAPER,weight=400,align="left"):
    if not text:
        return
    stamp,width,baseline=glyph(str(text),size,color,weight)
    offset={"left":0,"right":width,"center":width/2}[align]
    im.alpha_composite(stamp,(round(x-offset-4),round(y-baseline)))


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
    return v.get("label","") + v["text"] + (" ✓" if v["result"] else " ×")


class Movie:
    def __init__(self,timeline):
        self.data=timeline
        self.film=timeline["film"]
        self.cues=self.film["cues"]
        self.starts=[c["start"] for c in self.cues]
        self.byid={c["id"]:c for c in self.cues}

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
        """Text actually presented to read, excluding titles and live asset readouts."""
        items=[]
        if c["lines"]:
            items.append(("正文","".join(c["lines"])))
        if c["formula"]:items.append(("公式",c["formula"]))
        if c.get("note"):items.append(("注释",c["note"]))
        if not c["retained_verdicts"]:
            for v in c["verdicts"]:
                items.append(("判断式", verdict_text(v)))
        if c["id"]=="summary":
            items.extend(("总结",x) for x in SUMMARY)
            items.append(("参考线标注",c["cash_reference_label"]))
        return items

    @lru_cache(maxsize=48)
    def body_layer(self,key):
        c=self.byid[key]
        im=Image.new("RGBA",SIZE)
        if key=="drop":return im
        chapter=c["chapter"]
        layout=c["layout"]
        draw=ImageDraw.Draw(im)
        if key=="recall_down":
            label(im,38,701,c["lines"][0],22)
            return im
        if key=="smart_profit":
            label(im,38,635,c["lines"][0],22)
            return im
        if key=="opening_title":
            label(im,38,641,c["heading"],36,PAPER,500)
        else:
            kicker=("资产与规则" if chapter==1 else "总结对比" if chapter==6 else
                    f"方法 {chapter-1}" + ("   /   进阶了解" if chapter in (4,5) else ""))
            label(im,38,110,kicker,16,MUTED)
            label(im,38,161,c["heading"],36,PAPER,500)
            basekey=scenario_for(c["segments"][0]["keys"][0])
            p=self.data["scenarios"].get(basekey)
            if p and key!="cash77":
                v=p["annual_pct"]; sign="+" if v>0 else "−"
                label(im,464,110,f"QQQ {sign}{abs(v)}%",20,UP if v>0 else DOWN,align="right")
        if layout=="grid":
            for i,(x,y,w,h) in enumerate(self.film["rects"]["grid"]):
                draw.line((x+7,y-37,x+w-13,y-37),fill=(138,147,163,90),width=1)
                label(im,x+7,y-12,f"方法 {i+1}",16,MUTED)
                label(im,x+7,y+h+34,SUMMARY[i],20)
        elif key!="cash77":
            sy=695 if layout=="split" else 689 if key=="opening_title" else 635
            if layout=="split":
                for j,(k,r) in enumerate(zip(c["segments"][0]["keys"],self.film["rects"]["split"])):
                    p=self.data["scenarios"][scenario_for(k)]
                    y=r[1]-10
                    label(im,38,y,f"现金 {NUM(p['before']['cash'])} 万",20,weight=500)
                sy=701
            elif key!="opening_title":
                draw.line((38,594,464,594),fill=(138,147,163,86),width=1)
            for j,line in enumerate(c["lines"]):label(im,38,sy+j*29,line,22)
        return im

    @lru_cache(maxsize=48)
    def formula_layer(self,key):
        c=self.byid[key]
        if not c["formula"]:
            return None
        im=Image.new("RGBA",SIZE)
        y=(701 if c["layout"]=="split" else 635)+len(c["lines"])*29+10
        label(im,38,y,c["formula"],20,MINT)
        if c.get("note"):
            label(im,38,y+29,c["note"],16,MUTED,400)
        return im

    @lru_cache(maxsize=48)
    def verdict_layer(self,key):
        c=self.byid[key]
        if not c["verdicts"]:
            return None
        im=Image.new("RGBA",SIZE)
        for index,v in enumerate(c["verdicts"]):
            if c["id"]=="cash77":
                y=(620,690)[index]
                label(im,38,y,v["label"],20,MUTED)
                label(im,147,y,v["text"],22)
                x,size=465,24
            else:
                y=self.film["rects"]["split"][index][1]-10
                label(im,433,y,v["text"],19,align="right")
                x,size=463,22
            label(im,x,y,"✓" if v["result"] else "×",size,UP if v["result"] else DOWN,align="right")
        return im

    def copy_layer(self,key):
        """Reference copy at full opacity, used by the decoded movie audit."""
        image=self.body_layer(key).copy()
        for layer in (self.formula_layer(key),self.verdict_layer(key)):
            if layer is not None:image.alpha_composite(layer)
        return image

    def reveal(self,layer,age):
        if layer is None or age<0:
            return None
        length=self.film["fade_frames"]
        if age>=length:
            return layer
        u=age/length
        layer=layer.filter(ImageFilter.GaussianBlur(2.5*(1-u)))
        layer.putalpha(layer.getchannel("A").point(lambda n:round(n*u)))
        return layer

    def annotate(self,im,panel,info,c):
        key=panel["key"]; x,y,w,h=panel["rect"]
        vessels=info.get("vessels",{}) if info else {}
        aw,ah=info.get("size",(w,h)) if info else (w,h)
        def point(fund,place,fallback):
            p=vessels.get(fund,{}).get(place)
            return (x+w*p[0]/aw,y+h*p[1]/ah) if p else fallback
        if c["layout"]=="grid":
            cash=vessels.get("cash",{})
            if key=="summary4" and "h_front" in cash:
                texts = c['cash_reference_label'].splitlines()
                marks = (('level', 'level_right', MINT), ('h_front', 'h', MUTED))
                for text, (front, side, color) in zip(texts, marks, strict=True):
                    center, fy = point('cash', front, (0,0))
                    right, sy = point('cash', side, (0,0))
                    contact_x = center - .60*(right-center)
                    contact_y = sy + .80*(fy-sy)
                    # These tiny leaders terminate on the same face of the cylinder.
                    end_x = center - (right-center)
                    ImageDraw.Draw(im).line((end_x+1,contact_y,contact_x,contact_y),fill=color,width=1)
                    # A narrow typographic space clears the QLD wall at phone size.
                    label(im,end_x,contact_y+4,text.replace(' ', '\u200a'),13,color,align='right')
            return
        if c["id"]=="drop":return
        if key=="cash77":
            return
        balances=panel["balances"]
        funds=list(balances) or ["QQQ","QLD","cash"]
        # Preserve visual order even if source 'opening' inserted cash before QLD.
        funds=[f for f in ("QQQ","QLD","cash") if f in funds]
        split=c["layout"]=="split"
        if c["id"] in ("recall_up","recall_down"):return
        if key=="opening_full" and panel["progress"]<.88:return
        is_setup=key.startswith("setup")
        for i,fund in enumerate(funds):
            xx,_=point(fund,"base",(x+w*(i+.55)/(len(funds)+.1),y+h))
            if not 24<=xx<=450:continue
            label_y=514 if key=="opening_full" else y+h+(4 if split else 5)
            name=NAMES[fund]
            if not split and c["chapter"]==3 and fund=="QQQ":name="QQQ 不动"
            val=NUM(round(balances[fund]+1.e-7,1)) if balances else None
            target={"asset_qqq":"QQQ","asset_qld":"QLD","asset_cash":"cash","profit":"QLD","dose":"cash","reserve":"cash"}.get(c["id"])
            col=(MUTED if (target and target!=fund) or (fund=="QQQ" and c["chapter"]==3) else COLORS[fund])
            text=(name+" "+val) if split and val else name
            label(im,xx,label_y,text,16,col,align="center")
            if val and not split:label(im,xx,label_y+24,val,20,align="center")
        if key=="setup_H" or split:
            hpoint=vessels.get("cash",{}).get("h")
            if hpoint:
                hx,hy=point("cash","h",(0,0))
                if hx+31>464:
                    left=vessels["cash"].get("bounds",[[hpoint[0]-64,0]])[0][0]
                    hx=x+w*left/aw
                    ImageDraw.Draw(im).line((hx-10,hy,hx-2,hy),fill=MINT,width=1)
                    label(im,hx-14,hy+4,"H",16,MINT,align="right")
                else:
                    ImageDraw.Draw(im).line((hx+2,hy,hx+10,hy),fill=MINT,width=1)
                    label(im,hx+14,hy+4,"H",16,MINT)
        if key in ("setup_D","setup_H") or panel["scenario"]=="smart_down" and not key.endswith("_market"):
            if info and info.get("capsule") and not key.startswith("setup_H"):
                cx,cy=info["capsule"]
                label(im,x+w*cx/aw-2,y+h*cy/ah-17,"D",17,MINT,align="center")
        if panel["scenario"] in ("ratio_up","ratio_down") and c["id"] in (
                "ratio_up_target","ratio_down_target","ratio_up_flow","ratio_down_flow"):
            case=self.data["scenarios"][panel["scenario"]]
            tgt=case["after"]["QQQ"]; now=balances["QQQ"]
            lt,ly=point("QQQ","target",(x+w*.20,y+h*.47))
            rx,ry=point("QQQ","target_right",(x+w*.36,ly))
            # The scale projection on the right is fixed; level_right varies
            # with the moving charge. Fall back to the verified height scale.
            right=vessels.get("QQQ",{}).get("level_right")
            if right:
                _,yy=point("QQQ","level_right",(rx,ry))
            else:yy=ry-(now-tgt)*w*.003
            draw=ImageDraw.Draw(im)
            label(im,max(7,lt-5),ly-5,f"目标 {NUM(tgt)}",16,BLUE,align="right")
            draw.line((max(4,lt-72),ly,lt,ly),fill=BLUE,width=1)
            if abs(now-tgt)>.09 and c["id"].endswith("target"):
                bx=rx+8; top=min(yy,ry); bottom=max(yy,ry)
                draw.line(((bx-4,top),(bx,top),(bx,bottom),(bx-4,bottom)),fill=BLUE,width=1)
                name="超出" if now>tgt else "缺口"
                label(im,bx+5,top-8,f"{name} {NUM(case['transfer']['amount'])}",16,BLUE)

    def overlay(self,frame,state=None,anchors=None):
        s=self.state(frame) if state is None else state
        c=s["cue"]
        if c["id"]=="drop":return Image.new("RGBA",SIZE)
        im=self.body_layer(c["id"]).copy()
        if c["id"]=="smart_profit":
            return self.reveal(im, frame-c["start"])
        if c["id"] in ("ratio_idea","smart_idea","defense_idea","active_result"):
            y=701 if c["layout"]=="split" else 635
            text=c["lines"][0]
            width=glyph(text,22,PAPER,400)[1]
            advance=ease(max(0,min(1,(frame-c["start"]-12)/20)))
            if advance>0:
                ImageDraw.Draw(im).line((38,y+6,38+width*advance,y+6),fill=(207,232,224,160),width=1)
        for i,p in enumerate(s["panels"]):
            info=((anchors or {}).get(p["key"],{}) if isinstance(anchors,dict)
                  else anchors[i] if anchors and i<len(anchors) else {})
            self.annotate(im,p,info.get("anchors",info),c)
        age=frame-c["start"]
        im=self.reveal(im,age)
        detail_age=age-c["reveal_delay_frames"]
        formula=self.reveal(self.formula_layer(c["id"]),detail_age)
        if formula is not None:im.alpha_composite(formula)
        verdict=self.verdict_layer(c["id"])
        if not c["retained_verdicts"]:
            verdict=self.reveal(verdict,detail_age)
        if verdict is not None:im.alpha_composite(verdict)
        if c["id"]=="recall_down":return im
        seconds=frame//self.film["fps"]
        total=round(self.film["total_frames"]/self.film["fps"])
        label(im,38,795,f"{seconds//60}:{seconds%60:02d}   /   {total//60}:{total%60:02d}",16,MUTED)
        d=ImageDraw.Draw(im)
        d.line((177,789,464,789),fill=(138,147,163,105),width=1)
        d.line((177,789,177+round(287*frame/(self.film["total_frames"]-1)),789),fill=MINT,width=1)
        for v in self.film["chapter_starts"][:-1]:
            xx=177+round(287*v/self.film["total_frames"])
            d.line((xx,787,xx,791),fill=MUTED,width=1)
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
        assert len(c["lines"])<=2
        for line in c["lines"]:assert len(re.findall(r"[\u3400-\u9fff]",line))<=14,(c["id"],line)
        assert c["retained_verdicts"]==bool(c["verdicts"] and c["verdicts"]==previous)
        previous=c["verdicts"]
        components=movie.audit_content(c)
        if not components:continue
        retained="\n".join(verdict_text(v) for v in previous) if c["retained_verdicts"] else ""
        content="\n".join(value for role,value in components)
        count=len("".join(content.split()))
        required=max(2.,count*.22)
        assert count==c["new_characters"] and abs(c["required_seconds"]-required)<1e-8
        formula_entry=c["start"]+c["reveal_delay_frames"]
        last_opaque=formula_entry+fade
        opaque_end=c["end"]-(30 if c["id"]=="summary" else 0)
        full=(opaque_end-last_opaque)/fps
        has_detail=c["formula"] or (c["verdicts"] and not c["retained_verdicts"])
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
    rows=audit(m,ROOT/"deliverables"/"stage3-r3"/"字幕停留时长自查.csv")
    print("Cues",len(m.cues),"audited text groups",len(rows),"frames",m.film["total_frames"])
