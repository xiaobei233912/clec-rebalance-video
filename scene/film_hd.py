"""Render the native 1080-wide film atlas. Blender -b -P scene/film_hd.py -- [--force] [shot ...]."""
import json
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
import animatic
import phase3_rig
import phase3_material
import phase3r2_rig
import phase3r2_material
import summary_cash_optics as gauge
from animatic_r2 import APPROVED as ORIGINAL_SHOTS

OUT = ROOT / "work/apple-polish-v3/atlas"
SAMPLES = 32


def units(key):
    if key == "cash77":
        return [0.]
    if key in animatic.RACKS or key.endswith(("_grow", "_release", "_market")):
        intervals = 8
    elif key in animatic.SUMMARIES:
        intervals = 12
    else:
        intervals = 24
    return [i/intervals for i in range(intervals+1)]


def sample_filename(key, index):
    if key.endswith(("_grow", "_release")):
        # Keep the four quarter intervals addressable when adding the tube-tip inbetweens.
        return f"{index//2:03}{'b' if index%2 else ''}.png"
    return f"{index:03}.png"


def gauge_height(asset, amount):
    return (gauge.height(amount) if asset == "cash"
            else phase3r2_material.DATUM + phase3r2_material.SCALE * amount)


def cached_sample(image, u, balances, size):
    try:
        entry = json.loads(image.with_suffix(".json").read_text("utf-8"))
        if (entry["u"] != u or entry["samples"] != SAMPLES or entry["balances"] != balances
                or entry["file"] != image.name or entry["anchors"]["size"] != list(size)):
            return None
        with image.open("rb") as stream:
            header = stream.read(24)
            if header[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" or header[16:24] != struct.pack(">II", *size):
                return None
            stream.seek(-12, 2)
            if stream.read() != b"\x00\x00\x00\x00IEND\xae\x42\x60\x82":
                return None
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return entry


def render_shot(timeline, key, force=False):
    # Match each shot's actual studio recipe: the focus pulls and market setup
    # were authored with the original glass, the transfers with the revised rig.
    original = key in ORIGINAL_SHOTS
    animatic.rig = phase3_rig if original else phase3r2_rig
    animatic.optics = phase3_material if original else phase3r2_material
    options = dict(scale=2, samples=SAMPLES)
    if key == "summary4":
        options.update(level_height=gauge_height, tank_builder=gauge.build_tank)
    directory = OUT / key
    directory.mkdir(parents=True, exist_ok=True)
    entries = []
    for i, u in enumerate(units(key)):
        image = directory / sample_filename(key, i)
        metadata = image.with_suffix(".json")
        panel, frame, _ = animatic.state(timeline, key, u)
        size = animatic.plate_size(key, frame, options["scale"])
        entry = None if force else cached_sample(image, u, panel["balances"], size)
        if entry is None:
            pending_image = image.with_suffix(".render.png")
            anchors, balances = animatic.render_sample(timeline, key, u, pending_image, **options)
            if key == "summary4":
                cash = anchors["vessels"]["cash"]
                cash["h_front"] = [round(level+ring-side, 3) for level,ring,side in
                                   zip(cash["level"], cash["h"], cash["level_right"])]
                cash["full_scale"] = gauge.FULL_SCALE
            entry = dict(u=u, file=image.name, anchors=anchors, balances=balances, samples=SAMPLES)
            pending_metadata = metadata.with_suffix(".json.tmp")
            pending_metadata.write_text(json.dumps(entry), encoding="utf-8")
            pending_image.replace(image)
            pending_metadata.replace(metadata)
        entries.append(entry)
    manifest = dict(renderer="Cycles", scale=2, samples=entries, size=entries[0]["anchors"]["size"])
    temp_index = directory / "index.tmp"
    temp_index.write_text(json.dumps(manifest, separators=(",", ":"))+"\n", encoding="utf-8")
    temp_index.replace(directory/"index.json")
    print(f"READY {key} {manifest['size']} at {SAMPLES} spp", flush=True)


def main():
    tl = json.loads((ROOT/"timeline.json").read_text("utf-8"))
    # The R2 optical materials take their phase from the physical scenario,
    # independent of the number of render samples and the editorial timing.
    base_state = animatic.state
    def state(timeline, key, u):
        panel, frame, phase = base_state(timeline,key,u)
        panel.update(_animation_phase=phase, _animation_u=u)
        return panel,frame,phase
    animatic.state = state
    shots = sorted({key for cue in tl["film"]["cues"] for seg in cue["segments"]
                    for key in seg["keys"] if key != "opening_full"})
    if unknown := set(shots) - set(animatic.ALL):
        raise ValueError(f"Missing physical recipe for {sorted(unknown)}")
    selected = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    force = "--force" in selected
    selected = [key for key in selected if key != "--force"]
    if any(key not in shots for key in selected):
        raise ValueError(f"Unknown film shot in {selected}")
    for key in selected or shots:
        render_shot(tl,key,force)


if __name__ == "__main__":
    main()
