"""Versioned legal evidence ledger, multi-engine disagreement adjudicator,
blind Drive exchange payload sanitizer, and Operational Verification Centre snapshot.

Hard invariants:
- Blind import strips ALL proposer conclusions (verdict, rationale, confidence, status,
  gemini_conclusion, proposed_verdict, etc.) before passing claims to independent reviewers.
- Multi-engine adjudication NEVER majority-votes without authoritative primary-source evidence:
  any disagreement across engines becomes `quarantined_disagreement` for human/adjudicator review.
- Preserves prior ledger versions immutably (append-only version counter per claim_hash).
- Never fabricates live AI call counts, costs, or engine connectivity.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Sequence

from lexagent.db import Database, new_id, utc_now_iso
from lexagent.legal_rag import ensure_legal_engine_schema
from lexagent.security import redact_secrets

LEDGER_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS legal_ledger_entries (
    id TEXT PRIMARY KEY,
    claim_hash TEXT NOT NULL,
    ledger_version INTEGER NOT NULL,
    chapter_id TEXT NOT NULL,
    element_kind TEXT NOT NULL,
    claim_class TEXT NOT NULL,
    claim_text TEXT NOT NULL,
    status TEXT NOT NULL,
    prior_status TEXT NOT NULL DEFAULT '',
    change_reason TEXT NOT NULL DEFAULT '',
    inference_type TEXT NOT NULL DEFAULT 'deterministic_only',
    source_ref TEXT NOT NULL DEFAULT '',
    source_sha256 TEXT NOT NULL DEFAULT '',
    evidence_quote TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE (claim_hash, ledger_version)
);
CREATE INDEX IF NOT EXISTS idx_ledger_chapter_ver ON legal_ledger_entries(chapter_id, ledger_version);

CREATE TABLE IF NOT EXISTS canonical_curriculum_snapshots (
    id TEXT PRIMARY KEY,
    mission_id TEXT NOT NULL,
    repo TEXT NOT NULL,
    commit_sha TEXT NOT NULL,
    zip_sha256 TEXT NOT NULL DEFAULT '',
    is_live_production INTEGER NOT NULL DEFAULT 0,
    planned_chapters INTEGER NOT NULL DEFAULT 0,
    canonical_chapters INTEGER NOT NULL DEFAULT 0,
    review_entries INTEGER NOT NULL DEFAULT 0,
    overlap_entries INTEGER NOT NULL DEFAULT 0,
    review_only_entries INTEGER NOT NULL DEFAULT 0,
    any_material_chapters INTEGER NOT NULL DEFAULT 0,
    no_material_chapters INTEGER NOT NULL DEFAULT 0,
    partial_review_count INTEGER NOT NULL DEFAULT 0,
    missing_through_phase10_json TEXT NOT NULL DEFAULT '[]',
    meta_json TEXT NOT NULL DEFAULT '{}',
    recorded_at TEXT NOT NULL,
    UNIQUE (repo, commit_sha)
);

CREATE TABLE IF NOT EXISTS external_engine_reviews (
    id TEXT PRIMARY KEY,
    engine TEXT NOT NULL,
    package_id TEXT NOT NULL,
    reviewed_count INTEGER NOT NULL DEFAULT 0,
    pending_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    blocker TEXT NOT NULL DEFAULT '',
    model_id TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    UNIQUE (engine, package_id)
);
"""

# Keys structurally stripped when importing blind-review packages (e.g., Gemini Mission 004)
_PROPOSER_CONCLUSION_KEYS = frozenset({
    "verdict", "gemini_verdict", "gemini_conclusion", "conclusion", "rationale",
    "gemini_rationale", "confidence", "gemini_confidence", "proposer_verdict",
    "stage1", "stage1_verdict", "expected_verdict", "proposed_status",
    "ai_assessment", "severity", "is_correct", "status", "error_found",
    "correction", "proposed_correction", "proposed_english", "proposed_punjabi",
})


