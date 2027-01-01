"""Gate 0 source-register validation (Sprint 03, Lane A).

Stdlib-only and deliberately independent of ``lexagent.config`` /
``lexagent.security`` (protected files). It reuses the vocabulary of
``lexagent.legal_sources`` (source codes such as INDIACODE / EGAZETTE /
PHHC) and ``lexagent.legal_rag`` (relations such as ``amends``) as plain
strings instead of importing those modules, so register validation can
run offline with no database, network, or settings.

Gate 0 stays OPEN. Nothing here clears a source, grants a licence, or
authorises publication: ``publication_allowed`` must be False and a
Level A claim is rejected unless authenticity is ``official-primary``
AND counsel review is ``approved`` AND the entry's Gate 0 status is
``cleared`` -- a state no current entry is in.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import Any, Dict, List

SOURCE_TYPES = ("India Code", "Gazette", "SCI", "P&H HC", "Punjab Govt")
AUTHENTICITY_STATUSES = ("official-primary", "pending", "candidate")
COUNSEL_STATUSES = ("pending", "approved", "rejected", "not_applicable")
GATE0_STATUSES = ("open_blocked_pending_counsel", "cleared", "prohibited", "deferred")
EDGE_STATUSES = ("candidate", "verified")
# legal_rag.LEGAL_RELATIONS subset plus candidate-only graph types.
GRAPH_RELATIONS = (
    "cites", "amends", "supersedes", "cross_reference", "saving", "repeals",
    "temporal", "temporal_transition", "temporal_commencement",
    "court_hierarchy", "reuse_basis_candidate",
)
REQUIRED_FIELDS = (
    "source_id", "publisher", "source_type", "document_identity", "url",
    "permission_licence_basis", "sha256", "sha256_scope", "retrieval_date",
    "anchors", "amendments", "excerpt", "authenticity_status",
    "counsel_review_status", "gate0_status", "level_a_claim",
    "publication_allowed",
)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_SOURCE_ID_RE = re.compile(r"^G0-DOC-\d{3}$")

DEFAULT_REGISTER = Path(__file__).resolve().parent.parent / "data" / "gate0" / "source_register.json"
DEFAULT_GRAPH = Path(__file__).resolve().parent.parent / "data" / "gate0" / "graph_candidates.json"


def excerpt_sha256(excerpt: str) -> str:
    """SHA-256 of stored excerpt text only -- never of the official document."""
    return hashlib.sha256(excerpt.encode("utf-8")).hexdigest()


def validate_entry(entry: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    for field in REQUIRED_FIELDS:
        if field not in entry or entry[field] in ("", None):
            errors.append(f"missing required field: {field}")
    if errors:
        return errors
    if not _SOURCE_ID_RE.match(str(entry["source_id"])):
        errors.append("source_id must look like G0-DOC-NNN")
    if entry["source_type"] not in SOURCE_TYPES:
        errors.append(f"source_type not allowed: {entry['source_type']!r}")
    if entry["authenticity_status"] not in AUTHENTICITY_STATUSES:
        errors.append(f"authenticity_status not allowed: {entry['authenticity_status']!r}")
    if entry["counsel_review_status"] not in COUNSEL_STATUSES:
        errors.append(f"counsel_review_status not allowed: {entry['counsel_review_status']!r}")
    if entry["gate0_status"] not in GATE0_STATUSES:
        errors.append(f"gate0_status not allowed: {entry['gate0_status']!r}")
    if not str(entry["url"]).startswith("https://"):
        errors.append("url must be https")
    if not _SHA256_RE.match(str(entry["sha256"])):
        errors.append("sha256 must be 64 lowercase hex chars")
    elif entry["sha256"] != excerpt_sha256(str(entry["excerpt"])):
        errors.append("sha256 does not match stored excerpt text")
    if "excerpt" not in str(entry["sha256_scope"]).lower():
        errors.append("sha256_scope must state the hash covers excerpt text only")
    try:
        date.fromisoformat(str(entry["retrieval_date"]))
    except ValueError:
        errors.append("retrieval_date must be ISO YYYY-MM-DD")
    if not isinstance(entry["anchors"], list) or not entry["anchors"]:
        errors.append("anchors must be a non-empty list")
    if not isinstance(entry["amendments"], list):
        errors.append("amendments must be a list")
    if entry["publication_allowed"] is not False:
        errors.append("publication_allowed must be False while Gate 0 is open")
    if entry["level_a_claim"]:
        if entry["authenticity_status"] != "official-primary":
            errors.append("Level A claim without official-primary authenticity")
        if entry["counsel_review_status"] != "approved":
            errors.append("Level A claim without approved counsel review")
        if entry["gate0_status"] != "cleared":
            errors.append("Level A claim while Gate 0 status is not cleared")
    return errors


def validate_register(register: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    if register.get("gate0_status") != "OPEN":
        errors.append("register gate0_status must remain OPEN in Sprint 03")
    if register.get("publication_allowed") is not False:
        errors.append("register publication_allowed must be False")
    if register.get("level_a_count") != 0:
        errors.append("level_a_count must be 0 until counsel + authenticity gates pass")
    docs = register.get("documents") or []
    ids = [d.get("source_id") for d in docs]
    if len(ids) != len(set(ids)):
        errors.append("duplicate source_id in register")
    for doc in docs:
        errors.extend(f"{doc.get('source_id', '?')}: {e}" for e in validate_entry(doc))
    criteria = register.get("criteria") or []
    met = sum(1 for c in criteria if c.get("status") == "met")
    if register.get("criteria_met") != met or register.get("criteria_total") != len(criteria):
        errors.append("criteria fraction does not match criteria list")
    return errors


def validate_graph(graph: Dict[str, Any], register: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    known = {d.get("source_id") for d in register.get("documents") or []}
    for edge in graph.get("edges") or []:
        eid = edge.get("edge_id", "?")
        if edge.get("relation") not in GRAPH_RELATIONS:
            errors.append(f"{eid}: relation not allowed: {edge.get('relation')!r}")
        if edge.get("status") not in EDGE_STATUSES:
            errors.append(f"{eid}: status must be candidate or verified")
        if edge.get("source_id") not in known:
            errors.append(f"{eid}: source_id not in register")
        if not edge.get("provenance"):
            errors.append(f"{eid}: provenance required")
        if edge.get("status") == "verified" and "official" not in str(edge.get("provenance", "")).lower():
            errors.append(f"{eid}: verified edge needs official-text provenance")
    return errors


def load_register(path: Path = DEFAULT_REGISTER) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_graph(path: Path = DEFAULT_GRAPH) -> Dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def summary(register: Dict[str, Any]) -> Dict[str, Any]:
    docs = register.get("documents") or []
    return {
        "documents": len(docs),
        "official_primary": sum(1 for d in docs if d.get("authenticity_status") == "official-primary"),
        "pending": sum(1 for d in docs if d.get("authenticity_status") == "pending"),
        "candidate": sum(1 for d in docs if d.get("authenticity_status") == "candidate"),
        "counsel_approved": sum(1 for d in docs if d.get("counsel_review_status") == "approved"),
        "level_a_claims": sum(1 for d in docs if d.get("level_a_claim")),
        "criteria": f"{register.get('criteria_met')}/{register.get('criteria_total')}",
        "gate0_status": register.get("gate0_status"),
        "publication_allowed": register.get("publication_allowed"),
    }
