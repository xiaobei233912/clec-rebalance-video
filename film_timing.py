"""Compile the viewer's questions, worked examples and reading holds into the film timeline."""
import math
import runpy
from pathlib import Path

FPS = 30
FADE = 8
DETAIL_DELAY = 8
CHAPTERS = ("开场", "三种资产", "全组合比例再平衡", "聪明再平衡", "弹性 1.0 / 防守型", "弹性 2.0 / 积极型", "按调仓目标选四种方法")
RECTS = {
    "full": [(0, 0, 540, 960)],
    "single": [(0, 176, 540, 375)],
    "split": [(20, 240, 500, 170), (20, 499, 500, 170)],
    "grid": [(29, 250, 220, 160), (255, 250, 220, 160),
             (29, 520, 220, 160), (255, 520, 220, 160)],
}


def layout_for(keys):
    if keys == ["opening_full"]:
        return "full"
    return {1: "single", 2: "split", 4: "grid"}[len(keys)]


def prepare_reading(cues):
    """Budget fully opaque reading time; counting the joined text matches the overlay audit."""
    previous = []
    for c in cues:
        verdicts = c["verdicts"]
        retained = bool(verdicts and verdicts == previous)
        c["retained_verdicts"] = retained
        previous = verdicts
        detail = bool(c["formula"] or (verdicts and not retained))
        items = [*c["lines"], c["formula"]]
        if not retained:
            items.extend(v.get("label", "") + v["text"] for v in verdicts)
        items.extend(c.get("panel_status", []))
        items.extend(c.get("summary_cards", []))
        items.append(c.get("cash_reference_label", ""))
        count = sum(not char.isspace() for item in items for char in item)
        c["new_characters"] = count
        c["reveal_delay_frames"] = DETAIL_DELAY if detail and c["lines"] else 0
        floor = 6.0 if c["layout"] in ("grid", "split") else 3.0
        required = max(floor, count * .30 + (1.2 if detail else 0)) if count else 0.
        c["required_seconds"] = round(required, 2)
        tail = FPS if c["id"] == "summary" else 0
        c["reading_min_frames"] = (math.ceil(required * FPS - 1e-8)
                                   + c["reveal_delay_frames"] + FADE + tail if count else 0)


