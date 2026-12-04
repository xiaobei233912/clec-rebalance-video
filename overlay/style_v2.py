"""Second-edition captions and plate assembly. Uses the approved first-edition font and safety tools.

python overlay/style_v2.py layers [01 02 03 04 05]
python overlay/style_v2.py safety [01 02 03 04 05]
"""
import argparse
import io
import json
import math
from pathlib import Path
import runpy
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import style_frames as base

WORK = ROOT / "work/v2"
PLATES = WORK / "plates"
OUT = ROOT / "deliverables/v2"
LEFT, RIGHT = 76, 928
W, H, SCALE = base.W, base.H, base.S
PANELS = {
    "01": [("01", 0, 276)],
    "02": [("02", 0, 345)],
    "03": [("03", 0, 345)],
    "04": [("04a", 40, 516), ("04b", 40, 1046)],
    "05": [("05a", 59, 523), ("05b", 509, 523),
           ("05c", 59, 1055), ("05d", 509, 1055)],
}


class TypeLayer(base.TypeLayer):
    def header(self, method, title, annual_pct, advanced=False):
        self.label(LEFT, 235, f"方法 {method}" + ("   /   进阶了解" if advanced else ""),
                   32, base.MUTED)
        signed = f"{annual_pct:+d}".replace("-", "−")
        self.label(RIGHT, 235, f"QQQ {signed}%", 40,
                   base.UP if annual_pct > 0 else base.DOWN, align="right")
        self.label(LEFT, 345, title, 72, weight=500)

    def rule(self, y):
        self.line([(LEFT, y), (RIGHT, y)], alpha=72)

    def finish(self):
        image = super().finish()
        # The extra 24 px are measured to the first pixel of the reserved right rail.
        bounds = image.getchannel("A").getbbox()
        if not bounds or bounds[2] > 936:
            raise ValueError(f"标注距右侧互动区不足 24 px：{bounds}")
        return image

    def numeric_subscript(self, x, baseline, size, color):
        # Pillow's Windows build has no HarfBuzz. Select Inter's genuine OpenType
        # slashed subscript-zero glyph for U+2080 directly; keep the number upright.
        sys.path.insert(0, str(ROOT / "work/font-build"))
        from fontTools.ttLib import TTFont
        with TTFont(base.FONTS["latin"]) as font:
            for cmap in font["cmap"].tables:
                if cmap.isUnicode():
                    cmap.cmap[0x2080] = "zero.subs.slash"
            buffer = io.BytesIO()
            font.save(buffer)
        buffer.seek(0)
        glyph = ImageFont.truetype(buffer, size * SCALE)
        glyph.set_variation_by_axes([32, 500])
        xy = x * SCALE, baseline * SCALE
        self.draw.text(xy, "₀", fill=color, font=glyph, anchor="ls")
        self.boxes.append(tuple(v / SCALE for v in self.draw.textbbox(xy, "₀", font=glyph, anchor="ls")))
        return glyph.getlength("₀") / SCALE

    def verdict(self, x, baseline, allowed, size):
        # Scale the actual glyph ink to the height of the adjacent 40 px numerals.
        font = base.face("latin", size, 600)
        symbol = "✓" if allowed else "×"
        glyph = Image.new("RGBA", (size * SCALE * 2, size * SCALE * 2))
        ImageDraw.Draw(glyph).text((size*SCALE, size*SCALE), symbol, font=font,
                                   fill=base.UP if allowed else base.DOWN, anchor="ms")
        glyph = glyph.crop(glyph.getchannel("A").getbbox())
        number_height = -font.getbbox("7", anchor="ls")[1]
        glyph = glyph.resize((round(glyph.width * number_height / glyph.height), number_height),
                             Image.Resampling.LANCZOS)
        self.im.alpha_composite(glyph, (int(x*SCALE), int(baseline*SCALE-number_height)))


