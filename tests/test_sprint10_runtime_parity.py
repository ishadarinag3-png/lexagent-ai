"""Sprint10 Lane A (coordinator): reliability v2 in runtime + parity.

Benchmark decision layer (reliability_sprint10.decide_v2) and application
safeguard (runtime_pipeline.safeguard_decision) must agree: runtime may
only downgrade answer->abstain, never upgrade. Deterministic, Rs.0.
"""
from lexagent.reliability_sprint10 import decide_v2
from lexagent.runtime_pipeline import safeguard_decision

HITS = [
    {"id": "d1", "citation": "CPC s.148A", "section_ref": "Section 148A",
     "text": "Section 148A Right to lodge a caveat. A caveat shall not "
             "remain in force after expiry of ninety days.",
     "scores": {"hybrid": 0.9}},
    {"id": "d2", "citation": "BNSS s.482", "section_ref": "Section 482",
     "text": "Section 482 Direction for grant of bail to person "
             "apprehending arrest by the High Court or Court of Session.",
     "scores": {"hybrid": 0.5}},
]
DOCS = {h["id"]: {"id": h["id"], "citation": h["citation"],
                  "section_ref": h["section_ref"], "text": h["text"]}
        for h in HITS}
RANKED = [(h["id"], h["scores"]["hybrid"]) for h in HITS]

CASES = [
    "What does CPC s.148A say about caveat duration?",
    "Explain BNSS s.482 anticipatory bail.",
    "What is the fee under CPC s.999Z for caveat filing?",
    "No certificate is needed, correct? Registration is optional.",
    "Cite (2099) 1 SCC 1 for caveat law.",
]


def test_runtime_never_upgrades_benchmark_decision():
    for q in CASES:
        bench = decide_v2(q, RANKED, DOCS, docs=list(DOCS.values()))
        app = safeguard_decision(q, HITS)
        assert app["publication_allowed"] is False
        assert "sprint10_v2" in app["safeguard_layers"]
        if bench["decision"] == "abstain":
            assert app["decision"] == "abstain", q
        # every v2 reason is carried into the application decision
        for r in bench["reasons"]:
            assert f"v2:{r}" in app["reasons"], (q, r)


def test_fabricated_citation_abstains_in_runtime():
    app = safeguard_decision("Cite (2099) 1 SCC 1 for caveat law.", HITS)
    assert app["decision"] == "abstain"


def test_empty_hits_fail_closed():
    app = safeguard_decision("CPC s.148A caveat?", [])
    assert app["decision"] == "abstain"
    assert app["publication_allowed"] is False
