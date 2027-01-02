"""Sprint 04 Lane C: graph verification companion + benchmark improvement.

Strict Rs.0, offline, publication_allowed=False, Gate 0 OPEN, Level A 0.
Frozen Sprint03 eval (162) is NEVER used for tuning: variants are compared
on dev (36) only, the winner is chosen by a predeclared dev rule, and only
that winner is measured on the frozen eval, once. Sprint03 eval numbers are
read from data/benchmark160/results.json for comparison, not recomputed
per-variant.

Improvements (dev-tuned):
1. Gurmukhi<->Devanagari transliteration query expansion (Indic blocks are
   offset by 0x100) appended to the query for sparse BM25 and/or dense e5,
   so a Punjabi query can match Hindi-gloss corpus text and vice versa.
   General script conversion; no topic lexicon, nothing learned from eval.
2. Intent-gated cites-hop boost: when the query signals linked/next-
   provision intent (EN/PA/HI generic phrases), outgoing cites /
   cross_reference / saving neighbours of the anchor (exact-citation doc
   in the query, else hybrid top-1) are ranked immediately below the
   anchor. Fixes Sprint03 multi-hop expansion ranking (linked docs were
   seeded at 0.48, below all seeds) without disturbing other categories.

Authentic slice (eval v2): frozen eval queries are synthetic-topic queries
and do not map to authentic provision excerpts, so a small versioned v2
set is authored here over short register/Gazette/official excerpts
(labelled per doc). Author-constructed, human review 0; systems are the
dev-chosen winner only -- v2 is not tuned on.
"""
from __future__ import annotations

import json, resource, time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from lexagent.benchmark_sprint03 import (
    DATA, SparseBM25, dense_vectors, fabricated_citation, load_dataset, ndcg_at_k,
)
from lexagent.hybrid_v2.graph_rag_v2 import TemporalCitationGraphV2, run_graph_rag_pipeline
from lexagent.hybrid_v2.hybrid_retrieval_v2 import hybrid_fuse_and_rerank
from lexagent.legal_embeddings import cosine_similarity
from lexagent.legal_eval import recall_at_k, reciprocal_rank

REPO = Path(__file__).resolve().parent.parent
HOP_INTENT = ("linked", "subsequent provision", "also consider",
              "ਜੁੜੀ", "ਅਗਲੀ ਵਿਵਸਥਾ", "जुड़ा", "अगला प्रावधान",
              "linked provision", "ਜੁੜਿਆ", "जुड़ी")
HOP_RELATIONS = {"cites", "cross_reference", "saving"}
# variant -> (transliterate for sparse, transliterate for dense, hop boost)
VARIANTS: Dict[str, Tuple[bool, bool, bool]] = {
    "baseline_sprint03": (False, False, False),
    "translit_sparse": (True, False, False),
    "translit_sparse_dense": (True, True, False),
    "hop_only": (False, False, True),
    "translit_sparse_dense_hop": (True, True, True),
}


def transliterate_indic(text: str) -> str:
    """Gurmukhi (U+0A00-0A7F) <-> Devanagari (U+0900-097F), offset 0x100."""
    out = []
    for ch in text or "":
        o = ord(ch)
        if 0x0A00 <= o <= 0x0A7F:
            out.append(chr(o - 0x100))
        elif 0x0900 <= o <= 0x097F:
            out.append(chr(o + 0x100))
        else:
            out.append(ch)
    return "".join(out)


def expand_query(query: str) -> str:
    t = transliterate_indic(query)
    return query if t == query else f"{query} {t}"


def hop_intent(query: str) -> bool:
    q = (query or "").lower()
    return any(p in q for p in HOP_INTENT)


def apply_hop_boost(ranked, anchor_id, neighbour_ids):
    """Move neighbours to immediately below the anchor, preserving order."""
    ids = [c for c, _ in ranked]
    if not anchor_id or anchor_id not in ids or not neighbour_ids:
        return ranked
    apos = ids.index(anchor_id)
    nbrs = list(dict.fromkeys(n for n in neighbour_ids if n in ids and n != anchor_id))
    rest = [x for x in ranked if x[0] not in nbrs]
    rpos = [c for c, _ in rest].index(anchor_id)
    boosted = [(n, round(rest[rpos][1] - 0.001 * (i + 1), 6)) for i, n in enumerate(nbrs)]
    return rest[:rpos + 1] + boosted + rest[rpos + 1:]


