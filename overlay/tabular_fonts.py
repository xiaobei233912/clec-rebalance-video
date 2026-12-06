"""Apply Inter's OpenType tnum mappings for Pillow builds without libRaqm."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]


@lru_cache(maxsize=2)
def tabular_bytes(source):
    font = TTFont(source, recalcTimestamp=False)
    gsub = font["GSUB"].table
    feature = next(r for r in gsub.FeatureList.FeatureRecord if r.FeatureTag == "tnum")
    mapping = {}
    for index in feature.Feature.LookupListIndex:
        lookup = gsub.LookupList.Lookup[index]
        assert lookup.LookupType == 1
        for subtable in lookup.SubTable:
            mapping.update(subtable.mapping)
    for cmap in font["cmap"].tables:
        if cmap.isUnicode():
            for codepoint, glyph in list(cmap.cmap.items()):
                cmap.cmap[codepoint] = mapping.get(glyph, glyph)
    digits = [font.getBestCmap()[ord(d)] for d in "0123456789"]
    assert len({font["hmtx"][glyph][0] for glyph in digits}) == 1
    data = BytesIO()
    font.save(data)
    font.close()
    return data.getvalue()


def build(source):
    """Export the same bytes for the older still compositors that read files."""
    out = ROOT / "work/fonts" / source.name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(tabular_bytes(source))


if __name__ == "__main__":
    for name in ("Inter.ttf", "Inter-Italic.ttf"):
        build(ROOT / "assets/fonts" / name)
