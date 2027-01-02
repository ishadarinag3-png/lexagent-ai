"""Sprint 05 Lane B: P3 Punjabi/cross-lingual retrieval + P4 graph expansion.

Strict Rs.0, offline, publication_allowed=False, Gate 0 OPEN, Level A 0.
Frozen Sprint03 eval (162) is NEVER used for tuning and its files are
hash-verified unchanged (Sprint03 ``load_dataset``).  Component ablations
run on dev (36, answerable 30) only; the winner is chosen by the
predeclared dev rule below and then measured ONCE on the frozen 162.
Negative dev results are reported, not hidden.

Predeclared dev selection score (fixed before any Sprint05 run):
    0.50 * mean(hybrid_graph R@1, R@5, MRR)
  + 0.25 * hybrid_graph cross_lingual R@5
  + 0.25 * hybrid recall@1_pa
Tie-break: fewer enabled components, then declaration order.
Rationale: Sprint04's weakest slices were cross-lingual R@5 and PA
hybrid R@1, so the rule weights them without ignoring overall quality.

Composable components (each a boolean flag, dev-tunable):
  translit     Sprint04 Gurmukhi<->Devanagari expansion (sparse+dense).
  hop          Sprint04 intent-gated cites-hop boost on graph ranking.
  normalize    Extra Indic folding (addak/tippi/bindi, citation spacing,
               section symbol) applied to query, sparse index and dense.
  dict_sparse  Bidirectional legal dictionary expansion of the sparse
               query: PA/HI term -> English gloss; English term -> PA+HI
               equivalents (reverse can be ablated via dict_reverse).
  dict_dense   Same dictionary expansion appended to the dense (e5) query.
  doc_gloss    Index-side dictionary gloss appended to corpus doc text
               for the sparse index (query unchanged by this component).
  prf          Pseudo-relevance feedback: distinctive tokens of the top-3
               sparse docs are appended and sparse is re-ranked once.
  cite_rerank  Exact-citation pin + demotion of docs that are the target
               of a supersedes/overrules graph edge (generic temporal /
               hierarchy signal; citation alone never infers treatment --
               only an explicit labelled edge in the corpus graph does).

The dictionary is general Indian legal vocabulary (civil/criminal/
evidence/revenue/constitutional), extending lexagent.legal_terminology.
It was authored from general legal usage and the dev split only; no
frozen-eval query was read to build it.  It is a retrieval aid, never
evidence of law.
"""
from __future__ import annotations

import hashlib, json, re, resource, time, unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from lexagent.benchmark_sprint03 import (
    DATA, SparseBM25, dense_vectors, fabricated_citation, load_dataset, ndcg_at_k,
)
from lexagent.benchmark_sprint04 import apply_hop_boost, expand_query, hop_intent
from lexagent.hybrid_v2.graph_rag_v2 import TemporalCitationGraphV2, run_graph_rag_pipeline
from lexagent.hybrid_v2.hybrid_retrieval_v2 import hybrid_fuse_and_rerank, tokenize_legal_terms
from lexagent.legal_embeddings import cosine_similarity
from lexagent.legal_eval import recall_at_k, reciprocal_rank
from lexagent.legal_terminology import HI_LEGAL_TERMS, PA_LEGAL_TERMS

REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "data" / "retrieval_sprint05"
HOP_RELATIONS = {"cites", "cross_reference", "saving"}

