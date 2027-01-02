from lexagent.reasoning_safeguard import safeguard_with_reasoning
from lexagent.runtime_pipeline import safeguard_decision

HITS = [{"id": "auth_cpc_148a_1", "citation": "CPC s.148A(1)",
         "section_ref": "CPC 148A",
         "text": "Where a person expects an application in a civil "
                 "proceeding, he may lodge a caveat, provided that notice "
                 "is served on the applicant.",
         "scores": {"hybrid": 0.9}}]


def test_flag_off_identical_to_base():
    q = "CPC s.148A caveat right?"
    base = safeguard_decision(q, HITS)
    off = safeguard_with_reasoning(q, HITS, enabled=False)
    assert off["decision"] == base["decision"]
    assert off["reasons"] == base["reasons"]


def test_never_upgrades_abstain():
    q = "What is the Punjab court fee for this plaint?"
    out = safeguard_with_reasoning(q, [], enabled=True)
    assert out["decision"] == "abstain"
    assert out["publication_allowed"] is False
    assert out["reasoning_layer"]["verified"] is False


def test_fabricated_citation_downgrades():
    q = "As held in 2099 INSC 9999, caveat is always automatic without exception."
    out = safeguard_with_reasoning(q, HITS, enabled=True)
    assert out["decision"] == "abstain"
    assert any("reasoning:" in r for r in out["reasons"])


def test_contradictory_evidence_downgrades():
    hits = [
        {"id": "a", "citation": "X s.1", "section_ref": "X 1",
         "text": "The caveat shall remain in force for ninety days.",
         "scores": {"hybrid": 0.9}},
        {"id": "b", "citation": "X s.1", "section_ref": "X 1",
         "text": "The caveat shall not remain in force for thirty days.",
         "scores": {"hybrid": 0.8}},
    ]
    out = safeguard_with_reasoning("How long does a caveat remain in force?", hits, enabled=True)
    assert out["decision"] == "abstain"
    assert any("contradiction" in r for r in out["reasons"])


def test_plain_question_not_flagged_for_proviso():
    out = safeguard_with_reasoning("What does CPC s.148A caveat require?", HITS, enabled=True)
    assert "reasoning:missing_proviso_or_exception" not in out["reasons"]


def test_default_disabled():
    q = "CPC s.148A caveat right?"
    assert safeguard_with_reasoning(q, HITS)["reasoning_layer"]["enabled"] is False
