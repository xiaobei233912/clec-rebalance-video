"""Make private working copies of Inter with the OpenType tnum substitutions active."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "work/font-build"))
from fontTools.ttLib import TTFont


def build(source):
    font = TTFont(source)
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
    out = ROOT / "work/fonts" / source.name
    out.parent.mkdir(parents=True, exist_ok=True)
    font.save(out)


if __name__ == "__main__":
    for name in ("Inter.ttf", "Inter-Italic.ttf"):
        build(ROOT / "assets/fonts" / name)