# ---------------------------------------------------------------- dictionary
# (Punjabi Gurmukhi, Hindi Devanagari, English gloss; ';' separates synonyms,
# first English phrase is the canonical form used for reverse EN->PA/HI match)
LEGAL_TRIPLES: Tuple[Tuple[str, str, str], ...] = (
    ("ਕੈਵੀਏਟ", "कैविएट", "caveat"),
    ("ਅੰਤਰਿਮ", "अंतरिम", "interim"),
    ("ਅਸਥਾਈ ਰੋਕ", "अस्थायी निषेधाज्ञा", "temporary injunction; injunction"),
    ("ਰੋਕ ਹੁਕਮ", "निषेधाज्ञा", "injunction; restraining order"),
    ("ਪਹਿਲੀ ਨਜ਼ਰ", "प्रथम दृष्टया", "prima facie"),
    ("ਸਹੂਲਤ ਦਾ ਸੰਤੁਲਨ", "सुविधा संतुलन", "balance of convenience"),
    ("ਨਾ-ਪੂਰਤੀ ਯੋਗ ਨੁਕਸਾਨ", "अपूरणीय क्षति", "irreparable injury; irreparable loss"),
    ("ਖਾਸ ਪੂਰਤੀ", "विनिर्दिष्ट पालन", "specific performance"),
    ("ਤਿਆਰੀ ਅਤੇ ਇੱਛਾ", "तत्परता और इच्छा", "readiness and willingness"),
    ("ਇਕਰਾਰਨਾਮਾ", "संविदा", "contract; agreement"),
    ("ਰੈਸ ਜੁਡੀਕਾਟਾ", "पूर्व न्याय", "res judicata"),
    ("ਪਿਛਲਾ ਮੁਕੱਦਮਾ", "पूर्व वाद", "former suit; previous suit"),
    ("ਉਹੀ ਧਿਰਾਂ", "वही पक्षकार", "same parties"),
    ("ਅੰਤਿਮ ਫੈਸਲਾ", "अंतिम निर्णय", "finally decided; final decision"),
    ("ਦਾਅਵਾ ਅਰਜ਼ੀ", "वादपत्र", "plaint"),
    ("ਰੱਦ", "अस्वीकृति", "rejection; rejected; dismissal"),
    ("ਕਾਨੂੰਨ ਦੁਆਰਾ ਰੋਕਿਆ", "विधि द्वारा वर्जित", "barred by law"),
    ("ਕਾਰਵਾਈ ਦਾ ਕਾਰਨ", "वाद हेतुक", "cause of action"),
    ("ਅਮਲਦਾਰੀ", "निष्पादन", "execution"),
    ("ਡਿਕਰੀ", "डिक्री", "decree"),
    ("ਕੁਰਕੀ", "कुर्की", "attachment"),
    ("ਜਾਇਦਾਦ", "संपत्ति", "property"),
    ("ਫੈਸਲਾ ਕਰਜ਼ਦਾਰ", "निर्णीत ऋणी", "judgment debtor"),
    ("ਅਪੀਲ", "अपील", "appeal"),
    ("ਮਿਆਦ", "परिसीमा", "limitation; period"),
    ("ਦੇਰੀ ਮਾਫੀ", "विलंब क्षमा", "condonation of delay; condone delay"),
    ("ਕਾਫੀ ਕਾਰਨ", "पर्याप्त कारण", "sufficient cause"),
    ("ਰਿਵੀਜ਼ਨ", "पुनरीक्षण", "revision"),
    ("ਅਧਿਕਾਰ ਖੇਤਰ", "क्षेत्राधिकार", "jurisdiction; jurisdictional"),
    ("ਮਹੱਤਵਪੂਰਨ ਬੇਨਿਯਮੀ", "तात्विक अनियमितता", "material irregularity"),
    ("ਰਿਵਿਊ", "पुनर्विलोकन", "review"),
    ("ਸਪੱਸ਼ਟ ਗਲਤੀ", "स्पष्ट त्रुटि", "error apparent; apparent error"),
    ("ਨਵਾਂ ਸਬੂਤ", "नया साक्ष्य", "new evidence"),
    ("ਸਾਲਸੀ", "मध्यस्थता", "arbitration"),
    ("ਸਾਲਸੀ ਟ੍ਰਿਬਿਊਨਲ", "माध्यस्थम अधिकरण", "arbitral tribunal"),
    ("ਅੰਤਰਿਮ ਰਾਹਤ", "अंतरिम राहत", "interim relief"),
    ("ਗੁਜ਼ਾਰਾ ਭੱਤਾ", "भरण पोषण", "maintenance"),
    ("ਪਤਨੀ", "पत्नी", "wife"),
    ("ਬੱਚਿਆਂ", "बच्चों", "children"),
    ("ਪਾਲਣ ਅਸਮਰੱਥ", "निर्वाह असमर्थ", "unable to maintain"),
    ("ਰਜਿਸਟ੍ਰੇਸ਼ਨ", "पंजीकरण", "registration"),
    ("ਵੇਚ ਦਸਤਾਵੇਜ਼", "विक्रय विलेख", "sale deed"),
    ("ਅਚੱਲ ਜਾਇਦਾਦ", "अचल संपत्ति", "immovable property"),
    ("ਰਜਿਸਟਰਾਰ", "रजिस्ट्रार", "registrar"),
    ("ਇੰਤਕਾਲ", "नामांतरण", "mutation"),
    ("ਜ਼ਮੀਨ", "भूमि", "land"),
    ("ਮਾਲ ਰਿਕਾਰਡ", "राजस्व अभिलेख", "revenue record; land record"),
    ("ਵਿਰਾਸਤ", "विरासत", "inheritance"),
    ("ਜਨਮ ਰਜਿਸਟ੍ਰੇਸ਼ਨ", "जन्म पंजीकरण", "birth registration"),
    ("ਮੈਜਿਸਟ੍ਰੇਟ", "मजिस्ट्रेट", "magistrate"),
    ("ਅਦਾਲਤੀ ਫੀਸ", "न्यायालय शुल्क", "court fee; court fees"),
    ("ਮੁੱਲ ਅਨੁਸਾਰ", "मूल्यानुसार", "ad valorem"),
    ("ਮੁੱਲਾਂਕਣ", "मूल्यांकन", "valuation"),
    ("ਕਮੀ", "कमी", "deficiency"),
    ("ਸਟੈਂਪ ਡਿਊਟੀ", "स्टाम्प शुल्क", "stamp duty"),
    ("ਘੱਟ ਸਟੈਂਪ", "अपर्याप्त स्टाम्प", "insufficiently stamped"),
    ("ਦਸਤਾਵੇਜ਼ ਜ਼ਬਤੀ", "लिखत जब्ती", "instrument impounding; impounding"),
    ("ਉਪਭੋਗਤਾ ਸ਼ਿਕਾਇਤ", "उपभोक्ता शिकायत", "consumer complaint"),
    ("ਸੇਵਾ ਵਿੱਚ ਕਮੀ", "सेवा में कमी", "deficiency in service"),
    ("ਅਣਉਚਿਤ ਵਪਾਰ", "अनुचित व्यापार", "unfair trade"),
    ("ਕਿਰਾਏਦਾਰ", "किराएदार", "tenant"),
    ("ਬੇਦਖਲੀ", "बेदखली", "eviction"),
    ("ਸੱਚੀ ਲੋੜ", "सद्भावपूर्ण आवश्यकता", "bona fide requirement"),
    ("ਕਿਰਾਇਆ ਕੰਟਰੋਲਰ", "किराया नियंत्रक", "rent controller"),
    ("ਅਗਾਊਂ ਜ਼ਮਾਨਤ", "अग्रिम जमानत", "anticipatory bail"),
    ("ਜ਼ਮਾਨਤ", "जमानत", "bail"),
    ("ਗ੍ਰਿਫਤਾਰੀ ਦਾ ਡਰ", "गिरफ्तारी की आशंका", "apprehending arrest"),
    ("ਸੈਸ਼ਨ ਅਦਾਲਤ", "सत्र न्यायालय", "sessions court; court of session"),
    ("ਨਿਯਮਤ ਜ਼ਮਾਨਤ", "नियमित जमानत", "regular bail"),
    ("ਦੋਸ਼ ਗੰਭੀਰਤਾ", "आरोप गंभीरता", "gravity of accusation; gravity"),
    ("ਫਰਾਰ", "फरार", "fleeing; absconding"),
    ("ਪਿਛੋਕੜ", "पूर्ववृत्त", "antecedents"),
    ("ਪਹਿਲੀ ਸੂਚਨਾ ਰਿਪੋਰਟ", "प्रथम सूचना रिपोर्ट", "first information report; FIR"),
    ("ਸੰਗਿਆਨਯੋਗ ਅਪਰਾਧ", "संज्ञेय अपराध", "cognizable offence"),
    ("ਸੂਚਨਾਕਾਰ", "सूचनाकर्ता", "informant"),
    ("ਕਾਪੀ", "प्रति", "copy"),
    ("ਚੈੱਕ ਬਾਊਂਸ", "चेक अनादर", "cheque dishonour; cheque bounce"),
    ("ਚੈੱਕ", "चेक", "cheque"),
    ("ਮੰਗ ਨੋਟਿਸ", "मांग नोटिस", "demand notice"),
    ("ਜਾਰੀਕਰਤਾ", "आहर्ता", "drawer"),
    ("ਲੈਣਦਾਰ", "आदाता", "payee"),
    ("ਬੈਂਕ ਮੈਮੋ", "बैंक मेमो", "bank memo"),
    ("ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ", "इलेक्ट्रॉनिक रिकॉर्ड", "electronic record"),
    ("ਸਰਟੀਫਿਕੇਟ", "प्रमाणपत्र", "certificate"),
    ("ਸਵੀਕਾਰਤਾ", "ग्राह्यता", "admissibility"),
    ("ਦੂਜਾ ਸਬੂਤ", "द्वितीयक साक्ष्य", "secondary evidence"),
    ("ਕਤਲ", "हत्या", "murder"),
    ("ਸਜ਼ਾ", "दंड", "punishment; sentence"),
    ("ਉਮਰ ਕੈਦ", "आजीवन कारावास", "life imprisonment; imprisonment for life"),
    ("ਇਰਾਦਾ", "आशय", "intention"),
    ("ਗਿਆਨ", "ज्ञान", "knowledge"),
    ("ਧੋਖਾਧੜੀ", "छल", "cheating; fraud"),
    ("ਬੇਈਮਾਨੀ", "बेईमानी", "dishonestly; dishonest"),
    ("ਜਾਇਦਾਦ ਸਪੁਰਦਗੀ", "संपत्ति परिदान", "delivery of property"),
    ("ਵਪਾਰਕ ਮਾਤਰਾ", "वाणिज्यिक मात्रा", "commercial quantity"),
    ("ਨਸ਼ਾ", "स्वापक", "narcotic; drug"),
    ("ਦੋਹਰੀਆਂ ਸ਼ਰਤਾਂ", "दोहरी शर्तें", "twin conditions"),
    ("ਸਰਕਾਰੀ ਵਕੀਲ", "अभियोजक", "prosecutor; public prosecutor"),
    ("ਨਿੱਜੀ ਆਜ਼ਾਦੀ", "दैहिक स्वतंत्रता", "personal liberty"),
    ("ਕਾਨੂੰਨ ਦੁਆਰਾ ਸਥਾਪਤ ਪ੍ਰਕਿਰਿਆ", "विधि द्वारा स्थापित प्रक्रिया",
     "procedure established by law"),
    ("ਤੇਜ਼ ਮੁਕੱਦਮਾ", "शीघ्र विचारण", "speedy trial"),
    ("ਬਰਾਬਰੀ", "समता", "equality"),
    ("ਬਰਾਬਰ ਸੁਰੱਖਿਆ", "समान संरक्षण", "equal protection"),
    ("ਵਾਜਬ ਵਰਗੀਕਰਨ", "युक्तियुक्त वर्गीकरण", "reasonable classification"),
    ("ਉੱਤਰਾਧਿਕਾਰ ਸਰਟੀਫਿਕੇਟ", "उत्तराधिकार प्रमाणपत्र", "succession certificate"),
    ("ਕਾਨੂੰਨੀ ਵਾਰਸ", "विधिक वारिस", "legal heirs; legal heir"),
    ("ਕਰਜ਼ਾ", "ऋण", "debt"),
    ("ਸੁਰੱਖਿਆ", "प्रतिभूति", "security"),
    ("ਤਲਾਕ", "विवाह विच्छेद", "divorce"),
    ("ਬੇਰਹਿਮੀ", "क्रूरता", "cruelty"),
    ("ਛੱਡਣਾ", "अभित्यजन", "desertion"),
    ("ਵਿਆਹਕ ਘਰ", "वैवाहिक गृह", "matrimonial home"),
    ("ਜੀਵਨ ਸਾਥੀ", "पति पत्नी", "spouse"),
    ("ਦੀਵਾਨੀ ਮੁਕੱਦਮਾ", "दीवानी वाद", "civil suit"),
    ("ਮੁਕੱਦਮਾ", "वाद", "suit"),
    ("ਸੁਣਵਾਈ", "सुनवाई", "hearing"),
    ("ਲਿਖਤੀ ਕਾਰਨ", "लिखित कारण", "recorded reasons; reasons in writing"),
    ("ਅਦਾਲਤ", "न्यायालय", "court"),
    ("ਹੁਕਮ", "आदेश", "order"),
    ("ਨੋਟਿਸ", "नोटिस", "notice"),
    ("ਹਲਫਨਾਮਾ", "शपथ पत्र", "affidavit"),
    ("ਗਵਾਹ", "गवाह", "witness"),
    ("ਸਬੂਤ", "साक्ष्य", "evidence"),
    ("ਦਸਤਾਵੇਜ਼", "दस्तावेज़", "document"),
    ("ਕਬਜ਼ਾ", "कब्जा", "possession"),
    ("ਮਾਲਕੀ", "स्वामित्व", "ownership; title"),
    ("ਵੰਡ", "बंटवारा", "partition"),
    ("ਤਕਸੀਮ", "विभाजन", "partition"),
    ("ਮੁਆਵਜ਼ਾ", "मुआवजा", "compensation"),
    ("ਨੁਕਸਾਨ", "क्षति", "damage; loss"),
    ("ਸੰਮਨ", "समन", "summons"),
    ("ਤਾਮੀਲ", "तामील", "service of summons; service"),
    ("ਲਿਖਤੀ ਬਿਆਨ", "लिखित कथन", "written statement"),
    ("ਮੁਦਈ", "वादी", "plaintiff"),
    ("ਮੁਦਾਲਾ", "प्रतिवादी", "defendant"),
    ("ਅਰਜ਼ੀ", "आवेदन", "application"),
    ("ਪਟੀਸ਼ਨ", "याचिका", "petition"),
    ("ਫੈਸਲਾ", "निर्णय", "judgment; decision"),
    ("ਬੰਧਨਕਾਰੀ", "बाध्यकारी", "binding"),
    ("ਮੌਜੂਦਾ ਸਥਿਤੀ", "वर्तमान स्थिति", "current position"),
    ("ਪੁਰਾਣੀ ਸਥਿਤੀ", "पुरानी स्थिति", "earlier position; outdated view"),
    ("ਵਿਰੋਧੀ ਵਿਚਾਰ", "विरोधी विचार", "opposite view; contrary view"),
    ("ਹੇਠਲੀ ਅਦਾਲਤ", "निचली अदालत", "lower court"),
    ("ਉੱਚ ਅਦਾਲਤ", "उच्च न्यायालय", "high court"),
    ("ਸੁਪਰੀਮ ਕੋਰਟ", "उच्चतम न्यायालय", "supreme court"),
    ("ਜਾਇਦਾਦ ਵੇਚ", "संपत्ति विक्रय", "sale of property"),
    ("ਦੇਰੀ ਨਾਲ", "विलंबित", "delayed"),
    ("ਜਨਮ", "जन्म", "birth"),
    ("ਮੌਤ", "मृत्यु", "death"),
    ("ਹਿਰਾਸਤ", "हिरासत", "custody"),
    ("ਦੋਸ਼ੀ", "आरोपी", "accused"),
    ("ਸ਼ਿਕਾਇਤ", "शिकायत", "complaint"),
    ("ਜਾਂਚ", "जांच", "investigation; inquiry"),
    ("ਚਾਰਜਸ਼ੀਟ", "आरोप पत्र", "charge sheet; chargesheet"),
    ("ਸਜ਼ਾ ਮੁਅੱਤਲ", "दंड निलंबन", "suspension of sentence"),
    ("ਜੁਰਮਾਨਾ", "जुर्माना", "fine"),
    ("ਮੁਆਫੀ", "क्षमा", "condonation; pardon"),
    ("ਰਾਹਤ", "राहत", "relief"),
    ("ਘੋਸ਼ਣਾ", "घोषणा", "declaration"),
    ("ਰੱਦ ਕਰਨਾ", "रद्द करना", "cancellation; set aside"),
    ("ਸੋਧ", "संशोधन", "amendment"),
    ("ਧਾਰਾ", "धारा", "section"),
    ("ਨਿਯਮ", "नियम", "rule"),
    ("ਕਾਨੂੰਨ", "विधि", "law; act"),
)

