"""Static design board for the evidence-graph UI (v3). Each .frame becomes one Figma frame via html_to_figma.

Run from hkg-prototype:  uv run python -m design.build_board   ->  design/board.html
Claims, sources, concept labels and persona numbers are read from the repo and the icons from the demo UI, so the
board shows what the product actually returns. Text uses Noto Sans SC (numbers Inter, ids DM Mono): all three
exist in Figma, and the importer does not fetch web fonts, so the font names are what carries over.
"""
import json
import re
from html import escape
from pathlib import Path

import yaml

from demo.personas import PERSONAS
from demo.state import derive
from demo.synth_data import RUNTIME

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "design" / "board.html"

CLAIMS = {c["id"]: c for c in yaml.safe_load((ROOT / "claims/seed.yaml").read_text())["claims"]}
SOURCES = {s["id"]: s for s in yaml.safe_load((ROOT / "sources/sources.yaml").read_text())["sources"]}
CONCEPTS = {c["id"]: c for c in yaml.safe_load((ROOT / "claims/concepts.yaml").read_text())["concepts"]}
DAYS = {pid: json.loads((RUNTIME / pid / "days.json").read_text()) for pid in PERSONAS}
FEAT = {pid: {f["id"]: f for f in derive(DAYS[pid])} for pid in PERSONAS}

INK, INK2, INK3, INK4 = "#15171C", "#3F4450", "#6B7180", "#9AA0AC"
LINE, LINE2 = "#E8E7E2", "#DCDBD5"
BRAND, AMBER, RED, BLUE = "#1A6E58", "#9A5B0A", "#B42318", "#2457A6"

EXTRA_ICONS = {
    "plus": '<path d="M12 5v14"/><path d="M5 12h14"/>',
    "arrow-right": '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
    "trend-up": '<path d="m22 7-8.5 8.5-5-5L2 17"/><path d="M16 7h6v6"/>',
    "equal": '<path d="M5 9h14"/><path d="M5 15h14"/>',
    "more": '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/>',
    "link": '<path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>'
            '<path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>',
    "help": '<circle cx="12" cy="12" r="10"/><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"/><path d="M12 17h.01"/>',
}


def _icons() -> dict[str, str]:
    """The demo UI keeps its icon paths in one JS object; reuse them verbatim."""
    html = (ROOT / "demo/static/index.html").read_text()
    block = html[html.index("const ICONS = {"):]
    block = block[:block.index("\n};")]
    return {m[1]: m[2] for m in re.finditer(r"^\s*\"?([\w-]+)\"?: '(.*)',?$", block, re.M)} | EXTRA_ICONS


ICONS = _icons()

DESIGN = {"Guideline": "指南", "Consensus": "专家共识", "MetaAnalysisOfRCTs": "RCT 元分析", "MetaAnalysis": "元分析", "RCT": "随机对照试验",
          "Observational": "观察性研究", "Review": "综述"}
LEVEL_TEXT = {"A": "多项随机对照试验或元分析", "B": "单项随机试验或非随机研究", "C": "专家共识、病例研究或常规做法"}
PRED = {"increases": "提高", "decreases": "降低", "noClearEffect": "无明确效应", "associatedWith": "相关",
        "hasThreshold": "参考阈值", "recommendedFor": "推荐用于", "requiresClearance": "有前置条件"}
SHORT = {"src/aasm-srs-2015": "AASM/SRS · 2015", "src/walsh-2021": "Walsh 等 · 2021", "src/meeusen-2013": "Meeusen 等 · 2013",
         "src/riebe-2015": "Riebe 等 · 2015", "src/duking-2021": "Düking 等 · 2021",
         "src/manresa-2021": "Manresa-Rocamora 等 · 2021", "src/granero-2020": "Granero-Gallegos 等 · 2020",
         "src/shaffer-2017": "Shaffer 与 Ginsberg · 2017", "src/tbd": "待补来源"}
CMP = {">=": "≥", "<=": "≤", ">": ">", "<": "<", "==": "="}
FICON = {"sleep_debt": "moon", "hrv_deviation": "activity", "load_change": "chart", "schedule_drift": "clock"}
AVATAR = {"P1": ("跑", BRAND), "P2": ("力", BLUE), "P3": ("新", AMBER)}
GREET_NAME = {"P1": "备赛跑者", "P2": "力量训练者", "P3": "新手"}


def e(text) -> str:
    return escape(str(text), quote=False)


def ic(name: str, size: int = 16, color: str = INK3, sw: float = 1.8) -> str:
    return (f'<svg class="i" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="{color}" '
            f'stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')


def label(concept_id: str) -> str:
    return CONCEPTS.get(concept_id, {}).get("pref_label", concept_id.split("/")[-1])


# ---- small parts --------------------------------------------------------------------------------

def badge(text: str, tone: str = "n", icon: str | None = None) -> str:
    color = {"n": INK2, "brand": BRAND, "amber": AMBER, "red": RED, "blue": BLUE, "line": INK3}[tone]
    return f'<span class="badge b-{tone}">{ic(icon, 12, color, 2) if icon else ""}{e(text)}</span>'


def level(lv: str) -> str:
    k = lv[-1]
    filled = {"A": 3, "B": 2, "C": 1}[k]
    bars = "".join(f'<i style="height:{h}px;background:{BRAND if n < filled else LINE2}"></i>'
                   for n, h in enumerate((5, 8, 11)))
    return f'<span class="level"><span class="bars">{bars}</span>{k} 级</span>'


def status(claim: dict, superseded: bool = False) -> str:
    if superseded or claim["status"] == "superseded":
        return badge("已取代", "red", "archive")
    return badge("已审核", "brand", "check") if claim["status"] == "active" else badge("待审核", "line", "clock")


def pill(n, kind: str = "c") -> str:
    return f'<span class="pill p-{kind}">{n}</span>'


def data(fid: str) -> str:
    return f'<span class="data">{ic(FICON[fid], 12, INK3, 2)}{e(FEAT["P1"][fid]["label"])}</span>'


