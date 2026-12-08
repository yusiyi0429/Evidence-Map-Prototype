// Shortest chain of currently valid claims that apply to the person's populations, linking two concepts, at most
// 3 claim hops (concept-claim-concept each).
// SHORTEST with the validity check inside the quantified pattern prunes invalid claims while expanding; the old
// shortestPath(*..8) + length() filter fell back to exhaustive search (eval/latency.py: p95 ~100 ms -> ~4 ms on
// 50k synthetic claims, same hops on 300/300 pairs). Cypher cannot parameterise the {1,3} bound; tools.py applies
// a smaller max_hops after the query.
MATCH (a:Concept {id: $from_id}), (b:Concept {id: $to_id})
MATCH p = SHORTEST 1 (a) ((:Concept)-[:SUBJECT|OBJECT]-(c:Claim)-[:SUBJECT|OBJECT]-(:Concept)
          WHERE c.retracted_at IS NULL AND c.valid_from <= date($as_of)
            AND (c.valid_to IS NULL OR c.valid_to > date($as_of))
            AND EXISTS { (c)-[:APPLIES_TO]->(pop:Population) WHERE pop.id IN $population_ids }){1,3} (b)
RETURN [n IN nodes(p) WHERE n:Claim | n.id] AS claim_ids,
       [n IN nodes(p) WHERE n:Concept | n.pref_label] AS concepts;