def ensure_ledger_schema(db: Database) -> None:
    ensure_legal_engine_schema(db)
    with db.transaction() as conn:
        for stmt in LEDGER_SCHEMA_SQL.split(";"):
            clean = stmt.strip()
            if clean:
                conn.execute(clean)


def sanitize_blind_claim_record(raw: Dict[str, Any], *, package_id: str = "") -> Dict[str, Any]:
    """Strip EVERY proposer/Gemini conclusion field before blind independent verification."""
    cleaned: Dict[str, Any] = {}
    stripped_keys: List[str] = []
    for k, v in raw.items():
        kl = str(k).strip().lower()
        if kl in _PROPOSER_CONCLUSION_KEYS or kl.startswith(("gemini_", "proposer_", "expected_")):
            stripped_keys.append(str(k))
            continue
        cleaned[str(k)] = v

    claim_text = str(
        cleaned.get("claim_text")
        or cleaned.get("original_legal_claim")
        or cleaned.get("claim")
        or cleaned.get("statement")
        or cleaned.get("original_text")
        or cleaned.get("text")
        or ""
    ).strip()
    claim_text = redact_secrets(claim_text)[:2000]
    norm = " ".join(claim_text.lower().split())
    claim_hash = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24] if norm else ""
    claim_id = str(cleaned.get("claim_id") or cleaned.get("id") or f"blind_{claim_hash[:12]}")[:80]
    return {
        "claim_id": claim_id,
        "claim_hash": claim_hash,
        "package_id": package_id,
        "claim_text": claim_text,
        "category": str(cleaned.get("category") or "statutory_statement")[:60],
        "chapter_id": str(cleaned.get("chapter_id") or cleaned.get("chapter") or "")[:80],
        "repo": str(cleaned.get("repo") or "")[:120],
        "file_path": str(cleaned.get("file_path") or "")[:200],
        "jurisdiction": str(cleaned.get("jurisdiction") or "India")[:40],
        "punjabi_text": redact_secrets(str(cleaned.get("punjabi_text") or ""))[:1500],
        "blind_to_proposer": True,
        "stripped_conclusion_fields": sorted(stripped_keys),
    }


def classify_chapter_segment(text: str, element_kind: str = "paragraph") -> str:
    """Separate UI heading noise, educational examples & Q&A prompts from legal propositions."""
    t = " ".join((text or "").split()).strip()
    low = t.lower()
    words = t.split()
    # 1. UI / Table headings (short, label-like, no verb/rule proposition)
    has_statute_clause = bool(re.search(r"\b(shall|may|must|cannot|barred|entitled|liable|prohibited|enforceable|rejected|granted|refused|years?|days?|within|unless|provided|under\s+sec|under\s+order|u/s|means)\b", low))
    if len(words) <= 6 and not has_statute_clause and not t.endswith("."):
        return "ui_heading_noise"
    if re.fullmatch(r"(?:type of injunction.*|practical punjab example|limitation analysis.*|common mistake|key takeaway|quick checklist|overview|summary|notes?|references?)[☆:\s]*", low):
        return "ui_heading_noise"
    if re.search(r"☆\s*$", t) and len(words) <= 12 and not has_statute_clause:
        return "ui_heading_noise"
    # 2. Practice Q&A prompts / MCQs
    if element_kind == "mcq" or (t.endswith("?") and len(words) <= 35) or re.search(r"\(key\s*:|question\s+\d+|correct\s+answer", low):
        return "practice_prompt_qa"
    # 3. Educational / hypothetical examples & illustrations
    if re.search(r"\b(illustration|example\s*:|suppose\s+[ab]\b|for\s+example|e\.g\.,|imagine\s+|sample\s+plaint|specimen|model\s+draft|hypothetical|case\s+study|practical\s+example)\b", low):
        return "educational_example"
    if element_kind == "specimen":
        return "educational_example"
    return "substantive_legal_proposition"


