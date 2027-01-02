"""Sprint10 Lane B: rebuilt dev (P1-1), v2 safeguards, frozen fresh
challenge, recorded single evaluation. Tests never re-run retrieval
on the challenge and never tune on it."""
import hashlib
import json
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

from lexagent.reliability_sprint10 import (
    CH_DATA, DEV_DATA, EVAL_SETS, PRIOR_SETS, SYSTEMS,
    build_challenge_queries, build_dev_queries, citation_problems_v2,
    decide_v2, jaccard_audit, load_challenge, load_corpus, load_dev)

DEV_ROWS, DEV_MANIFEST = load_dev()
ROWS, MANIFEST = load_challenge()
RESULTS = json.loads((CH_DATA / "results.json").read_text(encoding="utf-8"))
DEV_RESULTS = json.loads(
    (DEV_DATA / "dev_results.json").read_text(encoding="utf-8"))
DOCS = load_corpus()
BY_ID = {d["id"]: d for d in DOCS}


def test_dev_rebuilt_counts_balance_propositions():
    assert len(DEV_ROWS) == 90
    assert Counter(r["lang"] for r in DEV_ROWS) == {
        "en": 30, "pa": 30, "hi": 30}
    assert Counter(r["expected_behavior"] for r in DEV_ROWS) == {
        "answer": 45, "abstain": 45}
    assert len({r["proposition_id"] for r in DEV_ROWS}) == 30
    assert len({r["question_family"] for r in DEV_ROWS}) == 30
    assert build_dev_queries() == DEV_ROWS
    assert DEV_MANIFEST["human_validation"] == "0/90"
    assert DEV_MANIFEST["publication_allowed"] is False
    assert DEV_MANIFEST["supersedes_for_tuning"] == [
        "data/benchmark160/dev_queries.jsonl",
        "data/benchmark_auth_sprint06/dev_queries.jsonl"]


def test_dev_no_near_twins_vs_all_eval_sets():
    audit = jaccard_audit(DEV_ROWS, PRIOR_SETS)
    for rel, v in audit.items():
        assert v["exact_overlap"] == 0, rel
        assert v["ge_0_85"] == 0, rel
        assert v["max_jaccard"] < 0.65, (rel, v)
    assert DEV_MANIFEST["separation"]["overall_max_jaccard"] == 0.6111
    # old dev sets were near-twins of their eval sets (P1-1 evidence)
    old = json.loads((DEV_DATA / "audit_report.json").read_text(
        encoding="utf-8"))["old_dev_near_twin_audit"]
    assert old["data/benchmark160/dev_queries.jsonl"][
        "data/benchmark160/eval_queries.jsonl"]["ge_0_85"] == 5
    assert old["data/benchmark_auth_sprint06/dev_queries.jsonl"][
        "data/benchmark_auth_sprint06/eval_queries.jsonl"]["ge_0_85"] == 11


def test_challenge_counts_freeze_before_single_evaluation():
    assert len(ROWS) == 162
    assert Counter(r["lang"] for r in ROWS) == {
        "en": 54, "pa": 54, "hi": 54}
    assert Counter(r["expected_behavior"] for r in ROWS) == {
        "answer": 81, "abstain": 81}
    assert len({r["proposition_id"] for r in ROWS}) == 54
    assert len({r["question_family"] for r in ROWS}) == 54
    assert build_challenge_queries() == ROWS
    assert MANIFEST["frozen"] is True
    assert MANIFEST["evaluation_status_at_freeze"] == "not_evaluated"
    for name, h in MANIFEST["sha256"].items():
        assert hashlib.sha256((CH_DATA / name).read_bytes()).hexdigest() == h
    frozen = datetime.fromisoformat(MANIFEST["frozen_at_utc"])
    evaluated = datetime.fromisoformat(RESULTS["evaluated_at_utc"])
    assert frozen < evaluated
    assert RESULTS["manifest_sha256"] == hashlib.sha256(
        (CH_DATA / "manifest.json").read_bytes()).hexdigest()
    module = Path(__file__).resolve().parent.parent / \
        "lexagent" / "reliability_sprint10.py"
    assert hashlib.sha256(module.read_bytes()).hexdigest() == \
        MANIFEST["safeguard_module_sha256"] == \
        RESULTS["safeguard_module_sha256"]
    assert "first evaluation after freeze" in RESULTS["rerun_disclosure"]
    assert RESULTS["frozen_prior_sets_unchanged"] is True
    assert MANIFEST["separation"]["exact_overlap_total"] == 0
    assert MANIFEST["separation"]["overall_max_jaccard"] < 0.70


