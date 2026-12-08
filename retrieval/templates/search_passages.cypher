MATCH (p:Passage)
  SEARCH p IN (
    FULLTEXT INDEX passageText
    FOR $text
    LIMIT 20
  )
  SCORE AS score
MATCH (p)-[:PART_OF]->(s:Source)
WHERE $source_ids IS NULL OR s.id IN $source_ids
MATCH (c:Claim)-[:SUPPORTED_BY]->(p)
RETURN p.id AS passage_id, p.text AS text, p.locator AS locator, s.citation AS source, c.id AS claim_id, score
ORDER BY score DESC
LIMIT $k;
