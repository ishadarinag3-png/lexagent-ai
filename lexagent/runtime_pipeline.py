"""Sprint 09 Lane A: production runtime pipeline facade.

Consolidates the validated eval improvements into the actual runtime path

    api.py -> legal_engine_api search/verify -> LegalRuntimePipeline
           -> HybridLegalRAG (dictionary/transliteration expansion,
              citation-aware rerank, e5 fail-closed dense)
           -> selective LegalGraph routing (only amendment / treatment /
              temporal / conflict / multi-hop need)
           -> IndependentLegalVerifier (deterministic proposer by default,
              Sprint07 FP safeguards enforced in Stage 2)
           -> CorrectionStore draft + legal_runtime_audit persistence

Strict Rs.0: no live LLM is invoked by this facade (the existing router
proposer in legal_engine_api is untouched but is NOT the default here),
no merge/deploy/paid/live API/website change, publication_allowed=False,
Gate 0 remains OPEN.  Expansion/safeguard helpers are retrieval/decision
aids only -- never evidence of law.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Dict, List, Optional, Sequence

from lexagent.db import Database, new_id, utc_now_iso
from lexagent.legal_rag import HybridLegalRAG, ensure_legal_engine_schema
from lexagent.legal_verifier import CorrectionStore, IndependentLegalVerifier, extract_claims
from lexagent.security import redact_secrets

PUBLICATION_ALLOWED = False

RUNTIME_AUDIT_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS legal_runtime_audit (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('search','verify','process_text')),
    claim_id TEXT NOT NULL DEFAULT '',
    query_sha256 TEXT NOT NULL,
    decision TEXT NOT NULL DEFAULT '',
    reasons_json TEXT NOT NULL DEFAULT '[]',
    graph_route_json TEXT NOT NULL DEFAULT '{}',
    expansion_json TEXT NOT NULL DEFAULT '{}',
    embedding_status TEXT NOT NULL DEFAULT '',
    correction_id TEXT NOT NULL DEFAULT '',
    publication_allowed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_lra_claim ON legal_runtime_audit(claim_id, created_at);
"""


def ensure_runtime_audit_schema(db: Database) -> None:
    ensure_legal_engine_schema(db)
    with db.transaction() as conn:
        for stmt in RUNTIME_AUDIT_SCHEMA_SQL.split(";"):
            clean = stmt.strip()
            if clean:
                conn.execute(clean)


# --------------------------------------------------------------- expansion
_EXPAND_CACHE: Dict[str, Any] = {}


def _expansion_fns():
    """Lazy-load validated eval expansion (keeps API startup light)."""
    if "fns" not in _EXPAND_CACHE:
        from lexagent.benchmark_sprint04 import expand_query as transliterate_expand
        from lexagent.retrieval_sprint05 import dictionary_expand

        _EXPAND_CACHE["fns"] = (dictionary_expand, transliterate_expand)
    return _EXPAND_CACHE["fns"]


def expand_runtime_query(query: str) -> Dict[str, Any]:
    """Dictionary (PA/HI<->EN) + Sprint 11 terms + Gurmukhi<->Devanagari expansion.

    Original query stays verbatim at the front; equivalents are appended.
    On any import/runtime failure the original query is returned unchanged
    with the error recorded -- expansion failure never fabricates terms.
    """
    original = query or ""
    try:
        from lexagent.retrieval_sprint11 import expand_query_v3

        return expand_query_v3(original)
    except Exception:
        try:
            dictionary_expand, transliterate_expand = _expansion_fns()
            expanded = transliterate_expand(dictionary_expand(original, reverse=True))
            return {
                "original": original,
                "expanded": expanded,
                "applied": expanded != original,
                "components": ["dictionary_expand_sprint05", "transliteration_sprint04"],
                "error": "",
            }
        except Exception as exc:  # fail safe to unexpanded retrieval
            return {
                "original": original,
                "expanded": original,
                "applied": False,
                "components": [],
                "error": redact_secrets(str(exc))[:200],
            }


# ------------------------------------------------------- citation rerank
DEMOTE_TREATMENTS = {"overruled", "repealed"}


