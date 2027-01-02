"""Sprint05 P6 human review dashboard tests.

Local-only, stdlib-only, Rs.0. Approve != publish: publication_allowed stays
False everywhere and there is no publish action/endpoint.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from lexagent.review_dashboard import (
    ACTIONS,
    DASHBOARD_HTML,
    ReviewStore,
    claim_with_review,
    filter_claims,
    load_claims,
    make_server,
    render_claim_detail_html,
)

ROOT = Path(__file__).resolve().parent.parent
MALICIOUS = '<script>alert("xss")</script><img src=x onerror=alert(1)>'


def _claim(**over):
    base = {
        "claim_id": "P100-CH76-18", "chapter": 76, "language": "pa",
        "claim_type": "statutory", "original_claim": "s.9(4) powers",
        "source_file": "ch76.md", "line_number": 10, "line_end": 10,
        "paragraph": "Part A", "provision": ["s.9(4)"],
        "cited_source_ids": [], "verification_status": "pending",
        "classification": "contradicted", "evidence_tier": "primary-located",
        "primary_evidence": [{
            "identity": "Bankers' Books Evidence Act, 2026",
            "publisher": "e-Gazette", "url": "https://egazette.gov.in/x.pdf",
            "anchor": "ss.8, 9(1)-(3)", "excerpt": "s.9 has (1)-(3) only",
            "authority": "primary",
        }],
        "source_ledger_entries": [],
        "discrepancy": "Gazette contradicts s.9(4).",
        "proposed_correction": "Delete s.9(4) reference.",
        "known_flag": None, "human_review_required": True,
        "publication_allowed": False,
    }
    base.update(over)
    return base


# -- data loading -----------------------------------------------------------

def test_loads_real_pilot100_with_corrections_and_never_publishable():
    claims = load_claims()
    assert len(claims) == 100
    assert all(c["publication_allowed"] is False for c in claims)
    assert all(c["human_review_required"] is True for c in claims)
    corrections = [c for c in claims if c["proposed_correction"]]
    assert len(corrections) == 10  # Sprint04 draft corrections
    contradicted = [c for c in claims if c["classification"] == "contradicted"]
    assert [c["claim_id"] for c in contradicted] == ["P100-CH76-18"]
    assert contradicted[0]["primary_evidence"]
    assert contradicted[0]["discrepancy"]


def test_filter_by_classification_chapter_and_search():
    claims = load_claims()
    assert len(filter_claims(claims, chapter="76")) == 20
    assert len(filter_claims(claims, classification="supported")) == 13
    assert filter_claims(claims, search="P100-CH76-18")[0]["claim_id"] == "P100-CH76-18"
    assert filter_claims(claims, chapter="76", classification="supported",
                         search="zzz-no-match") == []


def test_loading_does_not_modify_originals():
    before = {p: p.read_bytes() for p in (
        ROOT / "data/pilot100/claims.jsonl",
        ROOT / "data/pilot100/evidence_sprint04.json")}
    load_claims()
    assert {p: p.read_bytes() for p in before} == before


# -- persistence + append-only audit ----------------------------------------

def test_decision_persists_across_store_reopen(tmp_path):
    db = tmp_path / "review.db"
    store = ReviewStore(db)
    saved = store.record_decision("P100-CH76-18", "approve", "Babbu", "checked")
    store.close()
    reopened = ReviewStore(db)
    history = reopened.history("P100-CH76-18")
    assert history == [saved]
    assert history[0]["reviewer"] == "Babbu"
    assert history[0]["created_at"]  # timestamp persisted
    reopened.close()


def test_audit_history_is_complete_ordered_and_append_only(tmp_path):
    store = ReviewStore(tmp_path / "review.db")
    store.record_decision("C1", "request-evidence", "Sim", "need Gazette page")
    store.record_decision("C1", "reject", "Babbu", "correction wrong")
    store.record_decision("C1", "approve", "Babbu", "now correct")
    history = store.history("C1")
    assert [d["action"] for d in history] == [
        "request-evidence", "reject", "approve"]
    # DB triggers refuse UPDATE/DELETE even bypassing the Python API.
    raw = sqlite3.connect(tmp_path / "review.db")
    with pytest.raises(sqlite3.IntegrityError):
        raw.execute("UPDATE review_decisions SET action='approve'")
    with pytest.raises(sqlite3.IntegrityError):
        raw.execute("DELETE FROM review_decisions")
    raw.close()
    store.close()


def test_approve_never_sets_publication_allowed(tmp_path):
    store = ReviewStore(tmp_path / "review.db")
    decision = store.record_decision("C1", "approve", "Babbu")
    assert decision["publication_allowed"] is False
    merged = claim_with_review(_claim(claim_id="C1"), store, with_history=True)
    assert merged["publication_allowed"] is False
    assert merged["latest_decision"]["action"] == "approve"
    assert merged["audit_history"][0]["publication_allowed"] is False
    raw = sqlite3.connect(tmp_path / "review.db")
    assert raw.execute(
        "SELECT publication_allowed FROM review_decisions").fetchall() == [(0,)]
    with pytest.raises(sqlite3.IntegrityError):  # CHECK constraint
        raw.execute(
            "INSERT INTO review_decisions"
            " (claim_id, action, reviewer, created_at, publication_allowed)"
            " VALUES ('C1','approve','x','t',1)")
    raw.close()
    store.close()


def test_no_publish_action_and_validation(tmp_path):
    assert ACTIONS == ("approve", "reject", "request-evidence")
    store = ReviewStore(tmp_path / "review.db")
    with pytest.raises(ValueError, match="no publish"):
        store.record_decision("C1", "publish", "Babbu")
    with pytest.raises(ValueError, match="reviewer"):
        store.record_decision("C1", "approve", "  ")
    with pytest.raises(ValueError, match="note is required"):
        store.record_decision("C1", "reject", "Babbu", "")
    with pytest.raises(ValueError, match="note is required"):
        store.record_decision("C1", "request-evidence", "Babbu")
    store.close()


# -- XSS ---------------------------------------------------------------------

def test_server_render_escapes_malicious_claim_text():
    claim = _claim(
        original_claim=MALICIOUS, discrepancy=MALICIOUS,
        proposed_correction=MALICIOUS, paragraph=MALICIOUS,
        primary_evidence=[{
            "identity": MALICIOUS, "authority": "primary", "anchor": MALICIOUS,
            "excerpt": MALICIOUS, "publisher": MALICIOUS,
            "url": 'javascript:alert(1)" onclick="alert(2)',
        }],
        audit_history=[{"created_at": "t", "action": "approve",
                        "reviewer": MALICIOUS, "note": MALICIOUS}],
    )
    rendered = render_claim_detail_html(claim)
    assert "<script>" not in rendered
    assert "<img" not in rendered
    assert "javascript:" not in rendered or 'href="javascript:' not in rendered
    assert "&lt;script&gt;" in rendered
    assert "publication_allowed=false" in rendered


def test_dashboard_html_uses_textcontent_never_innerhtml():
    page = DASHBOARD_HTML.read_text(encoding="utf-8")
    assert ".innerHTML" not in page  # no innerHTML assignment/use anywhere
    assert "textContent" in page
    assert "publication_allowed=false" in page
    assert "Approve ≠ publish" in page


# -- mobile / accessibility --------------------------------------------------

def test_mobile_viewport_breakpoints_and_accessible_labels():
    page = DASHBOARD_HTML.read_text(encoding="utf-8")
    assert 'name="viewport" content="width=device-width, initial-scale=1' in page
    assert "@media (max-width: 375px)" in page
    assert "@media (max-width: 480px)" in page
    assert "font-size: 100%" in page  # large-font friendly: rem-based layout
    assert ":focus-visible" in page
    for label_for in ("f-classification", "f-chapter", "f-search",
                      "reviewer", "note"):
        assert f'for="{label_for}"' in page
        assert f'id="{label_for}"' in page
    assert 'aria-live="polite"' in page
    assert "ਮਨਜ਼ੂਰ ਕਰੋ" in page and "ਰੱਦ ਕਰੋ" in page and "ਸਬੂਤ ਮੰਗੋ" in page
    # No publish button/action in the UI.
    assert 'data-action="publish"' not in page


# -- local-only HTTP server + CSRF -------------------------------------------

@pytest.fixture
def server(tmp_path):
    store = ReviewStore(tmp_path / "review.db")
    srv = make_server("127.0.0.1", 0, claims=[_claim()], store=store)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv, store
    srv.shutdown()
    srv.server_close()
    store.close()


def _request(srv, path, *, method="GET", body=None, headers=None):
    url = f"http://127.0.0.1:{srv.server_address[1]}{path}"
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def test_server_refuses_non_loopback_bind(tmp_path):
    with pytest.raises(ValueError, match="non-loopback"):
        make_server("0.0.0.0", 0, claims=[], store=ReviewStore(tmp_path / "r.db"))


def test_http_list_detail_decide_flow(server):
    srv, _store = server
    status, page = _request(srv, "/")
    assert status == 200 and "ਮਨੁੱਖੀ ਸਮੀਖਿਆ" in page
    token = page.split('name="csrf-token" content="')[1].split('"')[0]
    assert token and token != "__CSRF_TOKEN__"

    status, body = _request(srv, "/api/claims?chapter=76&search=s.9")
    payload = json.loads(body)
    assert status == 200 and payload["total"] == 1
    assert payload["publication_allowed"] is False

    # CSRF: POST without / with wrong token is refused, nothing recorded.
    for headers in ({}, {"X-CSRF-Token": "wrong"}):
        status, _ = _request(
            srv, "/api/claims/P100-CH76-18/decisions", method="POST",
            body={"action": "approve", "reviewer": "Babbu"}, headers=headers)
        assert status == 403
    # Cross-origin POST refused even with the token.
    status, _ = _request(
        srv, "/api/claims/P100-CH76-18/decisions", method="POST",
        body={"action": "approve", "reviewer": "Babbu"},
        headers={"X-CSRF-Token": token, "Origin": "https://evil.example"})
    assert status == 403

    status, body = _request(
        srv, "/api/claims/P100-CH76-18/decisions", method="POST",
        body={"action": "approve", "reviewer": "Babbu", "note": "verified"},
        headers={"X-CSRF-Token": token, "Content-Type": "application/json"})
    assert status == 201
    assert json.loads(body)["decision"]["publication_allowed"] is False

    # There is no publish endpoint.
    status, _ = _request(
        srv, "/api/claims/P100-CH76-18/publish", method="POST", body={},
        headers={"X-CSRF-Token": token})
    assert status == 404

    status, body = _request(srv, "/api/claims/P100-CH76-18")
    claim = json.loads(body)["claim"]
    assert claim["publication_allowed"] is False
    assert [d["action"] for d in claim["audit_history"]] == ["approve"]
    assert claim["proposed_correction"] == "Delete s.9(4) reference."
