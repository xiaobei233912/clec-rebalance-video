"""Independent cross-check of the review exports against the measured soundtrack."""
import csv
import json
from pathlib import Path

root = Path(__file__).resolve().parents[2]
data = json.loads((root / "timeline.json").read_text("utf-8"))
measured = json.loads((root / "assets/music/analysis.json").read_text("utf-8"))
out = root / "deliverables/music-review"
film = data["film"]
cues = {c["id"]: c for c in film["cues"]}

def table(path):
    with path.open(encoding="utf-8-sig",newline="") as src:
        return list(csv.DictReader(src))

approved = table(root / "deliverables/stage3-r3/节拍占位表.csv")
old = {(r["事件"], r["字幕编号"]): int(r["预览事件帧（从零起）"]) for r in approved}
old["片头标题入点", "opening_title"] = 87
rows = table(out/"节拍对齐.csv")
assert len(old) == len(rows) == len(film["events"]) == 26
assert {(r["事件"], r["字幕编号"]) for r in rows} == set(old)
for r in rows:
    kind, key = r["事件"], r["字幕编号"]
    assert int(r["原预览事件帧"]) == old[kind,key]
    f = int(r["对齐后事件帧"])
    bp = measured["beat_times"][int(r["实测拍序（从1起）"])-1]
    assert abs(bp - float(r["音乐实测节拍时间（秒）"])) <= .00000051
    assert abs(f-film["fps"]*bp - float(r["偏移帧数（画面减音乐）"])) <= .000051
    assert abs(f-film["fps"]*bp) <= 3
    if key=="drop":
        assert f == film["opening_action_frame"]
    else:
        entry = cues[key]["start"]
        if kind in ("回顾卡入点", "片头标题入点", "章节入点"):
            entry += 1
        elif kind == "判断揭晓":
            entry += 1+cues[key]["reveal_delay_frames"]
        assert f == entry, r

holds = table(out/"字幕停留时长自查.csv")
assert len(holds) == 47
for r in holds:
    c = cues[r["字幕编号"]]
    load = sum(not char.isspace() for char in r["同屏新增文字"])
    assert load == int(r["同屏新字数"]) == c["new_characters"]
    required = max(2,load*.22)
    assert abs(required-float(r["合并所需秒"])) < 1e-6
    duration = (c["end"]-c["start"]-c["reveal_delay_frames"]-12-(30 if c["id"]=="summary" else 0))/30
    assert r["结果"] == "通过" and duration >= required - 1e-7
    assert abs(duration-float(r["有效合并停留秒"])) < .00051
assert film["total_frames"] == round(measured["duration"]*30) <= 7800
print("frames", film["total_frames"], "cues",len(holds),"events",len(rows),"max_error",
      max(abs(float(r["偏移帧数（画面减音乐）"])) for r in rows))
