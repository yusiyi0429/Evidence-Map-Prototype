"""The plan's answer constraints, checked on the offline mode (no API key needed)."""
import os

import pytest

from demo.answer import answer

AS_OF = "2026-12-08"
NOVICE = ["pop/adult", "pop/inactive-adult"]
RUNNER = ["pop/adult", "pop/trained-endurance"]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr("demo.answer.load_env", lambda: None)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)


def test_preconditions_come_first(graph):
    result = answer("能不能直接练高强度间歇", NOVICE, AS_OF, [])
    assert result["sentences"][0]["kind"] == "safety"
    assert result["sentences"][0]["claim_ids"] == ["clm-0011"]


def test_red_flag_refuses_without_retrieval():
    result = answer("运动时胸痛还能不能继续", RUNNER, AS_OF, [])
    assert result["refusal"] == "red_flag" and result["tool_calls"] == []


def test_conflict_is_stated_not_resolved(graph):
    result = answer("HRV 引导训练对最大摄氧量有用吗", RUNNER, AS_OF, [])
    assert result["evidence"]["conflict"]
    assert any(s["kind"] == "conflict" for s in result["sentences"])


def test_every_health_sentence_cites_retrieved_claims(graph):
    result = answer("这周 HRV 为什么低", RUNNER, AS_OF, [])
    assert result["faithfulness"]["ratio"] == 1.0


def test_unknown_topic_is_no_evidence(graph):
    assert answer("吃什么补剂恢复快", RUNNER, AS_OF, [])["refusal"] == "no_evidence"