def citation_rerank_hits(
    hits: List[Dict[str, Any]],
    query: str,
    demoted_refs: Sequence[str] = (),
    *,
    demote_by: int = 6,
) -> List[Dict[str, Any]]:
    """Adaptation of retrieval_sprint05.citation_rerank to runtime hits.

    Pins hits whose citation literally appears in the query; moves hits
    that are the explicit target of a supersedes/overrules edge (or carry
    overruled/repealed treatment_status) down by ``demote_by`` places.
    Treatment is never inferred from mere citation.
    """
    if not hits:
        return hits
    qlow = re.sub(r"\s+", " ", (query or "").lower())
    demoted = {str(r).strip().lower() for r in demoted_refs if str(r).strip()}

    def is_exact(h: Dict[str, Any]) -> bool:
        cite = re.sub(r"\s+", " ", str(h.get("citation") or "").lower()).strip()
        return bool(cite) and cite in qlow

    def is_demoted(h: Dict[str, Any]) -> bool:
        if str(h.get("treatment_status") or "").lower() in DEMOTE_TREATMENTS:
            return True
        refs = {
            str(h.get(k) or "").strip().lower()
            for k in ("citation", "section_ref", "doc_id", "id")
        }
        return bool(refs & demoted)

    pinned = [h for h in hits if is_exact(h)]
    rest = [h for h in hits if not is_exact(h)]
    order = list(rest)
    for h in [x for x in rest if is_demoted(x)]:
        i = order.index(h)
        item = order.pop(i)
        order.insert(min(len(order), i + demote_by), item)
    out = pinned + order
    for h in out:
        h.setdefault("scores", {})["citation_rerank"] = (
            "pinned_exact_citation" if h in pinned
            else "demoted_superseded_or_overruled" if is_demoted(h)
            else "unchanged"
        )
    return out


# --------------------------------------------------- selective graph route
_GRAPH_SIGNALS: Sequence[tuple] = (
    ("amendment", r"\b(amend\w*|substitut\w*|inserted|omitted|repeal\w*)\b|ਸੋਧ|संशोधन"),
    ("treatment", r"\b(overrul\w*|distinguish\w*|per incuriam|good law|subsequent treatment|followed|affirmed)\b"),
    ("temporal", r"\b(as of|in force|commencement|retrospective|prospective|transitional|saving clause|old law|new code|currently governs|now governs)\b|ਲਾਗੂ|प्रारंभ"),
    ("conflict", r"\b(conflict\w*|contrary|inconsistent|contradictor\w*|larger bench|split bench)\b|ਵਿਰੋਧੀ|विरोधी"),
    ("multi_hop", r"\b(read with|together with|impacted chapters?|which chapters?|cross[- ]reference|chain of)\b"),
)
_CITATION_RE = re.compile(
    r"\b(20\d{2}\s+INSC\s+\d+|AIR\s+(?:19|20)\d{2}\s+SC\s+\d+|\(\d{4}\)\s+\d+\s+SCC\s+\d+)\b", re.I
)
_LEGACY_RE = re.compile(r"\b(IPC|Cr\.?\s*P\.?\s*C\.?|IEA|Indian Penal Code|Indian Evidence Act)\b", re.I)
_SECTION_REF_RE = re.compile(r"\b(?:section|sec\.?|article|order)\s*[0-9IVXLC]+", re.I)


def graph_route_decision(text: str) -> Dict[str, Any]:
    """Graph is consulted ONLY when the query/claim needs it.

    Reasons: amendment, treatment (incl. a cited judgment whose subsequent
    treatment must be checked), temporal (incl. legacy-code transition),
    conflict, multi-hop (explicit phrasing or >=2 distinct section refs).
    A plain statutory statement routes graph-free; absence of graph
    evidence still never implies good law.
    """
    t = text or ""
    reasons = [name for name, pat in _GRAPH_SIGNALS if re.search(pat, t, re.I)]
    if _CITATION_RE.search(t) and "treatment" not in reasons:
        reasons.append("treatment")
    if _LEGACY_RE.search(t) and "temporal" not in reasons:
        reasons.append("temporal")
    if len({m.lower() for m in _SECTION_REF_RE.findall(t)}) >= 2 and "multi_hop" not in reasons:
        reasons.append("multi_hop")
    return {
        "use_graph": bool(reasons),
        "reasons": reasons,
        "policy": "selective_sprint09",
        "publication_allowed": False,
    }


