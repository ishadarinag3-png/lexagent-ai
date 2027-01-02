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
import html
import ipaddress
import json
import secrets
import sqlite3
import sys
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
    publication_allowed INTEGER NOT NULL DEFAULT 0 CHECK (publication_allowed = 0)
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


class ReviewStore:
    """Append-only decision/audit store. No update or delete path exists."""

    def __init__(self, db_path: Path | str = DEFAULT_DB) -> None:
        self.db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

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
        cur = self._conn.execute(
            "INSERT INTO review_decisions"
            " (claim_id, action, reviewer, note, created_at, publication_allowed)"
            " VALUES (?, ?, ?, ?, ?, 0)",
            (claim_id, action, reviewer, note, ts),
        )
        self._conn.commit()
        return {
            "id": cur.lastrowid, "claim_id": claim_id, "action": action,
            "reviewer": reviewer, "note": note, "created_at": ts,
            "publication_allowed": False,
        }

    def history(self, claim_id: str) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT id, claim_id, action, reviewer, note, created_at,"
            " publication_allowed FROM review_decisions"
            " WHERE claim_id = ? ORDER BY id ASC",
            (str(claim_id),),
        ).fetchall()
        return [self._row(r) for r in rows]

    def latest_by_claim(self) -> Dict[str, Dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM review_decisions WHERE id IN"
            " (SELECT MAX(id) FROM review_decisions GROUP BY claim_id)"
        ).fetchall()
        return {r["claim_id"]: self._row(r) for r in rows}

    def all_decisions(self) -> List[Dict[str, Any]]:
        rows = self._conn.execute(
            "SELECT * FROM review_decisions ORDER BY id ASC"
        ).fetchall()
        return [self._row(r) for r in rows]

    @staticmethod
    def _row(r: sqlite3.Row) -> Dict[str, Any]:
        return {
            "id": r["id"], "claim_id": r["claim_id"], "action": r["action"],
            "reviewer": r["reviewer"], "note": r["note"],
            "created_at": r["created_at"], "publication_allowed": False,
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
    return (
        f"<article><h2>{_esc(claim.get('claim_id'))}</h2>"
        f"<p>Chapter {_esc(claim.get('chapter'))} · "
        f"{_esc(claim.get('classification'))} · publication_allowed=false</p>"
        f"<h3>Original claim / ਮੂਲ ਦਾਅਵਾ</h3><p>{_esc(claim.get('original_claim'))}</p>"
        f"<h3>Paragraph / provision</h3><p>{_esc(claim.get('paragraph'))} "
        f"line {_esc(claim.get('line_number'))}; "
        f"{_esc(', '.join(claim.get('provision') or []))}</p>"
        f"<h3>Primary evidence / ਮੁੱਢਲਾ ਸਬੂਤ</h3><ul>{''.join(evidence_items)}</ul>"
        f"<h3>Discrepancy / ਫ਼ਰਕ</h3><p>{_esc(claim.get('discrepancy'))}</p>"
        f"<h3>Proposed correction / ਪ੍ਰਸਤਾਵਿਤ ਸੁਧਾਰ</h3>"
        f"<p>{_esc(claim.get('proposed_correction'))}</p>"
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
    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
            "form-action 'self'",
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
        if path == "/api/claims":
            qs = parse_qs(parsed.query)
            selected = filter_claims(
                self.claims,
                classification=(qs.get("classification") or [""])[0],
                chapter=(qs.get("chapter") or [""])[0],
                search=(qs.get("search") or [""])[0],
            )
            latest = self.store.latest_by_claim()  # type: ignore[union-attr]
            items = []
            for c in selected:
                item = dict(c)
                item["latest_decision"] = latest.get(c["claim_id"])
                items.append(item)
            return self._json(200, {
                "total": len(items),
                "classifications": sorted({c["classification"] for c in self.claims}),
                "chapters": sorted({str(c["chapter"]) for c in self.claims}),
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
            length = min(int(self.headers.get("Content-Length") or 0), 65536)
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
        "claims": claims if claims is not None else load_claims(),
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

    p_show = sub.add_parser("show", help="show one claim + audit history")
    p_show.add_argument("claim_id")

    p_decide = sub.add_parser("decide", help="record a decision (never publishes)")
    p_decide.add_argument("claim_id")
    p_decide.add_argument("action", choices=ACTIONS)
    p_decide.add_argument("--reviewer", required=True)
    p_decide.add_argument("--note", default="")

    p_hist = sub.add_parser("history", help="audit history for one claim")
    p_hist.add_argument("claim_id")

    p_export = sub.add_parser("export", help="export claims + decisions as JSON")
    p_export.add_argument("--out", required=True)

    args = parser.parse_args(argv)
    claims = load_claims()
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
            for c in filter_claims(claims, classification=args.classification,
                                   chapter=args.chapter, search=args.search):
                latest = store.history(c["claim_id"])
                state = latest[-1]["action"] if latest else "unreviewed"
                print(f"{c['claim_id']}\tch{c['chapter']}\t{c['classification']}"
                      f"\t{state}\t{c['original_claim'][:90]}")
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
            payload = {
                "exported_at": utc_now_iso(), "publication_allowed": False,
                "claims": [claim_with_review(c, store, with_history=True)
                           for c in claims],
            }
            Path(args.out).write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"wrote {args.out} ({len(claims)} claims, "
                  f"{len(store.all_decisions())} decisions, publication_allowed=false)")
            return 0
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
