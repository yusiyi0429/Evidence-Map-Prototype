"""Query latency of the retrieval templates: on the seed graph, then on a synthetic graph scaled up, with and
without the Concept id index. Local Neo4j only; ends by rebuilding the seed graph from YAML.

Run: uv run python -m eval.latency [--concepts 5000 --claims 50000 --runs 200]
Writes eval/results/latency.json. Times are client-side (bolt round trip included), warm page cache.
"""
import argparse
import json
import random
import statistics
import time
from pathlib import Path
from typing import LiteralString

from pipeline.build import main as rebuild
from retrieval.store import TEMPLATES, session

OUT = Path(__file__).parent / "results/latency.json"
AS_OF = "2026-12-08"
POPS = ["pop/adult", "pop/trained-endurance"]
# Every population the synthetic claims use, so the explain_path population filter is evaluated but keeps all of them
# and the variants stay comparable with V0, which has no population filter.
SYN_POPS = ["pop/adult", "pop/trained-endurance", "pop/trained-strength"]


def template(name: str) -> LiteralString:
    return (TEMPLATES / f"{name}.cypher").read_text()  # type: ignore[return-value]  # files we ship, not user input


def timed(s, query: LiteralString, params_list: list[dict], runs: int) -> dict:
    s.run("CALL db.clearQueryCaches()").consume()
    t = time.perf_counter()
    s.run(query, params_list[0]).consume()
    first = (time.perf_counter() - t) * 1000
    samples = []
    for i in range(runs):
        t = time.perf_counter()
        s.run(query, params_list[i % len(params_list)]).consume()
        samples.append((time.perf_counter() - t) * 1000)
    samples.sort()
    return {"first_ms_after_plan_cache_clear": round(first, 2),
            "p50_ms": round(statistics.median(samples), 2),
            "p95_ms": round(samples[int(0.95 * len(samples)) - 1], 2),
            "runs": runs}


def db_hits(s, query: LiteralString, params: dict) -> int:
    summary = s.run("PROFILE " + query, params).consume()

    def walk(plan) -> int:
        return plan.get("dbHits", 0) + sum(walk(c) for c in plan.get("children", []))
    return walk(summary.profile)


def seed_cases() -> dict[str, tuple[LiteralString, list[dict]]]:
    return {
        "get_thresholds": ("get_thresholds", [{"metric_id": "metric/sleep-duration", "population_ids": POPS, "as_of": AS_OF}]),
        "find_effects": ("find_effects", [{"factor_id": "intervention/hrv-guided-training", "outcome_id": None,
                                           "population_ids": POPS, "as_of": AS_OF, "min_evidence_level": "EvidenceLevelC"}]),
        "find_factors": ("find_factors", [{"outcome_id": "metric/hrv-nightly", "population_ids": POPS, "as_of": AS_OF}]),
        "explain_path (2 hops)": ("explain_path", [{"from_id": "behavior/alcohol-evening", "to_id": "state/sleep-debt",
                                                    "population_ids": POPS, "as_of": AS_OF, "max_hops": 3}]),
        "resolve_concepts": ("resolve_concepts", [{"text": "HRV 偏低"}]),
        "search_passages": ("search_passages", [{"text": "睡眠 恢复", "k": 5, "source_ids": None}]),
    }


def grow(s, concepts: int, claims: int, seed: int) -> None:
    """Add synthetic concepts and claims shaped like the real ones (ids prefixed syn/)."""
    s.run("""UNWIND range(0, $n - 1) AS i
             CREATE (c:Concept {id: 'syn/c' + i, pref_label: 'syn ' + i, kind: 'Metric', label_text: 'syn ' + i})""",
          n=concepts).consume()
    rng = random.Random(seed)
    preds = ["associatedWith", "increases", "decreases", "noClearEffect", "recommendedFor", "requiresClearance"]
    rows = [{"id": f"syn/clm{i}", "s": f"syn/c{rng.randrange(concepts)}", "o": f"syn/c{rng.randrange(concepts)}",
             "p": rng.choice(preds), "pop": rng.choice(["pop/adult", "pop/trained-endurance", "pop/trained-strength"])}
            for i in range(claims)]
    for k in range(0, claims, 5000):
        s.run("""UNWIND $rows AS r
                 MATCH (a:Concept {id: r.s}), (b:Concept {id: r.o}), (p:Population {id: r.pop})
                 CREATE (c:Claim {id: r.id, predicate: r.p, evidence_level: 'EvidenceLevelB',
                                  valid_from: date('2020-01-01'), status: 'synthetic'})
                 CREATE (c)-[:SUBJECT]->(a), (c)-[:OBJECT]->(b), (c)-[:APPLIES_TO]->(p)""",
              rows=rows[k:k + 5000]).consume()


