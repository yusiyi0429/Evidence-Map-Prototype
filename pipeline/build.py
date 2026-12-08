"""YAML -> RDF -> SHACL -> Neo4j. Exit 0 when the claims conform and are loaded, 1 on any violation."""
import sys

from pipeline.kb import ROOT, load_kb
from pipeline.to_rdf import UnknownConcept, to_graph
from pipeline.validate import validate


def main() -> int:
    kb = load_kb()
    try:
        graph = to_graph(kb)
    except UnknownConcept as err:
        print(f"normalization failed: {err}")
        return 1
    (ROOT / "build").mkdir(exist_ok=True)
    graph.serialize(ROOT / "build/claims.ttl", format="turtle")
    conforms, report = validate(graph)
    if not conforms:
        print(report)
        return 1
    print(f"SHACL: {len(kb['claims'])} claims conform")
    if "--no-load" in sys.argv:
        return 0
    from pipeline.load_neo4j import load
    print("Neo4j:", load(kb))
    return 0


if __name__ == "__main__":
    sys.exit(main())
