"""P6 human review dashboard (Sprint 05) — local-only, stdlib only, Rs.0.

Purpose: let a human reviewer (Babbu / Sim) inspect Pilot-100 claims with
their primary evidence, discrepancy rationale and proposed draft correction,
and record approve / reject / request-evidence decisions with a complete,
append-only audit history.

Hard invariants
---------------
- ``publication_allowed`` is ALWAYS False. Approving a claim records a human
  review decision only; it never publishes, never edits the manuscript, and
  there is deliberately NO publish endpoint, action or CLI verb.
- Originals preserved: claim/evidence source files are opened read-only and
  never written. Decisions live in a separate local SQLite database.
- Local-only, no auth claims: the HTTP server refuses any non-loopback bind.
  There is no login and none is implied — anyone with local access to the
  machine/port can review, so run it only on a trusted machine.
- CSRF: no cookies are used at all. Mutations require a per-process random
  token in the ``X-CSRF-Token`` header (a custom header forces a CORS
  preflight, and no CORS headers are ever emitted), plus loopback Host and,
  when present, same-origin Origin/Referer checks. This avoids wiring into
  the deployed FastAPI app's cookie/CSRF session machinery (``lexagent/api.py``)
  for a tool that must never be deployed.
- XSS: claim/evidence text is untrusted. The browser UI renders it only via
  ``textContent``; the server-side HTML renderer escapes every field with
  ``html.escape``. Source URLs are shown as text, never as live links, unless
  they are plain http(s) (and then with rel="noopener noreferrer").

Run locally (from repo root):
    python3 -m lexagent.review_dashboard serve
    # then open http://127.0.0.1:8765/

CLI (no server needed):
    python3 -m lexagent.review_dashboard list --chapter 76
    python3 -m lexagent.review_dashboard show P100-CH76-18
    python3 -m lexagent.review_dashboard decide P100-CH76-18 approve --reviewer Babbu --note "..."
    python3 -m lexagent.review_dashboard history P100-CH76-18
    python3 -m lexagent.review_dashboard export --out /tmp/review-export.json
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import html
import io
import ipaddress
import json
import secrets
import sqlite3
import sys
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import parse_qs, unquote, urlparse

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CLAIMS = ROOT_DIR / "data" / "pilot100" / "claims.jsonl"
DEFAULT_EVIDENCE = ROOT_DIR / "data" / "pilot100" / "evidence_sprint04.json"
DEFAULT_ADJUDICATION = ROOT_DIR / "data" / "pilot100" / "adjudication_sprint03.json"
# data/*.db is already git-ignored in this repo; decisions stay local.
DEFAULT_DB = ROOT_DIR / "data" / "review_dashboard.db"
# Deliberately NOT frontend/: lexagent/api.py mounts frontend/ at /static in
# the deployed app. static/ is unmounted and served only by this loopback
# server, so the dashboard cannot ship with a deployment by accident.
DASHBOARD_HTML = ROOT_DIR / "static" / "review-dashboard.html"
# Sprint06: Pilot-500 is the review dataset (Sprint05 state minimum). A
# Sprint06 adjudication file, when another lane lands one, is merged by
# claim_id / pilot100_claim_id without code changes; absence is normal.
PILOT500_CLAIMS = ROOT_DIR / "data" / "pilot500" / "claims.jsonl"
PILOT500_RECHECK = ROOT_DIR / "data" / "pilot500" / "recheck_sprint05.json"
SPRINT06_ADJUDICATION_CANDIDATES = (
    ROOT_DIR / "data" / "pilot500" / "adjudication_sprint06.json",
    ROOT_DIR / "data" / "review" / "adjudication_sprint06.json",
    ROOT_DIR / "data" / "pilot100" / "adjudication_sprint06.json",
)
# Sprint09 audit P1-4 repair: live dashboard/CLI load the LATEST
# adjudication snapshot (Sprint08 at head 25d05cc; Sprint09 file is picked
# up automatically when the legal lane lands it, no code change needed).
# load_review_claims() default stays Sprint06 so the historical Sprint06/07
# offline packages remain reproducible snapshots, honestly labelled.
LATEST_ADJUDICATION_CANDIDATES = SPRINT06_ADJUDICATION_CANDIDATES + (
    ROOT_DIR / "data" / "pilot500_sprint07" / "adjudication_sprint07.json",
    ROOT_DIR / "data" / "pilot500_sprint08" / "adjudication_sprint08.json",
    ROOT_DIR / "data" / "pilot500_sprint09" / "adjudication_sprint09.json",
    ROOT_DIR / "data" / "sprint09_legal" / "adjudication_sprint09.json",
    ROOT_DIR / "data" / "sprint10_legal" / "adjudication_sprint10.json",
)
LATEST_CORRECTIONS_CANDIDATES = (
    ROOT_DIR / "data" / "pilot500_sprint08" / "corrections_status_sprint08.json",
    ROOT_DIR / "data" / "pilot500_sprint09" / "corrections_status_sprint09.json",
    ROOT_DIR / "data" / "sprint09_legal" / "corrections_status_sprint09.json",
    ROOT_DIR / "data" / "sprint10_legal" / "corrections_status_sprint10.json",
)

ACTIONS = ("approve", "reject", "request-evidence")
_NOTE_REQUIRED = ("reject", "request-evidence")
MAX_REVIEWER = 80
MAX_NOTE = 2000


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------------
# Claim loading (read-only; originals preserved)
# --------------------------------------------------------------------------

def _read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def load_claims(
    claims_path: Path = DEFAULT_CLAIMS,
    evidence_path: Optional[Path] = DEFAULT_EVIDENCE,
    adjudication_path: Optional[Path] = DEFAULT_ADJUDICATION,
) -> List[Dict[str, Any]]:
    """Merge Pilot-100 claims + Sprint04 evidence (+ Sprint03 adjudication).

    Every returned record carries ``publication_allowed: False`` regardless of
    what any input file says.
    """
    evidence: Dict[str, Dict[str, Any]] = {}
    if evidence_path is not None and Path(evidence_path).is_file():
        for rec in _read_json(Path(evidence_path)).get("records", []):
            evidence[str(rec.get("claim_id"))] = rec
    adjudication: Dict[str, Dict[str, Any]] = {}
    if adjudication_path is not None and Path(adjudication_path).is_file():
        for rec in _read_json(Path(adjudication_path)).get("records", []):
            adjudication[str(rec.get("claim_id"))] = rec

    claims: List[Dict[str, Any]] = []
    with Path(claims_path).open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            raw = json.loads(line)
            cid = str(raw.get("claim_id") or "")
            ev = evidence.get(cid, {})
            adj = adjudication.get(cid, {})
            cited = raw.get("cited_authority_in_manuscript") or {}
            section = raw.get("section_location") or {}
            claims.append({
                "claim_id": cid,
                "chapter": raw.get("chapter", ev.get("chapter")),
                "language": raw.get("language") or ev.get("language") or "",
                "claim_type": raw.get("claim_type") or "",
                "original_claim": raw.get("verbatim_text") or ev.get("verbatim") or "",
                "source_file": raw.get("source_file") or "",
                "line_number": raw.get("line_number"),
                "line_end": raw.get("line_end"),
                "paragraph": section.get("heading") if isinstance(section, dict) else None,
                "provision": list(cited.get("statutory_refs") or []),
                "cited_source_ids": list(cited.get("source_ids") or []),
                "verification_status": raw.get("verification_status") or "",
                "classification": ev.get("classification") or adj.get("adjudication")
                or raw.get("adjudication") or "awaiting-human-review",
                "evidence_tier": ev.get("evidence_tier") or "",
                "primary_evidence": list(ev.get("sources") or []),
                "source_ledger_entries": list(raw.get("source_ledger_entries") or []),
                "discrepancy": ev.get("rationale") or "",
                "proposed_correction": ev.get("draft_correction_or_null")
                or raw.get("draft_correction") or adj.get("draft_correction"),
                "known_flag": raw.get("known_flag"),
                "human_review_required": True,
                "publication_allowed": False,
            })
    return claims


def filter_claims(
    claims: Iterable[Dict[str, Any]],
    *,
    classification: str = "",
    chapter: str = "",
    search: str = "",
) -> List[Dict[str, Any]]:
    q = search.strip().lower()
    out = []
    for c in claims:
        if classification and c.get("classification") != classification:
            continue
        if chapter and str(c.get("chapter")) != str(chapter):
            continue
        if q:
            haystack = " ".join(str(c.get(k) or "") for k in (
                "claim_id", "original_claim", "discrepancy",
                "proposed_correction", "paragraph", "claim_type",
            )).lower() + " " + " ".join(c.get("provision") or []).lower()
            if q not in haystack:
                continue
        out.append(c)
    return out


# --------------------------------------------------------------------------
# Sprint06: prioritized queues, bilingual explanations, Pilot-500 loading
# --------------------------------------------------------------------------

# Queue order: contradicted/outdated first (urgent), then awaiting-human-review
# by chapter, then partially-supported, then supported. Reviewer attention
# goes where the manuscript is known-wrong or stale before unexamined text.
_CLASSIFICATION_RANK = {
    "contradicted": 0, "outdated": 1, "awaiting-human-review": 2,
    "partially-supported": 3, "supported": 4,
}
QUEUES = ("urgent", "awaiting", "partial", "supported")

EXPLANATIONS = {
    "contradicted": (
        "Primary evidence contradicts this text. Review first: approve the "
        "draft correction, reject it with a note, or request more evidence.",
        "ਮੁੱਢਲਾ ਸਬੂਤ ਇਸ ਪਾਠ ਦਾ ਖੰਡਨ ਕਰਦਾ ਹੈ। ਪਹਿਲਾਂ ਸਮੀਖਿਆ ਕਰੋ: ਸੁਧਾਰ ਦਾ ਖਰੜਾ "
        "ਮਨਜ਼ੂਰ ਕਰੋ, ਨੋਟ ਨਾਲ ਰੱਦ ਕਰੋ, ਜਾਂ ਹੋਰ ਸਬੂਤ ਮੰਗੋ।"),
    "outdated": (
        "This text was once right but the law/source has moved on. Review "
        "early so stale law is not taught as current.",
        "ਇਹ ਪਾਠ ਕਦੇ ਸਹੀ ਸੀ ਪਰ ਕਾਨੂੰਨ/ਸਰੋਤ ਬਦਲ ਗਿਆ ਹੈ। ਜਲਦੀ ਸਮੀਖਿਆ ਕਰੋ ਤਾਂ ਜੋ "
        "ਪੁਰਾਣਾ ਕਾਨੂੰਨ ਮੌਜੂਦਾ ਵਜੋਂ ਨਾ ਪੜ੍ਹਾਇਆ ਜਾਵੇ।"),
    "awaiting-human-review": (
        "Not yet independently adjudicated. Queued by chapter; check the "
        "evidence anchors before deciding — absence of evidence is not proof.",
        "ਅਜੇ ਸੁਤੰਤਰ ਤੌਰ 'ਤੇ ਜਾਂਚਿਆ ਨਹੀਂ ਗਿਆ। ਅਧਿਆਇ ਅਨੁਸਾਰ ਕਤਾਰ ਵਿੱਚ ਹੈ; ਫ਼ੈਸਲੇ "
        "ਤੋਂ ਪਹਿਲਾਂ ਸਬੂਤ ਦੇ ਹਵਾਲੇ ਵੇਖੋ — ਸਬੂਤ ਦੀ ਅਣਹੋਂਦ ਸਬੂਤ ਨਹੀਂ ਹੈ।"),
    "partially-supported": (
        "Some limbs are supported by primary evidence, others are not. "
        "Decide limb by limb; a note should name the unsupported part.",
        "ਕੁਝ ਹਿੱਸੇ ਮੁੱਢਲੇ ਸਬੂਤ ਨਾਲ ਸਮਰਥਿਤ ਹਨ, ਕੁਝ ਨਹੀਂ। ਹਿੱਸਾ-ਦਰ-ਹਿੱਸਾ ਫ਼ੈਸਲਾ "
        "ਕਰੋ; ਨੋਟ ਵਿੱਚ ਅਸਮਰਥਿਤ ਹਿੱਸੇ ਦਾ ਨਾਂ ਲਿਖੋ।"),
    "supported": (
        "Primary evidence supports this text. Still human review only — "
        "approval never publishes and never makes it Level A by itself.",
        "ਮੁੱਢਲਾ ਸਬੂਤ ਇਸ ਪਾਠ ਦਾ ਸਮਰਥਨ ਕਰਦਾ ਹੈ। ਫਿਰ ਵੀ ਇਹ ਸਿਰਫ਼ ਮਨੁੱਖੀ ਸਮੀਖਿਆ "
        "ਹੈ — ਮਨਜ਼ੂਰੀ ਕਦੇ ਪ੍ਰਕਾਸ਼ਿਤ ਨਹੀਂ ਕਰਦੀ ਅਤੇ ਆਪਣੇ-ਆਪ Level A ਨਹੀਂ ਬਣਾਉਂਦੀ।"),
}
_DEFAULT_EXPLANATION = (
    "Unclassified claim. Treat as awaiting review and check evidence anchors.",
    "ਅਵਰਗੀਕ੍ਰਿਤ ਦਾਅਵਾ। ਸਮੀਖਿਆ ਦੀ ਉਡੀਕ ਵਜੋਂ ਲਓ ਅਤੇ ਸਬੂਤ ਦੇ ਹਵਾਲੇ ਵੇਖੋ।")


def queue_for(classification: str) -> str:
    return {"contradicted": "urgent", "outdated": "urgent",
            "awaiting-human-review": "awaiting",
            "partially-supported": "partial"}.get(classification, "supported")


def priority_key(claim: Dict[str, Any]) -> tuple:
    """Sort key: urgent (contradicted, then outdated), awaiting by chapter…"""
    chapter = claim.get("chapter")
    return (_CLASSIFICATION_RANK.get(str(claim.get("classification")), 2),
            chapter if isinstance(chapter, int) else 9999,
            str(claim.get("claim_id") or ""))


def annotate_claim(claim: Dict[str, Any]) -> Dict[str, Any]:
    """Add queue/priority/bilingual explanation; force publication off."""
    out = dict(claim)
    classification = str(out.get("classification") or "awaiting-human-review")
    en, pa = EXPLANATIONS.get(classification, _DEFAULT_EXPLANATION)
    out["queue"] = queue_for(classification)
    out["priority_rank"] = _CLASSIFICATION_RANK.get(classification, 2)
    out["explanation_en"] = en
    out["explanation_pa"] = pa
    out["publication_allowed"] = False
    return out


def prioritized(claims: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted((annotate_claim(c) for c in claims), key=priority_key)


def queue_summary(claims: Iterable[Dict[str, Any]]) -> Dict[str, int]:
    summary = {q: 0 for q in QUEUES}
    for c in claims:
        summary[queue_for(str(c.get("classification") or ""))] += 1
    return summary


def _records_by_id(payload: Any) -> Dict[str, Dict[str, Any]]:
    records = (payload.get("records") or payload.get("verdicts")
               or payload.get("claims") or payload.get("adjudications") or []) \
        if isinstance(payload, dict) else payload
    return {str(r.get("claim_id")): r for r in records or []
            if isinstance(r, dict) and r.get("claim_id")}


def load_review_claims(
    claims_path: Path = PILOT500_CLAIMS,
    *,
    evidence_path: Optional[Path] = DEFAULT_EVIDENCE,
    recheck_path: Optional[Path] = PILOT500_RECHECK,
    adjudication_paths: Iterable[Path] = SPRINT06_ADJUDICATION_CANDIDATES,
) -> List[Dict[str, Any]]:
    """Load Pilot-500 claims in priority order (Sprint06 review dataset).

    Merges, when present: Sprint04 primary evidence (urls/excerpts) for the
    100 carried-forward claims, Sprint05 recheck verdicts, and any Sprint06
    adjudication file (records keyed by claim_id, matched against both the
    P500 id and the carried-forward P100 id). Originals are read-only and
    ``publication_allowed`` is forced False on every record.
    """
    evidence = {}
    if evidence_path is not None and Path(evidence_path).is_file():
        evidence = _records_by_id(_read_json(Path(evidence_path)))
    recheck = {}
    if recheck_path is not None and Path(recheck_path).is_file():
        recheck = _records_by_id(_read_json(Path(recheck_path)))
    adjudication: Dict[str, Dict[str, Any]] = {}
    for path in adjudication_paths or ():
        if Path(path).is_file():
            adjudication.update(_records_by_id(_read_json(Path(path))))
    # Draft corrections from the latest corrections-status file present
    # (only when caller asked for latest candidates, to keep the Sprint06
    # historical snapshot byte-stable in behaviour).
    corrections: Dict[str, Dict[str, Any]] = {}
    if tuple(adjudication_paths or ()) == LATEST_ADJUDICATION_CANDIDATES:
        for path in LATEST_CORRECTIONS_CANDIDATES:
            if Path(path).is_file():
                corrections.update(_records_by_id(
                    {"records": _read_json(Path(path)).get("corrections", [])}))

    claims: List[Dict[str, Any]] = []
    with Path(claims_path).open(encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            raw = json.loads(line)
            cid, p100 = str(raw.get("claim_id") or ""), raw.get("pilot100_claim_id")
            ev = evidence.get(str(p100), {}) if p100 else {}
            adj = adjudication.get(cid) or (adjudication.get(str(p100), {})
                                            if p100 else {})
            section = raw.get("section_location") or {}
            anchors = list(raw.get("evidence_anchors") or [])
            # Highest sprint-suffixed fields win (classification_sprint08
            # over _sprint07 over _sprint06 over plain classification).
            def _sprint_field(prefix: str) -> Any:
                for n in range(12, 5, -1):
                    v = adj.get(f"{prefix}_sprint{n:02d}")
                    if v:
                        return v
                return adj.get(prefix)
            adj_anchor = _sprint_field("evidence_anchor") or adj.get("evidence_anchor")
            if isinstance(adj_anchor, dict) and adj_anchor:
                anchors = [{
                    "identity": adj_anchor.get("identity") or adj_anchor.get("source_id") or "adjudication anchor",
                    "url": adj_anchor.get("url"),
                    "anchor": ", ".join(adj_anchor.get("anchors") or [])
                    or adj_anchor.get("anchor") or adj_anchor.get("provision"),
                    "authority": adj_anchor.get("authority") or "primary",
                    "publisher": adj_anchor.get("publisher"),
                    "excerpt": adj_anchor.get("excerpt"),
                }] + anchors
            claims.append(annotate_claim({
                "claim_id": cid,
                "pilot100_claim_id": p100,
                "chapter": raw.get("chapter"),
                "language": raw.get("language") or "",
                "claim_type": raw.get("claim_type") or raw.get("origin") or "",
                "original_claim": raw.get("verbatim_text") or "",
                "source_file": raw.get("source_file") or "",
                "line_number": raw.get("line_number"),
                "line_end": raw.get("line_end"),
                "paragraph": section.get("heading")
                if isinstance(section, dict) else section,
                "provision": list(raw.get("provision") or []),
                "cited_source_ids": [],
                "verification_status": raw.get("gate0_status") or "",
                "classification": _sprint_field("classification")
                or adj.get("adjudication") or raw.get("classification")
                or "awaiting-human-review",
                "evidence_tier": raw.get("evidence_tier") or "",
                # Rich Sprint04 sources (url/excerpt/publisher) win when the
                # claim was carried forward; otherwise the Pilot-500 anchors.
                "primary_evidence": anchors[:1] + list(ev.get("sources") or [])
                if adj_anchor else list(ev.get("sources") or anchors),
                "evidence_anchors": anchors,
                "source_ledger_entries": [],
                "discrepancy": _sprint_field("reason") or adj.get("rationale") or raw.get("rationale")
                or ev.get("rationale") or "",
                "proposed_correction": (
                    (corrections.get(cid) or {}).get("draft_correction_sprint09")
                    or (corrections.get(cid) or {}).get("draft_correction_sprint08")
                    or adj.get("draft_correction")
                    or adj.get("draft_correction_or_null")
                    or raw.get("draft_correction_or_null")),
                "recheck_verdict": (recheck.get(str(p100), {}) or {}).get("verdict")
                if p100 else None,
                "recheck_reasoning": (recheck.get(str(p100), {}) or {}).get("reasoning")
                if p100 else None,
                "adjudication_sprint06": adj or None,
                "adjudication_latest": adj or None,
                "adjudication_reason": _sprint_field("reason") or adj.get("reason"),
                "known_flag": raw.get("known_flag"),
                "human_review_required": True,
                "publication_allowed": False,
            }))
    return prioritized(claims)


def load_latest_review_claims() -> List[Dict[str, Any]]:
    """Pilot-500 at the latest adjudication snapshot (dashboard/CLI path)."""
    return load_review_claims(adjudication_paths=LATEST_ADJUDICATION_CANDIDATES)


# --------------------------------------------------------------------------
# Exportable reports (JSON / CSV / HTML) — local download only
# --------------------------------------------------------------------------

EXPORT_FORMATS = ("json", "csv", "html")
_CSV_FIELDS = ("claim_id", "chapter", "queue", "priority_rank", "classification",
               "evidence_tier", "language", "original_claim",
               "proposed_correction", "discrepancy", "explanation_en",
               "explanation_pa", "latest_decision_action",
               "latest_decision_reviewer", "latest_decision_at",
               "decision_count", "publication_allowed")


def build_export_payload(claims: List[Dict[str, Any]],
                         store: ReviewStore) -> Dict[str, Any]:
    items = [claim_with_review(annotate_claim(c), store, with_history=True)
             for c in prioritized(claims)]
    return {
        "exported_at": utc_now_iso(),
        "dataset": "pilot500-review-latest",
        "publication_allowed": False,
        "approve_is_not_publish": True,
        "queues": queue_summary(items),
        "total": len(items),
        "claims": items,
        "decisions": store.all_decisions(),
    }


def _csv_safe(v: Any) -> str:
    """Neutralise spreadsheet formula injection (AUDIT P2-3)."""
    s = "" if v is None else str(v)
    return "'" + s if s.lstrip()[:1] in ("=", "+", "-", "@") or s[:1] in ("\t", "\r") else s


def render_export_csv(payload: Dict[str, Any]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=_CSV_FIELDS, extrasaction="ignore")
    writer.writeheader()
    for c in payload["claims"]:
        latest = c.get("latest_decision") or {}
        row = {**c,
               "latest_decision_action": latest.get("action", ""),
               "latest_decision_reviewer": latest.get("reviewer", ""),
               "latest_decision_at": latest.get("created_at", ""),
               "publication_allowed": "false"}
        writer.writerow({k: _csv_safe(v) for k, v in row.items()})
    return buf.getvalue()


def render_export_html(payload: Dict[str, Any]) -> str:
    """Standalone escaped HTML report (no external assets, works offline)."""
    sections = "".join(render_claim_detail_html(c) for c in payload["claims"])
    queues = ", ".join(f"{k}: {v}" for k, v in payload["queues"].items())
    return (
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
        "<title>Review report / ਸਮੀਖਿਆ ਰਿਪੋਰਟ — LexAgent review (latest snapshot)</title>"
        "<style>body{font-family:system-ui,'Noto Sans Gurmukhi',sans-serif;"
        "margin:1rem;line-height:1.55;overflow-wrap:break-word}"
        "article{border:1px solid #999;border-radius:.5rem;padding:1rem;"
        "margin:1rem 0}@media (max-width:375px){body{margin:.6rem}}</style>"
        "</head><body><h1>Review report / ਸਮੀਖਿਆ ਰਿਪੋਰਟ</h1>"
        f"<p>Exported {_esc(payload['exported_at'])} · {payload['total']} claims "
        f"· queues: {_esc(queues)} · <strong>Approve ≠ publish; "
        "publication_allowed=false</strong></p>"
        f"{sections}</body></html>")


def render_export(payload: Dict[str, Any], fmt: str) -> tuple:
    """Return (body_bytes, content_type, filename) for json/csv/html."""
    if fmt == "json":
        return (json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
                "application/json; charset=utf-8", "lexagent-review-latest.json")
    if fmt == "csv":
        return (render_export_csv(payload).encode("utf-8-sig"),
                "text/csv; charset=utf-8", "lexagent-review-latest.csv")
    if fmt == "html":
        return (render_export_html(payload).encode("utf-8"),
                "text/html; charset=utf-8", "lexagent-review-latest.html")
    raise ValueError(f"format must be one of {', '.join(EXPORT_FORMATS)}")


# --------------------------------------------------------------------------
# Decision store: local SQLite, append-only audit history
# --------------------------------------------------------------------------

_SCHEMA = """
CREATE TABLE IF NOT EXISTS review_decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    claim_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('approve','reject','request-evidence')),
    reviewer TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    publication_allowed INTEGER NOT NULL DEFAULT 0 CHECK (publication_allowed = 0),
    prev_hash TEXT,
    entry_hash TEXT
);
CREATE INDEX IF NOT EXISTS idx_review_decisions_claim
    ON review_decisions(claim_id, id);
