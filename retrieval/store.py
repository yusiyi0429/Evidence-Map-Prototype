"""Neo4j access: one driver, Cypher templates loaded by name from retrieval/templates/."""
import os
from contextlib import contextmanager
from pathlib import Path

from neo4j import GraphDatabase

from pipeline.kb import load_env

TEMPLATES = Path(__file__).parent / "templates"
_driver = None


def driver():
    global _driver
    if _driver is None:
        load_env()
        _driver = GraphDatabase.driver(
            os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687"),
            auth=(os.environ.get("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"]),
            # retracted_at is usually unset, which makes Neo4j warn on every query.
            notifications_min_severity="OFF",
        )
    return _driver


@contextmanager
def session():
    with driver().session() as s:
        yield s


def run_template(name: str, **params) -> list[dict]:
    query = (TEMPLATES / f"{name}.cypher").read_text()
    with session() as s:
        return s.run(query, params).data()
