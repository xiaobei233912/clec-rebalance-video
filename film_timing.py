"""Editorial timing in beats. numbers.py resolves every example into the canonical JSON."""
import math
import runpy
from pathlib import Path

FPS = 30
FADE = 12
CHAPTERS = ("开场", "三种资产", "全组合比例再平衡", "聪明再平衡", "弹性 1.0 / 防守型", "弹性 2.0 / 积极型", "四种方法，四选一")
RECTS = {
    "full": [(0, 0, 540, 960)],
    "single": [(0, 176, 540, 375)],
    "split": [(20, 240, 500, 170), (20, 499, 500, 170)],
    "grid": [(29, 250, 220, 160), (255, 250, 220, 160),
             (29, 520, 220, 160), (255, 520, 220, 160)],
}

SUMMARY = ("恢复 70/30 比例", "涨转利润，跌补定额", "现金不足，QQQ 补", "现金够，利润转 QQQ")


def letter_count(text):
    """Count Han characters, Latin letters, digits, punctuation and signs; ignore whitespace."""
    return sum(not c.isspace() for c in text)


def prepare_reading(cues, visuals, data):
    """Compile reading events and allocate frames before placing motion inside each cue."""
    scenarios = data["scenarios"]
    branch_keys = {"defense_decide", "defense_flow", "defense_result", "defense_idea", "defense_risk",
                   "active_decide", "active_flow", "active_result", "active_risk"}
    previous = []
    for c, visual in zip(cues, visuals):
        verdicts = []
        if c["id"] in branch_keys:
            for key in visual[0]:
                p = scenarios[key]
                if p["method"] == 3:
                    rule = p["formula"]
                    passed = p["before"]["cash"] - p["transfer"]["amount"] >= p["h"]
                else:
                    passed = p["before"]["cash"] >= p["h"]
                    rule = f"{p['before']['cash']:g} {'≥' if passed else '<'} {p['h']:g}"
                verdicts.append({"text":rule, "result":passed})
        if c["id"] == "cash77":
            for r in data["cash_77"]:
                rule = (r["expression"] if r["result"] else
                        r["expression"].split("，")[0] + f" < {data['parameters']['H']:g}")
                verdicts.append({"label":r["year"], "text":rule, "result":r["result"]})
        if c["id"] == "profit":
            c["note"] = "无新增投入时"
        c["verdicts"] = verdicts
        c["retained_verdicts"] = bool(verdicts and verdicts == previous)
        previous = verdicts
        delayed = bool(c["lines"] and (c["formula"] or (verdicts and not c["retained_verdicts"])))
        c["reveal_delay_frames"] = 21 if delayed else 0
        items = [*c["lines"], c["formula"], c.get("note", "")]
        if not c["retained_verdicts"]:
            items += [v.get("label","") + v["text"] + ("✓" if v["result"] else "×") for v in verdicts]
        if c["id"] == "summary":
            cash_panel = data["style_frames_v2"]["05"]["panels"][3]
            c["cash_reference_label"] = f"{cash_panel['balances']['cash']:g}\nH {cash_panel['h']:g}"
            items += list(SUMMARY)
            items.append(c["cash_reference_label"])
        count = sum(letter_count(s) for s in items)
        c["new_characters"] = count
        c["required_seconds"] = round(max(2., count * .22), 2) if count else 0.
        fade_out = FPS if c["id"] == "summary" else 0
        # Conservative: even the full simultaneous character load must fit
        # after the final new layer has reached full opacity.
        c["reading_min_frames"] = (math.ceil(c["required_seconds"] * FPS - 1e-8)
                                   + c["reveal_delay_frames"] + FADE + fade_out if count else 0)


