"""Warn-only schema / typed-edge validation + integrity census for the
legal citation graph (autonomous loop iteration 3, GRAPH-VAL-001).

Muse lane: legal graph intelligence / independent evaluation only.
Strict Rs.0, stdlib only, no live API, publication_allowed=False,
Gate 0 OPEN, Level A 0 preserved. This module NEVER mutates, filters,
promotes or demotes any edge or retrieval pair: it only reports.
Traversal/retrieval behaviour is therefore unchanged by construction
(verified by test: expand_graph output identical before/after).

Rules (violations):
  GV01 required field missing/empty (edge_id, from, to, relation,
       relation_family, status)
  GV02 unknown relation_family
  GV03 unknown status (only verified|candidate)
  GV04 self-loop edge (from == to)
  GV05 duplicate edge_id
  GV06 duplicate (from, to, relation) triple
  GV07 treatment family/relation present -- treatment is never inferred
       from citation alone; any such edge needs human review before use
  GV08 verified edge missing anchor/provenance/source_id
  GV09 publication_allowed is not False or level_a_claim is not False
  GV10 evidence_url present but not https
  GV11 retrieval pair references unknown edge_id
  GV12 pair upgrades a candidate edge to a verified pair, or pair
       family != edge relation_family (downgrade verified->candidate
       is allowed and reported as a warning, never an upgrade)
  GV13 pair endpoint not in known corpus doc ids (when supplied),
       missing endpoint, or pair self-loop
  GV14 pair status not in {verified, candidate} (exact spelling;
       prevents bypassing GV12 by case/whitespace variants)

Warnings (reported, not violations): verified edge without
evidence_url; pair downgrading a verified edge to candidate;
one edge_id mapped to multiple doc pairs.

Iteration 4 (GRAPH-VAL-002) adds a warn-only source cross-check:
every edge ``source_id`` is resolved against the Gate 0 register
(``data/gate0/source_register.json``) or flagged with a reason
(GW04 unresolved/non-register id; GW05 verified edge whose register
entry is not official-primary; GW06 evidence_url differs from the
register URL -- often a more specific official page, not verified
here). GW01 verified edges without evidence_url are classified as
register-excerpt-backed vs a true gap. Nothing is backfilled,
promoted or demoted: classification only, Gate 0 stays OPEN.

Iteration 5 (GRAPH-VAL-003) adds a warn-only GW01 anchor-overlap
check: each verified edge without evidence_url has its anchor split
into components and compared, with exact original strings reported,
against its register entry's ``anchors`` list. ``anchor_matched``
means at least one component overlaps a register anchor (exact, or
one is a word-boundary prefix of the other); it is NOT proposition
support, licence or Level A. Unmatched edges warn as GW08. Nothing
is backfilled, promoted or demoted.

Iteration 6 (GRAPH-VAL-004) extends the same warn-only check to the
remaining verified edges WITH evidence_url (GW09 anchor_unmatched;
GW10 source_id unresolved in register, so no register anchors exist
to check against -- flagged separately, never counted matched).
Together GW01 (10) + remaining (13) cover all 23 verified edges.
String overlap only, as above; nothing is mutated or demoted.

Iteration 7 (GRAPH-VAL-005) adds ``gw09_disposition_check``: a
proposal package for the 5 GW09 anchor_unmatched edges is validated
against the live edges/register (exact strings, exact GW09 set,
>=2 options each, no authenticity/Level A/publication upgrade).
The package itself (docs/autonomous-loop/graph-gw09-dispositions.json)
is proposal-only: register and edges are never mutated here, and a
stale or tampered proposal fails the check instead of passing silently.

    python -m lexagent.graph_validation --census   # JSON, exit 0 warn-only
    python -m lexagent.graph_validation --census --strict  # exit 1 if violations
"""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

REPO = Path(__file__).resolve().parent.parent
EDGE_SOURCES = (
    ("data/graph_sprint06/graph_sprint06.json", "edges"),
    ("data/graph_sprint07/graph_sprint07.json", "new_edges_sprint07"),
    ("data/graph_sprint08/graph_sprint08.json", "new_edges_sprint08"),
)
PAIRS_SOURCE = "data/graph_sprint08/graph_sprint08.json"
CORPUS_SOURCES = (
    "data/benchmark_auth_sprint06/corpus.jsonl",
    "data/graph_sprint08/destination_corpus.jsonl",
)
REGISTER_SOURCE = "data/gate0/source_register.json"