def scaled_cases(concepts: int, rng: random.Random) -> dict[str, tuple[LiteralString, list[dict]]]:
    pick = [f"syn/c{rng.randrange(concepts)}" for _ in range(50)]
    pairs = [{"from_id": pick[i], "to_id": pick[-i - 1], "population_ids": SYN_POPS, "as_of": AS_OF, "max_hops": 3}
             for i in range(25)]
    return {
        "find_effects": ("find_effects", [{"factor_id": c, "outcome_id": None, "population_ids": POPS, "as_of": AS_OF,
                                           "min_evidence_level": "EvidenceLevelC"} for c in pick]),
        "find_factors": ("find_factors", [{"outcome_id": c, "population_ids": POPS, "as_of": AS_OF} for c in pick]),
        "V0 explain_path, shortestPath *..8 + length()": (EXPLAIN_V0, pairs),
        "V1 explain_path, bound 6, no length()": (EXPLAIN_V1, pairs),
        "V2 explain_path, SHORTEST + QPP (template)": ("explain_path", pairs),
    }


# explain_path variants. V0 is the template before 2026-12-09, kept here so the comparison stays reproducible.
# V1: bound the expansion at 6 relationships (3 claim hops) and drop the length() filter, which shortestPath cannot
# apply during the search. V2 (now retrieval/templates/explain_path.cypher): Cypher 25 SHORTEST with the validity
# check inside a quantified path pattern, so invalid claims are pruned while expanding.
EXPLAIN_V0: LiteralString = """
MATCH (a:Concept {id: $from_id}), (b:Concept {id: $to_id})
MATCH p = shortestPath((a)-[:SUBJECT|OBJECT*..8]-(b))
WHERE length(p) <= 2 * $max_hops
  AND all(c IN [n IN nodes(p) WHERE n:Claim] WHERE c.retracted_at IS NULL
  AND c.valid_from <= date($as_of)
  AND (c.valid_to IS NULL OR c.valid_to > date($as_of)))
RETURN [n IN nodes(p) WHERE n:Claim | n.id] AS claim_ids,
       [n IN nodes(p) WHERE n:Concept | n.pref_label] AS concepts;"""
EXPLAIN_V1: LiteralString = """
MATCH (a:Concept {id: $from_id}), (b:Concept {id: $to_id})
MATCH p = shortestPath((a)-[:SUBJECT|OBJECT*..6]-(b))
WHERE all(c IN [n IN nodes(p) WHERE n:Claim] WHERE c.retracted_at IS NULL
  AND c.valid_from <= date($as_of)
  AND (c.valid_to IS NULL OR c.valid_to > date($as_of)))
RETURN [n IN nodes(p) WHERE n:Claim | n.id] AS claim_ids,
       [n IN nodes(p) WHERE n:Concept | n.pref_label] AS concepts;"""


def agreement(s, pairs: list[dict]) -> dict:
    """Do the variants find a path for the same pairs, with the same number of claim hops?"""
    def hops(q: LiteralString, prm: dict):
        rows = s.run(q, prm).data()
        return len(rows[0]["claim_ids"]) if rows else None
    base = [hops(EXPLAIN_V0, p) for p in pairs]
    out = {"pairs": len(pairs), "with_path": sum(h is not None for h in base)}
    variants: dict[str, LiteralString] = {"V1": EXPLAIN_V1, "V2": template("explain_path")}
    for label, q in variants.items():
        out[f"{label}_same_hops"] = sum(hops(q, p) == b for p, b in zip(pairs, base))
    return out


def measure(s, cases, runs) -> dict:
    out = {}
    for label, (name, params) in cases.items():
        q = name if name.lstrip().startswith("MATCH") else template(name)
        out[label] = {**timed(s, q, params, runs), "db_hits": db_hits(s, q, params[0])}
        print(f"  {label:<40} {out[label]}")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--concepts", type=int, default=5000)
    ap.add_argument("--claims", type=int, default=50000)
    ap.add_argument("--runs", type=int, default=200)
    a = ap.parse_args()
    report: dict = {"params": vars(a)}
    try:
        with session() as s:
            print("seed graph")
            report["seed"] = measure(s, seed_cases(), a.runs)
            print(f"growing: +{a.concepts} concepts, +{a.claims} claims")
            t = time.perf_counter()
            grow(s, a.concepts, a.claims, seed=7)
            report["grow_seconds"] = round(time.perf_counter() - t, 1)
            cases = scaled_cases(a.concepts, random.Random(11))
            print("scaled, with Concept id index")
            report["scaled_indexed"] = measure(s, cases, a.runs)
            rng = random.Random(13)
            pairs = [{"from_id": f"syn/c{rng.randrange(a.concepts)}", "to_id": f"syn/c{rng.randrange(a.concepts)}",
                      "population_ids": SYN_POPS, "as_of": AS_OF, "max_hops": 3} for _ in range(300)]
            report["agreement"] = agreement(s, pairs)
            print("  agreement", report["agreement"])
            s.run("DROP CONSTRAINT concept_id").consume()
            print("scaled, Concept id index dropped")
            report["scaled_no_index"] = measure(s, cases, max(20, a.runs // 10))
    finally:
        print("restoring the seed graph from YAML")
        assert rebuild() == 0
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(f"-> {OUT}")


if __name__ == "__main__":
    main()