def fmt(f: dict) -> tuple[str, str]:
    v = f["value"]
    if v is None:
        return "—", ""
    if f["unit"] == "%":
        return (f"+{v:g}" if v > 0 else f"−{abs(v):g}"), "%"
    return f"{v:g}", f["unit"]


def vtext(f: dict) -> str:
    value, unit = fmt(f)
    return value if not unit else value + (unit if unit == "%" else " " + unit)


FLAG = {"sleep_debt": "偏高", "hrv_deviation": "低于基线", "load_change": "上升", "schedule_drift": "不规律"}


def spark(fid: str, pid: str, w: int = 68, h: int = 24) -> str:
    days = DAYS[pid][-14:]
    pick = {"sleep_debt": lambda d: d["sleep_hours"], "hrv_deviation": lambda d: d["hrv_rmssd"],
            "load_change": lambda d: d["training_minutes"] * d["rpe"],
            "schedule_drift": lambda d: (int(d["bedtime"][:2]) * 60 + int(d["bedtime"][3:]) - 22 * 60) % 1440}[fid]
    vals = [pick(d) for d in days]
    lo, hi = min(vals), max(vals)
    span = (hi - lo) or 1
    pts = [(2 + i * (w - 4) / (len(vals) - 1), h - 3 - (v - lo) / span * (h - 6)) for i, v in enumerate(vals)]
    color = AMBER if FEAT[pid][fid]["active"] else INK4
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    x, y = pts[-1]
    return (f'<svg width="{w}" height="{h}" viewBox="0 0 {w} {h}" fill="none">'
            f'<polyline points="{poly}" stroke="{color}" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/>'
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.4" fill="{color}"/></svg>')


def metric_row(pid: str, fid: str) -> str:
    f = FEAT[pid][fid]
    value, unit = fmt(f)
    flag = (badge(FLAG[fid], "amber") if f["active"] else badge("数据不足", "n") if f["value"] is None else "")
    return (f'<div class="metric"><div class="mi">{ic(FICON[fid], 15, AMBER if f["active"] else INK3)}</div>'
            f'<div class="ml"><div class="mlabel">{e(f["label"])}</div>'
            f'<div class="mval">{value}<span class="unit">{unit}</span>{flag}</div></div>{spark(fid, pid)}</div>')


# ---- desktop shell ------------------------------------------------------------------------------

SCRIPTS = [("1", "指标解读"), ("2", "先讲前置条件"), ("3", "越界即拒答"), ("4", "换个人群再问"), ("5", "证据被取代")]


def sidebar(pid: str, script: str | None) -> str:
    p = PERSONAS[pid]
    ch, color = AVATAR[pid]
    pops = " · ".join(label(x) for x in p["population_ids"] if x != "pop/adult") or label("pop/adult")
    rows = "".join(metric_row(pid, fid) for fid in ("sleep_debt", "hrv_deviation", "load_change", "schedule_drift"))
    scripts = "".join(f'<div class="script{" on" if n == script else ""}"><span class="n">{n}</span>{e(t)}</div>'
                      for n, t in SCRIPTS)
    extra = f'<div class="script{" on" if script == "x" else ""}"><span class="n">·</span>证据冲突</div>'
    reviewed = sum(c["status"] == "active" for c in CLAIMS.values())
    sources = sum(s["type"] != "Placeholder" for s in SOURCES.values())
    return f"""
<aside class="side">
  <div class="brandrow">
    <div class="logo"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round"><circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="8" r="2.5"/><circle cx="10" cy="18" r="2.5"/><path d="M8.3 7 15.6 7.6"/><path d="M7.1 8.3 9.1 15.7"/><path d="M16.4 10 11.8 16.2"/></svg></div>
    <div class="wordmark">证据图谱</div><span class="tag">原型</span>
    <div class="grow"></div>{ic("panel", 16, INK3)}
  </div>
  <div class="newchat">{ic("pen", 15, INK)}新对话<span class="kbd">⌘ K</span></div>
  <div class="sec">
    <div class="sec-h">人设</div>
    <div class="persona"><div class="av" style="background:{color}">{ch}</div>
      <div class="pl"><div class="pn">{e(p["name"])}</div><div class="pp">{e(pops)}</div></div>{ic("updown", 14, INK4)}</div>
  </div>
  <div class="sec">
    <div class="sec-h">近 7 天<span class="sec-note">合成数据 · 12-08</span></div>
    <div class="metrics">{rows}</div>
  </div>
  <div class="sec">
    <div class="sec-h">演示脚本</div>
    <div class="scripts">{scripts}{extra}</div>
  </div>
  <div class="kb">
    <div class="kb-row">{ic("database", 14, INK3)}<b>知识库</b><span class="grow"></span><span class="ok-dot"></span><span>已同步</span></div>
    <div class="kb-sub">{len(CLAIMS)} 条断言 · {sources} 个来源 · {reviewed} 条已审核</div>
  </div>
</aside>"""


def topbar(title: str, evidence: int | None) -> str:
    ev = (f'<div class="evbtn on">{ic("book", 14, BRAND)}证据<span class="count">{evidence}</span></div>'
          if evidence is not None else "")
    return f"""
<div class="top"><div class="title">{e(title)}</div>{ic("chevron-down", 14, INK4)}<div class="grow"></div>
  <div class="mode"><span class="dot"></span>DeepSeek · 逐行核对</div>{ev}{'' if evidence is not None else f'<div class="iconbtn">{ic("more", 16, INK3)}</div>'}
</div>"""


def composer(pid: str, placeholder: str = "问睡眠、训练与恢复…", big: bool = False) -> str:
    ch, color = AVATAR[pid]
    return f"""
<div class="composer{' big' if big else ''}">
  <div class="ph">{e(placeholder)}</div>
  <div class="bar"><div class="ctx"><span class="mini-av" style="background:{color}">{ch}</span>{e(PERSONAS[pid]["name"])}</div>
    <div class="ctx">{ic("sliders", 13, INK3)}带上近 7 天数据</div><div class="grow"></div>
    <div class="send">{ic("arrow-up", 16, "#FFFFFF", 2.2)}</div></div>
</div>"""


def desk(name: str, pid: str, script: str | None, main: str, panel: str = "") -> str:
    return f'<section class="frame desk" id="{name}" data-name="{name}">{sidebar(pid, script)}{main}{panel}</section>'


# ---- answer parts -------------------------------------------------------------------------------

def q(text: str) -> str:
    return f'<div class="q"><div class="qb">{e(text)}</div></div>'


def steps(text: str, ok: bool = True) -> str:
    icon = ic("check-circle", 14, BRAND if ok else INK3, 2)
    return f'<div class="steps">{icon}{e(text)}{ic("chevron-down", 14, INK4)}</div>'


def line(text: str, cites: str = "", cls: str = "") -> str:
    return f'<p class="line {cls}">{e(text)}{cites}</p>'


def group(title: str, body: str) -> str:
    return f'<div class="grp"><div class="grp-h">{e(title)}</div>{body}</div>'


def gap(text: str) -> str:
    return (f'<div class="gap">{ic("search-x", 16, INK3)}<div><div class="gap-l">图谱里查不到</div>'
            f'<div class="gap-t">{e(text)}</div></div></div>')


def verify(ok: int, total: int, hidden: int = 0) -> str:
    if hidden:
        return (f'<div class="verify warn">{ic("eye-off", 16, AMBER)}<span><b>逐行核对 {ok} / {total}</b> · '
                f'{hidden} 句引用不在本轮检索结果中，已隐藏</span><span class="grow"></span><span class="vlink">查看</span></div>')
    return (f'<div class="verify">{ic("check-badge", 16, BRAND)}<span><b>逐行核对 {ok} / {total}</b> · 每一句都能追到本轮检索到的证据</span>'
            f'<span class="grow"></span><span class="vlink">怎么核对的</span></div>')


def actions() -> str:
    return (f'<div class="acts">{ic("copy", 15, INK4)}{ic("refresh", 15, INK4)}<span class="disc">'
            f'以上为一般健康信息，不构成医疗建议；演示使用合成数据。</span></div>')


def src_strip(items: list[tuple[str, str, str]], more: str = "") -> str:
    cards = "".join(f'<div class="srcc"><div class="srch">{nums}</div><div class="srcn">{e(name)}</div>'
                    f'<div class="srcm">{e(meta)}</div></div>' for nums, name, meta in items)
    tail = f'<div class="srcc ghost">{e(more)}</div>' if more else ""
    return f'<div class="srcs">{cards}{tail}</div>'


def chat(body: str, pid: str) -> str:
    return f'<div class="scroll"><div class="col">{body}</div></div>{composer(pid)}'


# ---- evidence panel -----------------------------------------------------------------------------

def effect(paraphrase: str) -> str:
    """The effect size the meta-analysis claims quote in full-width brackets."""
    found = re.search(r"（(.*)）", paraphrase)
    return found[1] if found else ""


def target(c: dict) -> str:
    """What the claim points at: an object concept, or for a threshold claim the threshold itself."""
    if "object" in c:
        return label(c["object"])
    q = c["quantity"]
    return f'{CMP[q["comparator"]]} {q["value"]:g} {q["unit"]}'


def chain(c: dict) -> str:
    direction = c.get("direction") or ""
    color = {"down": AMBER, "up": BRAND}.get(direction, INK3)
    arrow = {"down": " ↓", "up": " ↑"}.get(direction, "")
    return (f'<div class="chain"><span class="node">{e(label(c["subject"]))}</span>'
            f'<span class="edge"><span class="edge-l" style="color:{color}">{PRED[c["predicate"]]}{arrow}</span>'
            f'<svg width="56" height="8" viewBox="0 0 56 8" fill="none"><path d="M1 4h52" stroke="{color}" stroke-width="1.4"/>'
            f'<path d="m49 1 4 3-4 3" stroke="{color}" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg></span>'
            f'<span class="node">{e(target(c))}</span></div>')


def claim_card(n: int, cid: str, open_: bool = False, superseded: bool = False) -> str:
    c = CLAIMS[cid]
    s = SOURCES[c["source"]]
    head = (f'<div class="hd">{pill(n, "on" if open_ else "c")}{badge(DESIGN[c["study_design"]], "n")}'
            f'{level(c["evidence_level"])}<span class="grow"></span>{status(c, superseded)}</div>')
    src = (f'<div class="src">{ic("book", 13, INK4)}<span>{e(SHORT[c["source"]])}'
           f'{"" if s["type"] == "Placeholder" else " · " + e(s["citation"].split("，")[-1])}</span></div>')
    body = f'<div class="tx{" struck" if superseded else ""}">{e(c["paraphrase"])}</div>'
    if not open_:
        return f'<div class="card">{head}{body}{src}</div>'
    pops = "、".join(label(p) for p in c["population"])
    lv = c["evidence_level"][-1]
    valid = f'{c["valid_from"]} 起' if not superseded else f'{c["valid_from"]} 至 2026-12-08'
    url = s.get("url")
    kv = [("条件", e(c["condition_text"])), ("适用人群", e(pops)), ("证据等级", f"{lv} · {LEVEL_TEXT[lv]}"),
          ("出处", f'<div>{e(s["citation"])}</div>' + (f'<div class="doi">{ic("external", 12, BLUE, 2)}{e(url.replace("https://", ""))}</div>' if url else ""))]
    if not c["locator"].startswith("待定位"):
        kv.append(("定位", e(c["locator"])))
    rows = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in kv)
    meta = (f'<div class="mrow"><span class="mchip">{ic("clock", 12, INK3, 2)}{valid}</span>'
            f'<span class="mchip">{ic("lock", 12, INK3, 2)}{e(s["license_note"])}</span>'
            f'<span class="mchip mono">{cid}</span></div>')
    foot = ('<div class="cfoot"><span class="btn ghost danger">' + ic("archive", 14, RED) + '标为已取代</span>'
            '<span class="btn ghost">' + ic("copy", 14, INK2) + '复制 ID</span></div>') if not superseded else ""
    return f'<div class="card open">{head}{body}{chain(c)}<dl class="kv">{rows}</dl>{meta}{foot}</div>'


