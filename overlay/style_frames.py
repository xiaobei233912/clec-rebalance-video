"""Rasterize editable 2D titles and assemble the nine Blender passes into five plates.

Usage: python overlay/style_frames.py layers 01 02 03 04 05
       python overlay/style_frames.py safety 01 02 03 04 05
Dependencies: Pillow, NumPy. Build work/fonts once with tabular_fonts.py.
"""
import argparse
from functools import lru_cache
import json
from pathlib import Path
import re
import runpy

import numpy as np
from PIL import Image, ImageColor, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "work"
PLATES = WORK / "plates"
OUT = ROOT / "deliverables"
W, H = 1080, 1920
S = 2
WHITE, MUTED = "#EDEFF3", "#8A93A3"
BLUE, GOLD, MINT = "#6FA8FF", "#F2B544", "#CFE8E0"
UP, DOWN = "#5FD49A", "#FF6B6B"
COLORS = {"QQQ": BLUE, "QLD": GOLD, "cash": MINT}
NAMES = {"QQQ": "QQQ", "QLD": "QLD", "cash": "现金"}
LEFT, RIGHT = 76, 938
FONTS = {
    "zh": ROOT / "assets/fonts/SourceHanSansSC-VF.otf",
    "latin": WORK / "fonts/Inter.ttf",
    "italic": WORK / "fonts/Inter-Italic.ttf",
}


def rgba(color, alpha=255):
    return (*ImageColor.getrgb(color), alpha)


@lru_cache(maxsize=128)
def face(family, size, weight):
    f = ImageFont.truetype(str(FONTS[family]), size * S)
    f.set_variation_by_axes([weight] if family == "zh" else [min(32, size), weight])
    return f


def runs(value):
    # Mark a formula variable with braces to use the actual italic font.
    for tok in re.findall(r"\{[^}]+\}|[\u2e80-\uffef]+|[^\u2e80-\uffef{}]+", value):
        if tok.startswith("{"):
            yield "italic", tok[1:-1]
        else:
            yield ("zh" if ord(tok[0]) >= 0x2E80 else "latin"), tok


class TypeLayer:
    def __init__(self):
        self.im = Image.new("RGBA", (W * S, H * S))
        self.draw = ImageDraw.Draw(self.im)
        self.boxes = []

    def label(self, x, baseline, value, size=44, color=WHITE, weight=400, align="left"):
        parts = [(face(f, size, weight), t) for f, t in runs(value)]
        width = sum(f.getlength(t) for f, t in parts)
        start = x * S - {"left": 0, "center": width / 2, "right": width}[align]
        b = baseline * S
        for font, string in parts:
            bounds = self.draw.textbbox((start, b), string, font=font, anchor="ls")
            self.draw.text((start, b), string, font=font, anchor="ls", fill=color)
            self.boxes.append(tuple(round(i / S, 1) for i in bounds))
            start += font.getlength(string)
        return width / S

    def line(self, coords, color=MUTED, alpha=80, width=1):
        self.draw.line([(round(x*S), round(y*S)) for x, y in coords],
                       fill=rgba(color, alpha), width=round(width*S), joint="curve")

    def arc(self, box, start, end, color, width=2, alpha=255):
        self.draw.arc([round(v*S) for v in box], start, end,
                      fill=rgba(color, alpha), width=round(width*S))

    def header(self, method, title, annual_pct, advanced=False):
        self.label(LEFT, 235, f"方法 {method}" + ("   /   进阶了解" if advanced else ""),
                   32, MUTED)
        hue = UP if annual_pct > 0 else DOWN
        # Annual dial. Its single needle denotes the QQQ year's direction.
        self.arc((650, 201, 697, 248), 188, 352, MUTED, 2, 155)
        self.line([(673.5, 224), (686, 208 if annual_pct > 0 else 237)], hue, width=3)
        self.label(RIGHT, 235, f"QQQ {annual_pct:+d}%", 40, hue, align="right")
        self.label(LEFT, 345, title, 72, weight=500)

    def rule(self, y):
        self.line([(LEFT, y), (RIGHT, y)], alpha=72)

    def finish(self):
        for left, top, right, bottom in self.boxes:
            if left < 0 or top < 160 or right > 960 or bottom > 1600:
                raise ValueError(f"字幕越出安全区 {(left, top, right, bottom)}")
        return self.im.resize((W, H), Image.Resampling.LANCZOS)