def place(plate, panel_path, x, y, anchors):
    with Image.open(panel_path) as source:
        panel = source.convert("RGB")
    w, h = panel.size
    yy, xx = np.ogrid[:h, :w]

    def ramp(value):
        t = np.clip(value, 0, 1)
        return t*t*(3-2*t)

    # Finish the feather outside every vessel. In particular the summary's outer
    # cylinders and the reflective glass heels retain the exact rendered values.
    boxes = [v["bounds"] for v in anchors["vessels"].values()]
    xmin = min(b[0][0] for b in boxes)
    xmax = max(b[1][0] for b in boxes)
    ymin = min(b[0][1] for b in boxes)
    ymax = max(b[1][1] for b in boxes)
    edges = (min(w*.12, xmin-12), min(w*.12, w-xmax-12),
             min(h*.14, ymin-12), min(h*.16, h-ymax-14))
    left, right, top, bottom = [max(2, extent) for extent in edges]
    ay = ramp(yy/top) * ramp((h-1-yy)/bottom)
    ax = 1 if w == W else ramp(xx/left) * ramp((w-1-xx)/right)
    mask = Image.fromarray(np.uint8(255*np.broadcast_to(ax*ay, (h, w))))
    plate.paste(panel, (x, y), mask)


def method1(layer, panel, anchor, params, plate_y):
    layer.header(1, "全组合比例再平衡", panel["annual_pct"])
    layer.label(LEFT, 415, "调仓前余额（万）", 32, base.MUTED)
    base.label_vessels(layer, panel, anchor, 1028)
    target_x, local_y = anchor["vessels"]["QQQ"]["target"]
    y = plate_y + local_y
    amount = base.fnum(panel["after"]["QQQ"])
    tag = f"目标 {amount}"
    width = sum(base.face(family, 32, 400).getlength(text) for family, text in base.runs(tag)) / SCALE
    x = min(LEFT, max(12, target_x - width - 10))
    layer.label(x, y - 11, tag, 32, base.BLUE)
    layer.line([(x, y), (target_x, y)], base.BLUE, 220, 2)
    weight = f"{params['qqq_target_weight']:.0%}"
    layer.rule(1160)
    move = panel["transfer"]
    up = move["source"] == "QQQ"
    layer.label(LEFT, 1251, "超出目标的部分转入现金" if up else "从现金补足目标缺口", 44)
    layer.label(LEFT, 1347, f"目标 QQQ = {base.fnum(panel['total'])} × {weight} = {amount}", 40)
    layer.label(LEFT, 1464, f"本次{'转出' if up else '补入'}  {base.fnum(move['amount'])} 万", 40, base.BLUE)


def method2(layer, panel, anchor, params, plate_y):
    layer.header(2, "聪明再平衡", panel["annual_pct"])
    layer.label(LEFT, 415, "调仓中余额（万）", 32, base.MUTED)
    base.label_vessels(layer, panel, anchor, 1028, inactive=True)
    x, local_y = anchor["capsule"]
    y = local_y + plate_y
    layer.label(x, y-84, "← {D}", 32, base.MINT, align="center")
    layer.line([(x, y-67), (x, y-26)], base.MINT, 180)
    layer.rule(1160)
    layer.label(LEFT, 1251, "从现金中拨出固定额度", 44)
    layer.label(LEFT, 1320, "补入 QLD", 44)
    baseline = 1458
    x = LEFT + layer.label(LEFT, baseline, "{D} = {A}", 40, base.MINT)
    x += layer.numeric_subscript(x, baseline, 46, base.MINT)
    layer.label(x, baseline, f" × 2% = {base.fnum(params['D'])} 万", 40, base.MINT)


def method3(layer, panels, anchors):
    layer.header(3, "弹性 1.0 / 防守型", panels[0]["annual_pct"], True)
    layer.label(LEFT, 415, f"补入后，现金还够 {base.fnum(panels[0]['h'])} 万吗？", 44)
    for index, (p, layout) in enumerate(zip(panels, PANELS["04"])):
        key, dx, dy = layout
        y = dy - 11
        good = p["transfer"]["source"] == "cash"
        # The check means the cash funding test passed. Keep it with the state
        # label so a cross does not negate the correct numerical '<' comparison.
        layer.verdict(LEFT, y, good, 40)
        layer.label(LEFT+52, y, "现金充足" if good else "现金不足", 44, weight=500)
        layer.label(RIGHT, y, p["formula"], 40, align="right")
        v = anchors[key]["vessels"]
        hx, local_y = v["cash"]["h"]
        hx, hy = hx+dx, local_y+dy
        layer.line([(hx+4, hy), (hx+29, hy)], base.MINT, 190, 1)
        layer.label(hx+35, hy+10, "{H}", 32, base.MINT)
        for asset, loc in v.items():
            layer.label(loc["base"][0]+dx, y+363, base.NAMES[asset], 32,
                        base.COLORS[asset], align="center")
        layer.label(LEFT, y+430, "现金出资，补入 QLD" if good else "QQQ 出资，补入 QLD",
                    44, base.MINT if good else base.BLUE)
        if good:
            layer.rule(y+477)
        else:
            layer.label(RIGHT, y+430, "现金阀门锁定", 32, base.MUTED, align="right")