CREATE TRIGGER IF NOT EXISTS review_decisions_no_update
BEFORE UPDATE ON review_decisions
BEGIN SELECT RAISE(ABORT, 'review_decisions is append-only'); END;
CREATE TRIGGER IF NOT EXISTS review_decisions_no_delete
BEFORE DELETE ON review_decisions
BEGIN SELECT RAISE(ABORT, 'review_decisions is append-only'); END;
"""


_GENESIS_HASH = "0" * 64


def _entry_hash(prev_hash: str, claim_id: str, action: str, reviewer: str,
                note: str, created_at: str) -> str:
    canonical = json.dumps(
        {"prev_hash": prev_hash, "claim_id": claim_id, "action": action,
         "reviewer": reviewer, "note": note, "created_at": created_at,
         "publication_allowed": False},
        ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ReviewStore:
    """Append-only decision/audit store. No update or delete path exists.

    Sprint09 audit P2-4: every new row is hash-chained to its predecessor
    (``prev_hash``/``entry_hash``) so tampering with the local DB file is
    detectable via :meth:`verify_audit_chain` even if the append-only
    triggers are dropped. This is tamper-EVIDENCE, not tamper-proofing:
    a local attacker can rewrite the whole chain; reviewer names remain
    unauthenticated free text (loopback-only tool, no login claimed).
    All connection use is serialised with a lock (ThreadingHTTPServer).
    """

    def __init__(self, db_path: Path | str = DEFAULT_DB) -> None:
        self.db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        cols = {r[1] for r in self._conn.execute(
            "PRAGMA table_info(review_decisions)")}
        for col in ("prev_hash", "entry_hash"):  # migrate pre-Sprint09 DBs
            if col not in cols:
                self._conn.execute(
                    f"ALTER TABLE review_decisions ADD COLUMN {col} TEXT")
        self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def _chain_head_locked(self) -> str:
        row = self._conn.execute(
            "SELECT entry_hash FROM review_decisions ORDER BY id DESC"
            " LIMIT 1").fetchone()
        if row is None:
            return _GENESIS_HASH
        if row[0]:
            return str(row[0])
        # Legacy (pre-hash-chain) rows: anchor the chain to a digest of
        # their canonical content; they cannot be backfilled (append-only
        # trigger forbids UPDATE), so verification treats them as the
        # trusted prefix and chains from this digest.
        rows = self._conn.execute(
            "SELECT claim_id, action, reviewer, note, created_at"
            " FROM review_decisions ORDER BY id ASC").fetchall()
        digest = _GENESIS_HASH
        for r in rows:
            digest = _entry_hash(digest, r[0], r[1], r[2], r[3], r[4])
        return digest

    def verify_audit_chain(self) -> bool:
        """Recompute the hash chain; False if any chained row was altered."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT claim_id, action, reviewer, note, created_at,"
                " prev_hash, entry_hash FROM review_decisions"
                " ORDER BY id ASC").fetchall()
        prev = _GENESIS_HASH
        for r in rows:
            if r[6] is None:  # legacy prefix row
                prev = _entry_hash(prev, r[0], r[1], r[2], r[3], r[4])
                continue
            if r[5] != prev:
                return False
            if _entry_hash(prev, r[0], r[1], r[2], r[3], r[4]) != r[6]:
                return False
            prev = r[6]
        return True

    def record_decision(
        self, claim_id: str, action: str, reviewer: str, note: str = "",
        *, created_at: Optional[str] = None,
    ) -> Dict[str, Any]:
        claim_id = str(claim_id or "").strip()
        action = str(action or "").strip()
        reviewer = str(reviewer or "").strip()[:MAX_REVIEWER]
        note = str(note or "").strip()[:MAX_NOTE]
        if not claim_id:
            raise ValueError("claim_id is required")
        if action not in ACTIONS:
            raise ValueError(
                f"action must be one of {', '.join(ACTIONS)}; "
                "there is no publish action and approval never publishes"
            )
        if not reviewer:
            raise ValueError("reviewer is required")
        if action in _NOTE_REQUIRED and not note:
            raise ValueError(f"a note is required to {action}")
        ts = created_at or utc_now_iso()
        with self._lock:
            prev_hash = self._chain_head_locked()
            entry_hash = _entry_hash(prev_hash, claim_id, action, reviewer,
                                     note, ts)
            cur = self._conn.execute(
                "INSERT INTO review_decisions"
                " (claim_id, action, reviewer, note, created_at,"
                "  publication_allowed, prev_hash, entry_hash)"
                " VALUES (?, ?, ?, ?, ?, 0, ?, ?)",
                (claim_id, action, reviewer, note, ts, prev_hash, entry_hash),
            )
            self._conn.commit()
            row_id = cur.lastrowid
        return {
            "id": row_id, "claim_id": claim_id, "action": action,
            "reviewer": reviewer, "note": note, "created_at": ts,
            "prev_hash": prev_hash, "entry_hash": entry_hash,
            "publication_allowed": False,
        }

    def history(self, claim_id: str) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM review_decisions"
                " WHERE claim_id = ? ORDER BY id ASC",
                (str(claim_id),),
            ).fetchall()
        return [self._row(r) for r in rows]

    def latest_by_claim(self) -> Dict[str, Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM review_decisions WHERE id IN"
                " (SELECT MAX(id) FROM review_decisions GROUP BY claim_id)"
            ).fetchall()
        return {r["claim_id"]: self._row(r) for r in rows}

    def all_decisions(self) -> List[Dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM review_decisions ORDER BY id ASC"
            ).fetchall()
        return [self._row(r) for r in rows]

    @staticmethod
    def _row(r: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": r["id"], "claim_id": r["claim_id"], "action": r["action"],
            "reviewer": r["reviewer"], "note": r["note"],
            "created_at": r["created_at"],
            "prev_hash": r["prev_hash"] if "prev_hash" in r.keys() else None,
            "entry_hash": r["entry_hash"] if "entry_hash" in r.keys() else None,
            "publication_allowed": False,
        }


