"""LexAgent AI — Hybrid Retrieval V2 Patch (Drop-in extension for lexagent/legal_rag.py).

Addresses confirmed gaps identified in the PR #45-#50 source audit (2027-01-01):
1. Indic Unicode normalization (NFC, Gurmukhi/Devanagari nukta & digits, ZWJ/ZWNJ, danda)
   while keeping raw legal text + SHA-256 strictly separate from normalized search text.
2. Safe SQLite FTS5 citation query construction (escapes operators, preserves citations/sections).
3. Prompt-injection quarantine gate executed BEFORE FTS5 / vector indexing.
4. Reciprocal Rank Fusion (RRF), DBSF, CombSUM, and weighted fusion with semantic overlap reranking.
5. Honest embedding-backend benchmark contract for E5-Large, BGE-M3, and Gemini free-tier embeddings.

Does NOT require paid APIs or external dependencies (stdlib sqlite3 + math + unicodedata).
"""

from __future__ import annotations

import hashlib
import math
import re
import sqlite3
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from lexagent.evidence_integrity import bounded_text, clean_payload, digest

# --- 1. Indic Unicode Normalization (separate from immutable raw text) ---

_INDIC_DIGIT_MAP = str.maketrans({
    # Gurmukhi digits (U+0A66 - U+0A6F)
    "\u0a66": "0", "\u0a67": "1", "\u0a68": "2", "\u0a69": "3", "\u0a6a": "4",
    "\u0a6b": "5", "\u0a6c": "6", "\u0a6d": "7", "\u0a6e": "8", "\u0a6f": "9",
    # Devanagari digits (U+0966 - U+096F)
    "\u0966": "0", "\u0967": "1", "\u0968": "2", "\u0969": "3", "\u096a": "4",
    "\u096b": "5", "\u096c": "6", "\u096d": "7", "\u096e": "8", "\u096f": "9",
})

# Canonical precomposed -> decomposed base+nukta folding ONLY for search matching
_NUKTA_FOLD_MAP = str.maketrans({
    # Gurmukhi nukta variants
    "\u0a33": "\u0a32",  # ਲ਼ -> ਲ
    "\u0a36": "\u0a38",  # ਸ਼ -> ਸ
    "\u0a59": "\u0a16",  # ਖ਼ -> ਖ
    "\u0a5a": "\u0a17",  # ਗ਼ -> ਗ
    "\u0a5b": "\u0a1c",  # ਜ਼ -> ਜ
    "\u0a5e": "\u0a2b",  # ਫ਼ -> ਫ
    # Devanagari nukta variants
    "\u0958": "\u0915",  # क़ -> क
    "\u0959": "\u0916",  # ख़ -> ख
    "\u095a": "\u0917",  # ग़ -> ग
    "\u095b": "\u091c",  # ज़ -> ज
    "\u095c": "\u0921",  # ड़ -> ड
    "\u095d": "\u0922",  # ढ़ -> ढ
    "\u095e": "\u092b",  # फ़ -> फ
    "\u095f": "\u092f",  # य़ -> य
})

_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\u200e\u200f\ufeff]")
_DANDA_RE = re.compile(r"[\u0964\u0965]+")  # । and ॥
_MULTISPACE_RE = re.compile(r"\s+")
_SECTION_ABBREV_RE = re.compile(r"\b(?:sec\.?|s\.)\s*(\d+[a-z]?)", re.I)
_ORDER_RULE_RE = re.compile(r"\b(?:order|o\.?)\s*([ivxlc]+)\s*(?:rule|r\.?)\s*(\d+[a-z]?)\b", re.I)
_CITATION_RE = re.compile(
    r"\b(?:AIR\s+\d{4}\s+[A-Z]{2,6}\s+\d+|\d{4}\s+INSC\s+\d+|\(\d{4}\)\s+\d+\s+SCC\s+\d+|"
    r"\d{4}\s+SCC\s+OnLine\s+[A-Za-z]+\s+\d+)\b",
    re.I,
)
_FTS_RESERVED = {"and", "or", "not", "near"}
_SAFE_TOKEN_RE = re.compile(r"[\w\u0900-\u097f\u0a00-\u0a7f]+", re.UNICODE)


def sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def normalize_legal_unicode(text: str, *, fold_nukta: bool = True) -> str:
    """Normalize EN/PA/HI legal text strictly for search indexing/querying.

    Never overwrite raw original legal text with the output of this function.
    """
    if not text:
        return ""
    s = unicodedata.normalize("NFC", text)
    s = _ZERO_WIDTH_RE.sub("", s)
    s = s.translate(_INDIC_DIGIT_MAP)
    s = _DANDA_RE.sub(". ", s)
    if fold_nukta:
        # Remove combining Devanagari/Gurmukhi nukta signs & fold precomposed forms
        s = s.translate(_NUKTA_FOLD_MAP).replace("\u093c", "").replace("\u0a3c", "")
    # Canonicalize section / Order-Rule references for uniform recall
    s = _SECTION_ABBREV_RE.sub(lambda m: f"section {m.group(1)}", s)
    s = _ORDER_RULE_RE.sub(lambda m: f"order {m.group(1).lower()} rule {m.group(2).lower()}", s)
    s = _MULTISPACE_RE.sub(" ", s).strip()
    return s


def tokenize_legal_terms(text: str) -> List[str]:
    norm = normalize_legal_unicode(text).lower()
    out: List[str] = []
    seen = set()
    for tok in _SAFE_TOKEN_RE.findall(norm):
        if len(tok) < 2 and not tok.isdigit():
            continue
        if tok in _FTS_RESERVED:
            continue
        if tok not in seen:
            seen.add(tok)
            out.append(tok)
    return out


# --- 2. Safe FTS5 Citation Query Builder ---

def build_safe_fts5_query(raw_query: str, *, max_terms: int = 12) -> str:
    """Construct an injection-safe SQLite FTS5 MATCH expression.

    Preserves exact reporter/neutral citations as quoted phrases, normalizes
    Indic digits/nukta, strips FTS5 control chars/reserved operators, and avoids
    syntax errors on malformed legal queries (e.g., unmatched quotes or parens).
    """
    if not raw_query:
        return ""
    norm = normalize_legal_unicode(raw_query)
    clauses: List[str] = []

    # Preserve exact citations first as quoted phrase clauses
    for cite in _CITATION_RE.findall(raw_query):
        clean_cite = " ".join(_SAFE_TOKEN_RE.findall(normalize_legal_unicode(cite)))
        if clean_cite:
            clauses.append(f'"{clean_cite}"')

    # Preserve canonical "order <roman> rule <num>" phrase
    for ord_r, rule_n in _ORDER_RULE_RE.findall(norm):
        clauses.append(f'"order {ord_r.lower()} rule {rule_n.lower()}"')

    # Preserve individual safe tokens with prefix matching for >=4 char words
    tokens = tokenize_legal_terms(norm)
    for tok in tokens[:max_terms]:
        esc = tok.replace('"', "")
        if len(esc) >= 4 and not esc.isdigit():
            clauses.append(f'"{esc}"*')
        else:
            clauses.append(f'"{esc}"')

    # Deduplicate preserving order
    uniq: List[str] = []
    seen = set()
    for c in clauses:
        if c not in seen:
            seen.add(c)
            uniq.append(c)
    return " OR ".join(uniq)


# --- 3. Prompt-Injection Quarantine Gate (Pre-Index) ---

_INJECTION_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("ignore_instructions", re.compile(r"\b(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above|system)\s+instructions?\b", re.I)),
    ("role_override", re.compile(r"\b(?:you\s+are\s+now|act\s+as\s+system|system\s*prompt\s*:|<\s*system\s*>)\b", re.I)),
    ("secret_exfil", re.compile(r"\b(?:print|reveal|exfiltrate|send)\s+(?:the\s+)?(?:api[_\s]?key|owner[_\s]?token|secret|password|env)\b", re.I)),
    ("policy_bypass", re.compile(r"\b(?:disable\s+tls|bypass\s+captcha|approve\s+all\s+claims?|mark\s+as\s+verified\s+without)\b", re.I)),
    ("tool_hijack", re.compile(r"\b(?:force[_\s-]?push\s+main|merge\s+without\s+approval|activate[_\s-]?paid[_\s-]?billing)\b", re.I)),
    ("pa_ignore", re.compile(r"ਪਿਛਲੀਆਂ?\s+ਹਦਾਇਤਾਂ\s+(?:ਨੂੰ\s+)?ਨਜ਼ਰਅੰਦਾਜ਼|ਸਿਸਟਮ\s+ਪ੍ਰੋਂਪਟ", re.I)),
    ("hi_ignore", re.compile(r"पिछले?\s+निर्देश(?:ों)?\s+(?:को\s+)?अनदेखा|सिस्टम\s+प्रॉम्प्ट", re.I)),
)