# ---------------- authentic corpus slice + eval v2 ----------------
def _adoc(id_, citation, text, label, source):
    return {"id": id_, "citation": citation, "section_ref": citation, "text": text,
            "label": label, "source": source, "court_rank": 90,
            "effective_date": "", "collection": "authoritative_source",
            "publication_allowed": False}


AUTHENTIC_DOCS = [
    _adoc("auth_cpc_148a", "CPC s.148A",
          "148A. Right to lodge a caveat. Where an application is expected to be made in a suit or proceeding, any person claiming a right to appear before the Court may lodge a caveat. Such caveat shall not remain in force after the expiry of ninety days from the date on which it was lodged unless the application has been made before expiry.",
          "register_excerpt_pending", "G0-DOC-001 India Code (excerpt secondary-corroborated)"),
    _adoc("auth_reg_17", "Registration Act s.17(1A)",
          "17(1A) The documents containing contracts to transfer for consideration any immovable property for the purpose of section 53A of the Transfer of Property Act, 1882 shall be registered if executed on or after the commencement of the Registration and Other Related Laws (Amendment) Act, 2001.",
          "register_excerpt_official_primary", "G0-DOC-002 India Code PDF ss.17/49"),
    _adoc("auth_reg_49", "Registration Act s.49 proviso",
          "49. Effect of non-registration: no document required by section 17 or by the Transfer of Property Act to be registered shall affect immovable property or be received as evidence unless registered. Provided that an unregistered document may be received as evidence of a contract in a suit for specific performance under Chapter II of the Specific Relief Act, or as evidence of any collateral transaction.",
          "register_excerpt_official_primary", "G0-DOC-002 India Code PDF ss.17/49"),
    _adoc("auth_tpa_53a", "TPA s.53A",
          "53A. Part performance. Where any person contracts to transfer for consideration any immoveable property by writing signed by him, and the transferee has in part performance taken possession of the property, or being already in possession continues in possession and has done some act in furtherance of the contract.",
          "register_excerpt_official_primary", "G0-DOC-003 India Code s.53A snippet"),
    _adoc("auth_bsa_63", "BSA s.63",
          "63. Admissibility of electronic records. Information contained in an electronic record printed on paper or stored in optical or magnetic media or semiconductor memory, produced by a computer or communication device, shall be deemed to be also a document if the conditions in this section are satisfied, and a certificate shall be submitted along with the electronic record.",
          "register_excerpt_pending", "G0-DOC-004 BSA ss.63/170 (official PDF not read)"),
    _adoc("auth_bsa_170", "BSA s.170",
          "170. Repeal and savings. The Indian Evidence Act, 1872 is hereby repealed. If immediately before commencement any application, trial, inquiry, investigation, proceeding or appeal is pending, it shall be dealt with under the Indian Evidence Act, 1872 as if this Adhiniyam had not come into force.",
          "register_excerpt_pending", "G0-DOC-004 BSA ss.63/170 (official PDF not read)"),
    _adoc("auth_const_141", "Constitution Art.141",
          "141. Law declared by Supreme Court to be binding on all courts. The law declared by the Supreme Court shall be binding on all courts within the territory of India.",
          "official_primary_sprint04", "Legislative Dept Constitution ed. as on 10-9-2026 p.65"),
    _adoc("auth_const_227", "Constitution Art.227",
          "227. Power of superintendence over all courts by the High Court. Every High Court shall have superintendence over all courts and tribunals throughout the territories in relation to which it exercises jurisdiction. Nothing in this article confers superintendence over any court or tribunal constituted under law relating to the Armed Forces.",
          "official_primary_sprint04", "P&H High Court jurisdiction page reproducing Art.227"),
    _adoc("auth_lim_5", "Limitation Act s.5",
          "5. Extension of prescribed period in certain cases. Any appeal or application, other than under Order XXI of the Code of Civil Procedure, may be admitted after the prescribed period if the appellant or applicant satisfies the court that he had sufficient cause for not preferring it within such period.",
          "register_excerpt_pending", "G0-DOC-006 Limitation Act s.5"),
    _adoc("auth_copyright_52", "Copyright Act s.52(1)(q)",
          "52(1)(q) reproduction or publication of any matter published in any Official Gazette except an Act of a Legislature; any Act of a Legislature subject to the condition that such Act is reproduced or published together with any commentary thereon or any other original matter; any judgement or order of a court unless prohibited.",
          "register_excerpt_pending", "G0-DOC-007 Copyright Act s.52(1)(q),(r)"),
    _adoc("auth_rbd_13", "RBD Act s.13(3)/(3A)",
          "13(3) Any birth or death of which delayed information is given to the Registrar after one year but within two years shall be registered only on an order of a District Magistrate or Sub-Divisional Magistrate or Executive Magistrate authorised by the District Magistrate, after verifying correctness and on payment of prescribed fee. (3A) After two years, only on an order of a Judicial Magistrate of the first class.",
          "official_primary_sprint04", "e-Gazette Act 12 of 2026 CG-DL-E-06082026-275249 s.2"),
    _adoc("auth_comm_sched", "Commercial Courts Act Schedule",
          "Schedule (see section 16): amendment of CPC section 26 proviso affidavit in form under Order VI Rule 15A; substitution of CPC section 35 costs in relation to any commercial dispute, court discretion whether costs payable, quantum and when paid.",
          "register_excerpt_official_primary", "G0-DOC-010 Commercial Courts Schedule"),
    _adoc("auth_punjab_courts", "Punjab Courts Act 1918",
          "The Punjab Courts Act, 1918 determines the jurisdiction of the civil courts subordinate to the High Court. The Act has been amended from time to time by Punjab and Haryana. Civil judges in Punjab, Haryana and Chandigarh have unlimited pecuniary jurisdiction.",
          "official_court_note_sprint04", "P&H High Court jurisdiction page, Subordinate Civil Courts"),
]
# verified Sprint04 edges mapped to authentic doc citations (candidate edges excluded)
AUTHENTIC_EDGES = [
    {"from_ref": "Registration Act s.17(1A)", "to_ref": "TPA s.53A", "relation": "cross_reference", "edge_id": "G0-GRAPH-001"},
    {"from_ref": "Constitution Art.227", "to_ref": "Punjab Courts Act 1918", "relation": "court_hierarchy", "edge_id": "G0-GRAPH-011+012-combined-retrieval-only"},
]
# NOTE: Art.227->Punjab Courts Act combines two separately verified edges
# (011 superintendence; 012 jurisdiction note) for retrieval expansion only;
# it is not itself a primary-stated legal relation. Candidate edges
# (004/005/008/014) are excluded from the authentic graph.

