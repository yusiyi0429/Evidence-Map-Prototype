"""Experiment c: full-text vs vector vs hybrid retrieval, for entity linking and passage search.

Run: uv run --group eval python -m eval.hybrid   (writes eval/results/hybrid.json)
Needs the seed graph in the local Neo4j. Read-only: no index creation, no writes.

- Full-text: retrieval.tools.resolve_concepts / search_passages as they are (CJK bigram Lucene index).
- Vector: BAAI/bge-small-zh-v1.5 via fastembed (ONNX, CPU), exact cosine over all items in numpy.
- Hybrid: reciprocal rank fusion (k=60) of the two ranked lists, plus a weighted score fusion (alpha=0.5).
Every variant, threshold and weight below was fixed before the first scored run; none is tuned on the questions.
"""
import hashlib
import json
import math
import os
import statistics
import time
from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

from retrieval import tools
from retrieval.store import session

HERE = Path(__file__).parent
QUESTIONS = HERE / "data/hybrid/questions.jsonl"
OUT = HERE / "results/hybrid.json"
MODEL = "BAAI/bge-small-zh-v1.5"
CACHE = Path(os.environ.get("FASTEMBED_CACHE_PATH", Path.home() / ".cache/fastembed"))
# From the BGE model card: recommended for short query -> passage retrieval; passages get no instruction.
BGE_QUERY_INSTRUCTION = "为这个句子生成表示以用于检索相关文章："
RRF_K = 60
ALPHA = 0.5  # weight of the vector leg in weighted score fusion
KS = (1, 3, 5)
CATEGORIES = ("overlap", "paraphrase", "english_mixed")
# Fixed threshold grids for the out-of-scope check, declared up front and all reported.
FT_THRESHOLDS = (0.0, 0.5, 1.0, 1.5, 2.0)  # Lucene score; 0.0 means "any hit"
COS_THRESHOLDS = (0.3, 0.4, 0.5, 0.6, 0.7)


def load_questions() -> tuple[list[dict], str]:
    raw = QUESTIONS.read_bytes()
    rows = [json.loads(line) for line in raw.decode().splitlines() if line.strip()]
    return [r for r in rows if "id" in r], hashlib.sha256(raw).hexdigest()


def wait_for_seed_graph(tries: int = 10) -> None:
    # Other agents rebuild the graph; only run against the complete seed (17 claims).
    for _ in range(tries):
        with session() as s:
            n = s.run("MATCH (c:Claim) RETURN count(c) AS n").single()
        if n and n["n"] == 17:
            return
        time.sleep(3)
    raise SystemExit("seed graph not ready: Claim count != 17")


def load_corpus() -> tuple[list[dict], list[dict]]:
    with session() as s:
        concepts = s.run("MATCH (n:Concept) RETURN n.id AS id, n.pref_label AS pref_label, "
                         "n.label_text AS label_text, n.definition AS definition ORDER BY n.id").data()
        passages = s.run("MATCH (p:Passage) RETURN p.id AS id, p.text AS text ORDER BY p.id").data()
    return concepts, passages


def pct(samples: list[float]) -> dict:
    s = sorted(samples)
    return {"p50_ms": round(statistics.median(s), 3), "p95_ms": round(s[max(int(0.95 * len(s)) - 1, 0)], 3),
            "n": len(s)}


def embed(model: TextEmbedding, texts: list[str]) -> np.ndarray:
    m = np.array(list(model.embed(texts)), dtype=np.float32)
    return m / np.linalg.norm(m, axis=1, keepdims=True)


def embed_one(model: TextEmbedding, text: str) -> tuple[np.ndarray, float]:
    t = time.perf_counter()
    v = np.array(next(iter(model.query_embed(text))), dtype=np.float32)
    ms = (time.perf_counter() - t) * 1000
    return v / np.linalg.norm(v), ms


def vector_rank(q: np.ndarray, matrix: np.ndarray, ids: list[str]) -> tuple[list[tuple[str, float]], float]:
    t = time.perf_counter()
    sims = matrix @ q
    order = np.argsort(-sims)
    ranked = [(ids[i], float(sims[i])) for i in order]
    return ranked, (time.perf_counter() - t) * 1000


