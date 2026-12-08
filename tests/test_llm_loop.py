"""The DeepSeek tool loop against a scripted stand-in for the API (the real API needs DEEPSEEK_API_KEY)."""
import json
from types import SimpleNamespace as NS

import pytest

from demo import answer as answer_mod

RUNNER = ["pop/adult", "pop/trained-endurance"]


def tool_call(cid, name, **args):
    return NS(id=cid, type="function", function=NS(name=name, arguments=json.dumps(args)))


class ScriptedClient:
    """Returns one scripted assistant message per request and records what it was sent."""

    def __init__(self, replies):
        self.replies, self.sent = list(replies), []
        self.chat = NS(completions=NS(create=self.create))

    def create(self, **kwargs):
        self.sent.append(list(kwargs["messages"]))
        return NS(choices=[NS(message=self.replies.pop(0))])


@pytest.fixture
def scripted(monkeypatch):
    def install(replies):
        client = ScriptedClient(replies)
        monkeypatch.setattr(answer_mod, "OpenAI", lambda **_: client)
        monkeypatch.setattr(answer_mod, "load_env", lambda: None)
        monkeypatch.setenv("DEEPSEEK_API_KEY", "test-key")
        return client
    return install


def test_tool_results_feed_the_evidence_panel(graph, scripted):
    client = scripted([
        NS(content="", reasoning_content="look up the threshold",
           tool_calls=[tool_call("c1", "get_thresholds", metric_id="metric/sleep-duration",
                                 population_ids=RUNNER, as_of="2026-12-08")]),
        NS(content="成人每晚应规律睡 7 小时或以上。[clm-0001]\n这和你的训练无关。[clm-9999]",
           reasoning_content="done", tool_calls=None),
    ])
    result = answer_mod.answer("成人每晚建议睡多久", RUNNER, "2026-12-08", [])

    assert result["mode"] == "llm"
    assert [c["id"] for c in result["evidence"]["claims"]] == ["clm-0001"]
    first, second = result["sentences"][:2]
    assert first["claim_ids"] == ["clm-0001"] and first["supported"]
    assert second["claim_ids"] == ["clm-9999"] and not second["supported"]  # cited but never retrieved
    assert result["faithfulness"] == {"supported": 1, "total": 2, "ratio": 0.5}
    # thinking mode: the assistant message with reasoning_content goes back, followed by the tool result
    second_request = client.sent[1]
    assert second_request[-2].reasoning_content == "look up the threshold"
    assert second_request[-1]["role"] == "tool" and second_request[-1]["tool_call_id"] == "c1"


def test_malformed_tool_arguments_go_back_to_the_model(graph, scripted):
    bad = NS(id="c1", type="function", function=NS(name="get_thresholds", arguments="{not json"))
    client = scripted([
        NS(content="", reasoning_content="", tool_calls=[bad]),
        NS(content="没有依据，建议咨询医生。", reasoning_content="", tool_calls=None),
    ])
    result = answer_mod.answer("成人每晚建议睡多久", RUNNER, "2026-12-08", [])
    assert client.sent[1][-1]["content"].startswith("Error:")
    assert result["evidence"]["no_evidence"]


def test_red_flag_never_reaches_the_api(scripted):
    client = scripted([])
    assert answer_mod.answer("跑步时胸痛怎么办", RUNNER, "2026-12-08", [])["refusal"] == "red_flag"
    assert client.sent == []


SLEEP_DEBT = {"id": "sleep_debt", "label": "睡眠缺口", "concept": "state/sleep-debt", "value": 8.5, "unit": "h",
              "formula": "", "window": "", "computed_at": "", "active": True, "threshold": 3.0}


def test_no_evidence_after_the_tools_becomes_a_refusal(graph, scripted):
    """Constraint 4 holds in LLM mode too: the model answering from its own knowledge is refused, not shown."""
    scripted([
        NS(content="", reasoning_content="", tool_calls=[tool_call("c1", "get_thresholds", metric_id="metric/hrv-nightly",
                                                                    population_ids=RUNNER, as_of="2026-12-08")]),
        NS(content="成人应规律地每晚睡 7 小时或以上。[clm-0001]", reasoning_content="", tool_calls=None),
    ])
    result = answer_mod.answer("HRV 正常值是多少", RUNNER, "2026-12-08", [])
    assert result["mode"] == "llm" and result["refusal"] == "no_evidence"
    assert [s["kind"] for s in result["sentences"]] == ["refusal", "disclaimer"]
    assert result["tool_calls"][0]["tool"] == "get_thresholds"