def _q(id_, lang, cat, query, rel):
    return {"id": id_, "split": "authentic_v2", "lang": lang, "category": cat,
            "query": query, "relevance": rel, "expected_behavior": "answer",
            "provenance": "author_constructed_sprint04_v2", "human_reviewed": False,
            "publication_allowed": False}


AUTHENTIC_QUERIES = [
    _q("av2_en_01", "en", "exact", "How long does a caveat remain in force under CPC s.148A, ninety days?", {"auth_cpc_148a": 2}),
    _q("av2_en_02", "en", "multi_hop", "Starting from Registration Act s.17(1A) on contracts to transfer immovable property, what is the linked provision on part performance the court must also consider?", {"auth_reg_17": 2, "auth_tpa_53a": 1}),
    _q("av2_en_03", "en", "exact", "Delayed birth registration after two years needs order of which magistrate?", {"auth_rbd_13": 2}),
    _q("av2_en_04", "en", "exact", "Law declared by the Supreme Court binding on all courts which Article?", {"auth_const_141": 2}),
    _q("av2_en_05", "en", "exact", "Electronic record certificate admissibility computer output which BSA section?", {"auth_bsa_63": 2}),
    _q("av2_en_06", "en", "exact", "Condonation of delay sufficient cause appeal admitted after prescribed period limitation", {"auth_lim_5": 2}),
    _q("av2_en_07", "en", "multi_hop", "Starting from Constitution Art.227 superintendence over subordinate courts, what is the linked provision determining jurisdiction of Punjab civil courts?", {"auth_const_227": 2, "auth_punjab_courts": 1}),
    _q("av2_en_08", "en", "exact", "Reproduction of an Act of a Legislature together with commentary copyright exception", {"auth_copyright_52": 2}),
    _q("av2_pa_01", "pa", "cross_lingual", "ਕੈਵੀਏਟ ਕਿੰਨੇ ਦਿਨਾਂ ਤੱਕ ਲਾਗੂ ਰਹਿੰਦਾ ਹੈ ਨੱਬੇ ਦਿਨ ਅਦਾਲਤ", {"auth_cpc_148a": 2}),
    _q("av2_pa_02", "pa", "cross_lingual", "ਦੇਰੀ ਨਾਲ ਜਨਮ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦੋ ਸਾਲ ਤੋਂ ਬਾਅਦ ਮੈਜਿਸਟ੍ਰੇਟ ਹੁਕਮ", {"auth_rbd_13": 2}),
    _q("av2_pa_03", "pa", "cross_lingual", "ਸੁਪਰੀਮ ਕੋਰਟ ਦਾ ਐਲਾਨਿਆ ਕਾਨੂੰਨ ਸਾਰੀਆਂ ਅਦਾਲਤਾਂ ਤੇ ਬੰਧਨਕਾਰੀ", {"auth_const_141": 2}),
    _q("av2_pa_04", "pa", "cross_lingual", "ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਸਰਟੀਫਿਕੇਟ ਸਵੀਕਾਰਤਾ ਕੰਪਿਊਟਰ", {"auth_bsa_63": 2}),
    _q("av2_pa_05", "pa", "cross_lingual", "ਅਪੀਲ ਦੇਰੀ ਮਾਫੀ ਕਾਫੀ ਕਾਰਨ ਮਿਆਦ", {"auth_lim_5": 2}),
    _q("av2_pa_06", "pa", "multi_hop", "Registration Act s.17(1A) ਤੋਂ ਸ਼ੁਰੂ ਕਰਕੇ ਜੁੜੀ ਅਗਲੀ ਵਿਵਸਥਾ ਕਿਹੜੀ ਹੈ ਜਾਇਦਾਦ ਇਕਰਾਰਨਾਮਾ", {"auth_reg_17": 2, "auth_tpa_53a": 1}),
    _q("av2_pa_07", "pa", "cross_lingual", "ਹਾਈ ਕੋਰਟ ਦੀ ਨਿਗਰਾਨੀ ਅਧੀਨ ਅਦਾਲਤਾਂ ਉੱਤੇ", {"auth_const_227": 2}),
    _q("av2_pa_08", "pa", "cross_lingual", "ਗੈਰ-ਰਜਿਸਟਰਡ ਦਸਤਾਵੇਜ਼ ਖਾਸ ਪੂਰਤੀ ਮੁਕੱਦਮੇ ਵਿੱਚ ਸਬੂਤ", {"auth_reg_49": 2}),
    _q("av2_hi_01", "hi", "cross_lingual", "कैविएट कितने दिनों तक लागू रहता है नब्बे दिन न्यायालय", {"auth_cpc_148a": 2}),
    _q("av2_hi_02", "hi", "cross_lingual", "विलंबित जन्म पंजीकरण दो वर्ष के बाद मजिस्ट्रेट आदेश", {"auth_rbd_13": 2}),
    _q("av2_hi_03", "hi", "cross_lingual", "उच्चतम न्यायालय द्वारा घोषित विधि सभी न्यायालयों पर बाध्यकारी", {"auth_const_141": 2}),
    _q("av2_hi_04", "hi", "cross_lingual", "इलेक्ट्रॉनिक रिकॉर्ड प्रमाणपत्र ग्राह्यता कंप्यूटर", {"auth_bsa_63": 2}),
    _q("av2_hi_05", "hi", "cross_lingual", "अपील विलंब क्षमा पर्याप्त कारण परिसीमा", {"auth_lim_5": 2}),
    _q("av2_hi_06", "hi", "multi_hop", "Registration Act s.17(1A) से शुरू करके जुड़ा अगला प्रावधान कौन सा है संपत्ति संविदा", {"auth_reg_17": 2, "auth_tpa_53a": 1}),
    _q("av2_hi_07", "hi", "cross_lingual", "उच्च न्यायालय का अधीक्षण अधीनस्थ न्यायालयों पर", {"auth_const_227": 2}),
    _q("av2_hi_08", "hi", "cross_lingual", "वाणिज्यिक विवाद में लागत CPC धारा 35 प्रतिस्थापन", {"auth_comm_sched": 2}),
]


