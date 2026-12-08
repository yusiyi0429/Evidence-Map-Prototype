// Template: check_safety. Claims about the person's populations, plus claims whose object is one of their states.
MATCH (i:Concept {id: $intervention_id})<-[:SUBJECT]-(c:Claim)-[:OBJECT]->(o)
WHERE c.predicate IN ['requiresClearance', 'contraindicatedFor']
  AND c.retracted_at IS NULL
  AND c.valid_from <= date($as_of)
  AND (c.valid_to IS NULL OR c.valid_to > date($as_of))
  AND EXISTS { (c)-[:APPLIES_TO]->(p:Population) WHERE p.id IN $population_ids }
  AND (o:Population AND o.id IN $population_ids OR o:State)
RETURN c.id AS claim_id, o.id AS object_id;