def build(data, cash_example, music):
    sc, par = data["scenarios"], data["parameters"]
    bpm = data["bpm"]
    beat = lambda n: round(n * 60 * FPS / bpm)
    fmt = lambda v: f"{v:g}"
    d, h = fmt(par["D"]), fmt(par["H"])
    d_formula = f"D = A₀ × 2% = {d} 万"
    r, s = fmt(100 * par["r"]), fmt(sc["smart_up"]["transfer"]["amount"])
    profit = fmt(sc["smart_up"]["qld_profit"])
    s_formula = f"S = {r}% × {profit} = {s} 万"
    rup, rdn = sc["ratio_up"], sc["ratio_down"]
    up_sale, down_buy = fmt(rup["transfer"]["amount"]), fmt(rdn["transfer"]["amount"])
    targets = [f"{fmt(p['total'])} × 70% = {fmt(p['after']['QQQ'])}" for p in (rup, rdn)]
    vis = []
    events = []
    cues = []
    chapters = [beat(n) for n in (0, 17, 77, 133, 203, 266, 322, 343)]

    def add(b, name, keys, mode, lines="", formula="", heading="", p0=0, p1=None, frame=None):
        start = beat(b) if frame is None else frame
        chapter = max(i for i, f in enumerate(chapters[:-1]) if f <= start)
        cues.append(dict(id=name, chapter=chapter, start=start, heading=heading or CHAPTERS[chapter],
                         lines=lines.split("|") if lines else [], formula=formula))
        vis.append((keys.split(), mode, p0, p1 if p1 is not None else p0))

    add(0, "drop", "opening_full", "sweep", p0=0,p1=.24)
    add(4, "opening_title", "opening_full", "sweep", "同样的三种资产|不同的调仓规则", heading="四种再平衡方式", p0=.24,p1=1)
    add(17, "asset_qqq", "setup_QQQ", "rack", "追踪纳斯达克 100 指数", heading="QQQ")
    add(24, "asset_qld", "setup_QLD", "rack", "追求指数每日两倍的杠杆基金|长期收益未必为两倍", heading="QLD")
    add(32, "asset_cash", "setup_cash", "rack", "现金及类现金防守部位", heading="现金")
    add(38, "year_basis", "setup_front", "rack", "每年检查一次|涨跌只看 QQQ 全年表现", heading="怎样判断涨跌")
    add(45, "profit", "setup_P", "hold", "只算 QLD 本年利润", "P = 年末 QLD − 年初 QLD", "本年利润")
    add(53, "initial", "setup_D", "hold", "初始资产基准固定", f"A₀ = {par['A0']} 万", "固定补入额")
    add(61, "dose", "setup_D", "hold", "下跌补固定额", d_formula, "固定补入额")
    add(67, "reserve", "setup_H", "hold", "十五年生活费", f"H = 15 × {par['E']} = {h} 万", "现金参考线")
    add(73, "choice", "setup", "hold", "四种方法，四选一", heading="选择一种方法")
    add(77, "ratio_title", "ratio_up_market", "hold", "各年示例独立", "QQQ / 现金 = 70 / 30")
    add(84, "ratio_up_market", "ratio_up", "market", "上涨后 QQQ 占比提高", f"年末 T = {fmt(rup['before']['QQQ'])} + {fmt(rup['before']['cash'])} = {fmt(rup['total'])}")
    add(91, "ratio_up_target", "ratio_up", "before", "亮层超出目标", targets[0])
    add(98, "ratio_up_flow", "ratio_up", "flow", f"卖出 {up_sale} 万 QQQ|转入现金")
    add(105, "ratio_up_end", "ratio_up", "after", "恢复目标比例", f"QQQ {fmt(rup['after']['QQQ'])}  /  现金 {fmt(rup['after']['cash'])}")
    add(110, "ratio_down_market", "ratio_down", "market", "换看下跌年", f"年末 T = {fmt(rdn['before']['QQQ'])} + {fmt(rdn['before']['cash'])} = {fmt(rdn['total'])}")
    add(116, "ratio_down_target", "ratio_down", "before", "虚线标出缺口", targets[1])
    add(122, "ratio_down_flow", "ratio_down", "flow", f"从现金拨出 {down_buy} 万|买入 QQQ")
    add(128, "ratio_idea", "ratio_down", "after", "偏离多少，就调回多少")
    add(133, "smart_title", "smart_up_market", "hold", "QQQ 不动|只调 QLD 和现金")
    add(141, "smart_up_market", "smart_up", "market", "上涨年，先计算本年利润", f"P = {fmt(sc['smart_up']['before']['QLD'])} − {fmt(sc['smart_up']['opening']['QLD'])} = {profit} 万")
    add(150, "smart_profit", "smart_up", "before", "顶部亮层是本年利润")
    add(158, "smart_s", "smart_up", "before", "只转出利润的三成", s_formula)
    add(166, "smart_up_flow", "smart_up", "flow", "从 QLD 利润转入现金", f"S = {s} 万")
    add(174, "smart_up_end", "smart_up", "after", "其余利润留存", f"QLD {fmt(sc['smart_up']['after']['QLD'])}  /  现金 {fmt(sc['smart_up']['after']['cash'])}")
    add(181, "smart_down_market", "smart_down", "market", "另看一个下跌年")
    add(187, "smart_down_d", "smart_down", "before", "改用固定补入额", d_formula)
    add(193, "smart_down_flow", "smart_down", "flow", "用现金补入 QLD", f"D = {d} 万")
    add(199, "smart_idea", "smart_down", "after", "涨转利润，跌补定额")
    add(203, "defense_title", "defense_high defense_low", "before", "下跌年，先检查现金储备")
    add(209, "recall_up", "smart_up", "recall", "上涨年同方法 2", heading="上涨年回顾")
    add(0, "defense_test", "defense_high defense_low", "before", "补入后，现金还够吗？", "C − D ≥ H ?", frame=beat(209)+90)
    add(222, "defense_inputs", "defense_high defense_low", "before", "C 是调仓前的现金余额", f"D = {d} 万   H = {h} 万")
    add(229, "defense_decide", "defense_high defense_low", "before", "补入后比较")
    add(237, "defense_flow", "defense_high defense_low", "flow", "现金足够就用现金|不足则由 QQQ 出资")
    add(246, "defense_result", "defense_high defense_low", "after", "两种情形都补入 QLD", f"D = {d} 万")
    add(254, "defense_idea", "defense_high defense_low", "afterhold", "现金不足时，守住现金储备")
    add(261, "defense_risk", "defense_high defense_low", "afterhold", "QQQ 转 QLD，|这部分的股票敞口增加")
    add(266, "active_title", "active_high active_low", "before", "上涨年，先检查现金余额")
    add(272, "recall_down", "defense_high defense_low", "recall", "下跌年同方法 3", heading="下跌年回顾")
    add(0, "active_test", "active_high active_low", "before", "现金已经达到参考线吗？", "C ≥ H ?", frame=beat(272)+90)
    add(283, "active_decide", "active_high active_low", "before", "比较当前现金", f"H = {h} 万")
    add(291, "active_flow", "active_high active_low", "flow", "已达标，利润转 QQQ|未达标，利润转现金", f"S = {s} 万")
    add(300, "active_result", "active_high active_low", "after", "相同转出额，不同去向")
    add(305, "active_risk", "active_high active_low", "afterhold", "积极型不保证收益更高")
    add(310, "cash77", "cash77", "hold", heading=f"同样是 {cash_example} 万现金")
    add(322, "summary", "summary1 summary2 summary3 summary4", "sweep", p0=0,p1=1)

    prepare_reading(cues, vis, data)
    durations = [b-a["start"] for a,b in zip(cues, [c["start"] for c in cues[1:]]+[chapters[-1]])]
    holds = [c["reading_min_frames"] + (2 if c["new_characters"] else 0) for c in cues]
    durations = [max(base, hold) for base, hold in zip(durations, holds)]
    profit_index = next(i for i, c in enumerate(cues) if c["id"] == "smart_profit")
    assert cues[profit_index + 1]["id"] == "smart_s"
    # Preserve the combined slot. Use just the one-line hold on the glowing layer
    # and let the subsequent calculation use every released frame.
    durations[profit_index + 1] += durations[profit_index] - holds[profit_index]
    durations[profit_index] = holds[profit_index]
    elapsed = 0
    for cue, duration in zip(cues, durations):
        cue["start"] = elapsed
        elapsed += duration
    timing = runpy.run_path(str(Path(__file__).with_name("music_timing.py")))
    elapsed, opening_action, original, structure = timing["fit"](cues, vis, elapsed, music, FPS)
    chapters = [next(c["start"] for c in cues if c["chapter"]==i) for i in range(len(CHAPTERS))] + [elapsed]
    for i,(cue, (keys, mode, p0, p1)) in enumerate(zip(cues,vis)):
        start=cue["start"]
        end=cues[i+1]["start"] if i+1<len(cues) else chapters[-1]
        cue["end"]=end
        segments=[]
        def part(a,b,sfx,u0,u1):
            if b>a:
                segments.append(dict(start=a,end=b,keys=[k+sfx for k in keys],u0=u0,u1=u1))
        if cue["id"]=="drop":
            part(start,opening_action,"",p0,p0)
            part(opening_action,end,"",p0,p1)
        elif mode=="rack":
            rack_end=start+round(.85*FPS)
            part(start,rack_end,"",0,1)
            part(rack_end,end,"",1,1)
        elif mode=="market":
            part(start,end,"_market",0,1)
        elif mode=="before":
            # Spend the final 18 frames growing the glass before the beat that starts the flow.
            flow_next = i+1<len(vis) and vis[i+1][1]=="flow"
            at=end-18 if flow_next else end
            part(start,at,"_grow",0,0)
            part(at,end,"_grow",0,1)
        elif mode in ("flow","recall"):
            part(start,end,"",0,1)
            kind = "回顾卡入点" if mode == "recall" else "管内流动"
            events.append((kind,start+(mode=="recall"),cue["id"]))
        elif mode=="after":
            retract=min(start+60,end-18)
            part(start,retract,"",1,1)
            part(retract,retract+18,"_release",0,1)
            part(retract+18,end,"_release",1,1)
        elif mode=="afterhold":
            part(start,end,"_release",1,1)
        else:
            part(start,end,"",p0,p1)
        cue["segments"]=segments
        cue["layout"]=("full" if keys==["opening_full"] else "grid" if len(keys)==4 else
                       "split" if len(keys)==2 else "single")
        if cue["id"] in ("defense_decide","active_decide","cash77"):
            events.append(("判断揭晓",start+cue["reveal_delay_frames"]+1,cue["id"]))
        if cue["id"]=="opening_title":
            events.append(("片头标题入点", start+1, cue["id"]))
        if start in chapters[:-1]:
            cut = opening_action if start == 0 else start
            events.extend([("章节入点",cut+(start!=0),cue["id"]),("转场",cut,cue["id"])])
    rows = [dict(kind=k,frame=f,cue=c) for k,f,c in events]
    timing["attach_measurements"](rows, original, music, FPS)
    byid = {c["id"]: c for c in cues}
    for row in rows:
        if row["cue"] in structure and row["kind"] in ("章节入点", "转场"):
            row["section_reference"] = structure[row["cue"]]
        if row["kind"]=="判断揭晓":
            row["original_frame"] += byid[row["cue"]]["reveal_delay_frames"]
        if row["kind"]=="片头标题入点":
            row["original_frame"] += 1
    assert len(rows)==26
    assert sum(bool(c["new_characters"]) for c in cues)==47
    beats=[round(t*FPS) for t in music["beat_times"] if round(t*FPS)<elapsed]
    return dict(fps=FPS,total_frames=chapters[-1],cash_reference_example=cash_example,
                chapter_names=list(CHAPTERS),chapter_starts=chapters,
                rects={k:[list(r) for r in rs] for k,rs in RECTS.items()},fade_frames=FADE,
                opening_action_frame=opening_action, music=dict(analysis="assets/music/analysis.json",
                duration=music["duration"],section_times=music["section_times"],beat_times=music["beat_times"]),
                beats=beats,cues=cues,events=rows)
