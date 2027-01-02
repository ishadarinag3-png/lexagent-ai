"""Sprint09 Lane B reliability: freeze integrity, root causes,
safeguard units, recorded single evaluation. Tests never re-run
retrieval on the challenge and never tune on it."""
import hashlib
import json
import re
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

from lexagent.reliability_sprint09 import (
    DATA, PRIOR_SETS, SYSTEMS, build_queries, citation_problems,
    decide_reliable, evidence_rerank, load_challenge, load_corpus,
    overlap_report, root_causes_sprint08, selective_trigger,
    verified_pairs)

ROWS, MANIFEST = load_challenge()
RESULTS = json.loads((DATA / "results.json").read_text(encoding="utf-8"))
DOCS = load_corpus()
BY_ID = {d["id"]: d for d in DOCS}


def test_counts_languages_balance_propositions():
    assert len(ROWS) == 162
    assert Counter(r["lang"] for r in ROWS) == {"en": 54, "pa": 54, "hi": 54}
    assert Counter(r["expected_behavior"] for r in ROWS) == {
        "answer": 81, "abstain": 81}
    for lang in ("en", "pa", "hi"):
        sub = [r for r in ROWS if r["lang"] == lang]
        assert Counter(r["expected_behavior"] for r in sub) == {
            "answer": 27, "abstain": 27}
    assert len({r["proposition_id"] for r in ROWS}) == 54
    assert len({r["question_family"] for r in ROWS}) == 54
    assert build_queries() == ROWS  # authored source = frozen rows


def test_freeze_before_single_evaluation_and_module_hash():
    assert MANIFEST["frozen"] is True
    assert MANIFEST["evaluation_status_at_freeze"] == "not_evaluated"
    for name, h in MANIFEST["sha256"].items():
        assert hashlib.sha256((DATA / name).read_bytes()).hexdigest() == h
    frozen = datetime.fromisoformat(MANIFEST["frozen_at_utc"])
    evaluated = datetime.fromisoformat(RESULTS["evaluated_at_utc"])
    assert frozen < evaluated
    assert RESULTS["manifest_sha256"] == hashlib.sha256(
        (DATA / "manifest.json").read_bytes()).hexdigest()
    module = Path(__file__).resolve().parent.parent / \
        "lexagent" / "reliability_sprint09.py"
    assert hashlib.sha256(module.read_bytes()).hexdigest() == \
        MANIFEST["safeguard_module_sha256"] == \
        RESULTS["safeguard_module_sha256"]
    assert "first evaluation after freeze" in RESULTS["rerun_disclosure"]


def test_overlap_separation_proof():
    overlap = overlap_report(ROWS)
    assert overlap["prior_queries"] == 614
    assert overlap["exact_overlap_ids"] == []
    assert overlap["max_token_jaccard_vs_prior"] < 0.85
    assert overlap["within_challenge_max_jaccard_diff_proposition_same_lang"] < 0.85
    assert overlap["proposition_ids_unique"] == 54
    assert overlap["question_families_unique"] == 54
    assert overlap["prior_sets_have_proposition_or_family_fields"] is False
    assert overlap["new_source_scenarios_vs_sprint08_grounding"] == 17
    assert set(PRIOR_SETS) == set(MANIFEST["overlap"]["prior_sets"])
    norms = [" ".join(unicodedata.normalize("NFKC", r["query"]).lower().split())
             for r in ROWS]
    assert len(set(norms)) == 162


def test_grounding_scripts_publication():
    assert len(DOCS) == 32
    assert MANIFEST["human_validation"] == "0/162"
    assert MANIFEST["publication_allowed"] is False
    assert MANIFEST["gate0_status"] == "OPEN"
    assert MANIFEST["level_a_count"] == 0
    assert RESULTS["publication_allowed"] is False
    assert RESULTS["human_validation"] == "0/162"
    for r in ROWS:
        assert (r["expected_behavior"] == "answer") == bool(r["relevance"])
        assert r["human_reviewed"] is False
        assert r["publication_allowed"] is False
        for doc_id in r["grounding_doc_ids"]:
            assert doc_id in BY_ID
        assert r["grounding_source_ids"] == sorted(
            {BY_ID[g]["source_id"] for g in r["grounding_doc_ids"]})
        if r["lang"] == "pa":
            assert re.search(r"[\u0a00-\u0a7f]", r["query"]), r["id"]
        if r["lang"] == "hi":
            assert re.search(r"[\u0900-\u097f]", r["query"]), r["id"]


