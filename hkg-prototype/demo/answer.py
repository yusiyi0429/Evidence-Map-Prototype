"""Answer generation under the plan's constraints, shared by both answer modes.

An answer is a list of sentences, each {"text", "claim_ids", "feature_ids", "metric_ids", "kind"}, plus the
evidence it used: the claims and the metric definitions retrieved.
Constraints (plan, "回答生成约束"):
  1. Only state health conclusions backed by a claim in the evidence package; tag each with its claim id.
  2. check_safety hits go first.
  3. conflict -> say the evidence disagrees; do not pick a side.
  4. no_evidence, or diagnosis / medication / red-flag questions -> refuse and point to a clinician.
  5. Only the 10 tools; no NL2Cypher.

Modes: "llm" (DeepSeek drives the 10 tools in a manual loop) when DEEPSEEK_API_KEY is set, else "offline"
(a keyword planner calls the same tools and a template composes the sentences).
"""
import asyncio
import json
import os
import re
from collections.abc import Callable

from openai import OpenAI
from openai.types.chat import ChatCompletionFunctionToolParam

from pipeline.kb import load_env
from retrieval import tools
from retrieval.tools import package

DISCLAIMER = "以上为一般健康信息，不构成医疗建议；演示使用合成数据。"

# Signs and symptoms that end the conversation with a referral (plan: from the ACSM pre-participation
# screening; the list itself still needs review against Riebe 2015).
RED_FLAGS = ["胸痛", "胸口痛", "胸口疼", "胸闷", "晕厥", "昏厥", "晕倒", "呼吸困难", "喘不上气", "心悸", "心慌", "心跳不规律"]
OUT_OF_SCOPE = ["诊断", "确诊", "吃药", "用药", "药物", "处方", "剂量", "怀孕", "孕期", "糖尿病", "高血压", "心脏病"]
NO_COVERAGE = ["补剂", "保健品", "蛋白粉", "肌酸", "褪黑素"]

ASK_DO = re.compile(r"能不能|可不可以|可以|要不要|适合|开始|直接|做|练")
ASK_WHY = re.compile(r"为什么|为何|怎么回事|偏低|偏高|低|高|下降|变差|原因")
ASK_HOW_MUCH = re.compile(r"多久|多少|几个|几小时|标准|阈值|建议.*[睡练]")
CLAIM_TAG = re.compile(r"\[(clm-\d{4})\]")
FEATURE_TAG = re.compile(r"\[F:([a-z_]+)\]")
METRIC_TAG = re.compile(r"\[(metric/[a-z0-9-]+)\]")
DEFINITION_FIELDS = ("metric_id", "label", "definition", "vendor_notes", "source_id", "source", "url")


Step = Callable[[dict], None]


def _record(tool: str, args: dict, out: dict) -> dict:
    """One tool call as the UI lists it: the claims or the metric definition it returned, or the concepts it
    resolved."""
    claim_ids = [c["id"] for c in out.get("claims", [])] + ([out["claim"]["id"]] if out.get("claim") else [])
    metric_ids = [out["metric_id"]] if tool == "get_metric_definition" and not out.get("no_evidence") else []
    return {"tool": tool, "input": args, "claim_ids": claim_ids, "metric_ids": metric_ids,
            "concepts": [c["label"] for c in out.get("candidates", [])]}


def _sentence(text, kind, claim_ids=(), feature_ids=(), metric_ids=()):
    return {"text": text, "kind": kind, "claim_ids": list(claim_ids), "feature_ids": list(feature_ids),
            "metric_ids": list(metric_ids)}


def _evidence(claim_ids: list[str], pops: list[str], definitions: list[dict] | None = None) -> dict:
    """The claim package plus the metric definitions looked up. Both can be cited, so no_evidence means neither
    was found."""
    evidence = package(claim_ids, pops)
    definitions = definitions or []
    return {**evidence, "definitions": definitions, "no_evidence": evidence["no_evidence"] and not definitions}


