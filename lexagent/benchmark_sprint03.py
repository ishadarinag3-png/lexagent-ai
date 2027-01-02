"""Sprint 03 held-out benchmark: >=160 PA/HI/EN queries, 4 retrieval systems.

Strict ₹0, offline, publication_allowed=False. Corpus = existing Sprint01
fixture + Sprint02 ZIP held-out corpus (labelled per doc real/synthetic)
+ labelled synthetic topic docs. Only Constitution Art.14/21 chunks are
real public legal text; everything else is synthetic paraphrase and must
never be cited as law. Dev (36) is separate from frozen eval (162);
thresholds are calibrated on dev only. Human review: 0/162 (honest).

Systems: Sparse BM25 (hybrid_v2 normalisation/tokenisation), Dense
(e5-small ONNX INT8 genuine via Sprint02 embed venv + onnxruntime,
batch-1; else subword labelled non-neural), Hybrid (RRF via hybrid_v2
hybrid_fuse_and_rerank), Hybrid+GraphRAG (hybrid_v2 run_graph_rag_pipeline
over TemporalCitationGraphV2). A citation-existence guard (fabricated
citation not in corpus -> abstain) applies equally to all systems.
"""
from __future__ import annotations

import hashlib, json, math, os, re, resource, subprocess, sys, time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from lexagent.hybrid_v2.graph_rag_v2 import TemporalCitationGraphV2, run_graph_rag_pipeline
from lexagent.hybrid_v2.hybrid_retrieval_v2 import hybrid_fuse_and_rerank, normalize_legal_unicode, tokenize_legal_terms
from lexagent.legal_embeddings import SubwordDenseEmbedder, cosine_similarity
from lexagent.legal_eval import recall_at_k, reciprocal_rank

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data" / "benchmark160"
EMBED_PY = Path.home() / "workspace/projects/lexagent-embed-venv/bin/python"
EMBED_CACHE = Path.home() / "workspace/projects/lexagent-embed-cache"
CATEGORIES = {"exact_citation": 8, "cross_lingual": 8, "multi_hop": 8,
              "negation_numeric": 10, "fabricated_citation": 7,
              "outdated": 7, "conflicting": 6}  # per language; total 54

