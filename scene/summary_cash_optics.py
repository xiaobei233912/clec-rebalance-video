"""Graduation and physical level mapping shared by the method-four summary views."""
import phase3_material as tank_optics
import phase3r2_material as film_optics

FULL_SCALE = 100
# 100 wan maps just below the cylinder lip, with 0.09 scene units of headroom.
SCALE = (film_optics.RIM - .09 - film_optics.DATUM) / FULL_SCALE


def height(amount):
    return film_optics.DATUM + SCALE * amount


def build_tank(asset, x, y, panel, frame):
    if (asset, frame) != ('cash', '05d'):
        return film_optics.build_tank(asset, x, y, panel, frame)
    # Both underlying builders use their local scale for graduations, resin,
    # meniscus, front and back H ring. The 05d route only joins QLD and QQQ.
    assert 'cash' not in (panel['transfer']['source'], panel['transfer']['destination'])
    saved = tank_optics.SCALE, film_optics.SCALE
    try:
        tank_optics.SCALE = film_optics.SCALE = SCALE
        return film_optics.build_tank(asset, x, y, panel, frame)
    finally:
        tank_optics.SCALE, film_optics.SCALE = saved
