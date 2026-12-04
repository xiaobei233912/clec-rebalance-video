"""Export pixel-for-pixel material crops and check both masks against each final PNG."""

import json
import math
from pathlib import Path

from PIL import Image, ImageChops


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deliverables" / "v2"
PANELS = ROOT / "work" / "v2" / "plates"
# The panel placements are in final composition pixels. Each selection contains
# a vessel from rim to glass foot and the economically relevant liquid boundary.
SELECTIONS = [
    ("01", (0, 276), ("QLD", "cash")),
    ("02", (0, 345), ("QQQ",)),
    ("03", (0, 345), ("QLD", "cash")),
    ("04b", (40, 1046), ("QLD", "cash")),
    ("05d", (509, 1055), ("QQQ", "QLD")),
]


def crop_box(anchors, offset, assets, frame_size):
    bounds = [anchors["vessels"][asset]["bounds"] for asset in assets]
    left = min(b[0][0] for b in bounds)
    top = min(b[0][1] for b in bounds)
    right = max(b[1][0] for b in bounds)
    bottom = max(b[1][1] for b in bounds)
    padding = 12 if anchors["size"][1] <= 340 else 36
    side = math.ceil((max(right - left, bottom - top) + padding) / 2) * 2
    ox, oy = offset
    x = max(0, min(round(ox + (right + left - side) / 2), frame_size[0] - side))
    y = max(0, min(round(oy + (bottom + top - side) / 2), frame_size[1] - side))
    return x, y, x + side, y + side


def check_masks(src, mask):
    # Exclude the two-pixel guide lines. Each mock interface must preserve all
    # original pixels in the safe area, including every digit and decision mark.
    assert mask.size == (2160, 1920)
    inside = (0, 162, 958, 1598)
    clean = src.crop(inside)
    for off in (0, 1080):
        region = mask.crop((off, inside[1], off + inside[2], inside[3]))
        assert ImageChops.difference(clean, region).getbbox() is None


def main():
    details = OUT / "details"
    details.mkdir(parents=True, exist_ok=True)
    overview = Image.new("RGB", (1824, 640), (37, 40, 46))
    for i, (panel, offset, assets) in enumerate(SELECTIONS):
        name = f"{i + 1:02d}.png"
        src = Image.open(OUT / "stills" / name).convert("RGB")
        assert src.size == (1080, 1920)
        anchors = json.loads((PANELS / f"{panel}.json").read_text(encoding="utf-8"))
        box = crop_box(anchors, offset, assets, src.size)
        region = src.crop(box)
        region.save(details / name)
        with Image.open(details / name) as saved:
            assert saved.size == region.size and saved.tobytes() == region.tobytes()
        mask = Image.open(OUT / "safety" / name).convert("RGB")
        check_masks(src, mask)
        thumb = src.resize((360, 640), Image.Resampling.LANCZOS)
        overview.paste(thumb, (i * 366, 0))
        print(f"{name} crop {box}, {region.width} native pixels square; both masks verified")
    overview.save(OUT / "overview.jpg", quality=95, subsampling=0)


if __name__ == "__main__":
    main()
