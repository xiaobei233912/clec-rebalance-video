"""Assemble a single fresh, dated Cycles batch and extract native-pixel review crops.

python -P overlay/stage3_review_stills.py YYYYMMDD-HHMMSS
"""
import argparse
import hashlib
import json
import runpy
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import phase3_stills as layout
from phase3_stills import base, prior

OUT = ROOT / 'deliverables/stage3-r3'


def summary(layer, panels, params, cash, previous):
    previous(layer, panels, params)
    _, x, y = prior.PANELS['05'][3]
    panel = panels[3]
    # Anchor both marks at the left-front wetted wall at the same azimuth.
    # The summary camera is orthographic, so these offsets are affine.
    for amount, front, side, label, color in [
        (panel['balances']['cash'], cash['liquid_front'], cash['level_right'], '', base.MINT),
        (panel['h'], cash['h_front'], cash['h'], 'H ', base.MUTED),
    ]:
        cx, cy = front
        rx, ry = side
        angle_x, angle_y = -.60, .80
        contact_x = x + cx + angle_x*(rx-cx)
        contact_y = y + ry + angle_y*(cy-ry)
        label_x = x + cx - (rx-cx) - 9
        layer.line([(label_x+3, contact_y), (contact_x, contact_y)], color, 165, 1)
        layer.label(label_x, contact_y+7, label+base.fnum(amount), 23, color, align='right')


def compare(key, stamp, result):
    before = ROOT / 'deliverables/stage3/stills' / f'{key}.png'
    board = Image.new('RGB', (2160, 2016), base.WHITE)
    with Image.open(before) as prev:
        assert prev.size == result.size == (1080, 1920)
        board.paste(prev, (0, 96))
    board.paste(result, (1080, 96))
    draw = ImageDraw.Draw(board)
    face = ImageFont.truetype(str(base.FONTS['zh']), 35)
    for x, label in [(0, '上一轮对照图 · 阶段 3 修订'), (1080, f'本次重渲 · {stamp}')]:
        draw.text((x+44, 48), label, fill='#07080B', font=face, anchor='lm')
    base.save(board, OUT / 'comparison' / f'{key}_对照_{stamp}.png')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stamp')
    parser.add_argument('--summary-only', type=Path, metavar='OUTPUT_DIR',
                        help='Recompose the current summary typography over the approved photographic plate')
    args = parser.parse_args()
    stamp = args.stamp
    batch = ROOT / 'work/stage3-r3' / stamp
    plates = batch / 'plates'
    layout.WORK, layout.PLATES = batch, plates
    data = json.loads((ROOT/'timeline.json').read_text(encoding='utf-8-sig'))
    model = runpy.run_path(str(ROOT / 'numbers.py'))['timeline']()
    for section in ('parameters', 'style_frames_v2'):
        assert model[section] == data[section]
    if args.summary_only:
        cash_meta = json.loads((plates/'05d.json').read_text(encoding='utf-8'))
        assert cash_meta['render']['batch'] == stamp
        ink = layout.TypeLayer()
        summary(ink, data['style_frames_v2']['05']['panels'], data['parameters'],
                cash_meta['vessels']['cash'], layout.summary)
        with Image.open(batch/'composite/05.png') as plate:
            result = Image.alpha_composite(plate.convert('RGBA'), ink.finish()).convert('RGB')
        base.save(result, args.summary_only/'05.png')
        base.save(result.crop((492,985,940,1374)), args.summary_only/'05-detail.png')
        return
    meta = {}
    for parts in prior.PANELS.values():
        for key, _, _ in parts:
            anchor = json.loads((plates/f'{key}.json').read_text(encoding='utf-8'))
            assert anchor['render']['batch'] == stamp
            assert anchor['render']['samples'] == 384
            assert anchor['render']['fresh_quartz_meshes'] == len(anchor['routes'])
            meta[key] = anchor
    old_summary = layout.summary
    layout.summary = lambda layer, panels, params: summary(layer, panels, params, meta['05d']['vessels']['cash'], old_summary)
    records = {}
    for key in prior.PANELS:
        layout.layers(key, data)
        with Image.open(batch/'composite'/f'{key}.png') as plate, Image.open(batch/'type'/f'{key}.png') as ink:
            result = Image.alpha_composite(plate.convert('RGBA'), ink).convert('RGB')
        path = OUT / 'stills' / f'{key}_{stamp}.png'
        base.save(result, path)
        compare(key, stamp, result)
        # Pixel boxes on the 1080×1920 output canvas. No upscaling, labels or resampling.
        box = {'02': (35, 501, 864, 978), '05': (492, 985, 940, 1374)}.get(key)
        if box:
            detail = OUT / 'details' / f"{key}_{'管道' if key=='02' else '方法4现金'}_1比1_{stamp}.png"
            base.save(result.crop(box), detail)
            with Image.open(path) as complete, Image.open(detail) as proof:
                assert complete.crop(box).tobytes() == proof.tobytes()
        records[key] = dict(sha256=hashlib.sha256(path.read_bytes()).hexdigest(), crop_box=box)
    (batch/'exports.json').write_text(json.dumps(records, indent=2),encoding='utf-8')


if __name__ == '__main__':
    main()
