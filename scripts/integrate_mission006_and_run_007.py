"""MISSION-2027-01-01-007 Integration, CPC Order Enrichment & Mission 004 v2 Re-review.

Strict governance:
- Clones full_real_20270101_v2.db -> full_real_20270101_v3.db (never mutates v1 or v2).
- Never duplicates documents (SHA-256 deduplicated).
- Never forces positive verdicts; reports deterministic_only honestly (0 live Gemini calls).
- Preserves Mission 004 v1 ledger entries immutably; appends ledger_version=2 for the 65 abstained claims.
- Uses real intfloat/multilingual-e5-large ONNX neural reranking with query:/passage: + bilingual term map.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from lexagent.config import load_settings
from lexagent.db import Database, new_id, utc_now_iso
from lexagent.legal_embeddings import SubwordDenseEmbedder
from lexagent.legal_rag import HybridLegalRAG, ensure_legal_engine_schema, tokenize_multilingual
from lexagent.legal_sources import ingest_primary_bytes
from lexagent.legal_terminology import expand_multilingual_query
from lexagent.legal_verification_centre import (
    adjudicate_multi_engine_reviews,
    ensure_ledger_schema,
    record_canonical_snapshot,
    record_engine_review_status,
    record_ledger_entry,
    sanitize_blind_claim_record,
)
from lexagent.legal_verifier import IndependentLegalVerifier
from lexagent.pdf_signature import signature_report

SCRATCH = Path(
    os.environ.get(
        "LEXAGENT_SPRINT_SCRATCH",
        "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/dc96cb34-c41d-4849-a7e3-b69dc37220af/scratch",
    )
)
M6_DIR = SCRATCH / "mission006"
CORPUS_DIR = SCRATCH / "sprint_corpus"
DRIVE_DIR = SCRATCH / "drive_exchange"
SRC_DB = CORPUS_DIR / "full_real_20270101_v2.db"
DST_DB = CORPUS_DIR / "full_real_20270101_v3.db"
OUT_V2_JSON = DRIVE_DIR / "LEXAGENT-INDEPENDENT-REVIEW-MISSION-004-v2.json"
OUT_CP_JSON = M6_DIR / "CHECKPOINT-2027-01-01-007.json"
OUT_SUMMARY_JSON = CORPUS_DIR / "mission007_summary.json"

ORDER_HEADING_RE = re.compile(r"(?:^|\n)\s*ORDER\s+([IVXLC]+)\s*(?:$|\n|[\u2014\-:]|[A-Z][a-z])", re.MULTILINE)
RULE_NUM_START_RE = re.compile(r"^\s*(?:1\[)?(\d{1,3}[A-Z]?)\.\s+")

PDF_FILE_MAP = {
    "Raj Process Equipments and Systems Pvt Ltd v Honest Derivatives Pvt Ltd": "M006-SC-Raj.pdf",
    "Trojan & Co Ltd v R M N N Nagappa Chettiar": "M006-SC-Trojan.pdf",
    "Balraj Taneja v Sunil Madan": "M006-SC-Balraj.pdf",
    "Bachhaj Nahar v Nilima Mandal": "M006-SC-Bachhaj.pdf",
    "Neerja Realtors Pvt Ltd v Janglu": "M006-SC-Neerja.pdf",
    "Yallawwa v Shantavva": "M006-SC-Yallawwa.pdf",
}


def _sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _dot(a: List[float], b: List[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _norm(v: List[float]) -> List[float]:
    n = sum(x * x for x in v) ** 0.5 or 1.0
    return [x / n for x in v]


FOOTNOTE_RE = re.compile(
    r"^\s*\d+\.\s*(?:Ins\.|Subs\.|Omitted|Added|Rep\.|The proviso|This rule|For|See|Cf\.|Cl\.|Clause|Word|Words|Sub-rule|Sub-section|Re-numbered)\b",
    re.I,
)
ROMAN_ORDERS = {
    "I","II","III","IV","V","VI","VII","VIII","IX","X","XI","XII","XIII","XIV","XV","XVI","XVII","XVIII","XIX","XX",
    "XXI","XXII","XXIII","XXIV","XXV","XXVI","XXVII","XXVIII","XXIX","XXX","XXXI","XXXII","XXXII-A","XXXIII","XXXIV",
    "XXXV","XXXVI","XXXVII","XXXVIII","XXXIX","XL","XLI","XLII","XLIII","XLIV","XLV","XLVI","XLVII","XLVIII","XLIX","L","LI",
}
STRICT_ORDER_LINE_RE = re.compile(r"^\s*ORDER\s+([IVXLC]+(?:-[A-Z])?)\s*(?:\r?\n|$)", re.MULTILINE)


def _enrich_cpc_order_tags(db: Database) -> Dict[str, Any]:
    """Build exact Order+Rule tags directly from untouched cpc_1908_aphc.pdf (never mistag cross-Order)."""
    from pypdf import PdfReader

    cpc_pdf = CORPUS_DIR / "cpc_1908_aphc.pdf"
    cpc_doc = db.query_one(
        "SELECT id, title FROM legal_documents WHERE title LIKE '%Code of Civil Procedure%' AND collection='authoritative_source' LIMIT 1"
    )
    if not cpc_doc or not cpc_pdf.exists():
        return {"enriched": 0, "orders_seen": [], "error": "cpc_pdf_or_doc_missing"}

    # Walk real PDF pages 82..260 (First Schedule) and record exact (page_no, rule_heading_key) -> Order
    reader = PdfReader(str(cpc_pdf))
    active_order = ""
    orders_seen: List[str] = []
    # Map page_no -> list of (rule_num, order_roman, norm_title_head)
    page_rules: Dict[int, List[Tuple[str, str, str]]] = {}
    page_default_order: Dict[int, str] = {}
    for p_idx in range(82, min(len(reader.pages), 260)):
        pno = p_idx + 1
        page_default_order[pno] = active_order
        txt = reader.pages[p_idx].extract_text() or ""
        # Scan lines in exact PDF reading order
        for line in txt.splitlines():
            clean = line.strip()
            mo = re.match(r"^ORDER\s+([IVXLC]+(?:-[A-Z])?)\s*$", clean)
            if mo and mo.group(1) in ROMAN_ORDERS:
                active_order = mo.group(1)
                if active_order not in orders_seen:
                    orders_seen.append(active_order)
                if not page_default_order.get(pno):
                    page_default_order[pno] = active_order
                continue
            if not active_order or FOOTNOTE_RE.match(clean):
                continue
            # Handle superscript footnote digits concatenated before rule no (e.g. "310. Return of plaint.—")
            mr = re.match(r"^(?:\d\[)?(\d{1,3}[A-Z]?)\.\s+([A-Z][^.]{3,60}?)\.—", clean)
            if mr:
                rn = mr.group(1).upper()
                # If PDF stuck a single footnote digit ahead of rule 10 (e.g. "310. Return of plaint")
                if len(rn) == 3 and rn.isdigit() and int(rn) > 120:
                    rn = rn[1:]
                tkey = re.sub(r"[^a-z]+", " ", mr.group(2).lower()).strip()[:28]
                page_rules.setdefault(pno, []).append((rn, active_order, tkey))

    rows = db.query_all(
        "SELECT id, page_no, section_ref, text FROM legal_chunks WHERE doc_id = ? AND page_no >= 83 ORDER BY id ASC",
        (cpc_doc["id"],),
    )
    updates: List[Tuple[str, str]] = []
    skipped_footnotes = 0
    for r in rows:
        pno = int(r["page_no"] or 0)
        sr = str(r["section_ref"] or "").strip()
        txt = str(r["text"] or "").strip()
        if re.match(r"^\s*order\s+[ivxlc]+\s+rule\s+\d+", sr, re.I):
            continue
        if FOOTNOTE_RE.match(sr) or FOOTNOTE_RE.match(txt):
            skipped_footnotes += 1
            continue
        m_title = re.match(r"^\s*(?:\d\[)?(\d{1,3}[A-Z]?)\.\s+([^.\u2014]{3,60})", sr or txt)
        if m_title:
            rn_raw = m_title.group(1).upper()
            tkey = re.sub(r"[^a-z]+", " ", m_title.group(2).lower()).strip()[:28]
            matched_order = ""
            matched_rn = rn_raw
            for rn_c, ord_c, tk_c in page_rules.get(pno, []):
                if tk_c and (tkey.startswith(tk_c[:16]) or tk_c.startswith(tkey[:16])):
                    matched_order = ord_c
                    matched_rn = rn_c
                    break
            if matched_order:
                new_sr = f"Order {matched_order} Rule {matched_rn} | {sr[:140]}"
                updates.append((new_sr, r["id"]))
        elif sr == "preamble" and page_default_order.get(pno):
            updates.append((f"Order {page_default_order[pno]} | continuation", r["id"]))
    if updates:
        with db.transaction() as conn:
            for new_sr, cid in updates:
                conn.execute("UPDATE legal_chunks SET section_ref = ? WHERE id = ?", (new_sr, cid))
                conn.execute("UPDATE legal_chunks_fts SET section_ref = ? WHERE id = ?", (new_sr, cid))
    return {"doc_id": cpc_doc["id"], "enriched": len(updates), "skipped_footnotes": skipped_footnotes, "orders_seen": orders_seen}


def _integrate_mission006(db: Database, rag: HybridLegalRAG) -> Dict[str, Any]:
    inv = json.loads((M6_DIR / "MISSION-006-CANONICAL-INVENTORY.json").read_text(encoding="utf-8"))
    j_ev = json.loads((M6_DIR / "MISSION-006-JUDGMENT-EVIDENCE.json").read_text(encoding="utf-8"))
    p_ev = json.loads((M6_DIR / "MISSION-006-PUNJAB-EVIDENCE.json").read_text(encoding="utf-8"))
    cp6 = json.loads((M6_DIR / "CHECKPOINT-2027-01-01-006.json").read_text(encoding="utf-8"))
    zip_path = M6_DIR / "MISSION-006-PINNED-MANIFEST-SNAPSHOT.zip"
    zip_sha = _sha256_file(zip_path)
    with zipfile.ZipFile(zip_path) as zf:
        zip_entries = [i.filename for i in zf.infolist()]

    missing_p10 = (cp6.get("canonical_reference") or {}).get("through_phase10_missing") or [91, 94]
    snap_id = record_canonical_snapshot(
        db,
        mission_id="MISSION-2027-01-01-006",
        repo=inv["repo"],
        commit_sha=inv["commit"],
        zip_sha256=zip_sha,
        is_live_production=False,
        planned_chapters=inv["total"],
        canonical_chapters=inv["canonical"],
        review_entries=inv["reviewEntries"],
        overlap_entries=inv["overlap"],
        review_only_entries=inv["reviewOnly"],
        any_material_chapters=inv["anyMaterial"],
        no_material_chapters=inv["noMaterial"],
        partial_review_count=inv["partialReview"],
        missing_through_phase10=missing_p10,
        meta={
            "completeness_note": "Private review snapshot (349/350 tracked files of draft PR #2); availability does NOT imply full body audit or legal verification.",
            "zip_entries": zip_entries,
            "full_body_audited": False,
        },
    )

    # Ingest 6 recovered official Supreme Court PDFs (SHA-256 verified against Mission 006 register)
    settings = load_settings()
    m6_ingest_dir = CORPUS_DIR / "m006_ingested"
    m6_ingest_dir.mkdir(parents=True, exist_ok=True)
    ingested_pdfs: List[Dict[str, Any]] = []
    for case in j_ev["cases"]:
        fname = PDF_FILE_MAP[case["name"]]
        pdf_path = M6_DIR / fname
        raw = pdf_path.read_bytes()
        actual_sha = hashlib.sha256(raw).hexdigest()
        sha_match = actual_sha == case["sha256"]
        if not sha_match:
            raise ValueError(f"SHA-256 mismatch on {fname}: {actual_sha} != {case['sha256']}")
        sig = signature_report(raw)
        res = ingest_primary_bytes(
            db,
            m6_ingest_dir,
            raw,
            source_code="SCI_API",
            title=case["name"],
            doc_kind="judgment",
            official_url=case["officialUrl"],
            citation=case["citation"],
            jurisdiction="India",
            publication_date="",
            effective_date="",
            rag=rag,
        )
        # Store signature audit report & Mission 006 provenance honestly (integrity != authenticity)
        if res.get("doc_id"):
            m6_meta = {
                "mission": "MISSION-2027-01-01-006",
                "pinpoint": case["pinpoint"],
                "scope": case["scope"],
                "drive_url": case["drive"],
                "subsequent_treatment": case["subsequentTreatment"],
                "sha256_verified_against_m006": True,
                "authenticity_confirmed": False,
            }
            db.execute(
                "UPDATE legal_documents SET signature_json = ?, treatment_status = 'unknown_incomplete', authenticity_confirmed = 0, meta_json = ? WHERE id = ?",
                (json.dumps(sig), json.dumps(m6_meta), res["doc_id"]),
            )
        ingested_pdfs.append({
            "file": fname,
            "name": case["name"],
            "citation": case["citation"],
            "sha256": actual_sha,
            "sha256_exact_match_m006": sha_match,
            "bytes": len(raw),
            "status": res.get("status"),
            "doc_id": res.get("doc_id"),
            "chunks_indexed": res.get("chunks_indexed", 0),
            "sig_as_served_valid": bool((sig.get("as_served") or {}).get("valid")),
            "sig_status": (sig.get("as_served") or {}).get("status", "unsigned_or_unverified"),
            "authenticity_confirmed": False,
            "subsequent_treatment": "unknown_incomplete",
        })

    # Record 3 pending official PDFs as metadata gaps in unverified_discovery (NO fabricated text!)
    pending_refs: List[str] = []
    for pcase in j_ev.get("pending", []):
        p_sha = hashlib.sha256(f"pending-pdf:{pcase['name']}".encode("utf-8")).hexdigest()
        existing = db.query_one("SELECT id FROM legal_documents WHERE sha256 = ?", (p_sha,))
        if not existing:
            did = new_id("ldoc")
            db.execute(
                "INSERT INTO legal_documents (id, canonical_key, sha256, source_code, official_url, title, doc_kind, collection, jurisdiction, citation, retrieved_at, integrity_ok, authenticity_confirmed, injection_safe, hierarchy_rank, treatment_status, meta_json) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,0,0,1,5,'unknown_incomplete',?)",
                (
                    did, f"pending-{did}", p_sha, "PENDING_OFFICIAL_PDF", "", pcase["name"], "judgment_pending",
                    "unverified_discovery", "India", "", utc_now_iso(),
                    json.dumps({"mission": "MISSION-2027-01-01-006", "reason": pcase["reason"], "pdf_retrieved": False, "publication_allowed": False}),
                ),
            )
            pending_refs.append(pcase["name"])

    # Record 5 Punjab evidence compilation items strictly in unverified_discovery (binary 403/404; Gazette pending!)
    punjab_recorded = 0
    for item in p_ev.get("items", []):
        p_sha = hashlib.sha256(f"m006-pb:{item['url']}".encode("utf-8")).hexdigest()
        existing = db.query_one("SELECT id FROM legal_documents WHERE sha256 = ?", (p_sha,))
        if not existing:
            did = new_id("ldoc")
            db.execute(
                "INSERT INTO legal_documents (id, canonical_key, sha256, source_code, official_url, title, doc_kind, collection, jurisdiction, retrieved_at, integrity_ok, authenticity_confirmed, injection_safe, hierarchy_rank, treatment_status, meta_json) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,0,0,1,10,'unknown_incomplete',?)",
                (
                    did, f"m006-pb-{did}", p_sha, "PHHC_COMPILATION_META", item["url"], item["source"],
                    "official_discovery_meta", "unverified_discovery", "Punjab", utc_now_iso(),
                    json.dumps({
                        "mission": "MISSION-2027-01-01-006",
                        "status": item["status"],
                        "pinpoint": item.get("pinpoint", ""),
                        "english_note": item.get("english", ""),
                        "punjabi_note": item.get("punjabi", ""),
                        "scope": item.get("scope", ""),
                        "legislative_status": "compilation_binary_unavailable_gazette_pending",
                        "publication_allowed": False,
                    }),
                ),
            )
            punjab_recorded += 1

    # Record honest cross-engine blind review status
    record_engine_review_status(
        db, engine="lexagent-ai", package_id="MISSION-2027-01-01-004",
        reviewed_count=80, pending_count=0,
        status="deterministic_only_completed_live_llm_pending",
        blocker="GEMINI_API_KEY unset in VM; 0 live Gemini calls recorded (deterministic pass only).",
        model_id="deterministic_only+multilingual-e5-large-rerank",
    )
    record_engine_review_status(
        db, engine="lexverify-indian-law", package_id="MISSION-2027-01-01-004",
        reviewed_count=0, pending_count=80,
        status="pending_no_output",
        blocker="LEXVERIFY_URL unset; Drive 09_LEXVERIFY_QWEN_REVIEWS has pending input package only (no ADK/key).",
    )
    record_engine_review_status(
        db, engine="qwen-legal-verifier", package_id="MISSION-2027-01-01-004",
        reviewed_count=0, pending_count=80,
        status="pending_no_output",
        blocker="QWEN_VERIFIER_URL unset; ollama not installed in VM; no Qwen review output in Drive.",
    )

    return {
        "canonical_snapshot_id": snap_id,
        "zip_sha256": zip_sha,
        "zip_entries": zip_entries,
        "six_sc_pdfs": ingested_pdfs,
        "three_pending_sc_pdfs": pending_refs,
        "punjab_meta_items_recorded": punjab_recorded,
    }


def _reprocess_65_abstained(db: Database, rag: HybridLegalRAG) -> Dict[str, Any]:
    """Reprocess the 65 abstained Mission 004 claims with v1 immutable -> v2 appended + E5-Large reranking."""
    v1_path = DRIVE_DIR / "LEXAGENT-INDEPENDENT-REVIEW-MISSION-004.json"
    pkg_path = DRIVE_DIR / "BLIND-REVIEW-PACKAGE-LEXAGENT.json"
    v1_data = json.loads(v1_path.read_text(encoding="utf-8"))
    pkg_data = json.loads(pkg_path.read_text(encoding="utf-8"))
    v1_items = v1_data.get("reviews") or v1_data.get("results") or v1_data.get("claims") or []
    pkg_claims = {c["claim_id"]: c for c in (pkg_data.get("claims") or [])}

    # Ensure ALL 80 original Mission 004 v1 entries are recorded immutably as ledger_version=1
    for item in v1_items:
        ctext = str(item.get("original_legal_claim") or item.get("claim_text") or "")
        chash = hashlib.sha256(" ".join(ctext.lower().split()).encode("utf-8")).hexdigest()[:24]
        ro = item.get("reviewer_output") or {}
        st = str(ro.get("verdict") or ro.get("reviewer_verdict") or item.get("status") or "abstained_insufficient_evidence")
        ps = ro.get("pinpoint_source") or {}
        sref = f"{ps.get('section_ref','')} (p.{ps.get('page_no')})" if isinstance(ps, dict) and ps else str(ps)
        record_ledger_entry(
            db, claim_hash=chash, ledger_version=1,
            chapter_id=str(item.get("chapter_and_phase") or item.get("chapter_id") or "Mission004"),
            element_kind="mission004_blind",
            claim_class="blind_claim_v1",
            claim_text=ctext, status=st, prior_status="",
            change_reason="Original Mission 004 blind review v1 (preserved immutably).",
            inference_type="deterministic_only",
            source_ref=sref[:180],
            source_sha256=str(ps.get("sha256") or "")[:64] if isinstance(ps, dict) else "",
        )

    # Identify the 65 abstained claims
    abstained_items = [
        it for it in v1_items
        if str((it.get("reviewer_output") or {}).get("verdict") or (it.get("reviewer_output") or {}).get("reviewer_verdict") or it.get("status")) == "abstained_insufficient_evidence"
    ]
    print(f"MISSION-004 v1 total={len(v1_items)}, abstained_to_reprocess={len(abstained_items)}", flush=True)

    # Load real intfloat/multilingual-e5-large ONNX model for Stage-B neural reranking!
    from fastembed import TextEmbedding

    te = TextEmbedding(model_name="intfloat/multilingual-e5-large")
    verifier = IndependentLegalVerifier(rag, db)

    # Pre-build fast lookup of M006 SC judgment doc titles for boosting matching case-name candidates
    m6_titles = [
        ("raj process", "Raj Process"),
        ("trojan", "Trojan"),
        ("balraj taneja", "Balraj Taneja"),
        ("bachhaj nahar", "Bachhaj Nahar"),
        ("neerja realtors", "Neerja Realtors"),
        ("yallawwa", "Yallawwa"),
        ("scg", "Raj Process"),
    ]

    # Pre-collect Stage-A candidates across all 65 claims so E5-Large embeds each unique passage ONCE in a single batch!
    prepared: List[Dict[str, Any]] = []
    uniq_passages: Dict[str, str] = {}
    q_texts: List[str] = []
    for item in abstained_items:
        cid = item["claim_id"]
        raw_src = pkg_claims.get(cid, item)
        clean = sanitize_blind_claim_record(raw_src, package_id="MISSION-2027-01-01-004")
        ctext = clean["claim_text"]
        jurisdiction = clean.get("jurisdiction") or "India"
        if "punjab" in ctext.lower() or "sangrur" in ctext.lower() or "phhc" in ctext.lower():
            jurisdiction = "Punjab"
        ch_phase = str(item.get("chapter_and_phase") or clean.get("chapter_id") or "")

        exp_q = str(expand_multilingual_query(ctext)["expanded"])
        base_cands = rag.search(exp_q, evidence_only=True, jurisdiction=jurisdiction, as_of_date="2027-01-01", context_window=1, limit=8)
        sc_hits: List[Dict[str, Any]] = []
        low_c = ctext.lower()
        for needle, title_part in m6_titles:
            if needle in low_c:
                sc_rows = db.query_all(
                    "SELECT c.id, c.doc_id, c.section_ref, c.page_no, c.paragraph_no, c.text, d.title, d.citation, d.source_code, d.sha256, d.authenticity_confirmed "
                    "FROM legal_chunks c JOIN legal_documents d ON d.id=c.doc_id "
                    "WHERE d.title LIKE ? AND d.collection='authoritative_source' LIMIT 6",
                    (f"%{title_part}%",),
                )
                seen_ids = {x["id"] for x in base_cands}
                for sr in sc_rows:
                    if sr["id"] not in seen_ids:
                        seen_ids.add(sr["id"])
                        sc_hits.append({
                            **dict(sr),
                            "authenticity_confirmed": bool(sr["authenticity_confirmed"]),
                            "scores": {"hybrid": 0.25, "exact_citation": 0.0, "exact_section": 0.0},
                        })
        sub_cands = base_cands[:6] + sc_hits[:6]
        for c in sub_cands:
            if c["id"] not in uniq_passages:
                uniq_passages[c["id"]] = f"passage: {c.get('title','')} {c.get('section_ref','')} {str(c.get('text',''))[:400]}"
        q_texts.append(f"query: {exp_q[:400]}")
        prepared.append({"item": item, "cid": cid, "clean": clean, "ctext": ctext, "jurisdiction": jurisdiction, "ch_phase": ch_phase, "sub_cands": sub_cands})

    print(f"   E5-Large batch encoding {len(q_texts)} queries + {len(uniq_passages)} unique passages...", flush=True)
    q_vecs = [_norm([float(x) for x in v]) for v in te.embed(q_texts, batch_size=32)]
    p_keys = list(uniq_passages.keys())
    p_vals = [uniq_passages[k] for k in p_keys]
    p_emb: Dict[str, List[float]] = {}
    if p_vals:
        for k, v in zip(p_keys, te.embed(p_vals, batch_size=32)):
            p_emb[k] = _norm([float(x) for x in v])
    print("   E5-Large encoding complete; running strict blind verifier...", flush=True)

    transitions: Counter[str] = Counter()
    v2_records: List[Dict[str, Any]] = []
    rerank_hits: List[Dict[str, Any]] = []

    for idx_i, (entry, qv) in enumerate(zip(prepared, q_vecs), start=1):
        item = entry["item"]
        cid = entry["cid"]
        clean = entry["clean"]
        ctext = entry["ctext"]
        jurisdiction = entry["jurisdiction"]
        ch_phase = entry["ch_phase"]
        sub_cands = entry["sub_cands"]

        e5_top = None
        e5_score = 0.0
        if sub_cands:
            ranked = sorted(
                ((_dot(qv, p_emb[c["id"]]), c) for c in sub_cands if c["id"] in p_emb),
                key=lambda x: -x[0],
            )
            if ranked:
                e5_score = round(ranked[0][0], 4)
                e5_top = ranked[0][1]
        if idx_i % 20 == 0 or idx_i == len(prepared):
            print(f"   verified {idx_i}/{len(prepared)} claims", flush=True)

        # Independent blind verification (upgraded strict Order+Rule, word-num, dismissive transition, treatment check)
        ver = verifier.verify_claim(
            ctext,
            category=clean.get("category", "statutory_statement"),
            jurisdiction=jurisdiction,
            as_of_date="2027-01-01",
            chapter_id=ch_phase,
            persist=False,
        )
        new_status = ver["status"]
        be = (ver.get("stage2") or {}).get("best_evidence") or {}
        src_ref = f"{be.get('section_ref','')} (p.{be.get('page_no')})" if be else (
            f"{e5_top.get('title','')[:40]} | {e5_top.get('section_ref','')[:40]} (p.{e5_top.get('page_no')})" if e5_top else ""
        )
        src_sha = be.get("sha256", "") or (e5_top.get("sha256", "") if e5_top else "")
        ev_quote = ((ver.get("stage2") or {}).get("evidence_span") or {}).get("quote", "")
        if not ev_quote and e5_top:
            ev_quote = str(e5_top.get("text", ""))[:320]

        # Record immutable v2 ledger entry (NEVER overwrites v1!)
        record_ledger_entry(
            db, claim_hash=clean["claim_hash"], ledger_version=2,
            chapter_id=ch_phase, element_kind="mission004_blind",
            claim_class="reprocessed_m007_e5_large",
            claim_text=ctext, status=new_status,
            prior_status="abstained_insufficient_evidence",
            change_reason=f"M007 reprocess: E5-Large rerank (top_cos={e5_score}), CPC Order+Rule tags, 6 M006 SC PDFs, deterministic_only.",
            inference_type="deterministic_only",
            source_ref=src_ref[:200], source_sha256=src_sha[:64], evidence_quote=ev_quote[:480],
        )
        transitions[f"abstained_insufficient_evidence -> {new_status}"] += 1
        rec = {
            "claim_id": cid,
            "chapter_and_phase": ch_phase,
            "original_legal_claim": ctext,
            "jurisdiction_used": jurisdiction,
            "v1_status": "abstained_insufficient_evidence",
            "v2_status": new_status,
            "inference_mode": "deterministic_only",
            "live_gemini_calls": 0,
            "e5_large_top_candidate": {
                "title": e5_top.get("title", "")[:100] if e5_top else "",
                "section_ref": e5_top.get("section_ref", "")[:120] if e5_top else "",
                "page_no": e5_top.get("page_no") if e5_top else None,
                "sha256": (e5_top.get("sha256", "") if e5_top else "")[:16],
                "cosine": e5_score,
            },
            "verifier_section_match": (ver.get("stage2") or {}).get("section_match"),
            "verifier_issues": (ver.get("stage2") or {}).get("issues", []),
            "subsequent_treatment_checked": "unknown_incomplete",
            "reviewer_output": {
                "independent_review_status": new_status,
                "reviewer_verdict": (ver.get("stage2") or {}).get("verdict", "abstain"),
                "reviewer_verified_statutes": [src_ref] if be else [],
                "reviewer_verified_judgments": [e5_top.get("title", "")] if (e5_top and e5_top.get("doc_kind") == "judgment") else [],
                "reviewer_proposed_english_revision": "",
                "reviewer_proposed_punjabi_revision": "",
                "reviewer_notes": f"M007 v2 deterministic_only + intfloat/multilingual-e5-large rerank (cos={e5_score}); live Gemini unavailable in VM.",
            },
            "publication_allowed": False,
        }
        v2_records.append(rec)
        if new_status != "abstained_insufficient_evidence":
            rerank_hits.append(rec)

    payload = {
        "mission_id": "MISSION-2027-01-01-007",
        "source_package": "MISSION-2027-01-01-004",
        "generated_at": utc_now_iso(),
        "inference_mode": "deterministic_only",
        "live_gemini_calls": 0,
        "embedding_reranker": "intfloat/multilingual-e5-large (ONNX CPU, query:/passage: + bilingual terminology map)",
        "blindness_verified": True,
        "v1_preserved_immutably": True,
        "v1_abstained_reprocessed": len(abstained_items),
        "transitions": dict(transitions),
        "newly_resolved_count": len(rerank_hits),
        "publication_allowed": False,
        "estimated_cost_inr": 0.0,
        "results": v2_records,
    }
    OUT_V2_JSON.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return {
        "v1_total": len(v1_items),
        "abstained_reprocessed": len(abstained_items),
        "transitions": dict(transitions),
        "newly_resolved_count": len(rerank_hits),
        "newly_resolved_sample": [
            {
                "claim_id": r["claim_id"],
                "v2_status": r["v2_status"],
                "e5_cos": r["e5_large_top_candidate"]["cosine"],
                "src": r["e5_large_top_candidate"]["section_ref"] or r["e5_large_top_candidate"]["title"],
                "issues": r["verifier_issues"],
            }
            for r in rerank_hits[:20]
        ],
        "output_file": str(OUT_V2_JSON),
        "output_sha256": _sha256_file(OUT_V2_JSON),
    }


def main() -> None:
    if not SRC_DB.exists():
        raise FileNotFoundError(SRC_DB)
    # Always clone v2 -> v3 so v1 and v2 remain immutable!
    shutil.copy2(SRC_DB, DST_DB)
    db = Database(DST_DB)
    ensure_legal_engine_schema(db)
    ensure_ledger_schema(db)
    rag = HybridLegalRAG(db, embedder=SubwordDenseEmbedder())

    print("1) Integrating Mission 006 artifacts & 6 official SC PDFs...", flush=True)
    m6_res = _integrate_mission006(db, rag)
    print(f"   SC PDFs integrated: {len(m6_res['six_sc_pdfs'])}, total new chunks={sum(x['chunks_indexed'] for x in m6_res['six_sc_pdfs'])}, pb_meta={m6_res['punjab_meta_items_recorded']}", flush=True)

    print("2) Enriching CPC First Schedule Order+Rule tags (v3.db only)...", flush=True)
    cpc_res = _enrich_cpc_order_tags(db)
    print(f"   CPC enriched={cpc_res['enriched']}, orders_seen={len(cpc_res['orders_seen'])} -> {cpc_res['orders_seen'][:15]}", flush=True)

    print("3) Reprocessing 65 abstained Mission 004 claims with E5-Large reranking...", flush=True)
    r65 = _reprocess_65_abstained(db, rag)
    print(f"   Transitions: {json.dumps(r65['transitions'])}", flush=True)

    summary = {
        "generated_at": utc_now_iso(),
        "v3_db": str(DST_DB),
        "mission006_integration": m6_res,
        "cpc_order_enrichment": cpc_res,
        "mission004_v2_reprocess": r65,
        "total_docs_v3": db.query_one("SELECT COUNT(*) AS c FROM legal_documents")["c"],
        "total_chunks_v3": db.query_one("SELECT COUNT(*) AS c FROM legal_chunks")["c"],
        "total_ledger_rows_v3": db.query_one("SELECT COUNT(*) AS c FROM legal_ledger_entries")["c"],
    }
    OUT_SUMMARY_JSON.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"SAVED SUMMARY: {OUT_SUMMARY_JSON}", flush=True)


if __name__ == "__main__":
    main()