def claim_with_review(
    claim: Dict[str, Any], store: ReviewStore, *, with_history: bool = False
) -> Dict[str, Any]:
    history = store.history(claim["claim_id"])
    out = dict(claim)
    out["publication_allowed"] = False
    out["latest_decision"] = history[-1] if history else None
    out["decision_count"] = len(history)
    if with_history:
        out["audit_history"] = history
    return out


# --------------------------------------------------------------------------
# Escaped server-side rendering (static export / defence in depth)
# --------------------------------------------------------------------------

def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _safe_url(url: Any) -> Optional[str]:
    u = str(url or "").strip()
    if u.lower().startswith(("https://", "http://")) and '"' not in u and "<" not in u:
        return u
    return None


def render_claim_detail_html(claim: Dict[str, Any]) -> str:
    """Render one claim as HTML with EVERY untrusted field escaped."""
    evidence_items = []
    for src in claim.get("primary_evidence") or []:
        url = _safe_url(src.get("url"))
        link = (
            f' <a href="{_esc(url)}" rel="noopener noreferrer">{_esc(url)}</a>'
            if url else (f" {_esc(src.get('url'))}" if src.get("url") else "")
        )
        evidence_items.append(
            "<li><strong>{}</strong> ({}) — {}<br>{}<br><em>{}</em>{}</li>".format(
                _esc(src.get("identity")), _esc(src.get("authority")),
                _esc(src.get("anchor")), _esc(src.get("excerpt")),
                _esc(src.get("publisher")), link,
            )
        )
    history_items = [
        "<li>{} — {} by {}: {}</li>".format(
            _esc(d.get("created_at")), _esc(d.get("action")),
            _esc(d.get("reviewer")), _esc(d.get("note")),
        )
        for d in claim.get("audit_history") or []
    ]
    annotated = annotate_claim(claim)
    return (
        f"<article id=\"claim-{_esc(claim.get('claim_id'))}\">"
        f"<h2>{_esc(claim.get('claim_id'))}</h2>"
        f"<p>Chapter {_esc(claim.get('chapter'))} · queue "
        f"{_esc(annotated.get('queue'))} · "
        f"{_esc(claim.get('classification'))} · publication_allowed=false</p>"
        f"<p>{_esc(annotated.get('explanation_en'))}<br>"
        f"<span lang=\"pa\">{_esc(annotated.get('explanation_pa'))}</span></p>"
        "<div class=\"compare\" style=\"display:grid;"
        "grid-template-columns:repeat(auto-fit,minmax(min(100%,16rem),1fr));"
        "gap:1rem\">"
        f"<section><h3>Original / ਮੂਲ ਪਾਠ</h3>"
        f"<p>{_esc(claim.get('original_claim'))}</p></section>"
        f"<section><h3>Proposed corrected / ਪ੍ਰਸਤਾਵਿਤ ਸੁਧਾਰਿਆ ਪਾਠ</h3>"
        f"<p>{_esc(claim.get('proposed_correction') or '—')}</p></section></div>"
        f"<h3>Paragraph / provision</h3><p>{_esc(claim.get('paragraph'))} "
        f"line {_esc(claim.get('line_number'))}; "
        f"{_esc(', '.join(claim.get('provision') or []))}</p>"
        f"<h3>Primary evidence / ਮੁੱਢਲਾ ਸਬੂਤ</h3><ul>{''.join(evidence_items)}</ul>"
        f"<h3>Discrepancy / ਫ਼ਰਕ</h3><p>{_esc(claim.get('discrepancy'))}</p>"
        f"<h3>Audit history / ਆਡਿਟ ਇਤਿਹਾਸ</h3><ul>{''.join(history_items)}</ul>"
        "</article>"
    )


