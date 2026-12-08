"""Each SHACL shape has passing and violating samples (plan: 8 synthetic cases as the starting point)."""
import copy

import pytest

from pipeline.kb import load_kb
from pipeline.to_rdf import UnknownConcept, to_graph
from pipeline.validate import validate

KB = load_kb()
BASE = {
    "id": "clm-9000", "subject": "behavior/caffeine-late", "predicate": "associatedWith",
    "object": "metric/sleep-onset-latency", "direction": "up", "population": ["pop/adult"],
    "condition_text": "t", "evidence_level": "EvidenceLevelC", "study_design": "Observational",
    "source": "src/tbd", "locator": "x", "paraphrase": "x", "valid_from": "2026-01-01",
    "recorded_at": "2026-12-08T10:00:00Z", "reviewed_by": "reviewer-1", "status": "candidate",
}


def conforms(**changes) -> bool:
    claim = {**copy.deepcopy(BASE), **changes}
    for key in [k for k, v in changes.items() if v is None]:
        del claim[key]
    ok, _ = validate(to_graph({**KB, "claims": [claim]}))
    return ok


def test_seed_claims_conform():
    assert validate(to_graph(KB))[0]


@pytest.mark.parametrize("changes", [
    {},
    {"predicate": "noClearEffect", "study_design": "RCT", "evidence_level": "EvidenceLevelA"},
    {"predicate": "increases", "study_design": "MetaAnalysisOfRCTs"},
    {"study_design": "MetaAnalysis"},              # meta-analysis that also pools non-randomised trials
])
def test_valid_claims_pass(changes):
    assert conforms(**changes)


@pytest.mark.parametrize("changes", [
    {"predicate": "increases"},                     # effect claim backed only by observational evidence
    {"predicate": "noClearEffect", "study_design": "MetaAnalysis"},  # causal claim from a mixed-design pool
    {"predicate": "relatedTo"},                     # predicate outside the closed list
    {"reviewed_by": None},                          # never reviewed
    {"evidence_level": "EvidenceLevelD"},
    {"population": []},
])
def test_invalid_claims_fail(changes):
    assert not conforms(**changes)


def test_unknown_concept_is_rejected_before_shacl():
    with pytest.raises(UnknownConcept):
        to_graph({**KB, "claims": [{**BASE, "object": "metric/blood-glucose"}]})
