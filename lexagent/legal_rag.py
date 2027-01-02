"""Zero-cost Hybrid Legal RAG, isolated collections, citator graph & transition map.

Enforces strict collection isolation: Academy content, unverified discoveries,
and quarantined documents can NEVER be retrieved as independent evidence of law.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lexagent.db import Database, new_id, utc_now_iso

COLLECTIONS = ("authoritative_source", "academy_content", "unverified_discovery", "quarantined")
LEGAL_RELATIONS = (
    "cites",
    "overrules",
    "distinguishes",
    "follows",
    "affirms",
    "supersedes",
    "amends",
    "applies_to_chapter",
)
TREATMENT_STATES = (
    "unknown_incomplete",
    "followed",
    "distinguished",
    "overruled",
    "per_incuriam",
    "amended",
    "repealed",
)

LEGAL_ENGINE_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS legal_documents (
    id TEXT PRIMARY KEY,
    canonical_key TEXT NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    trimmed_sha256 TEXT NOT NULL DEFAULT '',
    source_code TEXT NOT NULL,
    official_url TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    doc_kind TEXT NOT NULL,
    collection TEXT NOT NULL CHECK (collection IN ('authoritative_source','academy_content','unverified_discovery','quarantined')),
    jurisdiction TEXT NOT NULL DEFAULT 'India',
    citation TEXT NOT NULL DEFAULT '',
    case_number TEXT NOT NULL DEFAULT '',
    publication_date TEXT NOT NULL DEFAULT '',
    effective_date TEXT NOT NULL DEFAULT '',
    retrieved_at TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    supersedes_id TEXT NOT NULL DEFAULT '',
    raw_path TEXT NOT NULL DEFAULT '',
    integrity_ok INTEGER NOT NULL DEFAULT 1,
    authenticity_confirmed INTEGER NOT NULL DEFAULT 0,
    injection_safe INTEGER NOT NULL DEFAULT 1,
    ocr_required INTEGER NOT NULL DEFAULT 0,
    hierarchy_rank INTEGER NOT NULL DEFAULT 10,
    treatment_status TEXT NOT NULL DEFAULT 'unknown_incomplete',
    signature_json TEXT NOT NULL DEFAULT '{}',
    meta_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_ldoc_col_date ON legal_documents(collection, effective_date);
CREATE INDEX IF NOT EXISTS idx_ldoc_citation ON legal_documents(citation);

CREATE TABLE IF NOT EXISTS legal_chunks (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    collection TEXT NOT NULL CHECK (collection IN ('authoritative_source','academy_content','unverified_discovery','quarantined')),
    chunk_type TEXT NOT NULL CHECK (chunk_type IN ('section','paragraph','study_unit')),
    section_ref TEXT NOT NULL DEFAULT '',
    paragraph_no INTEGER,
    page_no INTEGER,
    jurisdiction TEXT NOT NULL DEFAULT 'India',
    effective_date TEXT NOT NULL DEFAULT '',
    hierarchy_rank INTEGER NOT NULL DEFAULT 10,
    text TEXT NOT NULL,
    FOREIGN KEY(doc_id) REFERENCES legal_documents(id)
);

CREATE INDEX IF NOT EXISTS idx_lchunk_doc ON legal_chunks(doc_id);
CREATE INDEX IF NOT EXISTS idx_lchunk_col ON legal_chunks(collection, jurisdiction);

CREATE VIRTUAL TABLE IF NOT EXISTS legal_chunks_fts USING fts5(
    id UNINDEXED,
    doc_id UNINDEXED,
    collection UNINDEXED,
    jurisdiction UNINDEXED,
    section_ref,
    text
);

CREATE TABLE IF NOT EXISTS citation_edges (
    id TEXT PRIMARY KEY,
    from_ref TEXT NOT NULL,
    to_ref TEXT NOT NULL,
    relation TEXT NOT NULL CHECK (relation IN ('cites','overrules','distinguishes','follows','affirms','supersedes','amends','applies_to_chapter')),
    evidence_chunk_id TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    verified_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_cedge_to ON citation_edges(to_ref, relation);
CREATE INDEX IF NOT EXISTS idx_cedge_from ON citation_edges(from_ref, relation);

CREATE TABLE IF NOT EXISTS legal_claims (
    id TEXT PRIMARY KEY,
    repo TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL DEFAULT '',
    chapter_id TEXT NOT NULL DEFAULT '',
    section_id TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL,
    claim_text TEXT NOT NULL,
    punjabi_text TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    inference_type TEXT NOT NULL DEFAULT 'deterministic_only',
    stage1_json TEXT NOT NULL DEFAULT '{}',
    stage2_json TEXT NOT NULL DEFAULT '{}',
    stage3_json TEXT NOT NULL DEFAULT '{}',
    evidence_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS legal_corrections (
    id TEXT PRIMARY KEY,
    claim_id TEXT NOT NULL DEFAULT '',
    repo TEXT NOT NULL DEFAULT '',
    file_path TEXT NOT NULL DEFAULT '',
    chapter_id TEXT NOT NULL DEFAULT '',
    section_id TEXT NOT NULL DEFAULT '',
    original_text TEXT NOT NULL,
    error_description TEXT NOT NULL,
    authoritative_evidence_json TEXT NOT NULL DEFAULT '[]',
    proposed_english TEXT NOT NULL DEFAULT '',
    proposed_punjabi TEXT NOT NULL DEFAULT '',
    severity TEXT NOT NULL CHECK (severity IN ('critical','high','medium','low')),
    review_outcome TEXT NOT NULL DEFAULT 'pending_owner_review',
    verified_at TEXT NOT NULL,
    history_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS legal_missions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    scope_json TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL CHECK (status IN ('pending','running','paused','completed','cancelled','blocked')),
    total_items INTEGER NOT NULL DEFAULT 0,
    next_index INTEGER NOT NULL DEFAULT 0,
    checkpoint_json TEXT NOT NULL DEFAULT '{}',
    summary_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def ensure_legal_engine_schema(db: Database) -> None:
    """Idempotently create Legal Intelligence tables on the existing SQLite DB."""
    with db.transaction() as conn:
        for stmt in LEGAL_ENGINE_SCHEMA_SQL.split(";"):
            clean = stmt.strip()
            if clean:
                conn.execute(clean)


# Grounded starter transition map (IPC/CrPC/IEA -> BNS/BNSS/BSA effective 2024-07-01).
# Explicitly flagged bare_act_verified=False until corroborated against an ingested India Code chunk.
TRANSITION_MAP: Tuple[Dict[str, Any], ...] = (
    {"old_act": "IPC", "old_section": "302", "new_act": "BNS", "new_section": "103(1)", "topic": "Punishment for murder", "effective_date": "2024-07-01", "bare_act_verified": False},
    {"old_act": "IPC", "old_section": "304B", "new_act": "BNS", "new_section": "80", "topic": "Dowry death", "effective_date": "2024-07-01", "bare_act_verified": False},
    {"old_act": "IPC", "old_section": "307", "new_act": "BNS", "new_section": "109", "topic": "Attempt to murder", "effective_date": "2024-07-01", "bare_act_verified": False},
    {"old_act": "IPC", "old_section": "420", "new_act": "BNS", "new_section": "318(4)", "topic": "Cheating and dishonestly inducing delivery of property", "effective_date": "2024-07-01", "bare_act_verified": False},
    {"old_act": "IPC", "old_section": "498A", "new_act": "BNS", "new_section": "85", "topic": "Cruelty by husband or relatives", "effective_date": "2024-07-01", "bare_act_verified": False},
    {"old_act": "CrPC", "old_section": "41A", "new_act": "BNSS", "new_section": "35(3)", "topic": "Notice of appearance before police officer", "effective_date": "2024-07-01", "bare_act_verified": False},
    {"old_act": "CrPC", "old_section": "154", "new_act": "BNSS", "new_section": "173", "topic": "Information in cognizable cases (FIR)", "effective_date": "2024-07-01", "bare_act_verified": False},
    {"old_act": "CrPC", "old_section": "167", "new_act": "BNSS", "new_section": "187", "topic": "Procedure when investigation cannot be completed in 24 hours / default bail", "effective_date": "2024-07-01", "bare_act_verified": False},
    {"old_act": "CrPC", "old_section": "438", "new_act": "BNSS", "new_section": "482", "topic": "Anticipatory bail direction", "effective_date": "2024-07-01", "bare_act_verified": False},
    {"old_act": "CrPC", "old_section": "439", "new_act": "BNSS", "new_section": "483", "topic": "Special powers of High Court or Court of Session regarding bail", "effective_date": "2024-07-01", "bare_act_verified": False},
    {"old_act": "CrPC", "old_section": "482", "new_act": "BNSS", "new_section": "528", "topic": "Saving of inherent powers of High Court", "effective_date": "2024-07-01", "bare_act_verified": False},
    {"old_act": "IEA", "old_section": "65B", "new_act": "BSA", "new_section": "63", "topic": "Admissibility of electronic records", "effective_date": "2024-07-01", "bare_act_verified": False},
    {"old_act": "IEA", "old_section": "113B", "new_act": "BSA", "new_section": "118", "topic": "Presumption as to dowry death", "effective_date": "2024-07-01", "bare_act_verified": False},
)


def lookup_transition(act: str, section: str) -> List[Dict[str, Any]]:
    norm_act = act.strip().upper().replace(".", "").replace(" ", "")
    norm_sec = re.sub(r"[^0-9a-z()]", "", section.strip().lower())
    out = []
    for row in TRANSITION_MAP:
        old_s = re.sub(r"[^0-9a-z()]", "", row["old_section"].lower())
        new_s = re.sub(r"[^0-9a-z()]", "", row["new_section"].lower())
        if (norm_act == row["old_act"].upper() and (norm_sec == old_s or old_s.startswith(norm_sec))) or (
            norm_act == row["new_act"].upper() and (norm_sec == new_s or new_s.startswith(norm_sec))
        ):
            out.append(dict(row))
    return out


_TOKEN_RE = re.compile(r"[a-zA-Z0-9\u0A00-\u0A7F\u0900-\u097F]{2,}")
_CITATION_EXTRACT_RE = re.compile(r"\b(20\d{2}\s+INSC\s+\d+|AIR\s+20\d{2}\s+SC\s+\d+|AIR\s+19\d{2}\s+SC\s+\d+|\(\d{4}\)\s+\d+\s+SCC\s+\d+)\b", re.I)
_STATUTE_REF_RE = re.compile(r"\b(?:Section|Sec\.?|s\.|Order|Rule|Article|Art\.)\s*([0-9IVXLC]+[A-Z]?(?:\s*\([0-9a-z]+\))?)", re.I)


def tokenize_multilingual(text: str) -> List[str]:
    """Tokenize English, numeric refs, Punjabi Gurmukhi, and Hindi Devanagari."""
    return [t.lower() for t in _TOKEN_RE.findall(text or "")]


def _cosine_tfidf(q_tokens: Sequence[str], d_tokens: Sequence[str], idf: Dict[str, float]) -> float:
    if not q_tokens or not d_tokens:
        return 0.0
    qc, dc = Counter(q_tokens), Counter(d_tokens)
    q_norm = math.sqrt(sum((c * idf.get(t, 1.0)) ** 2 for t, c in qc.items()))
    d_norm = math.sqrt(sum((c * idf.get(t, 1.0)) ** 2 for t, c in dc.items()))
    if not q_norm or not d_norm:
        return 0.0
    dot = sum(qc[t] * dc[t] * (idf.get(t, 1.0) ** 2) for t in qc.keys() & dc.keys())
    return round(dot / (q_norm * d_norm), 4)


class HybridLegalRAG:
    """Zero-cost hybrid retrieval over strictly separated legal collections."""

    def __init__(self, db: Database, *, embedder: Any = None) -> None:
        from lexagent.legal_embeddings import SubwordDenseEmbedder, ensure_embeddings_schema

        self.db = db
        # Sprint09 e5 adapter fail-closed at construction: an embedder
        # without the embed()/model_name contract falls back to the local
        # subword embedder (labelled, never silently claimed neural).
        if embedder is not None and not (callable(getattr(embedder, "embed", None)) and getattr(embedder, "model_name", None)):
            embedder = None
            self.embedder_status = "invalid_embedder_fallback_subword"
        else:
            self.embedder_status = "ok"
        self.embedder = embedder or SubwordDenseEmbedder()
        ensure_legal_engine_schema(db)
        ensure_embeddings_schema(db)

    def _index_vec(self, chunk_id: str, doc_id: str, collection: str, text: str) -> None:
        from lexagent.legal_embeddings import index_chunk_embedding

        try:
            index_chunk_embedding(
                self.db,
                chunk_id=chunk_id,
                doc_id=doc_id,
                collection=collection,
                text=text,
                embedder=self.embedder,
            )
        except Exception:
            # Dense indexing failure must not lose the authoritative chunk;
            # sparse retrieval still serves it (fail-closed dense).
            self.embedder_status = "dense_index_unavailable_fail_closed"

    def add_document_chunks(
        self,
        *,
        canonical_key: str,
        sha256: str,
        source_code: str,
        title: str,
        doc_kind: str,
        collection: str,
        chunks: Sequence[Dict[str, Any]],
        jurisdiction: str = "India",
        citation: str = "",
        official_url: str = "",
        publication_date: str = "",
        effective_date: str = "",
        hierarchy_rank: int = 10,
        authenticity_confirmed: bool = False,
        treatment_status: str = "unknown_incomplete",
        version: int = 1,
        supersedes_id: str = "",
    ) -> str:
        """Insert a structured document + chunks + dense embeddings."""
        if collection not in COLLECTIONS:
            raise ValueError(f"Unknown collection '{collection}'.")
        doc_id = new_id("ldoc")
        now = utc_now_iso()
        chunk_pairs: List[Tuple[str, str]] = []
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO legal_documents ("
                "id, canonical_key, sha256, source_code, official_url, title, doc_kind, collection, "
                "jurisdiction, citation, publication_date, effective_date, retrieved_at, version, supersedes_id, "
                "integrity_ok, authenticity_confirmed, injection_safe, hierarchy_rank, treatment_status"
                ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,1,?,?)",
                (doc_id, canonical_key, sha256, source_code, official_url, title, doc_kind, collection,
                 jurisdiction, citation, publication_date, effective_date, now, version, supersedes_id,
                 1 if authenticity_confirmed else 0, hierarchy_rank, treatment_status),
            )
            for idx, ch in enumerate(chunks, start=1):
                cid = f"{doc_id}_c{idx:04d}"
                text = str(ch["text"])
                sec = str(ch.get("section_ref", ""))
                conn.execute(
                    "INSERT INTO legal_chunks (id, doc_id, collection, chunk_type, section_ref, paragraph_no, page_no, jurisdiction, effective_date, hierarchy_rank, text) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (cid, doc_id, collection, ch.get("chunk_type", "study_unit" if collection == "academy_content" else "section"),
                     sec, ch.get("paragraph_no"), ch.get("page_no"), jurisdiction, effective_date, hierarchy_rank, text),
                )
                conn.execute(
                    "INSERT INTO legal_chunks_fts (id, doc_id, collection, jurisdiction, section_ref, text) VALUES (?,?,?,?,?,?)",
                    (cid, doc_id, collection, jurisdiction, f"{citation} {sec}".strip(), text),
                )
                chunk_pairs.append((cid, f"{citation} {sec} {text}".strip()))
        for cid, vec_text in chunk_pairs:
            self._index_vec(cid, doc_id, collection, vec_text)
        return doc_id

    def _adjacent_chunks(self, doc_id: str, chunk_id: str, window: int) -> List[Dict[str, Any]]:
        if window <= 0:
            return []
        m = re.search(r"_c(\d+)$", chunk_id)
        if not m:
            return []
        idx = int(m.group(1))
        lo, hi = max(1, idx - window), idx + window
        neighbors = []
        for i in range(lo, hi + 1):
            if i == idx:
                continue
            nid = f"{doc_id}_c{i:04d}"
            row = self.db.query_one(
                "SELECT id, section_ref, paragraph_no, page_no, text FROM legal_chunks WHERE id = ? AND doc_id = ?",
                (nid, doc_id),
            )
            if row:
                neighbors.append(dict(row))
        return neighbors

    def record_citation_edge(
        self,
        from_ref: str,
        to_ref: str,
        relation: str,
        *,
        evidence_chunk_id: str = "",
        notes: str = "",
        verified_by: str = "",
    ) -> str:
        if relation not in LEGAL_RELATIONS:
            raise ValueError(f"Unsupported relation '{relation}'.")
        eid = new_id("cedge")
        self.db.execute(
            "INSERT INTO citation_edges (id, from_ref, to_ref, relation, evidence_chunk_id, notes, verified_by, created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (eid, from_ref.strip(), to_ref.strip(), relation, evidence_chunk_id, notes[:400], verified_by[:80], utc_now_iso()),
        )
        return eid

    def get_subsequent_treatment(self, ref: str) -> Dict[str, Any]:
        """Never silently assume 'good law': report unknown_incomplete when unverified."""
        edges = self.db.query_all(
            "SELECT * FROM citation_edges WHERE to_ref = ? AND relation IN ('overrules','distinguishes','follows','affirms','amends','supersedes') ORDER BY created_at DESC",
            (ref.strip(),),
        )
        if not edges:
            return {"ref": ref, "status": "unknown_incomplete", "edges": [], "note": "No verified subsequent-treatment record found."}
        rels = {e["relation"] for e in edges}
        if "overrules" in rels:
            status = "overruled"
        elif "supersedes" in rels:
            status = "repealed"
        elif "amends" in rels:
            status = "amended"
        elif "distinguishes" in rels:
            status = "distinguished"
        else:
            status = "followed"
        return {"ref": ref, "status": status, "edges": edges, "note": "Grounded in recorded citation_edges."}

    def impacted_chapters(self, ref: str) -> List[str]:
        rows = self.db.query_all(
            "SELECT DISTINCT from_ref FROM citation_edges WHERE to_ref = ? AND relation = 'applies_to_chapter'",
            (ref.strip(),),
        )
        return [r["from_ref"] for r in rows]


_TOC_PHRASE_RE = re.compile(r"\b(arrangement\s+of\s+sections|arrangement\s+of\s+clauses|table\s+of\s+contents|contents)\b", re.I)
_OPERATIVE_VERB_RE = re.compile(
    r"\b(shall|may|means|includes|provided\s+that|no\s+court|every\s+suit|every\s+person|is\s+liable|entitled|guilty|punished|rejected|admitted|dismissed|void|voidable|barred|competent|bound|held)\b",
    re.I,
)
_SEC_NUM_RE = re.compile(
    r"\b(?:Section|Sec\.?|s\.|Article|Art\.?)\s*(\d+[A-Z]?)\b|\bOrder\s+([IVXLC]+)\s+Rule\s+(\d+[A-Z]?)\b",
    re.I,
)


def is_toc_chunk(text: str, section_ref: str = "", doc_kind: str = "", page_no: Optional[int] = None) -> bool:
    """Detect Bare Act 'Arrangement of Sections' / TOC heading-only lines."""
    if doc_kind not in {"statute", "rules", ""}:
        return False
    t = " ".join((text or "").split()).strip()
    if _TOC_PHRASE_RE.search(t):
        return True
    if not t:
        return True
    # Heading-only TOC entry (e.g. "12. Specific performance of part of contract.")
    if re.match(r"^\d+[A-Z]?\.\s+[A-Z][^.]{2,90}\.$", t) and len(t) < 130:
        return True
    if (page_no or 99) <= 15 and len(t) < 160 and not _OPERATIVE_VERB_RE.search(t):
        return True
    # Preamble TOC block packed with multiple bare numbered headings and em-dash-free lines
    if (section_ref or "").lower() == "preamble" and (page_no or 99) <= 15:
        heading_hits = len(re.findall(r"\b\d+[A-Z]?\.\s+[A-Z][a-z]+", t))
        if heading_hits >= 3 and "—" not in t and ".-" not in t:
            return True
    return False


def _extract_section_numbers(text: str) -> set[str]:
    nums: set[str] = set()
    for m in _SEC_NUM_RE.finditer(text or ""):
        if m.group(1):
            nums.add(m.group(1).lower())
        elif m.group(2) and m.group(3):
            nums.add(f"o{m.group(2).lower()}r{m.group(3).lower()}")
    return nums


def _chunk_matches_sec_num(sec_num: str, section_ref: str, text_head: str) -> bool:
    sr = (section_ref or "").lower()
    th = (text_head or "").lower()
    if sec_num.startswith("o") and "r" in sec_num:
        # e.g., oviir11 -> require BOTH matching Order VII AND Rule 11; NEVER match bare "1." across Orders!
        m = re.fullmatch(r"o([ivxlc]+)r(\d+[a-z]?)", sec_num)
        if m:
            ord_r, rule_n = m.group(1), m.group(2)
            hay = f"{sr} {th}"
            # If the chunk declares any Order, that Order MUST match ord_r.
            orders_in_sr = re.findall(r"\border\s+([ivxlc]+)\b", sr)
            if orders_in_sr and ord_r not in orders_in_sr:
                return False
            if re.search(rf"\border\s+{ord_r}\s+rule\s+{rule_n}\b", hay):
                return True
            if re.search(rf"\bo\.?\s*{ord_r}\b[^.\n]{{0,12}}\br\.?\s*{rule_n}\b", hay):
                return True
            # Accept "Order VII ... 11." only when Order VII is explicitly tagged in section_ref.
            if ord_r in orders_in_sr and (
                re.search(rf"\brule\s+{rule_n}\b", sr)
                or re.search(rf"(?:^|[:\-|\s]){rule_n}\.\s*", sr)
                or re.search(rf"(?:^|\n|\s){rule_n}\.\s+", th[:120])
            ):
                return True
            return False
    return (
        bool(re.match(rf"^\s*(?:section\s+|sec\.?\s*|article\s+|art\.?\s*)?{re.escape(sec_num)}(?:[\.:]|\b)", sr))
        or bool(re.search(rf"(?:^|\n|\s)(?:section|sec\.?|article|art\.?)\s+{re.escape(sec_num)}\b", f"{sr} {text_head or ''}".lower()))
        or bool(re.search(rf"(?:^|\n|\s){re.escape(sec_num)}\.\s+[A-Z]", text_head or ""))
    )


def _act_tokens(query: str) -> set[str]:
    low = (query or "").lower()
    out: set[str] = set()
    for key, pats in (
        ("cpc", ("cpc", "code of civil procedure", "civil procedure")),
        ("limitation", ("limitation act",)),
        ("specific relief", ("specific relief",)),
        ("commercial courts", ("commercial courts",)),
        ("contract", ("contract act", "indian contract")),
        ("bsa", ("bsa", "bharatiya sakshya")),
        ("bns", ("bns", "bharatiya nyaya")),
        ("bnss", ("bnss", "bharatiya nagarik")),
        ("iea", ("iea", "indian evidence")),
        ("land revenue", ("punjab land revenue", "land revenue act")),
        ("video conferencing", ("video conferencing", "vc rules", "nyaya shruti")),
        ("rules and orders", ("rules and orders", "court hours", "petition box")),
        ("court fees", ("court fees", "court-fees", "suits valuation")),
        ("stamp rules", ("stamp rules", "punjab stamp")),
        ("copying", ("copying agency", "ch.17", "chapter 17")),
    ):
        if any(p in low for p in pats):
            out.add(key)
    return out


class _RagSearchExt:
    pass


# Update HybridLegalRAG.search
def _patched_search(
    self: HybridLegalRAG,
    query: str,
    *,
    collection: str = "authoritative_source",
    evidence_only: bool = True,
    jurisdiction: Optional[str] = None,
    as_of_date: Optional[str] = None,
    proviso_only: bool = False,
    context_window: int = 0,
    include_superseded: bool = False,
    exclude_toc: bool = True,
    expand_terminology: bool = True,
    fusion_mode: str = "linear",
    limit: int = 8,
) -> List[Dict[str, Any]]:
    """Hybrid search (exact citation + exact act/section + FTS5 BM25 + TF-IDF + dense vector + hierarchy)."""
    from lexagent.legal_embeddings import cosine_similarity, unpack_vector
    import operator as _op

    if evidence_only:
        target_collection = "authoritative_source"
    else:
        if collection not in COLLECTIONS:
            raise ValueError(f"Unknown collection '{collection}'.")
        target_collection = collection

    sql = (
        "SELECT c.id, c.doc_id, c.collection, c.chunk_type, c.section_ref, c.paragraph_no, c.page_no, "
        "c.jurisdiction, c.effective_date, c.hierarchy_rank, c.text, "
        "d.title, d.citation, d.source_code, d.official_url, d.sha256, d.authenticity_confirmed, "
        "d.treatment_status, d.publication_date, d.doc_kind, d.version, d.supersedes_id "
        "FROM legal_chunks c JOIN legal_documents d ON d.id = c.doc_id "
        "WHERE c.collection = ? AND d.collection = ?"
    )
    params: List[Any] = [target_collection, target_collection]
    if not include_superseded:
        sql += " AND d.id NOT IN (SELECT supersedes_id FROM legal_documents WHERE supersedes_id != '')"
    if jurisdiction:
        sql += " AND (c.jurisdiction = ? OR c.jurisdiction = 'India')"
        params.append(jurisdiction)
    if as_of_date:
        sql += " AND (c.effective_date = '' OR c.effective_date <= ?)"
        params.append(as_of_date)
    rows = self.db.query_all(sql, tuple(params))
    if not rows or not query.strip():
        return []

    proviso_re = re.compile(r"\b(provided\s+that|except\s+(?:in|where|when)|notwithstanding|subject\s+to|save\s+as|unless\s+otherwise|explanation)\b", re.I)
    if proviso_only:
        rows = [r for r in rows if proviso_re.search(r["text"])]
        if not rows:
            return []

    if exclude_toc and evidence_only:
        tcache = getattr(self, "_toc_cache", None)
        if tcache is None:
            tcache = {}
            self._toc_cache = tcache  # type: ignore[attr-defined]
        tst = self.db.query_one("SELECT COUNT(*) AS c, COALESCE(MAX(rowid), 0) AS m FROM legal_chunks WHERE collection = ?", (target_collection,))
        tstamp = (int(tst["c"]), int(tst["m"])) if tst else (0, 0)
        tentry = tcache.get(target_collection)
        if tentry is None or tentry[0] != tstamp:
            tmap = {r["id"]: is_toc_chunk(r["text"], r["section_ref"], r["doc_kind"], r["page_no"]) for r in rows}
            tentry = (tstamp, tmap)
            tcache[target_collection] = tentry
        else:
            tmap = tentry[1]
            for r in rows:
                if r["id"] not in tmap:
                    tmap[r["id"]] = is_toc_chunk(r["text"], r["section_ref"], r["doc_kind"], r["page_no"])
        non_toc = [r for r in rows if not tmap.get(r["id"], False)]
        if non_toc:
            rows = non_toc

    eff_query = query
    if expand_terminology:
        from lexagent.legal_terminology import expand_multilingual_query

        exp_info = expand_multilingual_query(query)
        if exp_info["script"] != "en":
            eff_query = str(exp_info["expanded"])
        # Sprint09 runtime integration: validated Sprint05 dictionary
        # (PA/HI<->EN) + Sprint04 Gurmukhi<->Devanagari transliteration
        # expansion, applied to every runtime search (not only eval).
        # Original terms stay first; failure leaves eff_query unchanged.
        try:
            from lexagent.runtime_pipeline import expand_runtime_query

            eff_query = str(expand_runtime_query(eff_query)["expanded"])
        except Exception:
            pass

    q_tokens = tokenize_multilingual(eff_query)
    q_cites = {re.sub(r"\s+", " ", c).lower() for c in _CITATION_EXTRACT_RE.findall(eff_query)}
    q_sec_nums = _extract_section_numbers(eff_query)
    q_acts = _act_tokens(eff_query)
    # Sprint09 e5/dense fail-closed: a broken/unavailable neural adapter
    # (or non-finite/wrong-shaped vector) disables dense scoring only;
    # sparse FTS/TF-IDF/exact retrieval continues and models never mix.
    embedding_status = "ok"
    try:
        _raw_vec = self.embedder.embed(eff_query)
        q_vec = [float(x) for x in _raw_vec]  # type: ignore[arg-type]
        if not q_vec or not all(math.isfinite(x) for x in q_vec):
            raise ValueError("non-finite or empty query vector")
    except Exception:
        q_vec = []
        embedding_status = "dense_unavailable_fail_closed"
    q_norm = math.sqrt(sum(map(_op.mul, q_vec, q_vec))) or 1.0
    q_vec_u = tuple(x / q_norm for x in q_vec)

    fts_scores: Dict[str, float] = {}
    if q_tokens:
        expr = " OR ".join(f'"{t}"*' for t in q_tokens[:10])
        try:
            for rank, r in enumerate(
                self.db.query_all(
                    "SELECT id FROM legal_chunks_fts WHERE legal_chunks_fts MATCH ? AND collection = ? ORDER BY bm25(legal_chunks_fts) LIMIT 120",
                    (expr, target_collection),
                )
            ):
                fts_scores[r["id"]] = round(1.0 / (1.0 + 0.16 * rank), 4)
        except Exception:
            pass

    vec_scores: Dict[str, float] = {}
    row_ids = {r["id"] for r in rows}
    cache = getattr(self, "_vec_cache", None)
    if cache is None:
        cache = {}
        self._vec_cache = cache  # type: ignore[attr-defined]
    ckey = (target_collection, self.embedder.model_name)
    stamp_row = self.db.query_one(
        "SELECT COUNT(*) AS c, COALESCE(MAX(rowid), 0) AS m FROM legal_chunk_embeddings WHERE collection = ? AND model_name = ?",
        ckey,
    )
    stamp = (int(stamp_row["c"]), int(stamp_row["m"])) if stamp_row else (0, 0)
    cached_entry = cache.get(ckey)
    if cached_entry is None or cached_entry[0] != stamp:
        loaded_ids: List[str] = []
        loaded_vecs: List[Tuple[float, ...]] = []
        dims_seen = 0
        for er in self.db.query_all(
            "SELECT chunk_id, vec_blob, dims FROM legal_chunk_embeddings WHERE collection = ? AND model_name = ?",
            ckey,
        ):
            d = int(er["dims"])
            if dims_seen == 0:
                dims_seen = d
            if d == dims_seen:
                loaded_ids.append(er["chunk_id"])
                loaded_vecs.append(unpack_vector(er["vec_blob"], d))
        np_mat = None
        if loaded_vecs:
            try:
                import numpy as _np  # type: ignore[import-not-found]

                np_mat = _np.asarray(loaded_vecs, dtype=_np.float32)
            except Exception:
                np_mat = None
        cached_entry = (stamp, loaded_ids, loaded_vecs, np_mat, dims_seen)
        cache[ckey] = cached_entry
    _, loaded_ids, loaded_vecs, np_mat, dims_seen = cached_entry
    q_len = len(q_vec_u)
    if q_len and loaded_ids and dims_seen != q_len:
        embedding_status = "stored_dims_mismatch_fail_closed"
    if loaded_ids and dims_seen == q_len and q_len:
        if np_mat is not None:
            import numpy as _np  # type: ignore[import-not-found]

            dots = np_mat @ _np.asarray(q_vec_u, dtype=_np.float32)
            for cid, dval in zip(loaded_ids, dots.tolist()):
                if cid in row_ids:
                    if dval > 0.0:
                        vec_scores[cid] = round(1.0 if dval > 1.0 else dval, 4)
                    else:
                        vec_scores[cid] = 0.0
        else:
            for cid, v in zip(loaded_ids, loaded_vecs):
                if cid not in row_ids:
                    continue
                dot = sum(map(_op.mul, q_vec_u, v))
                vec_scores[cid] = round(max(0.0, min(1.0, dot)), 4)

    if len(rows) > 150:
        cand_ids = set(fts_scores.keys())
        if vec_scores:
            top_dense = sorted(vec_scores.items(), key=lambda kv: -kv[1])[:80]
            cand_ids.update(cid for cid, sc in top_dense if sc >= 0.16)
        if q_cites:
            for r in rows:
                low_c = r["citation"].lower()
                if (low_c and any(c in low_c for c in q_cites)) or any(c in r["text"].lower() for c in q_cites):
                    cand_ids.add(r["id"])
        if q_sec_nums:
            for r in rows:
                title_low = r["title"].lower()
                if q_acts and not any(a in title_low for a in q_acts):
                    continue
                if any(_chunk_matches_sec_num(sn, r["section_ref"], r["text"][:200]) for sn in q_sec_nums):
                    cand_ids.add(r["id"])
        if cand_ids:
            rows = [r for r in rows if r["id"] in cand_ids]

    docs_tokens = {r["id"]: tokenize_multilingual(f"{r['title']} {r['citation']} {r['section_ref']} {r['text']}") for r in rows}
    n_docs = max(1, len(rows))
    df: Counter[str] = Counter()
    for toks in docs_tokens.values():
        for t in set(toks):
            df[t] += 1
    idf = {t: math.log((n_docs + 1) / (c + 1)) + 1.0 for t, c in df.items()}

    is_neural = bool(getattr(self.embedder, "neural_transformer", False))
    scored: List[Dict[str, Any]] = []
    for r in rows:
        toc_flag = is_toc_chunk(r["text"], r["section_ref"], r["doc_kind"], r["page_no"])
        hay_cite = f"{r['citation']} {r['text']}".lower()
        exact_cite = 1.0 if (q_cites and any(c in re.sub(r"\s+", " ", hay_cite) for c in q_cites)) else 0.0
        title_low = r["title"].lower()
        act_ok = (not q_acts) or any(a in title_low for a in q_acts)
        exact_sec = 0.9 if (q_sec_nums and act_ok and any(_chunk_matches_sec_num(sn, r["section_ref"], r["text"][:250]) for sn in q_sec_nums)) else 0.0
        bm25_s = fts_scores.get(r["id"], 0.0)
        sem_s = _cosine_tfidf(q_tokens, docs_tokens[r["id"]], idf)
        if r["id"] in vec_scores:
            dense_s = vec_scores[r["id"]]
        elif q_vec:
            try:
                v_fb = self.embedder.embed(f"{r['citation']} {r['section_ref']} {r['text']}")
                dense_s = max(0.0, cosine_similarity(q_vec, [float(x) for x in v_fb])) if len(v_fb) == len(q_vec) else 0.0
            except Exception:
                dense_s = 0.0
                embedding_status = "dense_unavailable_fail_closed"
        else:
            dense_s = 0.0
        hier_s = round(min(1.0, max(0.0, int(r["hierarchy_rank"]) / 100.0)), 4)
        if is_neural:
            total = round(0.24 * exact_cite + 0.16 * exact_sec + 0.14 * bm25_s + 0.08 * sem_s + 0.34 * dense_s + 0.04 * hier_s, 4)
        else:
            total = round(0.28 * exact_cite + 0.22 * exact_sec + 0.18 * bm25_s + 0.14 * sem_s + 0.13 * dense_s + 0.05 * hier_s, 4)
        if toc_flag:
            total = round(max(0.0, total - 0.30), 4)
        if total >= 0.08 or exact_cite > 0 or exact_sec > 0 or bm25_s > 0 or dense_s >= (0.35 if is_neural else 0.28):
            item = dict(r)
            item["authenticity_confirmed"] = bool(r["authenticity_confirmed"])
            item["has_proviso"] = bool(proviso_re.search(r["text"]))
            item["is_toc"] = toc_flag
            item["embedding_backend"] = getattr(self.embedder, "model_name", type(self.embedder).__name__)
            item["embedding_status"] = embedding_status
            item["neural_transformer"] = is_neural
            item["scores"] = {
                "exact_citation": exact_cite,
                "exact_section": exact_sec,
                "fts_bm25": bm25_s,
                "semantic_tfidf": sem_s,
                "dense_vector": round(dense_s, 4),
                "hierarchy": hier_s,
                "hybrid": total,
            }
            scored.append(item)
    scored.sort(key=lambda x: -x["scores"]["hybrid"])
    if fusion_mode == "rrf":
        # Master Order runtime/benchmark fusion parity: same RRF math as
        # hybrid_v2 benchmarks. Opt-in until frozen-set ablation proves
        # benefit without FP regression; linear remains default.
        from lexagent.fusion import fuse_signal_scores

        signals = [
            {i["id"]: i["scores"]["fts_bm25"] for i in scored},
            {i["id"]: i["scores"]["semantic_tfidf"] for i in scored},
            {i["id"]: i["scores"]["dense_vector"] for i in scored},
            {i["id"]: max(i["scores"]["exact_citation"], i["scores"]["exact_section"]) for i in scored},
        ]
        rrf = fuse_signal_scores(signals, k=60, weights=[1.0, 0.8, 1.15, 1.35])
        for item in scored:
            item["scores"]["rrf"] = round(rrf.get(item["id"], 0.0), 6)
        scored.sort(key=lambda x: (-x["scores"]["rrf"], x["id"]))
    elif fusion_mode != "linear":
        raise ValueError(f"Unknown fusion_mode '{fusion_mode}'.")
    # Sprint09 citation-aware rerank (Sprint05 validated): pin exact
    # citation, demote explicit supersedes/overrules targets.
    try:
        demoted_refs = [
            r["to_ref"] for r in self.db.query_all(
                "SELECT to_ref FROM citation_edges WHERE relation IN ('supersedes','overrules')"
            )
        ]
        from lexagent.runtime_pipeline import citation_rerank_hits

        scored = citation_rerank_hits(scored, query, demoted_refs)
    except Exception:
        pass
    top = scored[: max(1, min(limit, 50))]
    if context_window > 0:
        win = min(context_window, 2)
        for item in top:
            item["context_chunks"] = self._adjacent_chunks(item["doc_id"], item["id"], win)
    return top


HybridLegalRAG.search = _patched_search  # type: ignore[method-assign]