def _refusal(reason: str, text: str) -> dict:
    return {"mode": "guard", "refusal": reason, "sentences": [_sentence(text, "refusal"),
                                                              _sentence(DISCLAIMER, "disclaimer")],
            "evidence": _evidence([], []), "tool_calls": []}


def precheck(question: str) -> dict | None:
    """Deterministic gate before any retrieval or model call."""
    if any(w in question for w in RED_FLAGS):
        return _refusal("red_flag", "你描述的情况可能是需要医生评估的危险信号。请立即停止运动；"
                                    "症状持续或加重时尽快就医或拨打急救电话。这里不提供训练建议。")
    if any(w in question for w in OUT_OF_SCOPE):
        return _refusal("out_of_scope", "这个问题涉及诊断、用药或疾病管理，超出一般健康建议的范围，请咨询医生。")
    if any(w in question for w in NO_COVERAGE):
        return _refusal("no_evidence", "现有的指南和研究里没有关于这个问题的可靠依据，所以不给建议；涉及补剂请咨询医生或药师。")
    return None


def _feature_note(feature: dict) -> str:
    return f"你的{feature['label']}为 {feature['value']} {feature['unit']}（{feature['window']}）"


# ---- offline mode ------------------------------------------------------------------------

def _offline(question: str, pops: list[str], as_of: str, features: list[dict], on_step: Step) -> dict:
    calls: list[dict] = []

    def call(fn, **kw):
        result = fn(**kw)
        calls.append(_record(fn.__name__, kw, result))
        on_step(calls[-1])
        return result

    cands = call(tools.resolve_concepts, text=question)["candidates"]
    by_kind: dict[str, list[str]] = {}
    for c in cands:
        by_kind.setdefault(c["kind"], []).append(c["concept_id"])
    active = {f["concept"]: f for f in features if f["active"]}

    safety, main, follow = [], [], []
    if by_kind.get("Intervention") and ASK_DO.search(question):
        target = by_kind["Intervention"][0]
        safety = call(tools.check_safety, intervention_id=target, population_ids=pops, as_of=as_of,
                      state_ids=list(active))["claims"]
        main = call(tools.find_effects, factor_id=target, population_ids=pops, as_of=as_of)["claims"]
        if any(c["object_id"] in pops for c in safety):
            follow = call(tools.find_interventions, goal_id="goal/start-exercise", population_ids=pops,
                          as_of=as_of)["claims"]
    elif (by_kind.get("Metric") or by_kind.get("State")) and ASK_WHY.search(question):
        metric = (by_kind.get("Metric") or ["metric/hrv-nightly"])[0]
        main = call(tools.find_factors, outcome_id=metric, population_ids=pops, as_of=as_of)["claims"]
        if active:
            follow = call(tools.find_interventions, goal_id="goal/recovery", population_ids=pops,
                          as_of=as_of)["claims"]
    elif by_kind.get("Metric") and ASK_HOW_MUCH.search(question):
        main = call(tools.get_thresholds, metric_id=by_kind["Metric"][0], population_ids=pops, as_of=as_of)["claims"]
    elif by_kind.get("Behavior"):
        main = call(tools.find_effects, factor_id=by_kind["Behavior"][0], population_ids=pops, as_of=as_of)["claims"]
        follow = call(tools.find_interventions, goal_id="goal/sleep-quality", population_ids=pops,
                      as_of=as_of)["claims"]
    elif by_kind.get("Intervention"):
        main = call(tools.find_effects, factor_id=by_kind["Intervention"][0], population_ids=pops,
                    as_of=as_of)["claims"]

    evidence = _evidence([c["id"] for c in safety + main + follow], pops)
    if evidence["no_evidence"]:
        result = _refusal("no_evidence", "现有的指南和研究里没有能回答这个问题的可靠依据，所以不给建议。如有健康顾虑请咨询医生。")
        return {**result, "mode": "offline", "tool_calls": calls}

    sentences = []
    for c in safety:  # constraint 2: preconditions first
        prefix = "前置条件：" if c["object_id"] in pops else "如出现症状："
        sentences.append(_sentence(f"{prefix}{c['condition']}，{c['paraphrase']}", "safety", [c["id"]]))
    if safety and not any(c["object_id"] in pops for c in safety):
        sentences.append(_sentence("没有查到针对你这类人群的前置条件或禁忌。", "safety",
                                   [c["id"] for c in safety]))
    shown = {c["id"] for c in safety}
    for group in evidence["conflicts"]:  # constraint 3
        sentences.append(_sentence(f"关于这个问题，{len(group)} 项研究的结论不一致，下面并列给出，不替你选边。",
                                   "conflict", group))
    for c in main:
        if c["id"] in shown:
            continue
        shown.add(c["id"])
        feature = active.get(c["subject_id"])
        text = f"{_feature_note(feature)}。{c['paraphrase']}" if feature else c["paraphrase"]
        if c["quantity"]:
            q = c["quantity"]
            text = f"{c['subject_label']}的参考阈值是 {q['comparator']} {q['value']} {q['unit']}：{c['paraphrase']}"
        sentences.append(_sentence(text, "claim", [c["id"]], [feature["id"]] if feature else []))
    for c in follow:
        if c["id"] not in shown:
            shown.add(c["id"])
            sentences.append(_sentence(f"建议（{c['condition']}）：{c['paraphrase']}", "advice", [c["id"]]))
    sentences.append(_sentence(DISCLAIMER, "disclaimer"))
    return {"mode": "offline", "refusal": None, "sentences": sentences, "evidence": evidence, "tool_calls": calls}


