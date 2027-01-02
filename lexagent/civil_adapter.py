"""Sprint10 Lane D — isolated, read-only Civil Academy adapter.

Scope (owner-authorized, strict Rs.0): local verification of the five
authorized compiled manuscripts Ch65/Ch75-Ch78 against the in-repo
Pilot-500 adjudication snapshot. This module is deliberately isolated:

* read-only — it opens manuscripts/snapshot for reading and hashes them;
  it has no write, publish, deploy, network, or live-API code path;
* website-untouched — it imports nothing from the API/website/runtime
  stack and refuses non-manuscript (e.g. ``.html``) inputs;
* fail-closed — any snapshot claiming ``publication_allowed=true``,
  Gate 0 closed, or Level A > 0 is rejected, as is any chapter outside
  the authorized set or any path escaping the manuscript root;
* approve != publish — human-review decisions are validated and returned
  as records for the caller; nothing here persists or publishes them.

A claim is never promoted by this adapter: classifications are reported
exactly as adjudicated, anchor match is not proposition proof, and every
draft correction is either traceable to named evidence anchors or carries
an explicit missing-evidence warning. ``publication_allowed`` is False in
every returned structure. Gate 0 OPEN, Level A 0.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]
AUTHORIZED_CHAPTERS = (65, 75, 76, 77, 78)
# Workspace-relative manuscript paths, as recorded in the adjudication
# snapshot's ``source_file`` fields (Ch65/75-78 compiled Neon High).
MANUSCRIPT_RELATIVE = {
    65: "civil-law-practice-academy/phases-07-08/PHASE-07/CH-65-complete-compiled-neon-high.md",
    75: "civil-law-practice-academy/phases-07-08/PHASE-08/CH-75-complete-compiled-neon-high.md",
    76: "civil-law-practice-academy/phases-07-08/PHASE-08/CH-76-complete-compiled-neon-high.md",
    77: "civil-law-practice-academy/phases-07-08/PHASE-08/CH-77-complete-compiled-neon-high.md",
    78: "civil-law-practice-academy/phases-07-08/PHASE-08/CH-78-complete-compiled-neon-high.md",
}
CLASSIFICATIONS = ("supported", "partially-supported", "awaiting-human-review",
                   "contradicted", "outdated")
DECISIONS = ("approve", "reject", "request-evidence")
MISSING_EVIDENCE_WARNING = (
    "MISSING-EVIDENCE WARNING: this draft correction has no traceable "
    "primary-evidence anchor in the snapshot; do not approve it without "
    "locating primary evidence first. / ਸਬੂਤ ਗੁੰਮ ਚੇਤਾਵਨੀ — ਮੁੱਢਲਾ ਸਬੂਤ "
    "ਲੱਭੇ ਬਿਨਾਂ ਮਨਜ਼ੂਰ ਨਾ ਕਰੋ। (PA Muse-drafted, pending Sim sign-off)"
)
GATE0_STATUS = "OPEN"
GATE0_CRITERIA = "2/12 met, 3 partial, 7 unmet (Sprint05 compliance pack)"


class CivilAdapterError(ValueError):
    """Fail-closed refusal: unauthorized chapter/path or unsafe snapshot."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def latest_snapshot(repo_root: Path = REPO_ROOT) -> "tuple[int, Path, Optional[Path]]":
    """Highest adjudication snapshot in-repo (Sprint09 at head 9766a3b;
    auto-discovers a later sprint snapshot when the legal lane lands it)."""
    best = None
    for pattern in ("data/pilot500_sprint*/adjudication_sprint*.json",
                    "data/sprint*_legal/adjudication_sprint*.json"):
        for path in sorted(repo_root.glob(pattern)):
            m = re.search(r"adjudication_sprint(\d+)\.json$", path.name)
            if m and (best is None or int(m.group(1)) > best[0]):
                best = (int(m.group(1)), path)
    if best is None:
        raise CivilAdapterError("no adjudication snapshot found in repo")
    n, adj_path = best
    corr = adj_path.parent / f"corrections_status_sprint{n:02d}.json"
    return n, adj_path, corr if corr.exists() else None


