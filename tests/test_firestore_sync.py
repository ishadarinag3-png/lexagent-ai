from __future__ import annotations

import pytest
from lexagent.config import Settings
from lexagent.db import Database
from lexagent.firestore_sync import FirestoreSync
from lexagent.openhands import Proposal, initialize, propose
from lexagent.openhands_adapter import V5


class FakeFirestoreClient:
    """In-memory mock of Cloud Firestore REST v1 for verifying write-through & cold-start hydration."""

    def __init__(self):
        self.store: dict[str, dict] = {}

    class _Resp:
        def __init__(self, status_code: int, body: dict):
            self.status_code = status_code
            self._body = body

        def json(self):
            return self._body

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

    def patch(self, url: str, headers=None, json=None):
        self.store[url] = json or {}
        return self._Resp(200, json or {})

    def get(self, url: str, headers=None, params=None, timeout=None):
        prefix = url.rstrip("/") + "/"
        docs = [v for k, v in self.store.items() if k.startswith(prefix)]
        return self._Resp(200, {"documents": docs})


def test_firestore_push_and_cold_start_hydration_survives_restart(tmp_path):
    fake = FakeFirestoreClient()
    fs = FirestoreSync(
        project_id="lexagent-starter-test",
        database_id="lexagent-ai-db",
        token_provider=lambda: "fake_adc_tok",
        http_client=fake,  # type: ignore[arg-type]
    )

    # Instance 1 writes records and pushes to Firestore (simulates pre-restart container).
    db1 = Database(tmp_path / "container1.db")
    db1.append_event("chief-supervisor", "boot", "Instance 1 started")
    db1.execute(
        "INSERT INTO memory_entries (id, namespace, mem_key, version, content, provenance, source_ref, confidence, verified_by, stale, created_at) "
        "VALUES ('mem_1', 'shared/exec', 'k1', 1, 'Survives restart', 'chief-supervisor', 'test', 0.9, 'auditor', 0, '2026-12-27T00:00:00Z')"
    )
    db1.execute(
        "INSERT INTO approvals (id, action_type, title, rationale, payload_json, requested_by, status, created_at) "
        "VALUES ('apr_1', 'publish_judgment', 'Approve 2026 INSC 115', 'Verified', '{}', 'judgment-verifier', 'pending', '2026-12-27T00:00:00Z')"
    )
    counts = fs.push_all(db1)
    assert counts["memory_entries"] == 1
    assert counts["approvals"] == 1
    assert counts["execution_events"] == 1

    # Instance 2 starts with a COMPLETELY FRESH EMPTY SQLite file (simulates Cloud Run scale-to-zero restart!).
    db2 = Database(tmp_path / "container2_fresh.db")
    assert db2.query_all("SELECT * FROM memory_entries") == []
    restored = fs.hydrate_db(db2)
    assert restored["memory_entries"] == 1
    assert restored["approvals"] == 1
    assert db2.query_one("SELECT content FROM memory_entries WHERE id='mem_1'")["content"] == "Survives restart"
    assert db2.query_one("SELECT title FROM approvals WHERE id='apr_1'")["title"] == "Approve 2026 INSC 115"
    assert db2.verify_event_chain()["ok"] is True


def test_firestore_isolation_blocks_clpa_academy_db(tmp_path):
    s = Settings(
        data_dir=tmp_path,
        firebase_project_id="intelligent-cosine-kghtt",
        firestore_database_id="ai-studio-c194453a-9f2e-4abf-80c2-d86a48ee2b34",
        state_firestore_project_id="intelligent-cosine-kghtt",
        state_firestore_database_id="ai-studio-c194453a-9f2e-4abf-80c2-d86a48ee2b34",
    )
    with pytest.raises(RuntimeError):
        FirestoreSync.from_settings(s)


def test_multilingual_write_preserves_content_and_enforces_size():
    from lexagent.firestore_sync import _to_fs_value
    content = "ਪੰਜਾਬੀ" * 12000
    assert _to_fs_value(content)["stringValue"] == content
    FirestoreSync._check_document_size({"content": _to_fs_value(content)})
    with pytest.raises(ValueError, match="document size"):
        FirestoreSync._check_document_size({"content": _to_fs_value(content * 10)})


def test_offline_delegation_is_not_recoverable_from_firestore_alone(tmp_path, monkeypatch):
    monkeypatch.setenv("LEXAGENT_OPENHANDS_MODE", "offline")
    fs = FirestoreSync(project_id="lexagent-starter-test", database_id="lexagent-ai-db",
                       token_provider=lambda: "fixture", http_client=FakeFirestoreClient())
    source = Database(tmp_path / "source.db")
    aid = propose(source, Proposal(repository=V5, revision="a" * 40))
    assert source.query_one("SELECT id FROM openhands_jobs WHERE id=?", (aid,))
    fs.push_all(source)
    cold = Database(tmp_path / "fresh.db")
    initialize(cold)
    fs.hydrate_db(cold)
    assert cold.query_one("SELECT id FROM approvals WHERE id=?", (aid,))
    # Readiness boundary: never infer an executable job from the approval alone.
    assert cold.query_one("SELECT id FROM openhands_jobs WHERE id=?", (aid,)) is None


class CommitClient(FakeFirestoreClient):
    """Adds the batched commit endpoint that the real HTTP client uses."""

    def post(self, url, headers=None, json=None):
        for write in json["writes"]:
            self.store[write["update"]["name"]] = write["update"]
        return self._Resp(200, {})


def test_one_oversized_record_is_reported_without_blocking_the_rest(tmp_path):
    fake = CommitClient()
    fs = FirestoreSync("synthetic", "isolated", token_provider=lambda: "fake", http_client=fake)  # type: ignore[arg-type]
    db = Database(tmp_path / "oversized.db")
    for key, content in (("big", "x" * 900_000), ("small", "kept")):
        db.execute(
            "INSERT INTO memory_entries (id, namespace, mem_key, version, content, provenance, source_ref, confidence, verified_by, stale, created_at) "
            "VALUES (?, 'shared/exec', ?, 1, ?, 'test', 'test', 0.9, 'auditor', 0, '2026-12-28T00:00:00Z')",
            (f"mem_{key}", key, content),
        )
    with pytest.raises(ValueError, match="memory_entries/mem_big"):
        fs.push_all(db)
    stored = str(fake.store)
    assert "mem_small" in stored and "mem_big" not in stored
