"""Expose the wetting front at the inlet before the slow balance easing becomes visible."""
from functools import lru_cache

import numpy as np
from PIL import Image


@lru_cache(maxsize=8)
def inlet(atlas, key):
    units, samples = atlas.index(key)
    dry, primed = samples[:2]
    pipe = dry['anchors']['routes'][0]
    # Native Cycles samples of the empty tube and the same tube filled through
    # its first quarter. Extract only the increased radiance of its liquid.
    x, y = np.array([pipe[k] for k in ('center','start','end')]).T
    knots = np.array([.002,.30,.70])
    def curve(t):
        return np.stack((np.ones_like(t), t, t*t*(3-2*t)), axis=-1)
    coeff = np.linalg.solve(curve(knots), y)
    width, height = dry["anchors"]["size"]
    is_split = width / height > 2
    scale = width / (500 if is_split else 540)
    x0, x1 = max(0, int(min(x[:2])-4*scale)), min(width, int(max(x[:2])+5*scale))
    y0, y1 = max(0, int(min(y[:2])-12*scale)), min(height, int(max(y[:2])+13*scale))
    xx, yy = np.meshgrid(np.arange(x0,x1), np.arange(y0,y1))
    position = knots[0] + (xx-x[0])*(knots[1]-knots[0])/(x[1]-x[0])
    dist = abs(yy - curve(position)@coeff)
    empty = atlas.source(key, dry['file'])[y0:y1,x0:x1].astype(float)
    bright = atlas.source(key, primed['file'])[y0:y1,x0:x1].astype(float)
    gain = np.maximum(0., bright-empty)
    axial_mask = (position>=.002) & (position<.262)
    radius = (5 if is_split else 8)*scale
    # A weak exposure difference in the Monte Carlo background or glass walls
    # is not part of the transport. Their original samples pass through.
    keep = axial_mask & (dist<radius) & (gain.max(axis=-1)>22)
    return (x0,y0,x1,y1), position, bright, keep, units[1]


def light_inlet(image, atlas, key, progress, age):
    box, pos, wet, keep, end = inlet(atlas, key)
    if progress>=end:
        return image
    front = .105 + .155*(1.-np.exp(-age/6.))
    gate = np.clip((front-pos)/.028, 0., 1.)
    # Smoothly hand off to the unmodified, physically sampled transfer. This
    # operation only brings the under-exposed core up toward its native sample.
    p=progress/end
    gate *= keep * (1-p*p*(3-2*p))
    x0,y0,x1,y1=box
    base=np.asarray(image)[y0:y1,x0:x1].astype(float)
    patch=base+np.maximum(wet-base, 0.)*gate[:,:,None]
    im=image.copy()
    im.paste(Image.fromarray(np.uint8(patch.round())),(x0,y0))
    return im