def background():
    yy, xx = np.ogrid[:H, :W]
    r = ((xx-505)/810)**2 + ((yy-740)/1050)**2
    f = np.exp(-1.7*r)[:, :, None]
    noise = np.random.default_rng(77).normal(0, 0.36, (H,W,1))
    lo, hi = np.array([7, 8, 11]), np.array([14,17,23])
    return Image.fromarray(np.rint(lo + f*(hi-lo) + noise).clip(0,255).astype("uint8"))


def place(plate, key, x, y):
    panel = Image.open(PLATES / f"{key}.png").convert("RGB")
    w,h = panel.size
    yy,xx = np.ogrid[:h,:w]
    # Only feather distant set edges in the studio void. Rendered subject remains opaque.
    def ramp(value):
        t = np.clip(value, 0, 1)
        return t*t*(3-2*t)
    ay = ramp(yy/(h*.16)) * ramp((h-1-yy)/(h*.23))
    ax = 1 if w == W else ramp(xx/(w*.23))*ramp((w-1-xx)/(w*.23))
    mask = Image.fromarray(np.uint8(255*np.broadcast_to(ax*ay,(h,w))))
    plate.paste(panel, (x,y), mask)


def fnum(n):
    return f"{n:g}"


def overview(layer, panel, anchors):
    label_vessels(layer, panel, anchors, 1028, amounts=False)
    layer.rule(1140)
    layer.label(LEFT, 1270, "四种再平衡方式", 72, weight=500)
    layer.label(LEFT, 1388, "同样的三种资产，", 44)
    layer.label(LEFT, 1454, "不同的调仓规则。", 44)


def label_vessels(layer, panel, anchors, baseline, amounts=True, inactive=False):
    for key, pos in anchors["vessels"].items():
        x = pos["base"][0]
        txt = "QQQ 不动" if key == "QQQ" and inactive else NAMES[key]
        layer.label(x, baseline, txt, 32 if amounts else 40,
                    MUTED if key == "QQQ" and inactive else COLORS[key], align="center")
        if amounts:
            layer.label(x, baseline+59, fnum(panel["balances"][key]), 40, align="center")


def method1(layer, p, anchors, params, offset):
    layer.header(1, "全组合比例再平衡", p["annual_pct"])
    layer.label(LEFT, 415, "调仓中余额（万）", 32, MUTED)
    label_vessels(layer, p, anchors, 1028)
    target = anchors["vessels"]["QQQ"]["target"]
    target_x, target_y = target[0], target[1] + offset
    weight = f"{params['qqq_target_weight']:.0%}"
    # Place the datum at the camera-projected target height.
    layer.line([(77, target_y), (target_x, target_y)], BLUE, 115, 1)
    layer.label(LEFT, target_y-13, weight, 32, BLUE)
    layer.rule(1160)
    layer.label(LEFT, 1251, "超出目标的部分转入现金", 44)
    layer.label(LEFT, 1347, f"目标 QQQ = {fnum(p['total'])} × {weight} = {fnum(p['after']['QQQ'])}", 40)
    layer.label(LEFT, 1464, f"本次转出  {fnum(p['transfer']['amount'])} 万", 40, BLUE)


def method2(layer, p, anchors, params):
    layer.header(2, "聪明再平衡", p["annual_pct"])
    layer.label(LEFT, 415, "调仓中余额（万）", 32, MUTED)
    label_vessels(layer, p, anchors, 1028, inactive=True)
    x,y = anchors["capsule"]
    y += 345
    layer.label(x, y-84, "← {D}", 32, MINT, align="center")
    layer.line([(x,y-67),(x,y-23)], MINT, 180)
    layer.rule(1160)
    layer.label(LEFT, 1251, "从现金中拨出固定额度", 44)
    layer.label(LEFT, 1320, "补入 QLD", 44)
    layer.label(LEFT, 1458, f"{{D}} = {{A₀}} × 2% = {fnum(params['D'])} 万", 40, MINT)


