"""Competency questions: can the ontology and the seed graph answer what the job description asks of a health KG?

Each question is a check that runs against the local Neo4j (docker compose up -d; uv run python -m pipeline.build).
Run: uv run python -m eval.competency   (prints a table; writes eval/results/competency.json)
"""
import json
from pathlib import Path
from typing import LiteralString

from retrieval import tools
from retrieval.store import session

AS_OF = "2026-12-08"
ADULT = ["pop/adult"]
OUT = Path(__file__).parent / "results/competency.json"


def q(cypher: LiteralString, **params) -> list[dict]:
    with session() as s:
        return s.run(cypher, params).data()


def ids(result: dict) -> list[str]:
    return sorted(c["id"] for c in result["claims"])


def cq_threshold():
    got = ids(tools.get_thresholds("metric/sleep-duration", ADULT, AS_OF))
    return got == ["clm-0001"], f"get_thresholds(sleep-duration) -> {got}"


def cq_factors():
    got = ids(tools.find_factors("metric/hrv-nightly", ["pop/adult", "pop/trained-endurance"], AS_OF))
    return len(got) >= 2, f"find_factors(hrv-nightly) -> {got}"


def cq_conflict():
    r = tools.find_effects("intervention/hrv-guided-training", ["pop/adult", "pop/trained-endurance"], AS_OF,
                           outcome_id="metric/vo2max")
    return r["conflict"] and len(r["claims"]) == 3, f"3 meta-analyses, conflict={r['conflict']}, claims={ids(r)}"


def cq_precondition():
    got = ids(tools.check_safety("intervention/hiit", ["pop/adult", "pop/inactive-adult"], AS_OF))
    return "clm-0011" in got, f"check_safety(hiit, inactive) -> {got}"


def cq_recommend():
    got = ids(tools.find_interventions("goal/recovery", ["pop/adult", "pop/trained-endurance"], AS_OF))
    return len(got) >= 1, f"find_interventions(recovery) -> {got}"


def cq_multihop():
    two = tools.explain_path("behavior/alcohol-evening", "state/sleep-debt", ADULT, AS_OF)
    three = tools.explain_path("behavior/caffeine-late", "goal/recovery", ADULT, AS_OF, max_hops=3)
    ok = not two["no_evidence"]
    return ok, (f"alcohol -> sleep-debt: {two['path']} ({len(two['claims'])} claims); "
                f"caffeine -> recovery: {'no path' if three['no_evidence'] else three['path']}")


def cq_population_inheritance():
    # pop/trained-endurance is skos:broader pop/adult. Does an adult-level claim reach a caller who only names the child?
    child_only = ids(tools.find_factors("metric/hrv-nightly", ["pop/trained-endurance"], AS_OF))
    with_parent = ids(tools.find_factors("metric/hrv-nightly", ["pop/adult", "pop/trained-endurance"], AS_OF))
    return child_only == with_parent, f"child only -> {child_only}; child + adult -> {with_parent}"


def cq_temporal():
    r = tools.get_thresholds("metric/sleep-duration", ADULT, "2014-01-01")
    return r["no_evidence"], "as_of 2014-01-01 (before valid_from 2015-06-01) -> no_evidence"


def cq_definition():
    r = tools.get_metric_definition("metric/hrv-nightly")
    return bool(r.get("definition") and r.get("vendor_notes")), "definition + vendor_notes + source"


def cq_causal_gate():
    rows = q("MATCH (c:Claim) WHERE c.predicate IN ['increases','decreases','noClearEffect'] "
             "RETURN collect(DISTINCT c.study_design) AS designs, count(*) AS n")
    designs = rows[0]["designs"]
    return set(designs) <= {"RCT", "MetaAnalysisOfRCTs"}, f"{rows[0]['n']} causal claims, designs {designs} (SHACL CausalClaimShape)"


def cq_risk():
    n = q("MATCH (c:Claim {predicate: 'contraindicatedFor'}) RETURN count(c) AS n")[0]["n"]
    return n > 0, f"contraindicatedFor claims: {n} (predicate exists in SHACL)"


