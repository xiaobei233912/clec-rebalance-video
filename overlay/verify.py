"""Verify the Stage 2 PNGs with Pillow. Run with --check-plates to inspect the 3D plates too."""

import argparse
import json
from pathlib import Path
import subprocess
import sys

from PIL import Image, ImageChops


ROOT = Path(__file__).resolve().parents[1]
SIZE = (1080, 1920)
IDS = ("01", "02", "03", "04", "05")


def read_png(path, size):
    with Image.open(path) as image:
        if image.format != "PNG" or image.size != size:
            raise ValueError(f"{path.name}: expected PNG {size}, got {image.format} {image.size}")
        image.load()
        return image.copy()


def check_frame(frame, version=""):
    name = f"{frame}.png"
    work = ROOT / "work" / version
    ink = read_png(work / "type" / name, SIZE)
    if ink.mode != "RGBA":
        raise ValueError(f"{name}: text pass needs RGBA, got {ink.mode}")
    bounds = ink.getchannel("A").getbbox()
    if not bounds:
        raise ValueError(f"{name}: empty text pass")
    # Pillow's right and bottom bounds are exclusive.
    left, top, right, bottom = bounds
    right_limit = 936 if version == "v2" else 960
    if left < 0 or top < 160 or right > right_limit or bottom > 1600:
        raise ValueError(f"{name}: text outside safe area, bounds {bounds}")

    plate = read_png(work / "composite" / name, SIZE).convert("RGBA")
    final = read_png(ROOT / "deliverables" / version / "stills" / name, SIZE).convert("RGBA")
    expected = Image.alpha_composite(plate, ink)
    if any(im.getchannel("A").getextrema() != (255, 255) for im in (final, expected)):
        raise ValueError(f"{name}: transparent pixels in final composition")
    diff = ImageChops.difference(expected.convert("RGB"), final.convert("RGB"))
    red, green, blue = diff.split()
    histogram = ImageChops.lighter(ImageChops.lighter(red, green), blue).histogram()
    maximum = max(i for i, count in enumerate(histogram) if count)
    outside = sum(histogram[2:])
    print(f"{name}: alpha bounds {bounds}; exact pixels {histogram[0] / (SIZE[0] * SIZE[1]):.3%}; "
          f"max RGB channel difference {maximum}/255; {outside} pixels differ by >1")
    if outside:
        raise ValueError(f"{name}: color deviation exceeds one 8-bit rounding step")


def check_plates(frames, timeline, version=""):
    directory = ROOT / "work" / version / "plates"
    snapshots = timeline["style_frames_v2" if version == "v2" else "style_frames"]
    for frame in frames:
        panels = snapshots[frame]["panels"]
        for index in range(len(panels)):
            suffix = chr(ord("a") + index) if len(panels) > 1 else ""
            name = frame + suffix
            geometry = json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
            plate = read_png(directory / f"{name}.png", tuple(geometry["size"]))
            if plate.convert("L").getextrema()[0] == plate.convert("L").getextrema()[1]:
                raise ValueError(f"{name}: plate is a single luminance level")
            print(f"{name}: decoded native 3D plate at {plate.size}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", choices=IDS, nargs="+", default=IDS)
    parser.add_argument("--check-plates", action="store_true")
    parser.add_argument("--v2", action="store_true")
    args = parser.parse_args()
    try:
        subprocess.run([sys.executable, "-B", str(ROOT / "numbers.py"), "--check-timeline"], check=True)
        if args.check_plates:
            timeline = json.loads((ROOT / "timeline.json").read_text(encoding="utf-8"))
            check_plates(args.frames, timeline, "v2" if args.v2 else "")
        for frame in args.frames:
            check_frame(frame, "v2" if args.v2 else "")
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Stage 2 verification failed: {exc}\n")


if __name__ == "__main__":
    main()
