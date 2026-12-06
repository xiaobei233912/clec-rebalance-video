"""Check native projections and amounts. Add --pixels before clearing the rendered PNG cache."""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]


def projection_error(native, reference, location):
    offset = float(np.max(np.abs(np.array(native) / 2 - reference)))
    assert offset < .003, (location, offset)
    return offset


def verify(timeline, pixels):
    keys = {key for cue in timeline["film"]["cues"] for seg in cue["segments"]
            for key in seg["keys"] if key != "opening_full"}
    atlas = ROOT/"work/apple-polish-v3/atlas"
    maximum_offset = 0.
    sample_count = 0
    for key in sorted(keys):
        index = json.loads((atlas/key/"index.json").read_text("utf-8"))
        reference = ROOT/("work/stage3-r3/anim" if key == "summary4" else "work/v3r2/anim")/key/"index.json"
        old = json.loads(reference.read_text("utf-8"))
        approved = {round(s["u"], 8): s for s in old["samples"]}
        width, height = index["size"]
        assert (width, height) == tuple(2*n for n in old["size"]), key
        assert index["renderer"] == "Cycles" and index["scale"] == 2, key
        samples = index["samples"]
        units = [s["u"] for s in samples]
        assert units == sorted(set(units)) and units[0] == 0., key
        assert units[-1] == (0. if key == "cash77" else 1.), key
        if key.endswith(("_grow", "_release")):
            assert units == [i/8 for i in range(9)], f"{key}: incomplete tube-tip samples"
        if key in timeline["scenarios"]:
            assert np.isclose(units[1], 1/24), f"{key}: missing source-inlet sample"
        for sample in samples:
            geometry = sample["anchors"]
            assert geometry["size"] == index["size"] and sample["samples"] >= 32, key
            for asset, vessel in geometry["vessels"].items():
                (left, top), (right, bottom) = vessel["bounds"]
                assert 0 <= left < right <= width and 0 <= top < bottom <= height, (key, asset, "bounds")
            if pixels:
                with Image.open(atlas/key/sample["file"]) as image:
                    assert image.format == "PNG" and image.size == (width,height), key
                    # Read pixels to detect an incomplete stream and empty plates.
                    low, high = image.convert("L").getextrema()
                    assert high - low > 50, (key, sample["file"])
            comparison = approved.get(round(sample["u"], 8))
            if comparison is not None:
                assert sample["balances"] == comparison["balances"], (key, sample["u"])
                reference_geometry = comparison["anchors"]
                pairs = []
                for asset, marks in reference_geometry["vessels"].items():
                    for name, old_point in marks.items():
                        if name == "full_scale":  # This is money, not a pixel coordinate.
                            assert geometry["vessels"][asset][name] == old_point
                            continue
                        pairs.append((geometry["vessels"][asset][name], old_point, (asset, name)))
                for route, previous in zip(geometry["routes"], reference_geometry["routes"], strict=True):
                    assert (route["source"], route["destination"]) == (previous["source"], previous["destination"])
                    for name in ("start", "end", "center"):
                        pairs.append((route[name], previous[name], ("route", name)))
                for name in ("capsule", "valve"):
                    assert (name in geometry) == (name in reference_geometry)
                    if name in geometry:
                        pairs.append((geometry[name], reference_geometry[name], name))
                for point, old_point, mark in pairs:
                    offset = projection_error(point, old_point, (key, sample["u"], mark))
                    maximum_offset = max(maximum_offset, offset)
            sample_count += 1
    return len(keys), sample_count, maximum_offset


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pixels", action="store_true", help="decode every source PNG")
    args = parser.parse_args()
    timeline = json.loads((ROOT/"timeline.json").read_text("utf-8"))
    shots, samples, delta = verify(timeline, args.pixels)
    print(f"{shots} shots, {samples} native Cycles samples; maximum matched 1x projection error {delta:.4f} px.")