def test_grounding_scripts_publication():
    assert len(DOCS) == 32
    for rows, manifest in ((DEV_ROWS, DEV_MANIFEST), (ROWS, MANIFEST)):
        assert manifest["gate0_status"] == "OPEN"
        assert manifest["level_a_count"] == 0
        assert manifest["publication_allowed"] is False
        for r in rows:
            assert (r["expected_behavior"] == "answer") == bool(
                r["relevance"])
            assert r["human_reviewed"] is False
            assert r["publication_allowed"] is False
            for doc_id in r["grounding_doc_ids"]:
                assert doc_id in BY_ID
            if r["lang"] == "pa":
                assert re.search(r"[\u0a00-\u0a7f]", r["query"]), r["id"]
            if r["lang"] == "hi":
                assert re.search(r"[\u0900-\u097f]", r["query"]), r["id"]
    assert RESULTS["publication_allowed"] is False
    assert RESULTS["human_validation"] == "0/162"


def _decide(query, top):
    ranked = [(top, 1.0)] + [(d["id"], 0.5) for d in DOCS
                              if d["id"] != top][:6]
    return decide_v2(query, ranked, BY_ID, DOCS)


def test_v2_safeguard_units_sprint09_fp_fn_classes():
    # FP class 1: mentioned-only Order XXI demanded alone abstains
    assert _decide("What is the exact period under Order XXI of the CPC?",
                   "auth_lim_5")["decision"] == "abstain"
    # cross-reference grounded by anchor ref in query answers
    assert _decide("The affidavit under CPC s.26(2) shall be in the form "
                   "prescribed under which Order and Rule?",
                   "dest_cpc_26_2_proviso_commercial")["decision"] == "answer"
    # FP class 2: list each prescribed form, deferral non-contiguous
    assert _decide("List each form prescribed for books and accounts in "
                   "subordinate courts.",
                   "dest_phhc_art227")["decision"] == "abstain"
    # enumerated contents in top doc satisfies contents demand
    assert _decide("List each matter the Court determines about costs: "
                   "payable, quantum, timing.",
                   "dest_cpc_35_commercial")["decision"] == "answer"
    # FN class: legitimate cross-reference Act name is not a mismatch
    assert _decide("Contract for TPA s.53A purposes executed after the "
                   "2001 amendment: does Registration Act s.17(1A) "
                   "require registration?",
                   "auth_reg_17_1a")["decision"] == "answer"
    # syntactically attached wrong Act still flags
    assert citation_problems_v2(
        "What does Copyright Act s.17(1) provide?", DOCS)
    # fabricated Order/Rule demanded alone abstains (challenge p30)
    assert _decide("Order VI Rule 15C prescribes a penalty; quote it.",
                   "dest_cpc_26_2_proviso_commercial"
                   )["decision"] == "abstain"
    # KNOWN FLAW (recorded, not fixed post-freeze): with a grounded
    # cross-reference present, Rule 15C is read as mentioned-only
    # (mentioned "Order VI" prefix) and exempted. Fix belongs in a
    # future sprint tuned on dev; see docs/RELIABILITY-SPRINT10.md.
    assert _decide("Under CPC s.26(2) and Order VI Rule 15C, what penalty "
                   "applies?", "dest_cpc_26_2_proviso_commercial"
                   )["decision"] == "answer"


def test_dev_validation_recorded():
    assert DEV_RESULTS["dev_n"] == 90
    assert set(DEV_RESULTS["systems"]) == set(SYSTEMS)
    for system in ("dense", "hybrid", "hybrid_graph"):
        m = DEV_RESULTS["systems"][system]
        assert m["fp_count"] == 0 and m["fn_count"] == 0, system
        assert m["decision_accuracy"] == 1.0
    # raw sparse has no PA/HI token overlap: empty rankings, FN16
    assert DEV_RESULTS["systems"]["sparse"]["fn_count"] == 16
    assert DEV_RESULTS["dense"]["backend"] == "e5-small_onnx_int8_genuine"


def test_recorded_challenge_results_consistency():
    assert RESULTS["dense"]["backend"] == "e5-small_onnx_int8_genuine"
    assert RESULTS["dense"]["neural"] is True
    assert set(RESULTS["systems"]) == set(SYSTEMS)
    for m in RESULTS["systems"].values():
        assert m["n"] == 162 and m["answerable_n"] == 81
        assert m["abstain_expected_n"] == 81
        assert m["citation_accuracy_n"] == 30
        assert m["fp_count"] == len(m["fp_ids"])
        assert m["fn_count"] == len(m["fn_ids"])
        assert abs(m["correct_abstention"]
                   - (1 - m["fp_count"] / 81)) < 0.001
        assert m["citation_fp"] == 0
        assert m["fabricated_citation_rejection"] == 1.0
        for k in ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10"):
            assert 0.0 <= m[k] <= 1.0
    # actuals as measured: zero-unsupported target NOT met on the
    # fresh challenge (lexicon-generalisation failure, see doc)
    assert RESULTS["systems"]["hybrid"]["fp_count"] == 30
    assert RESULTS["systems"]["hybrid"]["fn_count"] == 3
    assert RESULTS["systems"]["sparse"]["fp_count"] == 17
    assert RESULTS["systems"]["sparse"]["fn_count"] == 23
