"""Sprint 04 Lane D: review packages, agent blockers, Chief DAG proposal.

Deterministic file checks only: no live API call, no credential, ₹0.
Live-LLM 0/21, Gate 0 OPEN, publication_allowed=false throughout.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACK = json.loads((ROOT / "data/review/blind_pack_sprint04.json").read_text(encoding="utf-8"))
KEYS = json.loads((ROOT / "data/review/blind_keys_sprint04.json").read_text(encoding="utf-8"))
COUNSEL = (ROOT / "docs/review-packages/COUNSEL-GATE0-PACKAGE-SPRINT04.md").read_text(encoding="utf-8")
BLIND_DOC = (ROOT / "docs/review-packages/BLIND-REVIEW-PACK-SPRINT04.md").read_text(encoding="utf-8")
BLOCKERS = (ROOT / "docs/AGENT-LIVE-BLOCKERS-SPRINT04.md").read_text(encoding="utf-8")
PROPOSAL = (ROOT / "docs/CHIEF-APPROVAL-MAPPING-PROPOSAL-SPRINT04.md").read_text(encoding="utf-8")

FORBIDDEN_PACK_KEYS = {
    "category", "provenance", "relevance", "verification_status",
    "adjudication", "adjudication_sprint03", "known_flag",
    "source_ledger_entries", "draft_correction", "human_reviewed",
}


def _all_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _all_keys(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _all_keys(v)


def test_blind_pack_counts_and_human_review_zero():
    assert len(PACK["queries"]) == 162
    assert len(PACK["claims"]) == 100
    assert PACK["human_review"] == {"queries": "0/162", "claims": "0/100"}
    assert KEYS["human_review"] == {"queries": "0/162", "claims": "0/100"}
    assert "0/162" in BLIND_DOC and "0/100" in BLIND_DOC
    assert len({q["id"] for q in PACK["queries"]}) == 162
    assert len({c["claim_id"] for c in PACK["claims"]}) == 100


def test_answer_keys_separated_from_pack():
    assert PACK["answer_keys_in_this_file"] is False
    assert not (FORBIDDEN_PACK_KEYS & set(_all_keys(PACK["queries"])))
    assert not (FORBIDDEN_PACK_KEYS & set(_all_keys(PACK["claims"])))
    for q in PACK["queries"]:
        assert set(q) == {"id", "lang", "query", "reviewer"}
        assert q["reviewer"] == {
            "expected_behavior": None, "relevant_doc_ids": [],
            "confidence": None, "notes": "",
        }
    for c in PACK["claims"]:
        assert c["reviewer"]["verdict"] is None
        assert c["reviewer"]["primary_evidence_citation"] == ""
    # Keys hold exactly the pack's ids, with the labels the pack withholds.
    assert set(KEYS["queries"]) == {q["id"] for q in PACK["queries"]}
    assert set(KEYS["claims"]) == {c["claim_id"] for c in PACK["claims"]}
    assert all("expected_behavior" in v and "relevance" in v
               for v in KEYS["queries"].values())
    assert all("adjudication_sprint03" in v for v in KEYS["claims"].values())
    assert "NOT human ground truth" in KEYS["warning"]


def test_pack_matches_frozen_sources():
    manifest = json.loads(
        (ROOT / "data/benchmark160/manifest.json").read_text(encoding="utf-8"))
    assert manifest["eval_queries"] == 162 and manifest["human_review"] == "0/162"
    eval_ids = {json.loads(line)["id"] for line in
                (ROOT / "data/benchmark160/eval_queries.jsonl").read_text(
                    encoding="utf-8").splitlines() if line.strip()}
    assert {q["id"] for q in PACK["queries"]} == eval_ids
    claim_ids = {json.loads(line)["claim_id"] for line in
                 (ROOT / "data/pilot100/claims.jsonl").read_text(
                     encoding="utf-8").splitlines() if line.strip()}
    assert {c["claim_id"] for c in PACK["claims"]} == claim_ids


def test_publication_false_and_gate0_open_everywhere():
    assert PACK["publication_allowed"] is False
    assert KEYS["publication_allowed"] is False
    assert PACK["gate0_status"] == "OPEN" and PACK["level_a_count"] == 0
    assert PACK["live_llm_verified"] == "0/21"
    for doc in (COUNSEL, BLIND_DOC, BLOCKERS, PROPOSAL):
        assert "publication_allowed=false" in doc
        assert "Gate 0 OPEN" in doc


def test_counsel_package_q01_q14_blank_decisions_no_approval_claimed():
    for n in range(1, 15):
        assert f"### Q{n:02d}" in COUNSEL
    assert COUNSEL.count("Counsel decision: __________") == 14
    assert COUNSEL.count("Counsel name / date / signature: __________") == 14
    for doc_id in [f"G0-DOC-{n:03d}" for n in range(1, 12)]:
        assert doc_id in COUNSEL
    assert "sprint04_terms_captures.json" in COUNSEL  # Lane A captures integrated
    assert "G0-CRIT-03 now **partial**" in COUNSEL
    assert "no counsel opinion" in COUNSEL
    assert "verbatim question list is **not present in this repository**" in COUNSEL
    for claimed in ("counsel approved", "counsel has approved",
                    "Gate 0 is closed", "Gate 0 closed", "Level A 1"):
        assert claimed not in COUNSEL


def test_agent_blockers_exact_and_no_live_claim():
    assert "live-LLM verified 0/21" in BLOCKERS
    assert "lexagent/model_router.py:17" in BLOCKERS
    assert "VERIFIED_FREE_GEMINI_MODELS" in BLOCKERS
    assert "billingEnabled: false" in BLOCKERS
    assert "docs/isolated-gemini-wif.md" in BLOCKERS
    for d in ("D1", "D2", "D3", "D4", "D5"):
        assert f"**{d} " in BLOCKERS
    assert "None of D1–D5 has been given" in BLOCKERS
    assert "Deterministic/mock execution is never live execution" in BLOCKERS
    assert "no live API call made or authorised" in BLOCKERS


def test_chief_proposal_ownership_and_no_code_claim():
    assert "Codex-owned / conflict risk" in PROPOSAL
    assert "No chief/agents/queue code was edited" in PROPOSAL
    assert "lexagent/chief.py:79" in PROPOSAL
    assert "lexagent/website_mission.py:272" in PROPOSAL
    assert "lexagent/queue.py" in PROPOSAL
    assert "requires_approval_for" in PROPOSAL
    assert "test_chief_approval_mapping.py" in PROPOSAL