def build(data, cash_example, music):
    sc, par = data["scenarios"], data["parameters"]
    rup, rdn = sc["ratio_up"], sc["ratio_down"]
    up = sc["smart_up"]
    weight = round(par["qqq_target_weight"] * 100)
    share = f"{weight}/{100-weight}"
    rate = round(100 * par["r"])
    gain = up["qld_profit"]
    sale = up["transfer"]["amount"]
    dose, floor = par["D"], par["H"]
    vis, events, cues = [], [], []

    def add(chapter, name, keys, mode, lines="", formula="", heading="", p0=0, p1=None,
            verdicts=(), panel_status=()):
        keys = keys.split()
        cue = dict(id=name, chapter=chapter, heading=heading or CHAPTERS[chapter],
                   layout=layout_for(keys), lines=lines.split("|") if lines else [],
                   formula=formula, verdicts=list(verdicts))
        if panel_status:
            cue["panel_status"] = list(panel_status)
        cues.append(cue)
        vis.append((keys, mode, p0, p0 if p1 is None else p1))
        return cue

    add(0, "drop", "opening_full", "sweep", p1=.15)
    add(0, "opening_title", "opening_full", "sweep", "QQQ、QLD 和现金|四种方法，哪种适合你？",
        heading="涨跌过后，年底怎么调仓？", p0=.15, p1=1)
    add(1, "asset_qqq", "setup_QQQ", "rack", "跟踪纳斯达克 100 指数", heading="QQQ · 核心指数仓")
    add(1, "asset_qld", "setup_QLD", "rack", "追求指数单日涨跌的两倍", heading="QLD · 两倍杠杆仓")
    add(1, "asset_cash", "setup_cash", "rack", "留作生活费，也能用来补仓", heading="现金 · 防守仓")
    add(1, "year_basis", "setup_front", "rack", "每年年底检查一次|涨跌看 QQQ 全年表现", heading="什么时候调仓？")

    add(2, "ratio_title", "ratio_up_market", "hold", f"先看只持有 QQQ 和现金的组合|年底调回 {weight}% 和 {100-weight}%")
    add(2, "ratio_up_market", "ratio_up", "market", "QQQ 上涨，占比越过目标")
    for market, case in (("up", rup), ("down", rdn)):
        key = f"ratio_{market}"
        if market == "down":
            add(2, "ratio_down_market", key, "market", "换个下跌年，QQQ 低于目标")
        add(2, key + "_target", key, "before", "按年末总额重算 QQQ 目标",
            f"{case['total']:g}万 × {weight}% = {case['after']['QQQ']:g}万")
        transfer = case["transfer"]["amount"]
        move = f"卖出 {transfer:g}万 QQQ，转入现金" if market == "up" else f"用 {transfer:g}万现金买 QQQ"
        add(2, key + "_flow", key, "flow", move)
        if market == "up":
            add(2, "ratio_up_end", key, "after", f"调仓后回到 {share}")
        else:
            add(2, "ratio_idea", key, "after", "涨卖跌买，把比例调回来")

    add(3, "smart_title", "smart_up_market", "hold", "这次持有三种资产|QQQ 不动，只调 QLD 和现金")
    add(3, "smart_up_market", "smart_up", "market", "先算 QLD 利润，本例年内未买卖",
        f"年末 {up['before']['QLD']:g}万 − 年初 {up['opening']['QLD']:g}万 = {gain:g}万")
    add(3, "smart_profit", "smart_up", "before", f"抽走 {rate}% 利润，转出 {sale:g}万")
    add(3, "smart_up_flow", "smart_up", "flow", f"从 QLD 转 {sale:g}万到现金")
    add(3, "smart_up_end", "smart_up", "after", "剩下的利润留在 QLD")
    add(3, "smart_down_market", "smart_down", "market", "下跌年改按初始资产补仓",
        f"固定补仓 = 初始 {par['A0']:g}万 × {par['top_up_pct']:g}% = {dose:g}万")
    add(3, "smart_down_d", "smart_down", "before", f"从现金预留 {dose:g}万")
    add(3, "smart_down_flow", "smart_down", "flow", f"用这 {dose:g}万买入 QLD")
    add(3, "smart_idea", "smart_down", "after", "上涨按利润，跌时补定额")

    defense = "defense_high defense_low"
    active = "active_high active_low"

    def branch_labels(keys):
        rows = []
        overview = []
        for key in keys.split():
            case = sc[key]
            cash = case["before"]["cash"]
            after_dose = case["method"] == 3
            tx = case["transfer"]
            available = cash - tx["amount"] if after_dose else cash
            passed = available >= case["h"]
            if after_dose:
                outcome = "现金补 QLD" if tx["source"] == "cash" else f"卖 {tx['source']} 补 QLD"
                basis = f"试扣余 {available:g}万"
            else:
                outcome = "利润存现金" if tx["destination"] == "cash" else f"利润买 {tx['destination']}"
                basis = f"{available:g}万"
            rows.append(dict(result=passed, text=f"{basis} {'≥' if passed else '<'} {floor:g}万 → {outcome}"))
            status = ("够用" if after_dose else "达标") if passed else "不足"
            overview.append(f"{status} → {outcome}")
        return rows, overview

    dv, defense_overview = branch_labels(defense)
    av, active_overview = branch_labels(active)
    add(4, "defense_title", defense, "before", "方法 2 加上生活费底线",
        f"每年 {par['E']:g}万 × {par['reserve_years']} 年 = {floor:g}万", panel_status=defense_overview)
    add(4, "recall_up", "smart_up", "recall", f"上涨仍抽 {rate}% 的 QLD 利润存现金", heading="上涨怎么调？")
    add(4, "defense_decide", defense, "before", f"若拿出 {dose:g}万，现金还够 {floor:g}万吗？", verdicts=dv)
    add(4, "defense_flow", defense, "flow", f"两组都买 {dose:g}万 QLD", verdicts=dv)
    add(4, "defense_result", defense, "after", "卖 QQQ 换 QLD 会增加杠杆敞口", verdicts=dv)
    add(5, "active_title", active, "before", f"现金够 {floor:g}万，利润改买 QQQ", panel_status=active_overview)
    add(5, "recall_down", defense, "recall", f"下跌仍先试扣 {dose:g}万",
        heading="下跌怎么调？", panel_status=defense_overview)
    add(5, "active_decide", active, "before", f"当前现金够 {floor:g}万底线吗？", verdicts=av)
    add(5, "active_flow", active, "flow", f"同样抽出 {sale:g}万利润，去向不同", verdicts=av)
    add(5, "active_result", active, "after", "利润买股票，也会承担更多波动", verdicts=av)

    ex_up, ex_down = data["cash_77"]
    compare = [dict(label=ex_up["year"], result=ex_up["result"],
                    text=f"{cash_example:g}万 ≥ {floor:g}万 → 利润买 QQQ"),
               dict(label=ex_down["year"], result=ex_down["result"],
                    text=f"试扣 {dose:g}万余 {cash_example-dose:g}万 < {floor:g}万 → 卖 QQQ 补 QLD")]
    add(5, "cash77", "cash77", "hold", heading=f"同样是 {cash_example:g}万现金", verdicts=compare)
    summary = add(6, "summary", "summary1 summary2 summary3 summary4", "sweep",
                  heading="你更看重什么？", p1=1)
    summary["summary_cards"] = [
        f"想守比例\n调回 {share}", "想保留核心\nQQQ 不动",
        "想守生活费\n不足时卖 QQQ", "想增加股票\n现金够再买 QQQ",
    ]
    panel = data["style_frames_v2"]["05"]["panels"][3]
    summary["cash_reference_label"] = f"现金 {panel['balances']['cash']:g}万\n底线 {panel['h']:g}万"

    prepare_reading(cues)
    # Include two quiet frames beyond each measured hold. The editor distributes unused
    # score time across the reading cues, keeping the opening question on the second pulse.
    elapsed = 0
    for cue in cues:
        cue["start"] = elapsed
        elapsed += round(.8 * FPS) if cue["id"] == "drop" else cue["reading_min_frames"] + 2
    timing = runpy.run_path(str(Path(__file__).with_name("music_timing.py")))
    elapsed, opening_action, original, structure, music = timing["fit"](cues, vis, elapsed, music, FPS)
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
        row["original_frame"] += row["frame"] - byid[row["cue"]]["start"]
    assert len({c["id"] for c in cues}) == len(cues)
    assert cues[1]["start"] + FADE < 3 * FPS
    assert all(c["end"] - c["start"] >= c["reading_min_frames"] for c in cues)
    beats=[round(t*FPS) for t in music["beat_times"] if round(t*FPS)<elapsed]
    return dict(fps=FPS,total_frames=chapters[-1],cash_reference_example=cash_example,
                chapter_names=list(CHAPTERS),chapter_starts=chapters,
                rects={k:[list(r) for r in rs] for k,rs in RECTS.items()},fade_frames=FADE,
                opening_action_frame=opening_action, music=dict(analysis="assets/music/analysis.json",
                duration=music["duration"],section_times=music["section_times"],beat_times=music["beat_times"],
                repeat_count=music["repeat_count"]),
                beats=beats,cues=cues,events=rows)
