// Entity linking, full-text leg. $text is a Lucene query string escaped by the caller.
MATCH (n:Concept)
  SEARCH n IN (
    FULLTEXT INDEX conceptLabels
    FOR $text
    LIMIT 8
  )
  SCORE AS score
RETURN n.id AS concept_id, n.pref_label AS label, n.kind AS kind, score;
