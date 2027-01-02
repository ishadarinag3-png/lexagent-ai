"""Interoperable evidence schema & deduplicating exchange adapter for external legal engines
(LexVerify Indian Law Engine & Qwen Legal Verification Agent).

Design invariants:
- Single canonical evidence envelope (`lexagent.legal.evidence.v1`) keyed by
  `canonical_uid = sha256(source_code | neutral_citation | doc_sha256)` so collaborating
  engines share verified records WITHOUT duplicating databases or re-downloading PDFs.
- Imported records default to `collection='unverified_discovery'`, `authenticity_confirmed=False`,
  and `publication_allowed=False`. Prompt-injected text is automatically routed to `quarantined`.
- Preserves provenance (`origin_engine`, `inference_type`, `model_id`, `response_id`, `sha256`).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional

from lexagent.db import Database, new_id, utc_now_iso
from lexagent.evidence_integrity import (
    DOC_KINDS, bounded_text, check_hash, check_reference, check_source, clean_payload, digest, seal_document,
)
from lexagent.legal_rag import COLLECTIONS, ensure_legal_engine_schema
from lexagent.security import redact_secrets, scan_untrusted_text

SCHEMA_VERSION = "lexagent.legal.evidence.v1"

EVIDENCE_SCHEMA_SPEC: Dict[str, Any] = {
    "schema_version": SCHEMA_VERSION,
    "compatible_engines": ["lexagent-ai", "lexverify-indian-law", "qwen-legal-verifier"],
    "canonical_key_formula": "sha256(lower(source_code)|lower(neutral_citation)|lower(pdf_sha256))",
    "required_document_fields": [
        "canonical_uid",
        "source_code",
        "title",
        "doc_kind",
        "official_url",
        "sha256",
        "jurisdiction",
        "origin_engine",
    ],
    "optional_document_fields": [
        "neutral_citation",
        "case_number",
        "decision_date",
        "effective_date",
        "judicial_kind",
        "ocr_engine",
        "authenticity_confirmed",
        "integrity_only_not_authenticity",
        "subsequent_treatment",
        "evidence_spans",
    ],
    "publication_gate": "Imported records always enter unverified_discovery or quarantined with publication_allowed=false.",
}


def compute_canonical_uid(source_code: str, neutral_citation: str, pdf_sha256: str) -> str:
    payload = f"{(source_code or '').strip().lower()}|{(neutral_citation or '').strip().lower()}|{(pdf_sha256 or '').strip().lower()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def export_evidence_bundle(db: Database, *, collection: str = "authoritative_source", limit: int = 200) -> Dict[str, Any]:
    """Export canonical deduplicated evidence envelopes for LexVerify / Qwen consumption."""
    ensure_legal_engine_schema(db)
    if collection not in COLLECTIONS:
        raise ValueError(f"Unknown collection '{collection}'.")
    docs = db.query_all(
        "SELECT id, canonical_key, sha256, source_code, official_url, title, doc_kind, collection, "
        "jurisdiction, citation, publication_date, effective_date, version, supersedes_id, "
        "integrity_ok, authenticity_confirmed, injection_safe, ocr_required, treatment_status, meta_json "
        "FROM legal_documents WHERE collection = ? AND NOT EXISTS "
        "(SELECT 1 FROM legal_evidence_quarantine q WHERE q.doc_id = legal_documents.id) "
        "ORDER BY retrieved_at DESC LIMIT ?",
        (collection, max(1, min(limit, 1000))),
    )
    records: List[Dict[str, Any]] = []
    for d in docs:
        meta = json.loads(d.get("meta_json") or "{}")
        claimed = meta.get("claimed_document_sha256")
        wire_sha = claimed if d["canonical_key"].startswith("interop-") and claimed else d["sha256"]
        uid = compute_canonical_uid(d["source_code"], d["citation"], wire_sha)
        records.append({
            "schema_version": SCHEMA_VERSION,
            "canonical_uid": uid,
            "origin_engine": "lexagent-ai",
            "doc_id": d["id"],
            "source_code": d["source_code"],
            "title": d["title"],
            "doc_kind": d["doc_kind"],
            "official_url": d["official_url"],
            "sha256": wire_sha,
            "neutral_citation": d["citation"] or "unavailable",
            "decision_date": d["publication_date"],
            "effective_date": d["effective_date"],
            "jurisdiction": d["jurisdiction"],
            "version": int(d["version"] or 1),
            "ocr_required": bool(d["ocr_required"]),
            "ocr_engine": meta.get("ocr_engine", ""),
            "integrity_ok": False,
            "integrity_verification": "not_checked_on_export",
            "integrity_only_not_authenticity": True,
            "authenticity_confirmed": False,
            "subsequent_treatment": d["treatment_status"] or "unknown_incomplete",
            "publication_allowed": False,
        })
    return {
        "schema_version": SCHEMA_VERSION,
        "exported_at": utc_now_iso(),
        "origin_engine": "lexagent-ai",
        "collection": collection,
        "count": len(records),
        "records": records,
    }


def import_evidence_bundle(
    db: Database,
    bundle: Dict[str, Any],
    *,
    rag: Any = None,
) -> Dict[str, Any]:
    """Import deduplicated evidence envelopes from LexVerify or Qwen (never auto-publishes)."""
    ensure_legal_engine_schema(db)
    if bundle.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"Unsupported schema_version '{bundle.get('schema_version')}' (expected '{SCHEMA_VERSION}').")
    records = bundle.get("records")
    if not isinstance(records, list) or len(records) > 500:
        raise ValueError("Bundle requires a list of up to 500 records.")
    default_origin = bounded_text(bundle.get("origin_engine", "external"), 60, required=True)

    imported = 0
    duplicates = 0
    quarantined = 0
    rejected = 0
    results: List[Dict[str, Any]] = []
    now = utc_now_iso()

    for rec in records:
        try:
            if not isinstance(rec, dict):
                raise ValueError
            if (rec.get("schema_version", SCHEMA_VERSION) != SCHEMA_VERSION or
                    rec.get("publication_allowed", False) is not False or
                    rec.get("authenticity_confirmed", False) is not False or
                    rec.get("collection", "unverified_discovery") not in ("unverified_discovery", "quarantined")):
                raise ValueError
            sha = rec.get("sha256")
            check_hash(sha)
            src = rec.get("source_code")
            url = rec.get("official_url", "")
            check_source(src, url)
            title = bounded_text(rec.get("title"), 300, required=True)
            kind = rec.get("doc_kind")
            if kind not in DOC_KINDS:
                raise ValueError
            cite = bounded_text(rec.get("neutral_citation", ""), 120)
            cite = "" if cite == "unavailable" else cite
            uid = compute_canonical_uid(src, cite, sha)
            if rec.get("canonical_uid", uid) != uid:
                raise ValueError
            for field, size, default in (
                ("jurisdiction", 40, "India"), ("case_number", 120, ""),
                ("decision_date", 32, ""), ("effective_date", 32, ""),
                ("origin_engine", 60, default_origin), ("inference_type", 60, "external_unverified"),
                ("model_id", 80, ""), ("response_id", 120, ""),
            ):
                bounded_text(rec.get(field, default), size, required=bool(default))
            spans = rec.get("evidence_spans", [])
            if not isinstance(spans, list) or len(spans) > 20:
                raise ValueError
            for span in spans:
                if not isinstance(span, dict):
                    raise ValueError
                bounded_text(span.get("quote"), 4000, required=True)
                bounded_text(span.get("section_ref", ""), 120)
                check_reference(span.get("page_no"))
                check_reference(span.get("paragraph_no"))
        except (ValueError, TypeError):
            rejected += 1
            results.append({"status": "rejected_invalid_schema"})
            continue
        # A claimed original checksum cannot reserve a primary document's identity.
        bundle_sha = digest({"namespace": "external_bundle", "canonical_uid": uid})
        existing = db.query_one("SELECT id FROM legal_documents WHERE sha256 = ?", (bundle_sha,))
        if existing:
            duplicates += 1
            results.append({"status": "duplicate_skipped", "doc_id": existing["id"], "sha256": sha})
            continue
        span_text = "\n".join(f"{span.get('section_ref', '')} {span['quote']}" for span in spans)
        scan = scan_untrusted_text(f"{title}\n{cite}\n{span_text}")
        safe = scan.safe and clean_payload(title, cite, span_text)
        target_col = "quarantined" if not safe else rec.get("collection", "unverified_discovery")
        if target_col == "quarantined":
            quarantined += 1
        doc_id = new_id("ldoc")
        meta = {
            "canonical_uid": uid,
            "claimed_document_sha256": sha,
            "origin_engine": rec.get("origin_engine", default_origin),
            "inference_type": str(rec.get("inference_type") or "external_unverified")[:60],
            "model_id": str(rec.get("model_id") or "")[:80],
            "response_id": str(rec.get("response_id") or "")[:120],
            "injection_findings": list(scan.findings),
            "publication_allowed": False,
        }
        with db.transaction() as conn:
            existing = conn.execute("SELECT id FROM legal_documents WHERE sha256 = ?", (bundle_sha,)).fetchone()
            if existing:
                duplicates += 1
                quarantined -= int(target_col == "quarantined")
                results.append({"status": "duplicate_skipped", "doc_id": existing["id"], "sha256": sha})
                continue
            conn.execute(
                "INSERT INTO legal_documents ("
                "id, canonical_key, sha256, trimmed_sha256, source_code, official_url, title, doc_kind, collection, "
                "jurisdiction, citation, case_number, publication_date, effective_date, retrieved_at, version, supersedes_id, "
                "raw_path, integrity_ok, authenticity_confirmed, injection_safe, ocr_required, hierarchy_rank, treatment_status, signature_json, meta_json"
                ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,'','',1,0,?,0,10,?,'{}',?)",
                (
                    doc_id,
                    f"interop-{uid[:16]}",
                    bundle_sha,
                    "",
                    src,
                    str(rec.get("official_url") or "")[:500],
                    redact_secrets(title),
                    kind,
                    target_col,
                    str(rec.get("jurisdiction") or "India")[:40],
                    cite[:120],
                    str(rec.get("case_number") or "")[:120],
                    str(rec.get("decision_date") or "")[:32],
                    str(rec.get("effective_date") or "")[:32],
                    now,
                    int(safe),
                    "unknown_incomplete",
                    json.dumps(meta),
                ),
            )
            if target_col != "quarantined":
                for i, sp in enumerate(spans[:20], start=1):
                    q = redact_secrets(str(sp.get("quote") or "")).strip()
                    if not q:
                        continue
                    cid = f"{doc_id}_c{i:04d}"
                    sec_ref = str(sp.get("section_ref") or "")[:120]
                    conn.execute(
                        "INSERT INTO legal_chunks (id, doc_id, collection, chunk_type, section_ref, paragraph_no, page_no, jurisdiction, effective_date, hierarchy_rank, text) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (cid, doc_id, target_col, "paragraph", sec_ref, sp.get("paragraph_no"), sp.get("page_no"), str(rec.get("jurisdiction") or "India")[:40], str(rec.get("effective_date") or "")[:32], 10, q),
                    )
            seal_document(db, conn, doc_id, "external_bundle")
        imported += 1
        results.append({"status": f"imported_{target_col}", "doc_id": doc_id, "canonical_uid": uid, "sha256": sha})

    return {
        "schema_version": SCHEMA_VERSION,
        "imported": imported,
        "duplicates_skipped": duplicates,
        "quarantined": quarantined,
        "rejected": rejected,
        "publication_allowed": False,
        "results": results,
    }


def dispatch_cross_engine_verification(
    claim_text: str,
    *,
    jurisdiction: str = "India",
    as_of_date: str = "",
    lexverify_url: str = "",
    qwen_url: str = "",
    allowed_hosts: tuple[str, ...] = (),
    timeout_seconds: float = 12.0,
) -> Dict[str, Any]:
    """Send a BLIND claim payload to configured LexVerify and/or Qwen HTTP endpoints.

    Never fabricates engine responses: unconfigured endpoints return
    `engine_connected=False, status='not_configured'`. Never passes Stage-1 conclusions.
    """
    import httpx
    from lexagent.security import validate_outbound_url

    blind_payload = {
        "schema_version": SCHEMA_VERSION,
        "mode": "blind_independent_review",
        "claim_text": redact_secrets(claim_text)[:2000],
        "jurisdiction": jurisdiction,
        "as_of_date": as_of_date,
        "require_primary_source_evidence": True,
        "publication_allowed": False,
    }

    engines: Dict[str, Dict[str, Any]] = {}
    for name, raw_url in (("lexverify-indian-law", lexverify_url), ("qwen-legal-verifier", qwen_url)):
        url = (raw_url or "").strip()
        if not url:
            engines[name] = {
                "engine_connected": False,
                "status": "not_configured",
                "detail": f"No endpoint URL configured for {name} (env unset / repository not shared).",
            }
            continue
        try:
            safe_url = validate_outbound_url(url, allowed_hosts, resolve_dns=True)
            with httpx.Client(timeout=timeout_seconds, verify=True, follow_redirects=False) as client:
                resp = client.post(safe_url, json=blind_payload)
            if resp.status_code != 200:
                engines[name] = {
                    "engine_connected": False,
                    "status": f"http_{resp.status_code}",
                    "detail": redact_secrets(resp.text)[:240],
                }
            else:
                body = resp.json()
                engines[name] = {
                    "engine_connected": True,
                    "status": str(body.get("verdict") or "received"),
                    "blind_to_proposer": True,
                    "evidence_count": len(body.get("evidence_spans") or []),
                    "model_id": str(body.get("model_id") or "")[:80],
                    "response_id": str(body.get("response_id") or "")[:120],
                    "publication_allowed": False,
                }
        except Exception as exc:
            engines[name] = {
                "engine_connected": False,
                "status": "error",
                "detail": redact_secrets(str(exc))[:240],
            }

    connected = sum(1 for e in engines.values() if e.get("engine_connected"))
    return {
        "schema_version": SCHEMA_VERSION,
        "blind_to_proposer": True,
        "connected_engines": connected,
        "engines": engines,
        "publication_allowed": False,
    }

