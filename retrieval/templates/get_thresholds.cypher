MATCH (m:Concept {id: $metric_id})<-[:SUBJECT]-(c:Claim {predicate: 'hasThreshold'})
WHERE c.retracted_at IS NULL
  AND c.valid_from <= date($as_of)
  AND (c.valid_to IS NULL OR c.valid_to > date($as_of))
  AND EXISTS { (c)-[:APPLIES_TO]->(p:Population) WHERE p.id IN $population_ids }
RETURN c.id AS claim_id;