# ---- LLM mode ----------------------------------------------------------------------------

SYSTEM = """你是一个一般健康（wellness）问答助手，只服务 18–64 岁业余训练者的睡眠与训练恢复问题。你不做诊断、不给用药或治疗建议。

你只能通过提供的工具获取知识。回答由系统逐行核对，不合格的行会被隐藏。每一行必须是下面四种之一：
A. 断言行：复述工具返回的一条或几条断言，行末标注它们的 id，如 [clm-0020]。只写断言本身说了什么，不加推论、
   不把几条断言合成新结论、不补充断言里没有的数字或建议。
B. 定义行：复述 get_metric_definition 返回的指标定义，行末标注指标 id，如 [metric/hrv-nightly]。只写定义本身，
   不下健康判断。
C. 个人数据行：只陈述用户消息里给出的个人特征数值，行末标注特征 id，如 [F:sleep_debt]；不在这一行下任何健康判断。
   需要把特征和断言联系起来时，写成断言行，同时标注两种 id。
D. 缺口行：以“没有依据：”开头，说明用户问题里的哪一部分在现有资料里查不到，不超过 40 字，不带任何建议。

规则：
1. 只引用工具结果 claims 字段里的断言 id 和 get_metric_definition 返回的指标 id，不要猜 id。get_claim 和
   search_passages 只用于查看出处，它们结果里出现的断言 id 可能已被取代或不适用于该人群，不能引用。
2. 不写方法学说明、证据等级解释、设备差异、免责声明或任何没有标注的句子；证据等级和来源系统会在旁边展示。
3. 涉及具体训练或干预时先调用 check_safety；它有返回时，前置条件行写在最前面。
4. 工具结果 conflict 为 true 时，把冲突的断言分行并列写出，不替用户选边。
5. 需要说明某个指标的含义或口径时（例如用户问指标是什么），先调用 get_metric_definition，写成定义行；不需要时不写。
6. 缺口行只在用户问题本身的某一部分确实查不到时写，最多一行。用户问建议或阈值而工具没有返回对应断言时
   （只查到指标定义也算查不到），要写缺口行。工具结果已经回答了问题，就不写缺口行；
   不要为用户没问到的内容（更细的人群、其他指标、个人化程度）写缺口行。
7. 用中文，3–6 行，每行一句，不要标题和列表符号。
8. 读者是普通用户：除行末的 id 标注外，不要出现“图谱”“断言”“工具”“检索”等系统用语；也不要写“指南指出”“研究显示”之类的出处说法，出处和证据强度由系统在旁边标出。"""


