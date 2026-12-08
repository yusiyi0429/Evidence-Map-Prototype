"""The 10 evidence tools. Plain functions returning JSON-able dicts; mcp_server and the demo both call these.

Every claim-returning tool returns an evidence package:
    {"claims": [ClaimView...], "conflict": bool, "conflicts": [[claim_id...]], "no_evidence": bool}
"""
import re
from itertools import combinations

from retrieval.store import run_template

EFFECT_PREDICATES = {"increases", "decreases", "noClearEffect", "associatedWith"}
DIRECTION = {"increases": "up", "decreases": "down", "noClearEffect": "none"}
LUCENE_SPECIAL = re.compile(r'([+\-!(){}\[\]^"~*?:\\/]|&&|\|\|)')


def _hydrate(ids: list[str]) -> list[dict]:
    rows = run_template("hydrate", ids=list(dict.fromkeys(ids)))
    for r in rows:
        r["direction"] = r["direction"] or DIRECTION.get(r["predicate"])
        q = {"comparator": r.pop("q_comparator"), "value": r.pop("q_value"), "unit": r.pop("q_unit")}
        r["quantity"] = q if q["comparator"] else None
    return rows


def _rank_key(claim: dict, population_ids: list[str]):
    specific = sum(1 for p in claim["populations"] if p["id"] in population_ids and p["id"] != "pop/adult")
    return (claim["evidence_level"], -specific, "" if claim["valid_from"] is None else _neg(claim["valid_from"]))


def _neg(iso_date: str) -> str:
    # Newer first inside a sort that is otherwise ascending.
    return "".join(chr(0x7F - ord(ch)) for ch in iso_date)


def _conflicts(claims: list[dict]) -> list[list[str]]:
    """Effect claims on the same subject->object whose directions disagree."""
    groups: dict[tuple, list[dict]] = {}
    for c in claims:
        if c["predicate"] in EFFECT_PREDICATES and c["object_id"]:
            groups.setdefault((c["subject_id"], c["object_id"]), []).append(c)
    found = []
    for members in groups.values():
        if any(a["direction"] != b["direction"] for a, b in combinations(members, 2)):
            found.append([c["id"] for c in members])
    return found


def package(ids: list[str], population_ids: list[str]) -> dict:
    claims = sorted(_hydrate(ids), key=lambda c: _rank_key(c, population_ids)) if ids else []
    conflicts = _conflicts(claims)
    for c in claims:
        c["conflict"] = any(c["id"] in g for g in conflicts)
    return {"claims": claims, "conflict": bool(conflicts), "conflicts": conflicts, "no_evidence": not claims}


# ---- the 10 tools -------------------------------------------------------------------------

def resolve_concepts(text: str, language: str = "zh") -> dict:
    query = LUCENE_SPECIAL.sub(r"\\\1", text).strip()
    rows = run_template("resolve_concepts", text=query) if query else []
    return {"candidates": rows, "language": language}


def get_metric_definition(metric_id: str, vendor: str | None = None) -> dict:
    rows = run_template("get_metric_definition", metric_id=metric_id)
    if not rows:
        return {"no_evidence": True}
    row = rows[0]
    row["vendor"] = vendor
    return {**row, "no_evidence": False}


def get_thresholds(metric_id: str, population_ids: list[str], as_of: str) -> dict:
    rows = run_template("get_thresholds", metric_id=metric_id, population_ids=population_ids, as_of=as_of)
    return package([r["claim_id"] for r in rows], population_ids)


def find_effects(factor_id: str, population_ids: list[str], as_of: str,
                 outcome_id: str | None = None, min_evidence_level: str = "EvidenceLevelC") -> dict:
    rows = run_template("find_effects", factor_id=factor_id, outcome_id=outcome_id, population_ids=population_ids,
                        as_of=as_of, min_evidence_level=min_evidence_level)
    return package([r["claim_id"] for r in rows], population_ids)


def find_factors(outcome_id: str, population_ids: list[str], as_of: str) -> dict:
    rows = run_template("find_factors", outcome_id=outcome_id, population_ids=population_ids, as_of=as_of)
    return package([r["claim_id"] for r in rows], population_ids)


def find_interventions(goal_id: str, population_ids: list[str], as_of: str,
                       exclude_ids: list[str] | None = None) -> dict:
    rows = run_template("find_interventions", goal_id=goal_id, population_ids=population_ids, as_of=as_of,
                        exclude_ids=exclude_ids or [])
    return package([r["claim_id"] for r in rows], population_ids)


def check_safety(intervention_id: str, population_ids: list[str], as_of: str,
                 state_ids: list[str] | None = None) -> dict:
    rows = run_template("check_safety", intervention_id=intervention_id, population_ids=population_ids, as_of=as_of)
    result = package([r["claim_id"] for r in rows], population_ids)
    # Claims about a state (e.g. symptoms) are always returned as conditional preconditions;
    # this marks the ones the person is currently in.
    for c in result["claims"]:
        c["state_active"] = c["object_id"] in (state_ids or [])
    return result


MAX_HOPS = 3  # the template's {1,3} bound


def explain_path(from_id: str, to_id: str, population_ids: list[str], as_of: str, max_hops: int = MAX_HOPS) -> dict:
    rows = run_template("explain_path", from_id=from_id, to_id=to_id, population_ids=population_ids, as_of=as_of)
    # The query returns the shortest chain, so a chain longer than max_hops means there is none that short.
    if rows and len(rows[0]["claim_ids"]) > max_hops:
        rows = []
    if not rows:
        return {"claims": [], "path": [], "conflict": False, "conflicts": [], "no_evidence": True}
    result = package(rows[0]["claim_ids"], population_ids)
    order = {cid: i for i, cid in enumerate(rows[0]["claim_ids"])}
    result["claims"].sort(key=lambda c: order[c["id"]])
    return {**result, "path": rows[0]["concepts"]}


def get_claim(claim_id: str) -> dict:
    """Full provenance, including superseded or retracted claims: nothing is ever hidden from this tool."""
    rows = _hydrate([claim_id])
    return {"claim": rows[0] if rows else None, "no_evidence": not rows}


def search_passages(query: str, k: int = 5, source_ids: list[str] | None = None) -> dict:
    text = LUCENE_SPECIAL.sub(r"\\\1", query).strip()
    rows = run_template("search_passages", text=text, k=k, source_ids=source_ids) if text else []
    return {"passages": rows, "no_evidence": not rows}


TOOLS = [resolve_concepts, get_metric_definition, get_thresholds, find_effects, find_factors,
         find_interventions, check_safety, explain_path, get_claim, search_passages]