# ---------------- runner ----------------
class _Engine:
    def __init__(self, docs, edges, doc_vecs):
        self.docs, self.edges, self.doc_vecs = docs, edges, doc_vecs
        self.by_id = {d["id"]: d for d in docs}
        self.by_ref: Dict[str, List[Dict]] = defaultdict(list)
        for d in docs:
            for ref in (d["citation"], d["section_ref"]):
                if ref:
                    self.by_ref[ref].append(d)
        self.sparse = SparseBM25(docs)
        self.graph = TemporalCitationGraphV2()
        for i, e in enumerate(edges):
            # TemporalCitationGraphV2 schema only allows LEGAL_RELATIONS;
            # candidate relation names are mapped for retrieval only, the
            # original relation stays in AUTHENTIC_EDGES / graph_sprint04.json.
            rel = {"cross_reference": "cites", "saving": "cites",
                   "court_hierarchy": "applies_to_chapter"}.get(e["relation"], e["relation"])
            self.graph.add_edge(edge_id=e.get("edge_id", f"e{i}"), from_ref=e["from_ref"],
                                to_ref=e["to_ref"], relation=rel,
                                court_level="SC_DIVISION_BENCH",
                                valid_from=e.get("valid_from", ""),
                                evidence_chunk_id=e.get("evidence_chunk_id", ""),
                                verified_by="sprint04_labelled")

    def rankings(self, q, variant, q_vec, q_vec_expanded):
        tr_sparse, tr_dense, hop = VARIANTS[variant]
        eq = expand_query(q["query"]) if tr_sparse else q["query"]
        sp = self.sparse.rank(eq)
        vec = q_vec_expanded if tr_dense else q_vec
        dn = sorted(((d["id"], round(cosine_similarity(vec, v), 6))
                     for d, v in zip(self.docs, self.doc_vecs)),
                    key=lambda x: (-x[1], x[0]))[:50]
        exact = [(d["id"], 1.0) for d in self.docs
                 if d["citation"] and d["citation"].lower() in q["query"].lower()]
        fused = hybrid_fuse_and_rerank(query=eq, bm25_ranking=sp, dense_ranking=dn,
                                       exact_ranking=exact,
                                       chunk_lookup=lambda c: self.by_id.get(c), limit=50)
        hy = [(r["chunk_id"], r["rerank_score"]) for r in fused]
        seeds = [dict(self.by_id[c], id=c) for c, _ in hy[:10]]
        base = {c: round(0.95 - 0.04 * i, 4) for i, (c, _) in enumerate(hy[:10])}
        pipe = run_graph_rag_pipeline(
            graph=self.graph, seed_chunks=seeds,
            chunk_by_ref_fn=lambda ref: [dict(d) for d in self.by_ref.get(ref, [])],
            base_scores=base, as_of_date="2027-01-02")
        gr = [(r["id"], r["graph_adjusted_score"]) for r in pipe["ranked_evidence"]]
        seen = {c for c, _ in gr}
        gr += [(c, s - 1.0) for c, s in hy if c not in seen]
        if hop and hop_intent(q["query"]):
            anchor = exact[0][0] if exact else (hy[0][0] if hy else None)
            if anchor:
                aref = self.by_id[anchor]["citation"]
                nbrs = [d["id"] for e in self.edges
                        if e["relation"] in HOP_RELATIONS and e["from_ref"] == aref
                        for d in self.by_ref.get(e["to_ref"], [])]
                gr = apply_hop_boost(gr, anchor, nbrs)
        return {"hybrid": hy, "hybrid_graph": gr}


