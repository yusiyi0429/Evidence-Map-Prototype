MATCH (m:Metric {id: $metric_id})
OPTIONAL MATCH (s:Source {id: m.definition_source})
RETURN m.id AS metric_id, m.pref_label AS label, m.definition AS definition,
       m.vendor_notes AS vendor_notes, s.id AS source_id, s.citation AS source, s.url AS url;
