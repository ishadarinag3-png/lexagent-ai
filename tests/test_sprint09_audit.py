"""Sprint09 Lane D audit-repair guards. Offline, stdlib, Rs.0.
See docs/AUDIT-SPRINT09-FINDINGS.md. publication_allowed=false throughout."""
import csv, http.client, io, json, sqlite3, sys, threading
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
import review_package_sprint07 as pkg07
import review_package_sprint08 as pkg08
from lexagent.review_dashboard import (ReviewStore, _csv_safe, build_export_payload,
    load_latest_review_claims, load_review_claims, make_server, queue_summary,
    render_export_csv)

def test_p1_4_dashboard_latest_snapshot_not_sprint06():
    latest = load_latest_review_claims()
    assert len(latest) == 500
    # Matches the highest adjudication snapshot present (Sprint08 at head
    # 25d05cc: 192/290/14/2/2; Sprint09 legal data when landed).
    n, adj_path, _ = pkg08.latest_snapshot()
    adj = json.loads(adj_path.read_text(encoding="utf-8"))["claims"]
    assert Counter(c["classification"] for c in latest) == Counter(
        c[f"classification_sprint{n:02d}"] for c in adj)
    assert queue_summary(latest)["awaiting"] < 340  # not Sprint06 stale
    assert sum(bool(c["proposed_correction"]) for c in latest) == 11
    assert all(c["publication_allowed"] is False for c in latest)
    # Historical Sprint06 snapshot preserved for Sprint06/07 packages.
    assert queue_summary(load_review_claims()) == {
        "urgent": 3, "awaiting": 340, "partial": 143, "supported": 14}

def test_p1_5_sprint07_esc_scheme_and_csv():
    html = pkg07.render_index_html(pkg07.build_payload(load_review_claims()[:2]))
    assert "&quot;" in html and "&#39;" in html and "safeUrl(e.url)" in html
    assert "esc(e.url)" not in html  # no unvalidated href
    assert pkg07._csv_safe("=1+1").startswith("'=")
    assert pkg07._csv_safe(" @x").startswith("'")
    assert "csvCell" in html  # JS decisions CSV guarded too

def test_p2_3_csv_formula_dashboard_and_sprint08():
    assert _csv_safe("+x").startswith("'+") and _csv_safe("-x").startswith("'-")
    assert pkg08._csv_safe("\t=x").startswith("'")
    payload = {"claims": [{"claim_id": "C1", "original_claim": "=HYPERLINK(1)",
                           "latest_decision": {"action": "approve", "reviewer": "@evil",
                                               "created_at": "2027-01-02"}}]}
    rows = list(csv.DictReader(io.StringIO(render_export_csv(payload))))
    assert rows[0]["original_claim"].startswith("'=")
    assert rows[0]["latest_decision_reviewer"].startswith("'@")

def test_p2_4_hash_chain_lock_and_tamper_evidence(tmp_path):
    store = ReviewStore(tmp_path / "r.db")
    def rec(i): store.record_decision("C1", "approve", f"r{i}", "ok")
    threads = [threading.Thread(target=rec, args=(i,)) for i in range(20)]
    [t.start() for t in threads]; [t.join() for t in threads]
    rows = store.all_decisions()
    assert len(rows) == 20 and store.verify_audit_chain()
    assert rows[0]["prev_hash"] == "0" * 64
    assert all(rows[i]["prev_hash"] == rows[i-1]["entry_hash"] for i in range(1, 20))
    store.close()
    conn = sqlite3.connect(tmp_path / "r.db")
    conn.execute("DROP TRIGGER review_decisions_no_update")
    conn.execute("UPDATE review_decisions SET note='tampered' WHERE id=1"); conn.commit(); conn.close()
    store2 = ReviewStore(tmp_path / "r.db")
    assert store2.verify_audit_chain() is False
    store2.close()

def test_package_latest_snapshot_discovery():
    n, adj, corr = pkg08.latest_snapshot()
    assert n >= 8 and adj.exists()
    items = pkg08.load_items("latest")
    assert len(items) == 500 and all(i["publication_allowed"] is False for i in items)
    assert all(i["decision"] == "" for i in items)

def _server(tmp_path):
    store = ReviewStore(tmp_path / "r.db")
    claims = [{"claim_id": "C1", "chapter": 65, "classification": "contradicted",
               "original_claim": "x", "primary_evidence": [], "publication_allowed": False}]
    srv = make_server("127.0.0.1", 0, claims=claims, store=store)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, store

def test_p2_4_http_export_csrf_content_length_csp(tmp_path):
    srv, store = _server(tmp_path); port = srv.server_address[1]
    try:
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", "/api/export?format=json", headers={"Referer": "https://evil.example/"})
        assert c.getresponse().status == 403; c.close()
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", "/api/export?format=json", headers={"Sec-Fetch-Site": "cross-site"})
        assert c.getresponse().status == 403; c.close()
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", "/api/claims"); r = c.getresponse(); r.read()
        assert r.status == 200 and "object-src 'none'" in r.getheader("Content-Security-Policy")
        c.close()
        # Negative Content-Length rejected, not blocking (needs CSRF token:
        # fetch it from the dashboard page like a browser would).
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", "/"); page = c.getresponse().read().decode(); c.close()
        import re
        token = re.search(r"[A-Za-z0-9_\-]{30,}", page).group(0)
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.putrequest("POST", "/api/claims/C1/decisions")
        c.putheader("X-CSRF-Token", token); c.putheader("Content-Length", "-5")
        c.endheaders()
        assert c.getresponse().status == 400; c.close()
    finally:
        srv.shutdown(); srv.server_close(); store.close()
