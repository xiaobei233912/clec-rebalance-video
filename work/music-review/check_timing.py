"""Cross-check the HD film's card pacing, chapter logic and measured score."""
import csv
import json
import math
import re
import runpy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "deliverables/apple-polish-v3"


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
    title = cues["opening_title"]
    assert title["eyebrow"] == "CLEC 资产配置策略" and title["heading"] == "CLEC 四种再平衡策略"
    assert title["lines"] == ["QQQ、QLD 与现金的年度调仓法则"]
    assert title["start"] == 0 and film["fade_frames"] < 2*fps < title["end"] - title["exit_frames"]
    question = cues["opening_question"]
    assert question["start"] == title["end"] and question["heading"].replace("\n","") == "同样三类资产，年底涨跌后怎么调？"
    assert question["lines"] == ["四种方法，层层进阶"]
    cards = [title, question]
    for index, name in enumerate(("chapter_ratio", "chapter_smart", "chapter_defense", "chapter_active"), 2):
        cue = cues[name]
        assert cue["start"] == film["chapter_starts"][index]
        cards.append(cue)
    assert all(c["layout"] == "card" and not any(s["keys"] for s in c["segments"]) for c in cards)
    assert all(not re.search(r"\d+([.]\d+)?\s*万", "".join(c["lines"]))
               for c in cues.values() if c["id"].endswith("_flow"))
    assert "上涨" in cues["summary"]["summary_cards"][3] and "利润转买 QQQ" in cues["summary"]["summary_cards"][3]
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
        entry = cues[key]["start"]
        if kind in ("回顾卡入点", "片头标题入点", "片头提问入点", "章节入点"):
            entry += 1
        elif kind == "判断揭晓":
            entry += 1 + cues[key]["reveal_delay_frames"]
        assert f == entry, r

    holds = table(OUT / "字幕停留时长自查.csv")
    assert [r["字幕编号"] for r in holds] == list(cues)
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
        speed = .16 if c["layout"] == "card" else .30
        minimum = max(6 if c["layout"] in ("split", "grid") else 3,
                      count * speed + (1.2 if has_detail else 0))
        assert math.isclose(minimum, float(r["合并所需秒"]), abs_tol=.00001)
        tail = c["exit_frames"]
        hold = (c["end"] - c["start"] - c["reveal_delay_frames"] - film["fade_frames"] - tail) / fps
        assert r["结果"] == "通过" and hold >= minimum - 1e-7
        assert abs(hold - float(r["有效合并停留秒"])) < .00051
    print("frames", film["total_frames"], "text cues", len(holds), "events", len(rows),
          "max_error", max(abs(float(r["偏移帧数（画面减音乐）"])) for r in rows))


if __name__ == "__main__":
    main()
