"""SHACL-validate a claims graph against schema/shapes.ttl with schema/tbox.ttl as the ontology."""
from pyshacl import validate as shacl_validate
from rdflib import Graph

from pipeline.kb import ROOT


def validate(data: Graph) -> tuple[bool, str]:
    shapes = Graph().parse(ROOT / "schema/shapes.ttl")
    tbox = Graph().parse(ROOT / "schema/tbox.ttl")
    conforms, _, text = shacl_validate(data, shacl_graph=shapes, ont_graph=tbox, inference="rdfs")
    return conforms, text
