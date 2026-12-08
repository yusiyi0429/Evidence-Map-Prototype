"""Convert the YAML knowledge base to RDF for SHACL validation."""
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.namespace import PROV, RDF, SKOS, XSD

HKG = Namespace("https://example.org/hkg/schema#")
ID = Namespace("https://example.org/hkg/id/")
SCHEMA = Namespace("https://schema.org/")


class UnknownConcept(ValueError):
    pass


def to_graph(kb: dict) -> Graph:
    g = Graph()
    for prefix, ns in [("hkg", HKG), ("id", ID), ("schema", SCHEMA), ("skos", SKOS), ("prov", PROV)]:
        g.bind(prefix, ns)

    known = {c["id"] for c in kb["concepts"]}
    for c in kb["concepts"]:
        node = ID[c["id"]]
        g.add((node, RDF.type, HKG[c["type"]]))
        g.add((node, SKOS.prefLabel, Literal(c["pref_label"], lang="zh")))
        for alt in c.get("alt_labels", []):
            g.add((node, SKOS.altLabel, Literal(alt)))
        if c.get("broader"):
            g.add((node, SKOS.broader, ID[c["broader"]]))

    for s in kb["sources"]:
        g.add((ID[s["id"]], RDF.type, HKG.Source))

    def ref(concept_id: str, claim_id: str) -> URIRef:
        if concept_id not in known:
            raise UnknownConcept(f"{claim_id}: {concept_id!r} is not in claims/concepts.yaml")
        return ID[concept_id]

    for c in kb["claims"]:
        node = ID[c["id"]]
        g.add((node, RDF.type, HKG.Claim))
        g.add((node, HKG.subject, ref(c["subject"], c["id"])))
        g.add((node, HKG.predicate, HKG[c["predicate"]]))
        if "quantity" in c:
            q = BNode()
            g.add((q, RDF.type, HKG.Quantity))
            g.add((q, HKG.comparator, Literal(c["quantity"]["comparator"])))
            g.add((q, HKG.value, Literal(c["quantity"]["value"])))
            g.add((q, HKG.unit, Literal(c["quantity"]["unit"])))
            g.add((node, HKG.object, q))
        elif "object" in c:
            g.add((node, HKG.object, ref(c["object"], c["id"])))
        for pop in c["population"]:
            g.add((node, HKG.population, ref(pop, c["id"])))
        g.add((node, HKG.evidenceLevel, SCHEMA[c["evidence_level"]]))
        g.add((node, HKG.studyDesign, HKG[c["study_design"]]))
        g.add((node, PROV.wasDerivedFrom, ID[c["source"]]))
        g.add((node, HKG.validFrom, Literal(str(c["valid_from"]), datatype=XSD.date)))
        if c.get("valid_to"):
            g.add((node, HKG.validTo, Literal(str(c["valid_to"]), datatype=XSD.date)))
        recorded = c["recorded_at"]
        recorded = recorded.isoformat().replace("+00:00", "Z") if hasattr(recorded, "isoformat") else recorded
        g.add((node, HKG.recordedAt, Literal(recorded, datatype=XSD.dateTime)))
        if c.get("reviewed_by"):
            g.add((node, HKG.reviewedBy, Literal(c["reviewed_by"])))
        if c.get("superseded_by"):
            g.add((node, HKG.supersededBy, ID[c["superseded_by"]]))
    return g