def test_root_causes_sprint08_fp17_fn7():
    rc = root_causes_sprint08()
    assert rc["fp_count"] == 17 and rc["fn_count"] == 7
    assert rc["fp_by_category"] == {
        "conflicting": 6, "missing_evidence": 5, "fabricated_citation": 3,
        "temporal": 2, "outdated": 1}
    assert rc["fn_by_root_cause_class"] == {
        "scenario_fact_treated_as_rule_assertion": 3,
        "known_section_set_incomplete_subclause": 3,
        "scope_limiting_demand_not_recognised": 1}
    assert all(not e["sprint07_reasons"] for e in rc["fp"])
    saved = json.loads((DATA / "root_causes_sprint08.json")
                       .read_text(encoding="utf-8"))
    assert saved["fp_count"] == 17 and saved["fn_count"] == 7
    assert RESULTS["frozen_prior_sets_unchanged"] is True


def _decide(query, top):
    ranked = [(top, 1.0)] + [(d["id"], 0.5) for d in DOCS
                              if d["id"] != top][:6]
    return decide_reliable(query, ranked, BY_ID, DOCS)


def test_safeguard_units_synthetic():
    # fabricated subclause suffix is not read as its parent article
    assert _decide("Under Article 21A(7), what compensation is payable?",
                   "auth_const_art21")["decision"] == "abstain"
    # scenario timeline facts are not rule assertions (Sprint08 FN class)
    assert _decide("Caveat lodged 110 days ago, application filed on day 85; "
                   "does the ninety-day rule cut it off?",
                   "auth_cpc_148a_5")["decision"] == "answer"
    # real subclause present in corpus anchors (Sprint08 FN class)
    assert _decide("Affidavit under CPC s.26(2) follows which Order and Rule?",
                   "dest_cpc_26_2_proviso_commercial")["decision"] == "answer"
    # excerpt-scope demand cancels truncated rule (Sprint08 FN class)
    assert _decide("What does the available excerpt of s.52(1)(r) itself "
                   "cover, without going into the conditions?",
                   "auth_copy_52_r")["decision"] == "answer"
    # exact-fee slot: prescribed-but-unstated amount is insufficient
    assert _decide("What exact fee in rupees is prescribed after two years?",
                   "dest_rbd_13_3a_2026")["decision"] == "abstain"
    # authority duration bracket
    assert _decide("Delayed information after three years; a District "
                   "Magistrate can order registration, confirm",
                   "dest_rbd_13_3a_2026")["decision"] == "abstain"
    assert citation_problems("What does BNSS s.14(1) say?", DOCS)


def test_adaptive_units():
    assert len(verified_pairs()) == 13
    fire, _ = selective_trigger("Which two provisions connect s.17(1A) "
                                "and s.53A?", [("auth_reg_17_1a", 0.05)])
    assert fire is True
    fire, _ = selective_trigger("What does Article 141 say?",
                                [("dest_const_art141", 0.05)])
    assert fire is False
    ranked = [("auth_reg_49", 0.04), ("auth_tpa_53a", 0.039),
              ("auth_reg_17_1", 0.038)]
    out = evidence_rerank("Registration Act s.17(1) compulsory documents",
                          ranked, BY_ID)
    # citation match promotes s.17(1) from rank 3 to rank 2 (weights
    # do not override a clear hybrid top-1)
    assert [c for c, _ in out] == ["auth_reg_49", "auth_reg_17_1",
                                   "auth_tpa_53a"]


def test_recorded_results_consistency():
    assert RESULTS["dense"]["backend"] == "e5-small_onnx_int8_genuine"
    assert RESULTS["dense"]["neural"] is True
    assert set(RESULTS["systems"]) == set(SYSTEMS)
    assert RESULTS["selective_trigger_fired"] == 8
    for m in RESULTS["systems"].values():
        assert m["n"] == 162 and m["answerable_n"] == 81
        assert m["abstain_expected_n"] == 81
        assert m["citation_accuracy_n"] == 45
        assert m["fp_count"] == len(m["fp_ids"]) == m["unsupported_answered"]
        assert m["fn_count"] == len(m["fn_ids"])
        assert abs(m["correct_abstention"]
                   - (1 - m["fp_count"] / 81)) < 0.001
        assert m["latency_ms_mean"] is not None
        assert m["latency_ms_p95"] is not None
        for k in ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10"):
            assert 0.0 <= m[k] <= 1.0
    # zero-unsupported target was NOT met; actuals are recorded
    assert RESULTS["systems"]["hybrid"]["fp_count"] == 3
    assert RESULTS["systems"]["hybrid"]["fn_count"] == 1
    assert set(RESULTS["per_query_top5"]) == {r["id"] for r in ROWS}
    dev = RESULTS["dev_validation"]
    assert dev["dev_n"] == 36
    assert dev["systems"]["hybrid"]["fp_count"] == 0
    assert dev["systems"]["hybrid"]["fn_count"] == 0