REQUIRED_FIELDS = ("edge_id", "from", "to", "relation",
                   "relation_family", "status")
ALLOWED_FAMILIES = frozenset({
    "citation", "amendment", "structural", "temporal", "hierarchy",
    "saving", "repeal", "reuse_candidate", "treatment",
})
ALLOWED_STATUSES = frozenset({"verified", "candidate"})
TREATMENT_RELATIONS = frozenset({
    "overrules", "follows", "distinguishes", "affirms", "supersedes",
    "per_incuriam", "treatment",
})
VERIFIED_PROVENANCE_FIELDS = ("anchor", "provenance", "source_id")


def _violation(rule: str, subject: str, detail: str) -> Dict[str, str]:
    return {"rule": rule, "subject": subject, "detail": detail}


def validate_graph(edges: Sequence[Dict[str, Any]],
                   pairs: Sequence[Dict[str, Any]] = (),
                   known_doc_ids: Optional[Sequence[str]] = None
                   ) -> Dict[str, Any]:
    """Pure, warn-only validation. Inputs are never mutated."""
    violations: List[Dict[str, str]] = []
    warnings: List[Dict[str, str]] = []
    by_id: Dict[str, Dict[str, Any]] = {}
    seen_triples: Dict[tuple, str] = {}

    for edge in edges:
        eid = str(edge.get("edge_id") or "<missing>")
        for field_name in REQUIRED_FIELDS:
            if not str(edge.get(field_name) or "").strip():
                violations.append(_violation(
                    "GV01", eid, f"required field {field_name!r} missing/empty"))
        family = edge.get("relation_family")
        if family and family not in ALLOWED_FAMILIES:
            violations.append(_violation(
                "GV02", eid, f"unknown relation_family {family!r}"))
        status = edge.get("status")
        if status and status not in ALLOWED_STATUSES:
            violations.append(_violation(
                "GV03", eid, f"unknown status {status!r}"))
        if edge.get("from") and edge.get("from") == edge.get("to"):
            violations.append(_violation("GV04", eid, "self-loop edge"))
        if edge.get("edge_id"):
            if eid in by_id:
                violations.append(_violation(
                    "GV05", eid, "duplicate edge_id"))
            else:
                by_id[eid] = edge
        triple = (edge.get("from"), edge.get("to"), edge.get("relation"))
        if all(triple):
            if triple in seen_triples:
                violations.append(_violation(
                    "GV06", eid,
                    f"duplicate (from,to,relation) of {seen_triples[triple]}"))
            else:
                seen_triples[triple] = eid
        if family == "treatment" or edge.get("relation") in TREATMENT_RELATIONS:
            violations.append(_violation(
                "GV07", eid,
                "treatment edge present; never inferred from citation, "
                "human review required"))
        if status == "verified":
            for field_name in VERIFIED_PROVENANCE_FIELDS:
                if not str(edge.get(field_name) or "").strip():
                    violations.append(_violation(
                        "GV08", eid,
                        f"verified edge missing {field_name!r}"))
            if not edge.get("evidence_url"):
                warnings.append(_violation(
                    "GW01", eid, "verified edge without evidence_url"))
        if edge.get("publication_allowed") is not False \
                or edge.get("level_a_claim") is not False:
            violations.append(_violation(
                "GV09", eid,
                "publication_allowed/level_a_claim must both be False"))
        url = edge.get("evidence_url")
        if url and not str(url).startswith("https://"):
            violations.append(_violation(
                "GV10", eid, f"evidence_url not https: {url!r}"))

    known = set(known_doc_ids) if known_doc_ids is not None else None
    pair_edge_counts = Counter(p.get("edge_id") for p in pairs)
    for pair in pairs:
        pid = str(pair.get("edge_id") or "<missing>")
        if pair.get("status") not in ALLOWED_STATUSES:
            violations.append(_violation(
                "GV14", pid,
                f"unknown pair status {pair.get('status')!r}"))
        edge = by_id.get(pid)
        if edge is None:
            violations.append(_violation(
                "GV11", pid, "pair references unknown edge_id"))
        else:
            if pair.get("status") == "verified" \
                    and edge.get("status") != "verified":
                violations.append(_violation(
                    "GV12", pid,
                    "pair upgrades candidate edge to verified pair"))
            elif pair.get("family") != edge.get("relation_family"):
                violations.append(_violation(
                    "GV12", pid,
                    f"pair family {pair.get('family')!r} != edge family "
                    f"{edge.get('relation_family')!r}"))
            if pair.get("status") == "candidate" \
                    and edge.get("status") == "verified":
                warnings.append(_violation(
                    "GW02", pid,
                    "pair downgrades verified edge to candidate "
                    "(allowed, sensitivity only)"))
        if not pair.get("from_doc") or not pair.get("to_doc"):
            violations.append(_violation(
                "GV13", pid, "pair endpoint missing/empty"))
        elif pair.get("from_doc") == pair.get("to_doc"):
            violations.append(_violation("GV13", pid, "pair self-loop"))
        elif known is not None and (
                pair.get("from_doc") not in known
                or pair.get("to_doc") not in known):
            violations.append(_violation(
                "GV13", pid,
                f"pair endpoint not in corpus: {pair.get('from_doc')!r} "
                f"-> {pair.get('to_doc')!r}"))
    for pid, count in sorted(pair_edge_counts.items(),
                             key=lambda kv: str(kv[0])):
        if count > 1:
            warnings.append(_violation(
                "GW03", str(pid),
                f"edge_id mapped to {count} doc pairs"))

    return {
        "mode": "warn_only",
        "publication_allowed": False,
        "gate0_status": "OPEN",
        "level_a_count": 0,
        "edges_checked": len(edges),
        "pairs_checked": len(pairs),
        "violations": violations,
        "warnings": warnings,
        "violations_by_rule": dict(sorted(Counter(
            v["rule"] for v in violations).items())),
        "warnings_by_rule": dict(sorted(Counter(
            w["rule"] for w in warnings).items())),
    }