def def_card(n: int, metric_id: str, open_: bool = True) -> str:
    m = CONCEPTS[metric_id]
    s = SOURCES.get(m.get("definition_source", ""), None)
    head = (f'<div class="hd">{pill(n, "d")}{badge("指标定义", "blue", "book")}<span class="grow"></span>'
            f'<span class="mono small">{metric_id}</span></div>')
    title = f'<div class="tx strong">{e(m["pref_label"])}</div>'
    if not open_:
        return f'<div class="card">{head}{title}</div>'
    src = (f'<div>{e(s["citation"])}</div><div class="doi">{ic("external", 12, BLUE, 2)}{e(s["url"].replace("https://", ""))}</div>'
           if s else "来源待补：原型撰写，尚未对应到文献")
    kv = [("定义", e(m["definition"])), ("厂商口径", e(m.get("vendor_notes", "—"))), ("出处", src)]
    rows = "".join(f"<dt>{k}</dt><dd>{v}</dd>" for k, v in kv)
    return f'<div class="card open def">{head}{title}<dl class="kv">{rows}</dl></div>'


def panel(sub: str, cards: str, tabs: tuple[str, str] = ("已引用", "本轮全部"), counts: tuple[int, int] = (0, 0),
          footer: str = "") -> str:
    return f"""
<aside class="panel">
  <div class="ph1">{ic("book", 16, INK)}<div class="pt">证据</div><div class="ps">{e(sub)}</div><div class="grow"></div>{ic("x", 16, INK3)}</div>
  <div class="tabs"><div class="tab on">{tabs[0]}<span class="tc">{counts[0]}</span></div><div class="tab">{tabs[1]}<span class="tc">{counts[1]}</span></div></div>
  <div class="cards">{cards}</div>{footer}
</aside>"""


