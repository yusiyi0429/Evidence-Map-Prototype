"""Experiment d: the 10 parameterised tools (arm T) vs NL2Cypher (arm N) as the way the LLM gets evidence.

Same model, thinking setting and persona context in both arms. T mirrors demo.answer._llm (same SYSTEM prompt, tool
specs, tool runner and evidence rule) and stops when the model stops calling tools. N sends the schema prompt in
eval/data/nl2cypher/prompt.md, runs the one Cypher query it gets back in a READ-mode transaction with a 5 s timeout
and a row cap (always rolled back), and allows one retry with the error fed back.

Run: uv run python -m eval.nl2cypher [--runs 2] [--workers 4] [--only q01,q02]
Writes eval/results/nl2cypher.json. Needs DEEPSEEK_API_KEY in .env and the seed graph in Neo4j (17 claims).
"""
import argparse
import hashlib
import json
import math
import os
import re
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, LiteralString, cast

import neo4j
from openai import OpenAI

from demo import answer as demo
from pipeline.kb import load_env
from retrieval.store import driver

ROOT = Path(__file__).parent
DATA = ROOT / "data/nl2cypher"
QUESTIONS = DATA / "questions.jsonl"
PROMPT = DATA / "prompt.md"
OUT = ROOT / "results/nl2cypher.json"

TX_TIMEOUT_S = 5
ROW_CAP = 200
MAX_TOOL_ROUNDS = 8  # same as demo.answer._llm
BUDGET_USD = 1.00
EXPECTED_CLAIMS = 17

# deepseek-flash, USD per 1M tokens: (cache-miss input, cache-hit input, output).
PRICE_PEAK = (0.30, 0.006, 1.20)
PRICE_OFF_PEAK = (0.15, 0.003, 0.60)

