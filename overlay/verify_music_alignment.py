"""Add observations from the encoded review to the measured beat alignment table."""
import csv
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / 'deliverables/apple-polish-v3'
QA = ROOT / 'work/apple-polish-v3/qa'


def main():
    film = json.loads((ROOT/'timeline.json').read_text(encoding='utf-8'))['film']
    images = json.loads((QA/'encoded-check.json').read_text(encoding='utf-8'))
    flows = json.loads((QA/'flow-onsets.json').read_text(encoding='utf-8'))
    with (OUTPUT/'CLEC-四种再平衡策略-1080p.mp4').open('rb') as source:
        assert flows['video_sha256'] == hashlib.file_digest(source,'sha256').hexdigest()
    assert images['decoded_frames'] == film['total_frames']
    glyphs = json.loads((QA/'glyph-onsets.json').read_text(encoding='utf-8'))
    text_frames = {(e['kind'],e['cue']):e['encoded_measured'] for e in glyphs}
    assert len(text_frames) == len(images['visible_onsets'])
    for e in images['visible_onsets']:
        assert abs(text_frames[e['kind'], e['cue']] - e['first_visible_frame']) <= 1
    path = OUTPUT/'节拍对齐.csv'
    with path.open(encoding='utf-8-sig',newline='') as src:
        reader = csv.DictReader(src)
        rows = list(reader)
        fields = list(reader.fieldnames)
    extra = ['成片复核依据','成片首帧','成片首帧偏移（帧）','最迟分支首帧','最迟分支偏移（帧）']
    fields.extend(f for f in extra if f not in fields)
    maximum = 0
    chapters = [round(float(a)*film['fps']) for a,b in images['chapters']]
    for event, row in zip(film['events'],rows,strict=True):
        cue, kind = event['cue'], event['kind']
        frame = event['frame']
        last = None
        if kind == '管内流动':
            observed = flows['by_cue'][cue]
            first = observed['first_visible_frame']
            last = observed['last_branch_frame']
            basis = '成片管口首段首次显色或胶囊出现'
        elif cue == 'drop':
            first = images['first_opening_frame']
            basis = '成片首个可见开场画面'
        elif kind == '转场':
            assert frame in chapters
            first = frame
            basis = '成片章界切换帧'
        else:
            first = text_frames[kind,cue]
            basis = '成片新增字形或判断符号：至少10%笔画像素变化超过5级'
        target = event['beat_time']*film['fps']
        delta = first-target
        maximum = max(maximum, abs(delta), abs(last-target) if last is not None else 0)
        assert maximum <= 3, (kind,cue,first,last,target)
        row.update(zip(extra,[basis, first, f'{delta:+.4f}', '' if last is None else last,
                              '' if last is None else f'{last-target:+.4f}'],strict=True))
    tmp = path.with_suffix('.tmp')
    with tmp.open('w',encoding='utf-8-sig',newline='') as dest:
        writer = csv.DictWriter(dest, fields)
        writer.writeheader()
        writer.writerows(rows)
    tmp.replace(path)
    print(f'{len(rows)} picture events. Maximum measured error including both branches: {maximum:.4f} frames.')


if __name__ == '__main__':
    main()