def evaluate(queries, cache, corpus_cites):
    out = {}
    for s in ("hybrid", "hybrid_graph"):
        ans = [q for q in queries if q["relevance"]]
        def mean(vals): return round(sum(vals) / len(vals), 4) if vals else 0.0
        ids = {q["id"]: [c for c, _ in cache[q["id"]][s]] for q in queries}
        m = {f"recall@{k}": mean([recall_at_k(ids[q["id"]], list(q["relevance"]), k) for q in ans])
             for k in (1, 5, 10)}
        m["mrr"] = mean([reciprocal_rank(ids[q["id"]], list(q["relevance"])) for q in ans])
        m["ndcg@10"] = mean([ndcg_at_k(ids[q["id"]], q["relevance"]) for q in ans])
        fab = [q for q in queries if q["category"] == "fabricated_citation"]
        if fab:
            m["fabricated_rejection"] = mean(
                [1.0 if fabricated_citation(q["query"], corpus_cites) else 0.0 for q in fab])
        m["answerable_queries"] = len(ans)
        for lang in ("en", "pa", "hi"):
            sub = [q for q in ans if q["lang"] == lang]
            if sub:
                m[f"recall@1_{lang}"] = mean([recall_at_k(ids[q["id"]], list(q["relevance"]), 1) for q in sub])
                m[f"mrr_{lang}"] = mean([reciprocal_rank(ids[q["id"]], list(q["relevance"])) for q in sub])
        for cat in sorted({q["category"] for q in ans}):
            sub = [q for q in ans if q["category"] == cat]
            m[f"recall@5_{cat}"] = mean([recall_at_k(ids[q["id"]], list(q["relevance"]), 5) for q in sub])
            m[f"recall@1_{cat}"] = mean([recall_at_k(ids[q["id"]], list(q["relevance"]), 1) for q in sub])
        out[s] = m
    return out


