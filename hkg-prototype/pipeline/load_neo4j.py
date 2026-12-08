"""Project the validated YAML knowledge base into Neo4j. Neo4j is disposable: this wipes and rebuilds it."""
from retrieval.store import session

SCHEMA = [
    "CREATE CONSTRAINT claim_id IF NOT EXISTS FOR (n:Claim) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT concept_id IF NOT EXISTS FOR (n:Concept) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT source_id IF NOT EXISTS FOR (n:Source) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT population_id IF NOT EXISTS FOR (n:Population) REQUIRE n.id IS UNIQUE",
    # cjk = bigram analyzer, so Chinese phrases match without a segmenter.
    "CREATE FULLTEXT INDEX conceptLabels IF NOT EXISTS FOR (n:Concept) ON EACH [n.label_text] "
    "OPTIONS { indexConfig: { `fulltext.analyzer`: 'cjk' } }",
    "CREATE FULLTEXT INDEX passageText IF NOT EXISTS FOR (n:Passage) ON EACH [n.text] "
    "OPTIONS { indexConfig: { `fulltext.analyzer`: 'cjk' } }",
]


def load(kb: dict) -> dict:
    concepts = [c for c in kb["concepts"] if c["type"] != "Population"]
    populations = [c for c in kb["concepts"] if c["type"] == "Population"]
    claims = [
        {**c,
         "object": c.get("object"),
         "direction": c.get("direction"),
         "quantity": c.get("quantity") or {},
         "valid_from": str(c["valid_from"]),
         "valid_to": str(c["valid_to"]) if c.get("valid_to") else None,
         "recorded_at": str(c["recorded_at"]).replace(" ", "T"),
         "superseded_by": c.get("superseded_by")}
        for c in kb["claims"]
    ]
    with session() as s:
        s.run("MATCH (n) DETACH DELETE n").consume()
        for stmt in SCHEMA:
            s.run(stmt).consume()
        s.run("""
            UNWIND $rows AS r
            MERGE (n:Concept {id: r.id})
            SET n.pref_label = r.pref_label, n.kind = r.type,
                n.label_text = r.pref_label + ' ' + reduce(acc = '', a IN coalesce(r.alt_labels, []) | acc + ' ' + a),
                n.definition = r.definition, n.definition_source = r.definition_source, n.vendor_notes = r.vendor_notes
            SET n:$(r.type)
        """, rows=concepts).consume()
        s.run("UNWIND $rows AS r MERGE (p:Population {id: r.id}) SET p.pref_label = r.pref_label",
              rows=populations).consume()
        s.run("""
            UNWIND $rows AS r WITH r WHERE r.broader IS NOT NULL
            MATCH (a {id: r.id}), (b {id: r.broader}) MERGE (a)-[:BROADER]->(b)
        """, rows=kb["concepts"]).consume()
        s.run("""
            UNWIND $rows AS r
            MERGE (s:Source {id: r.id})
            SET s.citation = r.citation, s.url = r.url, s.license_note = r.license_note, s.source_type = r.type
        """, rows=kb["sources"]).consume()
        s.run("""
            UNWIND $rows AS r
            MERGE (c:Claim {id: r.id})
            SET c.predicate = r.predicate, c.direction = r.direction, c.condition_text = r.condition_text,
                c.evidence_level = r.evidence_level, c.study_design = r.study_design,
                c.valid_from = date(r.valid_from), c.valid_to = CASE WHEN r.valid_to IS NULL THEN null ELSE date(r.valid_to) END,
                c.recorded_at = datetime(r.recorded_at), c.retracted_at = null,
                c.status = r.status, c.reviewed_by = r.reviewed_by,
                c.q_comparator = r.quantity.comparator, c.q_value = r.quantity.value, c.q_unit = r.quantity.unit
            WITH c, r
            MATCH (subj:Concept {id: r.subject}), (src:Source {id: r.source})
            MERGE (c)-[:SUBJECT]->(subj)
            MERGE (c)-[:DERIVED_FROM]->(src)
            MERGE (p:Passage {id: 'psg-' + r.id})
            SET p.text = r.paraphrase, p.locator = r.locator
            MERGE (c)-[:SUPPORTED_BY]->(p)
            MERGE (p)-[:PART_OF]->(src)
            WITH c, r
            UNWIND r.population AS pop_id
            MATCH (pop:Population {id: pop_id})
            MERGE (c)-[:APPLIES_TO]->(pop)
        """, rows=claims).consume()
        s.run("""
            UNWIND $rows AS r WITH r WHERE r.object IS NOT NULL
            MATCH (c:Claim {id: r.id}), (o {id: r.object}) WHERE o:Concept OR o:Population
            MERGE (c)-[:OBJECT]->(o)
        """, rows=claims).consume()
        s.run("""
            UNWIND $rows AS r WITH r WHERE r.superseded_by IS NOT NULL
            MATCH (a:Claim {id: r.id}), (b:Claim {id: r.superseded_by}) MERGE (a)-[:SUPERSEDED_BY]->(b)
        """, rows=claims).consume()
        s.run("CALL db.awaitIndexes(60)").consume()
        counts = s.run("MATCH (n) UNWIND labels(n) AS l RETURN l, count(*) AS n ORDER BY l").data()
    return {r["l"]: r["n"] for r in counts}