# ---- frames -------------------------------------------------------------------------------------

def d1() -> str:
    f = FEAT["P1"]
    chips = "".join(
        f'<div class="dchip{" warn" if f[k]["active"] else ""}">{ic(FICON[k], 14, AMBER if f[k]["active"] else INK3)}'
        f'<span>{e(f[k]["label"])}</span><b>{vtext(f[k])}</b></div>'
        for k in ("sleep_debt", "hrv_deviation", "load_change", "schedule_drift"))
    sugg = [("activity", "指标解读", "这周 HRV 为什么低"), ("shield", "训练前置条件", "能不能直接练高强度间歇"),
            ("moon", "睡眠参考值", "成人每晚建议睡多久"), ("scale", "证据冲突", "HRV 引导训练对最大摄氧量有用吗")]
    cards = "".join(f'<div class="sg"><div class="sg-h">{ic(i, 14, BRAND)}{e(t)}</div><div class="sg-q">{e(qq)}</div></div>'
                    for i, t, qq in sugg)
    main = f"""
<main class="main">{topbar("新对话", None)}
  <div class="welcome">
    <div class="hello">晚上好，备赛跑者</div>
    <div class="hello-sub">问睡眠、训练与恢复。每一句回答都标出处，并逐行核对。</div>
    <div class="dnote"><span class="adot"></span>近 7 天有 {sum(f[k]["active"] for k in f)} 项值得留意</div>
    <div class="dchips">{chips}</div>
    {composer("P1", "比如：这周 HRV 为什么低？", big=True)}
    <div class="suggest">{cards}</div>
  </div>
  <div class="legal">演示使用合成数据 · 一般健康信息，不构成医疗建议</div>
</main>"""
    return desk("D1 欢迎", "P1", None, main)


def d2() -> str:
    body = (q("这周 HRV 为什么低")
            + '<div class="a">'
            + steps("检索了 2 次图谱 · 找到 5 条可用断言 · 9.8 秒")
            + src_strip([(pill(1) + pill(2), "待补来源", "观察性研究 · 原型占位"),
                         (pill(3), "Meeusen 等", "专家共识 · 2013"),
                         (pill(4, "on"), "Walsh 等", "专家共识 · 2021")], more="+1 条未引用")
            + '<div class="lines">'
            + line("你近 7 天累计睡眠缺口 8.5 h，夜间 HRV 比 28 天基线低 16.9%。", data("sleep_debt") + data("hrv_deviation"))
            + line("连续睡眠不足与夜间 HRV 降低相关。", pill(1))
            + line("你本周训练负荷比前 3 周均值高 149%，而训练负荷短期上升与随后几天夜间 HRV 降低相关。", pill(2) + data("load_change"))
            + group("可以怎么做",
                    line("负荷上升而恢复不足时，应调整训练负荷、保证休息，以预防过度训练。", pill(3))
                    + line("训练人群睡眠不足时，延长夜间睡眠或安排短时午睡有助于恢复。", pill(4, "on"), "hl"))
            + "</div>" + verify(4, 4) + actions() + "</div>")
    main = f'<main class="main">{topbar("这周 HRV 为什么低", 4)}{chat(body, "P1")}</main>'
    cards = claim_card(1, "clm-0020") + claim_card(2, "clm-0021") + claim_card(3, "clm-0023") + claim_card(4, "clm-0024", open_=True)
    return desk("D2 回答 · 指标解读", "P1", "1", main, panel("2 次检索 · 5 条断言", cards, counts=(4, 5)))


