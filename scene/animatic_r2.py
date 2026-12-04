"""Rerender the revised glass routes while retaining already approved Cycles samples.

Blender: -b --python-exit-code 1 -P scene/animatic_r2.py -- ratio_up ...
Probe:   -b --python-exit-code 1 -P scene/animatic_r2.py -- --probe ratio_up:0.25
Prepare unchanged samples without Blender: python scene/animatic_r2.py --seed
"""
import json
import runpy
import shutil
import sys
from pathlib import Path


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / "work/v3r2/anim"
BASE = ROOT / "work/v3/anim"
PROBES = ROOT / "work/stage3-r2/optics-check"
APPROVED = (
    "opening_full", "setup", "setup_QQQ", "setup_QLD", "setup_cash", "setup_front",
    "setup_P", "setup_D", "setup_H", "cash77",
    "smart_up_market", "smart_down_market",
)


def seed():
    for key in APPROVED:
        src, dest = BASE / key, OUT / key
        index = json.loads((src / "index.json").read_text(encoding="utf-8"))
        assert all((src / e["file"]).stat().st_size for e in index["samples"])
        shutil.copytree(src, dest, dirs_exist_ok=True)
    print(f"Copied {len(APPROVED)} unmodified shot sequences from the reviewed preview")


def main():
    if "--seed" in sys.argv:
        seed()
        return
    sys.path.insert(0, str(HERE))
    import animatic
    import phase3r2_rig
    import phase3r2_material

    animatic.rig = phase3r2_rig
    animatic.optics = phase3r2_material
    animatic.OUT = OUT
    original_state = animatic.state

    def state(timeline, key, u):
        panel, camera, phase = original_state(timeline, key, u)
        panel["_animation_phase"] = phase
        panel["_animation_u"] = u
        return panel, camera, phase

    animatic.state = state
    render_original = animatic.render_sample

    def render_sample(timeline, key, u, filepath):
        anchors, amounts = render_original(timeline, key, u, filepath)
        if key == "summary4":
            # The orthographic camera is affine. Move the front meniscus anchor
            # by the exact projected right-side separation of 90 and 75.
            cash = anchors["vessels"]["cash"]
            dx = cash["h"][0] - cash["level_right"][0]
            dy = cash["h"][1] - cash["level_right"][1]
            cash["h_front"] = [round(cash["level"][0]+dx,3), round(cash["level"][1]+dy,3)]
        return anchors, amounts

    animatic.render_sample = render_sample
    selected = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    if "--probe" in selected:
        timeline = json.loads((ROOT / "timeline.json").read_text(encoding="utf-8"))
        assert timeline == runpy.run_path(str(ROOT / "numbers.py"))["timeline"]()
        PROBES.mkdir(parents=True, exist_ok=True)
        for arg in selected:
            if arg == "--probe":
                continue
            key, raw_u = arg.split(":")
            u = float(raw_u)
            path = PROBES / f"{key}-{round(u * 1000):04d}.png"
            anchors, amounts = animatic.render_sample(timeline, key, u, path)
            path.with_suffix(".json").write_text(json.dumps({"u":u, "anchors":anchors,
                                                            "balances":amounts}), encoding="utf-8")
        return
    if not selected:
        sys.argv += ["--", *(key for key in animatic.ALL if key not in APPROVED)]
    animatic.main()


if __name__ == "__main__":
    main()
