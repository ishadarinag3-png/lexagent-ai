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
        self.embedder = embedder or SubwordDenseEmbedder()
        ensure_legal_engine_schema(db)
        ensure_embeddings_schema(db)

    def _index_vec(self, chunk_id: str, doc_id: str, collection: str, text: str) -> None:
        from lexagent.legal_embeddings import index_chunk_embedding

        index_chunk_embedding(
            self.db,
            chunk_id=chunk_id,
            doc_id=doc_id,
            collection=collection,
            text=text,
            embedder=self.embedder,
        )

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

    def search(
        self,
        query: str,
        *,
        collection: str = "authoritative_source",
        evidence_only: bool = True,
        jurisdiction: Optional[str] = None,
        as_of_date: Optional[str] = None,
        proviso_only: bool = False,
        context_window: int = 0,
        include_superseded: bool = False,
        limit: int = 8,
    ) -> List[Dict[str, Any]]:
        """Hybrid search (exact citation/section + FTS5 BM25 + TF-IDF + dense subword vector + hierarchy).

        When evidence_only=True, academy_content, unverified_discovery, and quarantined
        collections are HARD-BLOCKED from serving as evidence of law.
        """
        from lexagent.legal_embeddings import cosine_similarity, unpack_vector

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

        # Two-stage retrieval for large corpora: gather FTS5 + exact citation/section
        # candidates plus top dense-vector matches, then compute exact TF-IDF + reranking
        # ONLY on candidates (instead of regex-tokenizing thousands of chunks per query).
        import operator as _op

        q_tokens = tokenize_multilingual(query)
        q_cites = {re.sub(r"\s+", " ", c).lower() for c in _CITATION_EXTRACT_RE.findall(query)}
        q_secs = {re.sub(r"\s+", "", s).lower() for s in _STATUTE_REF_RE.findall(query)}
        q_vec = self.embedder.embed(query)
        q_norm = math.sqrt(sum(map(_op.mul, q_vec, q_vec))) or 1.0
        q_vec_u = tuple(x / q_norm for x in q_vec)

        fts_scores: Dict[str, float] = {}
        if q_tokens:
            expr = " OR ".join(f'"{t}"*' for t in q_tokens[:10])
            try:
                for rank, r in enumerate(
                    self.db.query_all(
                        "SELECT id FROM legal_chunks_fts WHERE legal_chunks_fts MATCH ? AND collection = ? ORDER BY bm25(legal_chunks_fts) LIMIT 100",
                        (expr, target_collection),
                    )
                ):
                    fts_scores[r["id"]] = round(1.0 / (1.0 + 0.18 * rank), 4)
            except Exception:
                pass

        # Load persisted dense vectors for this collection/model and compute cosine similarity.
        vec_scores: Dict[str, float] = {}
        row_ids = {r["id"] for r in rows}
        for er in self.db.query_all(
            "SELECT chunk_id, vec_blob, dims FROM legal_chunk_embeddings WHERE collection = ? AND model_name = ?",
            (target_collection, self.embedder.model_name),
        ):
            cid = er["chunk_id"]
            if cid not in row_ids:
                continue
            v = unpack_vector(er["vec_blob"], int(er["dims"]))
            if len(v) == len(q_vec_u):
                dot = sum(map(_op.mul, q_vec_u, v))
                vec_scores[cid] = round(max(0.0, min(1.0, dot)), 4)

        if len(rows) > 150:
            cand_ids = set(fts_scores.keys())
            if vec_scores:
                top_dense = sorted(vec_scores.items(), key=lambda kv: -kv[1])[:80]
                cand_ids.update(cid for cid, sc in top_dense if sc >= 0.18)
            if q_cites:
                for r in rows:
                    low_c = r["citation"].lower()
                    if low_c and any(c in low_c for c in q_cites):
                        cand_ids.add(r["id"])
                    elif any(c in r["text"].lower() for c in q_cites):
                        cand_ids.add(r["id"])
            if q_secs:
                for r in rows:
                    sec_l = r["section_ref"].replace(" ", "").lower()
                    if sec_l and any(s in sec_l for s in q_secs):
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

        scored: List[Dict[str, Any]] = []
        for r in rows:
            hay_cite = f"{r['citation']} {r['text']}".lower()
            exact_cite = 1.0 if (q_cites and any(c in re.sub(r"\s+", " ", hay_cite) for c in q_cites)) else 0.0
            sec_hay = re.sub(r"\s+", "", f"{r['section_ref']} {r['text'][:400]}").lower()
            exact_sec = 0.6 if (q_secs and any(s in sec_hay for s in q_secs)) else 0.0
            bm25_s = fts_scores.get(r["id"], 0.0)
            sem_s = _cosine_tfidf(q_tokens, docs_tokens[r["id"]], idf)
            if r["id"] in vec_scores:
                dense_s = vec_scores[r["id"]]
            else:
                v_fb = self.embedder.embed(f"{r['citation']} {r['section_ref']} {r['text']}")
                dense_s = max(0.0, cosine_similarity(q_vec, v_fb))
            hier_s = round(min(1.0, max(0.0, int(r["hierarchy_rank"]) / 100.0)), 4)
            total = round(0.30 * exact_cite + 0.14 * exact_sec + 0.22 * bm25_s + 0.15 * sem_s + 0.14 * dense_s + 0.05 * hier_s, 4)
            if total >= 0.08 or exact_cite > 0 or bm25_s > 0 or dense_s >= 0.28:
                item = dict(r)
                item["authenticity_confirmed"] = bool(r["authenticity_confirmed"])
                item["has_proviso"] = bool(proviso_re.search(r["text"]))
                item["embedding_backend"] = self.embedder.model_name
                item["neural_transformer"] = bool(getattr(self.embedder, "neural_transformer", False))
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
        top = scored[: max(1, min(limit, 50))]
        if context_window > 0:
            win = min(context_window, 2)
            for item in top:
                item["context_chunks"] = self._adjacent_chunks(item["doc_id"], item["id"], win)
        return top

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