def load_existing_graph(repo: Path = REPO):
    edges: List[Dict[str, Any]] = []
    for rel, key in EDGE_SOURCES:
        edges.extend(json.loads((repo / rel).read_text(encoding="utf-8"))[key])
    pairs = json.loads(
        (repo / PAIRS_SOURCE).read_text(encoding="utf-8"))["retrieval_doc_pairs"]
    doc_ids: List[str] = []
    for rel in CORPUS_SOURCES:
        for line in (repo / rel).read_text(encoding="utf-8").splitlines():
            if line.strip():
                doc_ids.append(json.loads(line)["id"])
    return edges, pairs, doc_ids


def source_cross_check(edges: Sequence[Dict[str, Any]],
                       register_docs: Sequence[Dict[str, Any]]
                       ) -> Dict[str, Any]:
    """Warn-only: resolve each edge source_id against the Gate 0 register.

    Pure and non-mutating. A resolved id is NOT a licence, counsel
    approval or Level A claim -- register authenticity/counsel/Gate 0
    states are reported verbatim so a verified edge resting on a
    pending/candidate register entry stays visible (GW05).
    """
    register: Dict[Any, Dict[str, Any]] = {}
    warnings: List[Dict[str, str]] = []
    for doc in register_docs:
        if not isinstance(doc, dict) or not doc.get("source_id"):
            warnings.append(_violation(
                "GW07", "<register>", "malformed register entry ignored"))
            continue
        if doc["source_id"] in register:
            warnings.append(_violation(
                "GW07", str(doc["source_id"]),
                "duplicate register source_id; first entry kept, "
                "later entry ignored (no authenticity upgrade)"))
            continue
        register[doc["source_id"]] = doc
    rows: List[Dict[str, Any]] = []
    for edge in edges:
        eid = str(edge.get("edge_id") or "<missing>")
        sid = edge.get("source_id")
        if sid is not None and not isinstance(sid, str):
            sid = str(sid)
        if isinstance(sid, str):
            sid = sid.strip() or None
        doc = register.get(sid) if sid else None
        if not sid:
            resolution, reason = "missing_source_id", "edge has no source_id"
        elif doc is None:
            resolution = "unresolved_non_register_id"
            reason = (f"source_id {sid!r} is not a Gate 0 register entry; "
                      "register entry required before Gate 0 reliance")
        else:
            resolution, reason = "resolved_register", ""
        url = edge.get("evidence_url") or None
        register_url = (doc or {}).get("url") or None
        if url and register_url:
            url_class = ("present_matches_register_url" if url == register_url
                         else "present_differs_from_register_url")
        elif url:
            url_class = ("present_register_url_missing" if doc is not None
                         else "present_unresolved_source")
        elif register_url:
            url_class = "absent_register_url_available"
        elif doc is not None:
            url_class = "absent_no_register_url"
        else:
            url_class = "absent_unresolved_source"
        gw01_class = None
        if edge.get("status") == "verified" and not url:
            if doc is not None and str(doc.get("excerpt") or "").strip() \
                    and register_url:
                gw01_class = "register_excerpt_present"
            elif doc is not None:
                gw01_class = "register_entry_missing_excerpt_or_url"
            else:
                gw01_class = "unresolved_gap"
        if resolution != "resolved_register":
            warnings.append(_violation("GW04", eid, reason))
        if edge.get("status") == "verified" and doc is not None \
                and doc.get("authenticity_status") != "official-primary":
            warnings.append(_violation(
                "GW05", eid,
                f"verified edge rests on register {sid} with "
                f"authenticity_status={doc.get('authenticity_status')!r} "
                "(not official-primary); no demotion, human/Gate 0 "
                "review required"))
        if url_class == "present_differs_from_register_url":
            warnings.append(_violation(
                "GW06", eid,
                "evidence_url differs from register URL (may be a more "
                "specific official page; equivalence not verified here)"))
        rows.append({
            "edge_id": eid, "status": edge.get("status"), "source_id": sid,
            "resolution": resolution, "reason": reason,
            "register_authenticity": (doc or {}).get("authenticity_status"),
            "register_counsel_review": (doc or {}).get(
                "counsel_review_status"),
            "register_gate0_status": (doc or {}).get("gate0_status"),
            "evidence_url_class": url_class, "gw01_class": gw01_class,
        })
    used = {r["source_id"] for r in rows}
    return {
        "mode": "warn_only",
        "register_source": REGISTER_SOURCE,
        "register_documents": len(register_docs),
        "edges_checked": len(rows),
        "by_resolution": dict(sorted(Counter(
            r["resolution"] for r in rows).items())),
        "by_status_and_authenticity": dict(sorted(Counter(
            f"{r['status']}/{r['register_authenticity'] or 'unresolved'}"
            for r in rows).items())),
        "evidence_url_classes": dict(sorted(Counter(
            r["evidence_url_class"] for r in rows).items())),
        "gw01_classes": dict(sorted(Counter(
            r["gw01_class"] for r in rows if r["gw01_class"]).items())),
        "unused_register_documents": sorted(
            str(s) for s in register if s not in used),
        "warnings": warnings,
        "warnings_by_rule": dict(sorted(Counter(
            w["rule"] for w in warnings).items())),
        "rows": rows,
    }


