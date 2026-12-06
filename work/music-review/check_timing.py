"""Cross-check the readability-v2 exports against the measured score and the compiled edit."""
import csv
import json
import math
import re
import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "deliverables/readability-v2"


def table(path):
    with path.open(encoding="utf-8-sig", newline="") as src:
        return list(csv.DictReader(src))


def main():
    film = json.loads((ROOT / "timeline.json").read_text("utf-8"))["film"]
    observed = json.loads((ROOT / film["music"]["analysis"]).read_text("utf-8"))
    extend = runpy.run_path(str(ROOT / "score_loop.py"))["extend_score"]
    score = extend(observed, film["music"]["repeat_count"])
    fps = film["fps"]
    cues = {c["id"]: c for c in film["cues"]}
    assert film["total_frames"] == round(score["duration"] * fps)
    assert film["music"]["beat_times"] == score["beat_times"]
    assert film["music"]["section_times"] == score["section_times"]
    assert cues["opening_title"]["start"] + film["fade_frames"] < 3 * fps
    assert {c["id"] for c in film["cues"] if c["chapter"] == 1} == {
        "asset_qqq", "asset_qld", "asset_cash", "year_basis",
    }

    rows = table(OUT / "节拍对齐.csv")
    events = {(e["kind"], e["cue"]): e for e in film["events"]}
    assert len(events) == len(rows)
    assert {(r["事件"], r["字幕编号"]) for r in rows} == events.keys()
    for r in rows:
        kind, key = r["事件"], r["字幕编号"]
        e = events[kind, key]
        f = int(r["对齐后事件帧"])
        assert int(r["原预览事件帧"]) == e["original_frame"]
        assert 0 <= f == e["frame"] < film["total_frames"]
        beat = score["beat_times"][int(r["实测拍序（从1起）"]) - 1]
        assert abs(beat - float(r["音乐实测节拍时间（秒）"])) <= .00000051
        assert abs(f - fps * beat - float(r["偏移帧数（画面减音乐）"])) <= .000051
        assert abs(f - fps * beat) <= 3
        if key == "drop":
            assert f == film["opening_action_frame"]
        else:
            entry = cues[key]["start"]
            if kind in ("回顾卡入点", "片头标题入点", "章节入点"):
                entry += 1
            elif kind == "判断揭晓":
                entry += 1 + cues[key]["reveal_delay_frames"]
            assert f == entry, r

    holds = table(OUT / "字幕停留时长自查.csv")
    assert [r["字幕编号"] for r in holds] == [key for key in cues if key != "drop"]
    for r in holds:
        c = cues[r["字幕编号"]]
        text = r["同屏新增文字"]
        if c["layout"] == "split":
            assert len(c.get("panel_status") or c["verdicts"]) == 2, c["id"]
        for status in c.get("panel_status", []):
            assert status in text, (c["id"], status)
        assert not re.search(r"(?<![A-Za-z])[ACDEHPST][₀0]?(?![A-Za-z])", c["heading"] + text)
        count = sum(not char.isspace() for char in text)
        assert count == int(r["同屏新字数"]) == c["new_characters"]
        has_detail = bool(c["formula"] or (c["verdicts"] and not c["retained_verdicts"]))
        minimum = max(6 if c["layout"] in ("split", "grid") else 3,
                      count * .30 + (1.2 if has_detail else 0))
        assert math.isclose(minimum, float(r["合并所需秒"]), abs_tol=.00001)
        tail = fps if c["id"] == "summary" else 0
        hold = (c["end"] - c["start"] - c["reveal_delay_frames"] - film["fade_frames"] - tail) / fps
        assert r["结果"] == "通过" and hold >= minimum - 1e-7
        assert abs(hold - float(r["有效合并停留秒"])) < .00051
    print("frames", film["total_frames"], "text cues", len(holds), "events", len(rows),
          "max_error", max(abs(float(r["偏移帧数（画面减音乐）"])) for r in rows))


if __name__ == "__main__":
    main()