def check_mark(layer, x, y, good):
    if good:
        layer.line([(x-9,y), (x-3,y+6), (x+11,y-10)], UP, width=3)
    else:
        layer.line([(x-7,y-7),(x+7,y+7)], DOWN, width=3)
        layer.line([(x-7,y+7),(x+7,y-7)], DOWN, width=3)


def method3(layer, panels, anchors):
    layer.header(3, "弹性 1.0 / 防守型", panels[0]["annual_pct"], True)
    layer.label(LEFT, 415, f"补入后，现金还够 {fnum(panels[0]['h'])} 万吗？", 44)
    for index, (p, key, y) in enumerate(zip(panels, ("04a","04b"), (505,1035))):
        good = p["transfer"]["source"] == "cash"
        layer.label(LEFT, y, "现金充足" if good else "现金不足", 44, weight=500)
        layer.label(RIGHT-46, y, p["formula"], 40, align="right")
        check_mark(layer, RIGHT-14, y-15, good)
        # Each band has its own projected H reference and corresponding funding decision.
        h_anchor = anchors[key]["vessels"]["cash"].get("h")
        if h_anchor:
            hx,hy = h_anchor
            hy += y+11
            layer.line([(hx+46,hy),(hx+75,hy)], MINT,145)
            layer.label(hx+83, hy+11, "{H}", 32, MINT)
        for asset, location in anchors[key]["vessels"].items():
            layer.label(location["base"][0]+40,y+363,NAMES[asset],32,
                        COLORS[asset],align="center")
        source = NAMES[p["transfer"]["source"]]
        layer.label(LEFT, y+430, f"{source}出资，补入 QLD", 44,
                    MINT if good else BLUE)
        if not good:
            layer.label(RIGHT, y+430, "现金阀门锁定", 32, MUTED, align="right")
        if index == 0:
            layer.rule(y+477)


def summary(layer, panels, params):
    layer.label(LEFT, 235, "总结对比", 32, MUTED)
    layer.label(LEFT, 345, "四种方法，四选一", 72, weight=500)
    w = round(params["qqq_target_weight"]*100)
    captions = [f"恢复 {w}/{100-w} 比例", "涨转利润，跌补定额",
                "现金不足，QQQ 补", "现金够，利润转 QQQ"]
    for i, (p, phrase) in enumerate(zip(panels, captions)):
        x = LEFT if i%2 == 0 else 527
        y = 498 if i < 2 else 1030
        layer.line([(x,y-48),(x+400,y-48)], alpha=75)
        layer.label(x, y, f"方法 {p['method']}", 32, MUTED)
        layer.label(x, y+398, phrase, 44)


def save(im, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path, compress_level=6)


def layers(key, timeline):
    anchors = {}
    panel_keys = {"01":["01"],"02":["02"],"03":["03"],"04":["04a","04b"],
                  "05":["05a","05b","05c","05d"]}[key]
    for panel_key in panel_keys:
        path = PLATES / f"{panel_key}.json"
        if path.exists():
            anchors[panel_key] = json.loads(path.read_text(encoding="utf-8"))
        elif (PLATES / "anchors.json").exists():
            anchors.update(json.loads((PLATES / "anchors.json").read_text(encoding="utf-8")))
    plate, type_layer = background(), TypeLayer()
    panels = timeline["style_frames"][key]["panels"]
    params = timeline["parameters"]
    if key == "01":
        place(plate, key, 0, 276)
        overview(type_layer, panels[0], anchors[key])
    elif key == "02":
        place(plate, key, 0, 345)
        method1(type_layer, panels[0], anchors[key], params, 345)
    elif key == "03":
        place(plate, key, 0, 345)
        method2(type_layer, panels[0], anchors[key], params)
    elif key == "04":
        for pk, y in zip(panel_keys, (516,1046)):
            place(plate, pk, 40, y)
        method3(type_layer, panels, anchors)
    else:
        for pk, (x,y) in zip(panel_keys, ((59,523),(509,523),(59,1055),(509,1055))):
            place(plate, pk, x, y)
        summary(type_layer, panels, params)
    titles = type_layer.finish()
    save(plate, WORK / "composite" / f"{key}.png")
    save(titles, WORK / "type" / f"{key}.png")
    save(Image.alpha_composite(plate.convert("RGBA"), titles).convert("RGB"),
         WORK / "preview" / f"{key}.png")