def summary(layer, panels, params, anchors):
    layer.label(LEFT, 235, "总结对比", 32, base.MUTED)
    layer.label(LEFT, 345, "四种方法，四选一", 72, weight=500)
    w = round(params["qqq_target_weight"] * 100)
    captions = (f"恢复 {w}/{100-w} 比例", "涨转利润，跌补定额",
                "现金不足，QQQ 补", "现金够，利润转 QQQ")
    for i, (p, caption) in enumerate(zip(panels, captions)):
        x = LEFT if i % 2 == 0 else 512
        y = 498 if i < 2 else 1030
        layer.line([(x, y-48), (x+400, y-48)], alpha=75)
        layer.label(x, y, f"方法 {p['method']}", 32, base.MUTED)
        layer.label(x, y+398, caption, 44)
        key, dx, dy = PANELS["05"][i]
        for route in anchors[key]["routes"]:
            cx, cy = route["center"]
            ex, ey = route["end"]
            length = math.hypot(ex-cx, ey-cy)
            ux, uy = (ex-cx)/length, (ey-cy)/length
            # A single engraved-looking chevron on each actual pipe, aligned to
            # its 3D projection. Paired parallel routing reads in both directions.
            cx, cy = cx+dx, cy+dy
            points = [(cx-7*ux-8*uy, cy-7*uy+8*ux),
                      (cx+7*ux, cy+7*uy),
                      (cx-7*ux+8*uy, cy-7*uy-8*ux)]
            layer.line(points, "#07080B", alpha=215, width=7)
            layer.line(points, base.WHITE, alpha=255, width=3)


def layers(key, timeline):
    anchors = {}
    plate, layer = base.background(), TypeLayer()
    for part, x, y in PANELS[key]:
        anchors[part] = json.loads((PLATES / f"{part}.json").read_text(encoding="utf-8"))
        place(plate, PLATES / f"{part}.png", x, y, anchors[part])
    panels = timeline["style_frames_v2"][key]["panels"]
    params = timeline["parameters"]
    if key == "01":
        base.overview(layer, panels[0], anchors[key])
    elif key == "02":
        method1(layer, panels[0], anchors[key], params, PANELS[key][0][2])
    elif key == "03":
        method2(layer, panels[0], anchors[key], params, PANELS[key][0][2])
    elif key == "04":
        method3(layer, panels, anchors)
    else:
        summary(layer, panels, params, anchors)
    titles = layer.finish()
    base.save(plate, WORK / "composite" / f"{key}.png")
    base.save(titles, WORK / "type" / f"{key}.png")
    base.save(Image.alpha_composite(plate.convert("RGBA"), titles).convert("RGB"),
              WORK / "preview" / f"{key}.png")


def safety(key):
    with Image.open(OUT / "stills" / f"{key}.png") as source:
        if source.size != (W,H):
            raise ValueError(f"成图尺寸异常：{source.size}")
        sheet = Image.new("RGB",(W*2,H))
        for i, platform in enumerate(("小红书", "X")):
            sheet.paste(base.safety_view(source, platform), (i*W, 0))
    base.save(sheet, OUT / "safety" / f"{key}.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("layers", "safety"))
    parser.add_argument("frames", nargs="*", default=list(PANELS))
    args = parser.parse_args()
    data = json.loads((ROOT/"timeline.json").read_text(encoding="utf-8-sig"))
    if data != runpy.run_path(str(ROOT / "numbers.py"))["timeline"]():
        raise ValueError("时间轴与 numbers.py 的验算结果不一致。")
    for frame in args.frames:
        if args.action == "layers":
            layers(frame, data)
        else:
            safety(frame)