# forward: PA/HI term -> english gloss tokens; reverse: english phrase -> PA,HI
_FORWARD: List[Tuple[str, str]] = []
_REVERSE: List[Tuple[str, str]] = []
for _pa, _hi, _en in LEGAL_TRIPLES:
    _gloss = " ".join(p.strip() for p in _en.split(";"))
    _FORWARD.append((_pa, _gloss))
    _FORWARD.append((_hi, _gloss))
    _REVERSE.append((_en.split(";")[0].strip().lower(), f"{_pa} {_hi}"))
for _src, _gloss in PA_LEGAL_TERMS + HI_LEGAL_TERMS:
    _FORWARD.append((_src, _gloss))
# longest source first so multi-word terms win; dedupe identical sources
_FORWARD = sorted(dict(_FORWARD).items(), key=lambda kv: -len(kv[0]))
_REVERSE = sorted(dict(_REVERSE).items(), key=lambda kv: -len(kv[0]))


def dictionary_expand(text: str, *, reverse: bool = True) -> str:
    """Append dictionary equivalents for terms present in ``text``.

    PA/HI terms add their English gloss; (reverse) English legal phrases
    add PA+HI equivalents so an English query can match PA/HI-primary
    documents.  Original text is preserved verbatim at the front.
    """
    if not text:
        return text or ""
    added: List[str] = []
    seen = set()
    for src, gloss in _FORWARD:
        if src in text:
            for tok in gloss.split():
                if tok.lower() not in seen:
                    seen.add(tok.lower())
                    added.append(tok)
    if reverse:
        low = f" {text.lower()} "
        for phrase, equiv in _REVERSE:
            if f" {phrase} " in low or f" {phrase}," in low or f" {phrase}." in low:
                for tok in equiv.split():
                    if tok not in seen:
                        seen.add(tok)
                        added.append(tok)
    return text if not added else f"{text} {' '.join(added)}"