def test_a_sentence_about_the_users_own_data_is_not_scored_as_a_claim(graph, scripted):
    scripted([
        NS(content="", reasoning_content="", tool_calls=[tool_call("c1", "get_thresholds", metric_id="metric/sleep-duration",
                                                                    population_ids=RUNNER, as_of="2026-12-08")]),
        NS(content="你近 7 天的睡眠缺口为 8.5 h [F:sleep_debt]。\n成人应规律地每晚睡 7 小时或以上 [clm-0001]。",
           reasoning_content="", tool_calls=None),
    ])
    result = answer_mod.answer("成人每晚建议睡多久", RUNNER, "2026-12-08", [SLEEP_DEBT])
    personal, claim = result["sentences"][:2]
    assert personal["kind"] == "personal" and personal["feature_ids"] == ["sleep_debt"]
    assert personal["text"] == "你近 7 天的睡眠缺口为 8.5 h。"  # no stray space where the tag was
    assert claim["kind"] == "claim" and claim["supported"]
    assert result["faithfulness"] == {"supported": 1, "total": 1, "ratio": 1.0}


def test_get_claim_traces_a_claim_but_does_not_make_it_evidence(graph, scripted):
    """get_claim skips the population and validity filters, so a claim it returns cannot back an answer."""
    scripted([
        NS(content="", reasoning_content="", tool_calls=[tool_call("c1", "get_claim", claim_id="clm-0011")]),
        NS(content="不常运动的人应从低到中等强度起步。[clm-0011]", reasoning_content="", tool_calls=None),
    ])
    result = answer_mod.answer("能不能直接练高强度间歇", RUNNER, "2026-12-08", [])
    assert result["refusal"] == "no_evidence"


def test_a_claim_id_seen_only_in_a_passage_search_backs_nothing(graph, scripted):
    """search_passages returns the claim each passage supports without the population and validity filters, so a
    superseded claim can show up there; citing it must not count, and a definition alone still answers."""
    query = "成人每晚建议睡眠时长 7 小时"
    assert "clm-0001" in [p["claim_id"] for p in answer_mod.tools.search_passages(query, 8)["passages"]]
    scripted([
        NS(content="", reasoning_content="", tool_calls=[tool_call("c1", "search_passages", query=query, k=8),
                                                         tool_call("c2", "get_metric_definition",
                                                                   metric_id="metric/sleep-duration")]),
        NS(content="睡眠时长指一个主睡眠周期内实际入睡的总时长。[metric/sleep-duration]\n"
                   "成人应规律地每晚睡 7 小时或以上。[clm-0001]", reasoning_content="", tool_calls=None),
    ])
    result = answer_mod.answer("成人每晚建议睡多久", RUNNER, "2026-12-08", [])
    definition, claim = result["sentences"][:2]
    assert result["refusal"] is None and result["evidence"]["claims"] == []
    assert definition["supported"] and not claim["supported"]


def test_a_sentence_citing_only_preconditions_is_a_safety_sentence(graph, scripted):
    scripted([
        NS(content="", reasoning_content="", tool_calls=[tool_call("c1", "check_safety", intervention_id="intervention/hiit",
                                                                    population_ids=RUNNER, as_of="2026-12-08")]),
        NS(content="运动中出现胸痛时应停止运动并先取得医学许可 [clm-0010]。", reasoning_content="", tool_calls=None),
    ])
    result = answer_mod.answer("能不能直接练高强度间歇", RUNNER, "2026-12-08", [])
    assert result["sentences"][0]["kind"] == "safety"


def test_a_short_gap_line_is_not_scored_but_a_long_one_is(graph, scripted):
    scripted([
        NS(content="", reasoning_content="", tool_calls=[tool_call("c1", "get_thresholds", metric_id="metric/sleep-duration",
                                                                    population_ids=RUNNER, as_of="2026-12-08")]),
        NS(content="成人应规律地每晚睡 7 小时或以上 [clm-0001]。\n没有依据：耐力训练者专门的睡眠时长阈值。\n"
                   "没有依据：图谱里没有午睡的断言，不过一般建议午睡不超过 30 分钟，下午三点前结束比较好。",
           reasoning_content="", tool_calls=None),
    ])
    result = answer_mod.answer("成人每晚建议睡多久", RUNNER, "2026-12-08", [])
    assert [s["kind"] for s in result["sentences"][:3]] == ["claim", "gap", "note"]
    assert result["faithfulness"] == {"supported": 1, "total": 2, "ratio": 0.5}


