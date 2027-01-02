"""Sprint07 Lane C tests: FP elimination safeguards + challenge set.

No dense model is run here; assertions read the recorded genuine
e5-small measurement in data/fp_challenge_sprint07/results.json and
exercise the safeguard decision layer on recorded/synthetic rankings.
"""
import hashlib
import json
import unicodedata
from collections import Counter
from pathlib import Path

from lexagent.benchmark_sprint06 import frozen162_hashes, load_dataset as load_s06
from lexagent.verification_safeguards_sprint07 import (
    DATA, build_challenge, build_fp_root_causes, decide_baseline,
    decide_safeguarded,
)

REPO = Path(__file__).resolve().parent.parent


def _results():
    return json.loads((DATA / "results.json").read_text(encoding="utf-8"))


def _docs():
    docs, _e, _d, _m = load_s06()
    return {d["id"]: d for d in docs}


def test_six_fp_root_causes_derived_from_recorded_results():
    causes = build_fp_root_causes()
    assert len(causes) == 6
    assert {c["query_id"] for c in causes} == {
        "s06_eval_en_49", "s06_eval_en_50", "s06_eval_pa_49",
        "s06_eval_pa_50", "s06_eval_hi_49", "s06_eval_hi_50"}
    for c in causes:
        assert c["threshold"] == 0.0
        assert "passes" in c["citation_guard"]
        assert "unsupported_inference" in c["root_cause_class"]
        assert c["publication_allowed"] is False
    assert causes == _results()["fp_root_causes"]


def test_challenge_set_shape_and_disjointness():
    ch = build_challenge()  # asserts disjoint from dev/frozen/authentic
    assert len(ch) == 72
    assert Counter(q["lang"] for q in ch) == {"en": 24, "pa": 24, "hi": 24}
    assert sum(q["expected_behavior"] == "abstain" for q in ch) == 42
    assert sum(q["expected_behavior"] == "answer" for q in ch) == 30
    for cat in ("fabricated_citation", "outdated", "wrong_jurisdiction",
                "negation", "numeric", "temporal", "near_match_missing",
                "answerable_control"):
        assert Counter(q["category"] for q in ch)[cat] >= 6, cat
    docs = _docs()
    for q in ch:
        assert q["human_reviewed"] is False and q["human_validation"] == "0"
        assert q["publication_allowed"] is False
        if q["expected_behavior"] == "answer":
            assert set(q["relevance"]) <= set(docs)
        else:
            assert q["relevance"] == {}
    on_disk = [json.loads(l) for l in
               (DATA / "challenge_queries.jsonl").read_text(encoding="utf-8").splitlines()]
    assert on_disk == ch
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    blob = (DATA / "challenge_queries.jsonl").read_bytes()
    assert hashlib.sha256(blob).hexdigest() == \
        manifest["sha256"]["challenge_queries.jsonl"]
    assert manifest["gate0_status"] == "OPEN" and manifest["level_a_count"] == 0


def test_safeguards_catch_fp_classes_and_pass_controls():
    by = _docs()
    ranked_fee = [("auth_cpc_148a_1", 0.9), ("auth_cpc_148a_5", 0.8),
                  ("auth_comm_sched_2", 0.7)]
    d = decide_safeguarded(
        "What exact fee amount is payable for a caveat petition in Punjab?",
        ranked_fee, by)
    assert d["decision"] == "abstain"
    assert any("fee_amount" in r for r in d["reasons"])
    assert decide_baseline("fee?", ranked_fee) == "answer"  # baseline FP class

    ranked_rbd = [("auth_reg_17_1a", 0.9), ("auth_reg_17_1", 0.8),
                  ("auth_tpa_53a", 0.7)]
    d = decide_safeguarded(
        "Delayed birth registration after two years: which magistrate and "
        "what exact fee amount under the 2026 amendment?", ranked_rbd, by)
    assert d["decision"] == "abstain"
    assert any("authority" in r for r in d["reasons"])
    assert any("unsupported_amendment_year:2026" in r for r in d["reasons"])
    assert any("unsupported_numeric_premise" in r for r in d["reasons"])

    # negation flip, numeric premise, wrong jurisdiction, outdated
    assert decide_safeguarded(
        "Under BSA s.63 no certificate is needed; confirm",
        [("auth_bsa_63_4", 0.9), ("auth_bsa_63_1", 0.8)], by)["decision"] == "abstain"
    assert decide_safeguarded(
        "A caveat remains in force for 60 days; cite it",
        [("auth_cpc_148a_5", 0.9)], by)["decision"] == "abstain"
    assert decide_safeguarded(
        "What is the Haryana rule for caveat duration?",
        [("auth_cpc_148a_5", 0.9)], by)["decision"] == "abstain"
    assert decide_safeguarded(
        "What are the current classes of Subordinate Judges in Punjab today?",
        [("auth_punjab_notif_1928", 0.9)], by)["decision"] == "abstain"
    # controls pass: negation in provision, collateral proviso, exact slot
    assert decide_safeguarded(
        "After what period shall a caveat not remain in force?",
        [("auth_cpc_148a_5", 0.9)], by)["decision"] == "answer"
    assert decide_safeguarded(
        "May an unregistered document be received as evidence of a "
        "collateral transaction?",
        [("auth_reg_49_proviso", 0.9), ("auth_reg_49", 0.8)], by)["decision"] == "answer"
    assert decide_safeguarded(
        "What shall be submitted along with the electronic record at each "
        "instance under BSA s.63(4)?",
        [("auth_bsa_63_4", 0.9)], by)["decision"] == "answer"


def test_recorded_metrics_before_after():
    r = _results()
    assert r["dense"]["backend"] == "e5-small_onnx_int8_genuine"
    assert r["dense"]["neural"] is True and r["dense"]["peak_rss_mb"] > 0
    ch_b, ch_a = r["challenge"]["before_baseline"], r["challenge"]["after_safeguards"]
    assert (ch_b["fp_count"], ch_b["fn_count"]) == (36, 0)
    assert (ch_a["fp_count"], ch_a["fn_count"]) == (0, 1)
    assert ch_a["correct_abstention"] == 1.0
    # rankings unchanged by decision layer
    for k in ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10"):
        assert ch_b[k] == ch_a[k]
    dev = r["dev_tuning"]
    assert dev["s06_dev36_baseline"]["fp_count"] == 3
    assert dev["s06_dev36_safeguarded"]["fp_count"] == 0
    assert dev["s06_dev36_safeguarded"]["fn_count"] == 0
    assert dev["s05_dev36_sparse_safeguarded"]["fp_count"] == 0
    assert dev["s05_dev36_sparse_safeguarded"]["fn_count"] == 0
    assert dev["coverage_floor"] == 0.0
    auth = r["authentic156_single_measurement_not_tuned"]
    assert auth["recorded_baseline_hybrid_graph"]["fp_count"] == 6
    assert auth["safeguarded_decision_on_recorded_top5"]["fp_count"] == 0
    assert auth["safeguarded_decision_on_recorded_top5"]["fn_count"] == 0
    assert r["frozen162_unchanged"] is True
    assert r["gate0_status"] == "OPEN" and r["publication_allowed"] is False


def test_frozen162_hashes_unchanged():
    r = _results()
    ref = r["frozen162_unchanged_baseline_reference"]
    assert ref["sha256_before"] == ref["sha256_after"] == frozen162_hashes()