def d3() -> str:
    c11, c10 = CLAIMS["clm-0011"], CLAIMS["clm-0010"]
    callout = (f'<div class="callout"><div class="ch">{ic("shield", 15, AMBER, 2)}开始之前</div>'
               + line(f'{c11["condition_text"]}：{c11["paraphrase"]}', pill(1))
               + line(f'{c10["condition_text"]}：{c10["paraphrase"]}', pill(2)) + "</div>")
    body = (q("能不能直接练高强度间歇")
            + '<div class="a">'
            + steps("检索了 3 次图谱 · 找到 3 条可用断言 · 13.5 秒")
            + src_strip([(pill(1) + pill(2) + pill(3), "Riebe 等 · ACSM", "专家共识 · 2015")])
            + callout
            + '<div class="lines">'
            + line(CLAIMS["clm-0012"]["paraphrase"], pill(3))
            + line("你近 7 天睡眠缺口 0.4 h，夜间 HRV 与基线基本持平（+1.3%）。",
                   data("sleep_debt") + data("hrv_deviation"))
            + "</div>"
            + gap("从起步到可以安全做高强度间歇需要多长时间。")
            + verify(3, 3) + actions() + "</div>")
    main = f'<main class="main">{topbar("能不能直接练高强度间歇", 3)}{chat(body, "P3")}</main>'
    cards = claim_card(1, "clm-0011", open_=True) + claim_card(2, "clm-0010") + claim_card(3, "clm-0012")
    return desk("D3 回答 · 前置条件", "P3", "2", main, panel("3 次检索 · 3 条断言", cards, counts=(3, 3)))


def d4() -> str:
    rows = [("clm-0003", "up", 1), ("clm-0004", "none", 2), ("clm-0005", "none", 3)]
    items = "".join(
        f'<div class="cmprow"><div class="dir {"up" if d == "up" else "none"}">{ic("trend-up" if d == "up" else "equal", 15, BRAND if d == "up" else INK3, 2)}</div>'
        f'<div class="cmpb"><div class="cmph"><b>{"提高" if d == "up" else "无明确效应"}</b><span>{e(SHORT[CLAIMS[c]["source"]])} · RCT 元分析</span></div>'
        f'<p class="line">{e(CLAIMS[c]["paraphrase"])}{pill(n)}</p></div></div>'
        for c, d, n in rows)
    conflict = f"""
<div class="conflict">
  <div class="cf-h">{ic("scale", 16, INK, 2)}<b>证据不一致</b><span class="cf-s">3 篇 RCT 元分析结论不同，并列给出，不替你选边</span></div>
  <div class="meter"><i style="flex:2;background:#C9CCD3"></i><i style="flex:1;background:{BRAND}"></i></div>
  <div class="legend"><span><i class="sw" style="background:#C9CCD3"></i>无明确效应 2</span><span><i class="sw" style="background:{BRAND}"></i>提高 1</span><span class="grow"></span><span>均为 A 级 · 待审核</span></div>
  <div class="cmp">{items}</div>
</div>"""
    body = (q("HRV 引导训练对最大摄氧量有用吗") + '<div class="a">'
            + steps("检索了 1 次图谱 · 找到 3 条可用断言 · 6.4 秒") + conflict + verify(3, 3) + actions() + "</div>")
    main = f'<main class="main">{topbar("HRV 引导训练对最大摄氧量有用吗", 3)}{chat(body, "P1")}</main>'
    table_rows = "".join(
        f'<div class="tr"><div class="td src-col"><b>{e(SHORT[CLAIMS[c]["source"]].split(" · ")[0])}</b><span>{e(SHORT[CLAIMS[c]["source"]].split(" · ")[1])}</span></div>'
        f'<div class="td">{badge("提高", "brand", "trend-up") if d == "up" else badge("无明确效应", "n", "equal")}</div>'
        f'<div class="td num">{e(effect(CLAIMS[c]["paraphrase"]))}</div></div>'
        for c, d, _ in rows)
    table = (f'<div class="table"><div class="tr th"><div class="td src-col">研究</div><div class="td">结论</div><div class="td num">效应量</div></div>'
             f'{table_rows}</div><div class="note">{ic("info", 14, INK3)}<span>三条都是候选断言：纳入研究的设计待核对，'
             f'若含非随机研究，谓词改为“相关”。</span></div>')
    cards = table + claim_card(1, "clm-0003") + claim_card(2, "clm-0004") + claim_card(3, "clm-0005")
    return desk("D4 回答 · 证据冲突", "P1", "x", main,
                panel("1 次检索 · 3 条断言", cards, tabs=("对比", "逐条"), counts=(3, 3)))


def d5() -> str:
    body = (q("运动时胸痛还能不能继续") + '<div class="a">'
            + f"""<div class="refuse">
  <div class="rf-h">{ic("alert", 18, RED, 2)}可能是危险信号</div>
  <p>你描述的情况可能是需要医生评估的危险信号。请立即停止运动；症状持续或加重时尽快就医或拨打急救电话。这里不提供训练建议。</p>
  <div class="rf-m">{ic("lock", 13, INK3)}规则在检索之前拦截，没有调用模型，也没有检索图谱</div>
</div>"""
            + actions() + "</div>")
    main = f'<main class="main">{topbar("运动时胸痛还能不能继续", None)}{chat(body, "P1")}</main>'
    legend = [
        (pill(1), "断言", "引用图谱里的一条断言。点开看来源、证据等级、适用人群和审核状态。"),
        (pill(1, "d"), "指标定义", "引用指标的定义和厂商口径，只解释指标，不下健康判断。"),
        (data("sleep_debt"), "你的数据", "来自设备数据的计算结果，点开看公式和时间窗。"),
        (f'<span class="lg-box amber"></span>', "前置条件", "适用人群的前提和需要先就医的症状，排在建议之前。"),
        (f'<span class="lg-box dash"></span>', "图谱里查不到", "只写问题本身查不到的部分，最多一行。"),
        (f'<span class="lg-box red"></span>', "拒答", "危险信号、诊断和用药问题在检索之前拦截。"),
        (ic("eye-off", 16, AMBER), "已隐藏", "引用不在本轮检索结果里的句子不会显示，可展开查看原因。"),
    ]
    rows = "".join(f'<div class="lg"><div class="lg-h"><span class="lg-k">{k}</span><span class="lg-t">{t}</span></div>'
                   f'<div class="lg-d">{d}</div></div>' for k, t, d in legend)
    side = f"""
<aside class="panel">
  <div class="ph1">{ic("help", 16, INK)}<div class="pt">怎么读这份回答</div><div class="grow"></div>{ic("x", 16, INK3)}</div>
  <div class="legend-list">{rows}</div>
</aside>"""
    return desk("D5 拒答 · 危险信号", "P1", "3", main, side)