def _norm_anchor(text: Any) -> str:
    t = re.sub(r"\s+", " ", str(text or "").strip().lower())
    t = re.sub(r"^ss\.", "s.", t)
    return t.rstrip(" .;")


def _anchor_components(anchor: Any) -> List[str]:
    """Split a compound edge anchor into exact-string components.

    Splits on ';', ',' and standalone 'and'; expands a trailing
    'paras N-M' range into one component per paragraph. Original
    component strings are preserved for reporting.
    """
    parts: List[str] = []
    for chunk in re.split(r"[;,]|\band\b", str(anchor or "")):
        chunk = chunk.strip()
        if not chunk:
            continue
        m = re.match(r"^(.*?)\bparas\s+(\d+)\s*-\s*(\d+)$", chunk,
                     flags=re.IGNORECASE)
        # Cap range expansion (adversarial "paras 1-9999" must not
        # explode); oversized/reversed ranges stay one component.
        if m and int(m.group(2)) <= int(m.group(3)) <= int(m.group(2)) + 20:
            for n in range(int(m.group(2)), int(m.group(3)) + 1):
                parts.append(f"{m.group(1).strip()} para {n}".strip())
        else:
            parts.append(chunk)
    return parts


def _anchors_overlap(component: str, register_anchor: str) -> bool:
    a, b = _norm_anchor(component), _norm_anchor(register_anchor)
    if not a or not b:
        return False
    if a == b:
        return True
    # One is a prefix of the other at a word/parenthesis boundary,
    # e.g. edge "Schedule para 1" vs register "Schedule para 1 (CPC
    # s.26 proviso)", or edge "s.49 proviso footnote" vs "s.49 proviso".
    # Boundary requirement prevents "s.49" matching "s.490".
    if b.startswith(a) and b[len(a)] in " (":
        return True
    if a.startswith(b) and a[len(b)] in " (":
        return True
    return False