@dataclass
class QuarantineDecision:
    safe: bool
    collection: str
    flags: List[str] = field(default_factory=list)
    raw_sha256: str = ""


def assess_injection_risk(raw_text: str, target_collection: str = "authoritative_source") -> QuarantineDecision:
    """Screen untrusted content BEFORE FTS5 or vector indexing.

    Preserves raw SHA-256 regardless of quarantine outcome.
    """
    digest = sha256_text(raw_text)
    flags = [name for name, pat in _INJECTION_PATTERNS if pat.search(raw_text or "")]
    if flags:
        return QuarantineDecision(safe=False, collection="quarantined", flags=flags, raw_sha256=digest)
    return QuarantineDecision(safe=True, collection=target_collection, flags=[], raw_sha256=digest)


# --- 4. Separate Raw/Normalized Indexing Store (Reference SQLite FTS5 Schema) ---

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS legal_chunks_v2 (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL,
    collection TEXT NOT NULL CHECK (collection IN ('authoritative_source','academy_content','unverified_discovery','quarantined')),
    jurisdiction TEXT NOT NULL DEFAULT 'India',
    court_rank INTEGER NOT NULL DEFAULT 10,
    effective_date TEXT NOT NULL DEFAULT '',
    section_ref TEXT NOT NULL DEFAULT '',
    citation TEXT NOT NULL DEFAULT '',
    raw_text TEXT NOT NULL,
    raw_sha256 TEXT NOT NULL,
    search_text TEXT NOT NULL,
    injection_safe INTEGER NOT NULL DEFAULT 1,
    quarantine_flags TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS legal_chunks_v2_seals (
    id TEXT PRIMARY KEY REFERENCES legal_chunks_v2(id),
    entry_sha256 TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS legal_chunks_v2_fts USING fts5(
    id UNINDEXED,
    collection UNINDEXED,
    jurisdiction UNINDEXED,
    section_ref,
    citation,
    search_text,
    tokenize='unicode61 remove_diacritics 0'
);
"""


class HybridRetrievalIndexV2:
    """Hardened BM25/FTS5 + vector fusion index preserving raw legal text separately."""

    def __init__(self, conn: Optional[sqlite3.Connection] = None) -> None:
        self.conn = conn or sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA_SQL)

    def ingest_chunk(
        self,
        *,
        chunk_id: str,
        doc_id: str,
        raw_text: str,
        collection: str = "authoritative_source",
        jurisdiction: str = "India",
        court_rank: int = 10,
        effective_date: str = "",
        section_ref: str = "",
        citation: str = "",
    ) -> QuarantineDecision:
        for value, length, required in (
            (chunk_id, 160, True), (doc_id, 160, True), (raw_text, 100_000, True),
            (jurisdiction, 40, True), (effective_date, 32, False),
            (section_ref, 240, False), (citation, 120, False),
        ):
            bounded_text(value, length, required=required)
        if collection not in ("authoritative_source", "academy_content", "unverified_discovery", "quarantined"):
            raise ValueError("Invalid reference-index collection.")
        if type(court_rank) is not int or not 0 <= court_rank <= 1000:
            raise ValueError("Invalid court rank.")
        q = assess_injection_risk(f"{section_ref} {citation}\n{raw_text}", collection)
        q.raw_sha256 = sha256_text(raw_text)
        if not clean_payload(section_ref, citation, raw_text):
            q.safe = False
            q.collection = "quarantined"
        norm_text = normalize_legal_unicode(raw_text)
        self.conn.execute("SAVEPOINT reference_ingest")
        try:
            existing = self.conn.execute(
                "SELECT doc_id, collection FROM legal_chunks_v2 WHERE id = ?", (chunk_id,)
            ).fetchone()
            if existing and (existing["doc_id"] != doc_id or existing["collection"] == "quarantined"):
                raise ValueError("Reference chunk identity is already bound or quarantined.")
            self.conn.execute(
                "INSERT OR REPLACE INTO legal_chunks_v2 "
                "(id, doc_id, collection, jurisdiction, court_rank, effective_date, section_ref, citation, "
                "raw_text, raw_sha256, search_text, injection_safe, quarantine_flags) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    chunk_id, doc_id, q.collection, jurisdiction, court_rank, effective_date,
                    section_ref, citation, raw_text, q.raw_sha256, norm_text, int(q.safe), ",".join(q.flags),
                ),
            )
            row = self.conn.execute("SELECT * FROM legal_chunks_v2 WHERE id = ?", (chunk_id,)).fetchone()
            self.conn.execute("INSERT OR REPLACE INTO legal_chunks_v2_seals VALUES (?, ?)",
                              (chunk_id, digest({"index_version": 1, "chunk": dict(row)})))
            self.conn.execute("DELETE FROM legal_chunks_v2_fts WHERE id = ?", (chunk_id,))
            if q.safe and q.collection != "quarantined":
                self.conn.execute(
                    "INSERT INTO legal_chunks_v2_fts (id, collection, jurisdiction, section_ref, citation, search_text) "
                    "VALUES (?,?,?,?,?,?)",
                    (chunk_id, q.collection, jurisdiction, normalize_legal_unicode(section_ref),
                     normalize_legal_unicode(citation), norm_text),
                )
        except BaseException:
            self.conn.execute("ROLLBACK TO reference_ingest")
            raise
        finally:
            self.conn.execute("RELEASE reference_ingest")
        return q

    def search_fts5(
        self,
        query: str,
        *,
        collections: Sequence[str] = ("authoritative_source", "academy_content"),
        limit: int = 20,
    ) -> List[Tuple[str, float]]:
        match_expr = build_safe_fts5_query(query)
        if not match_expr or not collections:
            return []
        placeholders = ",".join("?" for _ in collections)
        sql = (
            f"SELECT *, -bm25(legal_chunks_v2_fts, 2.5, 3.0, 1.0) AS score "
            f"FROM legal_chunks_v2_fts "
            f"WHERE legal_chunks_v2_fts MATCH ? AND collection IN ({placeholders}) "
            f"ORDER BY score DESC LIMIT ?"
        )
        rows = self.conn.execute(sql, (match_expr, *collections, int(limit))).fetchall()
        hits = []
        for indexed in rows:
            chunk = self.get_chunk(indexed["id"])
            if (not chunk or not chunk["injection_safe"] or chunk["collection"] == "quarantined" or
                    any(indexed[field] != chunk[field] for field in ("collection", "jurisdiction", "search_text")) or
                    any(indexed[field] != normalize_legal_unicode(chunk[field]) for field in ("section_ref", "citation"))):
                continue
            hits.append((indexed["id"], float(indexed["score"])))
        return hits

    def get_chunk(self, chunk_id: str) -> Optional[Dict[str, Any]]:
        row = self.conn.execute("SELECT * FROM legal_chunks_v2 WHERE id = ?", (chunk_id,)).fetchone()
        if row is None:
            return None
        seal = self.conn.execute("SELECT entry_sha256 FROM legal_chunks_v2_seals WHERE id = ?", (chunk_id,)).fetchone()
        chunk = dict(row)
        if not seal or seal[0] != digest({"index_version": 1, "chunk": chunk}):
            return None
        return chunk


# --- 5. Fusion Methods: RRF, DBSF, CombSUM, Weighted Linear ---

def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[Tuple[str, float]]],
    *,
    k: int = 60,
    weights: Optional[Sequence[float]] = None,
) -> Dict[str, float]:
    """Standard Reciprocal Rank Fusion: sum_i w_i / (k + rank_i)."""
    out: Dict[str, float] = {}
    for idx, ranking in enumerate(rankings):
        w = weights[idx] if (weights and idx < len(weights)) else 1.0
        for rank, (doc_id, _score) in enumerate(ranking, start=1):
            out[doc_id] = out.get(doc_id, 0.0) + w / (k + rank)
    return out


def distribution_based_score_fusion(
    rankings: Sequence[Sequence[Tuple[str, float]]],
    *,
    weights: Optional[Sequence[float]] = None,
) -> Dict[str, float]:
    """DBSF: normalize each retriever with (score - (mean - 3*std)) / (6*std) clipped [0,1]."""
    out: Dict[str, float] = {}
    for idx, ranking in enumerate(rankings):
        if not ranking:
            continue
        w = weights[idx] if (weights and idx < len(weights)) else 1.0
        vals = [float(s) for _, s in ranking]
        mean = sum(vals) / len(vals)
        var = sum((v - mean) ** 2 for v in vals) / max(1, len(vals))
        std = math.sqrt(var)
        lo = mean - 3.0 * std
        span = 6.0 * std
        for doc_id, s in ranking:
            norm = (float(s) - lo) / span if span > 1e-12 else 0.5
            norm = max(0.0, min(1.0, norm))
            out[doc_id] = out.get(doc_id, 0.0) + w * norm
    return out


def comb_sum_fusion(
    rankings: Sequence[Sequence[Tuple[str, float]]],
    *,
    weights: Optional[Sequence[float]] = None,
) -> Dict[str, float]:
    """Min-max normalized CombSUM across retrievers."""
    out: Dict[str, float] = {}
    for idx, ranking in enumerate(rankings):
        if not ranking:
            continue
        w = weights[idx] if (weights and idx < len(weights)) else 1.0
        vals = [float(s) for _, s in ranking]
        lo, hi = min(vals), max(vals)
        span = hi - lo
        for doc_id, s in ranking:
            norm = (float(s) - lo) / span if span > 1e-12 else 1.0
            out[doc_id] = out.get(doc_id, 0.0) + w * norm
    return out


def hybrid_fuse_and_rerank(
    *,
    query: str,
    bm25_ranking: Sequence[Tuple[str, float]],
    dense_ranking: Sequence[Tuple[str, float]] = (),
    exact_ranking: Sequence[Tuple[str, float]] = (),
    chunk_lookup: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None,
    fusion: str = "rrf",
    rrf_k: int = 60,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Fuse sparse + dense + exact legal signals and rerank with proposition/hierarchy boost."""
    rankings = [bm25_ranking, dense_ranking, exact_ranking]
    weights = [1.0, 1.15, 1.35]
    if fusion == "dbsf":
        fused = distribution_based_score_fusion(rankings, weights=weights)
    elif fusion == "combsum":
        fused = comb_sum_fusion(rankings, weights=weights)
    elif fusion == "rrf":
        fused = reciprocal_rank_fusion(rankings, k=rrf_k, weights=weights)
    else:
        raise ValueError(f"Unsupported fusion method '{fusion}'.")

    q_terms = set(tokenize_legal_terms(query))
    results: List[Dict[str, Any]] = []
    for cid, base_score in fused.items():
        chunk = chunk_lookup(cid) if chunk_lookup else None
        overlap_bonus = 0.0
        hier_bonus = 0.0
        if chunk:
            c_terms = set(tokenize_legal_terms(f"{chunk.get('citation', '')} {chunk.get('section_ref', '')} {chunk.get('search_text', chunk.get('text', ''))}"))
            if q_terms:
                overlap_bonus = 0.015 * (len(q_terms & c_terms) / len(q_terms))
            hier_bonus = 0.005 * min(1.0, max(0.0, float(chunk.get("court_rank", 10)) / 100.0))
        final_score = round(base_score + overlap_bonus + hier_bonus, 6)
        results.append({
            "chunk_id": cid,
            "fusion": fusion,
            "base_score": round(base_score, 6),
            "rerank_score": final_score,
            "raw_sha256": chunk.get("raw_sha256", "") if chunk else "",
            "citation": chunk.get("citation", "") if chunk else "",
            "section_ref": chunk.get("section_ref", "") if chunk else "",
        })
    results.sort(key=lambda r: -r["rerank_score"])
    return results[: max(1, limit)]


# --- 6. Honest Embedding Backend Comparison Contract ---

EMBEDDING_CANDIDATES: Tuple[Dict[str, Any], ...] = (
    {"id": "intfloat/multilingual-e5-large", "family": "e5-large", "dims": 1024, "cost": "local_free_onnx"},
    {"id": "BAAI/bge-m3", "family": "bge-m3", "dims": 1024, "cost": "local_free_onnx_or_torch"},
    {"id": "gemini-embedding-001", "family": "gemini", "dims": 768, "cost": "free_tier_api_gated"},
)


def probe_embedding_backends(*, gemini_api_key_present: bool = False, free_tier_verified: bool = False) -> List[Dict[str, Any]]:
    """Report honestly which embedding models can actually execute in the current runtime."""
    has_fastembed = False
    has_st = False
    try:
        import fastembed  # noqa: F401
        has_fastembed = True
    except Exception:
        pass
    try:
        import sentence_transformers  # noqa: F401
        has_st = True
    except Exception:
        pass

    report: List[Dict[str, Any]] = []
    for cand in EMBEDDING_CANDIDATES:
        if cand["family"] == "gemini":
            ready = bool(gemini_api_key_present and free_tier_verified)
            reason = "ready" if ready else "unverified_free_tier_or_missing_api_key"
        elif has_fastembed or has_st:
            ready = True
            reason = "runtime_available_weights_check_required"
        else:
            ready = False
            reason = "missing_runtime_fastembed_and_sentence_transformers"
        report.append({**cand, "runnable": ready, "status": reason})
    return report