# ---------------------------------------------------------------- normalize
_FOLD_RE = re.compile(r"[ੱੰਂँंः]")  # addak, tippi, bindi, chandrabindu, visarga-ish
_CITE_SPLIT_RE = re.compile(r"(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])")


def normalize_extra(text: str) -> str:
    """Extra search-only folding beyond hybrid_v2 normalize_legal_unicode.

    Folds Gurmukhi addak/tippi/bindi spelling variants, the section sign,
    and letter/digit citation boundaries (148A -> 148 A).  Never used to
    overwrite raw legal text.
    """
    s = unicodedata.normalize("NFC", text or "")
    s = s.replace("§", " section ").replace("ੴ", " ")
    s = _FOLD_RE.sub("", s)
    s = _CITE_SPLIT_RE.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


# ---------------------------------------------------------------- config
@dataclass(frozen=True)
class Config:
    translit: bool = True
    hop: bool = True
    normalize: bool = False
    dict_sparse: bool = False
    dict_dense: bool = False
    dict_reverse: bool = True
    doc_gloss: bool = False
    prf: bool = False
    cite_rerank: bool = False

    def components(self) -> int:
        return sum(bool(getattr(self, f)) for f in
                   ("normalize", "dict_sparse", "dict_dense", "doc_gloss",
                    "prf", "cite_rerank"))