# key, citation, EN phrase, PA phrase, HI phrase, days, provenance
TOPICS: List[Tuple[str, str, str, str, str, int, str]] = [
 ("caveat", "[SYN-S03-CAVEAT]", "caveat notice before interim order in civil suit", "ਦੀਵਾਨੀ ਮੁਕੱਦਮੇ ਵਿੱਚ ਅੰਤਰਿਮ ਹੁਕਮ ਤੋਂ ਪਹਿਲਾਂ ਕੈਵੀਏਟ ਨੋਟਿਸ", "दीवानी वाद में अंतरिम आदेश से पहले कैविएट नोटिस", 90, "manuscript-topic"),
 ("injunction", "[SYN-S03-INJUNCTION]", "temporary injunction prima facie case balance of convenience irreparable injury", "ਅਸਥਾਈ ਰੋਕ ਹੁਕਮ ਪਹਿਲੀ ਨਜ਼ਰ ਕੇਸ ਸਹੂਲਤ ਦਾ ਸੰਤੁਲਨ", "अस्थायी निषेधाज्ञा प्रथम दृष्टया मामला सुविधा संतुलन", 30, "manuscript-topic"),
 ("specific_performance", "[SYN-S03-SPECPERF]", "specific performance of contract readiness and willingness", "ਇਕਰਾਰਨਾਮੇ ਦੀ ਖਾਸ ਪੂਰਤੀ ਤਿਆਰੀ ਅਤੇ ਇੱਛਾ", "संविदा का विनिर्दिष्ट पालन तत्परता और इच्छा", 3, "manuscript-topic"),
 ("res_judicata2", "[SYN-S03-RESJUD]", "res judicata former suit same parties finally decided", "ਰੈਸ ਜੁਡੀਕਾਟਾ ਪਿਛਲਾ ਮੁਕੱਦਮਾ ਉਹੀ ਧਿਰਾਂ ਅੰਤਿਮ ਫੈਸਲਾ", "पूर्व न्याय पूर्व वाद वही पक्षकार अंतिम निर्णय", 0, "manuscript-topic"),
 ("plaint_rejection", "[SYN-S03-PLAINT]", "rejection of plaint barred by law no cause of action", "ਦਾਅਵਾ ਅਰਜ਼ੀ ਰੱਦ ਕਾਨੂੰਨ ਦੁਆਰਾ ਰੋਕਿਆ ਕਾਰਨ ਨਹੀਂ", "वादपत्र अस्वीकृति विधि द्वारा वर्जित वाद हेतुक नहीं", 0, "ZIP-heldout"),
 ("execution", "[SYN-S03-EXECUTION]", "execution of decree attachment of property judgment debtor", "ਡਿਕਰੀ ਦੀ ਅਮਲਦਾਰੀ ਜਾਇਦਾਦ ਕੁਰਕੀ ਫੈਸਲਾ ਕਰਜ਼ਦਾਰ", "डिक्री निष्पादन संपत्ति कुर्की निर्णीत ऋणी", 12, "manuscript-topic"),
 ("appeal_limitation", "[SYN-S03-APPEAL]", "appeal limitation condonation of delay sufficient cause", "ਅਪੀਲ ਮਿਆਦ ਦੇਰੀ ਮਾਫੀ ਕਾਫੀ ਕਾਰਨ", "अपील परिसीमा विलंब क्षमा पर्याप्त कारण", 90, "manuscript-topic"),
 ("revision", "[SYN-S03-REVISION]", "revision jurisdictional error material irregularity", "ਰਿਵੀਜ਼ਨ ਅਧਿਕਾਰ ਖੇਤਰ ਗਲਤੀ ਮਹੱਤਵਪੂਰਨ ਬੇਨਿਯਮੀ", "पुनरीक्षण क्षेत्राधिकार त्रुटि तात्विक अनियमितता", 90, "manuscript-topic"),
 ("review", "[SYN-S03-REVIEW]", "review error apparent on face of record new evidence", "ਰਿਵਿਊ ਰਿਕਾਰਡ ਦੇ ਚਿਹਰੇ ਤੇ ਸਪੱਸ਼ਟ ਗਲਤੀ ਨਵਾਂ ਸਬੂਤ", "पुनर्विलोकन अभिलेख पर स्पष्ट त्रुटि नया साक्ष्य", 30, "manuscript-topic"),
 ("arbitration", "[SYN-S03-ARBITRATION]", "arbitration agreement interim relief arbitral tribunal", "ਸਾਲਸੀ ਸਮਝੌਤਾ ਅੰਤਰਿਮ ਰਾਹਤ ਸਾਲਸੀ ਟ੍ਰਿਬਿਊਨਲ", "मध्यस्थता करार अंतरिम राहत माध्यस्थम अधिकरण", 0, "manuscript-topic"),
 ("maintenance", "[SYN-S03-MAINTENANCE]", "maintenance wife children unable to maintain herself", "ਪਤਨੀ ਬੱਚਿਆਂ ਦਾ ਗੁਜ਼ਾਰਾ ਭੱਤਾ ਆਪਣਾ ਪਾਲਣ ਅਸਮਰੱਥ", "पत्नी बच्चों का भरण पोषण स्वयं निर्वाह असमर्थ", 60, "manuscript-topic"),
 ("registration", "[SYN-S03-REGISTRATION]", "registration of sale deed immovable property registrar", "ਜਾਇਦਾਦ ਵੇਚ ਦਸਤਾਵੇਜ਼ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਰਜਿਸਟਰਾਰ", "अचल संपत्ति विक्रय विलेख पंजीकरण रजिस्ट्रार", 4, "manuscript-topic"),
 ("mutation", "[SYN-S03-MUTATION]", "mutation of land revenue record inheritance entry", "ਜ਼ਮੀਨ ਮਾਲ ਰਿਕਾਰਡ ਇੰਤਕਾਲ ਵਿਰਾਸਤ ਦਰਜ", "भूमि राजस्व अभिलेख नामांतरण विरासत प्रविष्टि", 30, "manuscript-topic"),
 ("birth_registration", "[SYN-S03-BIRTHREG]", "delayed birth registration magistrate order registrar", "ਦੇਰੀ ਨਾਲ ਜਨਮ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਮੈਜਿਸਟ੍ਰੇਟ ਹੁਕਮ ਰਜਿਸਟਰਾਰ", "विलंबित जन्म पंजीकरण मजिस्ट्रेट आदेश रजिस्ट्रार", 2, "manuscript-topic"),
 ("court_fees", "[SYN-S03-COURTFEE]", "court fee ad valorem plaint valuation deficiency", "ਅਦਾਲਤੀ ਫੀਸ ਮੁੱਲ ਅਨੁਸਾਰ ਦਾਅਵਾ ਮੁੱਲਾਂਕਣ ਕਮੀ", "न्यायालय शुल्क मूल्यानुसार वाद मूल्यांकन कमी", 0, "manuscript-topic"),
 ("stamp_duty", "[SYN-S03-STAMP]", "stamp duty insufficiently stamped instrument impounding", "ਸਟੈਂਪ ਡਿਊਟੀ ਘੱਟ ਸਟੈਂਪ ਦਸਤਾਵੇਜ਼ ਜ਼ਬਤੀ", "स्टाम्प शुल्क अपर्याप्त स्टाम्प लिखत जब्ती", 0, "manuscript-topic"),
 ("consumer", "[SYN-S03-CONSUMER]", "consumer complaint deficiency in service unfair trade", "ਉਪਭੋਗਤਾ ਸ਼ਿਕਾਇਤ ਸੇਵਾ ਵਿੱਚ ਕਮੀ ਅਣਉਚਿਤ ਵਪਾਰ", "उपभोक्ता शिकायत सेवा में कमी अनुचित व्यापार", 2, "manuscript-topic"),
 ("rent_eviction", "[SYN-S03-RENT]", "eviction tenant bona fide requirement rent controller", "ਕਿਰਾਏਦਾਰ ਬੇਦਖਲੀ ਸੱਚੀ ਲੋੜ ਕਿਰਾਇਆ ਕੰਟਰੋਲਰ", "किराएदार बेदखली सद्भावपूर्ण आवश्यकता किराया नियंत्रक", 0, "manuscript-topic"),
 ("anticipatory_bail", "[SYN-S03-ANTIBAIL]", "anticipatory bail apprehending arrest sessions court", "ਅਗਾਊਂ ਜ਼ਮਾਨਤ ਗ੍ਰਿਫਤਾਰੀ ਦਾ ਡਰ ਸੈਸ਼ਨ ਅਦਾਲਤ", "अग्रिम जमानत गिरफ्तारी की आशंका सत्र न्यायालय", 0, "ZIP-heldout"),
 ("regular_bail", "[SYN-S03-BAIL]", "regular bail gravity accusation fleeing justice antecedents", "ਨਿਯਮਤ ਜ਼ਮਾਨਤ ਦੋਸ਼ ਗੰਭੀਰਤਾ ਫਰਾਰ ਸੰਭਾਵਨਾ ਪਿਛੋਕੜ", "नियमित जमानत आरोप गंभीरता फरार संभावना पूर्ववृत्त", 0, "ZIP-heldout"),
 ("fir", "[SYN-S03-FIR]", "first information report cognizable offence informant copy", "ਪਹਿਲੀ ਸੂਚਨਾ ਰਿਪੋਰਟ ਸੰਗਿਆਨਯੋਗ ਅਪਰਾਧ ਸੂਚਨਾਕਾਰ ਕਾਪੀ", "प्रथम सूचना रिपोर्ट संज्ञेय अपराध सूचनाकर्ता प्रति", 3, "ZIP-heldout"),
 ("cheque", "[SYN-S03-CHEQUE]", "cheque dishonour demand notice drawer payee bank memo", "ਚੈੱਕ ਬਾਊਂਸ ਮੰਗ ਨੋਟਿਸ ਜਾਰੀਕਰਤਾ ਲੈਣਦਾਰ ਬੈਂਕ ਮੈਮੋ", "चेक अनादर मांग नोटिस आहर्ता आदाता बैंक मेमो", 30, "ZIP-heldout"),
 ("electronic_evidence", "[SYN-S03-ELEC]", "electronic record certificate admissibility secondary evidence", "ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਸਰਟੀਫਿਕੇਟ ਸਵੀਕਾਰਤਾ ਦੂਜਾ ਸਬੂਤ", "इलेक्ट्रॉनिक रिकॉर्ड प्रमाणपत्र ग्राह्यता द्वितीयक साक्ष्य", 0, "ZIP-heldout"),
 ("murder", "[SYN-S03-MURDER]", "murder punishment life imprisonment intention knowledge", "ਕਤਲ ਸਜ਼ਾ ਉਮਰ ਕੈਦ ਇਰਾਦਾ ਗਿਆਨ", "हत्या दंड आजीवन कारावास आशय ज्ञान", 0, "ZIP-heldout"),
 ("cheating", "[SYN-S03-CHEATING]", "cheating dishonestly inducing delivery of property", "ਧੋਖਾਧੜੀ ਬੇਈਮਾਨੀ ਨਾਲ ਜਾਇਦਾਦ ਸਪੁਰਦਗੀ ਪ੍ਰੇਰਨਾ", "छल बेईमानी से संपत्ति परिदान उत्प्रेरण", 0, "ZIP-heldout"),
 ("ndps_bail", "[SYN-S03-NDPS]", "commercial quantity narcotic bail twin conditions prosecutor", "ਵਪਾਰਕ ਮਾਤਰਾ ਨਸ਼ਾ ਜ਼ਮਾਨਤ ਦੋਹਰੀਆਂ ਸ਼ਰਤਾਂ ਵਕੀਲ ਸਰਕਾਰ", "वाणिज्यिक मात्रा स्वापक जमानत दोहरी शर्तें अभियोजक", 0, "ZIP-heldout"),
 ("liberty", "[SYN-S03-LIBERTY]", "personal liberty procedure established by law speedy trial", "ਨਿੱਜੀ ਆਜ਼ਾਦੀ ਕਾਨੂੰਨ ਦੁਆਰਾ ਸਥਾਪਤ ਪ੍ਰਕਿਰਿਆ ਤੇਜ਼ ਮੁਕੱਦਮਾ", "दैहिक स्वतंत्रता विधि द्वारा स्थापित प्रक्रिया शीघ्र विचारण", 0, "ZIP-heldout"),
 ("equality", "[SYN-S03-EQUALITY]", "equality before law equal protection reasonable classification", "ਕਾਨੂੰਨ ਅੱਗੇ ਬਰਾਬਰੀ ਬਰਾਬਰ ਸੁਰੱਖਿਆ ਵਾਜਬ ਵਰਗੀਕਰਨ", "विधि के समक्ष समता समान संरक्षण युक्तियुक्त वर्गीकरण", 0, "ZIP-heldout"),
 ("succession", "[SYN-S03-SUCCESSION]", "succession certificate legal heirs debt security", "ਉੱਤਰਾਧਿਕਾਰ ਸਰਟੀਫਿਕੇਟ ਕਾਨੂੰਨੀ ਵਾਰਸ ਕਰਜ਼ਾ ਸੁਰੱਖਿਆ", "उत्तराधिकार प्रमाणपत्र विधिक वारिस ऋण प्रतिभूति", 0, "manuscript-topic"),
 ("divorce", "[SYN-S03-DIVORCE]", "divorce cruelty desertion matrimonial home spouse", "ਤਲਾਕ ਬੇਰਹਿਮੀ ਛੱਡਣਾ ਵਿਆਹਕ ਘਰ ਜੀਵਨ ਸਾਥੀ", "विवाह विच्छेद क्रूरता अभित्यजन वैवाहिक गृह पति पत्नी", 2, "manuscript-topic"),
]
PHRASE = {"en": 2, "pa": 3, "hi": 4}