def record_ledger_entry(
    db: Database,
    *,
    claim_hash: str,
    ledger_version: int,
    chapter_id: str,
    element_kind: str,
    claim_class: str,
    claim_text: str,
    status: str,
    prior_status: str = "",
    change_reason: str = "",
    inference_type: str = "deterministic_only",
    source_ref: str = "",
    source_sha256: str = "",
    evidence_quote: str = "",
    task_id: str = "",
) -> str:
    """Append an immutable versioned ledger entry (never overwrites prior version)."""
    ensure_ledger_schema(db)
    entry_id = new_id("led")
    db.execute(
        "INSERT OR IGNORE INTO legal_ledger_entries ("
        "id, claim_hash, ledger_version, chapter_id, element_kind, claim_class, claim_text, "
        "status, prior_status, change_reason, inference_type, source_ref, source_sha256, evidence_quote, task_id, created_at"
        ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            entry_id, claim_hash, int(ledger_version), chapter_id[:80], element_kind[:40],
            claim_class[:40], redact_secrets(claim_text)[:1200], status[:60],
            prior_status[:60], redact_secrets(change_reason)[:400], inference_type[:40],
            source_ref[:200], source_sha256[:64], redact_secrets(evidence_quote)[:500],
            task_id[:60], utc_now_iso(),
        ),
    )
    return entry_id


