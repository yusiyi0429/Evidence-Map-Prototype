"""MCP server exposing the 10 evidence tools. Run: uv run python -m mcp_server.server (stdio)."""
import json
from typing import Annotated, Literal

from pydantic import Field

from mcp.server import MCPServer
from retrieval import tools

mcp = MCPServer("health-evidence-graph")

Pops = Annotated[list[str], Field(description="Population tag ids of the person, e.g. ['pop/adult'].")]
AsOf = Annotated[str, Field(description="ISO date; only claims valid on this date are returned.")]
ConceptId = Annotated[str, Field(description="Concept id from resolve_concepts, e.g. 'metric/hrv-nightly'.")]
Level = Literal["EvidenceLevelA", "EvidenceLevelB", "EvidenceLevelC"]


def _json(result: dict) -> str:
    return json.dumps(result, ensure_ascii=False)


@mcp.tool()
def resolve_concepts(text: Annotated[str, Field(description="User wording to link to vocabulary concepts.")],
                     language: str = "zh") -> str:
    """Link free text to vocabulary concepts. Returns candidates with full-text scores."""
    return _json(tools.resolve_concepts(text, language))


@mcp.tool()
def get_metric_definition(metric_id: ConceptId, vendor: str | None = None) -> str:
    """Standard definition of a metric and known differences between vendors."""
    return _json(tools.get_metric_definition(metric_id, vendor))


@mcp.tool()
def get_thresholds(metric_id: ConceptId, population_ids: Pops, as_of: AsOf) -> str:
    """Threshold claims (comparator, value, unit) for a metric and population."""
    return _json(tools.get_thresholds(metric_id, population_ids, as_of))


@mcp.tool()
def find_effects(factor_id: ConceptId, population_ids: Pops, as_of: AsOf,
                 outcome_id: ConceptId | None = None, min_evidence_level: Level = "EvidenceLevelC") -> str:
    """Effect and association claims of a factor, optionally on one outcome. Conflicting claims are flagged."""
    return _json(tools.find_effects(factor_id, population_ids, as_of, outcome_id, min_evidence_level))


@mcp.tool()
def find_factors(outcome_id: ConceptId, population_ids: Pops, as_of: AsOf) -> str:
    """Claims about factors that affect an outcome metric."""
    return _json(tools.find_factors(outcome_id, population_ids, as_of))


@mcp.tool()
def find_interventions(goal_id: ConceptId, population_ids: Pops, as_of: AsOf,
                       exclude_ids: list[str] | None = None) -> str:
    """Recommendation claims for a goal, excluding the given intervention ids."""
    return _json(tools.find_interventions(goal_id, population_ids, as_of, exclude_ids))


@mcp.tool()
def check_safety(intervention_id: ConceptId, population_ids: Pops, as_of: AsOf,
                 state_ids: list[str] | None = None) -> str:
    """Clearance and contraindication claims for an intervention. Put these before any advice."""
    return _json(tools.check_safety(intervention_id, population_ids, as_of, state_ids))


@mcp.tool()
def explain_path(from_id: ConceptId, to_id: ConceptId, population_ids: Pops, as_of: AsOf,
                 max_hops: Annotated[int, Field(ge=1, le=tools.MAX_HOPS)] = tools.MAX_HOPS) -> str:
    """The shortest chain of valid claims, applicable to the populations, connecting two concepts."""
    return _json(tools.explain_path(from_id, to_id, population_ids, as_of, max_hops))


@mcp.tool()
def get_claim(claim_id: Annotated[str, Field(description="Claim id, e.g. 'clm-0001'.")]) -> str:
    """Full provenance of one claim, including superseded or retracted ones."""
    return _json(tools.get_claim(claim_id))


@mcp.tool()
def search_passages(query: str, k: Annotated[int, Field(ge=1, le=20)] = 5,
                    source_ids: list[str] | None = None) -> str:
    """Full-text search over stored paraphrases of source passages."""
    return _json(tools.search_passages(query, k, source_ids))


if __name__ == "__main__":
    mcp.run()