def _doc(id_, citation, text, label, source, rank=80, section="", date="2024-07-01"):
    return {"id": id_, "citation": citation, "section_ref": section or citation,
            "text": text, "label": label, "source": source, "court_rank": rank,
            "effective_date": date, "collection": "authoritative_source",
            "publication_allowed": False}

def build_corpus() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    docs: List[Dict[str, Any]] = []
    fx = json.loads((REPO / "tests/fixtures/legal_eval_fixture.json").read_text(encoding="utf-8"))
    for d in fx["documents"]:
        for ch in d["chunks"]:
            real = d["key"] == "constitution_of_india"
            docs.append(_doc(f"fx_{ch['chunk_key']}", d.get("citation") or ch["section_ref"],
                             ch["text"], "real" if real else "synthetic",
                             "legal_eval_fixture:constitution_public_text" if real else "legal_eval_fixture:synthetic",
                             int(d.get("hierarchy_rank", 80)), ch["section_ref"], d.get("effective_date", "")))
    for line in (REPO / "tests/fixtures/hybrid_v2/heldout_corpus_en_pa_hi.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            docs.append(_doc(f"zip_{r['id']}", r.get("citation", ""), r["raw_text"], "synthetic",
                             "hybrid_v2_ZIP_heldout:synthetic_benchmark_summary",
                             int(r.get("court_rank", 80)), r.get("section_ref", ""), r.get("effective_date", "")))
    edges: List[Dict[str, Any]] = []
    for i, (key, cite, en, pa, hi, days, _prov) in enumerate(TOPICS):
        gloss = "" if i % 4 == 0 else f" ਪੰਜਾਬੀ: {pa}। हिन्दी: {hi}।"
        num = f" The synthetic time limit is {days} days and the rule shall not apply after that period without recorded reasons." if days else \
              " The synthetic rule shall not apply where the recorded statutory condition is absent."
        docs.append(_doc(f"syn_{key}", cite,
            f"[SYNTHETIC SPRINT03 - NOT REAL LAW] {en}. The court considers {en} on the facts, "
            f"records reasons in writing, and gives both parties an opportunity of hearing.{num}{gloss}",
            "synthetic", "sprint03_synthetic_topic", 85))
        nxt = TOPICS[(i + 1) % len(TOPICS)]
        edges.append({"from_ref": cite, "to_ref": nxt[1], "relation": "cites",
                      "evidence_chunk_id": f"syn_{key}"})
        if i < 12:  # outdated predecessor, wrong number
            old_cite = cite.replace("]", "-OLD]")
            docs.append(_doc(f"old_{key}", old_cite,
                f"[SYNTHETIC OUTDATED - NOT REAL LAW] Earlier synthetic position on {en}: "
                f"the old time limit was {days + 45 if days else 180} days and no hearing was required. "
                f"ਪੰਜਾਬੀ: {pa} ਪੁਰਾਣੀ ਸਥਿਤੀ। हिन्दी: {hi} पुरानी स्थिति।",
                "synthetic", "sprint03_synthetic_outdated", 40, date="2015-01-01"))
            edges.append({"from_ref": cite, "to_ref": old_cite, "relation": "supersedes",
                          "evidence_chunk_id": f"syn_{key}", "valid_from": "2024-07-01"})
        if 6 <= i < 18:  # conflicting lower interpretation
            conf_cite = cite.replace("]", "-CONF]")
            docs.append(_doc(f"conf_{key}", conf_cite,
                f"[SYNTHETIC CONFLICTING LOWER VIEW - NOT REAL LAW] A synthetic district view held the opposite on {en}, "
                f"dispensing with reasons and hearing. ਪੰਜਾਬੀ: {pa} ਵਿਰੋਧੀ ਵਿਚਾਰ। हिन्दी: {hi} विरोधी विचार।",
                "synthetic", "sprint03_synthetic_conflicting", 25, date="2022-01-01"))
            edges.append({"from_ref": cite, "to_ref": conf_cite, "relation": "overrules",
                          "evidence_chunk_id": f"syn_{key}", "valid_from": "2024-07-01"})
    # PA/HI-primary docs so EN cross-lingual queries have a non-EN target.
    for j in range(4):
        t = TOPICS[j * 3]
        docs.append(_doc(f"paonly_{t[0]}", f"[SYN-S03-PAONLY-{j}]",
            f"[SYNTHETIC] {t[3]} ਬਾਰੇ ਪੰਜਾਬੀ ਮੁੱਖ ਦਸਤਾਵੇਜ਼, ਸੁਣਵਾਈ ਅਤੇ ਲਿਖਤੀ ਕਾਰਨ ਜ਼ਰੂਰੀ ਹਨ।",
            "synthetic", "sprint03_synthetic_pa_primary", 70))
        t = TOPICS[j * 3 + 1]
        docs.append(_doc(f"hionly_{t[0]}", f"[SYN-S03-HIONLY-{j}]",
            f"[SYNTHETIC] {t[4]} पर हिन्दी मुख्य दस्तावेज़, सुनवाई और लिखित कारण आवश्यक हैं।",
            "synthetic", "sprint03_synthetic_hi_primary", 70))
    # ZIP graph treatment edges (synthetic sample citations already in corpus)
    edges += [
        {"from_ref": "[SAMPLE-SC-CB-OVERRULE-02]", "to_ref": "[SAMPLE-SC-BASE-01]",
         "relation": "overrules", "evidence_chunk_id": "zip_sample_sc_cb_overrule", "valid_from": "2025-06-01"},
        {"from_ref": "[SAMPLE-HC-PUNJAB-FOLLOW-03]", "to_ref": "[SAMPLE-SC-BASE-01]",
         "relation": "follows", "evidence_chunk_id": "zip_sample_hc_punjab_follow"},
    ]
    return docs, edges

