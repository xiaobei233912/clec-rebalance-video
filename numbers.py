"""运行 python numbers.py 输出验算表。用 --write-timeline 生成，--check-timeline 校验。"""

import argparse
import json
import runpy
from pathlib import Path
from typing import NamedTuple


# 内部以 0.1 万为一个整数单位，表格输出时才转回万。
def amount(wan):
    whole, _, fraction = str(wan).partition(".")
    if len(fraction) > 1:
        raise ValueError(f"金额超出示例精度：{wan}")
    return int(whole) * 10 + int(fraction or 0)


def percent(value, rate):
    result, remainder = divmod(value * rate, 100)
    if remainder:
        raise ArithmeticError("百分比计算超出示例精度")
    return result


A0 = amount(200)
E = amount(5)
RESERVE_YEARS = 15
TOP_UP_PCT = 2
OPENING_QLD = amount(40)
H = RESERVE_YEARS * E
D = percent(A0, TOP_UP_PCT)
R = 30
QQQ_WEIGHT = 70
CASH_EXAMPLE = amount(77)
Balances = dict[str, int]


def num(value: int) -> str:
    whole, fraction = divmod(abs(value), 10)
    return ("-" if value < 0 else "") + (f"{whole}.{fraction}" if fraction else str(whole))


def balances(qqq, cash, *, qld=None) -> Balances:
    result = {"QQQ": amount(qqq)}
    if qld is not None:
        result["QLD"] = amount(qld)
    result["现金"] = amount(cash)
    return result


def show(state: Balances) -> str:
    return " / ".join(num(value) for value in state.values())


def year_end_qqq(opening: int, annual_pct: int) -> int:
    return percent(opening, 100 + annual_pct)


class Transfer(NamedTuple):
    source: str
    destination: str
    amount: int

    def label(self):
        return f"{self.source} → {self.destination} {num(self.amount)}"


def check(label, actual, expected):
    # 在解释器的优化模式下也保留同样的校验。
    message = f"{label}：计算值 {actual}，预期值 {expected}"
    if not __debug__ and actual != expected:
        raise AssertionError(message)
    assert actual == expected, message


def down_source(cash):
    return "现金" if cash - D >= H else "QQQ"


def up_destination(cash):
    return "QQQ" if cash >= H else "现金"


def profit_sale(opening_qld, closing_qld):
    profit = closing_qld - opening_qld
    return profit, percent(profit, R)


class Case(NamedTuple):
    name: str
    method: int
    annual_pct: int
    before: Balances
    formula: str
    move: Transfer
    after: Balances

    def row(self):
        return (self.name, show(self.before), self.formula, self.move.label(), show(self.after),
                f"{num(sum(self.before.values()))} → {num(sum(self.after.values()))}")


def checked_case(name, method, pct, before, formula, move, expected_move, expected_after):
    check(name + " 调仓方向与金额", move, expected_move)
    after = before.copy()
    after[move.source] -= move.amount
    after[move.destination] += move.amount
    check(name + " 调仓后余额", after, expected_after)
    total = sum(before.values())
    check(name + " 总额守恒", sum(after.values()), total)
    return Case(name, method, pct, before, formula, move, after)


def ratio_cases():
    opening = balances(70, 30)
    check("方法 1 年初总额", sum(opening.values()), amount(100))
    rows = []
    # 年度涨跌为输入。其后的预期值逐项取自第 4 节。
    for pct, end_qqq, total_ref, qqq_ref, cash_ref, move_ref in (
        (30, 91, 121, "84.7", "36.3", Transfer("QQQ", "现金", amount("6.3"))),
        (-20, 56, 86, "60.2", "25.8", Transfer("现金", "QQQ", amount("4.2"))),
    ):
        name = f"1 · QQQ {pct:+d}%"
        before = opening.copy()
        before["QQQ"] = year_end_qqq(opening["QQQ"], pct)
        check(name + " 调仓前", before, balances(end_qqq, 30))
        total = sum(before.values())
        target = percent(total, QQQ_WEIGHT)
        cash_target = total - target
        expected = balances(qqq_ref, cash_ref)
        check(name + " 总额及目标", (total, target, cash_target),
              (amount(total_ref), expected["QQQ"], expected["现金"]))
        excess = before["QQQ"] - target
        move = (Transfer("QQQ", "现金", excess) if excess > 0
                else Transfer("现金", "QQQ", -excess))
        formula = f"年末共 {num(total)} 万，目标 QQQ {num(target)} 万、现金 {num(cash_target)} 万"
        rows.append(checked_case(name, 1, pct, before, formula, move, move_ref, expected))
    return rows