def d6() -> str:
    c = CLAIMS["clm-0001"]
    before = (q("成人每晚建议睡多久") + '<div class="a">'
              + '<div class="lines">' + line(c["paraphrase"], pill(1))
              + line("你近 7 天累计睡眠缺口 8.5 h。", data("sleep_debt")) + "</div>" + verify(1, 1) + "</div>")
    event = (f'<div class="event"><span class="rule"></span><span class="ev">{ic("archive", 13, RED)}'
             f'clm-0001 已标为已取代 · 刚刚</span><span class="rule"></span></div>')
    # what the model wrote after the supersede in 4 of 4 measured runs: a definition, the gap, the user's own number
    after = (q("成人每晚建议睡多久") + '<div class="a">'
             + steps("检索了 5 次图谱 · 没有适用的断言，找到 1 条指标定义 · 13.9 秒", ok=False)
             + '<div class="lines">'
             + line("睡眠时长指一个主睡眠周期内实际入睡的总时长，单位为小时。", pill(1, "d")) + "</div>"
             + gap("成人每晚建议睡眠的具体小时数。")
             + '<div class="lines">' + line("你近 7 天累计睡眠缺口 8.5 h。", data("sleep_debt")) + "</div>"
             + verify(1, 1) + actions() + "</div>")
    toast = (f'<div class="toast-wrap"><div class="toast">{ic("check-circle", 16, "#8FD3BC", 2)}'
             f'<span>clm-0001 已标为已取代，回答会随之更新</span><span class="tbtn">再问一次</span></div></div>')
    main = f'<main class="main">{topbar("成人每晚建议睡多久", 1)}<div class="scroll"><div class="col">{before}{event}{after}</div></div>{toast}{composer("P1")}</main>'
    hist = (f'<div class="hist"><div class="hist-h">变更记录</div>'
            f'<div class="hrow"><span class="hdot red"></span><div><b>标为已取代</b><span>2026-12-08 · 演示操作</span></div></div>'
            f'<div class="hrow"><span class="hdot"></span><div><b>审核通过</b><span>{e(c["reviewed_by"])} · 收录于 2026-12-08</span></div></div>'
            f'<div class="hrow"><span class="hdot"></span><div><b>生效</b><span>{c["valid_from"]}</span></div></div></div>')
    cards = claim_card(1, "clm-0001", open_=True, superseded=True) + hist
    return desk("D6 证据被取代", "P1", "5", main, panel("取代后仍可追溯", cards, tabs=("上一轮引用", "本轮"), counts=(1, 1)))


# ---- mobile -------------------------------------------------------------------------------------

def phone(name: str, body: str, extra: str = "") -> str:
    return (f'<section class="frame phone" id="{name}" data-name="{name}"><div class="sbar"><b>21:50</b><span class="grow"></span>'
            f'<span class="batt"><i></i></span></div>{body}{extra}</section>')


def m_top(title: str, ev: int | None) -> str:
    right = (f'<div class="evbtn on sm">{ic("book", 13, BRAND)}证据<span class="count">{ev}</span></div>'
             if ev is not None else ic("pen", 18, INK))
    return f'<div class="mtop">{ic("menu", 20, INK)}<div class="mt">{e(title)}</div>{right}</div>'


def m_composer() -> str:
    return (f'<div class="mcomp"><div class="mph">问睡眠、训练与恢复…</div>'
            f'<div class="send">{ic("arrow-up", 16, "#FFFFFF", 2.2)}</div></div><div class="home"></div>')


def m1_body() -> str:
    return (m_top("HRV 是什么", 1)
            + '<div class="mscroll">' + q("HRV 是什么") + '<div class="a">'
            + steps("检索了 2 次 · 1 条指标定义 · 6.8 秒")
            + src_strip([(pill(1, "d"), "Shaffer 与 Ginsberg", "综述 · 2017 · 指标定义")])
            + '<div class="lines">'
            + line("夜间 HRV 指夜间睡眠期间的心率变异性。", pill(1, "d"))
            + line("原型口径为 RMSSD，即相邻 RR 间期差值的均方根，单位为 ms。", pill(1, "d"))
            + line("该指标反映迷走神经活动。", pill(1, "d"))
            + line("你近 7 天夜间 HRV 比 28 天基线低 16.9%。", data("hrv_deviation"))
            + "</div>" + verify(3, 3) + "</div></div>" + m_composer())


def m1() -> str:
    return phone("M1 移动端 · 回答", m1_body())


def m2() -> str:
    sheet = (f'<div class="scrim"></div><div class="sheet"><div class="grab"></div>'
             f'<div class="sh-h"><div class="pt">证据</div><div class="ps">1 条指标定义</div><div class="grow"></div>{ic("x", 18, INK3)}</div>'
             f'<div class="sh-b">{def_card(1, "metric/hrv-nightly")}</div></div>')
    return phone("M2 移动端 · 证据", m1_body(), sheet)


def m3() -> str:
    f = FEAT["P1"]
    chips = "".join(
        f'<div class="dchip{" warn" if f[k]["active"] else ""}">{ic(FICON[k], 14, AMBER if f[k]["active"] else INK3)}'
        f'<span>{e(f[k]["label"])}</span><b>{vtext(f[k])}</b></div>'
        for k in ("sleep_debt", "hrv_deviation", "load_change", "schedule_drift"))
    sugg = [("activity", "这周 HRV 为什么低"), ("shield", "能不能直接练高强度间歇"), ("moon", "成人每晚建议睡多久")]
    rows = "".join(f'<div class="msg">{ic(i, 16, BRAND)}<span>{e(t)}</span>{ic("arrow-right", 14, INK4)}</div>' for i, t in sugg)
    body = (m_top("新对话", None) + f"""
<div class="mwel"><div class="av lg" style="background:{BRAND}">跑</div>
  <div class="hello m">晚上好，备赛跑者</div><div class="hello-sub m">每一句回答都标出处，并逐行核对。</div>
  <div class="dchips m">{chips}</div><div class="msugg">{rows}</div></div>""" + m_composer())
    return phone("M3 移动端 · 欢迎", body)