# --------------------------------------------------------------------------
# Local-only HTTP server (stdlib http.server)
# --------------------------------------------------------------------------

def _is_loopback(host: str) -> bool:
    if host in ("localhost",):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class _Handler(BaseHTTPRequestHandler):
    server_version = "LexAgentReviewDashboard/1.0"
    # Injected by make_server()
    claims: List[Dict[str, Any]] = []
    store: Optional[ReviewStore] = None
    csrf_token: str = ""
    html_path: Path = DASHBOARD_HTML

    def log_message(self, fmt: str, *args: Any) -> None:  # keep terminal clean
        sys.stderr.write("[review-dashboard] " + (fmt % args) + "\n")

    # -- helpers -----------------------------------------------------------
    def _send(self, code: int, body: bytes, content_type: str,
              extra_headers: Optional[Dict[str, str]] = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
            "form-action 'self'; object-src 'none'; worker-src 'none'; "
            "manifest-src 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, payload: Dict[str, Any]) -> None:
        payload = dict(payload)
        payload["publication_allowed"] = False
        self._send(code, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                   "application/json; charset=utf-8")

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        return _is_loopback(host)

    def _origin_ok(self) -> bool:
        for header in ("Origin", "Referer"):
            value = self.headers.get(header)
            if value:
                netloc = urlparse(value).netloc
                host = netloc.rsplit(":", 1)[0].strip("[]")
                if not _is_loopback(host):
                    return False
        return True

    def _find(self, claim_id: str) -> Optional[Dict[str, Any]]:
        for c in self.claims:
            if c["claim_id"] == claim_id:
                return c
        return None

    # -- routes (GET /, GET /api/claims[/<id>], POST .../decisions only) ---
    def do_GET(self) -> None:  # noqa: N802
        if not self._host_ok():
            return self._json(403, {"error": "loopback Host required"})
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        if path == "/":
            page = self.html_path.read_text(encoding="utf-8")
            page = page.replace("__CSRF_TOKEN__", self.csrf_token)
            return self._send(200, page.encode("utf-8"),
                              "text/html; charset=utf-8")
        if path == "/api/export":
            if not self._origin_ok() or (
                    self.headers.get("Sec-Fetch-Site") or "").lower() == "cross-site":
                return self._json(403, {"error": "cross-site export refused"})
            fmt = (parse_qs(parsed.query).get("format") or ["json"])[0].lower()
            try:
                body, content_type, filename = render_export(
                    build_export_payload(self.claims, self.store),  # type: ignore[arg-type]
                    fmt)
            except ValueError as exc:
                return self._json(400, {"error": str(exc)})
            return self._send(200, body, content_type, {
                "Content-Disposition": f'attachment; filename="{filename}"'})
        if path == "/api/claims":
            qs = parse_qs(parsed.query)
            selected = filter_claims(
                self.claims,
                classification=(qs.get("classification") or [""])[0],
                chapter=(qs.get("chapter") or [""])[0],
                search=(qs.get("search") or [""])[0],
            )
            queue = (qs.get("queue") or [""])[0]
            if queue:
                selected = [c for c in selected
                            if queue_for(str(c.get("classification"))) == queue]
            latest = self.store.latest_by_claim()  # type: ignore[union-attr]
            items = []
            for c in prioritized(selected):  # urgent first, awaiting by chapter
                c["latest_decision"] = latest.get(c["claim_id"])
                items.append(c)
            return self._json(200, {
                "total": len(items),
                "queues": queue_summary(self.claims),
                "classifications": sorted({c["classification"] for c in self.claims}),
                "chapters": sorted({str(c["chapter"]) for c in self.claims},
                                   key=lambda v: (len(v), v)),
                "claims": items,
            })
        if path.startswith("/api/claims/"):
            claim = self._find(unquote(path[len("/api/claims/"):]))
            if claim is None:
                return self._json(404, {"error": "claim not found"})
            return self._json(200, {"claim": claim_with_review(
                claim, self.store, with_history=True)})  # type: ignore[arg-type]
        return self._json(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if not self._host_ok() or not self._origin_ok():
            return self._json(403, {"error": "loopback same-origin required"})
        if not secrets.compare_digest(
            self.headers.get("X-CSRF-Token") or "", self.csrf_token
        ):
            return self._json(403, {"error": "missing or invalid CSRF token"})
        path = urlparse(self.path).path.rstrip("/")
        prefix, suffix = "/api/claims/", "/decisions"
        if not (path.startswith(prefix) and path.endswith(suffix)):
            return self._json(404, {"error": "not found"})
        claim_id = unquote(path[len(prefix):-len(suffix)])
        if self._find(claim_id) is None:
            return self._json(404, {"error": "claim not found"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return self._json(400, {"error": "invalid Content-Length"})
        if length < 0:
            return self._json(400, {"error": "invalid Content-Length"})
        if length > 65536:
            return self._json(413, {"error": "body too large"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self._json(400, {"error": "invalid JSON body"})
        try:
            decision = self.store.record_decision(  # type: ignore[union-attr]
                claim_id, body.get("action", ""), body.get("reviewer", ""),
                body.get("note", ""),
            )
        except ValueError as exc:
            return self._json(400, {"error": str(exc)})
        return self._json(201, {"decision": decision})


def make_server(
    host: str = "127.0.0.1", port: int = 8765, *,
    claims: Optional[List[Dict[str, Any]]] = None,
    store: Optional[ReviewStore] = None,
    html_path: Path = DASHBOARD_HTML,
) -> ThreadingHTTPServer:
    if not _is_loopback(host):
        raise ValueError(
            f"refusing non-loopback bind {host!r}: this dashboard has no "
            "authentication and must stay local-only"
        )
    handler = type("BoundReviewHandler", (_Handler,), {
        "claims": claims if claims is not None else load_latest_review_claims(),
        "store": store if store is not None else ReviewStore(),
        "csrf_token": secrets.token_urlsafe(32),
        "html_path": Path(html_path),
    })
    return ThreadingHTTPServer((host, port), handler)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="lexagent.review_dashboard",
        description="Local-only P6 human review dashboard. Approve != publish; "
                    "publication_allowed is always false.",
    )
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite decisions DB")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_serve = sub.add_parser("serve", help="serve dashboard on loopback only")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)

    p_list = sub.add_parser("list", help="list claims")
    p_list.add_argument("--classification", default="")
    p_list.add_argument("--chapter", default="")
    p_list.add_argument("--search", default="")
    p_list.add_argument("--queue", default="", choices=("",) + QUEUES)

    p_show = sub.add_parser("show", help="show one claim + audit history")
    p_show.add_argument("claim_id")

    p_decide = sub.add_parser("decide", help="record a decision (never publishes)")
    p_decide.add_argument("claim_id")
    p_decide.add_argument("action", choices=ACTIONS)
    p_decide.add_argument("--reviewer", required=True)
    p_decide.add_argument("--note", default="")

    p_hist = sub.add_parser("history", help="audit history for one claim")
    p_hist.add_argument("claim_id")

    p_export = sub.add_parser("export", help="export report (json/csv/html)")
    p_export.add_argument("--out", required=True)
    p_export.add_argument("--format", default="json", choices=EXPORT_FORMATS)

    args = parser.parse_args(argv)
    claims = load_latest_review_claims()  # Pilot-500, latest adjudication
    store = ReviewStore(args.db)
    try:
        if args.cmd == "serve":
            server = make_server(args.host, args.port, claims=claims, store=store)
            print(f"Review dashboard (local only, no login): "
                  f"http://{args.host}:{args.port}/  — Ctrl+C to stop. "
                  f"Approve != publish; publication_allowed=false.")
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            return 0
        if args.cmd == "list":
            selected = [c for c in prioritized(filter_claims(
                claims, classification=args.classification,
                chapter=args.chapter, search=args.search))
                if not args.queue or c["queue"] == args.queue]
            for c in selected:
                latest = store.history(c["claim_id"])
                state = latest[-1]["action"] if latest else "unreviewed"
                print(f"{c['claim_id']}\t{c['queue']}\tch{c['chapter']}"
                      f"\t{c['classification']}\t{state}"
                      f"\t{c['original_claim'][:90]}")
            return 0
        if args.cmd in ("show", "history", "decide"):
            claim = next((c for c in claims if c["claim_id"] == args.claim_id), None)
            if claim is None:
                print(f"claim not found: {args.claim_id}", file=sys.stderr)
                return 2
            if args.cmd == "decide":
                print(json.dumps(store.record_decision(
                    args.claim_id, args.action, args.reviewer, args.note),
                    ensure_ascii=False, indent=2))
            elif args.cmd == "history":
                print(json.dumps(store.history(args.claim_id),
                                 ensure_ascii=False, indent=2))
            else:
                print(json.dumps(claim_with_review(claim, store, with_history=True),
                                 ensure_ascii=False, indent=2))
            return 0
        if args.cmd == "export":
            body, _ct, _fn = render_export(
                build_export_payload(claims, store), args.format)
            Path(args.out).write_bytes(body)
            print(f"wrote {args.out} ({args.format}, {len(claims)} claims, "
                  f"{len(store.all_decisions())} decisions, publication_allowed=false)")
            return 0
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
