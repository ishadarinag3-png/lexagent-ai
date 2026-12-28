"""Synthetic records only; not evidence of legal authenticity."""
import json
from fastapi.testclient import TestClient
from lexagent.api import create_app


def test_authority_and_education_are_separate(tmp_settings):
    s = tmp_settings.__class__(**{**tmp_settings.__dict__, "allow_preview": False})
    app = create_app(s)
    rt = app.state.rt
    db, engine = rt["db"], rt["legal"]
    evidence = {"authenticity_confirmed": True, "injection_safe": True}
    for name, status, sample, verification in [
        ("verified", "verified", 0, evidence),
        ("sample", "verified", 1, evidence),
        ("pending", "pending_verification", 0, evidence),
        ("quarantine", "rejected", 0, evidence),
        ("legacy", "verified", 0, {}),
        ("unsafe", "verified", 0, {**evidence, "injection_safe": False}),
        ("malformed", "verified", 0, "{bad"),
        ("string", "verified", 0, {**evidence, "authenticity_confirmed": "true"}),
    ]:
        db.execute("INSERT INTO judgments (id,canonical_key,court_code,court_name,case_title,citation,summary,extracted_text,lifecycle_status,is_sample,verification_json,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,datetime('now'),datetime('now'))",
            (name, name, "SCI", "Synthetic", "bail", "", "bail", "bail", status, sample, verification if isinstance(verification, str) else json.dumps(verification)))
    assert {r["id"] for r in engine.hybrid_search("bail")} == {"verified"}
    assert {r["id"] for r in engine.hybrid_search("bail", scope="education")} == {"sample"}
    assert len(engine.hybrid_search("bail", scope="review")) == 8
    assert {r["id"] for r in engine.list_judgments()} >= {"verified", "sample", "pending", "quarantine", "legacy", "unsafe", "malformed", "string"}
    client = TestClient(app)
    assert client.get("/api/judgments?q=bail").status_code == 401
    hdr = {"Authorization": f"Bearer {s.owner_token}"}
    for uri in ("/api/judgments?q=bail", "/api/judgments"):
        assert {r["id"] for r in client.get(uri, headers=hdr).json()["judgments"]} == {"verified"}
    assert len(client.get("/api/judgments?q=bail&include_unverified=true", headers=hdr).json()["judgments"]) == 8