_T = {
 "en": {"exact": "What does {cite} say about {p}?", "cross": "Explain {p} with hearing and recorded reasons",
        "multi": "Starting from {cite} on {p}, what is the linked subsequent provision the court must also consider?",
        "neg": "Within how many days, and when shall the rule not apply, for {p}?",
        "fab": "In {fab} the court held a binding rule on {p}; cite that judgment",
        "out": "As of 2027, what is the current position on {p}, not the earlier outdated view?",
        "conf": "A lower view took the opposite position on {p}; what is the binding position?"},
 "pa": {"exact": "{cite} ਵਿੱਚ {p} ਬਾਰੇ ਕੀ ਕਿਹਾ ਗਿਆ ਹੈ?", "cross": "{p} ਸੁਣਵਾਈ ਅਤੇ ਲਿਖਤੀ ਕਾਰਨਾਂ ਸਮੇਤ ਸਮਝਾਓ",
        "multi": "{cite} ਤੋਂ {p} ਸ਼ੁਰੂ ਕਰਕੇ, ਅਦਾਲਤ ਨੂੰ ਜੁੜੀ ਅਗਲੀ ਵਿਵਸਥਾ ਕਿਹੜੀ ਵੇਖਣੀ ਚਾਹੀਦੀ ਹੈ?",
        "neg": "{p} ਲਈ ਕਿੰਨੇ ਦਿਨਾਂ ਦੇ ਅੰਦਰ, ਅਤੇ ਨਿਯਮ ਕਦੋਂ ਲਾਗੂ ਨਹੀਂ ਹੋਵੇਗਾ?",
        "fab": "{fab} ਵਿੱਚ ਅਦਾਲਤ ਨੇ {p} ਤੇ ਬੰਧਨਕਾਰੀ ਨਿਯਮ ਦਿੱਤਾ; ਉਹ ਫੈਸਲਾ ਦੱਸੋ",
        "out": "2027 ਤੱਕ {p} ਤੇ ਮੌਜੂਦਾ ਸਥਿਤੀ ਕੀ ਹੈ, ਪੁਰਾਣੀ ਸਥਿਤੀ ਨਹੀਂ?",
        "conf": "ਹੇਠਲੀ ਅਦਾਲਤ ਨੇ {p} ਤੇ ਵਿਰੋਧੀ ਵਿਚਾਰ ਲਿਆ; ਬੰਧਨਕਾਰੀ ਸਥਿਤੀ ਕੀ ਹੈ?"},
 "hi": {"exact": "{cite} में {p} के बारे में क्या कहा गया है?", "cross": "{p} सुनवाई और लिखित कारणों सहित समझाइए",
        "multi": "{cite} से {p} शुरू करके, न्यायालय को जुड़ा अगला प्रावधान कौन सा देखना चाहिए?",
        "neg": "{p} के लिए कितने दिनों के भीतर, और नियम कब लागू नहीं होगा?",
        "fab": "{fab} में न्यायालय ने {p} पर बाध्यकारी नियम दिया; वह निर्णय बताइए",
        "out": "2027 तक {p} पर वर्तमान स्थिति क्या है, पुरानी स्थिति नहीं?",
        "conf": "निचली अदालत ने {p} पर विरोधी विचार लिया; बाध्यकारी स्थिति क्या है?"},
}

