"""Verify the native review images against their sources, then package this render batch."""
import json
import sys
from pathlib import Path
from zipfile import ZipFile, ZIP_STORED

from PIL import Image, ImageChops

root = Path(__file__).resolve().parents[2]
out = root / 'deliverables/stage3-r3'
batch = sys.argv[1]
records = json.loads((root/'work/stage3-r3'/batch/'exports.json').read_text(encoding='utf-8'))
files = []
for key, record in records.items():
    original = root / 'deliverables/stage3/stills' / f'{key}.png'
    revised = out / 'stills' / f'{key}_{batch}.png'
    board = next((out/'comparison').glob(f'{key}_*_{batch}.png'))
    with Image.open(original) as before, Image.open(revised) as after, Image.open(board) as both:
        assert after.size == before.size == (1080, 1920)
        assert both.size == (2160, 2016)
        assert before.convert('RGB').tobytes() == both.crop((0,96,1080,2016)).tobytes()
        assert after.convert('RGB').tobytes() == both.crop((1080,96,2160,2016)).tobytes()
        assert ImageChops.difference(before.convert('RGB'), after.convert('RGB')).getbbox()
        if record['crop_box']:
            detail = next((out/'details').glob(f'{key}_*_{batch}.png'))
            with Image.open(detail) as crop:
                assert after.crop(record['crop_box']).tobytes() == crop.tobytes()
            files.append(detail)
    files.extend((revised, board))
files.extend(out / name for name in ['CLEC-animatic-r3.mp4','节拍占位表.csv','字幕停留时长自查.csv'])
assert len(files) == 15
target = out / f'CLEC-阶段3审阅_{batch}.zip'
with ZipFile(target.with_suffix('.partial'), 'w', compression=ZIP_STORED) as bundle:
    for file in sorted(files):
        bundle.write(file, file.relative_to(out).as_posix())
with ZipFile(target.with_suffix('.partial')) as bundle:
    assert bundle.testzip() is None and len(bundle.namelist()) == 15
target.with_suffix('.partial').replace(target)
print(target)