def rrf(*lists: list[tuple[str, float]]) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranked in lists:
        for rank, (item, _) in enumerate(ranked, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (RRF_K + rank)
    return sorted(scores.items(), key=lambda kv: -kv[1])


def weighted(ft: list[tuple[str, float]], vec: list[tuple[str, float]]) -> list[tuple[str, float]]:
    # Full-text scores divided by the query's top score (absent = 0); cosine min-max scaled over the corpus.
    top = max((s for _, s in ft), default=0.0)
    ft_n = {i: s / top for i, s in ft} if top > 0 else {}
    lo, hi = min(s for _, s in vec), max(s for _, s in vec)
    vec_n = {i: (s - lo) / (hi - lo) if hi > lo else 0.0 for i, s in vec}
    fused = {i: ALPHA * vec_n[i] + (1 - ALPHA) * ft_n.get(i, 0.0) for i in vec_n}
    return sorted(fused.items(), key=lambda kv: -kv[1])


def item_metrics(ranked: list[str], gold: list[str]) -> dict:
    g = set(gold)
    first = next((i for i, x in enumerate(ranked, start=1) if x in g), None)
    m: dict = {"mrr": 1.0 / first if first else 0.0, "first_gold_rank": first}
    for k in KS:
        hits = len(g & set(ranked[:k]))
        m[f"recall@{k}"] = hits / len(g)
        m[f"hit@{k}"] = 1.0 if hits else 0.0
    return m


def aggregate(per_item: list[dict]) -> dict:
    keys = ["mrr"] + [f"{p}@{k}" for p in ("recall", "hit") for k in KS]
    return {k: round(statistics.mean(m[k] for m in per_item), 3) for k in keys} | {"n": len(per_item)}


def summarise(results: dict[str, list[dict]], questions: list[dict]) -> dict:
    """results[method] = per-question metric dicts aligned with in-scope questions."""
    out = {}
    for method, items in results.items():
        cats = {c: aggregate([m for m, q in zip(items, questions) if q["category"] == c]) for c in CATEGORIES}
        out[method] = {"all_in_scope": aggregate(items), **cats}
    return out


def paired(per_item: dict[str, list[dict]], pairs: list[tuple[str, str]]) -> dict:
    """Per pair (a, b): items where a ranks its first gold item higher / lower / same as b (missing = never),
    plus an exact two-sided sign test over the non-tied items."""
    out = {}
    for a, b in pairs:
        ra = [m["first_gold_rank"] or 10**6 for m in per_item[a]]
        rb = [m["first_gold_rank"] or 10**6 for m in per_item[b]]
        win = sum(x < y for x, y in zip(ra, rb))
        loss = sum(x > y for x, y in zip(ra, rb))
        n = win + loss
        tail = sum(math.comb(n, i) for i in range(min(win, loss) + 1)) / 2**n if n else 1.0
        out[f"{a} vs {b}"] = {"a_better": win, "b_better": loss, "tie": len(ra) - n,
                              "sign_test_p": round(min(1.0, 2 * tail), 3)}
    return out


def lexical_overlap(text: str, concepts: list[dict]) -> dict:
    """Validates the question categories: alias substrings and shared CJK bigrams with any concept label."""
    low = text.lower()
    labels = {c["id"]: [x.strip() for x in c["label_text"].split(" ") if x.strip()] for c in concepts}
    alias_hits = sorted({c for c, ls in labels.items() for lab in ls if lab.lower() in low})

    def bigrams(s: str) -> set[str]:
        return {s[i:i + 2] for i in range(len(s) - 1) if all("一" <= ch <= "鿿" for ch in s[i:i + 2])}
    qb = bigrams(text)
    shared = sorted({b for c in concepts for b in bigrams(c["label_text"]) if b in qb})
    return {"alias_substring_concepts": alias_hits, "shared_bigrams_with_any_label": shared}


def threshold_table(top_scores: dict[str, list[float]], questions: list[dict], grids: dict[str, tuple]) -> dict:
    """Per method and threshold: share of out-of-scope items that would still return a result (false positive),
    and share of in-scope items that would return nothing (abstained)."""
    oos = [i for i, q in enumerate(questions) if q["category"] == "out_of_scope"]
    ins = [i for i, q in enumerate(questions) if q["category"] != "out_of_scope"]
    table = {}
    for method, scores in top_scores.items():
        rows = []
        for t in grids[method]:
            rows.append({"threshold": t,
                         "oos_false_positive_rate": round(sum(scores[i] > t if t == 0.0 else scores[i] >= t
                                                              for i in oos) / len(oos), 3),
                         "in_scope_abstain_rate": round(sum(not (scores[i] > t if t == 0.0 else scores[i] >= t)
                                                            for i in ins) / len(ins), 3)})
        table[method] = rows
    return table


def main() -> None:
    questions, digest = load_questions()
    wait_for_seed_graph()
    concepts, passages = load_corpus()
    c_ids = [c["id"] for c in concepts]
    p_ids = [p["id"] for p in passages]

    t = time.perf_counter()
    model = TextEmbedding(MODEL, cache_dir=str(CACHE))
    load_s = time.perf_counter() - t
    model_dir = next(CACHE.glob("*bge-small-zh-v1.5*"), None)
    # Snapshot entries are symlinks into shared blobs; follow them to count the files the model loads.
    disk_mb = (sum(f.resolve().stat().st_size for f in (model_dir / "snapshots").rglob("*") if f.is_file()) / 1e6
               if model_dir else None)

    t = time.perf_counter()
    concept_label_m = embed(model, [c["label_text"] for c in concepts])
    concept_def_m = embed(model, [c["pref_label"] + ("：" + c["definition"] if c["definition"] else "")
                                  for c in concepts])
    passage_m = embed(model, [p["text"] for p in passages])
    doc_embed_s = time.perf_counter() - t
    for _ in range(3):
        embed_one(model, "预热")  # warm-up, not timed

    lat: dict[str, list[float]] = {k: [] for k in
                                   ("ft_resolve_concepts", "ft_search_passages", "query_embed",
                                    "query_embed_with_instruction", "vector_scan_concepts", "vector_scan_passages",
                                    "rrf_fusion")}
    detail = []
    wait_for_seed_graph()
    for q in questions:
        text = q["text"]
        t = time.perf_counter()
        ft_c = [(r["concept_id"], float(r["score"])) for r in tools.resolve_concepts(text)["candidates"]]
        lat["ft_resolve_concepts"].append((time.perf_counter() - t) * 1000)
        t = time.perf_counter()
        ft_p_rows = tools.search_passages(text, k=20)["passages"]
        lat["ft_search_passages"].append((time.perf_counter() - t) * 1000)
        ft_p = list(dict.fromkeys((r["passage_id"], float(r["score"])) for r in ft_p_rows))

        qv, ms = embed_one(model, text)
        lat["query_embed"].append(ms)
        qv_inst, ms = embed_one(model, BGE_QUERY_INSTRUCTION + text)
        lat["query_embed_with_instruction"].append(ms)

        vc_label, ms = vector_rank(qv, concept_label_m, c_ids)
        lat["vector_scan_concepts"].append(ms)
        vc_def, _ = vector_rank(qv, concept_def_m, c_ids)
        vp, ms = vector_rank(qv, passage_m, p_ids)
        lat["vector_scan_passages"].append(ms)
        vp_inst, _ = vector_rank(qv_inst, passage_m, p_ids)

        t = time.perf_counter()
        hybrid_c = rrf(ft_c, vc_label)
        lat["rrf_fusion"].append((time.perf_counter() - t) * 1000)

        detail.append({
            "id": q["id"], "category": q["category"], "text": text,
            "gold_concepts": q["gold_concepts"], "gold_passages": q["gold_passages"],
            "lexical_overlap": lexical_overlap(text, concepts),
            "concepts": {
                "fulltext": ft_c,
                "vector_label": vc_label,
                "vector_def": vc_def,
                "rrf_fulltext+vector_label": hybrid_c,
                "weighted_fulltext+vector_label": weighted(ft_c, vc_label),
            },
            "passages": {
                "fulltext": ft_p,
                "vector": vp,
                "vector_instruction": vp_inst,
                "rrf_fulltext+vector": rrf(ft_p, vp),
                "rrf_fulltext+vector_instruction": rrf(ft_p, vp_inst),
                "weighted_fulltext+vector": weighted(ft_p, vp),
            },
        })

    in_scope = [q for q in questions if q["category"] != "out_of_scope"]
    in_detail = [d for d in detail if d["category"] != "out_of_scope"]
    metrics = {}
    for task, gold_key in (("concepts", "gold_concepts"), ("passages", "gold_passages")):
        per_method = {m: [item_metrics([i for i, _ in d[task][m]], d[gold_key]) for d in in_detail]
                      for m in in_detail[0][task]}
        for n, d in enumerate(in_detail):
            d.setdefault("first_gold_rank", {})[task] = {m: per_method[m][n]["first_gold_rank"] for m in per_method}
        metrics[task] = summarise(per_method, in_scope)
        vec = "vector_label" if task == "concepts" else "vector"
        fused = [m for m in per_method if m.startswith(("rrf", "weighted"))]
        metrics[task]["paired_first_gold_rank"] = paired(
            per_method, [("fulltext", vec)] + [(m, "fulltext") for m in fused] + [(m, vec) for m in fused])

    def top(d: dict, task: str, m: str) -> float:
        return d[task][m][0][1] if d[task][m] else 0.0

    def hybrid_gate(d: dict, task: str, ft: str, vec: str, t: float) -> bool:
        # Hybrid answers if the full-text leg has any hit or the vector leg's top cosine reaches t.
        return bool(d[task][ft]) or top(d, task, vec) >= t

    thresholds = {}
    for task, ft, vec in (("concepts", "fulltext", "vector_label"), ("passages", "fulltext", "vector")):
        table = threshold_table({"fulltext": [top(d, task, ft) for d in detail],
                                 vec: [top(d, task, vec) for d in detail]},
                                questions, {"fulltext": FT_THRESHOLDS, vec: COS_THRESHOLDS})
        oos = [d for d in detail if d["category"] == "out_of_scope"]
        ins = [d for d in detail if d["category"] != "out_of_scope"]
        table["hybrid (fulltext any hit OR vector top >= t)"] = [
            {"threshold": t,
             "oos_false_positive_rate": round(sum(hybrid_gate(d, task, ft, vec, t) for d in oos) / len(oos), 3),
             "in_scope_abstain_rate": round(sum(not hybrid_gate(d, task, ft, vec, t) for d in ins) / len(ins), 3)}
            for t in COS_THRESHOLDS]
        thresholds[task] = table

    # Score distributions, to read the thresholds against.
    dist = {task: {m: {cat: [round(top(d, task, m), 3) for d in detail if d["category"] == cat]
                       for cat in (*CATEGORIES, "out_of_scope")}
                   for m in (("fulltext", "vector_label") if task == "concepts" else ("fulltext", "vector"))}
            for task in ("concepts", "passages")}

    for d in detail:  # keep the stored lists short
        for task in ("concepts", "passages"):
            d[task] = {m: [[i, round(s, 4)] for i, s in lst[:5]] for m, lst in d[task].items()}

    result = {
        "run_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "questions": {"path": str(QUESTIONS.relative_to(HERE.parent)), "sha256": digest, "n": len(questions),
                      "status": "drafted by Claude, awaiting the user's review"},
        "corpus": {"concepts": len(concepts), "passages": len(passages)},
        "model": {"name": MODEL, "dim": int(passage_m.shape[1]), "runtime": "fastembed (ONNX Runtime, CPU)",
                  "cache_dir": str(model_dir) if model_dir else str(CACHE),
                  "disk_mb": round(disk_mb, 1) if disk_mb else None, "load_s": round(load_s, 2),
                  "doc_embed_s_all_variants": round(doc_embed_s, 3),
                  "query_instruction_variant": BGE_QUERY_INSTRUCTION},
        "settings": {"rrf_k": RRF_K, "weighted_alpha_vector": ALPHA, "ks": KS,
                     "fulltext_limits": "resolve_concepts returns <= 8; search_passages called with k=20",
                     "vector_search": "exact cosine over all items (numpy); Neo4j's HNSW index would be approximate",
                     "concept_text_variants": {"vector_label": "label_text (pref_label + alt_labels)",
                                               "vector_def": "pref_label + definition (definition exists for "
                                                             f"{sum(1 for c in concepts if c['definition'])} of "
                                                             f"{len(concepts)} concepts; others pref_label only)"}},
        "metrics": metrics,
        "out_of_scope_thresholds": thresholds,
        "top_score_by_category": dist,
        "latency": {k: pct(v) for k, v in lat.items()},
        "per_question": detail,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    for task in ("concepts", "passages"):
        print(f"\n== {task} (in-scope n={len(in_scope)})")
        print(f"{'method':38} {'R@1':>6} {'R@3':>6} {'R@5':>6} {'H@1':>6} {'H@5':>6} {'MRR':>6}")
        for m, v in metrics[task].items():
            if m == "paired_first_gold_rank":
                continue
            a = v["all_in_scope"]
            print(f"{m:38} {a['recall@1']:6} {a['recall@3']:6} {a['recall@5']:6} {a['hit@1']:6} {a['hit@5']:6} "
                  f"{a['mrr']:6}")
    print(f"\nwrote {OUT}")


if __name__ == "__main__":
    main()