def strategy_cases():
    opening = balances(100, 60, qld=num(OPENING_QLD))
    rows = []
    # 年末 QLD 是题设行情输入，不从 QQQ 全年涨跌推算。
    for method, pct, end_qld, cash, src_ref, dst_ref, after_ref in (
        (2, 20, 55, 60, "QLD", "现金", balances(120, "64.5", qld="50.5")),
        (2, -20, 25, 60, "现金", "QLD", balances(80, 56, qld=29)),
        (3, -20, 25, 90, "现金", "QLD", balances(80, 86, qld=29)),
        (3, -20, 25, 60, "QQQ", "QLD", balances(76, 60, qld=29)),
        (4, 20, 55, 90, "QLD", "QQQ", balances("124.5", 90, qld="50.5")),
        (4, 20, 55, 60, "QLD", "现金", balances(120, "64.5", qld="50.5")),
    ):
        name = f"{method} · QQQ {pct:+d}% · 现金 {cash} 万"
        end_qqq = year_end_qqq(opening["QQQ"], pct)
        before = {"QQQ": end_qqq, "QLD": amount(end_qld), "现金": amount(cash)}
        check(name + " 调仓前 QQQ", end_qqq, amount(120 if pct > 0 else 80))
        if pct > 0:
            profit, sale = profit_sale(opening["QLD"], before["QLD"])
            check(name + " 利润及转出额", (profit, sale), (amount(15), amount("4.5")))
            formula = (f"QLD 本年利润 {end_qld} − {num(OPENING_QLD)} = {num(profit)} 万，"
                       f"抽出 {R}% = {num(sale)} 万")
            dest = "现金"
            if method == 4:
                dest = up_destination(before["现金"])
                formula += f"，{cash} {'≥' if dest == 'QQQ' else '<'} {num(H)}"
            move = Transfer("QLD", dest, sale)
            amount_ref = amount("4.5")
        else:
            source = "现金"
            formula = f"固定补仓 {num(D)} 万"
            if method == 3:
                source = down_source(before["现金"])
                remaining = before["现金"] - D
                check(name + " 试算现金", remaining, amount(86 if cash == 90 else 56))
                formula = f"{cash} − {num(D)} = {num(remaining)} {'≥' if source == '现金' else '<'} {num(H)}"
            move = Transfer(source, "QLD", D)
            amount_ref = amount(4)
        rows.append(checked_case(name, method, pct, before, formula, move,
                                Transfer(src_ref, dst_ref, amount_ref), after_ref))
    return rows


def table(headers, rows):
    def line(cells):
        return "| " + " | ".join(cells) + " |"
    return "\n".join([line(headers), line(["---"] * len(headers)),
                      *(line(row) for row in rows)])


def cases():
    check("统一参数", (A0, E, H, D, R), (amount(200), amount(5), amount(75), amount(4), 30))
    # One accounting unit is 0.1 万. Exercise both sides of the inclusive floor.
    check("上涨年现金刚达底线", (up_destination(H - 1), up_destination(H)), ("现金", "QQQ"))
    check("下跌年补仓后刚达底线", (down_source(H + D - 1), down_source(H + D)), ("QQQ", "现金"))
    return ratio_cases() + strategy_cases()


def cash_77():
    cash = CASH_EXAMPLE
    destination = up_destination(cash)
    source = down_source(cash)
    check("77 上涨年判断及去向", (cash >= H, destination), (True, "QQQ"))
    check("77 下跌年判断及来源", (cash - D, cash - D >= H, source), (amount(73), False, "QQQ"))
    # 镜头只引用这两项判断。下跌年判断 ≥ 的命题结果为假。
    return [
        {"year": "上涨年", "expression": f"{num(cash)} ≥ {num(H)}", "result": cash >= H},
        {"year": "下跌年", "expression": f"{num(cash)} − {num(D)} = {num(cash - D)}，{num(cash - D)} ≥ {num(H)}", "result": cash - D >= H},
    ]


def report():
    rows = [case.row() for case in cases()]
    edges = [(edge["year"], edge["expression"], "成立" if edge["result"] else "不成立")
             for edge in cash_77()]
    return "\n\n".join([
        "# CLEC 四种再平衡方式 · 数字验算",
        f"金额单位为万。初始资产 {num(A0)}，每年生活费 {num(E)}，{RESERVE_YEARS} 年现金底线 {num(H)}。"
        f"固定补仓额为初始资产的 {TOP_UP_PCT}%（{num(D)} 万），上涨年抽出 QLD 本年利润的 {R}%。",
        "每行是独立场景。方法 1 余额顺序为 QQQ / 现金，其余为 QQQ / QLD / 现金。",
        table(("方法与场景", "调仓前", "计算与判断", "操作", "调仓后", "调仓前后总额"), rows),
        "## 现金同为 77 时",
        table(("年度情形", "判断", "结果"), edges),
        f"验算通过。{len(rows)} 笔调仓的方向、金额、调仓后余额与第 4 节一致，逐笔总额守恒。现金为 77 的两项判断均通过。",
    ])


def wan(value):
    """整数运算结束后转换为以万计的 JSON 数字。"""
    return value // 10 if value % 10 == 0 else value / 10


def asset_key(key):
    return "cash" if key == "现金" else key