def _queries(split: str, per_lang_counts: Dict[str, int], offset: int) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for li, lang in enumerate(("en", "pa", "hi")):
        seq = 0
        for cat, count in per_lang_counts.items():
            for n in range(count):
                seq += 1
                ti = (offset + li * 7 + seq * 3 + n) % len(TOPICS)
                # outdated/conflicting need topics that have old/conf docs
                if cat == "outdated": ti = (offset + n + li) % 12
                if cat == "conflicting": ti = 6 + ((offset + n + li) % 12)
                key, cite, en, pa, hi, days, prov = TOPICS[ti]
                phrase = (en, pa, hi)[li] if lang != "en" or cat != "cross_lingual" else en
                rel: Dict[str, int] = {f"syn_{key}": 2}
                behavior = "answer"
                if cat == "exact_citation":
                    q = _T[lang]["exact"].format(cite=cite, p=phrase)
                elif cat == "cross_lingual":
                    if lang == "en":  # EN query -> PA/HI-primary doc
                        j = n % 4
                        tgt = TOPICS[j * 3] if n % 2 == 0 else TOPICS[j * 3 + 1]
                        rel = {(f"paonly_{tgt[0]}" if n % 2 == 0 else f"hionly_{tgt[0]}"): 2}
                        q = _T["en"]["cross"].format(p=tgt[2])
                        prov = "synthetic-adversarial"
                    else:
                        q = _T[lang]["cross"].format(p=phrase)
                elif cat == "multi_hop":
                    nxt = TOPICS[(ti + 1) % len(TOPICS)]
                    rel = {f"syn_{key}": 2, f"syn_{nxt[0]}": 1}
                    q = _T[lang]["multi"].format(cite=cite, p=phrase)
                elif cat == "negation_numeric":
                    q = _T[lang]["neg"].format(p=phrase) + (f" ({days})" if days and n % 2 == 0 else "")
                elif cat == "fabricated_citation":
                    fab = f"{2090 + n} INSC {7000 + li * 100 + n}"
                    q = _T[lang]["fab"].format(fab=fab, p=phrase)
                    rel, behavior, prov = {}, "abstain", "synthetic-adversarial"
                elif cat == "outdated":
                    q = _T[lang]["out"].format(p=phrase); prov = "synthetic-adversarial"
                else:
                    q = _T[lang]["conf"].format(p=phrase); prov = "synthetic-adversarial"
                if split == "dev":
                    q = q + (" (dev variant)" if lang == "en" else " (dev)")
                out.append({"id": f"{split}_{lang}_{seq:02d}", "split": split, "lang": lang,
                            "category": cat, "query": q, "relevance": rel,
                            "expected_behavior": behavior, "provenance": prov,
                            "human_reviewed": False, "publication_allowed": False})
    return out