def _anchor_overlap_rows(edges, register_docs, *, with_evidence_url,
                         unmatched_rule):
    register: Dict[Any, Dict[str, Any]] = {}
    for doc in register_docs:
        if isinstance(doc, dict) and doc.get("source_id") \
                and doc["source_id"] not in register:
            register[doc["source_id"]] = doc
    rows: List[Dict[str, Any]] = []
    warnings: List[Dict[str, str]] = []
    for edge in edges:
        if edge.get("status") != "verified":
            continue
        if bool(edge.get("evidence_url")) != with_evidence_url:
            continue
        eid = str(edge.get("edge_id") or "<missing>")
        sid = edge.get("source_id")
        sid = sid.strip() if isinstance(sid, str) else sid
        doc = register.get(sid) if isinstance(sid, str) and sid else None
        raw_anchors = (doc or {}).get("anchors")
        # A bare string is malformed register data, not a list of
        # one-character anchors: treat as no anchors (unmatched).
        register_anchors = ([str(a) for a in raw_anchors]
                            if isinstance(raw_anchors, (list, tuple))
                            else [])
        components = _anchor_components(edge.get("anchor"))
        matched_pairs, unmatched = [], []
        for comp in components:
            hits = [ra for ra in register_anchors
                    if _anchors_overlap(comp, ra)]
            # Longest register anchor wins (most specific), e.g.
            # "s.49 proviso footnote" -> "s.49 proviso", not "s.49".
            hit = max(hits, key=len) if hits else None
            if hit is None:
                unmatched.append(comp)
            else:
                matched_pairs.append({"edge_component": comp,
                                      "register_anchor": hit})
        if doc is None:
            classification = "anchor_unresolved_source"
            warnings.append(_violation(
                "GW10", eid,
                f"source_id {sid!r} is not a Gate 0 register entry; "
                "edge anchor cannot be checked against register "
                "anchors (flagged separately, not matched); "
                "register entry + human/Gate 0 review required, "
                "no status change"))
        elif matched_pairs:
            classification = "anchor_matched"
        else:
            classification = "anchor_unmatched"
            warnings.append(_violation(
                unmatched_rule, eid,
                f"edge anchor {edge.get('anchor')!r} has no overlap "
                f"with register {sid!r} anchors {register_anchors!r}; "
                "register anchor list or edge anchor needs human/"
                "Gate 0 review, no status change"))
        rows.append({
            "edge_id": eid, "source_id": sid,
            "evidence_url_present": bool(edge.get("evidence_url")),
            "resolution": ("resolved_register" if doc is not None
                           else "unresolved_non_register_id"),
            "edge_anchor": edge.get("anchor"),
            "register_anchors": register_anchors,
            "components": components,
            "matched_pairs": matched_pairs,
            "unmatched_components": unmatched,
            "components_matched": len(matched_pairs),
            "components_total": len(components),
            "classification": classification,
        })
    return rows, warnings


def _anchor_overlap_report(rows, warnings, count_key):
    return {
        "mode": "warn_only",
        "note": "string overlap only; not proposition support, licence "
                "or Level A; Gate 0 OPEN",
        count_key: len(rows),
        "by_classification": dict(sorted(Counter(
            r["classification"] for r in rows).items())),
        "components_matched": sum(r["components_matched"] for r in rows),
        "components_total": sum(r["components_total"] for r in rows),
        "warnings": warnings,
        "warnings_by_rule": dict(sorted(Counter(
            w["rule"] for w in warnings).items())),
        "rows": rows,
    }