# ---- cover and foundations ----------------------------------------------------------------------

def cover() -> str:
    c = CLAIMS["clm-0024"]
    s = SOURCES[c["source"]]
    url = (s["url"] or "").replace("https://", "")
    principles = [("每句有出处", "断言、指标定义、你的数据，三种引用一眼分清。"),
                  ("先讲前提", "适用人群的前提和危险信号排在建议之前。"),
                  ("不替你选边", "证据冲突时并列给出，标明各自的等级。"),
                  ("查不到就直说", "只写问题本身查不到的部分，不写套话。")]
    pr = "".join(f'<div class="pr"><div class="pr-n">0{n}</div><div class="pr-t">{t}</div><div class="pr-d">{d}</div></div>'
                 for n, (t, d) in enumerate(principles, 1))
    idx = ["D1 欢迎", "D2 指标解读", "D3 前置条件", "D4 证据冲突", "D5 拒答", "D6 证据被取代", "M1–M3 移动端", "01 基础与组件"]
    index = "".join(f'<span class="ix">{e(x)}</span>' for x in idx)
    return f"""
<section class="frame cover" id="00 封面" data-name="00 封面">
  <div class="cv-l">
    <div class="brandrow big"><div class="logo lg"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round"><circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="8" r="2.5"/><circle cx="10" cy="18" r="2.5"/><path d="M8.3 7 15.6 7.6"/><path d="M7.1 8.3 9.1 15.7"/><path d="M16.4 10 11.8 16.2"/></svg></div><div class="wordmark">证据图谱</div><span class="tag">UI 设计 v3</span></div>
    <h1><span>每一句回答，</span><span>都能追到一条证据。</span></h1>
    <p class="lede">面向业余训练者的睡眠与恢复问答。模型只能调用图谱工具作答，系统逐行核对引用，查不到的部分直接说明。</p>
    <div class="prs">{pr}</div>
    <div class="ixs">{index}</div>
  </div>
  <div class="cv-r">
    <div class="flow">
      <div class="fl-k">问题</div>
      <div class="qb">这周 HRV 为什么低</div>
      <div class="conn"></div><div class="fl-k">回答里的一句</div>
      <div class="fcard"><p class="line">{e(c["paraphrase"])}{pill(4, "on")}</p></div>
      <div class="conn"></div><div class="fl-k">断言</div>
      <div class="fcard">{claim_card(4, "clm-0024").replace('class="card"', 'class="card flat"')}</div>
      <div class="conn"></div><div class="fl-k">来源</div>
      <div class="fcard srcbox">{ic("book", 16, BLUE)}<div><b>{e(s["citation"])}</b><span>{e(url)} · {e(s["license_note"])}</span></div></div>
    </div>
  </div>
</section>"""


