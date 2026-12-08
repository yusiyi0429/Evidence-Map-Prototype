"""Query templates on the seed graph (Neo4j must be running: docker compose up -d)."""
import anyio

from retrieval import tools

AS_OF = "2026-12-08"
ADULT = ["pop/adult"]


def ids(result):
    return {c["id"] for c in result["claims"]}


def test_threshold_and_validity_window(graph):
    assert ids(tools.get_thresholds("metric/sleep-duration", ADULT, AS_OF)) == {"clm-0001"}
    # clm-0001 is valid from 2015-06-01, so it does not exist yet in 2014
    assert tools.get_thresholds("metric/sleep-duration", ADULT, "2014-01-01")["no_evidence"]


def test_conflicting_meta_analyses_come_back_together(graph):
    runner = ["pop/adult", "pop/trained-endurance"]
    result = tools.find_effects("intervention/hrv-guided-training", runner, AS_OF, outcome_id="metric/vo2max")
    assert result["conflict"]
    assert set(result["conflicts"][0]) == {"clm-0003", "clm-0004", "clm-0005"}


def test_athlete_only_effect_skips_novices(graph):
    # clm-0003 (Granero 2020) pooled trials of trained endurance athletes only
    novice = ["pop/adult", "pop/inactive-adult"]
    result = tools.find_effects("intervention/hrv-guided-training", novice, AS_OF, outcome_id="metric/vo2max")
    assert "clm-0003" not in ids(result)


def test_safety_depends_on_population(graph):
    novice = ids(tools.check_safety("intervention/hiit", ["pop/adult", "pop/inactive-adult"], AS_OF))
    runner = ids(tools.check_safety("intervention/hiit", ["pop/adult", "pop/trained-endurance"], AS_OF))
    assert novice == {"clm-0010", "clm-0011"} and runner == {"clm-0010"}


def test_explain_path_chains_claims(graph):
    runner = ["pop/adult", "pop/trained-endurance"]
    result = tools.explain_path("state/sleep-debt", "state/load-increase", runner, AS_OF)
    assert [c["id"] for c in result["claims"]] == ["clm-0020", "clm-0021"]


def test_explain_path_skips_claims_for_other_populations(graph):
    # clm-0021 applies only to trained athletes, so a novice gets no chain through it
    novice = ["pop/adult", "pop/inactive-adult"]
    result = tools.explain_path("state/sleep-debt", "state/load-increase", novice, AS_OF)
    assert "clm-0021" not in ids(result)


def test_entity_linking_and_passages(graph):
    linked = [c["concept_id"] for c in tools.resolve_concepts("能不能直接练高强度间歇")["candidates"]]
    assert linked[0] == "intervention/hiit"
    assert tools.search_passages("咖啡因")["passages"][0]["claim_id"] in {"clm-0030", "clm-0031"}


def test_mcp_server_lists_and_calls_all_tools(graph):
    from mcp import Client

    from mcp_server.server import mcp

    async def run():
        async with Client(mcp) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            out = await client.call_tool("get_claim", {"claim_id": "clm-0001"})
            return names, out.content[0].text

    names, text = anyio.run(run)
    assert names == {fn.__name__ for fn in tools.TOOLS}
    assert '"id": "clm-0001"' in text
