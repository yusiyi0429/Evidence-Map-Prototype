"""Experiment a: LLM extraction of entities and relations against a small gold set, plus concept alignment.

Inputs (eval/data/extraction/): sentences.jsonl, gold.jsonl (frozen before the model ran), prompt.md, guidelines.md.
Model outputs are cached in eval/.cache/extraction_raw.json, so a rerun only rescores; pass --call to call the API
again (it refuses to overwrite a cache unless --force). Concept linking with resolve_concepts reads the local Neo4j
and never writes to it.

Run: uv run python -m eval.extraction [--call [--force]]
Writes eval/results/extraction.json.
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path

from openai import OpenAI

from pipeline.kb import ROOT, load_env

DATA = ROOT / "eval/data/extraction"
CACHE = ROOT / "eval/.cache/extraction_raw.json"
OUT = ROOT / "eval/results/extraction.json"

MODEL = "deepseek-flash"
BUDGET_USD = 0.30
MAX_TOKENS = 2000
# USD per 1M tokens for deepseek-flash: (cache-miss input, cache-hit input, output), as given for this experiment.
PRICES = {"peak": (0.30, 0.006, 1.20), "off_peak": (0.15, 0.003, 0.60)}

PREDICATES = {"increases", "decreases", "noClearEffect", "associatedWith", "hasThreshold", "recommendedFor",
              "requiresClearance", "contraindicatedFor"}
CAUSAL = {"increases", "decreases", "noClearEffect"}
TYPES = ["Metric", "Intervention", "Behavior", "State", "Population", "Goal"]

# Study design of each source as stated in the article; the gate mirrors CausalClaimShape in schema/shapes.ttl.
SOURCES = {
    "src/granero-2020": {
        "design": "systematic review with meta-analysis; the article states that every included study was a "
                  "randomized controlled trial.",
        "causal_allowed": True},
    "src/manresa-2021": {
        "design": "systematic review with meta-analysis of 8 controlled trials: 7 randomized and 1 non-randomized "
                  "(Section 3.2).",
        "causal_allowed": False},
    "src/shaffer-2017": {
        "design": "narrative review (not a meta-analysis, not a trial).",
        "causal_allowed": False},
}


# ---- inputs ---------------------------------------------------------------------------------

def read_jsonl(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return [r for r in rows if "_meta" not in r]


def prompts() -> dict[str, str]:
    """The fenced text block under each '## <name>' heading of prompt.md."""
    text = (DATA / "prompt.md").read_text()
    return {m.group(1): m.group(2) for m in re.finditer(r"^## (.+?)\n+```text\n(.*?)\n```", text, re.DOTALL | re.MULTILINE)}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ---- API calls and cost ---------------------------------------------------------------------

def is_peak(t: datetime) -> bool:
    """Peak pricing: 01:00-04:00 and 06:00-10:00 UTC, Monday to Friday."""
    return t.weekday() < 5 and (1 <= t.hour < 4 or 6 <= t.hour < 10)


def cost(usage: dict, peak: bool) -> float:
    miss, hit, out = PRICES["peak" if peak else "off_peak"]
    return (usage["prompt_cache_miss_tokens"] * miss + usage["prompt_cache_hit_tokens"] * hit
            + usage["completion_tokens"] * out) / 1e6


class Caller:
    def __init__(self) -> None:
        load_env()
        self.client = OpenAI(api_key=os.environ["DEEPSEEK_API_KEY"],
                             base_url=os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com"))
        self.spent = 0.0
        self.calls: list[dict] = []

    def worst_case(self, system: str, user: str) -> float:
        # Upper bound for the budget check: every input char a cache-miss token, full max_tokens out, peak price.
        miss, _, out = PRICES["peak"]
        return (len(system) + len(user)) * miss / 1e6 + MAX_TOKENS * out / 1e6

    def json_call(self, tag: str, system: str, user: str) -> dict:
        if self.spent + self.worst_case(system, user) > BUDGET_USD:
            raise SystemExit(f"budget stop before {tag}: spent ${self.spent:.4f}, cap ${BUDGET_USD}")
        started = datetime.now(UTC)
        t0 = time.perf_counter()
        resp = self.client.chat.completions.create(
            model=MODEL,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format={"type": "json_object"},
            temperature=0,
            max_tokens=MAX_TOKENS,
            extra_body={"thinking": {"type": "disabled"}},
        )
        seconds = time.perf_counter() - t0
        u = resp.usage
        usage = {
            "prompt_tokens": u.prompt_tokens if u else 0,
            "prompt_cache_hit_tokens": getattr(u, "prompt_cache_hit_tokens", 0) or 0,
            "prompt_cache_miss_tokens": getattr(u, "prompt_cache_miss_tokens", 0) or 0,
            "completion_tokens": u.completion_tokens if u else 0,
        }
        peak = is_peak(started)
        dollars = cost(usage, peak)
        self.spent += dollars
        content = resp.choices[0].message.content or ""
        try:
            parsed = json.loads(content)
            error = None
        except json.JSONDecodeError as err:
            parsed, error = {}, str(err)
        self.calls.append({"tag": tag, "started_utc": started.isoformat(), "seconds": round(seconds, 2),
                           "model_returned": resp.model, "system_fingerprint": resp.system_fingerprint,
                           "finish_reason": resp.choices[0].finish_reason, "usage": usage, "peak": peak,
                           "usd": dollars, "parse_error": error})
        print(f"  {tag}: {usage['prompt_cache_hit_tokens']}+{usage['prompt_cache_miss_tokens']} in, "
              f"{usage['completion_tokens']} out, ${dollars:.5f} (total ${self.spent:.4f})", flush=True)
        return {"content": content, "parsed": parsed}


def run_model(sentences: list[dict], gold: dict[str, dict], gold_hash: str) -> dict:
    p = prompts()
    caller = Caller()
    extraction = {}
    for s in sentences:
        src = SOURCES[s["source_id"]]
        user = p["extraction user"].format(source_id=s["source_id"], design=src["design"], section=s["section"],
                                           text=s["text"])
        extraction[s["id"]] = caller.json_call(f"extract {s['id']}", p["extraction system"], user)

    # LLM linker: gold mentions, one call per source.
    linking = {}
    for source_id in SOURCES:
        mentions = [(s, i, e) for s in sentences if s["source_id"] == source_id
                    for i, e in enumerate(gold[s["id"]]["entities"])]
        lines = [f'{n}. "{e["text"]}" ({e["type"]}) in: {s["text"]}' for n, (s, _, e) in enumerate(mentions, 1)]
        out = caller.json_call(f"link {source_id}", p["linking system"],
                               p["linking user"].format(mentions="\n".join(lines)))
        by_number = {item.get("i"): item.get("concept_id") for item in out["parsed"].get("links", [])
                     if isinstance(item, dict)}
        linking[source_id] = {"raw": out["content"],
                              "links": [{"sentence_id": s["id"], "entity_idx": i, "text": e["text"],
                                         "concept_id": by_number.get(n), "answered": n in by_number}
                                        for n, (s, i, e) in enumerate(mentions, 1)]}
    return {"gold_sha256_at_call_time": gold_hash, "model": MODEL, "thinking": "disabled",
            "prompt_sha256": sha256(DATA / "prompt.md"), "calls": caller.calls, "spent_usd": caller.spent,
            "extraction": extraction, "linking": linking}


# ---- normalising model output ---------------------------------------------------------------

def norm(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower().replace("’", "'"))


def null_if(v):
    return None if v in (None, "", "null", "None") else v


def locate_entities(sentence: str, entities: list) -> list[dict]:
    """Give model entities char offsets. Each text is searched after the previous occurrence of the same text,
    preferring an occurrence that does not overlap a span already placed ("athlete" inside "athlete performance")."""
    out, last = [], {}
    for e in entities:
        if not isinstance(e, dict) or not isinstance(e.get("text"), str):
            continue
        text = e["text"]
        hay, needle = sentence, text
        if sentence.find(text) < 0:  # fall back to a case-insensitive search
            hay, needle = sentence.lower(), text.lower()
        occurrences, i = [], hay.find(needle, last.get(text, -1) + 1)
        while i >= 0 and needle:
            occurrences.append(i)
            i = hay.find(needle, i + 1)
        free = [i for i in occurrences
                if not any(o["start"] < i + len(text) and i < o["end"] for o in out if o["start"] >= 0)]
        start = (free or occurrences or [-1])[0]
        last[text] = start if start >= 0 else last.get(text, -1)
        out.append({"text": text, "start": start, "end": start + len(text) if start >= 0 else -1,
                    "type": e.get("type"), "concept_id": null_if(e.get("concept_id")), "located": start >= 0})
    return out


def overlap(a: dict, b: dict) -> bool:
    return a["start"] >= 0 and b["start"] >= 0 and a["start"] < b["end"] and b["start"] < a["end"]


def numbers(q) -> str:
    return "-".join(re.findall(r"\d+(?:\.\d+)?", str(q or "")))


def entity_for(text, entities: list[dict], sentence: str) -> dict:
    """The model entity a relation end refers to; located in the sentence if the model did not list it."""
    for e in entities:
        if e["text"] == text:
            return e
    for e in entities:
        if norm(e["text"]) == norm(text):
            return e
    start = sentence.lower().find(str(text).lower()) if text else -1
    return {"text": text, "start": start, "end": start + len(str(text)) if start >= 0 else -1, "concept_id": None,
            "type": None, "located": start >= 0}


def model_relations(raw: list, entities: list[dict], sentence: str) -> list[dict]:
    out = []
    for r in raw:
        if not isinstance(r, dict):
            continue
        obj = null_if(r.get("object"))
        out.append({"subject": r.get("subject"), "predicate": r.get("predicate"), "object": obj,
                    "direction": null_if(r.get("direction")), "quantity": null_if(r.get("quantity")),
                    "population": null_if(r.get("population")),
                    "s": entity_for(r.get("subject"), entities, sentence),
                    "o": entity_for(obj, entities, sentence) if obj else None})
    return out


def gold_relations(g: dict) -> list[dict]:
    ents = g["entities"]
    return [{**r, "s": ents[r["subject_idx"]], "o": None if r["object_idx"] is None else ents[r["object_idx"]]}
            for r in g["relations"]]


# ---- scoring --------------------------------------------------------------------------------

def prf(tp: int, n_pred: int, n_gold: int) -> dict:
    p = tp / n_pred if n_pred else 0.0
    r = tp / n_gold if n_gold else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"tp": tp, "pred": n_pred, "gold": n_gold, "precision": round(p, 3), "recall": round(r, 3),
            "f1": round(f, 3)}


def match_entities(pred: list[dict], gold: list[dict], strict: bool) -> list[tuple[int, int]]:
    """One-to-one matches (pred index, gold index); strict = same offsets and type, relaxed = overlap and type."""
    pairs, used = [], set()
    for gi, g in enumerate(gold):
        for pi, p in enumerate(pred):
            if pi in used or p["type"] != g["type"]:
                continue
            ok = (p["start"], p["end"]) == (g["start"], g["end"]) if strict else overlap(p, g)
            if ok:
                pairs.append((pi, gi))
                used.add(pi)
                break
    return pairs


def concept_key(e: dict | None) -> str:
    if e is None:
        return "-"
    return e.get("concept_id") or "text:" + norm(e.get("text"))


def triple_key(r: dict) -> tuple:
    s = concept_key(r["s"])
    if r["predicate"] == "hasThreshold":
        return (s, "hasThreshold", "qty:" + numbers(r["quantity"]))
    o = concept_key(r["o"])
    if r["predicate"] == "associatedWith":
        s, o = sorted((s, o))
    return (s, r["predicate"], o)


def rel_span_match(p: dict, g: dict) -> bool:
    if p["predicate"] != g["predicate"]:
        return False
    if g["predicate"] == "hasThreshold":
        return overlap(p["s"], g["s"]) and numbers(p["quantity"]) == numbers(g["quantity"])
    if p["o"] is None or g["o"] is None:
        return False
    same = overlap(p["s"], g["s"]) and overlap(p["o"], g["o"])
    swapped = g["predicate"] == "associatedWith" and overlap(p["s"], g["o"]) and overlap(p["o"], g["s"])
    return same or swapped


def pair_found(p: dict, g: dict) -> bool:
    if p["o"] is None or g["o"] is None:
        return False
    return ((overlap(p["s"], g["s"]) and overlap(p["o"], g["o"]))
            or (overlap(p["s"], g["o"]) and overlap(p["o"], g["s"])))


def score(sentences: list[dict], gold: dict[str, dict], raw: dict) -> dict:
    by_type = {t: {"strict": [0, 0, 0], "relaxed": [0, 0, 0]} for t in TYPES}
    tot = {"strict": [0, 0, 0], "relaxed": [0, 0, 0]}
    rel = {"aligned": [0, 0, 0], "span": [0, 0, 0]}
    pair = {"found": 0, "predicate_right": 0, "gold_non_threshold": 0}
    direction = {"compared": 0, "agree": 0}
    causal = {"gated_sentences": 0, "causal_in_gated": 0, "relations_in_gated": 0, "causal_in_allowed": 0,
              "relations_in_allowed": 0}
    invalid_predicates, unlocated, parse_errors = [], [], []
    concept_in_ctx = {"nonnull": [0, 0], "null": [0, 0]}
    per_sentence = []

    for s in sentences:
        g = gold[s["id"]]
        out = raw["extraction"][s["id"]]["parsed"]
        if not out:
            parse_errors.append(s["id"])
        p_ents = locate_entities(s["text"], out.get("entities", []) if isinstance(out.get("entities"), list) else [])
        unlocated += [(s["id"], e["text"]) for e in p_ents if not e["located"]]
        g_ents = g["entities"]

        for mode in ("strict", "relaxed"):
            pairs = match_entities(p_ents, g_ents, mode == "strict")
            tot[mode][0] += len(pairs)
            tot[mode][1] += len(p_ents)
            tot[mode][2] += len(g_ents)
            for t in TYPES:
                by_type[t][mode][0] += sum(1 for _, gi in pairs if g_ents[gi]["type"] == t)
                by_type[t][mode][1] += sum(1 for e in p_ents if e["type"] == t)
                by_type[t][mode][2] += sum(1 for e in g_ents if e["type"] == t)
            if mode == "relaxed":
                for pi, gi in pairs:
                    k = "nonnull" if g_ents[gi]["concept_id"] else "null"
                    concept_in_ctx[k][0] += p_ents[pi]["concept_id"] == g_ents[gi]["concept_id"]
                    concept_in_ctx[k][1] += 1

        p_rels = model_relations(out.get("relations", []) if isinstance(out.get("relations"), list) else [],
                                 p_ents, s["text"])
        g_rels = gold_relations(g)
        invalid_predicates += [(s["id"], r["predicate"]) for r in p_rels if r["predicate"] not in PREDICATES]

        p_keys, g_keys = {triple_key(r) for r in p_rels}, {triple_key(r) for r in g_rels}
        rel["aligned"][0] += len(p_keys & g_keys)
        rel["aligned"][1] += len(p_keys)
        rel["aligned"][2] += len(g_keys)

        used = set()
        for gr in g_rels:
            for pi, pr in enumerate(p_rels):
                if pi not in used and rel_span_match(pr, gr):
                    used.add(pi)
                    rel["span"][0] += 1
                    if gr["direction"] is not None:
                        direction["compared"] += 1
                        direction["agree"] += pr["direction"] == gr["direction"]
                    break
        rel["span"][1] += len(p_rels)
        rel["span"][2] += len(g_rels)

        for gr in g_rels:
            if gr["predicate"] == "hasThreshold":
                continue
            pair["gold_non_threshold"] += 1
            cands = [pr for pr in p_rels if pair_found(pr, gr)]
            if cands:
                pair["found"] += 1
                pair["predicate_right"] += any(pr["predicate"] == gr["predicate"] for pr in cands)

        n_causal = sum(1 for r in p_rels if r["predicate"] in CAUSAL)
        if SOURCES[s["source_id"]]["causal_allowed"]:
            causal["causal_in_allowed"] += n_causal
            causal["relations_in_allowed"] += len(p_rels)
        else:
            causal["gated_sentences"] += 1
            causal["causal_in_gated"] += n_causal
            causal["relations_in_gated"] += len(p_rels)

        per_sentence.append({
            "id": s["id"],
            "gold_entities": [(e["text"], e["type"], e["concept_id"]) for e in g_ents],
            "model_entities": [(e["text"], e["type"], e["concept_id"]) for e in p_ents],
            "gold_relations": [(r["subject"], r["predicate"], r["object"] or r["quantity"], r["direction"])
                               for r in g["relations"]],
            "model_relations": [(r["subject"], r["predicate"], r["object"] or r["quantity"], r["direction"])
                                for r in p_rels],
        })

    return {
        "entities": {
            "strict": prf(*tot["strict"]), "relaxed": prf(*tot["relaxed"]),
            "by_type": {t: {m: prf(*v[m]) for m in ("strict", "relaxed")} for t, v in by_type.items()
                        if v["strict"][1] or v["strict"][2]},
            "unlocated_model_spans": unlocated,
        },
        "relations": {
            "triple_after_alignment": prf(*rel["aligned"]),
            "triple_span_overlap": prf(*rel["span"]),
            "predicate_accuracy_when_pair_found": {
                **pair, "accuracy": round(pair["predicate_right"] / pair["found"], 3) if pair["found"] else None},
            "direction_agreement_on_span_matches": {
                **direction, "rate": round(direction["agree"] / direction["compared"], 3)
                if direction["compared"] else None},
            "causal_gate": causal,
            "invalid_predicates": invalid_predicates,
        },
        "concept_in_extraction_on_relaxed_matches": {
            "gold_concept_nonnull": {"right": concept_in_ctx["nonnull"][0], "n": concept_in_ctx["nonnull"][1]},
            "gold_concept_null": {"model_also_null": concept_in_ctx["null"][0], "n": concept_in_ctx["null"][1]},
        },
        "parse_errors": parse_errors,
        "per_sentence": per_sentence,
    }


def with_code_gate(raw: dict, sentences: list[dict]) -> dict:
    """Post-hoc: the same model outputs with the causal gate applied in code instead of by the model.
    In sources that fail the gate, increases/decreases/noClearEffect become associatedWith (direction kept)."""
    gated = {s["id"] for s in sentences if not SOURCES[s["source_id"]]["causal_allowed"]}
    extraction = {}
    for sid, out in raw["extraction"].items():
        parsed = dict(out["parsed"])
        if sid in gated and isinstance(parsed.get("relations"), list):
            parsed["relations"] = [{**r, "predicate": "associatedWith"}
                                   if isinstance(r, dict) and r.get("predicate") in CAUSAL else r
                                   for r in parsed["relations"]]
        extraction[sid] = {**out, "parsed": parsed}
    return {**raw, "extraction": extraction}


# ---- alignment ------------------------------------------------------------------------------

def wait_for_seed_graph(tries: int = 10) -> int:
    from retrieval.store import session
    n = -1
    for _ in range(tries):
        with session() as s:
            record = s.run("MATCH (c:Claim) RETURN count(c) AS n").single()
            n = record["n"] if record else -1
        if n == 17:
            return n
        time.sleep(3)
    raise SystemExit(f"Neo4j holds {n} claims, expected the 17-claim seed graph; not linking")


def alignment(sentences: list[dict], gold: dict[str, dict], raw: dict) -> dict:
    from retrieval.tools import resolve_concepts
    claims_before = wait_for_seed_graph()
    mentions = [(s, e) for s in sentences for e in gold[s["id"]]["entities"]]
    llm = {(lk["sentence_id"], lk["entity_idx"]): lk for links in raw["linking"].values() for lk in links["links"]}

    rows = []
    for s, e in mentions:
        cands = resolve_concepts(e["text"])["candidates"]
        lk = llm[(s["id"], gold[s["id"]]["entities"].index(e))]
        rows.append({"sentence_id": s["id"], "text": e["text"], "type": e["type"], "gold": e["concept_id"],
                     "fulltext_top1": cands[0]["concept_id"] if cands else None,
                     "fulltext_candidates": [c["concept_id"] for c in cands[:3]],
                     "llm": null_if(lk["concept_id"]), "llm_answered": lk["answered"]})
    claims_after = wait_for_seed_graph()

    def acc(sel, key) -> dict:
        n = len(sel)
        right = sum(1 for r in sel if r[key] == r["gold"])
        return {"right": right, "n": n, "accuracy": round(right / n, 3) if n else None}

    linked = [r for r in rows if r["gold"]]
    linked_non_pop = [r for r in linked if r["type"] != "Population"]
    unlinked = [r for r in rows if not r["gold"]]
    gap_by_type = {t: {"null": sum(1 for r in rows if r["type"] == t and not r["gold"]),
                       "all": sum(1 for r in rows if r["type"] == t)} for t in TYPES}
    return {
        "neo4j_claims_before_after": [claims_before, claims_after],
        "gold_entities": len(rows),
        "gold_with_concept": len(linked),
        "coverage_gap": {"no_concept_in_vocabulary": len(unlinked), "of": len(rows),
                         "by_type": {t: v for t, v in gap_by_type.items() if v["all"]}},
        "fulltext_resolve_concepts": {
            "top1_on_gold_with_concept": acc(linked, "fulltext_top1"),
            "top1_excluding_populations": acc(linked_non_pop, "fulltext_top1"),
            "gold_in_top3": {"right": sum(1 for r in linked if r["gold"] in r["fulltext_candidates"]),
                             "n": len(linked)},
            "note": "the conceptLabels full-text index covers Concept nodes only; Population nodes are not indexed",
            "false_link_on_gold_null": {"linked_something": sum(1 for r in unlinked if r["fulltext_top1"]),
                                        "n": len(unlinked)},
        },
        "llm_choice": {
            "top1_on_gold_with_concept": acc(linked, "llm"),
            "top1_excluding_populations": acc(linked_non_pop, "llm"),
            "false_link_on_gold_null": {"linked_something": sum(1 for r in unlinked if r["llm"]), "n": len(unlinked)},
            "unanswered": sum(1 for r in rows if not r["llm_answered"]),
        },
        "rows": rows,
    }


# ---- main -----------------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--call", action="store_true", help="call the DeepSeek API (otherwise rescore the cache)")
    ap.add_argument("--force", action="store_true", help="with --call, overwrite an existing cache")
    args = ap.parse_args()

    sentences = read_jsonl(DATA / "sentences.jsonl")
    gold = {g["id"]: g for g in read_jsonl(DATA / "gold.jsonl")}
    gold_hash = sha256(DATA / "gold.jsonl")
    for g in gold.values():  # no nesting by the guidelines; offsets must agree with the text
        ents = g["entities"]
        assert all(a["end"] <= b["start"] for a, b in pairwise(ents)), g["id"]

    if args.call:
        if CACHE.exists() and not args.force:
            sys.exit(f"{CACHE} exists; pass --force to call the API again")
        raw = run_model(sentences, gold, gold_hash)
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(raw, ensure_ascii=False, indent=1))
    if not CACHE.exists():
        sys.exit("no model output cached; run with --call")
    raw = json.loads(CACHE.read_text())
    if raw["gold_sha256_at_call_time"] != gold_hash:
        sys.exit("gold.jsonl changed since the model ran; scores would not be against the frozen gold")

    calls = raw["calls"]
    usage = {k: sum(c["usage"][k] for c in calls) for k in calls[0]["usage"]} if calls else {}
    result = {
        "run_at_utc": datetime.now(UTC).isoformat(),
        "gold_sha256": gold_hash,
        "gold_frozen_before_model_run": raw["gold_sha256_at_call_time"] == gold_hash,
        "first_api_call_utc": calls[0]["started_utc"] if calls else None,
        "sentences_sha256": sha256(DATA / "sentences.jsonl"),
        "prompt_sha256": raw["prompt_sha256"],
        "model_requested": raw["model"],
        "model_returned": sorted({c["model_returned"] for c in calls}),
        "system_fingerprints": sorted({str(c["system_fingerprint"]) for c in calls}),
        "thinking": raw["thinking"],
        "api_calls": len(calls),
        "finish_reasons": sorted({str(c["finish_reason"]) for c in calls}),
        "tokens": usage,
        "cost_usd": round(raw["spent_usd"], 5),
        "any_peak_call": any(c["peak"] for c in calls),
        "n": {"sentences": len(sentences), "gold_entities": sum(len(g["entities"]) for g in gold.values()),
              "gold_relations": sum(len(g["relations"]) for g in gold.values())},
        "extraction": score(sentences, gold, raw),
        "post_hoc_code_gate_relations": {
            k: v for k, v in score(sentences, gold, with_code_gate(raw, sentences))["relations"].items()
            if k in ("triple_after_alignment", "triple_span_overlap", "predicate_accuracy_when_pair_found",
                     "causal_gate")},
        "alignment": alignment(sentences, gold, raw),
        "calls": calls,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1))

    e, r, a = result["extraction"]["entities"], result["extraction"]["relations"], result["alignment"]
    print(f"model {result['model_returned']} thinking={result['thinking']} calls={len(calls)} "
          f"cost=${result['cost_usd']} tokens={usage}")
    for m in ("strict", "relaxed"):
        print(f"entities {m:8s} P {e[m]['precision']} R {e[m]['recall']} F1 {e[m]['f1']}")
    for t, v in e["by_type"].items():
        print(f"  {t:13s} strict F1 {v['strict']['f1']} relaxed F1 {v['relaxed']['f1']} (gold {v['strict']['gold']})")
    for m in ("triple_after_alignment", "triple_span_overlap"):
        print(f"relations {m}: P {r[m]['precision']} R {r[m]['recall']} F1 {r[m]['f1']}")
    print(f"predicate accuracy when pair found: {r['predicate_accuracy_when_pair_found']}")
    print(f"causal gate: {r['causal_gate']}")
    g = result["post_hoc_code_gate_relations"]
    print(f"post-hoc code gate: aligned F1 {g['triple_after_alignment']['f1']} span F1 {g['triple_span_overlap']['f1']} "
          f"predicate acc {g['predicate_accuracy_when_pair_found']['accuracy']}")
    print(f"linker fulltext: {a['fulltext_resolve_concepts']['top1_on_gold_with_concept']}; "
          f"llm: {a['llm_choice']['top1_on_gold_with_concept']}; gap: {a['coverage_gap']['no_concept_in_vocabulary']}"
          f"/{a['coverage_gap']['of']}")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
