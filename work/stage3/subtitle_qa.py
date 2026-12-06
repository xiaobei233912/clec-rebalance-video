"""Check visible glyph extents before canvas clipping, against the review renderer and its real atlases."""
import argparse
from functools import lru_cache
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "overlay"))
import movie
from build_animatic import FrameRenderer, checked_timeline


@lru_cache(maxsize=4096)
def glyph_extent(text, size, color, weight):
    stamp, advance, baseline = movie.glyph(text, size, color, weight)
    return stamp.getchannel("A").getbbox(), advance, baseline


def main(all_frames):
    renderer = FrameRenderer(checked_timeline())
    total = renderer.movie.film["total_frames"]
    frames = range(0, total, 1 if all_frames else 3)
    issues = {}
    bounds = [movie.SIZE[0], movie.SIZE[1], 0, 0]
    original_label = movie.label

    def inspect(image, x, y, text, size=22, color=movie.PAPER, weight=400, align="left"):
        if text:
            ink, advance, baseline = glyph_extent(str(text), size, color, weight)
            if ink:
                offset = {"left": 0, "right": advance, "center": advance / 2}[align]
                left, top = round(x - offset - 4), round(y - baseline)
                box = (left + ink[0], top + ink[1], left + ink[2], top + ink[3])
                bounds[0] = min(bounds[0], box[0])
                bounds[1] = min(bounds[1], box[1])
                bounds[2] = max(bounds[2], box[2])
                bounds[3] = max(bounds[3], box[3])
                # The timecode is the lowest text element. Allow a one-pixel
                # optical overhang on aligned body glyphs, but preserve the
                # 22-pixel gap below the caption area and the time ruler.
                # Projected labels can optically overhang the text column by
                # four pixels. Keep the top 64 and bottom 160 pixels clear.
                outside = (box[0] < movie.LEFT - 4 or box[1] < 64
                           or box[2] > movie.RIGHT + 4 or box[3] > 800)
                if x == movie.LEFT and align == "left" and 610 <= y <= movie.CAPTION_BOTTOM:
                    outside |= (box[0] < movie.LEFT - 1 or box[2] > movie.RIGHT + 1
                                or box[3] > movie.CAPTION_BOTTOM)
                if outside:
                    issues.setdefault((renderer.movie.state(frame)["shot"], text), (frame, box))
        return original_label(image, x, y, text, size, color, weight, align)

    # Collect the uncut ink of each glyph stamp at the actual compositing
    # coordinates. This also catches text entirely outside the canvas. Full-
    # width gradients, badges, and the ruler are not typography.
    with patch.object(movie, "label", inspect):
        for frame in frames:
            renderer.tracks(frame)
    print(f"Checked {len(frames)} of {total} frames; glyph ink bounds {tuple(bounds)}")
    if issues:
        for (cue, text), (frame, box) in issues.items():
            print(f"{frame}: {cue} {text!r} {box}")
        raise SystemExit(f"{len(issues)} glyph placements cross a safety boundary")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--all", action="store_true", help="check every timeline frame")
    main(parser.parse_args().all)