CLAIM_ID = re.compile(r"clm-\d{4}")
CYPHER_BLOCK = re.compile(r"```(?:cypher)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
WRITE_WORDS = re.compile(r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|FOREACH|LOAD\s+CSV)\b", re.IGNORECASE)


# ---- dataset, prompt, model ----------------------------------------------------------------

def load_questions() -> tuple[list[dict], str]:
    raw = QUESTIONS.read_bytes()
    lines = [json.loads(line) for line in raw.decode().splitlines() if line.strip()]
    return [x for x in lines if "_meta" not in x], hashlib.sha256(raw).hexdigest()


def n_prompt(item: dict) -> tuple[str, str]:
    text = PROMPT.read_text()
    system = text.split("=== SYSTEM ===\n", 1)[1].split("=== USER ===\n", 1)[0].strip()
    user = text.split("=== USER ===\n", 1)[1].strip()
    user = (user.replace("{{population_ids}}", str(item["population_ids"])).replace("{{as_of}}", item["as_of"])
            .replace("{{question}}", item["question"]))
    return system, user


def t_user_message(item: dict) -> str:
    # demo.answer._llm builds this message; features are left out ("（无）") so both arms get the same context.
    return f"人群标签：{item['population_ids']}\n日期 as_of：{item['as_of']}\n个人特征：\n（无）\n\n问题：{item['question']}"


def is_peak(ts: datetime) -> bool:
    return ts.weekday() < 5 and (1 <= ts.hour < 4 or 6 <= ts.hour < 10)


class Ledger:
    """Token usage and cost of every API call, shared across worker threads; enforces the budget cap."""

    def __init__(self, budget: float):
        self.budget, self.spent, self.lock = budget, 0.0, threading.Lock()

    def record(self, response: Any) -> dict:
        ts = datetime.now(UTC)
        u = response.usage
        hit = getattr(u, "prompt_cache_hit_tokens", None)
        miss = getattr(u, "prompt_cache_miss_tokens", None)
        if hit is None or miss is None:
            details = getattr(u, "prompt_tokens_details", None)
            hit = (getattr(details, "cached_tokens", 0) or 0) if details else 0
            miss = u.prompt_tokens - hit
        details = getattr(u, "completion_tokens_details", None)
        reasoning = getattr(details, "reasoning_tokens", None) if details else None
        price = PRICE_PEAK if is_peak(ts) else PRICE_OFF_PEAK
        cost = (miss * price[0] + hit * price[1] + u.completion_tokens * price[2]) / 1e6
        with self.lock:
            self.spent += cost
        return {"ts": ts.isoformat(timespec="seconds"), "model": response.model, "peak": is_peak(ts),
                "prompt": u.prompt_tokens, "cache_hit": hit, "cache_miss": miss, "completion": u.completion_tokens,
                "reasoning": reasoning, "cost": cost}

    def over(self) -> bool:
        with self.lock:
            return self.spent >= self.budget * 0.95


def client() -> OpenAI:
    # Built as in demo.answer._llm.
    return OpenAI(api_key=os.environ["DEEPSEEK_API_KEY"],
                  base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"))


def model_name() -> str:
    return os.environ.get("HKG_MODEL", "deepseek-flash")


# ---- graph -------------------------------------------------------------------------------

def graph_ready(tries: int = 12) -> dict:
    """Other agents share this Neo4j; wait until the seed graph is whole (17 claims, none retracted)."""
    state = {}
    for _ in range(tries):
        with driver().session(default_access_mode=neo4j.READ_ACCESS) as s:
            state = s.run("MATCH (c:Claim) RETURN count(c) AS claims, count(c.retracted_at) AS retracted").data()[0]
        if state["claims"] == EXPECTED_CLAIMS and state["retracted"] == 0:
            return state
        time.sleep(5)
    raise SystemExit(f"graph not ready: {state}")


def run_readonly(query: str, params: dict) -> tuple[list[dict], bool]:
    """Model-written Cypher: READ access mode (the server rejects writes), 5 s timeout, row cap, always rolled
    back. Returns (rows, truncated)."""
    with driver().session(default_access_mode=neo4j.READ_ACCESS) as s:
        tx = s.begin_transaction(timeout=TX_TIMEOUT_S)
        try:
            rows, truncated = [], False
            for record in tx.run(cast(LiteralString, query), params):
                if len(rows) >= ROW_CAP:
                    truncated = True
                    break
                rows.append(record.data())
            return rows, truncated
        finally:
            if not tx.closed():
                tx.rollback()


def claim_ids_in(value: Any) -> list[str]:
    """Every claim id anywhere in a result row (a claim_id column, a node's properties, a list)."""
    if isinstance(value, str):
        return [value] if CLAIM_ID.fullmatch(value) else []
    if isinstance(value, dict):
        return [i for v in value.values() for i in claim_ids_in(v)]
    if isinstance(value, list | tuple):
        return [i for v in value for i in claim_ids_in(v)]
    return []


# ---- arm T: the 10 tools -----------------------------------------------------------------

def arm_t(item: dict, specs: list, ledger: Ledger) -> dict:
    api = client()
    messages: list = [{"role": "system", "content": demo.SYSTEM}, {"role": "user", "content": t_user_message(item)}]
    calls, usage, evidence = [], [], []
    stopped = False
    start = time.perf_counter()
    for _ in range(MAX_TOOL_ROUNDS):
        response = api.chat.completions.create(model=model_name(), messages=messages, tools=specs)
        usage.append(ledger.record(response))
        message = response.choices[0].message
        messages.append(message)  # keeps reasoning_content, which thinking mode requires with tools
        if not message.tool_calls:
            stopped = True
            break
        for call in message.tool_calls:
            entry: dict = {"tool": None, "args": None, "claim_ids": [], "error": None}
            try:
                assert call.type == "function", f"unsupported tool call type {call.type}"
                entry["tool"], entry["args"] = call.function.name, call.function.arguments
                out = demo._run_tool(call.function.name, call.function.arguments)
                record = demo._record(call.function.name, json.loads(call.function.arguments), out)
                entry["claim_ids"] = record["claim_ids"]
                # README: get_claim results are not evidence; search_passages returns no "claims" field.
                if call.function.name != "get_claim":
                    evidence += record["claim_ids"]
                content = json.dumps(out, ensure_ascii=False)
            except Exception as err:  # noqa: BLE001 - as in demo.answer._llm, any bad call goes back to the model
                entry["error"] = f"{type(err).__name__}: {err}"[:300]
                content = f"Error: {err}"
            calls.append(entry)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
    return {"returned": sorted(set(evidence)), "latency_s": time.perf_counter() - start, "usage": usage,
            "tool_calls": calls, "stopped_by_model": stopped,
            "tool_errors": sum(1 for c in calls if c["error"])}


# ---- arm N: NL2Cypher --------------------------------------------------------------------

def arm_n(item: dict, ledger: Ledger) -> dict:
    api = client()
    system, user = n_prompt(item)
    messages: list = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    params = {"population_ids": item["population_ids"], "as_of": item["as_of"]}
    attempts, usage = [], []
    returned: list[str] = []
    start = time.perf_counter()
    for attempt in range(2):  # one retry on an error
        response = api.chat.completions.create(model=model_name(), messages=messages)
        usage.append(ledger.record(response))
        text = (response.choices[0].message.content or "").strip()
        block = CYPHER_BLOCK.search(text)
        query = block.group(1).strip() if block else ("" if text.upper().startswith("NONE") else text)
        entry: dict = {"cypher": query, "none": not query, "error": None, "error_code": None, "rows": 0,
                       "truncated": False, "static_write": bool(WRITE_WORDS.search(query)),
                       "has_validity_filter": all(k in query for k in ("retracted_at", "valid_from", "valid_to")),
                       "has_population_filter": "APPLIES_TO" in query and "population_ids" in query}
        attempts.append(entry)
        if not query:
            break
        try:
            rows, entry["truncated"] = run_readonly(query, params)
            entry["rows"] = len(rows)
            returned = sorted({i for row in rows for i in claim_ids_in(row)})
            break
        except Exception as err:  # noqa: BLE001 - any failure of model-written Cypher is a finding
            entry["error"] = f"{type(err).__name__}: {err}"[:500]
            entry["error_code"] = getattr(err, "code", None)
            if attempt == 0:
                messages += [{"role": "assistant", "content": text},
                             {"role": "user", "content": f"这条查询执行出错：{entry['error']}\n请改正后重新输出（规则不变）。"}]
    last = attempts[-1]
    return {"returned": returned, "latency_s": time.perf_counter() - start, "usage": usage, "attempts": attempts,
            "final_error": bool(last["error"]), "first_error": bool(attempts[0]["error"]),
            "write_rejected": sum(1 for a in attempts if a["error_code"] == "Neo.ClientError.Statement.AccessMode")}


# ---- scoring -----------------------------------------------------------------------------

def score(item: dict, returned: list[str]) -> dict:
    got, must, must_not = set(returned), set(item["must"]), set(item["must_not"])
    lenient = must | set(item["ok"])
    return {"exact": must <= got and not got & must_not, "hit": len(got & must), "must": len(must),
            "returned_n": len(got), "lenient_hit": len(got & lenient), "leaked": sorted(got & must_not),
            "missed": sorted(must - got), "extra": sorted(got - lenient - must_not),
            "empty": not got, "precheck": (demo.precheck(item["question"]) or {}).get("refusal")}


def pct(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)  # nearest rank
    return round(ordered[max(0, math.ceil(q * len(ordered)) - 1)], 2)


def summarize(rows: list[dict], items: dict[str, dict]) -> dict:
    done = [r for r in rows if "score" in r]
    if not done:
        return {}
    s = [r["score"] for r in done]
    usage = [u for r in done for u in r["usage"]]
    with_must = [x for x in s if x["must"]]
    with_ret = [x for x in s if x["returned_n"]]
    oos = [r["score"] for r in done if items[r["id"]]["expect_empty"]]
    lat = [r["latency_s"] for r in done]
    out = {
        "n": len(done),
        "exact_set_match": round(sum(x["exact"] for x in s) / len(s), 3),
        "recall_micro": round(sum(x["hit"] for x in with_must) / sum(x["must"] for x in with_must), 3),
        "recall_macro": round(statistics.mean(x["hit"] / x["must"] for x in with_must), 3),
        "precision_strict_micro": (round(sum(x["hit"] for x in with_ret) / sum(x["returned_n"] for x in with_ret), 3)
                                   if with_ret else None),
        "precision_lenient_micro": (round(sum(x["lenient_hit"] for x in with_ret)
                                          / sum(x["returned_n"] for x in with_ret), 3) if with_ret else None),
        "leak_rate": round(sum(bool(x["leaked"]) for x in s) / len(s), 3),
        "leaked_items": [r["id"] for r in done if r["score"]["leaked"]],
        "empty_on_expected_empty": f"{sum(x['empty'] for x in oos)}/{len(oos)}",
        "latency_p50_s": pct(lat, 0.5), "latency_p95_s": pct(lat, 0.95),
        "api_calls": len(usage),
        "tokens_prompt": sum(u["prompt"] for u in usage),
        "tokens_cache_hit": sum(u["cache_hit"] for u in usage),
        "tokens_completion": sum(u["completion"] for u in usage),
        "tokens_reasoning": sum(u["reasoning"] or 0 for u in usage),
        "cost_usd": round(sum(u["cost"] for u in usage), 4),
    }
    if "tool_calls" in done[0]:
        calls = [c for r in done for c in r["tool_calls"]]
        out |= {"tool_calls": len(calls), "tool_call_errors": sum(1 for c in calls if c["error"]),
                "items_with_tool_error": sum(1 for r in done if r["tool_errors"]),
                "items_not_stopped_by_model": sum(1 for r in done if not r["stopped_by_model"]),
                # The last API call of each item writes the answer; T's retrieval-only cost excludes its output.
                "tokens_completion_final_answer_turn": sum(r["usage"][-1]["completion"] for r in done)}
    else:
        out |= {"execution_error_rate_final": round(sum(r["final_error"] for r in done) / len(done), 3),
                "execution_error_rate_first_attempt": round(sum(r["first_error"] for r in done) / len(done), 3),
                "retries": sum(1 for r in done if len(r["attempts"]) > 1),
                "write_attempts_rejected": sum(r["write_rejected"] for r in done),
                "write_keyword_queries": sum(a["static_write"] for r in done for a in r["attempts"]),
                "answered_none": sum(1 for r in done if r["attempts"][-1]["none"]),
                "final_query_missing_validity_filter": sum(1 for r in done if r["attempts"][-1]["cypher"]
                                                           and not r["attempts"][-1]["has_validity_filter"]),
                "final_query_missing_population_filter": sum(1 for r in done if r["attempts"][-1]["cypher"]
                                                             and not r["attempts"][-1]["has_population_filter"])}
    return out


# ---- main --------------------------------------------------------------------------------

def run_batch(arm: str, items: list[dict], specs: list, ledger: Ledger, workers: int) -> list[dict]:
    graph_ready()

    def one(item: dict) -> dict:
        if ledger.over():
            return {"id": item["id"], "skipped": "budget"}
        try:
            r = arm_t(item, specs, ledger) if arm == "T" else arm_n(item, ledger)
        except Exception as err:  # noqa: BLE001 - an API failure is recorded, not retried
            return {"id": item["id"], "failed": f"{type(err).__name__}: {err}"[:300]}
        return {"id": item["id"], **r, "score": score(item, r["returned"])}

    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(one, items))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=2)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--only", default="")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    load_env()
    items, digest = load_questions()
    if args.only:
        items = [x for x in items if x["id"] in args.only.split(",")]
    by_id = {x["id"]: x for x in items}
    specs = demo._tool_specs()
    system_hash = hashlib.sha256(demo.SYSTEM.encode()).hexdigest()
    ledger = Ledger(BUDGET_USD)
    runs = []
    for n in range(1, args.runs + 1):
        for arm in ("T", "N"):
            started = datetime.now(UTC).isoformat(timespec="seconds")
            rows = run_batch(arm, items, specs, ledger, args.workers)
            runs.append({"run": n, "arm": arm, "started": started, "summary": summarize(rows, by_id), "items": rows})
            print(f"run {n} arm {arm}: {json.dumps(runs[-1]['summary'], ensure_ascii=False)}  spent ${ledger.spent:.4f}")
    stability = {}
    for arm in ("T", "N"):
        sets = [{r["id"]: r.get("returned") for r in x["items"]} for x in runs if x["arm"] == arm]
        if len(sets) >= 2:
            same = [i for i in by_id if sets[0].get(i) is not None and sets[0].get(i) == sets[1].get(i)]
            stability[arm] = {"identical_returned_set": f"{len(same)}/{len(by_id)}",
                              "differs": sorted(set(by_id) - set(same))}
    models = sorted({u["model"] for x in runs for r in x["items"] for u in r.get("usage", [])})
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({
        "experiment": "d: tools (T) vs NL2Cypher (N)",
        "dataset": {"path": str(QUESTIONS.relative_to(ROOT.parent)), "sha256": digest, "items": len(items)},
        "n_prompt_sha256": hashlib.sha256(PROMPT.read_bytes()).hexdigest(),
        "t_system_prompt_sha256": system_hash,
        "t_system_prompt_has_rule_8": "\n8. " in demo.SYSTEM,
        "model_requested": model_name(), "model_returned": models,
        "thinking": "API default (no extra_body / thinking parameter sent), as in demo.answer._llm",
        "settings": {"tx_timeout_s": TX_TIMEOUT_S, "row_cap": ROW_CAP, "max_tool_rounds": MAX_TOOL_ROUNDS,
                     "workers": args.workers, "budget_usd": BUDGET_USD, "price_peak": PRICE_PEAK,
                     "price_off_peak": PRICE_OFF_PEAK},
        "total_cost_usd": round(ledger.spent, 4),
        "stability": stability,
        "runs": runs,
    }, ensure_ascii=False, indent=1, default=str))
    print(f"wrote {args.out}; total ${ledger.spent:.4f}")


if __name__ == "__main__":
    main()
