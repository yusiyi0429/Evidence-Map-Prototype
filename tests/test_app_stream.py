"""The streaming answer endpoint: tool steps arrive before the result and match it."""
import asyncio
import json

import pytest

from demo import app as app_mod


def read(response) -> list[dict]:
    async def collect():
        return [chunk async for chunk in response.body_iterator]
    text = "".join(c if isinstance(c, str) else c.decode() for c in asyncio.run(collect()))
    return [json.loads(line) for line in text.splitlines()]


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setattr("demo.answer.load_env", lambda: None)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr(app_mod.synth_data, "RUNTIME", tmp_path)  # keep test answers out of the real logs


def test_a_refused_question_streams_only_the_result():
    events = read(app_mod.ask_stream(app_mod.Ask(persona="P1", question="运动时胸痛还能不能继续")))
    assert [e["type"] for e in events] == ["result"]
    assert events[0]["refusal"] == "red_flag"


def test_steps_stream_before_the_result_and_match_its_tool_calls(graph):
    events = read(app_mod.ask_stream(app_mod.Ask(persona="P1", question="这周 HRV 为什么低")))
    steps, result = events[:-1], events[-1]
    assert result["type"] == "result" and steps
    assert all(e["type"] == "step" for e in steps)
    assert [{k: v for k, v in e.items() if k != "type"} for e in steps] == result["tool_calls"]
    assert steps[0]["tool"] == "resolve_concepts" and "夜间 HRV" in steps[0]["concepts"]


def test_labels_name_concepts_and_populations():
    labels = app_mod.labels()
    assert labels["metric/hrv-nightly"] == "夜间 HRV" and "pop/trained-endurance" in labels
