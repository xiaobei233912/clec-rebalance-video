"""Verify current review PNGs. --legacy and --v2 select the archived Stage 2 deliveries."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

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


def verify_stills(native=False):
    sys.path.insert(0, str(ROOT/"overlay"))
    from build_animatic import FF, FILM_NAME, FrameRenderer, Movie, OUT, checked_timeline, review_frames
    from check_animatic import decode
    import numpy as np
    timeline = checked_timeline()
    movie = Movie(timeline)
    wanted = list(review_frames(movie))
    directory = OUT/"stills"
    expected_files = {f"{i:02d}-{key}.png" for i, (_, key) in enumerate(wanted, 1)}
    if {p.name for p in directory.glob("*.png")} != expected_files:
        raise ValueError("Missing or stale review stills")
    manifest = json.loads((OUT/"stills.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        renderer = FrameRenderer(timeline) if native else None
        decoded = {} if native else decode(FF, OUT/FILM_NAME, sorted({f for f,k in wanted}),
                                            Path(tmp),movie.film["total_frames"])
        for i, ((frame, key), entry) in enumerate(zip(wanted,manifest,strict=True), 1):
            path = directory/f"{i:02d}-{key}.png"
            actual = read_png(path,SIZE).convert("RGB")
            expected = dict(file=path.name,frame=frame,cue=key,sha256=hashlib.sha256(path.read_bytes()).hexdigest())
            if entry != expected:
                raise ValueError(f"Manifest mismatch: {path.name}")
            if native:
                if ImageChops.difference(renderer.composite(frame), actual).getbbox():
                    raise ValueError(f"{key}: still differs from native composite {frame}")
            else:
                with Image.open(decoded[frame]) as reference:
                    error = np.asarray(reference.convert("RGB"),dtype=np.float32)-np.asarray(actual)
                rms = np.sqrt(np.mean(error**2))
                if rms > 5.1:
                    raise ValueError(f"{key}: still differs from encoded frame {frame} (RGB RMS {rms:.2f})")
    print(f"{len(wanted)} native 1080p stills verified against the {'compositor' if native else 'decoded film'}.")


def check_archive(frames, version):
    folder = ROOT/"deliverables"/version
    archive = folder/("CLEC-Stage-2-V2.zip" if version else "CLEC-Stage-2.zip")
    with zipfile.ZipFile(archive) as package:
        for frame in frames:
            name = f"stills/{frame}.png"
            read_png(folder/name, SIZE)
            if (folder/name).read_bytes() != package.read(name):
                raise ValueError(f"{name}: archived PNG differs from delivered file")
    print(f"{len(frames)} archived Stage 2 PNGs verified against their delivery ZIP.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frames", choices=IDS, nargs="+", default=IDS)
    parser.add_argument("--check-plates", action="store_true")
    parser.add_argument("--native",action="store_true",help="recompose stills from the native Cycles PNG cache")
    parser.add_argument("--v2", action="store_true")
    parser.add_argument("--legacy", action="store_true", help="check the original Stage 2 stills")
    args = parser.parse_args()
    try:
        subprocess.run([sys.executable, "-P", "-B", str(ROOT / "numbers.py"), "--check-timeline"], check=True)
        if not (args.legacy or args.v2 or args.check_plates or args.frames != IDS):
            verify_stills(native=args.native)
            return
        version = "v2" if args.v2 else ""
        check_archive(args.frames, version)
        if args.check_plates:
            timeline = json.loads((ROOT / "timeline.json").read_text(encoding="utf-8"))
            check_plates(args.frames, timeline, "v2" if args.v2 else "")
        if (ROOT/"work"/version/"type").is_dir() or args.check_plates:
            for frame in args.frames:
                check_frame(frame, version)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Still verification failed: {exc}\n")


if __name__ == "__main__":
    main()