BASE = Config()  # Sprint04 chosen variant: translit + hop
FULL = Config(normalize=True, dict_sparse=True, dict_dense=True,
              doc_gloss=True, prf=True, cite_rerank=True)
VARIANTS: Dict[str, Config] = {
    "base_sprint04": BASE,
    "add_normalize": replace(BASE, normalize=True),
    "add_dict_sparse": replace(BASE, dict_sparse=True),
    "add_dict_sparse_dense": replace(BASE, dict_sparse=True, dict_dense=True),
    "add_dict_no_reverse": replace(BASE, dict_sparse=True, dict_dense=True,
                                   dict_reverse=False),
    "add_doc_gloss": replace(BASE, doc_gloss=True),
    "add_prf": replace(BASE, prf=True),
    "add_cite_rerank": replace(BASE, cite_rerank=True),
    "dict_plus_cite": replace(BASE, dict_sparse=True, dict_dense=True,
                              cite_rerank=True),
    "dict_plus_prf": replace(BASE, dict_sparse=True, dict_dense=True, prf=True),
    "full": FULL,
    "full_minus_normalize": replace(FULL, normalize=False),
    "full_minus_dict": replace(FULL, dict_sparse=False, dict_dense=False),
    "full_minus_doc_gloss": replace(FULL, doc_gloss=False),
    "full_minus_prf": replace(FULL, prf=False),
    "full_minus_cite_rerank": replace(FULL, cite_rerank=False),
}


