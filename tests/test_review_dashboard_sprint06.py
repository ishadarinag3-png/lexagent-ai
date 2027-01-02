"""Sprint06 iPhone review workflow + offline package tests.

Prioritized queues (contradicted/outdated first, awaiting by chapter),
bilingual EN/PA explanations, evidence links/anchors, side-by-side
original vs proposed, JSON/CSV/HTML export, standalone offline zip.
Approve != publish everywhere; publication_allowed always False. Rs.0.
"""

from __future__ import annotations

import csv
import io
import json
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

import pytest

from lexagent.review_dashboard import (
    DASHBOARD_HTML,
    ReviewStore,
    build_export_payload,
    load_review_claims,
    make_server,
    prioritized,
    queue_summary,
    render_export,
)
from lexagent.review_package_sprint06 import build_package, render_standalone_html

ROOT = Path(__file__).resolve().parent.parent


def _claim(cid, chapter, classification, **over):
    base = {
        "claim_id": cid, "chapter": chapter, "language": "pa",
        "claim_type": "statutory", "original_claim": f"text {cid}",
        "source_file": "ch.md", "line_number": 1, "line_end": 1,
        "paragraph": "Part A", "provision": [], "cited_source_ids": [],
        "verification_status": "pending", "classification": classification,
        "evidence_tier": "primary-located",
        "primary_evidence": [{
            "identity": "Gazette", "authority": "primary", "anchor": "s.9(1)",
            "excerpt": "…", "publisher": "e-Gazette",
            "url": "https://egazette.gov.in/x.pdf"}],
        "source_ledger_entries": [], "discrepancy": "gap",
        "proposed_correction": "fixed text", "known_flag": None,
        "human_review_required": True, "publication_allowed": True,  # hostile
    }
    base.update(over)
    return base


SAMPLE = [
    _claim("S1", 65, "supported"),
    _claim("A2", 78, "awaiting-human-review"),
    _claim("O1", 78, "outdated"),
    _claim("A1", 65, "awaiting-human-review"),
    _claim("C1", 76, "contradicted"),
    _claim("P1", 75, "partially-supported"),
    _claim("A3", 65, "awaiting-human-review"),
]


# -- queue priority ----------------------------------------------------------

def test_queue_priority_contradicted_outdated_then_awaiting_by_chapter():
    ordered = prioritized(SAMPLE)
    assert [c["claim_id"] for c in ordered] == [
        "C1", "O1",          # urgent: contradicted before outdated
        "A1", "A3", "A2",    # awaiting by chapter (65, 65, 78)
        "P1", "S1"]          # then partial, then supported
    assert [c["queue"] for c in ordered] == [
        "urgent", "urgent", "awaiting", "awaiting", "awaiting",
        "partial", "supported"]
    assert queue_summary(SAMPLE) == {
        "urgent": 2, "awaiting": 3, "partial": 1, "supported": 1}
    # Hostile input flag is forced off; bilingual explanation attached.
    assert all(c["publication_allowed"] is False for c in ordered)
    assert all(c["explanation_en"] and c["explanation_pa"] for c in ordered)
    assert "ਖੰਡਨ" in ordered[0]["explanation_pa"]


def test_real_pilot500_queues_and_sprint06_adjudication_merge(tmp_path):
    claims = load_review_claims()
    assert len(claims) == 500
    # Sprint06 adjudication present: 82 awaiting -> partially-supported.
    assert queue_summary(claims) == {
        "urgent": 3, "awaiting": 340, "partial": 143, "supported": 14}
    assert [c["claim_id"] for c in claims[:3]] == [
        "P500-CH76-18", "P500-CH78-04", "P500-CH78-08"]
    awaiting = [c for c in claims if c["queue"] == "awaiting"]
    assert [c["chapter"] for c in awaiting] == sorted(
        c["chapter"] for c in awaiting)
    assert all(c["publication_allowed"] is False for c in claims)
    # Carried-forward claim keeps rich Sprint04 evidence (url/anchor).
    urgent = claims[0]
    assert urgent["primary_evidence"]
    assert urgent["primary_evidence"][0]["anchor"]

    # A future Sprint06 adjudication file merges by P500 or P100 id.
    adj = tmp_path / "adjudication_sprint06.json"
    adj.write_text(json.dumps({"records": [
        {"claim_id": "P500-CH78-04", "classification": "supported",
         "rationale": "sprint06 checked"},
        {"claim_id": "P100-CH76-18", "classification": "contradicted"},
    ]}), encoding="utf-8")
    merged = load_review_claims(adjudication_paths=[adj])
    by_id = {c["claim_id"]: c for c in merged}
    assert by_id["P500-CH78-04"]["classification"] == "supported"
    assert by_id["P500-CH78-04"]["discrepancy"] == "sprint06 checked"
    assert by_id["P500-CH76-18"]["adjudication_sprint06"] is not None
    assert all(c["publication_allowed"] is False for c in merged)


# -- export ------------------------------------------------------------------