# ------------------------------------------------------------ FP safeguards
def safeguard_decision(
    query: str,
    hits: Sequence[Dict[str, Any]],
    *,
    citation_suspicious: bool = False,
) -> Dict[str, Any]:
    """Adapt verification_safeguards_sprint07.decide_safeguarded to hits.

    Fail-closed: if the safeguard module cannot run, decision is abstain
    with reason safeguard_unavailable -- never a silent answer.
    """
    ranked = [(h["id"], float(h.get("scores", {}).get("hybrid", 0.0))) for h in hits]
    docs_by_id = {
        h["id"]: {"id": h["id"], "citation": h.get("citation", ""),
                  "section_ref": h.get("section_ref", ""),
                  "text": h.get("text", "")}
        for h in hits
    }
    try:
        from lexagent.verification_safeguards_sprint07 import decide_safeguarded

        base = decide_safeguarded(
            query, ranked, docs_by_id,
            citation_guard=lambda _q: bool(citation_suspicious),
        )
        # Sprint10: reliability v2 safeguards (dev-validated, challenge
        # FP30 disclosed -- downgrade-only, never upgrades an abstain).
        from lexagent.reliability_sprint10 import decide_v2

        v2 = decide_v2(query, ranked, docs_by_id,
                       docs=list(docs_by_id.values()))
        reasons = sorted(set(base.get("reasons") or [])
                         | {f"v2:{r}" for r in (v2.get("reasons") or [])})
        # Sprint10 runtime gap fix: parenthesised reporter citations
        # "(2099) 6 SCC 186" evade the benchmark reporter regex; corpus
        # hits here are statutes, so any reporter citation is unverified.
        if re.search(r"\(\s*(?:19|20|21)\d{2}\s*\)\s*\d+\s+"
                     r"(?:SCC|AIR|INSC|SCR)\b", query or "", re.I):
            reasons = sorted(set(reasons) | {
                "v2:fabricated_citation:reporter_citation_no_judgment_in_corpus"})
            v2 = {**v2, "decision": "abstain"}
        decision = ("abstain" if "abstain" in (base.get("decision"),
                                               v2.get("decision"))
                    else base.get("decision", "abstain"))
        # Sprint11: reliability v3 safeguards (native-script citations, Order
        # word-boundary, full-tuple cross-ref grounding, structural
        # contradictions, temporal/authority brackets, 15-state jurisdiction).
        # Strictly downgrade-only here to preserve Sprint 10 parity invariants.
        from lexagent.reliability_sprint11 import decide_v3

        v3 = decide_v3(query, ranked, docs_by_id, docs=list(docs_by_id.values()))
        reasons = sorted(set(reasons) | {f"v3:{r}" for r in (v3.get("reasons") or [])})
        if v3.get("decision") == "abstain":
            decision = "abstain"
        # Sprint12: reliability v4 safeguards (Armed Forces bar EN/PA/HI ack,
        # caveat indefinite HI/PA stems, unregistered adverb patterns, newborn
        # bracket, rupee/cost fee slot, calendar-day/effective date, HC territory
        # boilerplate strip, gazette/registry jurisdiction cues). Downgrade-only
        # here to preserve Sprint 10 runtime parity invariants.
        from lexagent.reliability_sprint12 import decide_v4

        v4 = decide_v4(query, ranked, docs_by_id, docs=list(docs_by_id.values()))
        reasons = sorted(set(reasons) | {f"v4:{r}" for r in (v4.get("reasons") or [])})
        if v4.get("decision") == "abstain":
            decision = "abstain"
        return {**base, "decision": decision, "reasons": reasons,
                "safeguard_layers": ["sprint07", "sprint10_v2", "sprint11_v3", "sprint12_v4"],
                "publication_allowed": False}
    except Exception as exc:
        return {
            "decision": "abstain",
            "reasons": [f"safeguard_unavailable:{redact_secrets(str(exc))[:120]}"],
            "slots_demanded": [],
            "coverage": 0.0,
            "publication_allowed": False,
        }