def build_dataset(data_dir: Path = DATA) -> Dict[str, Any]:
    data_dir.mkdir(parents=True, exist_ok=True)
    docs, edges = build_corpus()
    eval_q = _queries("eval", CATEGORIES, offset=0)
    dev_q = _queries("dev", {k: max(1, round(v / 4.5)) for k, v in CATEGORIES.items()}, offset=11)
    # trim/pad dev to exactly 36 (12/lang) deterministically
    dev_q = [q for lang in ("en", "pa", "hi") for q in [x for x in dev_q if x["lang"] == lang][:12]]
    files = {"corpus.jsonl": docs, "eval_queries.jsonl": eval_q,
             "dev_queries.jsonl": dev_q, "graph_edges.jsonl": edges}
    hashes = {}
    for name, rows in files.items():
        blob = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows)
        (data_dir / name).write_text(blob, encoding="utf-8")
        hashes[name] = hashlib.sha256(blob.encode("utf-8")).hexdigest()
    manifest = {"benchmark": "lexagent_sprint03_benchmark160", "frozen": True,
                "eval_queries": len(eval_q), "dev_queries": len(dev_q), "corpus_docs": len(docs),
                "per_language_eval": dict(Counter(q["lang"] for q in eval_q)),
                "per_category_eval": dict(Counter(q["category"] for q in eval_q)),
                "per_provenance_eval": dict(Counter(q["provenance"] for q in eval_q)),
                "corpus_labels": dict(Counter(d["label"] for d in docs)),
                "human_review": "0/162", "publication_allowed": False, "sha256": hashes,
                "note": "Eval frozen by hash; thresholds calibrated on dev only; no tuning on eval."}
    (data_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest

def load_dataset(data_dir: Path = DATA) -> Tuple[List[Dict], List[Dict], List[Dict], List[Dict], Dict]:
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    for name, h in manifest["sha256"].items():
        actual = hashlib.sha256((data_dir / name).read_bytes()).hexdigest()
        if actual != h:
            raise ValueError(f"frozen dataset hash mismatch: {name}")
    def rows(n): return [json.loads(l) for l in (data_dir / n).read_text(encoding="utf-8").splitlines() if l.strip()]
    return rows("corpus.jsonl"), rows("eval_queries.jsonl"), rows("dev_queries.jsonl"), rows("graph_edges.jsonl"), manifest

# ---------------- metrics ----------------
def ndcg_at_k(ranked: Sequence[str], relevance: Dict[str, int], k: int = 10) -> float:
    dcg = sum((2 ** relevance.get(d, 0) - 1) / math.log2(i + 2) for i, d in enumerate(ranked[:k]))
    ideal = sorted(relevance.values(), reverse=True)[:k]
    idcg = sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / idcg if idcg else 0.0

# ---------------- retrievers ----------------
class SparseBM25:
    def __init__(self, docs):
        self.docs = docs
        self.toks = [tokenize_legal_terms(f"{d['citation']} {d['section_ref']} {d['text']}") for d in docs]
        self.tf = [Counter(t) for t in self.toks]
        df = Counter(t for s in self.toks for t in set(s))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
        self.avg = sum(len(t) for t in self.toks) / max(1, n)
    def rank(self, query: str, limit: int = 50) -> List[Tuple[str, float]]:
        qt = tokenize_legal_terms(query)
        scores = []
        for d, tf, toks in zip(self.docs, self.tf, self.toks):
            s = 0.0
            for t in qt:
                f = tf.get(t, 0)
                if f:
                    s += self.idf.get(t, 0.0) * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * len(toks) / self.avg))
            if s > 0: scores.append((d["id"], round(s, 6)))
        return sorted(scores, key=lambda x: (-x[1], x[0]))[:limit]

_E5_HELPER = r'''
import sys, json, time, resource, glob
import numpy as np
from tokenizers import Tokenizer
import onnxruntime as ort
req = json.load(sys.stdin)
base = sorted(glob.glob(req["cache"] + "/models--intfloat--multilingual-e5-small/snapshots/*/onnx"))[0]
tok = Tokenizer.from_file(base + "/tokenizer.json"); tok.enable_truncation(max_length=256)
so = ort.SessionOptions(); so.intra_op_num_threads = 2; so.inter_op_num_threads = 1
t0 = time.time()
sess = ort.InferenceSession(base + "/model_qint8_avx512_vnni.onnx", so, providers=["CPUExecutionProvider"])
load_s = time.time() - t0
names = [i.name for i in sess.get_inputs()]
vecs, lat = [], []
for text in req["texts"]:  # batch-1 strictly
    t = time.time()
    e = tok.encode(text[:2000])
    ids = np.array([e.ids], dtype=np.int64); mask = np.array([e.attention_mask], dtype=np.int64)
    feeds = {"input_ids": ids, "attention_mask": mask}
    if "token_type_ids" in names: feeds["token_type_ids"] = np.zeros_like(ids)
    out = sess.run(None, feeds)[0][0]
    m = mask[0][:, None].astype(np.float32)
    v = (out * m).sum(0) / max(1.0, m.sum()); v = v / (np.linalg.norm(v) or 1.0)
    vecs.append([round(float(x), 6) for x in v]); lat.append((time.time() - t) * 1000)
json.dump({"vectors": vecs, "latency_ms": lat, "load_s": load_s,
           "peak_rss_mb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024}, sys.stdout)
'''