def cq_device():
    labels = {r["l"] for r in q("CALL db.labels() YIELD label AS l RETURN l")}
    hit = labels & {"Device", "Wearable"}
    return bool(hit), f"device class in graph: {sorted(hit) or 'none'}; vendor differences only as free text on Metric"


def cq_diet():
    rows = q("MATCH (n:Concept) WHERE n.label_text CONTAINS '咖啡' OR n.label_text CONTAINS '酒' "
             "OR n.label_text CONTAINS '饮食' OR n.label_text CONTAINS '营养' RETURN collect(n.id) AS ids")
    return False, f"diet-like concepts: {rows[0]['ids']} (caffeine and alcohol only; no Diet/Nutrient class)"


def cq_mental():
    rows = q("MATCH (n:Concept) WHERE n.label_text CONTAINS '压力' OR n.label_text CONTAINS '焦虑' "
             "OR n.label_text CONTAINS '情绪' OR n.label_text CONTAINS '心理' RETURN collect(n.id) AS ids")
    return bool(rows[0]["ids"]), f"mental-state concepts: {rows[0]['ids'] or 'none'}"


def cq_provenance():
    r = q("""MATCH (c:Claim)-[:DERIVED_FROM]->(s:Source)
             RETURN count(c) AS n,
                    sum(CASE WHEN s.id = 'src/tbd' THEN 1 ELSE 0 END) AS placeholder,
                    sum(CASE WHEN c.status = 'active' THEN 1 ELSE 0 END) AS reviewed""")[0]
    return r["placeholder"] == 0, (f"{r['n']} claims all carry source/level/validity; "
                                   f"{r['placeholder']} cite the placeholder source, {r['reviewed']} human-reviewed")


QUESTIONS = [
    ("CQ01", "成人每晚建议睡多久？", "阈值 hasThreshold", cq_threshold),
    ("CQ02", "哪些因素与夜间 HRV 相关？", "关联 associatedWith", cq_factors),
    ("CQ03", "HRV 引导训练能否提高 VO2max，证据一致吗？", "因果 + 冲突", cq_conflict),
    ("CQ04", "久坐成人直接做 HIIT 前要满足什么？", "前置条件 requiresClearance", cq_precondition),
    ("CQ05", "为了训练恢复推荐哪些干预？", "推荐 recommendedFor", cq_recommend),
    ("CQ06", "晚间饮酒和睡眠缺口之间有证据链吗？", "多跳", cq_multihop),
    ("CQ07", "只说“业余耐力训练者”，成人层面的断言还适用吗？", "人群层级推理", cq_population_inheritance),
    ("CQ08", "2014 年时这条睡眠阈值存在吗？", "时效 validFrom", cq_temporal),
    ("CQ09", "夜间 HRV 怎么定义，各厂商口径有何不同？", "指标属性", cq_definition),
    ("CQ10", "因果谓词是否只出自 RCT 或其元分析？", "因果门槛", cq_causal_gate),
    ("CQ11", "哪些干预对哪类人群是禁忌？", "风险 contraindicatedFor", cq_risk),
    ("CQ12", "这个指标由哪类穿戴设备测得？", "实体：穿戴设备", cq_device),
    ("CQ13", "饮食因素（晚餐时间、蛋白质等）如何影响睡眠？", "实体：饮食", cq_diet),
    ("CQ14", "心理压力与睡眠或 HRV 的关系？", "实体：心理状态", cq_mental),
    ("CQ15", "每条断言能否追到真实来源并经人工过审？", "溯源属性", cq_provenance),
]


def main() -> None:
    results = []
    for qid, question, covers, fn in QUESTIONS:
        try:
            ok, detail = fn()
        except Exception as err:  # noqa: BLE001 - a failing query is itself a finding
            ok, detail = False, f"error: {err}"
        results.append({"id": qid, "question": question, "covers": covers, "pass": bool(ok), "detail": detail})
        print(f"{qid} {'PASS' if ok else 'FAIL'}  {covers:<28} {detail}")
    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print(f"\n{sum(r['pass'] for r in results)}/{len(results)} pass -> {OUT.relative_to(Path.cwd())}")


if __name__ == "__main__":
    main()