def anchor_overlap_check(edges: Sequence[Dict[str, Any]],
                         register_docs: Sequence[Dict[str, Any]]
                         ) -> Dict[str, Any]:
    """Warn-only GW01 anchor overlap vs register anchors. Non-mutating.

    Only verified edges without evidence_url (GW01) are checked.
    anchor_matched = >=1 anchor component overlaps a register anchor;
    component coverage is reported so partial overlap stays visible.
    This is string overlap only -- not proposition support.
    """
    rows, warnings = _anchor_overlap_rows(
        edges, register_docs, with_evidence_url=False,
        unmatched_rule="GW08")
    return _anchor_overlap_report(rows, warnings, "gw01_edges_checked")


def verified_anchor_overlap_check(
        edges: Sequence[Dict[str, Any]],
        register_docs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Warn-only anchor overlap for verified edges WITH evidence_url.

    Complement of anchor_overlap_check (GW01): together they cover
    every verified edge exactly once. Unresolved source_ids (e.g.
    041/042) classify anchor_unresolved_source + GW10, never matched
    or unmatched. Non-mutating; string overlap only.
    """
    rows, warnings = _anchor_overlap_rows(
        edges, register_docs, with_evidence_url=True,
        unmatched_rule="GW09")
    return _anchor_overlap_report(
        rows, warnings, "verified_with_evidence_url_checked")


def gw09_disposition_check(package: Dict[str, Any],
                           edges: Sequence[Dict[str, Any]],
                           register_docs: Sequence[Dict[str, Any]]
                           ) -> Dict[str, Any]:
    """Validate a GW09 disposition proposal package. Warn-only.

    Violations (GD01..): package not proposal-only / Gate 0 not OPEN /
    publication or Level A claimed; proposal set != live GW09 set;
    exact edge/register strings stale vs live data; fewer than two
    options or no recommendation/decision-owed; any option claiming
    an authenticity upgrade or executed mutation. Inputs unmutated.
    """
    violations: List[Dict[str, str]] = []
    if not isinstance(package, dict):
        return {"mode": "warn_only", "proposals_checked": 0,
                "violations": [_violation("GD01", "<package>",
                                           "package is not an object")]}
    if package.get("mode") != "proposal_only_no_register_or_edge_mutation":
        violations.append(_violation("GD01", "<package>",
                                     "mode is not proposal-only"))
    if package.get("gate0_status") != "OPEN" \
            or package.get("publication_allowed") is not False \
            or package.get("level_a_count") != 0 \
            or package.get("human_review_count") != 0:
        violations.append(_violation(
            "GD01", "<package>",
            "Gate 0/publication/Level A/human counts not preserved"))
    live = {r["edge_id"]: r for r in
            verified_anchor_overlap_check(edges, register_docs)["rows"]
            if r["classification"] == "anchor_unmatched"}
    edge_by_id = {str(e.get("edge_id")): e for e in edges}
    register = {d.get("source_id"): d for d in register_docs
                if isinstance(d, dict)}
    proposals = package.get("proposals")
    if not isinstance(proposals, list):
        proposals = []
        violations.append(_violation("GD02", "<package>",
                                     "proposals is not a list"))
    seen = [str(p.get("edge_id")) for p in proposals
            if isinstance(p, dict)]
    if sorted(seen) != sorted(live) or len(seen) != len(set(seen)):
        violations.append(_violation(
            "GD02", "<package>",
            f"proposal set {sorted(seen)} != live GW09 set "
            f"{sorted(live)}"))
    for proposal in proposals:
        if not isinstance(proposal, dict):
            violations.append(_violation("GD02", "<package>",
                                         "proposal is not an object"))
            continue
        eid = str(proposal.get("edge_id"))
        edge, row = edge_by_id.get(eid), live.get(eid)
        if edge is None or row is None:
            continue  # already GD02
        doc = register.get(edge.get("source_id")) or {}
        exact = {
            "edge_anchor": edge.get("anchor"),
            "source_id": edge.get("source_id"),
            "evidence_url": edge.get("evidence_url"),
            "register_anchors": row["register_anchors"],
            "register_document_identity": doc.get("document_identity"),
            "register_authenticity_status": doc.get("authenticity_status"),
            "register_counsel_review_status":
                doc.get("counsel_review_status"),
        }
        for key, want in exact.items():
            if proposal.get(key) != want:
                violations.append(_violation(
                    "GD03", eid,
                    f"{key} stale: proposal {proposal.get(key)!r} "
                    f"!= live {want!r}"))
        if proposal.get("classification") != "anchor_unmatched" \
                or proposal.get("rule") != "GW09":
            violations.append(_violation("GD03", eid,
                                         "rule/classification wrong"))
        options = proposal.get("options")
        if not isinstance(options, list) or len(options) < 2:
            violations.append(_violation("GD04", eid,
                                         "fewer than two options"))
            options = options if isinstance(options, list) else []
        for option in options:
            if not isinstance(option, dict) \
                    or option.get("executed") is not False \
                    or option.get("authenticity_upgrade") is not False:
                violations.append(_violation(
                    "GD05", eid,
                    "option must state executed=false and "
                    "authenticity_upgrade=false"))
        if not str(proposal.get("recommendation") or "").strip() \
                or not str(proposal.get("decision_owed") or "").strip() \
                or not proposal.get("scope_risks"):
            violations.append(_violation(
                "GD04", eid,
                "recommendation/decision_owed/scope_risks missing"))
    return {"mode": "warn_only", "proposals_checked": len(proposals),
            "gw09_edges_live": sorted(live), "violations": violations,
            "note": "proposal validation only; no register/edge "
                    "mutation, Gate 0 OPEN, Level A 0"}


def load_register_docs(repo: Path = REPO) -> List[Dict[str, Any]]:
    register = json.loads(
        (repo / REGISTER_SOURCE).read_text(encoding="utf-8"))
    return list(register.get("documents") or [])


def census(repo: Path = REPO) -> Dict[str, Any]:
    edges, pairs, doc_ids = load_existing_graph(repo)
    report = validate_graph(edges, pairs, doc_ids)
    register_docs = load_register_docs(repo)
    report["source_cross_check"] = source_cross_check(edges, register_docs)
    report["anchor_overlap"] = anchor_overlap_check(edges, register_docs)
    report["verified_anchor_overlap"] = verified_anchor_overlap_check(
        edges, register_docs)
    _ao, _vao = report["anchor_overlap"], report["verified_anchor_overlap"]
    report["verified_anchor_coverage"] = {
        "verified_edges_total": (_ao["gw01_edges_checked"]
                                 + _vao["verified_with_evidence_url_checked"]),
        "gw01_without_evidence_url": _ao["gw01_edges_checked"],
        "with_evidence_url": _vao["verified_with_evidence_url_checked"],
        "by_classification": dict(sorted(Counter(
            [r["classification"] for r in _ao["rows"] + _vao["rows"]]
        ).items())),
        "components_matched": (_ao["components_matched"]
                               + _vao["components_matched"]),
        "components_total": (_ao["components_total"]
                             + _vao["components_total"]),
        "note": "every verified edge classified exactly once; string "
                "overlap only, Gate 0 OPEN, Level A 0",
    }
    report["census"] = {
        "total_edges": len(edges),
        "edges_by_status": dict(sorted(Counter(
            e["status"] for e in edges).items())),
        "edges_by_family": dict(sorted(Counter(
            e["relation_family"] for e in edges).items())),
        "treatment_edges": sum(
            1 for e in edges if e["relation_family"] == "treatment"
            or e["relation"] in TREATMENT_RELATIONS),
        "pairs_total": len(pairs),
        "pairs_by_status": dict(sorted(Counter(
            p["status"] for p in pairs).items())),
        "corpus_docs_known": len(set(doc_ids)),
        "edge_sources": [rel for rel, _ in EDGE_SOURCES],
        "pairs_source": PAIRS_SOURCE,
    }
    return report


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--census", action="store_true", required=True)
    parser.add_argument("--strict", action="store_true",
                        help="exit 1 if any violation (default warn-only)")
    args = parser.parse_args(argv)
    report = census()
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.strict and report["violations"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
