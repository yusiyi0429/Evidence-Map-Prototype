// Full provenance view of claims by id. Every tool that returns claims goes through this.
UNWIND $ids AS cid
MATCH (c:Claim {id: cid})-[:SUBJECT]->(s:Concept)
MATCH (c)-[:DERIVED_FROM]->(src:Source)
OPTIONAL MATCH (c)-[:OBJECT]->(o)
OPTIONAL MATCH (c)-[:SUPPORTED_BY]->(p:Passage)
OPTIONAL MATCH (c)-[:SUPERSEDED_BY]->(n:Claim)
RETURN c.id AS id, c.predicate AS predicate, c.direction AS direction,
       s.id AS subject_id, s.pref_label AS subject_label, o.id AS object_id, o.pref_label AS object_label,
       c.q_comparator AS q_comparator, c.q_value AS q_value, c.q_unit AS q_unit,
       [(c)-[:APPLIES_TO]->(pp:Population) | {id: pp.id, label: pp.pref_label}] AS populations,
       c.condition_text AS condition, p.text AS paraphrase, p.locator AS locator,
       c.evidence_level AS evidence_level, c.study_design AS study_design,
       toString(c.valid_from) AS valid_from, toString(c.valid_to) AS valid_to,
       toString(c.retracted_at) AS retracted_at, c.status AS status, c.reviewed_by AS reviewed_by,
       src.id AS source_id, src.citation AS source, src.url AS url, n.id AS superseded_by;
