"""Seal legal evidence at ingestion and check its lineage before use."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

from lexagent.db import audit_event_digest
from lexagent.security import scan_untrusted_text

MAX_DOCUMENT_BYTES = 64 * 1024 * 1024
EXTRACTION_VERSION = "legal-chunks-v1"
INDEX_VERSION = "legal-fts-v1"
DOC_KINDS = frozenset({
    "statute", "constitution", "gazette", "manual", "rules", "bill", "proposed_bill",
    "draft_bill", "draft_rules", "judgment", "order", "chapter", "regulation", "notification",
})
CHUNK_TYPES = frozenset({"section", "paragraph", "study_unit"})
# The existing bill fixture is a discovery source. This does not confer primary authority.
DISCOVERY_HOSTS = {
    "NEVA_PUNJAB_GOV": ("neva.punjab.gov.in", "cms.neva.gov.in"),
    "APHC_GOV": ("aphc.gov.in", "www.aphc.gov.in"),
    "SCLSC_GOV": ("sclsc.gov.in", "www.sclsc.gov.in"),
    "CAG_GOV": ("cag.gov.in", "www.cag.gov.in"),
    "NCRB_MHA_GOV": ("ncrb.gov.in", "www.ncrb.gov.in", "ncrb.mha.gov.in", "www.ncrb.mha.gov.in"),
    "SCI_API": ("api.sci.gov.in", "www.sci.gov.in", "sci.gov.in"),
    "PHHC_RULES_S3WAAS": ("cdn.s3waas.gov.in", "cdnbbsr.s3waas.gov.in"),
    "PUNJAB_GAZETTE_S3WAAS": ("cdn.s3waas.gov.in", "cdnbbsr.s3waas.gov.in"),
    "S3WAAS_GOV": ("cdn.s3waas.gov.in", "cdnbbsr.s3waas.gov.in"),
}

SCHEMA = """
CREATE TABLE IF NOT EXISTS legal_evidence_manifests (
    doc_id TEXT PRIMARY KEY REFERENCES legal_documents(id),
    manifest_json TEXT NOT NULL,
    manifest_sha256 TEXT NOT NULL,
    audit_event_id TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS legal_evidence_quarantine (
    doc_id TEXT PRIMARY KEY REFERENCES legal_documents(id),
    reason TEXT NOT NULL
);
"""


def canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def bounded_text(value, limit, *, required=False):
    if (not isinstance(value, str) or len(value) > limit or
            any(ord(c) < 32 and c not in "\n\r\t" or 0xD800 <= ord(c) <= 0xDFFF for c in value) or
            (required and not value.strip())):
        raise ValueError("Invalid text field.")
    return value


def check_source(code, url, *, require_url=False, registered=True):
    from lexagent.legal_sources import REGISTRY_BY_CODE

    bounded_text(code, 120, required=True)
    if registered and not re.fullmatch(r"[A-Z0-9_]{1,40}", code):
        raise ValueError("Invalid source code.")
    entry = REGISTRY_BY_CODE.get(code)
    if registered and not entry and code not in DISCOVERY_HOSTS and code != "MANUAL_AUTH":
        raise ValueError("Unregistered source code.")
    bounded_text(url, 500)
    if not url:
        if require_url:
            raise ValueError("Source URL required for primary evidence.")
        return
    if any(c.isspace() for c in url) or "\\" in url:
        raise ValueError("Invalid source URL.")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        raise ValueError("Invalid source URL.") from None
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None or
            parts.password is not None or parts.fragment or port not in (None, 443)):
        raise ValueError("Invalid source URL.")
    hosts = entry.canonical_hosts if entry else DISCOVERY_HOSTS.get(code, ())
    if registered and parts.hostname not in hosts:
        raise ValueError("Source URL does not match the registered source.")


def check_hash(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
        raise ValueError("Invalid SHA-256 value.")


def check_reference(value):
    if value is not None and (type(value) is not int or not 0 < value <= 1_000_000_000):
        raise ValueError("Invalid page or paragraph reference.")


def check_chunks(chunks):
    if not isinstance(chunks, (list, tuple)) or not 0 < len(chunks) <= 20_000:
        raise ValueError("Invalid chunk collection.")
    for chunk in chunks:
        if (not isinstance(chunk, dict) or chunk.keys() - {"text", "chunk_type", "section_ref", "page_no", "paragraph_no"}
                or chunk.get("chunk_type", "section") not in CHUNK_TYPES):
            raise ValueError("Invalid chunk schema.")
        bounded_text(chunk.get("text"), 100_000, required=True)
        bounded_text(chunk.get("section_ref", ""), 240)
        check_reference(chunk.get("page_no"))
        check_reference(chunk.get("paragraph_no"))


def clean_payload(*fields):
    """Scan the decoded text and its canonical Unicode form."""
    text = unicodedata.normalize("NFKC", "\n".join(fields))
    # The scanner caps each input at 100k characters. Overlap scan windows so
    # appended or boundary-spanning instructions still reach the detector.
    return all(scan_untrusted_text(text[i:i + 100_000]).safe for i in range(0, len(text), 98_000))


def _snapshot(conn, doc_id):
    document = conn.execute("SELECT * FROM legal_documents WHERE id = ?", (doc_id,)).fetchone()
    chunks = conn.execute("SELECT * FROM legal_chunks WHERE doc_id = ? ORDER BY id", (doc_id,)).fetchall()
    return dict(document) if document else None, [dict(chunk) for chunk in chunks]


def _manifest(document, chunks, provenance):
    normalized = [unicodedata.normalize("NFKC", chunk["text"]).replace("\r\n", "\n").replace("\r", "\n")
                  for chunk in chunks]
    return {
        "document_sha256": document["sha256"] if document["raw_path"] else None,
        "document_binding": digest(document),
        "normalized_content_sha256": digest(normalized),
        "chunks": {chunk["id"]: digest(chunk) for chunk in chunks},
        "provenance": provenance,
        "extraction_version": EXTRACTION_VERSION,
        "index_version": INDEX_VERSION,
    }


def seal_document(db, conn, doc_id, provenance):
    document, chunks = _snapshot(conn, doc_id)
    manifest = _manifest(document, chunks, provenance)
    root = digest(manifest)
    event_id = db.append_event_in_transaction(
        conn, "evidence-integrity", "evidence_sealed", "Recorded legal evidence manifest.",
        {"document_id": doc_id, "manifest_sha256": root},
    )
    conn.execute("INSERT INTO legal_evidence_manifests VALUES (?, ?, ?, ?)", (doc_id, canonical_json(manifest), root, event_id))


def _original_matches(document):
    path = Path(document["raw_path"])
    if path.stem != document["sha256"]:
        return False
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_DOCUMENT_BYTES:
                return False
            data = source.read(MAX_DOCUMENT_BYTES + 1)
            return len(data) <= MAX_DOCUMENT_BYTES and hashlib.sha256(data).hexdigest() == document["sha256"]
    except OSError:
        return False


def _index_matches(conn, document, chunks):
    rows = conn.execute(
        "SELECT id, doc_id, collection, jurisdiction, section_ref, text FROM legal_chunks_fts WHERE doc_id = ?",
        (document["id"],),
    ).fetchall()
    expected = sorted(
        (c["id"], c["doc_id"], c["collection"], c["jurisdiction"],
         f"{document['citation']} {c['section_ref']}".strip(), c["text"]) for c in chunks
    )
    return sorted(tuple(row) for row in rows) == expected


def _verify(conn, document, chunks, sealed):
    try:
        manifest = json.loads(sealed["manifest_json"])
        if digest(manifest) != sealed["manifest_sha256"]:
            return "manifest_digest_mismatch"
        event = conn.execute(
            "SELECT * FROM execution_events WHERE event_id = ?",
            (sealed["audit_event_id"],),
        ).fetchone()
        if (not event or event["event_type"] != "evidence_sealed" or
                json.loads(event["details_json"]) != {"document_id": document["id"], "manifest_sha256": sealed["manifest_sha256"]}):
            return "audit_anchor_mismatch"
        event_payload = (
            f"{event['prev_hash']}|{event['event_id']}|{event['task_id'] or ''}|{event['agent_id']}|"
            f"{event['event_type']}|{event['summary']}|{event['details_json']}|{event['created_at']}"
        )
        if hashlib.sha256(event_payload.encode("utf-8")).hexdigest() != event["entry_hash"]:
            return "audit_event_digest_mismatch"
        if manifest.get("extraction_version") != EXTRACTION_VERSION or manifest.get("index_version") != INDEX_VERSION:
            return "stale_evidence_version"
        if _manifest(document, chunks, manifest["provenance"]) != manifest:
            return "document_or_chunk_mismatch"
        if document["raw_path"] and not _original_matches(document):
            return "original_digest_mismatch"
        if manifest["provenance"] != "external_bundle" and not _index_matches(conn, document, chunks):
            return "stale_or_modified_index"
    except (ValueError, TypeError, KeyError, AttributeError):
        return "invalid_manifest"
    return ""


def verified_hits(db, ranked, limit, context_window=0):
    """Return evidence and context from the same verified database snapshot."""
    accepted = []
    examined = {}
    mismatches = []
    if not ranked:
        return accepted
    with db.read_snapshot() as conn:
        migration_complete = False
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='corpus_migration' AND type='table'").fetchone():
            receipt = conn.execute(
                "SELECT e.* FROM corpus_migration m JOIN execution_events e ON e.event_id=m.completion_event_id "
                "WHERE m.singleton=1 AND m.state='complete' AND e.event_type='migration_completed'"
            ).fetchone()
            if not receipt or audit_event_digest(receipt) != receipt["entry_hash"]:
                return accepted
            migration_complete = True
        for hit in ranked:
            doc_id = hit["doc_id"]
            if doc_id not in examined:
                examined[doc_id] = None
                if conn.execute("SELECT 1 FROM legal_evidence_quarantine WHERE doc_id = ?", (doc_id,)).fetchone():
                    continue
                document, chunks = _snapshot(conn, doc_id)
                if not document or not document["integrity_ok"] or not document["injection_safe"] or document["collection"] == "quarantined":
                    continue
                sealed = conn.execute("SELECT * FROM legal_evidence_manifests WHERE doc_id = ?", (doc_id,)).fetchone()
                if not sealed:
                    continue  # Legacy rows require re-ingestion from a trusted source.
                reason = _verify(conn, document, chunks, sealed)
                if reason:
                    mismatches.append((doc_id, reason, sealed["audit_event_id"]))
                    continue
                manifest = json.loads(sealed["manifest_json"])
                if manifest["provenance"].startswith("migration_") and not migration_complete:
                    continue
                examined[doc_id] = document, {chunk["id"]: chunk for chunk in chunks}, manifest
            valid = examined[doc_id]
            if not valid:
                continue
            document, chunks, manifest = valid
            chunk = chunks.get(hit["id"])
            if not chunk or any(hit[k] != chunk[k] for k in hit.keys() & chunk.keys()):
                continue
            if any(hit[k] != document[k] for k in hit.keys() & document.keys() - chunk.keys()):
                continue
            result = dict(hit, evidence_integrity={
                **{k: v for k, v in manifest.items() if k != "chunks"},
                "chunk_sha256": manifest["chunks"][chunk["id"]],
            })
            if context_window > 0:
                index = int(chunk["id"].rsplit("_c", 1)[1])
                window = min(context_window, 2)
                result["context_chunks"] = [
                    {k: other[k] for k in ("id", "section_ref", "paragraph_no", "page_no", "text")}
                    for i in range(max(1, index - window), index + window + 1)
                    if i != index and (other := chunks.get(f"{doc_id}_c{i:04d}")) is not None
                ]
            accepted.append(result)
            if len(accepted) == limit:
                break
    if mismatches:
        with db.transaction() as conn:
            for doc_id, reason, event_id in mismatches:
                # A fresh seal installed after this read has its own audit event.
                added = conn.execute(
                    "INSERT OR IGNORE INTO legal_evidence_quarantine "
                    "SELECT doc_id, ? FROM legal_evidence_manifests WHERE doc_id = ? AND audit_event_id = ?",
                    (reason, doc_id, event_id),
                )
                if added.rowcount:
                    db.append_event_in_transaction(conn, "evidence-integrity", "evidence_quarantined",
                                                   "Rejected mismatched legal evidence.",
                                                   {"document_id": doc_id, "reason": reason})
    return accepted
