"""Build editable caption and background passes; export five matched A/B review sheets.

python overlay/phase3_stills.py layers
blender -b --python-exit-code 1 --python-expr "import runpy; fn=runpy.run_path('overlay/composite.py')['composite']; [fn(f'{i:02}', 'stage3') for i in range(1,6)]"
python overlay/phase3_stills.py comparison
"""
import argparse
import json
from pathlib import Path
import runpy
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import style_v2 as prior
import style_frames as base

ROOT = HERE.parent
WORK = ROOT / "work/stage3"
PLATES = WORK / "plates"
OUT = ROOT / "deliverables/stage3"


class TypeLayer(prior.TypeLayer):
    def numeric_subscript(self, x, baseline, size, color):
        # Select the normal Inter 0 at 60% of the 44px body, not a pre-scaled
        # subscript glyph. The default cmap has no OpenType zero substitution.
        return self.label(x+1, baseline+6, "0", round(44*.60), color, weight=400) + 1


def ratio_bracket(layer, panel, vessel, offset_y):
    tx, target_y = vessel["target_right"]
    _, actual_y = vessel["level_right"]
    y0,y1 = sorted((target_y+offset_y, actual_y+offset_y))
    x = round(tx+15)
    layer.line([(x-8,y0),(x,y0),(x,y1),(x-8,y1)],base.BLUE,245,2)
    label = ("超出 " if panel["transfer"]["source"] == "QQQ" else "缺口 ")
    label += base.fnum(panel["transfer"]["amount"])
    layer.line([(x, y0),(x+19,y0-28),(x+35,y0-28)], base.BLUE,165,1)
    layer.label(x+40, y0-20, label, 32, base.BLUE)


def uniform_stage(underlay, panel, x, y):
    """Composite the photographed object/reflection radiance on one continuous stage.

    Side strips, outside all glass, give the empty cyclorama reading at
    each scanline. Subtracting that reading transfers the signed shadow and
    reflection residuals; the source panel has no rectangular pedestal.
    """
    radiance=np.asarray(panel.convert("RGB"),dtype=np.float32)
    w,h=panel.size
    empty=np.median(np.concatenate([radiance[:,:8],radiance[:,-8:]],axis=1),axis=1)[:,None,:]
    contrast=radiance-empty
    yy,xx=np.ogrid[:h,:w]
    fade=np.clip(np.minimum.reduce(np.broadcast_arrays(xx/15.,(w-1-xx)/15.,
                                                       yy/15.,(h-1-yy)/20.)),0.,1.)
    local=np.asarray(underlay.crop((x,y,x+w,y+h)),dtype=np.float32)
    result=np.clip(local+contrast*fade[:,:,None],0,255).round().astype("uint8")
    underlay.paste(Image.fromarray(result),(x,y))


def summary(layer,panels,params):
    layer.label(prior.LEFT,235,"总结对比",32,base.MUTED)
    layer.label(prior.LEFT,345,"四种方法，四选一",72,weight=500)
    w=round(params["qqq_target_weight"]*100)
    captions=(f"恢复 {w}/{100-w} 比例","涨转利润，跌补定额",
              "现金不足，QQQ 补","现金够，利润转 QQQ")
    for i,(p,caption) in enumerate(zip(panels,captions)):
        x=prior.LEFT if i%2==0 else 512
        y=498 if i<2 else 1030
        layer.line([(x,y-48),(x+400,y-48)],alpha=75)
        layer.label(x,y,f"方法 {p['method']}",32,base.MUTED)
        layer.label(x,y+398,caption,44)


def layers(key, timeline):
    anchors={}
    plate,layer=base.background(),TypeLayer()
    for part,x,y in prior.PANELS[key]:
        anchors[part]=json.loads((PLATES/f"{part}.json").read_text(encoding="utf-8"))
        if key=="05":
            with Image.open(PLATES/f"{part}.png") as panel:
                uniform_stage(plate,panel,x,y)
        else:
            prior.place(plate,PLATES/f"{part}.png",x,y,anchors[part])
    panels=timeline["style_frames_v2"][key]["panels"]
    params=timeline["parameters"]
    if key=="01":
        base.overview(layer,panels[0],anchors[key])
    elif key=="02":
        offset=prior.PANELS[key][0][2]
        prior.method1(layer,panels[0],anchors[key],params,offset)
        ratio_bracket(layer,panels[0],anchors[key]["vessels"]["QQQ"],offset)
    elif key=="03":
        prior.method2(layer,panels[0],anchors[key],params,prior.PANELS[key][0][2])
    elif key=="04":
        prior.method3(layer,panels,anchors)
    else:
        summary(layer,panels,params)
    base.save(plate,WORK/"composite"/f"{key}.png")
    base.save(layer.finish(),WORK/"type"/f"{key}.png")


def comparison(key):
    name=f"{key}.png"
    with Image.open(ROOT/"deliverables/v2/stills"/name) as original, Image.open(OUT/"stills"/name) as revised:
        assert original.size==revised.size==(1080,1920)
        board=Image.new("RGB",(2160,2016),base.WHITE)
        board.paste(original,(0,96))
        board.paste(revised,(1080,96))
        font=ImageFont.truetype(str(base.FONTS["zh"]),36)
        caption=ImageDraw.Draw(board)
        for x,title in [(0,"阶段 2 · 已确认第二版"),(1080,"阶段 3 · 修订")]:
            caption.text((x+48,48),title,font=font,anchor="lm",fill="#07080B")
        base.save(board,OUT/"comparison"/name)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action",choices=("layers","comparison"))
    parser.add_argument("frames",nargs="*",default=list(prior.PANELS))
    args=parser.parse_args()
    data=json.loads((ROOT/"timeline.json").read_text(encoding="utf-8-sig"))
    if data!=runpy.run_path(str(ROOT/"numbers.py"))["timeline"]():
        raise ValueError("Timeline values differ from numbers.py")
    for key in args.frames:
        if args.action=="layers":
            layers(key,data)
        else:
            comparison(key)
