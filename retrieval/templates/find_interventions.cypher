MATCH (g:Concept {id: $goal_id})<-[:OBJECT]-(c:Claim {predicate: 'recommendedFor'})-[:SUBJECT]->(i:Intervention)
WHERE NOT i.id IN $exclude_ids
  AND c.retracted_at IS NULL
  AND c.valid_from <= date($as_of)
  AND (c.valid_to IS NULL OR c.valid_to > date($as_of))
  AND EXISTS { (c)-[:APPLIES_TO]->(p:Population) WHERE p.id IN $population_ids }
RETURN c.id AS claim_id, i.id AS intervention_id;
