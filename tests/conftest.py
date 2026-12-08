import pytest

from pipeline.build import main as build


@pytest.fixture(scope="session")
def graph():
    """Rebuild Neo4j from the seed YAML; skip graph tests when Neo4j is not running."""
    try:
        from retrieval.store import session
        with session() as s:
            s.run("RETURN 1").consume()
    except Exception as err:  # noqa: BLE001 - any connection failure means "no local Neo4j"
        pytest.skip(f"Neo4j not reachable: {err}")
    assert build() == 0