# ------------------------------------------------------------------ facade
class LegalRuntimePipeline:
    """Single runtime entry for search + verify (deterministic by default)."""

    def __init__(
        self,
        db: Database,
        *,
        rag: Optional[HybridLegalRAG] = None,
        verifier: Optional[IndependentLegalVerifier] = None,
        corrections: Optional[CorrectionStore] = None,
    ) -> None:
        self.db = db
        ensure_runtime_audit_schema(db)
        self.rag = rag or HybridLegalRAG(db)
        # Deterministic proposer default: no proposer_fn/async proposer is
        # wired here, so no live LLM can fire through this facade.  A caller
        # may inject a verifier explicitly (existing proposer untouched).
        self.verifier = verifier or IndependentLegalVerifier(self.rag, db)
        self.corrections = corrections or CorrectionStore(db)
        self._graph: Any = None

    # -- internals ------------------------------------------------------
    @property
    def graph(self) -> Any:
        if self._graph is None:
            self._graph = getattr(self.verifier, "graph", None)
            if self._graph is None:
                from lexagent.legal_graph import LegalGraph

                self._graph = LegalGraph(self.db, self.rag)
        return self._graph

    def embedding_status(self) -> Dict[str, Any]:
        emb = self.rag.embedder
        stored = self.db.query_all(
            "SELECT model_name, dims, COUNT(*) AS c FROM legal_chunk_embeddings GROUP BY model_name, dims"
        )
        return {
            "model_name": getattr(emb, "model_name", type(emb).__name__),
            "neural_transformer": bool(getattr(emb, "neural_transformer", False)),
            "dims": getattr(emb, "dims", None),
            "is_e5": "multilingual-e5" in str(getattr(emb, "model_name", "")).lower(),
            "stored": stored,
            "fail_closed": True,
            "note": "Dense failure/dims-mismatch disables dense scoring only; sparse retrieval continues, no model mixing.",
        }

    def _audit(self, *, kind: str, text: str, decision: str,
               reasons: Sequence[str], route: Dict[str, Any],
               expansion: Dict[str, Any], embedding_status: str,
               claim_id: str = "", correction_id: str = "") -> str:
        audit_id = new_id("lra")
        self.db.execute(
            "INSERT INTO legal_runtime_audit (id, kind, claim_id, query_sha256, decision, "
            "reasons_json, graph_route_json, expansion_json, embedding_status, correction_id, "
            "publication_allowed, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,0,?)",
            (
                audit_id, kind, claim_id,
                hashlib.sha256((text or "").encode("utf-8")).hexdigest(),
                decision, json.dumps(list(reasons)),
                json.dumps(route), json.dumps({k: expansion.get(k) for k in ("applied", "components", "error")}),
                embedding_status, correction_id, utc_now_iso(),
            ),
        )
        return audit_id

    def _graph_evidence(self, text: str, route: Dict[str, Any], seed_docs: Sequence[str] = ()) -> Dict[str, Any]:
        if not route["use_graph"]:
            return {"enabled": True, "consulted": False, "route": route, "references": [],
                    "treatments": [], "impacted_chapters": [], "multihop": None, "publication_allowed": False}
        # Reuse the verifier's bounded traversal/treatment collection.
        out = self.verifier._graph_evidence(text, as_of_date="2027-01-01")
        out["route"] = route
        try:
            from lexagent.graph_sprint11 import multihop_evidence_pack

            out["multihop"] = multihop_evidence_pack(text, seed_docs=seed_docs, max_hops=2)
        except Exception as exc:
            out["multihop"] = {"error": redact_secrets(str(exc))[:160], "reached": [], "treatment_edges_used": 0, "publication_allowed": False}
        return out

    # -- search ----------------------------------------------------------
    def search(self, query: str, **kwargs: Any) -> Dict[str, Any]:
        expansion = expand_runtime_query(query)
        hits = self.rag.search(query, **kwargs)
        route = graph_route_decision(query)
        sufficiency = safeguard_decision(query, hits)
        emb_status = str(hits[0].get("embedding_status", "")) if hits else "no_hits"
        seed_docs = [str(h.get("doc_id") or h.get("id") or "") for h in hits[:5] if h.get("doc_id") or h.get("id")]
        audit_id = self._audit(
            kind="search", text=query, decision=sufficiency["decision"],
            reasons=sufficiency["reasons"], route=route, expansion=expansion,
            embedding_status=emb_status,
        )
        return {
            "hits": hits,
            "count": len(hits),
            "evidence_only": bool(kwargs.get("evidence_only", True)),
            "sufficiency": sufficiency,
            "graph_route": route,
            "graph_evidence": self._graph_evidence(query, route, seed_docs=seed_docs),
            "expansion": {k: expansion[k] for k in ("applied", "components", "error")},
            "embedding": self.embedding_status(),
            "audit_id": audit_id,
            "publication_allowed": False,
        }

    def advanced_search(self, query: str, **kwargs: Any) -> Dict[str, Any]:
        """Opt-in Sprint 12 search: BGE-M3/E5 dense + native sparse + MaxSim + RRF + rerank + 2-hop GraphRAG."""
        from lexagent.advanced_retrieval import advanced_db_search

        res = advanced_db_search(self.db, query, **kwargs)
        emb_status = "ok" if res.get("signals_used") else "no_hits"
        route = graph_route_decision(query)
        expansion = expand_runtime_query(query)
        audit_id = self._audit(
            kind="advanced_search",
            text=query,
            decision=res["sufficiency"]["decision"],
            reasons=res["sufficiency"]["hard_reasons"],
            route=route,
            expansion=expansion,
            embedding_status=emb_status,
        )
        return {**res, "audit_id": audit_id, "publication_allowed": False}

    # -- verify ----------------------------------------------------------
    def _draft_correction(self, result: Dict[str, Any], claim_text: str,
                          meta: Dict[str, str]) -> Optional[Dict[str, Any]]:
        status = str(result.get("status", ""))
        if status.startswith("verified_"):
            return None
        existing = self.db.query_one(
            "SELECT id FROM legal_corrections WHERE claim_id = ?", (result["claim_id"],)
        )
        if existing:
            return self.corrections.get_correction(existing["id"])
        s2 = result.get("stage2", {})
        reasons = list(s2.get("issues") or [])
        reasons += list((s2.get("fp_safeguards") or {}).get("reasons") or [])
        severity = "high" if status in {"rejected_contradicted", "outdated_law_flagged"} else (
            "medium" if status.startswith("discrepancy") else "low")
        # Draft only: original text preserved, no corrected law invented.
        proposed = (
            claim_text
            + f"\n[Draft for owner review -- status: {status}. "
            + ("; ".join(reasons[:4]) or "Insufficient authoritative evidence.")
            + " No corrected proposition is asserted; publication_allowed=false.]"
        )
        return self.corrections.create_correction(
            claim_id=result["claim_id"],
            repo=meta.get("repo", ""), file_path=meta.get("file_path", ""),
            chapter_id=meta.get("chapter_id", ""), section_id=meta.get("section_id", ""),
            original_text=claim_text,
            error_description=f"Runtime pipeline outcome {status}: " + ("; ".join(reasons[:4]) or "insufficient evidence"),
            authoritative_evidence=result.get("evidence") or [],
            proposed_english=proposed,
            severity=severity,
            review_outcome="pending_owner_review",
        )

    def _finish_verify(self, result: Dict[str, Any], claim_text: str,
                       meta: Dict[str, str]) -> Dict[str, Any]:
        correction = self._draft_correction(result, claim_text, meta)
        route = graph_route_decision(claim_text)
        expansion = expand_runtime_query(claim_text)
        s2 = result.get("stage2", {})
        audit_id = self._audit(
            kind="verify", text=claim_text, decision=str(result.get("status", "")),
            reasons=list((s2.get("fp_safeguards") or {}).get("reasons") or []),
            route=route, expansion=expansion,
            embedding_status=str(self.embedding_status()["model_name"]),
            claim_id=result["claim_id"],
            correction_id=(correction or {}).get("id", ""),
        )
        return {
            **result,
            "graph_route": route,
            "expansion": {k: expansion[k] for k in ("applied", "components", "error")},
            "draft_correction": correction,
            "review_queue": "legal_corrections:pending_owner_review" if correction else None,
            "audit_id": audit_id,
            "publication_allowed": False,
        }

    def verify_claim(self, claim_text: str, **kwargs: Any) -> Dict[str, Any]:
        meta = {k: str(kwargs.get(k, "")) for k in ("repo", "file_path", "chapter_id", "section_id")}
        result = self.verifier.verify_claim(claim_text, **kwargs)
        return self._finish_verify(result, claim_text, meta)

    async def verify_claim_async(self, claim_text: str, **kwargs: Any) -> Dict[str, Any]:
        """Coordinated (Chief handoffs + hash-chained audit) deterministic verify."""
        from lexagent.legal_agent_bridge import run_coordinated_claim_verification

        meta = {k: str(kwargs.get(k, "")) for k in ("repo", "file_path", "chapter_id", "section_id")}
        result = await run_coordinated_claim_verification(
            self.db, self.verifier, claim_text=claim_text, **kwargs
        )
        return self._finish_verify(result, claim_text, meta)

    def process_text(self, text: str, **kwargs: Any) -> Dict[str, Any]:
        """Claim extraction -> hybrid -> selective graph -> verify/abstain
        -> draft correction -> review queue/audit, per extracted claim."""
        claims = extract_claims(
            text,
            repo=str(kwargs.get("repo", "")), file_path=str(kwargs.get("file_path", "")),
            chapter_id=str(kwargs.get("chapter_id", "")), section_id=str(kwargs.get("section_id", "")),
        )
        results = [
            self.verify_claim(
                c["claim_text"], category=c["category"],
                jurisdiction=str(kwargs.get("jurisdiction", "India")),
                as_of_date=str(kwargs.get("as_of_date", "2027-01-01")),
                repo=c["repo"], file_path=c["file_path"],
                chapter_id=c["chapter_id"], section_id=c["section_id"],
            )
            for c in claims
        ]
        return {
            "claims_extracted": len(claims),
            "results": results,
            "corrections_drafted": sum(1 for r in results if r.get("draft_correction")),
            "publication_allowed": False,
        }
