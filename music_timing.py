"""Fit fully readable cue lengths to beats measured on the stereo review score."""
import csv
import math
import runpy
from pathlib import Path


class NoReadableCut(ValueError):
    """The score needs more beats to satisfy the caption and cut constraints."""


def fit(cues, visuals, duration, measured, fps):
    extend = runpy.run_path(str(Path(__file__).with_name("score_loop.py")))["extend_score"]
    phrase = measured["repeat"]
    length = phrase["source_out_seconds"] - phrase["source_in_seconds"]
    repeats = max(0, math.ceil((duration / fps - measured["duration"]) / length))
    while True:
        score = extend(measured, repeats)
        try:
            return (*fit_score(cues, visuals, duration, score, fps), score)
        except NoReadableCut:
            repeats += 1


def fit_score(cues, visuals, duration, music, fps):
    beats = music["beat_times"]
    total = round(music["duration"] * fps)
    assert total > 0 and beats == sorted(set(beats)) and len(beats) >= 2
    assert all(0 <= t < music["duration"] for t in beats)
    beat_frames = {round(t * fps) for t in beats}
    first = round(beats[0] * fps)
    assert first < cues[1]["start"], "Opening action would start after the title"

    # Spread any remaining score time over the reading cues. The short cold open
    # stays at its intended length even if the final music phrase was extended.
    opening_end = cues[1]["start"]
    stretch = (total - opening_end) / (duration - opening_end)
    original = [0] + [round(opening_end + (c["start"] - opening_end) * stretch)
                      for c in cues[1:]] + [total]
    targets = []
    # A nearby novelty boundary can move a chapter by at most 1.5 beats.
    # Snap to its neighbouring measured pulse, not to a bare segment time.
    intervals = sorted(b - a for a, b in zip(beats, beats[1:]))
    middle = len(intervals) // 2
    typical_beat = (intervals[(len(intervals) - 1) // 2] + intervals[middle]) / 2
    structure = {}
    preferred = {}
    # Non-zero text alpha first appears one frame into the typography dissolve.
    # Cuts and transfer clips start at their first frame on the timeline.
    for i, (cue, (_, mode, _, _)) in enumerate(zip(cues, visuals)):
        chapter_cut = i and cue["chapter"] != cues[i-1]["chapter"]
        shot = cue["id"]
        if chapter_cut:
            boundary = min(music["section_times"], key=lambda s: abs(s - original[i]/fps))
            if abs(boundary-original[i]/fps) <= 1.5*typical_beat:
                structure[shot] = boundary
                preferred[i] = round(fps * min(beats, key=lambda t: abs(t-boundary)))
        if shot in ("defense_decide", "active_decide", "cash77"):
            targets.append(cue["reveal_delay_frames"] + 1)
        elif shot == "opening_title" or mode == "recall":
            targets.append(1)
        elif chapter_cut or mode == "flow":
            targets.append(0)
        else:
            targets.append(None)

    # Prefix-min dynamic programming: for each possible cut time, keep the
    # cheapest earlier path that leaves its preceding cue fully readable.
    minimum = [max(1, c["reading_min_frames"] + (2 if c["new_characters"] else 0)) for c in cues]
    minimum[0] = max(1, first + 15)
    lower = 0
    upper = total - sum(minimum)
    old_costs = {0: 0.}
    parents = []
    for i in range(1, len(cues)+1):
        lower += minimum[i-1]
        upper += minimum[i-1]
        offset = targets[i] if i < len(targets) else None
        if i == len(cues):
            candidates = [total]
        elif offset is None:
            candidates = range(lower, upper+1)
        else:
            candidates = sorted(f-offset for f in beat_frames if lower <= f-offset <= upper)
        old = sorted(old_costs)
        pos = 0
        best_cost = float("inf")
        best_time = None
        costs, links = {}, {}
        for t in candidates:
            while pos < len(old) and old[pos] <= t-minimum[i-1]:
                prev = old[pos]
                if old_costs[prev] < best_cost:
                    best_cost, best_time = old_costs[prev], prev
                pos += 1
            if best_time is None:
                continue
            penalty = (t-original[i])**2 * (6 if offset is not None else 1)
            if i in preferred:
                penalty += 36*(t-preferred[i])**2
            costs[t] = best_cost + penalty
            links[t] = best_time
        if not costs:
            raise NoReadableCut(f"No readable cut fitting measured beats at cue boundary {i}")
        old_costs = costs
        parents.append(links)
    t = total
    for i in reversed(range(len(cues))):
        t = parents[i][t]
        cues[i]["start"] = t
    assert t == 0
    return total, first, dict(zip((c["id"] for c in cues), original)), structure


def attach_measurements(events, original, music, fps):
    measured = music["beat_times"]
    for event in events:
        frame = event["frame"]
        idx = min(range(len(measured)), key=lambda j: abs(frame/fps - measured[j]))
        beat = measured[idx]
        event.update(beat_index=idx+1, beat_time=beat,
                     offset_frames=round(frame - beat*fps, 6),
                     original_frame=original[event["cue"]])
        assert abs(event["offset_frames"]) <= 3, event


def export(data, path):
    film = data["film"]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as stream:
        w = csv.writer(stream)
        w.writerow(["事件","字幕编号","原预览事件帧","对齐后事件帧","对齐后时间（秒）","实测拍序（从1起）",
                    "音乐实测节拍时间（秒）","偏移帧数（画面减音乐）","剪辑调整帧数","最近段落边界（秒）",
                    "章卡参考段落（秒）"])
        for e in film["events"]:
            seconds = e["frame"] / film["fps"]
            section = min(film["music"]["section_times"], key=lambda t: abs(t - seconds))
            w.writerow([e["kind"],e["cue"],e["original_frame"],e["frame"],f"{seconds:.6f}",e["beat_index"],
                        f"{e['beat_time']:.6f}",f"{e['offset_frames']:+.4f}",e["frame"]-e["original_frame"],
                        f"{section:.6f}",f"{e['section_reference']:.6f}" if "section_reference" in e else ""])
    temporary.replace(path)