def load_snapshot(repo_root: Path = REPO_ROOT) -> Dict[str, Any]:
    """Load + safety-check the latest snapshot. Read-only."""
    n, adj_path, corr_path = latest_snapshot(repo_root)
    adj = json.loads(adj_path.read_text(encoding="utf-8"))
    if adj.get("publication_allowed") is not False:
        raise CivilAdapterError("snapshot publication_allowed is not false; refusing")
    if adj.get("gate0_status") != GATE0_STATUS:
        raise CivilAdapterError("snapshot Gate 0 is not OPEN; refusing")
    if adj.get("level_a_count") != 0:
        raise CivilAdapterError("snapshot Level A is not 0; refusing")
    corr_doc = json.loads(corr_path.read_text(encoding="utf-8")) if corr_path else {}
    if corr_doc and corr_doc.get("publication_allowed") is not False:
        raise CivilAdapterError("corrections publication_allowed is not false; refusing")
    corrections = {}
    for c in corr_doc.get("corrections", []) + corr_doc.get("new_draft_corrections", []):
        corrections[c["claim_id"]] = c
    return {"sprint": n, "adjudication_path": str(adj_path.relative_to(repo_root)),
            "claims": adj["claims"], "corrections": corrections,
            "gate0_status": GATE0_STATUS, "gate0_criteria": GATE0_CRITERIA,
            "level_a": 0, "publication_allowed": False,
            "approve_is_not_publish": True}