def sparse_query_text(query: str, cfg: Config) -> str:
    q = normalize_extra(query) if cfg.normalize else query
    if cfg.dict_sparse:
        q = dictionary_expand(q, reverse=cfg.dict_reverse)
    if cfg.translit:
        q = expand_query(q)
    return q


def dense_query_text(query: str, cfg: Config) -> str:
    q = normalize_extra(query) if cfg.normalize else query
    if cfg.dict_dense:
        q = dictionary_expand(q, reverse=cfg.dict_reverse)
    if cfg.translit:
        q = expand_query(q)
    return q


def gloss_doc_text(doc: Dict[str, Any], cfg: Config) -> str:
    text = f"{doc['citation']} {doc['section_ref']} {doc['text']}"
    if cfg.normalize:
        text = normalize_extra(text)
    if cfg.doc_gloss:
        text = dictionary_expand(text, reverse=True)
        text = expand_query(text)
    return text


# ---------------------------------------------------------------- rerank/prf
DEMOTE_RELATIONS = {"supersedes", "overrules"}


def demoted_ids(edges: Sequence[Dict[str, Any]], docs: Sequence[Dict[str, Any]]) -> set:
    """Doc ids that are target of an explicit supersedes/overrules edge."""
    by_ref: Dict[str, List[str]] = defaultdict(list)
    for d in docs:
        for ref in (d["citation"], d["section_ref"]):
            if ref:
                by_ref[ref].append(d["id"])
    out = set()
    for e in edges:
        if e.get("relation") in DEMOTE_RELATIONS:
            out.update(by_ref.get(e.get("to_ref", ""), []))
    return out


def citation_rerank(ranked: List[Tuple[str, float]], query: str,
                    docs_by_id: Dict[str, Dict[str, Any]], demoted: set,
                    *, demote_by: int = 6) -> List[Tuple[str, float]]:
    """Pin exact-citation docs first; move superseded/overruled docs down.

    Generic signals only: a citation string literally present in the
    query, and explicit labelled supersedes/overrules edges.  No judicial
    treatment is inferred from mere citation.
    """
    if not ranked:
        return ranked
    qlow = (query or "").lower()
    exact = [cid for cid, _ in ranked
             if docs_by_id.get(cid, {}).get("citation")
             and docs_by_id[cid]["citation"].lower() in qlow]
    rest = [(c, s) for c, s in ranked if c not in exact]
    pinned = [(c, s) for c, s in ranked if c in exact]
    # stable demotion: each demoted doc moves demote_by places down
    order = list(rest)
    for cid in [c for c, _ in rest if c in demoted]:
        i = [c for c, _ in order].index(cid)
        item = order.pop(i)
        order.insert(min(len(order), i + demote_by), item)
    return pinned + order


def prf_expand(sparse: SparseBM25, query_text: str,
               ranked: Sequence[Tuple[str, float]], *, top_docs: int = 3,
               max_terms: int = 12) -> str:
    """Append distinctive tokens from top sparse docs (RM-style, 1 round)."""
    q_tokens = set(tokenize_legal_terms(query_text))
    by_id = {d["id"]: i for i, d in enumerate(sparse.docs)}
    scores: Counter = Counter()
    for cid, _ in ranked[:top_docs]:
        i = by_id.get(cid)
        if i is None:
            continue
        for tok, tf in sparse.tf[i].items():
            if tok not in q_tokens and len(tok) > 2:
                scores[tok] += sparse.idf.get(tok, 0.0) * tf
    terms = [t for t, _ in sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:max_terms]]
    return query_text if not terms else f"{query_text} {' '.join(terms)}"