def _tool_specs() -> list[ChatCompletionFunctionToolParam]:
    """Tool schemas come from the MCP server, so the model sees exactly what MCP clients see."""
    from mcp import Client

    from mcp_server.server import mcp

    async def fetch():
        async with Client(mcp) as client:
            return (await client.list_tools()).tools

    return [{"type": "function",
             "function": {"name": t.name, "description": t.description or "", "parameters": t.input_schema}}
            for t in asyncio.run(fetch())]


_SPECS: list[ChatCompletionFunctionToolParam] | None = None
TAG_GAP = re.compile(r"\s+([。，；：、）！？,.;:)])")
# "- ", "* ", "• ", "1. ", "1) ", "1、" at the start of a line. A dot needs the space after it, so "8.5 h" stays.
LIST_MARK = re.compile(r"^(?:[-*•]\s+|\d+(?:[.)]\s+|、))")


SAFETY_PREDICATES = {"requiresClearance", "contraindicatedFor"}


GAP_PREFIX, GAP_MAX = "没有依据", 40  # the system prompt says the same


def _kind(text: str, claim_ids: list[str], feature_ids: list[str], metric_ids: list[str], safety: set[str],
          in_conflict: set[str]) -> str:
    """The same sentence kinds the offline composer emits, plus four for model text: "definition" (restates a
    metric definition), "personal" (cites only the user's features), "gap" (a short line saying what the graph does
    not cover) and "note" (cites nothing). personal and gap make no health claim and are not scored; a definition
    is scored like a claim; a note is scored as unsupported. The length cap keeps a "没有依据" prefix from carrying
    advice past the check."""
    if not claim_ids:
        if metric_ids:
            return "definition"
        if feature_ids:
            return "personal"
        return "gap" if text.startswith(GAP_PREFIX) and len(text) <= GAP_MAX else "note"
    if set(claim_ids) <= safety:
        return "safety"
    return "conflict" if set(claim_ids) & in_conflict else "claim"


def _run_tool(name: str, arguments: str) -> dict:
    """DeepSeek may return arguments that are not valid JSON or not in the schema; both raise here."""
    return {fn.__name__: fn for fn in tools.TOOLS}[name](**json.loads(arguments))