def normalize_anchors(claim: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Cumulative evidence anchors across every sprint field.

    Anchor fields are per-sprint deltas (base/Sprint07/08 dicts, Sprint09
    lists); reading only the newest field drops traceable evidence. All
    fields are merged and de-duplicated by (source, anchor, url).
    """
    out: List[Dict[str, Any]] = []
    seen = set()
    for field in sorted(k for k in claim if k.startswith("evidence_anchor")):
        raw = claim.get(field)
        entries = raw if isinstance(raw, list) else [raw] if isinstance(raw, dict) else []
        for e in entries:
            if not isinstance(e, dict) or not e:
                continue
            anchor = (e.get("anchor") or e.get("provision")
                      or ", ".join(e.get("anchors") or []))
            item = {"identity": e.get("identity") or e.get("source_id") or "primary anchor",
                    "source_id": e.get("source_id") or "",
                    "anchor": anchor, "url": e.get("url") or "",
                    "excerpt": e.get("excerpt") or "",
                    "retrieval_date": e.get("retrieval_date") or "",
                    "excerpt_sha256": e.get("excerpt_sha256") or {},
                    "recorded_in": field}
            key = (item["identity"], item["anchor"], item["url"])
            if key not in seen:
                seen.add(key)
                out.append(item)
    return out


def manuscript_path(chapter: int, manuscript_root: Path) -> Path:
    """Resolve an authorized manuscript under ``manuscript_root`` only."""
    if chapter not in AUTHORIZED_CHAPTERS:
        raise CivilAdapterError(
            f"chapter {chapter} not authorized (only {AUTHORIZED_CHAPTERS})")
    root = Path(manuscript_root).expanduser().resolve()
    path = (root / MANUSCRIPT_RELATIVE[chapter]).resolve()
    if root not in path.parents:
        raise CivilAdapterError("manuscript path escapes manuscript root; refusing")
    if path.suffix != ".md" or "complete-compiled" not in path.name:
        raise CivilAdapterError("not an authorized compiled manuscript; refusing")
    if not path.is_file():
        raise CivilAdapterError(f"manuscript not found: {path}")
    return path


def _paragraphs(lines: List[str]) -> List[Dict[str, Any]]:
    """Blank-line-separated paragraphs with 1-based line spans."""
    paras, start = [], None
    for i, line in enumerate(lines, 1):
        if line.strip() and start is None:
            start = i
        elif not line.strip() and start is not None:
            paras.append({"line_start": start, "line_end": i - 1,
                          "text": "\n".join(lines[start - 1:i - 1])})
            start = None
    if start is not None:
        paras.append({"line_start": start, "line_end": len(lines),
                      "text": "\n".join(lines[start - 1:])})
    return paras


def paragraph_evidence(claim: Dict[str, Any], lines: List[str],
                       paras: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Locate the claim's verbatim text in the manuscript (read-only).

    Exact substring search over the full text (claims may span lines);
    reports the containing paragraph, its line span and SHA-256, and any
    drift from the snapshot's recorded line number. Not-found is a
    discrepancy, never silently treated as verified.
    """
    verbatim = claim["verbatim_text"]
    text = "\n".join(lines)
    idx = text.find(verbatim.strip()) if verbatim.strip() else -1
    if idx < 0:
        # Whitespace-normalized fallback, labelled as such.
        norm = re.sub(r"\s+", " ", text)
        nidx = norm.find(re.sub(r"\s+", " ", verbatim.strip()))
        return {"located": False, "match": "normalized-only" if nidx >= 0 else "not-found",
                "recorded_line": claim["line_number"], "found_line": None,
                "line_drift": None, "paragraph": None}
    found_line = text.count("\n", 0, idx) + 1
    para = next((p for p in paras
                 if p["line_start"] <= found_line <= p["line_end"]), None)
    return {"located": True, "match": "exact",
            "recorded_line": claim["line_number"], "found_line": found_line,
            "line_drift": found_line - claim["line_number"],
            "paragraph": None if para is None else {
                "line_start": para["line_start"], "line_end": para["line_end"],
                "sha256": _sha256(para["text"].encode("utf-8")),
                "text": para["text"]}}


def _classification(claim: Dict[str, Any], sprint: int) -> str:
    cls = (claim.get(f"classification_sprint{sprint:02d}")
           or claim.get("classification_sprint08") or claim.get("classification"))
    if cls not in CLASSIFICATIONS:
        raise CivilAdapterError(f"unknown classification {cls!r} for {claim['claim_id']}")
    return cls


def _correction_for(claim: Dict[str, Any], snapshot: Dict[str, Any],
                    evidence: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    n = snapshot["sprint"]
    co = snapshot["corrections"].get(claim["claim_id"], {})
    text = (co.get(f"draft_correction_sprint{n:02d}")
            or co.get("draft_correction_sprint08")
            or claim.get("draft_correction_or_null") or "")
    if not text:
        return None
    linked = [e["identity"] for e in evidence]
    return {"claim_id": claim["claim_id"], "draft_correction": text,
            "verdict": co.get(f"sprint{n:02d}_verdict") or co.get("sprint08_verdict") or "",
            "status": "draft-only-human-review-required-never-auto-publish",
            "evidence_identities": linked,
            "traceability": ("evidence-linked: " + "; ".join(linked)) if linked
                            else MISSING_EVIDENCE_WARNING,
            "missing_evidence_warning": "" if linked else MISSING_EVIDENCE_WARNING,
            "publication_allowed": False, "approve_is_not_publish": True}


def verify_chapter(chapter: int, manuscript_root: Path,
                   snapshot: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Chapter verification report: paragraph evidence + discrepancies.

    Read-only: the manuscript is hashed before/after in tests to prove no
    mutation; this function itself only reads.
    """
    snapshot = snapshot or load_snapshot()
    path = manuscript_path(chapter, manuscript_root)
    raw = path.read_bytes()
    lines = raw.decode("utf-8", errors="replace").splitlines()
    paras = _paragraphs(lines)
    claims = [c for c in snapshot["claims"] if c["chapter"] == chapter]
    items, discrepancies = [], []
    for claim in claims:
        cls = _classification(claim, snapshot["sprint"])
        evidence = normalize_anchors(claim)
        para = paragraph_evidence(claim, lines, paras)
        correction = _correction_for(claim, snapshot, evidence)
        item = {"claim_id": claim["claim_id"], "chapter": chapter,
                "language": claim["language"], "classification": cls,
                "original_text": claim["verbatim_text"],
                "source_file": claim["source_file"],
                "paragraph_evidence": para, "primary_evidence": evidence,
                "evidence_gap": "" if evidence else
                    "No primary evidence located — request-evidence is a valid decision.",
                "draft_correction": correction,
                "human_review": {"decision": "", "reviewer": "",
                                 "decision_note": "", "decision_date": ""},
                "publication_allowed": False, "approve_is_not_publish": True}
        items.append(item)
        if not para["located"]:
            discrepancies.append({"claim_id": claim["claim_id"], "kind": "verbatim-not-located",
                                  "detail": f"match={para['match']} recorded_line={para['recorded_line']}"})
        elif para["line_drift"]:
            discrepancies.append({"claim_id": claim["claim_id"], "kind": "line-drift",
                                  "detail": f"recorded {para['recorded_line']} found {para['found_line']}"})
        if cls in ("contradicted", "outdated"):
            discrepancies.append({"claim_id": claim["claim_id"], "kind": f"classification-{cls}",
                                  "detail": "known issue — human review first"})
        if correction and correction["missing_evidence_warning"]:
            discrepancies.append({"claim_id": claim["claim_id"],
                                  "kind": "correction-missing-evidence",
                                  "detail": MISSING_EVIDENCE_WARNING})
    counts = Counter(i["classification"] for i in items)
    corrections = [i["draft_correction"] for i in items if i["draft_correction"]]
    return {"chapter": chapter, "manuscript": str(path),
            "manuscript_sha256": _sha256(raw), "manuscript_bytes": len(raw),
            "snapshot_sprint": snapshot["sprint"], "total_claims": len(items),
            "counts": dict(counts),
            "located_exact": sum(1 for i in items if i["paragraph_evidence"]["located"]),
            "with_primary_evidence": sum(1 for i in items if i["primary_evidence"]),
            "draft_corrections": len(corrections),
            "corrections_evidence_linked": sum(1 for c in corrections if c["evidence_identities"]),
            "corrections_missing_evidence": sum(1 for c in corrections if c["missing_evidence_warning"]),
            "discrepancies": discrepancies, "items": items,
            "gate0_status": GATE0_STATUS, "level_a": 0,
            "publication_allowed": False, "approve_is_not_publish": True,
            "read_only": True, "website_touched": False}


def human_review_queue(chapters: Iterable[int], manuscript_root: Path,
                       snapshot: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Urgent-first review queue with blank decisions (approve != publish)."""
    snapshot = snapshot or load_snapshot()
    queue = []
    for chapter in chapters:
        report = verify_chapter(chapter, manuscript_root, snapshot)
        for item in report["items"]:
            queue.append({k: item[k] for k in
                          ("claim_id", "chapter", "classification", "original_text",
                           "primary_evidence", "evidence_gap", "draft_correction",
                           "human_review", "publication_allowed",
                           "approve_is_not_publish")})
    def rank(it):
        if it["classification"] in ("contradicted", "outdated"):
            return (0, it["chapter"], it["claim_id"])
        if it["draft_correction"]:
            return (1, it["chapter"], it["claim_id"])
        return ({"awaiting-human-review": 2, "partially-supported": 3,
                 "supported": 4}[it["classification"]], it["chapter"], it["claim_id"])
    return sorted(queue, key=rank)


def validate_decision(claim_id: str, decision: str, reviewer: str = "",
                      note: str = "", decision_date: str = "") -> Dict[str, Any]:
    """Validate a human decision; returns a record, persists/publishes nothing.

    ``publish`` (and any non-review action) is refused outright: approve
    records review only, ``publication_allowed`` stays False.
    """
    if decision not in DECISIONS:
        raise CivilAdapterError(
            f"decision {decision!r} refused; only {DECISIONS} "
            "(approve != publish, no publish action exists)")
    return {"claim_id": claim_id, "decision": decision, "reviewer": reviewer,
            "decision_note": note, "decision_date": decision_date,
            "publication_allowed": False, "approve_is_not_publish": True,
            "persisted": False, "published": False}


def run_local_e2e(manuscript_root: Path,
                  snapshot: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Local end-to-end over all authorized manuscripts (read-only)."""
    snapshot = snapshot or load_snapshot()
    chapters = [verify_chapter(c, manuscript_root, snapshot)
                for c in AUTHORIZED_CHAPTERS]
    totals = Counter()
    for ch in chapters:
        totals.update(ch["counts"])
    return {"mode": "isolated-read-only-civil-adapter-local-e2e",
            "snapshot_sprint": snapshot["sprint"],
            "adjudication_path": snapshot["adjudication_path"],
            "chapters": [{k: ch[k] for k in
                          ("chapter", "manuscript_sha256", "total_claims", "counts",
                           "located_exact", "with_primary_evidence",
                           "draft_corrections", "corrections_evidence_linked",
                           "corrections_missing_evidence")}
                         | {"discrepancies": len(ch["discrepancies"])}
                         for ch in chapters],
            "total_claims": sum(ch["total_claims"] for ch in chapters),
            "counts": dict(totals),
            "located_exact": sum(ch["located_exact"] for ch in chapters),
            "draft_corrections": sum(ch["draft_corrections"] for ch in chapters),
            "corrections_missing_evidence":
                sum(ch["corrections_missing_evidence"] for ch in chapters),
            "discrepancies": [d | {"chapter": ch["chapter"]}
                              for ch in chapters for d in ch["discrepancies"]],
            "gate0_status": GATE0_STATUS, "gate0_criteria": GATE0_CRITERIA,
            "level_a": 0, "publication_allowed": False,
            "approve_is_not_publish": True, "read_only": True,
            "website_touched": False, "live_api_calls": 0, "cost_inr": 0}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manuscript-root", default=str(Path.home() / "workspace"),
                        help="workspace root containing the authorized manuscripts")
    parser.add_argument("--chapter", type=int, choices=AUTHORIZED_CHAPTERS,
                        help="single chapter (default: all authorized, summary only)")
    args = parser.parse_args(argv)
    if args.chapter:
        report = verify_chapter(args.chapter, Path(args.manuscript_root))
        report = {k: v for k, v in report.items() if k != "items"}
    else:
        report = run_local_e2e(Path(args.manuscript_root))
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