def panel(case, numerator, denominator=1):
    """指定已完成的调仓份额。金额、增量和守恒检查均用整数运算。"""
    moved, remainder = divmod(case.move.amount * numerator, denominator)
    check("静帧金额精度", remainder, 0)
    assert 0 <= numerator <= denominator and denominator > 0
    state = case.before.copy()
    state[case.move.source] -= moved
    state[case.move.destination] += moved
    check("调仓中总额守恒", sum(state.values()), sum(case.before.values()))

    def export(values):
        return {asset_key(k): wan(v) for k, v in values.items()}

    qld = state.get("QLD", 0)
    qld_principal = min(qld, OPENING_QLD) if case.annual_pct > 0 else qld
    return {
        "method": case.method, "annual_pct": case.annual_pct,
        "before": export(case.before), "after": export(case.after),
        "balances": export(state), "total": wan(sum(state.values())),
        "transfer": {"source": asset_key(case.move.source),
                     "destination": asset_key(case.move.destination),
                     "amount": wan(case.move.amount), "progress": numerator / denominator},
        "h": wan(H), "qld_principal": wan(qld_principal), "qld_profit": wan(qld - qld_principal),
        "formula": case.formula,
    }


def timeline():
    ratio_up, ratio_down, smart_up, smart_down, defense_high, defense_low, active_high, active_low = cases()
    ordered_cases = {
        "ratio_up": ratio_up, "ratio_down": ratio_down,
        "smart_up": smart_up, "smart_down": smart_down,
        "defense_high": defense_high, "defense_low": defense_low,
        "active_high": active_high, "active_low": active_low,
    }
    data = {
        "schema_version": 1, "stage": 3, "bpm": 84, "unit": "万",
        "parameters": {"A0": wan(A0), "E": wan(E), "H": wan(H), "D": wan(D),
                       "r": R / 100, "qqq_target_weight": QQQ_WEIGHT / 100,
                       "reserve_years": RESERVE_YEARS, "top_up_pct": TOP_UP_PCT},
        "scenarios": {key: panel(case, 0) for key, case in ordered_cases.items()},
        "cash_77": cash_77(),
        "style_frames": {
            "01": {"panels": [panel(smart_up, 0)]},
            "02": {"panels": [panel(ratio_up, 1, 3)]},
            "03": {"panels": [panel(smart_down, 1, 2)]},
            "04": {"panels": [panel(defense_high, 1), panel(defense_low, 1)]},
            "05": {"panels": [panel(case, 1) for case in (ratio_up, smart_up, defense_low, active_high)]},
        },
        "style_frames_v2": {
            "01": {"panels": [panel(smart_up, 0)]},
            # 定格在转账启动时，以展示完整的 QQQ 超额层和两种现金起点。
            "02": {"panels": [panel(ratio_up, 0)]},
            "03": {"panels": [panel(smart_down, 1, 2)]},
            "04": {"panels": [panel(defense_high, 0), panel(defense_low, 0)]},
            "05": {"panels": [panel(ratio_up, 0), panel(smart_up, 1),
                              panel(defense_low, 1), panel(active_high, 1)]},
        },
    }
    for key in ("ratio_up", "ratio_down", "smart_up", "smart_down"):
        case = ordered_cases[key]
        opening = {"QQQ": wan(case.before["QQQ"] * 100 // (100 + case.annual_pct)),
                   "cash": wan(case.before["现金"])}
        if "QLD" in case.before:
            opening["QLD"] = wan(OPENING_QLD)
        data["scenarios"][key]["opening"] = opening
    timing = runpy.run_path(str(Path(__file__).with_name("film_timing.py")))
    music = json.loads((Path(__file__).parent/"assets/music/analysis.json").read_text(encoding="utf-8"))
    data["film"] = timing["build"](data, wan(CASH_EXAMPLE), music)
    # The original 84 BPM storyboard supplies the accepted editorial reference
    # cut. The music-synced timeline publishes the measured tempo.
    data["bpm"] = music["measured_bpm"]
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--write-timeline", action="store_true", help="按已验算的规则生成 timeline.json")
    group.add_argument("--check-timeline", action="store_true", help="逐项比对 timeline.json 和规则生成值")
    group.add_argument("--write-alignment", action="store_true", help="按实测音轨生成节拍对齐 CSV")
    parser.add_argument("--path", type=Path, default=Path(__file__).with_name("timeline.json"),
                        help="选择时间轴文件，默认位于脚本同目录")
    args = parser.parse_args()
    if args.write_alignment:
        timing = runpy.run_path(str(Path(__file__).with_name("music_timing.py")))
        timing["export"](timeline(), Path(__file__).parent/"deliverables/apple-polish-v3/节拍对齐.csv")
    elif args.write_timeline:
        data = json.dumps(timeline(), ensure_ascii=False, indent=2, allow_nan=False)
        args.path.write_text(data + "\n", encoding="utf-8")
    elif args.check_timeline:
        actual = json.loads(args.path.read_text(encoding="utf-8"))
        expected = timeline()
        # 按 JSON 语义区分布尔值与数字，键顺序和缩进不影响结果。
        actual_text = json.dumps(actual, sort_keys=True, ensure_ascii=False)
        expected_text = json.dumps(expected, sort_keys=True, ensure_ascii=False)
        if actual_text != expected_text:
            parser.exit(1, "timeline.json 与规则生成值不一致，请核对差异。\n")
        print("timeline.json 校验通过。")
    else:
        print(report())


if __name__ == "__main__":
    main()