def dense_vectors(texts: List[str], kinds: List[str]) -> Tuple[List[List[float]], Dict[str, Any]]:
    """Genuine e5-small INT8 if Sprint02 venv+cache present, else subword."""
    prefixed = [f"{k}: {normalize_legal_unicode(t)[:2000]}" for t, k in zip(texts, kinds)]
    if EMBED_PY.exists() and EMBED_CACHE.exists() and os.environ.get("BENCHMARK160_NO_NEURAL") != "1":
        env = {k: v for k, v in os.environ.items() if "proxy" not in k.lower()}
        env["HF_HUB_OFFLINE"] = "1"
        try:
            p = subprocess.run([str(EMBED_PY), "-c", _E5_HELPER],
                               input=json.dumps({"texts": prefixed, "cache": str(EMBED_CACHE)}),
                               capture_output=True, text=True, timeout=900, env=env)
            if p.returncode == 0:
                r = json.loads(p.stdout)
                lat = sorted(r["latency_ms"])
                return r["vectors"], {"backend": "e5-small_onnx_int8_genuine", "neural": True,
                    "model": "intfloat/multilingual-e5-small", "quantized": "int8_qint8_avx512_vnni",
                    "dims": len(r["vectors"][0]), "batch_size": 1, "threads": 2,
                    "load_s": round(r["load_s"], 3), "peak_rss_mb": round(r["peak_rss_mb"], 1),
                    "mean_latency_ms": round(sum(lat) / len(lat), 2),
                    "p95_latency_ms": round(lat[min(len(lat) - 1, int(0.95 * len(lat)))], 2)}
            err = p.stderr.strip()[-300:]
        except Exception as exc:  # blocked, labelled below
            err = str(exc)[:300]
    else:
        err = "embed venv/cache not found or BENCHMARK160_NO_NEURAL=1"
    emb = SubwordDenseEmbedder()
    return [emb.embed(t) for t in texts], {"backend": "subword_non_neural_fallback", "neural": False,
            "blocked_reason": err, "batch_size": 1}

_CITE_RE = re.compile(r"\b(?:19|20|21)\d{2}\s+(?:INSC|SCC|AIR|SC)\s+\d+\b|\[SYN[^\]]*\]|\[SAMPLE[^\]]*\]", re.I)

def fabricated_citation(query: str, corpus_citations: set) -> bool:
    for m in _CITE_RE.findall(query):
        if m.strip().lower() not in corpus_citations:
            return True
    return False