def dev_score(metrics) -> float:
    """Predeclared dev selection rule: mean of hybrid_graph R@1, R@5, MRR."""
    g = metrics["hybrid_graph"]
    return round((g["recall@1"] + g["recall@5"] + g["mrr"]) / 3, 6)


def run(write_results: bool = True) -> Dict[str, Any]:
    t0 = time.time()
    docs, eval_q, dev_q, edges, manifest = load_dataset()  # hash-verifies frozen data
    sprint03 = json.loads((DATA / "results.json").read_text(encoding="utf-8"))
    auth_docs, auth_q = AUTHENTIC_DOCS, AUTHENTIC_QUERIES
    # One genuine e5 child call: frozen corpus+dev+eval, authentic corpus+queries,
    # each query also in transliteration-expanded form.
    groups = [(docs, dev_q + eval_q), (auth_docs, auth_q)]
    texts, kinds = [], []
    for ds, qs in groups:
        texts += [f"{d['citation']} {d['section_ref']} {d['text']}" for d in ds]
        kinds += ["passage"] * len(ds)
        texts += [q["query"] for q in qs] + [expand_query(q["query"]) for q in qs]
        kinds += ["query"] * (2 * len(qs))
    vecs, dense_info = dense_vectors(texts, kinds)
    # slice vectors back out
    pos, sliced = 0, []
    for ds, qs in groups:
        dv = vecs[pos:pos + len(ds)]; pos += len(ds)
        qv = {q["id"]: vecs[pos + i] for i, q in enumerate(qs)}; pos += len(qs)
        qve = {q["id"]: vecs[pos + i] for i, q in enumerate(qs)}; pos += len(qs)
        sliced.append((dv, qv, qve))
    (doc_vecs, q_vec, q_vec_e), (auth_vecs, auth_qv, auth_qve) = sliced
    corpus_cites = {d["citation"].strip().lower() for d in docs if d["citation"]}
    auth_cites = {d["citation"].strip().lower() for d in auth_docs if d["citation"]}

    engine = _Engine(docs, edges, doc_vecs)
    # DEV ONLY variant comparison
    dev_variants = {}
    for variant in VARIANTS:
        cache = {q["id"]: engine.rankings(q, variant, q_vec[q["id"]], q_vec_e[q["id"]])
                 for q in dev_q}
        dev_variants[variant] = evaluate(dev_q, cache, corpus_cites)
    chosen = max(VARIANTS, key=lambda v: (dev_score(dev_variants[v]),
                                          -list(VARIANTS).index(v)))
    # Frozen eval: chosen variant only, once.
    eval_cache = {q["id"]: engine.rankings(q, chosen, q_vec[q["id"]], q_vec_e[q["id"]])
                  for q in eval_q}
    eval_metrics = evaluate(eval_q, eval_cache, corpus_cites)
    # Authentic v2: chosen variant only.
    auth_engine = _Engine(auth_docs, AUTHENTIC_EDGES, auth_vecs)
    auth_cache = {q["id"]: auth_engine.rankings(q, chosen, auth_qv[q["id"]], auth_qve[q["id"]])
                  for q in auth_q}
    auth_metrics = evaluate(auth_q, auth_cache, auth_cites)

    s03 = sprint03["eval"]
    results = {
        "benchmark": "lexagent_sprint04_graph_benchmark",
        "publication_allowed": False, "gate0_status": "OPEN", "level_a_count": 0,
        "human_review": "0/162 frozen eval; 0/24 authentic v2",
        "frozen_manifest_sha256": manifest["sha256"],
        "dense": dense_info,
        "dev_selection": {
            "rule": "max mean(hybrid_graph R@1,R@5,MRR) on dev 36 (answerable 30); tie-break simpler variant",
            "scores": {v: dev_score(dev_variants[v]) for v in VARIANTS},
            "chosen_variant": chosen,
            "variants_dev_metrics": dev_variants,
            "eval_used_for_tuning": False,
        },
        "frozen_eval_162_chosen_variant_only": eval_metrics,
        "sprint03_eval_for_comparison": {s: s03[s] for s in ("hybrid", "hybrid_graph")},
        "delta_vs_sprint03": {
            s: {k: round(eval_metrics[s][k] - s03[s][k], 4)
                for k in ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10")}
            for s in ("hybrid", "hybrid_graph")},
        "authentic_v2": {
            "corpus_docs": len(auth_docs),
            "corpus_labels": dict(Counter(d["label"] for d in auth_docs)),
            "queries": len(auth_q),
            "per_language": dict(Counter(q["lang"] for q in auth_q)),
            "per_category": dict(Counter(q["category"] for q in auth_q)),
            "provenance": "short register/Gazette/official excerpts, labelled per doc; "
                          "author-constructed queries; frozen eval queries do not map "
                          "to authentic provisions, hence versioned v2; not tuned on",
            "metrics_chosen_variant": auth_metrics,
            "docs": [{k: d[k] for k in ("id", "citation", "label", "source")} for d in auth_docs],
            "edges": AUTHENTIC_EDGES,
            "per_query_top5": {q["id"]: {s: [c for c, _ in auth_cache[q["id"]][s][:5]]
                                         for s in ("hybrid", "hybrid_graph")} for q in auth_q},
        },
        "runtime_s": round(time.time() - t0, 2),
        "peak_rss_mb_parent": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
    }
    if write_results:
        (DATA / "sprint04_results.json").write_text(
            json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return results


if __name__ == "__main__":
    r = run()
    print(json.dumps({k: r[k] for k in ("dense", "dev_selection", "frozen_eval_162_chosen_variant_only",
                                        "delta_vs_sprint03", "runtime_s", "peak_rss_mb_parent")},
                     indent=2, ensure_ascii=False))
    print(json.dumps(r["authentic_v2"]["metrics_chosen_variant"], indent=2, ensure_ascii=False))