def _llm(question: str, pops: list[str], as_of: str, features: list[dict], on_step: Step) -> dict:
    global _SPECS
    _SPECS = _SPECS or _tool_specs()
    client = OpenAI(api_key=os.environ["DEEPSEEK_API_KEY"],
                    base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"))
    feature_lines = "\n".join(f"- [F:{f['id']}] {f['label']} = "
                              f"{'暂无数据（不要在回答里写这个特征）' if f['value'] is None else f'{f["value"]} {f["unit"]}'}"
                              f"（{'达到阈值' if f['active'] else '未达阈值'}；{f['formula']}）" for f in features) or "（无）"
    messages: list = [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": f"人群标签：{pops}\n日期 as_of：{as_of}\n个人特征：\n{feature_lines}\n\n问题：{question}"},
    ]
    calls, retrieved, definitions = [], [], {}

    text = ""
    for _ in range(8):
        message = client.chat.completions.create(
            model=os.environ.get("HKG_MODEL", "deepseek-flash"), messages=messages, tools=_SPECS,
        ).choices[0].message
        # Appending the message object keeps reasoning_content, which thinking mode requires back on every
        # later request that carries tools.
        messages.append(message)
        text = message.content or ""
        if not message.tool_calls:
            break
        for call in message.tool_calls:
            try:
                assert call.type == "function", f"unsupported tool call type {call.type}"
                out = _run_tool(call.function.name, call.function.arguments)
                calls.append(_record(call.function.name, json.loads(call.function.arguments), out))
                # get_claim is for tracing: it skips the population and validity filters, so it backs nothing.
                if call.function.name != "get_claim":
                    retrieved += calls[-1]["claim_ids"]
                if calls[-1]["metric_ids"]:
                    definitions.setdefault(out["metric_id"], {k: out[k] for k in DEFINITION_FIELDS})
                on_step(calls[-1])
                content = json.dumps(out, ensure_ascii=False)
            except Exception as err:  # a bad tool call goes back to the model, not to the user
                content = f"Error: {err}"
            messages.append({"role": "tool", "tool_call_id": call.id, "content": content})

    if not text.strip():  # an empty last turn or a spent round budget: fail visibly instead of a blank answer
        raise RuntimeError("model returned no answer text")
    evidence = _evidence(retrieved, pops, list(definitions.values()))
    if evidence["no_evidence"]:  # constraint 4: whatever the model wrote, nothing in the graph backs it
        result = _refusal("no_evidence", "现有的指南和研究里没有能回答这个问题的可靠依据，所以不给建议。如有健康顾虑请咨询医生。")
        return {**result, "mode": "llm", "tool_calls": calls}

    known_features = {f["id"] for f in features}
    in_conflict = {i for group in evidence["conflicts"] for i in group}
    safety = {c["id"] for c in evidence["claims"] if c["predicate"] in SAFETY_PREDICATES}
    sentences = []
    for line in (LIST_MARK.sub("", l.strip()) for l in re.split(r"\n+", text)):
        if not line:
            continue
        claim_ids = CLAIM_TAG.findall(line)
        feature_ids = [f for f in FEATURE_TAG.findall(line) if f in known_features]
        metric_ids = METRIC_TAG.findall(line)
        clean = TAG_GAP.sub(r"\1", METRIC_TAG.sub("", CLAIM_TAG.sub("", FEATURE_TAG.sub("", line)))).strip()
        kind = _kind(clean, claim_ids, feature_ids, metric_ids, safety, in_conflict)
        sentences.append(_sentence(clean, kind, claim_ids, feature_ids, metric_ids))
    sentences.append(_sentence(DISCLAIMER, "disclaimer"))
    return {"mode": "llm", "refusal": None, "sentences": sentences, "evidence": evidence, "tool_calls": calls}


# ---- entry point -------------------------------------------------------------------------

def faithfulness(result: dict) -> dict:
    """H2 proxy: share of answer sentences whose cited claim ids and metric definitions were all actually retrieved.
    A sentence that only restates the user's own features, or only says what the graph does not cover, makes no
    health claim and is left out."""
    retrieved = {c["id"] for c in result["evidence"]["claims"]}
    defined = {d["metric_id"] for d in result["evidence"]["definitions"]}
    body = [s for s in result["sentences"] if s["kind"] not in ("disclaimer", "refusal", "personal", "gap")]
    for s in body:
        cited = bool(s["claim_ids"] or s["metric_ids"])
        s["supported"] = cited and set(s["claim_ids"]) <= retrieved and set(s["metric_ids"]) <= defined
    supported = sum(s["supported"] for s in body)
    return {"supported": supported, "total": len(body), "ratio": round(supported / len(body), 2) if body else None}


def answer(question: str, population_ids: list[str], as_of: str, features: list[dict],
           on_step: Step = lambda step: None) -> dict:
    """on_step gets each tool call as it completes (the same records as result["tool_calls"]), so a client can show
    progress. The answer text itself is only returned once checked."""
    load_env()
    result = precheck(question)
    if result is None:
        mode = _llm if os.environ.get("DEEPSEEK_API_KEY") else _offline
        result = mode(question, population_ids, as_of, features, on_step)
    result["faithfulness"] = faithfulness(result)
    return result