def adjudicate_multi_engine_reviews(
    claim_text: str,
    reviews: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Combine independent engine reviews (LexAgent, LexVerify, Qwen) strictly by evidence.

    Rules:
    - Engines with no primary-source evidence (`evidence_sha256` empty or `abstain`) do NOT vote.
    - Never majority-votes past a material disagreement: conflicting positive vs negative verdicts
      ALWAYS produce `quarantined_disagreement`.
    - Agreement ONLY yields `corroborated_pending_owner_approval` when >= 2 engines cite
      non-empty SHA-256-backed evidence (overlapping source hashes flagged explicitly).
    """
    substantive = []
    disconnected = []
    abstained = []
    for r in reviews:
        eng = str(r.get("engine") or "unknown")
        if r.get("engine_connected") is False or r.get("status") == "not_configured":
            disconnected.append(eng)
            continue
        verdict = str(r.get("verdict") or "abstain").strip().lower()
        shas = {str(s).strip().lower() for s in (r.get("evidence_sha256s") or []) if len(str(s).strip()) >= 16}
        if verdict in {"abstain", "abstained_insufficient_evidence", "unknown"} or not shas:
            abstained.append({"engine": eng, "verdict": verdict, "evidence_count": len(shas)})
            continue
        substantive.append({"engine": eng, "verdict": verdict, "evidence_sha256s": shas, "model_id": str(r.get("model_id") or "")})

    if not substantive:
        return {
            "claim_text": claim_text[:300],
            "final_status": "abstained_insufficient_evidence",
            "reason": "No connected engine supplied SHA-256-backed primary-source evidence.",
            "evidence_overlap": [],
            "disconnected_engines": disconnected,
            "abstained_engines": abstained,
            "publication_allowed": False,
        }

    pos_tags = {"supported", "verified_primary_source", "verified_local_corpus_pending_authenticity"}
    neg_tags = {"contradicted", "rejected_contradicted", "discrepancy_missing_exception", "discrepancy_detected", "outdated_law", "outdated_law_flagged", "discrepancy_bilingual"}
    pos_engs = [s["engine"] for s in substantive if s["verdict"] in pos_tags]
    neg_engs = [s["engine"] for s in substantive if s["verdict"] in neg_tags]
    all_sets = [s["evidence_sha256s"] for s in substantive]
    shared_shas = sorted(set.intersection(*all_sets)) if len(all_sets) >= 2 else []

    if pos_engs and neg_engs:
        return {
            "claim_text": claim_text[:300],
            "final_status": "quarantined_disagreement",
            "reason": f"Independent reviewers disagreed (supported={pos_engs} vs flagged/rejected={neg_engs}); majority voting is forbidden.",
            "evidence_overlap": shared_shas,
            "disconnected_engines": disconnected,
            "abstained_engines": abstained,
            "publication_allowed": False,
        }
    if neg_engs:
        return {
            "claim_text": claim_text[:300],
            "final_status": "discrepancy_flagged_for_review",
            "reason": f"Flagged by {neg_engs} with primary-source evidence.",
            "evidence_overlap": shared_shas,
            "disconnected_engines": disconnected,
            "abstained_engines": abstained,
            "publication_allowed": False,
        }
    if len(pos_engs) >= 2 and shared_shas:
        return {
            "claim_text": claim_text[:300],
            "final_status": "corroborated_pending_owner_approval",
            "reason": f"Corroborated independently by {pos_engs} over overlapping SHA-256 evidence.",
            "evidence_overlap": shared_shas,
            "disconnected_engines": disconnected,
            "abstained_engines": abstained,
            "publication_allowed": False,
        }
    return {
        "claim_text": claim_text[:300],
        "final_status": "single_engine_pending_corroboration",
        "reason": f"Supported only by {pos_engs} (requires independent corroboration and owner approval).",
        "evidence_overlap": shared_shas,
        "disconnected_engines": disconnected,
        "abstained_engines": abstained,
        "publication_allowed": False,
    }


def record_canonical_snapshot(
    db: Database,
    *,
    mission_id: str,
    repo: str,
    commit_sha: str,
    planned_chapters: int,
    canonical_chapters: int,
    review_entries: int,
    overlap_entries: int,
    review_only_entries: int,
    any_material_chapters: int,
    no_material_chapters: int,
    partial_review_count: int,
    missing_through_phase10: Sequence[int] = (),
    zip_sha256: str = "",
    is_live_production: bool = False,
    meta: Optional[Dict[str, Any]] = None,
) -> str:
    ensure_ledger_schema(db)
    sid = new_id("csnap")
    db.execute(
        "INSERT OR REPLACE INTO canonical_curriculum_snapshots ("
        "id, mission_id, repo, commit_sha, zip_sha256, is_live_production, planned_chapters, canonical_chapters, "
        "review_entries, overlap_entries, review_only_entries, any_material_chapters, no_material_chapters, "
        "partial_review_count, missing_through_phase10_json, meta_json, recorded_at"
        ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            sid, mission_id[:60], repo[:160], commit_sha[:64], zip_sha256[:64],
            1 if is_live_production else 0, int(planned_chapters), int(canonical_chapters),
            int(review_entries), int(overlap_entries), int(review_only_entries),
            int(any_material_chapters), int(no_material_chapters), int(partial_review_count),
            json.dumps(list(missing_through_phase10)), json.dumps(meta or {}), utc_now_iso(),
        ),
    )
    return sid


def record_engine_review_status(
    db: Database,
    *,
    engine: str,
    package_id: str,
    reviewed_count: int,
    pending_count: int,
    status: str,
    blocker: str = "",
    model_id: str = "",
) -> str:
    ensure_ledger_schema(db)
    eid = new_id("erev")
    db.execute(
        "INSERT OR REPLACE INTO external_engine_reviews ("
        "id, engine, package_id, reviewed_count, pending_count, status, blocker, model_id, updated_at"
        ") VALUES (?,?,?,?,?,?,?,?,?)",
        (
            eid, engine[:60], package_id[:80], int(reviewed_count), int(pending_count),
            status[:60], redact_secrets(blocker)[:300], model_id[:100], utc_now_iso(),
        ),
    )
    return eid


def verification_centre_snapshot(db: Database) -> Dict[str, Any]:
    """Operational Verification Centre payload grounded solely in recorded DB rows.

    Strictly separates availability, completeness, processing, legal verification,
    disputes, pending independent reviews, genuine AI calls, cost, and publication auth.
    """
    ensure_legal_engine_schema(db)
    ensure_ledger_schema(db)

    docs = db.query_all(
        "SELECT id, source_code, title, doc_kind, collection, hierarchy_rank, sha256, ocr_required, authenticity_confirmed, signature_json, meta_json "
        "FROM legal_documents ORDER BY retrieved_at DESC LIMIT 200"
    )
    claims_by_status = {
        r["status"]: int(r["cnt"])
        for r in db.query_all("SELECT status, COUNT(*) AS cnt FROM legal_claims GROUP BY status")
    }
    total_claims = sum(claims_by_status.values())
    discrepancies = (
        claims_by_status.get("discrepancy_detected", 0)
        + claims_by_status.get("outdated_law_flagged", 0)
        + claims_by_status.get("rejected_contradicted", 0)
    )
    disagreements = claims_by_status.get("quarantined_disagreement", 0)
    verified_primary = claims_by_status.get("verified_primary_source", 0)
    verified_pending_auth = claims_by_status.get("verified_local_corpus_pending_authenticity", 0)
    verified_total = verified_primary + verified_pending_auth
    unresolved = claims_by_status.get("abstained_insufficient_evidence", 0)
    non_abstained_processed = total_claims - unresolved

    chapters_rows = db.query_all("SELECT chapter_id, status, COUNT(*) AS cnt FROM legal_claims GROUP BY chapter_id, status")
    chapters: Dict[str, Dict[str, int]] = {}
    for r in chapters_rows:
        chapters.setdefault(r["chapter_id"] or "unassigned", {})[r["status"]] = int(r["cnt"])

    corrections = db.query_all(
        "SELECT id, chapter_id, severity, review_outcome, proposed_english, proposed_punjabi "
        "FROM legal_corrections ORDER BY updated_at DESC LIMIT 50"
    )
    # Real recorded model calls & cost (never fabricated)
    live_calls = 0
    total_cost_inr = 0.0
    row = db.query_one(
        "SELECT COUNT(*) AS c, COALESCE(SUM(COALESCE(estimated_cost_inr, 0.0)), 0.0) AS cost "
        "FROM usage_ledger WHERE COALESCE(provider, '') != '' AND LOWER(provider) != 'deterministic'"
    )
    if row:
        live_calls = int(row["c"])
        total_cost_inr = round(float(row["cost"] or 0.0), 4)

    agents_active = 0
    ar = db.query_one(
        "SELECT COUNT(*) AS c FROM ("
        "  SELECT from_agent AS a FROM agent_messages WHERE COALESCE(from_agent, '') != '' "
        "  UNION "
        "  SELECT to_agent AS a FROM agent_messages WHERE COALESCE(to_agent, '') != ''"
        ")"
    )
    if ar:
        agents_active = int(ar["c"])

    snap_row = db.query_one("SELECT * FROM canonical_curriculum_snapshots ORDER BY recorded_at DESC LIMIT 1")
    if snap_row:
        planned = int(snap_row["planned_chapters"]) or 1
        cur_avail = {
            "recorded": True,
            "mission_id": snap_row["mission_id"],
            "repo": snap_row["repo"],
            "commit_sha": snap_row["commit_sha"],
            "zip_sha256": snap_row["zip_sha256"],
            "is_live_production": bool(snap_row["is_live_production"]),
            "planned_chapters": int(snap_row["planned_chapters"]),
            "canonical_chapters": int(snap_row["canonical_chapters"]),
            "review_entries": int(snap_row["review_entries"]),
            "overlap_entries": int(snap_row["overlap_entries"]),
            "review_only_entries": int(snap_row["review_only_entries"]),
            "any_material_chapters": int(snap_row["any_material_chapters"]),
            "no_material_chapters": int(snap_row["no_material_chapters"]),
            "pct_canonical": round((int(snap_row["canonical_chapters"]) / planned) * 100.0, 1),
            "pct_any_material": round((int(snap_row["any_material_chapters"]) / planned) * 100.0, 1),
            "pct_no_material": round((int(snap_row["no_material_chapters"]) / planned) * 100.0, 1),
        }
        ms_meta = json.loads(snap_row["meta_json"] or "{}")
        ms_complete = {
            "recorded": True,
            "partial_review_count": int(snap_row["partial_review_count"]),
            "missing_through_phase10": json.loads(snap_row["missing_through_phase10_json"] or "[]"),
            "full_body_audited": bool(ms_meta.get("full_body_audited", False)),
            "note": str(ms_meta.get("completeness_note", "Availability does not imply full manuscript completeness or legal accuracy.")),
        }
    else:
        cur_avail = {"recorded": False}
        ms_complete = {"recorded": False}

    eng_rows = db.query_all(
        "SELECT engine, package_id, reviewed_count, pending_count, status, blocker, model_id, updated_at "
        "FROM external_engine_reviews ORDER BY engine ASC"
    )
    pending_ind_reviews = {
        "total_pending": sum(int(e["pending_count"]) for e in eng_rows),
        "total_reviewed": sum(int(e["reviewed_count"]) for e in eng_rows),
        "by_engine": [dict(e) for e in eng_rows],
    }

    ledger_cnt = int((db.query_one("SELECT COUNT(*) AS c FROM legal_ledger_entries") or {"c": 0})["c"])
    pct = lambda n: round((n / total_claims) * 100.0, 1) if total_claims else 0.0

    source_summary = []
    for d in docs[:40]:
        meta = json.loads(d.get("meta_json") or "{}")
        sig = json.loads(d.get("signature_json") or "{}")
        source_summary.append({
            "source_code": d["source_code"],
            "title": d["title"][:120],
            "doc_kind": d["doc_kind"],
            "collection": d["collection"],
            "legislative_status": meta.get("legislative_status", ""),
            "sha256": d["sha256"][:16],
            "ocr_required": bool(d["ocr_required"]),
            "authenticity_confirmed": bool(d["authenticity_confirmed"]),
            "sig_as_served_valid": bool((sig.get("as_served") or {}).get("valid")),
            "revocation_checked": bool(sig.get("revocation_checked", False)),
        })

    return {
        "generated_at": utc_now_iso(),
        "processing_is_not_legal_accuracy": True,
        "curriculum_availability": cur_avail,
        "manuscript_completeness": ms_complete,
        "claims_processed": {
            "total_claims": total_claims,
            "non_abstained_processed": non_abstained_processed,
            "abstained_unresolved": unresolved,
            "processing_coverage_pct": pct(non_abstained_processed),
            "unresolved_pct": pct(unresolved),
            "note": "Processing coverage measures attempted verdicts only, NOT legal accuracy.",
        },
        "legally_verified_claims": {
            "verified_primary_source": verified_primary,
            "verified_local_pending_authenticity": verified_pending_auth,
            "legal_accuracy_verified_pct": None,
            "note": "Confirmed live-LLM + primary-source authenticated percentage remains unestablished until external review.",
        },
        "disputed_claims": {
            "discrepancies": discrepancies,
            "quarantined_disagreements": disagreements,
            "total_disputed": discrepancies + disagreements,
        },
        "pending_independent_reviews": pending_ind_reviews,
        "inference_mode": "live_llm_recorded" if live_calls > 0 else "deterministic_only",
        "genuine_model_calls": live_calls,
        "agents_participating": agents_active,
        "chapters_reviewed": len(chapters),
        "chapters": chapters,
        # Backwards-compatible summary counters (explicitly processing-scoped)
        "total_claims": total_claims,
        "verified_pending_authenticity": verified_total,
        "discrepancies": discrepancies,
        "disagreements": disagreements,
        "unresolved_abstained": unresolved,
        "completion_pct": pct(non_abstained_processed),
        "unresolved_pct": pct(unresolved),
        "claims_by_status": claims_by_status,
        "ledger_entries": ledger_cnt,
        "official_sources_count": len(docs),
        "official_sources": source_summary,
        "proposed_corrections_count": len(corrections),
        "proposed_corrections": corrections[:20],
        "free_tier_only": True,
        "estimated_cost_inr": total_cost_inr,
        "publication_allowed": False,
    }