# ---------------------------------------------------------------- engine
class Engine05:
    def __init__(self, docs, edges, doc_vecs):
        self.docs, self.edges, self.doc_vecs = docs, edges, doc_vecs
        self.by_id = {d["id"]: d for d in docs}
        self.by_ref: Dict[str, List[Dict]] = defaultdict(list)
        for d in docs:
            for ref in (d["citation"], d["section_ref"]):
                if ref:
                    self.by_ref[ref].append(d)
        self.demoted = demoted_ids(edges, docs)
        self._sparse_cache: Dict[Tuple[bool, bool], SparseBM25] = {}
        self.graph = TemporalCitationGraphV2()
        for i, e in enumerate(edges):
            self.graph.add_edge(edge_id=f"e{i}", from_ref=e["from_ref"],
                                to_ref=e["to_ref"], relation=e["relation"],
                                court_level="SC_DIVISION_BENCH",
                                valid_from=e.get("valid_from", ""),
                                evidence_chunk_id=e.get("evidence_chunk_id", ""),
                                verified_by="sprint03_synthetic_labelled")

    def sparse_index(self, cfg: Config) -> SparseBM25:
        key = (cfg.normalize, cfg.doc_gloss)
        if key not in self._sparse_cache:
            docs = [dict(d, text=gloss_doc_text(d, cfg), citation="", section_ref="")
                    for d in self.docs]
            self._sparse_cache[key] = SparseBM25(docs)
        return self._sparse_cache[key]

    def rankings(self, q: Dict[str, Any], cfg: Config,
                 q_vec: Sequence[float]) -> Dict[str, List[Tuple[str, float]]]:
        sparse = self.sparse_index(cfg)
        sq = sparse_query_text(q["query"], cfg)
        sp = sparse.rank(sq)
        if cfg.prf:
            sp = sparse.rank(prf_expand(sparse, sq, sp))
        dn = sorted(((d["id"], round(cosine_similarity(q_vec, v), 6))
                     for d, v in zip(self.docs, self.doc_vecs)),
                    key=lambda x: (-x[1], x[0]))[:50]
        exact = [(d["id"], 1.0) for d in self.docs
                 if d["citation"] and d["citation"].lower() in q["query"].lower()]
        fused = hybrid_fuse_and_rerank(query=sq, bm25_ranking=sp, dense_ranking=dn,
                                       exact_ranking=exact,
                                       chunk_lookup=lambda c: self.by_id.get(c), limit=50)
        hy = [(r["chunk_id"], r["rerank_score"]) for r in fused]
        if cfg.cite_rerank:
            hy = citation_rerank(hy, q["query"], self.by_id, self.demoted)
        seeds = [dict(self.by_id[c], id=c) for c, _ in hy[:10]]
        base = {c: round(0.95 - 0.04 * i, 4) for i, (c, _) in enumerate(hy[:10])}
        pipe = run_graph_rag_pipeline(
            graph=self.graph, seed_chunks=seeds,
            chunk_by_ref_fn=lambda ref: [dict(d) for d in self.by_ref.get(ref, [])],
            base_scores=base, as_of_date="2027-01-02")
        gr = [(r["id"], r["graph_adjusted_score"]) for r in pipe["ranked_evidence"]]
        seen = {c for c, _ in gr}
        gr += [(c, s - 1.0) for c, s in hy if c not in seen]
        if cfg.cite_rerank:
            gr = citation_rerank(gr, q["query"], self.by_id, self.demoted)
        if cfg.hop and hop_intent(q["query"]):
            anchor = exact[0][0] if exact else (hy[0][0] if hy else None)
            if anchor:
                aref = self.by_id[anchor]["citation"]
                nbrs = [d["id"] for e in self.edges
                        if e["relation"] in HOP_RELATIONS and e["from_ref"] == aref
                        for d in self.by_ref.get(e["to_ref"], [])]
                gr = apply_hop_boost(gr, anchor, nbrs)
        return {"hybrid": hy, "hybrid_graph": gr}


def evaluate05(queries, cache, corpus_cites) -> Dict[str, Any]:
    out = {}
    for s in ("hybrid", "hybrid_graph"):
        ans = [q for q in queries if q["relevance"]]

        def mean(vals):
            return round(sum(vals) / len(vals), 4) if vals else 0.0

        def block(sub):
            ids = {q["id"]: [c for c, _ in cache[q["id"]][s]] for q in sub}
            return {
                "n": len(sub),
                **{f"recall@{k}": mean([recall_at_k(ids[q["id"]], list(q["relevance"]), k)
                                        for q in sub]) for k in (1, 5, 10)},
                "mrr": mean([reciprocal_rank(ids[q["id"]], list(q["relevance"])) for q in sub]),
                "ndcg@10": mean([ndcg_at_k(ids[q["id"]], q["relevance"]) for q in sub]),
            }

        m = block(ans)
        m["answerable_queries"] = len(ans)
        fab = [q for q in queries if q["category"] == "fabricated_citation"]
        if fab:
            m["fabricated_rejection"] = mean(
                [1.0 if fabricated_citation(q["query"], corpus_cites) else 0.0 for q in fab])
        m["by_language"] = {lang: block([q for q in ans if q["lang"] == lang])
                            for lang in ("en", "pa", "hi")
                            if any(q["lang"] == lang for q in ans)}
        m["by_category"] = {cat: block([q for q in ans if q["category"] == cat])
                            for cat in sorted({q["category"] for q in ans})}
        # flat aliases for Sprint04 comparability
        for lang in ("en", "pa", "hi"):
            if lang in m["by_language"]:
                m[f"recall@1_{lang}"] = m["by_language"][lang]["recall@1"]
        for cat, b in m["by_category"].items():
            m[f"recall@5_{cat}"] = b["recall@5"]
            m[f"recall@1_{cat}"] = b["recall@1"]
        out[s] = m
    return out


def dev_score(metrics: Dict[str, Any]) -> float:
    """Predeclared rule (see module docstring)."""
    g, h = metrics["hybrid_graph"], metrics["hybrid"]
    cross = g["by_category"].get("cross_lingual", {}).get("recall@5", 0.0)
    return round(0.50 * (g["recall@1"] + g["recall@5"] + g["mrr"]) / 3
                 + 0.25 * cross + 0.25 * h.get("recall@1_pa", 0.0), 6)