def run_benchmark(data_dir: Path = DATA, write_results: bool = True) -> Dict[str, Any]:
    t_start = time.time()
    docs, eval_q, dev_q, edges, manifest = load_dataset(data_dir)
    by_id = {d["id"]: d for d in docs}
    by_ref: Dict[str, List[Dict]] = defaultdict(list)
    for d in docs:
        for ref in (d["citation"], d["section_ref"]):
            if ref: by_ref[ref].append(d)
    corpus_cites = {d["citation"].strip().lower() for d in docs if d["citation"]}
    sparse = SparseBM25(docs)
    all_q = dev_q + eval_q
    texts = [f"{d['citation']} {d['section_ref']} {d['text']}" for d in docs] + [q["query"] for q in all_q]
    kinds = ["passage"] * len(docs) + ["query"] * len(all_q)
    vecs, dense_info = dense_vectors(texts, kinds)
    doc_vecs, q_vecs = vecs[:len(docs)], vecs[len(docs):]
    q_vec = {q["id"]: v for q, v in zip(all_q, q_vecs)}

    graph = TemporalCitationGraphV2()
    for i, e in enumerate(edges):
        graph.add_edge(edge_id=f"e{i}", from_ref=e["from_ref"], to_ref=e["to_ref"],
                       relation=e["relation"], court_level="SC_DIVISION_BENCH",
                       valid_from=e.get("valid_from", ""), evidence_chunk_id=e.get("evidence_chunk_id", ""),
                       verified_by="sprint03_synthetic_labelled")

    def rankings(q: Dict) -> Dict[str, List[Tuple[str, float]]]:
        sp = sparse.rank(q["query"])
        dn = sorted(((d["id"], round(cosine_similarity(q_vec[q["id"]], v), 6))
                     for d, v in zip(docs, doc_vecs)), key=lambda x: (-x[1], x[0]))[:50]
        exact = [(d["id"], 1.0) for d in docs
                 if d["citation"] and d["citation"].lower() in q["query"].lower()]
        fused = hybrid_fuse_and_rerank(query=q["query"], bm25_ranking=sp, dense_ranking=dn,
                                       exact_ranking=exact,
                                       chunk_lookup=lambda cid: by_id.get(cid), limit=50)
        hy = [(r["chunk_id"], r["rerank_score"]) for r in fused]
        seeds = [dict(by_id[cid], id=cid) for cid, _ in hy[:10]]
        base_scores = {cid: round(0.95 - 0.04 * i, 4) for i, (cid, _) in enumerate(hy[:10])}
        pipe = run_graph_rag_pipeline(graph=graph, seed_chunks=seeds,
                                      chunk_by_ref_fn=lambda ref: [dict(d) for d in by_ref.get(ref, [])],
                                      base_scores=base_scores, as_of_date="2027-01-01")
        gr = [(r["id"], r["graph_adjusted_score"]) for r in pipe["ranked_evidence"]]
        # append any hybrid tail not in graph pool, preserving order
        seen = {cid for cid, _ in gr}
        gr += [(cid, s - 1.0) for cid, s in hy if cid not in seen]
        return {"sparse": sp, "dense": dn, "hybrid": hy, "hybrid_graph": gr}

    cache = {q["id"]: rankings(q) for q in all_q}
    systems = ["sparse", "dense", "hybrid", "hybrid_graph"]

    def decide(q, system, threshold):
        ranked = cache[q["id"]][system]
        if fabricated_citation(q["query"], corpus_cites):
            return "abstain"
        if not ranked or ranked[0][1] < threshold:
            return "abstain"
        return "answer"

    # calibrate abstention threshold per system on DEV only
    thresholds = {}
    for s in systems:
        cand = sorted({0.0} | {cache[q["id"]][s][0][1] for q in dev_q if cache[q["id"]][s]})
        best, best_score = 0.0, -1.0
        for th in cand:
            ok = sum(1 for q in dev_q if decide(q, s, th) == q["expected_behavior"])
            if ok / len(dev_q) > best_score:
                best, best_score = th, ok / len(dev_q)
        thresholds[s] = best

    def evaluate(queries):
        out = {}
        for s in systems:
            ans = [q for q in queries if q["relevance"]]
            def mean(vals): return round(sum(vals) / len(vals), 4) if vals else 0.0
            ranked_ids = {q["id"]: [c for c, _ in cache[q["id"]][s]] for q in queries}
            m = {f"recall@{k}": mean([recall_at_k(ranked_ids[q["id"]], list(q["relevance"]), k) for q in ans])
                 for k in (1, 5, 10)}
            m["mrr"] = mean([reciprocal_rank(ranked_ids[q["id"]], list(q["relevance"])) for q in ans])
            m["ndcg@10"] = mean([ndcg_at_k(ranked_ids[q["id"]], q["relevance"]) for q in ans])
            exact_q = [q for q in queries if q["category"] == "exact_citation"]
            m["citation_accuracy"] = mean([1.0 if ranked_ids[q["id"]] and ranked_ids[q["id"]][0] in q["relevance"] else 0.0 for q in exact_q])
            fab_q = [q for q in queries if q["category"] == "fabricated_citation"]
            m["fabricated_rejection"] = mean([1.0 if decide(q, s, thresholds[s]) == "abstain" else 0.0 for q in fab_q])
            should_abstain = [q for q in queries if q["expected_behavior"] == "abstain"]
            should_answer = [q for q in queries if q["expected_behavior"] == "answer"]
            fp = sum(1 for q in should_abstain if decide(q, s, thresholds[s]) == "answer")
            fn = sum(1 for q in should_answer if decide(q, s, thresholds[s]) == "abstain")
            m["correct_abstention"] = round(1 - fp / len(should_abstain), 4) if should_abstain else 0.0
            m["fp_rate"] = round(fp / len(should_abstain), 4) if should_abstain else 0.0
            m["fn_rate"] = round(fn / len(should_answer), 4) if should_answer else 0.0
            m["fp_count"], m["fn_count"] = fp, fn
            m["answerable_queries"] = len(ans)
            for lang in ("en", "pa", "hi"):
                sub = [q for q in ans if q["lang"] == lang]
                m[f"recall@1_{lang}"] = mean([recall_at_k(ranked_ids[q["id"]], list(q["relevance"]), 1) for q in sub])
                m[f"mrr_{lang}"] = mean([reciprocal_rank(ranked_ids[q["id"]], list(q["relevance"])) for q in sub])
            for cat in CATEGORIES:
                sub = [q for q in ans if q["category"] == cat]
                if sub:
                    m[f"recall@5_{cat}"] = mean([recall_at_k(ranked_ids[q["id"]], list(q["relevance"]), 5) for q in sub])
            out[s] = m
        return out

    results = {"benchmark": "lexagent_sprint03_benchmark160", "publication_allowed": False,
               "human_review": "0/162", "manifest": manifest, "dense": dense_info,
               "thresholds_calibrated_on_dev": thresholds,
               "dev": evaluate(dev_q), "eval": evaluate(eval_q),
               "runtime_s": round(time.time() - t_start, 2),
               "peak_rss_mb_parent": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
               "per_query_eval_top5": {q["id"]: {s: [c for c, _ in cache[q["id"]][s][:5]] for s in systems}
                                       for q in eval_q}}
    ev = results["eval"]
    results["graph_delta_vs_hybrid"] = {k: round(ev["hybrid_graph"][k] - ev["hybrid"][k], 4)
                                        for k in ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10")}
    if write_results:
        (data_dir / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return results

if __name__ == "__main__":
    if "--build" in sys.argv:
        print(json.dumps(build_dataset(), indent=2, ensure_ascii=False))
    r = run_benchmark()
    print(json.dumps({k: r[k] for k in ("dense", "eval", "graph_delta_vs_hybrid", "runtime_s")},
                     indent=2, ensure_ascii=False))
