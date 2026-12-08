MATCH (f:Concept {id: $factor_id})<-[:SUBJECT]-(c:Claim)-[:OBJECT]->(o:Concept)
WHERE c.predicate IN ['increases', 'decreases', 'noClearEffect', 'associatedWith']
  AND ($outcome_id IS NULL OR o.id = $outcome_id)
  AND c.evidence_level <= $min_evidence_level
  AND c.retracted_at IS NULL
  AND c.valid_from <= date($as_of)
  AND (c.valid_to IS NULL OR c.valid_to > date($as_of))
  AND EXISTS { (c)-[:APPLIES_TO]->(p:Population) WHERE p.id IN $population_ids }
RETURN c.id AS claim_id;