def frozen_hashes() -> Dict[str, str]:
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    return {name: hashlib.sha256((DATA / name).read_bytes()).hexdigest()
            for name in manifest["sha256"]}


def run(write_results: bool = True) -> Dict[str, Any]:
    t0 = time.time()
    hashes_before = frozen_hashes()
    docs, eval_q, dev_q, edges, manifest = load_dataset()  # hash-verifies frozen
    assert hashes_before == manifest["sha256"], "frozen hash mismatch before run"
    sprint04 = json.loads((DATA / "sprint04_results.json").read_text(encoding="utf-8"))
    corpus_cites = {d["citation"].strip().lower() for d in docs if d["citation"]}

    # Phase 1 (dev only): embed corpus + every distinct dev dense-query text.
    dev_texts: Dict[Tuple[str, str], str] = {}
    for name, cfg in VARIANTS.items():
        for q in dev_q:
            dev_texts[(name, q["id"])] = dense_query_text(q["query"], cfg)
    uniq = sorted(set(dev_texts.values()))
    texts = [f"{d['citation']} {d['section_ref']} {d['text']}" for d in docs] + uniq
    kinds = ["passage"] * len(docs) + ["query"] * len(uniq)
    vecs, dense_dev = dense_vectors(texts, kinds)
    doc_vecs = vecs[:len(docs)]
    vec_by_text = dict(zip(uniq, vecs[len(docs):]))
    engine = Engine05(docs, edges, doc_vecs)

    dev_variants = {}
    for name, cfg in VARIANTS.items():
        cache = {q["id"]: engine.rankings(q, cfg, vec_by_text[dev_texts[(name, q["id"])]])
                 for q in dev_q}
        dev_variants[name] = evaluate05(dev_q, cache, corpus_cites)
    order = list(VARIANTS)
    chosen = max(order, key=lambda v: (dev_score(dev_variants[v]),
                                       -VARIANTS[v].components(), -order.index(v)))
    cfg = VARIANTS[chosen]

    # Phase 2: single frozen measurement, chosen variant only.  Eval query
    # vectors are computed only now, after selection, for the chosen config.
    eval_texts = [dense_query_text(q["query"], cfg) for q in eval_q]
    evecs, dense_eval = dense_vectors(eval_texts, ["query"] * len(eval_q))
    eval_cache = {q["id"]: engine.rankings(q, cfg, v) for q, v in zip(eval_q, evecs)}
    eval_metrics = evaluate05(eval_q, eval_cache, corpus_cites)

    hashes_after = frozen_hashes()
    assert hashes_after == manifest["sha256"], "frozen hash mismatch after run"
    s04 = sprint04["frozen_eval_162_chosen_variant_only"]
    results = {
        "benchmark": "lexagent_sprint05_punjabi_retrieval_graph",
        "publication_allowed": False, "gate0_status": "OPEN", "level_a_count": 0,
        "human_review": "0/162 frozen eval",
        "frozen_manifest_sha256": manifest["sha256"],
        "frozen_hashes_unchanged": hashes_before == hashes_after == manifest["sha256"],
        "dense_dev_phase": dense_dev,
        "dense_eval_phase": dense_eval,
        "dev_selection": {
            "rule": "0.50*mean(graph R@1,R@5,MRR)+0.25*graph cross_lingual R@5"
                    "+0.25*hybrid R@1_pa on dev 36 (answerable 30); "
                    "tie-break fewer components then declaration order",
            "scores": {v: dev_score(dev_variants[v]) for v in VARIANTS},
            "chosen_variant": chosen,
            "chosen_config": {f: getattr(cfg, f) for f in cfg.__dataclass_fields__},
            "variants_dev_metrics": dev_variants,
            "eval_used_for_tuning": False,
            "frozen_measurements": 1,
        },
        "frozen_eval_162_chosen_variant_only": eval_metrics,
        "sprint04_eval_for_comparison": s04,
        "delta_vs_sprint04": {
            s: {k: round(eval_metrics[s][k] - s04[s][k], 4)
                for k in ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10")}
            for s in ("hybrid", "hybrid_graph")},
        "runtime_s": round(time.time() - t0, 2),
        "peak_rss_mb_parent": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
    }
    if write_results:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "sprint05_results.json").write_text(
            json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return results


if __name__ == "__main__":
    r = run()
    slim = {k: r[k] for k in ("dense_dev_phase", "dense_eval_phase",
                              "frozen_hashes_unchanged", "runtime_s",
                              "peak_rss_mb_parent", "delta_vs_sprint04")}
    slim["dev_scores"] = r["dev_selection"]["scores"]
    slim["chosen"] = r["dev_selection"]["chosen_variant"]
    for s in ("hybrid", "hybrid_graph"):
        m = r["frozen_eval_162_chosen_variant_only"][s]
        slim[s] = {k: m[k] for k in ("recall@1", "recall@5", "recall@10", "mrr",
                                     "ndcg@10", "recall@1_pa", "recall@1_en",
                                     "recall@1_hi")}
        slim[s]["cross_lingual"] = m["by_category"]["cross_lingual"]
    print(json.dumps(slim, indent=2, ensure_ascii=False))