def safety_view(src, platform):
    gui = Image.new("RGBA",(W,H))
    d = ImageDraw.Draw(gui)
    d.rectangle((0,0,W,159), fill=rgba("#0E1117",200))
    d.rectangle((960,160,W,1599), fill=rgba("#0E1117",180))
    d.rectangle((0,1600,W,H), fill=rgba("#0E1117",217))
    for y in (159,1599):
        for x in range(0,W,20):
            d.line((x,y,x+11,y), fill=rgba(MINT,180), width=2)
    for y in range(160,1600,20):
        d.line((960,y,960,y+11),fill=rgba(MINT,180),width=2)
    def ui(x, y, value, size=32):
        font = face("zh",size,400).font_variant(size=size)
        d.text((x,y),value,fill=WHITE,font=font,anchor="lm")
    ui(48,79,platform+"   /   界面遮罩示意",40)
    ui(48,1658,"顶部 160 px    ·    右侧 120 px    ·    底部 320 px")
    if platform == "小红书":
        # Short-video surface: right-side interaction rail and bottom comment field.
        x = 1022
        d.ellipse((x-23,938,x+23,984),outline=WHITE,width=3)
        d.line([(x,1078),(x-19,1061),(x-19,1050),(x-9,1046),(x,1054),
                (x+9,1046),(x+19,1050),(x+19,1061),(x,1078)],fill=WHITE,width=3)
        d.rounded_rectangle((x-21,1150,x+21,1180),radius=10,outline=WHITE,width=3)
        d.line([(x-10,1180),(x-10,1188),(x+1,1180)],fill=WHITE,width=3)
        d.line([(x-15,1284),(x-15,1248),(x+15,1248),(x+15,1284),(x,1274),(x-15,1284)],
               fill=WHITE,width=3)
        d.rounded_rectangle((52,1774,822,1850),radius=38,outline=rgba(MUTED,160),width=2)
        ui(91,1809,"说点什么…")
    else:
        # Fullscreen video: transport, reply, repost, like and share controls.
        d.line((54,1744,1026,1744),fill=MUTED,width=3)
        d.ellipse((360,1738,372,1750),fill=WHITE)
        d.rounded_rectangle((78,1804,123,1834),radius=9,outline=WHITE,width=3)
        d.line([(86,1832),(86,1842),(98,1834)],fill=WHITE,width=3)
        d.line([(327,1820),(327,1808),(363,1808),(356,1801)],fill=WHITE,width=3)
        d.line([(365,1821),(365,1832),(329,1832),(336,1840)],fill=WHITE,width=3)
        x=601
        d.line([(x,1840),(x-18,1823),(x-18,1812),(x-9,1808),(x,1816),(x+9,1808),
                (x+18,1812),(x+18,1823),(x,1840)],fill=WHITE,width=3)
        d.line([(910,1830),(910,1799),(896,1814),(910,1799),(924,1814)],fill=WHITE,width=3)
        d.line([(891,1826),(891,1840),(929,1840),(929,1826)],fill=WHITE,width=3)
    return Image.alpha_composite(src.convert("RGBA"),gui).convert("RGB")


def safety(key):
    src = Image.open(OUT / "stills" / f"{key}.png")
    assert src.size == (W,H)
    sheet = Image.new("RGB",(W*2,H))
    for i, platform in enumerate(("小红书","X")):
        sheet.paste(safety_view(src, platform),(i*W,0))
    save(sheet, OUT / "safety" / f"{key}.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action",choices=("layers","safety"))
    parser.add_argument("frames",nargs="*",default=["01","02","03","04","05"])
    args = parser.parse_args()
    data = json.loads((ROOT/"timeline.json").read_text(encoding="utf-8-sig"))
    expected = runpy.run_path(str(ROOT / "numbers.py"))["timeline"]()
    if data != expected:
        raise ValueError("时间轴金额或场景与 numbers.py 的生成结果不一致。")
    for frame in args.frames:
        if args.action == "layers":
            layers(frame, data)
        else:
            safety(frame)