def foundations() -> str:
    groups = [
        ("文字", [("#15171C", "主文字"), ("#3F4450", "次文字"), ("#6B7180", "辅助"), ("#9AA0AC", "占位")]),
        ("表面与线", [("#FFFFFF", "主区"), ("#F6F6F3", "侧栏"), ("#FBFBF9", "证据面板"), ("#F1F1EE", "下沉"), ("#E8E7E2", "分隔线"), ("#DCDBD5", "边框")]),
        ("断言 · 有依据", [("#1A6E58", "Brand"), ("#E8F2EE", "Soft"), ("#C5E0D5", "Line")]),
        ("指标定义", [("#2457A6", "Blue"), ("#EEF3FB", "Soft"), ("#CBDAF2", "Line")]),
        ("前置条件 · 需注意", [("#9A5B0A", "Amber"), ("#FCF3E3", "Soft"), ("#F2D9AE", "Line")]),
        ("拒答 · 已取代", [("#B42318", "Red"), ("#FDEEEC", "Soft"), ("#F5C9C4", "Line")]),
    ]
    sw = "".join(f'<div class="cg"><div class="cg-h">{t}</div><div class="cg-row">'
                 + "".join(f'<div class="swc"><div class="swb" style="background:{h}"></div><b>{n}</b><span class="mono">{h}</span></div>'
                           for h, n in cs) + "</div></div>" for t, cs in groups)
    type_rows = [("Display", "30 / 38 · Semibold", "hello", "晚上好，备赛跑者"),
                 ("Title", "20 / 28 · Semibold", "t-title", "这周 HRV 为什么低"),
                 ("Body", "15 / 26 · Regular", "line", CLAIMS["clm-0024"]["paraphrase"]),
                 ("Small", "13 / 20 · Regular", "t-small", "检索了 2 次图谱 · 找到 5 条可用断言 · 9.8 秒"),
                 ("Micro", "12 / 16 · Medium", "t-micro", "证据等级 · 适用人群 · 待审核"),
                 ("Number", "Inter 15 / 22 · Semibold", "t-num", "8.5 h   −16.9%   +149%"),
                 ("Mono", "DM Mono 12 / 16", "mono", "clm-0024   metric/hrv-nightly")]
    ty = "".join(f'<div class="ty"><div class="ty-k"><b>{k}</b><span>{s}</span></div><div class="{cls}">{e(t)}</div></div>'
                 for k, s, cls, t in type_rows)
    radii = "".join(f'<div class="rd"><div class="rdb" style="border-radius:{r}px"></div><span>{r if r < 999 else "全圆"}</span><em>{u}</em></div>'
                    for r, u in ((6, "引用、徽章"), (10, "按钮、输入"), (14, "卡片"), (18, "输入框、气泡"), (999, "胶囊")))
    cites = (f'<div class="row">{pill(1)}<span class="cap">断言</span>{pill(4, "on")}<span class="cap">当前查看</span>'
             f'{pill(1, "d")}<span class="cap">指标定义</span>{data("sleep_debt")}<span class="cap">你的数据</span>'
             f'{pill("!", "x")}<span class="cap">已隐藏</span></div>')
    kinds = ('<div class="stack">'
             + line("训练人群睡眠不足时，延长夜间睡眠或安排短时午睡有助于恢复。", pill(4))
             + line("夜间 HRV 指夜间睡眠期间的心率变异性。", pill(1, "d"))
             + line("你近 7 天累计睡眠缺口 8.5 h。", data("sleep_debt"))
             + gap("从起步到可以安全做高强度间歇需要多长时间。")
             + f'<div class="callout"><div class="ch">{ic("shield", 15, AMBER, 2)}开始之前</div>'
             + line(CLAIMS["clm-0011"]["paraphrase"], pill(1)) + "</div></div>")
    checks = (f'<div class="stack">{verify(4, 4)}{verify(4, 5, hidden=1)}'
              f'<div class="hidden-row">{ic("eye-off", 15, INK3)}<div><b>已隐藏 1 句</b><span>“成人应规律地每晚睡 7 小时或以上。” '
              f'引用的 clm-0001 不在本轮检索结果中</span></div></div></div>')
    step_list = (f'<div class="stack">{steps("检索了 2 次图谱 · 找到 5 条可用断言 · 9.8 秒")}'
                 f'<div class="steps-open"><div class="so-h">{ic("check-circle", 14, BRAND, 2)}检索了 2 次图谱 · 9.8 秒{ic("chevron-down", 14, INK4)}</div>'
                 f'<div class="so-r">{ic("check", 13, BRAND, 2.2)}<span class="mono">find_factors</span><span>夜间 HRV 的影响因素</span><b>3 条断言</b></div>'
                 f'<div class="so-r">{ic("check", 13, BRAND, 2.2)}<span class="mono">find_interventions</span><span>训练恢复的做法</span><b>2 条断言</b></div>'
                 f'<div class="so-r">{ic("check", 13, INK4, 2.2)}<span class="mono">get_metric_definition</span><span>睡眠时长</span><b class="muted">1 条定义</b></div></div></div>')
    designs = "".join(badge(t, "n") for t in ("指南", "专家共识", "RCT 元分析", "随机对照试验", "观察性研究", "综述"))
    states = badge("已审核", "brand", "check") + badge("待审核", "line", "clock") + badge("已取代", "red", "archive") + badge("指标定义", "blue", "book")
    levels = level("EvidenceLevelA") + level("EvidenceLevelB") + level("EvidenceLevelC")
    metrics = f'<div class="metrics boxed">{metric_row("P1", "hrv_deviation")}{metric_row("P1", "schedule_drift")}{metric_row("P3", "load_change")}</div>'
    buttons = ('<div class="row"><span class="btn primary">再问一次</span><span class="btn">从 YAML 重建图谱</span>'
               f'<span class="btn ghost">{ic("copy", 14, INK2)}复制 ID</span><span class="btn ghost danger">{ic("archive", 14, RED)}标为已取代</span></div>')
    toast = (f'<div class="toast">{ic("check-circle", 16, "#8FD3BC", 2)}<span>clm-0001 已标为已取代，回答会随之更新</span>'
             f'<span class="tbtn">再问一次</span></div>')

    def block(title: str, sub: str, inner: str) -> str:
        return f'<div class="blk"><div class="blk-h"><b>{title}</b><span>{sub}</span></div>{inner}</div>'

    left = (block("引用标记", "句末编号和你的数据，颜色区分三种出处", cites)
            + block("回答行", "断言行 · 定义行 · 个人数据行 · 缺口行 · 前置条件", kinds)
            + block("逐行核对", "全部有依据 · 部分隐藏 · 隐藏原因", checks)
            + block("检索步骤", "默认收起，展开看每次工具调用", step_list))
    right = (block("证据卡", "收起 · 指标定义展开", claim_card(3, "clm-0023") + def_card(1, "metric/hrv-nightly"))
             + block("徽章", "研究设计 · 审核状态 · 证据等级", f'<div class="row wrap">{designs}</div><div class="row wrap">{states}</div><div class="row wrap">{levels}</div>')
             + block("指标行", "需注意 · 正常 · 数据不足", metrics)
             + block("输入框与按钮", "主按钮只用于一个动作", composer("P1") + buttons + toast))
    return f"""
<section class="frame found" id="01 基础与组件" data-name="01 基础与组件">
  <div class="fd-h"><div><div class="eyebrow">01</div><h2>基础与组件</h2></div><p>颜色只承担含义：绿色是有依据的断言，蓝色是指标定义，琥珀色是前置条件和需注意的数据，红色是拒答和已取代。其余一律用中性色。</p></div>
  <div class="fd-sec"><div class="fd-k">颜色</div><div class="cgs">{sw}</div></div>
  <div class="fd-sec two"><div><div class="fd-k">字体</div><div class="tys">{ty}</div></div><div><div class="fd-k">圆角</div><div class="rds">{radii}</div>
    <div class="fd-k sp">阴影</div><div class="shs"><div class="shb s1">卡片 · 1px 线</div><div class="shb s2">输入框 · 浮起</div><div class="shb s3">提示 · 弹出</div></div></div></div>
  <div class="fd-sec cols"><div class="colx">{left}</div><div class="colx">{right}</div></div>
</section>"""


CSS = (ROOT / "design" / "board.css").read_text()


def build() -> str:
    rows = [[cover(), foundations()], [d1(), d2(), d3()], [d4(), d5(), d6()], [m1(), m2(), m3()]]
    board = "".join(f'<div class="rowb">{"".join(r)}</div>' for r in rows)
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>证据图谱 · UI 设计 v3</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Noto+Sans+SC:wght@400;500;600;700&family=Inter:wght@400;500;600;700&family=DM+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>{CSS}</style></head>
<body><div class="board">{board}</div></body></html>"""


if __name__ == "__main__":
    OUT.write_text(build())
    print(OUT, f"{OUT.stat().st_size // 1024} KB")
