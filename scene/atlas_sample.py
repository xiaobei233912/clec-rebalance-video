"""Interpolate sampled Cycles images and projected label anchors at a timeline state.

Atlas.get(key, u) returns a PIL sRGB image and anchors in its native pixel space.
u is a linear fraction of the physical state change, already eased by the timeline.
"""
from bisect import bisect_right
from functools import lru_cache
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "work/stage3/encoding"))
import cv2
import numpy as np
from PIL import Image


def interpolate_metadata(a, b, t):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a + (b - a) * t
    if isinstance(a, dict) and isinstance(b, dict):
        out = {}
        for key in a.keys() | b.keys():
            if key in a and key in b:
                out[key] = interpolate_metadata(a[key], b[key], t)
            elif key in b and t > .5:
                out[key] = b[key]
            elif key in a and t <= .5:
                out[key] = a[key]
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        return [interpolate_metadata(x, y, t) for x, y in zip(a, b)]
    return b if t > .5 else a


class Atlas:
    def __init__(self, root=None):
        self.root = Path(root) if root else ROOT / "work/v3/anim"
        self.flow = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_MEDIUM)
        self.flow.setFinestScale(0)
        cv2.setNumThreads(2)

    @lru_cache(maxsize=64)
    def index(self, key):
        samples = json.loads((self.root/key/"index.json").read_text(encoding="utf-8"))["samples"]
        return [s["u"] for s in samples], samples

    @lru_cache(maxsize=28)
    def source(self, key, filename):
        with Image.open(self.root/key/filename) as img:
            frame = np.array(img.convert("RGB"))
        # Remove only very fine Monte Carlo luma/chroma noise in low-sample
        # volumes; the contact line, graduations and transparent wall stay sharp.
        return cv2.bilateralFilter(frame, 5, 14, 3)

    @lru_cache(maxsize=12)
    def motion(self, key, file_a, file_b):
        a = self.source(key, file_a)
        b = self.source(key, file_b)
        gray_a = cv2.cvtColor(a, cv2.COLOR_RGB2GRAY)
        gray_b = cv2.cvtColor(b, cv2.COLOR_RGB2GRAY)
        fwd = self.flow.calc(gray_a, gray_b, None)
        bwd = self.flow.calc(gray_b, gray_a, None)
        return fwd, bwd

    @lru_cache(maxsize=5)
    def grid(self, w, h):
        x, y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        return np.stack((x,y), axis=-1)

    @lru_cache(maxsize=32)
    def _exact(self, key, filename):
        return Image.fromarray(self.source(key,filename))

    def interval(self, key, u):
        units, frames = self.index(key)
        u = max(units[0], min(float(u), units[-1]))
        i = max(0, bisect_right(units, u)-1)
        a = frames[i]
        if i == len(frames)-1 or abs(u - units[i]) < 1e-7:
            return a, a, 0.
        b = frames[i+1]
        return a, b, (u-units[i])/(units[i+1]-units[i])

    def geometry(self, key, u):
        """Return the projected geometry even on checkouts without the optical plates."""
        a, b, t = self.interval(key, u)
        if t == 0.:
            return a["anchors"]
        anchor = interpolate_metadata(a["anchors"], b["anchors"], t)
        anchor["size"] = a["anchors"]["size"]
        return anchor

    def get(self, key, u):
        a, b, t = self.interval(key, u)
        if t == 0.:
            return self._exact(key, a["file"]), a["anchors"]
        af, bf = self.source(key,a["file"]), self.source(key,b["file"])
        forward, backward = self.motion(key,a["file"],b["file"])
        h,w = af.shape[:2]
        grid = self.grid(w,h)
        # Inverse map each endpoint image into the intermediate instant, then
        # blend the two aligned samples. No idle hold or key-frame skipping.
        aw = cv2.remap(af,grid-forward*t,None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        bw = cv2.remap(bf,grid-backward*(1-t),None,cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        out = cv2.addWeighted(aw,1-t,bw,t,0)
        return Image.fromarray(out), self.geometry(key, u)