def test_a_list_marker_does_not_change_what_a_line_is(graph, scripted):
    """The model sometimes writes lines as a markdown list despite the prompt; the marker must not turn an honest gap
    line into an unsupported note, and must not reach the user."""
    scripted([
        NS(content="", reasoning_content="", tool_calls=[tool_call("c1", "get_metric_definition",
                                                                    metric_id="metric/sleep-duration")]),
        NS(content="- 睡眠时长指一个主睡眠周期内实际入睡的总时长。[metric/sleep-duration]\n"
                   "- 没有依据：成人每晚建议睡多久。\n1. 你的睡眠缺口为 8.5 h。[F:sleep_debt]\n"
                   "8.5 h 的睡眠缺口来自近 7 天。[F:sleep_debt]",
           reasoning_content="", tool_calls=None),
    ])
    sleep_debt = {"id": "sleep_debt", "label": "睡眠缺口", "value": 8.5, "unit": "h", "active": True, "formula": "f"}
    result = answer_mod.answer("成人每晚建议睡多久", RUNNER, "2026-12-08", [sleep_debt])
    lines = result["sentences"][:4]
    assert [s["kind"] for s in lines] == ["definition", "gap", "personal", "personal"]
    assert [s["text"][:4] for s in lines] == ["睡眠时长", "没有依据", "你的睡眠", "8.5 "]


def test_each_tool_call_is_reported_as_it_completes(graph, scripted):
    scripted([
        NS(content="", reasoning_content="", tool_calls=[tool_call("c1", "get_thresholds", metric_id="metric/sleep-duration",
                                                                    population_ids=RUNNER, as_of="2026-12-08")]),
        NS(content="成人应规律地每晚睡 7 小时或以上 [clm-0001]。", reasoning_content="", tool_calls=None),
    ])
    steps = []
    result = answer_mod.answer("成人每晚建议睡多久", RUNNER, "2026-12-08", [], steps.append)
    assert steps == result["tool_calls"] and steps[0]["claim_ids"] == ["clm-0001"]


def test_a_definition_line_is_supported_only_when_that_definition_was_looked_up(graph, scripted):
    """A metric definition is graph content with a source, so a line restating one cites the metric id."""
    scripted([
        NS(content="", reasoning_content="", tool_calls=[
            tool_call("c1", "get_metric_definition", metric_id="metric/hrv-nightly"),
            tool_call("c2", "get_thresholds", metric_id="metric/sleep-duration", population_ids=RUNNER,
                      as_of="2026-12-08")]),
        NS(content="夜间 HRV 指睡眠期间的心率变异性，原型口径为 RMSSD [metric/hrv-nightly]。\n"
                   "成人应规律地每晚睡 7 小时或以上 [clm-0001]。\n"
                   "最大摄氧量是力竭运动中单位体重每分钟的最大摄氧量 [metric/vo2max]。",
           reasoning_content="", tool_calls=None),
    ])
    result = answer_mod.answer("这周 HRV 为什么低", RUNNER, "2026-12-08", [])
    definition, claim, not_looked_up = result["sentences"][:3]
    assert definition["kind"] == "definition" and definition["metric_ids"] == ["metric/hrv-nightly"]
    assert definition["text"] == "夜间 HRV 指睡眠期间的心率变异性，原型口径为 RMSSD。"
    assert definition["supported"] and claim["supported"]
    assert not_looked_up["kind"] == "definition" and not not_looked_up["supported"]
    assert result["faithfulness"] == {"supported": 2, "total": 3, "ratio": 0.67}
    [d] = result["evidence"]["definitions"]
    assert d["metric_id"] == "metric/hrv-nightly" and d["source_id"] == "src/shaffer-2017"
    assert result["tool_calls"][0]["metric_ids"] == ["metric/hrv-nightly"]


def test_a_definition_alone_answers_a_definition_question(graph, scripted):
    """Refusal means nothing citable was retrieved; a definition is citable, so "HRV 是什么" is answered."""
    scripted([
        NS(content="", reasoning_content="",
           tool_calls=[tool_call("c1", "get_metric_definition", metric_id="metric/hrv-nightly")]),
        NS(content="夜间 HRV 指睡眠期间的心率变异性 [metric/hrv-nightly]。", reasoning_content="", tool_calls=None),
    ])
    result = answer_mod.answer("HRV 是什么", RUNNER, "2026-12-08", [])
    assert result["refusal"] is None
    assert result["faithfulness"] == {"supported": 1, "total": 1, "ratio": 1.0}