def test_export_json_csv_html_and_approve_never_publishes(tmp_path):
    store = ReviewStore(tmp_path / "r.db")
    store.record_decision("C1", "approve", "Babbu", "checked")
    payload = build_export_payload(SAMPLE, store)
    assert payload["publication_allowed"] is False
    assert payload["approve_is_not_publish"] is True
    assert payload["claims"][0]["claim_id"] == "C1"  # priority order kept
    assert payload["claims"][0]["latest_decision"]["action"] == "approve"
    assert payload["claims"][0]["publication_allowed"] is False

    body, ctype, name = render_export(payload, "json")
    assert json.loads(body)["publication_allowed"] is False
    assert name.endswith(".json") and "json" in ctype

    body, ctype, name = render_export(payload, "csv")
    rows = list(csv.DictReader(io.StringIO(body.decode("utf-8-sig"))))
    assert [r["claim_id"] for r in rows][:2] == ["C1", "O1"]
    assert rows[0]["latest_decision_action"] == "approve"
    assert rows[0]["queue"] == "urgent"
    assert all(r["publication_allowed"] == "false" for r in rows)
    assert rows[0]["explanation_pa"]

    body, ctype, name = render_export(payload, "html")
    page = body.decode("utf-8")
    assert "Approve ≠ publish" in page and "publication_allowed=false" in page
    assert "ਮੂਲ ਪਾਠ" in page and "ਪ੍ਰਸਤਾਵਿਤ ਸੁਧਾਰਿਆ ਪਾਠ" in page  # side-by-side
    assert 'href="https://egazette.gov.in/x.pdf"' in page  # evidence link
    assert "s.9(1)" in page  # evidence anchor
    assert "<script" not in page  # static report, no scripts

    with pytest.raises(ValueError):
        render_export(payload, "publish")
    store.close()


# -- offline package ---------------------------------------------------------

def test_offline_package_zip_standalone_no_secrets(tmp_path):
    out = tmp_path / "pkg.zip"
    result = build_package(out, claims=SAMPLE)
    assert result["publication_allowed"] is False
    assert result["total"] == len(SAMPLE) and result["size_bytes"] > 0
    with zipfile.ZipFile(out) as zf:
        assert sorted(zf.namelist()) == [
            "README.md", "index.html", "review-data.json"]
        page = zf.read("index.html").decode("utf-8")
        data = json.loads(zf.read("review-data.json"))
        readme = zf.read("README.md").decode("utf-8")
    assert data["total"] == len(SAMPLE)
    assert data["publication_allowed"] is False
    assert data["claims"][0]["claim_id"] == "C1"  # urgent first in package
    # Standalone: data embedded, no external assets, offline decision store.
    assert '"claim_id": "C1"' in page or '"claim_id":"C1"' in page
    assert "<script src" not in page and "<link" not in page
    assert "localStorage" in page and "Export decisions JSON" in page
    assert "Export decisions CSV" in page and "import-file" in page
    assert "Approve ≠ publish" in page and "publication_allowed=false" in page
    assert 'data-action="publish"' not in page
    assert "csrf" not in page.lower()  # no tokens/secrets embedded
    assert "Approve ≠ publish" in readme
    # Embedded JSON cannot break out of the script block.
    hostile = render_standalone_html({"claims": [
        _claim("X", 65, "contradicted",
               original_claim="</script><script>alert(1)</script>")]})
    assert "</script><script>alert(1)" not in hostile


# -- markup: 375px, side-by-side, queue + export UI --------------------------

def test_dashboard_markup_375_side_by_side_queues_exports():
    page = DASHBOARD_HTML.read_text(encoding="utf-8")
    assert 'name="viewport" content="width=device-width, initial-scale=1' in page
    assert "@media (max-width: 375px)" in page
    assert ".compare" in page and "grid-template-columns:1fr 1fr" in page
    assert "ਮੂਲ ਪਾਠ" in page and "ਪ੍ਰਸਤਾਵਿਤ ਸੁਧਾਰਿਆ ਪਾਠ" in page
    assert 'id="f-queue"' in page and 'value="urgent"' in page
    assert 'value="awaiting"' in page
    for fmt in ("json", "csv", "html"):
        assert f"/api/export?format={fmt}" in page
    assert "explanation_pa" in page  # bilingual explanation rendered
    assert "noopener noreferrer" in page  # evidence links hardened
    assert ".innerHTML" not in page
    assert 'data-action="publish"' not in page


def test_offline_markup_375():
    page = render_standalone_html({"claims": [], "total": 0, "queues": {}})
    assert "@media(max-width:375px)" in page
    assert ".compare{grid-template-columns:1fr}" in page.replace(" ", "") \
        or "grid-template-columns:1fr" in page
    assert 'name="viewport"' in page


# -- HTTP export endpoint + queue filter (loopback only) ---------------------

@pytest.fixture
def server(tmp_path):
    store = ReviewStore(tmp_path / "r.db")
    srv = make_server("127.0.0.1", 0, claims=SAMPLE, store=store)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv, store
    srv.shutdown()
    srv.server_close()
    store.close()


def _get(srv, path):
    url = f"http://127.0.0.1:{srv.server_address[1]}{path}"
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            return resp.status, resp.headers, resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read().decode("utf-8")


def test_http_queue_filter_and_export_endpoint(server):
    srv, store = server
    status, _, body = _get(srv, "/api/claims?queue=urgent")
    payload = json.loads(body)
    assert status == 200
    assert [c["claim_id"] for c in payload["claims"]] == ["C1", "O1"]
    assert payload["queues"]["awaiting"] == 3
    assert payload["claims"][0]["explanation_pa"]

    store.record_decision("C1", "approve", "Sim", "ok")
    for fmt, needle in (("json", '"publication_allowed": false'),
                        ("csv", "claim_id,chapter,queue"),
                        ("html", "Approve ≠ publish")):
        status, headers, body = _get(srv, f"/api/export?format={fmt}")
        assert status == 200 and needle in body
        assert "attachment" in headers.get("Content-Disposition", "")
    status, _, _ = _get(srv, "/api/export?format=publish")
    assert status == 400
