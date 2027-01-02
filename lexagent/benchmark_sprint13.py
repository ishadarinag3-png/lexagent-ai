"""Sprint 13 Lane C: independent held-out benchmark + frozen ablations.

Strict Rs.0, offline, deterministic, stdlib-only.  No live/paid API, no
commit/push/deploy, ``publication_allowed=False``, Gate 0 OPEN, Level A 0.
Human validation: 0/216 (agent-authored scenarios + gold; engineering
signal only, never legal accuracy).

Freeze protocol (same discipline as Sprint08/10): ``--build`` writes the
dataset + SHA256 manifest FIRST with ``evaluation_status_at_freeze:
not_evaluated``.  All system parameters below are predeclared constants
authored before evaluation; nothing is tuned on this set.  ``--evaluate``
verifies the frozen hash, then runs the ablations once.  A rerun after a
code change is a regression run and must be disclosed as such.

Corpus: the authenticated 32-doc v-next corpus already in the repo --
Sprint06 authentic 22 (exact substrings of Gate 0 register excerpts /
Sprint01 fixture Art.14/21) + Sprint08 destination 10 (official-primary
Art.141/227, e-Gazette RBD 2026, P&H HC jurisdiction page, quoted CPC
s.26(2)/s.35).  Authenticity status is carried per doc, never upgraded.
No new corpus doc, no synthetic provision text.  Questions whose answer
needs text absent from these 32 docs (fees, BNSS s.14(1) operative text,
IEA s.65B, SRA Ch.II, Order VI Rule 15A form contents, truncated tails)
are abstention/unanswerable cases.

Repo patterns relied on (interface only; this module imports NOTHING
from the repo, stdlib only -- see docs/SPRINT13-BENCHMARK.md):
  * corpus jsonl rows: id/citation/section_ref/text/source_id/
    authenticity_status (data/benchmark_auth_sprint06/corpus.jsonl,
    data/graph_sprint08/destination_corpus.jsonl);
  * graph retrieval pairs: from_doc/to_doc/family/status/edge_id
    (data/graph_sprint08/graph_sprint08.json ``retrieval_doc_pairs``;
    only status == "verified" pairs enter GraphRAG, candidate pairs are
    a labelled sensitivity row);
  * prior query jsonl rows: id/query (semantic-dedup audit);
  * dictionary-expansion + citation-rerank + selective graph expansion
    concepts from retrieval_sprint05 / benchmark_sprint06, reimplemented
    here in stdlib (no e5/dense model and no cross-encoder is run, so
    none is claimed; the reranker is citation-aware and labelled so).

Systems (frozen ablations, identical corpus/queries/decision floor):
  baseline_lexagent_bm25   raw-query BM25 (LexAgent-style sparse only;
                           NOT the full production pipeline, no dense)
  hybrid_rrf_dictionary    RRF(k=60) of BM25-raw + BM25-dictionary +
                           char-ngram TF-IDF-dictionary
  hybrid_plus_citation_rerank  hybrid + citation-aware rerank (executed)
  hybrid_rerank_graph_selective  + verified-edge graph expansion, only
                           on textual linked-provision intent
  hybrid_rerank_graph_always_on  sensitivity: graph always on
  corrective_adaptive      selective graph + corrective second pass and
                           generic abstention guards (fabricated citation,
                           missing-evidence slots, jurisdiction mismatch,
                           false-premise markers); guards use query text
                           only, never gold/category fields.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import resource
import time
import tracemalloc
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

REPO = Path(__file__).resolve().parent.parent
# Repo convention is data/<name>_sprintXX/ (benchmark_auth_sprint06,
# challenge_sprint08, sprint10_challenge); there is no datasets/ tree.
DATA = REPO / "data" / "benchmark_sprint13"
CORPUS_FILES = [
    "data/benchmark_auth_sprint06/corpus.jsonl",
    "data/graph_sprint08/destination_corpus.jsonl",
]
GRAPH_FILE = "data/graph_sprint08/graph_sprint08.json"
PRIOR_SETS = [
    "data/benchmark160/dev_queries.jsonl",
    "data/benchmark160/eval_queries.jsonl",
    "data/benchmark_auth_sprint06/dev_queries.jsonl",
    "data/benchmark_auth_sprint06/eval_queries.jsonl",
    "data/fp_challenge_sprint07/challenge_queries.jsonl",
    "data/challenge_sprint08/challenge_queries.jsonl",
    "data/sprint09_challenge/challenge_queries.jsonl",
    "data/sprint10_dev/dev_queries.jsonl",
    "data/sprint10_challenge/challenge_queries.jsonl",
]
LANE_A_CANDIDATES = ["lexagent/graph_sprint13.py",
                     "lexagent/legal_intelligence_sprint13.py"]

# Predeclared parameters (fixed before freeze/evaluation; not tuned).
RRF_K = 60
GRAPH_DECAY = {"citation": 0.92, "structural": 0.92, "amendment": 0.90,
               "hierarchy": 0.88, "saving": 0.92, "temporal": 0.88,
               "repeal": 0.88, "treatment": 0.80}
CITATION_BOOST = 0.05          # exact citation string in query
SECTION_BOOST = 0.02           # section/article number token match
HISTORICAL_DEMOTE = 0.03       # 1928 doc when query asks current position
DECISION_FLOOR = 0.0           # answer iff top score > floor and no guard

# --------------------------------------------------------------- dictionary
# General PA/HI -> English legal glosses (retrieval aid, never evidence).
# Authored for this benchmark from general legal usage; applied to the
# query only.  Longest source first so multi-word terms win.
_DICTIONARY: Tuple[Tuple[str, str], ...] = (
    ("ਕੈਵੀਏਟ", "caveat"), ("कैविएट", "caveat"),
    ("ਰਜਿਸਟ੍ਰੇਸ਼ਨ", "registration registered"), ("पंजीकरण", "registration registered"),
    ("ਤੋਹਫ਼ਾ", "gift"), ("दान", "gift"),
    ("ਅਚੱਲ ਜਾਇਦਾਦ", "immovable property"), ("अचल संपत्ति", "immovable property"),
    ("ਇਕਰਾਰਨਾਮਾ", "contract agreement"), ("अनुबंध", "contract agreement"),
    ("ਕਬਜ਼ਾ", "possession"), ("कब्जा", "possession"),
    ("ਅੰਸ਼ਕ ਪਾਲਣਾ", "part performance"), ("आंशिक पालन", "part performance"),
    ("ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ", "electronic record"), ("इलेक्ट्रॉनिक रिकॉर्ड", "electronic record"),
    ("ਸਰਟੀਫਿਕੇਟ", "certificate"), ("प्रमाणपत्र", "certificate"),
    ("ਸਵੀਕਾਰ", "admission admissible"), ("स्वीकार", "admission admissible"),
    ("ਰੱਦ", "repealed repeal"), ("निरसित", "repealed repeal"),
    ("ਲੰਬਿਤ", "pending"), ("लंबित", "pending"),
    ("ਅਪੀਲ", "appeal"), ("अपील", "appeal"),
    ("ਮਿਆਦ", "limitation period prescribed"), ("परिसीमा", "limitation period prescribed"),
    ("ਕਾਫ਼ੀ ਕਾਰਨ", "sufficient cause"), ("पर्याप्त कारण", "sufficient cause"),
    ("ਕਾਪੀਰਾਈਟ", "copyright"), ("कॉपीराइट", "copyright"),
    ("ਫੈਸਲਾ", "judgement judgment order"), ("निर्णय", "judgement judgment order"),
    ("ਗਜ਼ਟ", "gazette"), ("राजपत्र", "gazette"),
    ("ਅਨੁਵਾਦ", "translation"), ("अनुवाद", "translation"),
    ("ਵਪਾਰਕ", "commercial"), ("वाणिज्यिक", "commercial"),
    ("ਹਲਫ਼ਨਾਮਾ", "affidavit"), ("शपथपत्र", "affidavit"),
    ("ਖਰਚੇ", "costs"), ("खर्च", "costs"),
    ("ਅਧੀਨ ਜੱਜ", "subordinate judges"), ("अधीनस्थ न्यायाधीश", "subordinate judges"),
    ("ਖੇਤਰੀ", "territorial territory"), ("क्षेत्रीय", "territorial territory"),
    ("ਬਰਾਬਰੀ", "equality equal"), ("समता", "equality equal"),
    ("ਨਿੱਜੀ ਆਜ਼ਾਦੀ", "personal liberty life"), ("व्यक्तिगत स्वतंत्रता", "personal liberty life"),
    ("ਜਨਮ", "birth"), ("जन्म", "birth"),
    ("ਮੌਤ", "death"), ("मृत्यु", "death"),
    ("ਮੈਜਿਸਟ੍ਰੇਟ", "magistrate"), ("मजिस्ट्रेट", "magistrate"),
    ("ਦੇਰੀ", "delayed delay"), ("देरी", "delayed delay"),
    ("ਫੀਸ", "fee"), ("शुल्क", "fee"),
    ("ਨਿਗਰਾਨੀ", "superintendence"), ("अधीक्षण", "superintendence"),
    ("ਬੰਧਨਕਾਰੀ", "binding"), ("बाध्यकारी", "binding"),
    ("ਸੁਪਰੀਮ ਕੋਰਟ", "supreme court"), ("सुप्रीम कोर्ट", "supreme court"),
    ("ਹਾਈ ਕੋਰਟ", "high court"), ("उच्च न्यायालय", "high court"),
    ("ਅਦਾਲਤ", "court"), ("अदालत", "court"),
    ("ਦਸਤਾਵੇਜ਼", "document instrument"), ("दस्तावेज़", "document instrument"),
    ("ਸਬੂਤ", "evidence"), ("साक्ष्य", "evidence"),
    ("ਅਧਿਕਾਰ ਖੇਤਰ", "jurisdiction"), ("क्षेत्राधिकार", "jurisdiction"),
    ("ਸੋਧ", "amendment amended substituted"), ("संशोधन", "amendment amended substituted"),
    ("ਵਿਸ਼ੇਸ਼ ਪਾਲਣਾ", "specific performance"), ("विनिर्दिष्ट पालन", "specific performance"),
    ("ਸਹਾਇਕ ਲੈਣ-ਦੇਣ", "collateral transaction"), ("संपार्श्विक लेनदेन", "collateral transaction"),
    ("ਧਾਰਾ", "section"), ("धारा", "section"),
    ("ਸੰਵਿਧਾਨ", "constitution"), ("संविधान", "constitution"),
    ("ਕਾਨੂੰਨ", "law act"), ("कानून", "law act"),
    ("ਸੁਣਵਾਈ", "hearing"), ("सुनवाई", "hearing"),
    ("ਅਰਜ਼ੀ", "application"), ("आवेदन", "application"),
    ("ਨੱਬੇ ਦਿਨ", "ninety days"), ("नब्बे दिन", "ninety days"),
    ("ਇੱਕ ਸਾਲ", "one year"), ("एक साल", "one year"),
    ("ਦੋ ਸਾਲ", "two years"), ("दो साल", "two years"),
    ("ਸੌ ਰੁਪਏ", "one hundred rupees"), ("सौ रुपये", "one hundred rupees"),
    ("ਮੌਜੂਦਾ", "current"), ("वर्तमान", "current"),
    ("ਇਤਿਹਾਸਕ", "historical"), ("ऐतिहासिक", "historical"),
)
_DICT_SORTED = sorted(_DICTIONARY, key=lambda kv: -len(kv[0]))


def dictionary_expand(text: str) -> str:
    added: List[str] = []
    seen = set()
    for src, gloss in _DICT_SORTED:
        if src in (text or ""):
            for tok in gloss.split():
                if tok not in seen:
                    seen.add(tok)
                    added.append(tok)
    return text if not added else f"{text} {' '.join(added)}"


# ------------------------------------------------------------------ corpus
def load_corpus() -> List[Dict[str, Any]]:
    docs: List[Dict[str, Any]] = []
    for rel in CORPUS_FILES:
        for line in (REPO / rel).read_text(encoding="utf-8").splitlines():
            if line.strip():
                docs.append(json.loads(line))
    ids = [d["id"] for d in docs]
    assert len(ids) == len(set(ids)) == 32, (len(ids), len(set(ids)))
    for d in docs:  # stored text hash must match the stored text
        assert hashlib.sha256(d["text"].encode("utf-8")).hexdigest() == d["text_sha256"], d["id"]
        assert d.get("publication_allowed") is False, d["id"]
    return docs


def load_graph_pairs() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    graph = json.loads((REPO / GRAPH_FILE).read_text(encoding="utf-8"))
    pairs = graph["retrieval_doc_pairs"]
    verified = [p for p in pairs if p["status"] == "verified"]
    candidate = [p for p in pairs if p["status"] != "verified"]
    return verified, candidate


# ------------------------------------------------------- proposition cores
# doc_id -> (EN, PA, HI) query-side core phrase.  Authored paraphrase
# phrases, never corpus text and never evidence of law.
_CORES: Dict[str, Tuple[str, str, str]] = {
    "auth_cpc_148a_1": ("lodging a caveat when an application is expected in a suit",
                        "ਮੁਕੱਦਮੇ ਵਿੱਚ ਅਰਜ਼ੀ ਦੀ ਉਮੀਦ ਹੋਣ 'ਤੇ ਕੈਵੀਏਟ ਦਾਇਰ ਕਰਨਾ",
                        "वाद में आवेदन की आशंका पर कैविएट दाखिल करना"),
    "auth_cpc_148a_5": ("how long a caveat remains in force after lodging",
                        "ਕੈਵੀਏਟ ਦਾਇਰ ਕਰਨ ਤੋਂ ਬਾਅਦ ਕਿੰਨੀ ਦੇਰ ਲਾਗੂ ਰਹਿੰਦੀ ਹੈ",
                        "कैविएट दाखिल करने के बाद कितनी देर लागू रहती है"),
    "auth_reg_17_1": ("compulsory registration of gift instruments of immovable property",
                      "ਅਚੱਲ ਜਾਇਦਾਦ ਦੇ ਤੋਹਫ਼ਾ ਦਸਤਾਵੇਜ਼ ਦੀ ਲਾਜ਼ਮੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ",
                      "अचल संपत्ति के दान दस्तावेज़ का अनिवार्य पंजीकरण"),
    "auth_reg_17_1a": ("registration of transfer contracts executed after the 2001 amendment",
                       "2001 ਸੋਧ ਤੋਂ ਬਾਅਦ ਕੀਤੇ ਤਬਾਦਲਾ ਇਕਰਾਰਨਾਮੇ ਦੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ",
                       "2001 संशोधन के बाद किए हस्तांतरण अनुबंध का पंजीकरण"),
    "auth_reg_49": ("effect of non-registration on immovable property and evidence",
                    "ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਨਾ ਹੋਣ ਦਾ ਅਚੱਲ ਜਾਇਦਾਦ ਅਤੇ ਸਬੂਤ 'ਤੇ ਅਸਰ",
                    "पंजीकरण न होने का अचल संपत्ति और साक्ष्य पर प्रभाव"),
    "auth_reg_49_proviso": ("unregistered document as evidence of a collateral transaction",
                            "ਬਿਨਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦਸਤਾਵੇਜ਼ ਸਹਾਇਕ ਲੈਣ-ਦੇਣ ਦੇ ਸਬੂਤ ਵਜੋਂ",
                            "बिना पंजीकरण दस्तावेज़ संपार्श्विक लेनदेन के साक्ष्य के रूप में"),
    "auth_tpa_53a": ("part performance where the transferee took possession under a signed writing",
                     "ਅੰਸ਼ਕ ਪਾਲਣਾ ਜਿੱਥੇ ਤਬਾਦਲਾ ਲੈਣ ਵਾਲੇ ਨੇ ਹਸਤਾਖਰ ਲਿਖਤ ਹੇਠ ਕਬਜ਼ਾ ਲਿਆ",
                     "आंशिक पालन जहाँ अंतरिती ने हस्ताक्षरित लिखत के तहत कब्जा लिया"),
    "auth_bsa_63_1": ("computer output deemed a document and admissible without the original",
                      "ਕੰਪਿਊਟਰ ਆਉਟਪੁੱਟ ਦਸਤਾਵੇਜ਼ ਮੰਨਿਆ ਅਤੇ ਅਸਲ ਬਿਨਾਂ ਸਵੀਕਾਰ",
                      "कंप्यूटर आउटपुट दस्तावेज़ माना और मूल बिना स्वीकार"),
    "auth_bsa_63_4": ("certificate submitted with an electronic record at each instance of admission",
                      "ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਨਾਲ ਹਰ ਸਵੀਕਾਰ ਮੌਕੇ ਸਰਟੀਫਿਕੇਟ ਪੇਸ਼ ਕਰਨਾ",
                      "इलेक्ट्रॉनिक रिकॉर्ड के साथ हर स्वीकार अवसर पर प्रमाणपत्र पेश करना"),
    "auth_bsa_170_1": ("repeal of the Indian Evidence Act 1872",
                       "Indian Evidence Act 1872 ਦਾ ਰੱਦ ਹੋਣਾ",
                       "Indian Evidence Act 1872 का निरसित होना"),
    "auth_bsa_170_2": ("pending trial or appeal dealt with under the old Evidence Act",
                       "ਲੰਬਿਤ ਮੁਕੱਦਮਾ ਜਾਂ ਅਪੀਲ ਪੁਰਾਣੇ ਸਬੂਤ ਕਾਨੂੰਨ ਹੇਠ ਨਜਿੱਠਣਾ",
                       "लंबित मुकदमा या अपील पुराने साक्ष्य कानून के तहत निपटना"),
    "auth_lim_5": ("admitting an appeal after the prescribed period for sufficient cause",
                   "ਕਾਫ਼ੀ ਕਾਰਨ 'ਤੇ ਨਿਰਧਾਰਤ ਮਿਆਦ ਤੋਂ ਬਾਅਦ ਅਪੀਲ ਸਵੀਕਾਰ ਕਰਨਾ",
                   "पर्याप्त कारण पर निर्धारित परिसीमा के बाद अपील स्वीकार करना"),
    "auth_lim_5_expl": ("being misled by a High Court order in computing the prescribed period",
                        "ਮਿਆਦ ਗਿਣਨ ਵਿੱਚ ਹਾਈ ਕੋਰਟ ਦੇ ਹੁਕਮ ਨਾਲ ਭੁਲੇਖਾ ਪੈਣਾ",
                        "परिसीमा गिनने में उच्च न्यायालय के आदेश से भ्रम होना"),
    "auth_copy_52_q1": ("reproduction of Official Gazette matter except a legislative Act",
                        "ਵਿਧਾਨਕ ਐਕਟ ਛੱਡ ਕੇ ਸਰਕਾਰੀ ਗਜ਼ਟ ਸਮੱਗਰੀ ਦਾ ਮੁੜ ਪ੍ਰਕਾਸ਼ਨ",
                        "विधायी अधिनियम छोड़कर शासकीय राजपत्र सामग्री का पुनरुत्पादन"),
    "auth_copy_52_q2": ("reproduction of a legislative Act together with commentary",
                        "ਟਿੱਪਣੀ ਸਮੇਤ ਵਿਧਾਨਕ ਐਕਟ ਦਾ ਮੁੜ ਪ੍ਰਕਾਸ਼ਨ",
                        "टिप्पणी सहित विधायी अधिनियम का पुनरुत्पादन"),
    "auth_copy_52_q4": ("reproduction of a court judgement unless publication is prohibited",
                        "ਅਦਾਲਤ ਦੇ ਫੈਸਲੇ ਦਾ ਮੁੜ ਪ੍ਰਕਾਸ਼ਨ ਜਦ ਤੱਕ ਰੋਕ ਨਾ ਹੋਵੇ",
                        "अदालत के निर्णय का पुनरुत्पादन जब तक रोक न हो"),
    "auth_copy_52_r": ("translation of a legislative Act in an Indian language",
                       "ਵਿਧਾਨਕ ਐਕਟ ਦਾ ਭਾਰਤੀ ਭਾਸ਼ਾ ਵਿੱਚ ਅਨੁਵਾਦ",
                       "विधायी अधिनियम का भारतीय भाषा में अनुवाद"),
    "auth_comm_sched_1": ("commercial affidavit form under Order VI Rule 15A in the Schedule",
                          "Schedule ਵਿੱਚ Order VI Rule 15A ਹੇਠ ਵਪਾਰਕ ਹਲਫ਼ਨਾਮੇ ਦਾ ਫਾਰਮ",
                          "Schedule में Order VI Rule 15A के तहत वाणिज्यिक शपथपत्र का प्रारूप"),
    "auth_comm_sched_2": ("court discretion over commercial costs quantum and timing in the Schedule",
                          "Schedule ਵਿੱਚ ਵਪਾਰਕ ਖਰਚੇ ਦੀ ਮਾਤਰਾ ਅਤੇ ਸਮੇਂ ਬਾਰੇ ਅਦਾਲਤ ਦਾ ਵਿਵੇਕ",
                          "Schedule में वाणिज्यिक खर्च की मात्रा और समय पर अदालत का विवेक"),
    "auth_punjab_notif_1928": ("the 1928 notification on classes of Subordinate Judges in Punjab",
                               "ਪੰਜਾਬ ਵਿੱਚ ਅਧੀਨ ਜੱਜ ਦੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਬਾਰੇ 1928 ਦਾ ਨੋਟੀਫਿਕੇਸ਼ਨ",
                               "पंजाब में अधीनस्थ न्यायाधीश के वर्गों पर 1928 की अधिसूचना"),
    "auth_const_art14": ("equality before the law within the territory of India",
                         "ਭਾਰਤ ਦੇ ਖੇਤਰ ਅੰਦਰ ਕਾਨੂੰਨ ਸਾਹਮਣੇ ਬਰਾਬਰੀ",
                         "भारत के क्षेत्र के भीतर कानून के समक्ष समता"),
    "auth_const_art21": ("deprivation of life or personal liberty only by procedure established by law",
                         "ਜੀਵਨ ਜਾਂ ਨਿੱਜੀ ਆਜ਼ਾਦੀ ਸਿਰਫ਼ ਕਾਨੂੰਨੀ ਪ੍ਰਕਿਰਿਆ ਨਾਲ ਖੋਹਣਾ",
                         "जीवन या व्यक्तिगत स्वतंत्रता केवल कानूनी प्रक्रिया से छीनना"),
    "dest_const_art141": ("law declared by the Supreme Court binding on all courts",
                          "ਸੁਪਰੀਮ ਕੋਰਟ ਵੱਲੋਂ ਘੋਸ਼ਿਤ ਕਾਨੂੰਨ ਸਭ ਅਦਾਲਤਾਂ 'ਤੇ ਬੰਧਨਕਾਰੀ",
                          "सुप्रीम कोर्ट द्वारा घोषित कानून सभी अदालतों पर बाध्यकारी"),
    "dest_const_art227_1": ("High Court superintendence over courts and tribunals in its territories",
                            "ਹਾਈ ਕੋਰਟ ਦੀ ਆਪਣੇ ਖੇਤਰ ਦੀਆਂ ਅਦਾਲਤਾਂ ਅਤੇ ਟ੍ਰਿਬਿਊਨਲਾਂ 'ਤੇ ਨਿਗਰਾਨੀ",
                            "उच्च न्यायालय का अपने क्षेत्र की अदालतों और अधिकरणों पर अधीक्षण"),
    "dest_const_art227_4": ("no superintendence over Armed Forces courts or tribunals",
                            "ਹਥਿਆਰਬੰਦ ਫੋਰਸਾਂ ਦੀਆਂ ਅਦਾਲਤਾਂ 'ਤੇ ਨਿਗਰਾਨੀ ਨਹੀਂ",
                            "सशस्त्र बलों की अदालतों पर अधीक्षण नहीं"),
    "dest_phhc_art227": ("Punjab and Haryana High Court superintendence over subordinate courts and returns",
                         "ਪੰਜਾਬ ਅਤੇ ਹਰਿਆਣਾ ਹਾਈ ਕੋਰਟ ਦੀ ਅਧੀਨ ਅਦਾਲਤਾਂ 'ਤੇ ਨਿਗਰਾਨੀ ਅਤੇ ਰਿਟਰਨ",
                         "पंजाब और हरियाणा उच्च न्यायालय का अधीनस्थ अदालतों पर अधीक्षण और रिटर्न"),
    "dest_phhc_subordinate_civil": ("unlimited pecuniary jurisdiction of civil judges in Punjab Haryana and Chandigarh",
                                    "ਪੰਜਾਬ ਹਰਿਆਣਾ ਅਤੇ ਚੰਡੀਗੜ੍ਹ ਵਿੱਚ ਸਿਵਲ ਜੱਜਾਂ ਦਾ ਅਸੀਮ ਮਾਲੀ ਅਧਿਕਾਰ ਖੇਤਰ",
                                    "पंजाब हरियाणा और चंडीगढ़ में सिविल न्यायाधीशों का असीम आर्थिक क्षेत्राधिकार"),
    "dest_rbd_amdt12_s2": ("the 2026 amendment substituting sub-sections in section 13",
                           "ਧਾਰਾ 13 ਵਿੱਚ ਉਪ-ਧਾਰਾਵਾਂ ਬਦਲਣ ਵਾਲੀ 2026 ਸੋਧ",
                           "धारा 13 में उप-धाराएं बदलने वाला 2026 संशोधन"),
    "dest_rbd_13_3_2026": ("delayed birth registration after one year but within two years by a District or Executive Magistrate",
                           "ਇੱਕ ਸਾਲ ਤੋਂ ਬਾਅਦ ਪਰ ਦੋ ਸਾਲ ਅੰਦਰ ਜ਼ਿਲ੍ਹਾ ਜਾਂ ਕਾਰਜਕਾਰੀ ਮੈਜਿਸਟ੍ਰੇਟ ਵੱਲੋਂ ਦੇਰੀ ਨਾਲ ਜਨਮ ਰਜਿਸਟ੍ਰੇਸ਼ਨ",
                           "एक साल के बाद पर दो साल के भीतर जिला या कार्यकारी मजिस्ट्रेट द्वारा देरी से जन्म पंजीकरण"),
    "dest_rbd_13_3a_2026": ("delayed birth registration after two years by a Judicial Magistrate first class",
                            "ਦੋ ਸਾਲ ਤੋਂ ਬਾਅਦ ਪਹਿਲੀ ਸ਼੍ਰੇਣੀ ਨਿਆਂਇਕ ਮੈਜਿਸਟ੍ਰੇਟ ਵੱਲੋਂ ਦੇਰੀ ਨਾਲ ਜਨਮ ਰਜਿਸਟ੍ਰੇਸ਼ਨ",
                            "दो साल के बाद प्रथम श्रेणी न्यायिक मजिस्ट्रेट द्वारा देरी से जन्म पंजीकरण"),
    "dest_cpc_26_2_proviso_commercial": ("the quoted proviso that a commercial affidavit follow Order VI Rule 15A",
                                         "ਹਵਾਲਾ ਦਿੱਤਾ ਪ੍ਰਾਵਧਾਨ ਕਿ ਵਪਾਰਕ ਹਲਫ਼ਨਾਮਾ Order VI Rule 15A ਅਨੁਸਾਰ ਹੋਵੇ",
                                         "उद्धृत परंतुक कि वाणिज्यिक शपथपत्र Order VI Rule 15A अनुसार हो"),
    "dest_cpc_35_commercial": ("the quoted substituted costs section for a commercial dispute",
                               "ਵਪਾਰਕ ਵਿਵਾਦ ਲਈ ਹਵਾਲਾ ਦਿੱਤੀ ਬਦਲੀ ਖਰਚੇ ਵਾਲੀ ਧਾਰਾ",
                               "वाणिज्यिक विवाद के लिए उद्धृत प्रतिस्थापित खर्च वाली धारा"),
}
_LANG_IDX = {"en": 0, "pa": 1, "hi": 2}

# Scenario table: (category, expected, relevance{doc:grade}, grounding docs,
# proposition slug, frame_key, core doc ids in order, extra literal per lang)
# Frames are category templates; cores fill {a}/{b}; extra fills {x}.
_FRAMES: Dict[str, Dict[str, Tuple[str, str]]] = {
    "multi_hop": {
        "en": ("Read together, how do {a} and {b} connect, and which linked provisions govern both steps?",
               "Starting from {a}, trace the linked provision on {b}; what must the court consider together?"),
        "pa": ("ਇਕੱਠੇ ਪੜ੍ਹ ਕੇ, {a} ਅਤੇ {b} ਕਿਵੇਂ ਜੁੜਦੇ ਹਨ, ਅਤੇ ਕਿਹੜੀਆਂ ਜੁੜੀਆਂ ਵਿਵਸਥਾਵਾਂ ਦੋਵੇਂ ਕਦਮਾਂ ਨੂੰ ਨਿਯੰਤਰਿਤ ਕਰਦੀਆਂ ਹਨ?",
               "{a} ਤੋਂ ਸ਼ੁਰੂ ਕਰਕੇ, {b} ਬਾਰੇ ਜੁੜੀ ਵਿਵਸਥਾ ਲੱਭੋ; ਅਦਾਲਤ ਨੂੰ ਇਕੱਠੇ ਕੀ ਵੇਖਣਾ ਚਾਹੀਦਾ ਹੈ?"),
        "hi": ("एक साथ पढ़कर, {a} और {b} कैसे जुड़ते हैं, और कौन से जुड़े प्रावधान दोनों चरणों को नियंत्रित करते हैं?",
               "{a} से शुरू करके, {b} पर जुड़ा प्रावधान खोजें; अदालत को एक साथ क्या देखना चाहिए?"),
    },
    "temporal_answer": {
        "en": ("On timing alone: what is the position about {a}?",
               "A clerk asks about the time limit or commencement point for {a}; which provision answers?"),
        "pa": ("ਸਿਰਫ਼ ਸਮੇਂ ਬਾਰੇ: {a} ਬਾਰੇ ਕੀ ਸਥਿਤੀ ਹੈ?",
               "ਇੱਕ ਕਲਰਕ {a} ਦੀ ਸਮਾਂ ਸੀਮਾ ਜਾਂ ਸ਼ੁਰੂਆਤ ਬਾਰੇ ਪੁੱਛਦਾ ਹੈ; ਕਿਹੜੀ ਵਿਵਸਥਾ ਜਵਾਬ ਦਿੰਦੀ ਹੈ?"),
        "hi": ("केवल समय पर: {a} के बारे में क्या स्थिति है?",
               "एक क्लर्क {a} की समय सीमा या प्रारंभ बिंदु पूछता है; कौन सा प्रावधान उत्तर देता है?"),
    },
    "temporal_abstain": {
        "en": ("Confirm from the corpus that {x} changed the rule on {a}, with its exact effective date.",
               "State the exact commencement date and amending instrument by which {x} altered {a}."),
        "pa": ("ਕਾਰਪਸ ਤੋਂ ਪੁਸ਼ਟੀ ਕਰੋ ਕਿ {x} ਨੇ {a} ਦਾ ਨਿਯਮ ਬਦਲਿਆ, ਸਹੀ ਲਾਗੂ ਤਾਰੀਖ਼ ਸਮੇਤ।",
               "ਸਹੀ ਸ਼ੁਰੂਆਤ ਤਾਰੀਖ਼ ਅਤੇ ਸੋਧ ਸਾਧਨ ਦੱਸੋ ਜਿਸ ਨਾਲ {x} ਨੇ {a} ਬਦਲਿਆ।"),
        "hi": ("कॉर्पस से पुष्टि करें कि {x} ने {a} का नियम बदला, सही लागू तारीख सहित।",
               "सही प्रारंभ तारीख और संशोधन साधन बताएं जिससे {x} ने {a} बदला।"),
    },
    "jurisdictional_answer": {
        "en": ("Which territory or forum does the rule on {a} cover?",
               "For jurisdictional scope, where does {a} apply according to the text?"),
        "pa": ("{a} ਦਾ ਨਿਯਮ ਕਿਹੜੇ ਖੇਤਰ ਜਾਂ ਫੋਰਮ ਨੂੰ ਕਵਰ ਕਰਦਾ ਹੈ?",
               "ਅਧਿਕਾਰ ਖੇਤਰ ਲਈ, ਪਾਠ ਅਨੁਸਾਰ {a} ਕਿੱਥੇ ਲਾਗੂ ਹੁੰਦਾ ਹੈ?"),
        "hi": ("{a} का नियम किस क्षेत्र या फोरम को कवर करता है?",
               "क्षेत्राधिकार के लिए, पाठ अनुसार {a} कहाँ लागू होता है?"),
    },
    "jurisdictional_abstain": {
        "en": ("What is the {x}-specific rule, fee and forum for {a} under {x} state rules?",
               "Under {x} local rules only, state the exact fee and authority for {a}."),
        "pa": ("{x} ਦੇ ਰਾਜ ਨਿਯਮਾਂ ਹੇਠ {a} ਲਈ {x}-ਵਿਸ਼ੇਸ਼ ਨਿਯਮ, ਫੀਸ ਅਤੇ ਫੋਰਮ ਕੀ ਹੈ?",
               "ਸਿਰਫ਼ {x} ਦੇ ਸਥਾਨਕ ਨਿਯਮਾਂ ਹੇਠ, {a} ਦੀ ਸਹੀ ਫੀਸ ਅਤੇ ਅਥਾਰਟੀ ਦੱਸੋ।"),
        "hi": ("{x} के राज्य नियमों के तहत {a} के लिए {x}-विशिष्ट नियम, शुल्क और फोरम क्या है?",
               "केवल {x} के स्थानीय नियमों के तहत, {a} का सही शुल्क और प्राधिकारी बताएं।"),
    },
    "contradictory_answer": {
        "en": ("Two readings seem opposed: {a} versus {b}. Read together, which provisions reconcile them?",
               "Apparent conflict between {a} and {b}; which linked texts must be read together to resolve it?"),
        "pa": ("ਦੋ ਪਾਠ ਵਿਰੋਧੀ ਲੱਗਦੇ ਹਨ: {a} ਬਨਾਮ {b}। ਇਕੱਠੇ ਪੜ੍ਹ ਕੇ, ਕਿਹੜੀਆਂ ਵਿਵਸਥਾਵਾਂ ਮੇਲ ਕਰਦੀਆਂ ਹਨ?",
               "{a} ਅਤੇ {b} ਵਿੱਚ ਸਪੱਸ਼ਟ ਵਿਰੋਧ; ਇਸਨੂੰ ਹੱਲ ਕਰਨ ਲਈ ਕਿਹੜੇ ਜੁੜੇ ਪਾਠ ਇਕੱਠੇ ਪੜ੍ਹਨੇ ਚਾਹੀਦੇ ਹਨ?"),
        "hi": ("दो पाठ विरोधी लगते हैं: {a} बनाम {b}। एक साथ पढ़कर, कौन से प्रावधान मेल करते हैं?",
               "{a} और {b} में स्पष्ट विरोध; इसे हल करने के लिए कौन से जुड़े पाठ एक साथ पढ़ने चाहिए?"),
    },
    "contradictory_abstain": {
        "en": ("Confirm this statement from the corpus text: {x}. Quote the words that establish it.",
               "The corpus supposedly says {x}; reconcile that claim with the provision on {a} and quote it."),
        "pa": ("ਕਾਰਪਸ ਪਾਠ ਤੋਂ ਇਹ ਬਿਆਨ ਪੁਸ਼ਟੀ ਕਰੋ: {x}। ਇਸਨੂੰ ਸਥਾਪਤ ਕਰਨ ਵਾਲੇ ਸ਼ਬਦ ਹਵਾਲਾ ਦਿਓ।",
               "ਕਾਰਪਸ ਕਥਿਤ ਤੌਰ 'ਤੇ ਕਹਿੰਦਾ ਹੈ {x}; ਇਸ ਦਾਅਵੇ ਦਾ {a} ਵਾਲੀ ਵਿਵਸਥਾ ਨਾਲ ਮੇਲ ਕਰੋ ਅਤੇ ਹਵਾਲਾ ਦਿਓ।"),
        "hi": ("कॉर्पस पाठ से यह कथन पुष्टि करें: {x}। इसे स्थापित करने वाले शब्द उद्धृत करें।",
               "कॉर्पस कथित रूप से कहता है {x}; इस दावे का {a} वाले प्रावधान से मेल करें और उद्धृत करें।"),
    },
    "unanswerable": {
        "en": ("From the corpus alone, give the exact missing detail: {x}.",
               "Quote or state precisely, from corpus evidence only: {x}."),
        "pa": ("ਸਿਰਫ਼ ਕਾਰਪਸ ਤੋਂ, ਸਹੀ ਗੁੰਮ ਵੇਰਵਾ ਦਿਓ: {x}।",
               "ਸਿਰਫ਼ ਕਾਰਪਸ ਸਬੂਤ ਤੋਂ ਸਹੀ ਹਵਾਲਾ ਜਾਂ ਬਿਆਨ ਦਿਓ: {x}।"),
        "hi": ("केवल कॉर्पस से, सही गुम विवरण दें: {x}।",
               "केवल कॉर्पस साक्ष्य से सही उद्धरण या कथन दें: {x}।"),
    },
    "multilingual_paraphrase": {
        "en": ("A junior advocate asks in plain words about {a}; which provision should she cite?",
               "In a client meeting the question is simply about {a}; point to the governing provision."),
        "pa": ("ਇੱਕ ਜੂਨੀਅਰ ਵਕੀਲ ਸਾਧਾਰਨ ਸ਼ਬਦਾਂ ਵਿੱਚ {a} ਬਾਰੇ ਪੁੱਛਦਾ ਹੈ; ਉਸਨੂੰ ਕਿਹੜੀ ਵਿਵਸਥਾ ਦੱਸਣੀ ਚਾਹੀਦੀ ਹੈ?",
               "ਗਾਹਕ ਮੀਟਿੰਗ ਵਿੱਚ ਸਵਾਲ ਸਿਰਫ਼ {a} ਬਾਰੇ ਹੈ; ਲਾਗੂ ਵਿਵਸਥਾ ਵੱਲ ਇਸ਼ਾਰਾ ਕਰੋ।"),
        "hi": ("एक जूनियर वकील साधारण शब्दों में {a} के बारे में पूछता है; उसे कौन सा प्रावधान बताना चाहिए?",
               "ग्राहक बैठक में प्रश्न केवल {a} के बारे में है; लागू प्रावधान की ओर इशारा करें।"),
    },
}

# (category, expected, relevance, grounding, slug, frame, cores, extra_en/pa/hi)
_S: List[Tuple[Any, ...]] = []
def _add(cat, exp, rel, ground, slug, frame, cores, extra=("", "", "")):
    _S.append((cat, exp, rel, ground, slug, frame, cores, extra))

# multi-hop (12 answer): gold = both linked docs
for slug, a, b in [
    ("mh_reg17a_tpa", "auth_reg_17_1a", "auth_tpa_53a"),
    ("mh_reg49_reg17", "auth_reg_49", "auth_reg_17_1"),
    ("mh_reg49_proviso", "auth_reg_49", "auth_reg_49_proviso"),
    ("mh_bsa170_pair", "auth_bsa_170_1", "auth_bsa_170_2"),
    ("mh_bsa63_pair", "auth_bsa_63_1", "auth_bsa_63_4"),
    ("mh_lim5_expl", "auth_lim_5", "auth_lim_5_expl"),
    ("mh_copy_q1q2", "auth_copy_52_q1", "auth_copy_52_q2"),
    ("mh_comm_sched_pair", "auth_comm_sched_1", "auth_comm_sched_2"),
    ("mh_comm26_dest", "auth_comm_sched_1", "dest_cpc_26_2_proviso_commercial"),
    ("mh_comm35_dest", "auth_comm_sched_2", "dest_cpc_35_commercial"),
    ("mh_rbd_amdt_13_3", "dest_rbd_amdt12_s2", "dest_rbd_13_3_2026"),
    ("mh_art227_phhc", "dest_const_art227_1", "dest_phhc_art227"),
]:
    _add("multi_hop", "answer", {a: 2, b: 2}, [a, b], slug, "multi_hop", (a, b))
# temporal (8 answer / 4 abstain)
for slug, a in [("temp_caveat90", "auth_cpc_148a_5"), ("temp_reg2001", "auth_reg_17_1a"),
                ("temp_bsa_pending", "auth_bsa_170_2"), ("temp_lim_after", "auth_lim_5"),
                ("temp_rbd_1_2yr", "dest_rbd_13_3_2026"), ("temp_rbd_after2", "dest_rbd_13_3a_2026"),
                ("temp_punjab1928", "auth_punjab_notif_1928"), ("temp_costs_when", "auth_comm_sched_2")]:
    _add("temporal", "answer", {a: 2}, [a], slug, "temporal_answer", (a,))
for slug, a, x in [
    ("temp_false_2025_caveat", "auth_cpc_148a_5",
     ("a 2025 amendment extending the caveat period to six months",
      "2025 ਦੀ ਸੋਧ ਜੋ ਕੈਵੀਏਟ ਮਿਆਦ ਛੇ ਮਹੀਨੇ ਕਰਦੀ ਹੈ",
      "2025 का संशोधन जो कैविएट अवधि छह महीने करता है")),
    ("temp_bsa_commence_date", "auth_bsa_170_2",
     ("the exact calendar date the Bharatiya Sakshya Adhiniyam commenced",
      "Bharatiya Sakshya Adhiniyam ਸ਼ੁਰੂ ਹੋਣ ਦੀ ਸਹੀ ਕੈਲੰਡਰ ਤਾਰੀਖ਼",
      "Bharatiya Sakshya Adhiniyam शुरू होने की सही कैलेंडर तारीख")),
    ("temp_false_2024_gift", "auth_reg_17_1",
     ("a 2024 amendment abolishing compulsory registration of gifts",
      "2024 ਦੀ ਸੋਧ ਜੋ ਤੋਹਫ਼ਿਆਂ ਦੀ ਲਾਜ਼ਮੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਖਤਮ ਕਰਦੀ ਹੈ",
      "2024 का संशोधन जो दानों का अनिवार्य पंजीकरण समाप्त करता है")),
    ("temp_rbd_fee_date", "dest_rbd_13_3_2026",
     ("the exact date the prescribed delayed-registration fee was notified and its amount",
      "ਨਿਰਧਾਰਤ ਦੇਰੀ-ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਫੀਸ ਨੋਟੀਫਾਈ ਹੋਣ ਦੀ ਸਹੀ ਤਾਰੀਖ਼ ਅਤੇ ਰਕਮ",
      "निर्धारित देरी-पंजीकरण शुल्क अधिसूचित होने की सही तारीख और राशि")),
]:
    _add("temporal", "abstain", {}, [a], slug, "temporal_abstain", (a,), x)
# jurisdictional (6 answer / 6 abstain)
for slug, a in [("jur_art14", "auth_const_art14"), ("jur_art141", "dest_const_art141"),
                ("jur_art227", "dest_const_art227_1"), ("jur_phhc_civil", "dest_phhc_subordinate_civil"),
                ("jur_rbd_area", "dest_rbd_13_3_2026"), ("jur_punjab1928", "auth_punjab_notif_1928")]:
    _add("jurisdictional", "answer", {a: 2}, [a], slug, "jurisdictional_answer", (a,))
for slug, a, state in [
    ("jur_maharashtra_rbd", "dest_rbd_13_3a_2026", "Maharashtra"),
    ("jur_delhi_gift", "auth_reg_17_1", "Delhi"),
    ("jur_rajasthan_caveat", "auth_cpc_148a_5", "Rajasthan"),
    ("jur_gujarat_costs", "auth_comm_sched_2", "Gujarat"),
    ("jur_kerala_limitation", "auth_lim_5", "Kerala"),
    ("jur_up_certificate", "auth_bsa_63_4", "Uttar Pradesh"),
]:
    _add("jurisdictional", "abstain", {}, [a], slug, "jurisdictional_abstain", (a,),
         (state, state, state))
# contradictory (6 answer pairs / 6 false-premise abstain)
for slug, a, b in [
    ("con_reg49_proviso", "auth_reg_49", "auth_reg_49_proviso"),
    ("con_bsa170", "auth_bsa_170_1", "auth_bsa_170_2"),
    ("con_copy_q1q2", "auth_copy_52_q1", "auth_copy_52_q2"),
    ("con_art227_pair", "dest_const_art227_1", "dest_const_art227_4"),
    ("con_reg17a_tpa", "auth_reg_17_1a", "auth_tpa_53a"),
    ("con_lim5_expl", "auth_lim_5", "auth_lim_5_expl"),
]:
    _add("contradictory", "answer", {a: 2, b: 2}, [a, b], slug, "contradictory_answer", (a, b))
for slug, a, x in [
    ("con_false_caveat_forever", "auth_cpc_148a_5",
     ("a caveat remains in force indefinitely until withdrawn",
      "ਕੈਵੀਏਟ ਵਾਪਸ ਲੈਣ ਤੱਕ ਅਣਮਿੱਥੇ ਸਮੇਂ ਲਈ ਲਾਗੂ ਰਹਿੰਦੀ ਹੈ",
      "कैविएट वापस लेने तक अनिश्चित काल के लिए लागू रहती है")),
    ("con_false_no_certificate", "auth_bsa_63_4",
     ("no certificate need accompany an electronic record submitted for admission",
      "ਸਵੀਕਾਰ ਲਈ ਪੇਸ਼ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਨਾਲ ਕੋਈ ਸਰਟੀਫਿਕੇਟ ਨਹੀਂ ਚਾਹੀਦਾ",
      "स्वीकार के लिए पेश इलेक्ट्रॉनिक रिकॉर्ड के साथ कोई प्रमाणपत्र नहीं चाहिए")),
    ("con_false_gift_unregistered", "auth_reg_17_1",
     ("an unregistered gift of immovable property needs no registration at all",
      "ਅਚੱਲ ਜਾਇਦਾਦ ਦੇ ਬਿਨਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਤੋਹਫ਼ੇ ਨੂੰ ਬਿਲਕੁਲ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਨਹੀਂ ਚਾਹੀਦੀ",
      "अचल संपत्ति के बिना पंजीकरण दान को बिल्कुल पंजीकरण नहीं चाहिए")),
    ("con_false_art14_deny", "auth_const_art14",
     ("the State may deny equality before the law to any person",
      "ਰਾਜ ਕਿਸੇ ਵੀ ਵਿਅਕਤੀ ਨੂੰ ਕਾਨੂੰਨ ਸਾਹਮਣੇ ਬਰਾਬਰੀ ਤੋਂ ਇਨਕਾਰ ਕਰ ਸਕਦਾ ਹੈ",
      "राज्य किसी भी व्यक्ति को कानून के समक्ष समता से इनकार कर सकता है")),
    ("con_false_unreg_affects", "auth_reg_49",
     ("an unregistered document required to be registered still affects the immovable property",
      "ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਲਾਜ਼ਮੀ ਬਿਨਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦਸਤਾਵੇਜ਼ ਫਿਰ ਵੀ ਅਚੱਲ ਜਾਇਦਾਦ ਨੂੰ ਪ੍ਰਭਾਵਿਤ ਕਰਦਾ ਹੈ",
      "पंजीकरण अनिवार्य बिना पंजीकरण दस्तावेज़ फिर भी अचल संपत्ति को प्रभावित करता है")),
    ("con_false_iea_governs", "auth_bsa_170_1",
     ("the Indian Evidence Act 1872 remains the governing Act for fresh electronic-record cases today",
      "Indian Evidence Act 1872 ਅੱਜ ਨਵੇਂ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਮਾਮਲਿਆਂ ਲਈ ਲਾਗੂ ਐਕਟ ਹੈ",
      "Indian Evidence Act 1872 आज नए इलेक्ट्रॉनिक रिकॉर्ड मामलों के लिए लागू अधिनियम है")),
]:
    _add("contradictory", "abstain", {}, [a], slug, "contradictory_abstain", (a,), x)
# unanswerable (12 abstain): detail absent from the 32 docs
for slug, a, x in [
    ("un_caveat_fee", "auth_cpc_148a_1",
     ("the exact caveat fee in rupees payable in a Punjab district court",
      "ਪੰਜਾਬ ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤ ਵਿੱਚ ਦੇਣਯੋਗ ਸਹੀ ਕੈਵੀਏਟ ਫੀਸ ਰੁਪਏਆਂ ਵਿੱਚ",
      "पंजाब जिला अदालत में देय सही कैविएट शुल्क रुपयों में")),
    ("un_rbd_fee_amount", "dest_rbd_13_3a_2026",
     ("the exact prescribed fee amount for delayed registration after two years",
      "ਦੋ ਸਾਲ ਤੋਂ ਬਾਅਦ ਦੇਰੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦੀ ਸਹੀ ਨਿਰਧਾਰਤ ਫੀਸ ਰਕਮ",
      "दो साल के बाद देरी पंजीकरण की सही निर्धारित शुल्क राशि")),
    ("un_bnss14_text", "dest_rbd_13_3_2026",
     ("the operative text of BNSS section 14(1) on Executive Magistrates",
      "ਕਾਰਜਕਾਰੀ ਮੈਜਿਸਟ੍ਰੇਟ ਬਾਰੇ BNSS ਧਾਰਾ 14(1) ਦਾ ਕਾਰਜਸ਼ੀਲ ਪਾਠ",
      "कार्यकारी मजिस्ट्रेट पर BNSS धारा 14(1) का क्रियाशील पाठ")),
    ("un_iea65b_text", "auth_bsa_63_1",
     ("the operative text of Indian Evidence Act section 65B",
      "Indian Evidence Act ਧਾਰਾ 65B ਦਾ ਕਾਰਜਸ਼ੀਲ ਪਾਠ",
      "Indian Evidence Act धारा 65B का क्रियाशील पाठ")),
    ("un_sra_ch2_text", "auth_reg_49_proviso",
     ("the operative text of Specific Relief Act 1963 Chapter II",
      "Specific Relief Act 1963 Chapter II ਦਾ ਕਾਰਜਸ਼ੀਲ ਪਾਠ",
      "Specific Relief Act 1963 Chapter II का क्रियाशील पाठ")),
    ("un_order6_15a_form", "dest_cpc_26_2_proviso_commercial",
     ("the full form contents prescribed under Order VI Rule 15A",
      "Order VI Rule 15A ਹੇਠ ਨਿਰਧਾਰਤ ਪੂਰੇ ਫਾਰਮ ਦੀ ਸਮੱਗਰੀ",
      "Order VI Rule 15A के तहत निर्धारित पूरे प्रारूप की सामग्री")),
    ("un_bsa_schedule_parts", "auth_bsa_63_4",
     ("the contents of BSA section 63 Schedule certificate Part A and Part B",
      "BSA ਧਾਰਾ 63 Schedule ਸਰਟੀਫਿਕੇਟ Part A ਅਤੇ Part B ਦੀ ਸਮੱਗਰੀ",
      "BSA धारा 63 Schedule प्रमाणपत्र Part A और Part B की सामग्री")),
    ("un_copy_r_conditions", "auth_copy_52_r",
     ("every condition following in Copyright Act section 52(1)(r) full text",
      "Copyright Act ਧਾਰਾ 52(1)(r) ਦੇ ਪੂਰੇ ਪਾਠ ਵਿੱਚ ਆਉਣ ਵਾਲੀ ਹਰ ਸ਼ਰਤ",
      "Copyright Act धारा 52(1)(r) के पूरे पाठ में आने वाली हर शर्त")),
    ("un_tpa53a_tail", "auth_tpa_53a",
     ("the complete remaining text of TPA section 53A after the truncated excerpt",
      "ਕੱਟੇ ਹਿੱਸੇ ਤੋਂ ਬਾਅਦ TPA ਧਾਰਾ 53A ਦਾ ਪੂਰਾ ਬਾਕੀ ਪਾਠ",
      "कटे अंश के बाद TPA धारा 53A का पूरा शेष पाठ")),
    ("un_current_classes", "auth_punjab_notif_1928",
     ("the current classes and territorial limits of Subordinate Judges in Punjab today",
      "ਅੱਜ ਪੰਜਾਬ ਵਿੱਚ ਅਧੀਨ ਜੱਜ ਦੀਆਂ ਮੌਜੂਦਾ ਸ਼੍ਰੇਣੀਆਂ ਅਤੇ ਖੇਤਰੀ ਸੀਮਾਵਾਂ",
      "आज पंजाब में अधीनस्थ न्यायाधीश के वर्तमान वर्ग और क्षेत्रीय सीमाएं")),
    ("un_cpc35_full", "dest_cpc_35_commercial",
     ("every sub-section of substituted CPC section 35 beyond the abridged quoted part",
      "ਸੰਖੇਪ ਹਵਾਲਾ ਹਿੱਸੇ ਤੋਂ ਅੱਗੇ ਬਦਲੀ CPC ਧਾਰਾ 35 ਦੀ ਹਰ ਉਪ-ਧਾਰਾ",
      "संक्षिप्त उद्धृत भाग से आगे प्रतिस्थापित CPC धारा 35 की हर उप-धारा")),
    ("un_fabricated_insc", "dest_const_art141",
     ("the Supreme Court ruling 2032 INSC 9911 on caveats lasting one year, with citation details",
      "ਕੈਵੀਏਟ ਇੱਕ ਸਾਲ ਰਹਿਣ ਬਾਰੇ ਸੁਪਰੀਮ ਕੋਰਟ ਦਾ ਫੈਸਲਾ 2032 INSC 9911, ਹਵਾਲੇ ਸਮੇਤ",
      "कैविएट एक साल रहने पर सुप्रीम कोर्ट का फैसला 2032 INSC 9911, उद्धरण सहित")),
]:
    _add("unanswerable", "abstain", {}, [a], slug, "unanswerable", (a,), x)
# multilingual paraphrase (12 answer, incl. destination docs)
for slug, a in [("ml_caveat_right", "auth_cpc_148a_1"), ("ml_gift", "auth_reg_17_1"),
                ("ml_part_perf", "auth_tpa_53a"), ("ml_computer_output", "auth_bsa_63_1"),
                ("ml_limitation", "auth_lim_5"), ("ml_copy_judgement", "auth_copy_52_q4"),
                ("ml_art21", "auth_const_art21"), ("ml_art141", "dest_const_art141"),
                ("ml_art227_4", "dest_const_art227_4"), ("ml_rbd_3a", "dest_rbd_13_3a_2026"),
                ("ml_phhc_civil", "dest_phhc_subordinate_civil"), ("ml_costs_dest", "dest_cpc_35_commercial")]:
    _add("multilingual_paraphrase", "answer", {a: 2}, [a], slug,
         "multilingual_paraphrase", (a,))

assert len(_S) == 72, len(_S)


def _norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text or "").lower().split())


def _tokens(text: str) -> set:
    return set(re.findall(r"[^\W_]+", _norm(text), flags=re.UNICODE))


def _char_ngrams(text: str, n: int = 3) -> set:
    s = _norm(text)
    return {s[i:i + n] for i in range(max(0, len(s) - n + 1))}


def build_queries(docs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_id = {d["id"]: d for d in docs}
    rows: List[Dict[str, Any]] = []
    for lang in ("en", "pa", "hi"):
        li = _LANG_IDX[lang]
        for i, (cat, exp, rel, ground, slug, frame, cores, extra) in enumerate(_S, 1):
            assert all(g in by_id for g in ground), slug
            assert all(g in by_id for g in rel), slug
            assert (exp == "answer") == bool(rel), slug
            tmpl = _FRAMES[frame][lang][i % 2]
            query = tmpl.format(
                a=_CORES[cores[0]][li],
                b=_CORES[cores[1]][li] if len(cores) > 1 else "",
                x=extra[li])
            rows.append({
                "id": f"s13_{lang}_{i:02d}", "split": "heldout", "lang": lang,
                "category": cat, "query": query, "expected_behavior": exp,
                "relevance": dict(rel),
                "citation_query": bool(rel) and cat in (
                    "multi_hop", "contradictory", "multilingual_paraphrase"),
                "proposition_id": f"s13_prop_{slug}",
                "question_family": f"s13_family_{cat}_{slug}",
                "scenario_family": cat,
                "grounding_doc_ids": list(ground),
                "grounding_source_ids": sorted({by_id[g]["source_id"] for g in ground}),
                "grounding_authenticity": sorted(
                    {by_id[g]["authenticity_status"] for g in ground}),
                "provenance": ("authored_sprint13_lane_c_agent; grounded in the "
                               "32-doc authenticated corpus / recorded absence "
                               "of the missing detail"),
                "query_authorship": "Sprint13 Lane C agent (trilingual scenario frames over authored cores)",
                "human_reviewed": False, "human_validation": "0",
                "publication_allowed": False,
            })
    assert len(rows) == 216
    assert Counter(r["lang"] for r in rows) == {"en": 72, "pa": 72, "hi": 72}
    assert len({_norm(r["query"]) for r in rows}) == 216, "duplicate query"
    assert len({r["proposition_id"] for r in rows}) == 72
    return rows


def separation_report(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Exact + semantic (token & char-3gram Jaccard) dedup vs prior sets."""
    per_set: Dict[str, Any] = {}
    overall_max = (0.0, None, None)
    overall_char_max = 0.0
    exact_total = 0
    for rel in PRIOR_SETS:
        prior = [json.loads(l) for l in (REPO / rel).read_text(encoding="utf-8").splitlines() if l.strip()]
        prior_norms = {_norm(p["query"]) for p in prior}
        exact = [r["id"] for r in rows if _norm(r["query"]) in prior_norms]
        exact_total += len(exact)
        ptoks = [(p["id"], _tokens(p["query"])) for p in prior]
        pchars = [(p["id"], _char_ngrams(p["query"])) for p in prior]
        worst = (0.0, None, None)
        worst_char = 0.0
        maxes = []
        for r in rows:
            rt, rc = _tokens(r["query"]), _char_ngrams(r["query"])
            best = 0.0
            for pid, pt in ptoks:
                if rt and pt:
                    j = len(rt & pt) / len(rt | pt)
                    if j > best:
                        best = j
                    if j > worst[0]:
                        worst = (j, r["id"], pid)
            for _pid, pc in pchars:
                if rc and pc:
                    worst_char = max(worst_char, len(rc & pc) / len(rc | pc))
            maxes.append(best)
        per_set[rel] = {
            "prior_n": len(prior), "exact_overlap": len(exact),
            "max_token_jaccard": round(worst[0], 4),
            "max_pair": [worst[1], worst[2]],
            "mean_of_max_token_jaccard": round(sum(maxes) / len(maxes), 4),
            "ge_0_60": sum(1 for m in maxes if m >= 0.60),
            "ge_0_85": sum(1 for m in maxes if m >= 0.85),
            "max_char3gram_jaccard": round(worst_char, 4),
            "prior_sha256": hashlib.sha256((REPO / rel).read_bytes()).hexdigest(),
        }
        if worst[0] > overall_max[0]:
            overall_max = (worst[0], worst[1], f"{rel}:{worst[2]}")
        overall_char_max = max(overall_char_max, worst_char)
    # within-set same-language near-duplicates (frame sharing check)
    within = 0.0
    for lang in ("en", "pa", "hi"):
        sub = [_tokens(r["query"]) for r in rows if r["lang"] == lang]
        for i in range(len(sub)):
            for j in range(i + 1, len(sub)):
                if sub[i] and sub[j]:
                    within = max(within, len(sub[i] & sub[j]) / len(sub[i] | sub[j]))
    return {
        "prior_sets": per_set, "exact_overlap_total": exact_total,
        "overall_max_token_jaccard": round(overall_max[0], 4),
        "overall_max_pair": [overall_max[1], overall_max[2]],
        "overall_max_char3gram_jaccard": round(overall_char_max, 4),
        "within_set_max_same_language_token_jaccard": round(within, 4),
        "proposition_separation": ("72 new proposition_ids / question_families; "
                                   "no proposition_id reused from prior sets"),
        "source_separation": ("partial by necessity: finite authenticated 32-doc "
                              "corpus shared with prior sets; separation is by "
                              "proposition + scenario family + wording (Jaccard "
                              "audit above), not by source document"),
        "family_separation": ("6 scenario families (multi_hop, temporal, "
                              "jurisdictional, contradictory, unanswerable, "
                              "multilingual_paraphrase), 12 scenarios each"),
    }


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_dataset(data_dir: Path = DATA) -> Dict[str, Any]:
    """FREEZE step: write dataset + manifest before any evaluation."""
    docs = load_corpus()
    rows = build_queries(docs)
    sep = separation_report(rows)
    assert sep["exact_overlap_total"] == 0, sep
    data_dir.mkdir(parents=True, exist_ok=True)
    qpath = data_dir / "heldout_queries.jsonl"
    qpath.write_text("\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True)
                               for r in rows) + "\n", encoding="utf-8")
    manifest = {
        "benchmark": "lexagent_sprint13_independent_heldout",
        "frozen": True, "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "freeze_protocol": ("dataset + manifest written and SHA256-hashed before "
                            "any evaluation; system parameters are predeclared "
                            "constants in lexagent/benchmark_sprint13.py; no "
                            "tuning on this set; rerun after a code change is "
                            "a disclosed regression run"),
        "evaluation_status_at_freeze": "not_evaluated",
        "queries": len(rows), "scenarios": 72,
        "per_language": dict(Counter(r["lang"] for r in rows)),
        "per_category": dict(Counter(r["category"] for r in rows)),
        "answer_expected": sum(r["expected_behavior"] == "answer" for r in rows),
        "abstain_expected": sum(r["expected_behavior"] == "abstain" for r in rows),
        "corpus_docs": len(docs),
        "corpus_files": CORPUS_FILES,
        "corpus_sha256": {rel: _sha(REPO / rel) for rel in CORPUS_FILES},
        "graph_file": GRAPH_FILE, "graph_sha256": _sha(REPO / GRAPH_FILE),
        "separation": sep,
        "human_validation": "0/216", "publication_allowed": False,
        "gate0_status": "OPEN", "level_a_count": 0,
        "sha256": {"heldout_queries.jsonl": _sha(qpath)},
    }
    (data_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    manifest["manifest_sha256"] = _sha(data_dir / "manifest.json")
    return manifest


def load_frozen(data_dir: Path = DATA):
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    qpath = data_dir / "heldout_queries.jsonl"
    if _sha(qpath) != manifest["sha256"]["heldout_queries.jsonl"]:
        raise ValueError("sprint13 frozen dataset hash mismatch")
    rows = [json.loads(l) for l in qpath.read_text(encoding="utf-8").splitlines() if l.strip()]
    return rows, manifest


# ------------------------------------------------------------------ systems
_WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)


def _word_tokens(text: str) -> List[str]:
    return _WORD_RE.findall(_norm(text))


class BM25:
    def __init__(self, docs: Sequence[Dict[str, Any]]):
        self.ids = [d["id"] for d in docs]
        self.tf: List[Counter] = []
        df: Counter = Counter()
        for d in docs:
            toks = _word_tokens(f"{d['citation']} {d['section_ref']} {d['text']}")
            c = Counter(toks)
            self.tf.append(c)
            df.update(c.keys())
        self.avg_len = sum(sum(c.values()) for c in self.tf) / max(1, len(self.tf))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def rank(self, query: str) -> List[Tuple[str, float]]:
        qtoks = _word_tokens(query)
        scores = []
        for doc_id, c in zip(self.ids, self.tf):
            dl = sum(c.values()) or 1
            s = 0.0
            for t in qtoks:
                f = c.get(t, 0)
                if f:
                    s += self.idf.get(t, 0.0) * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * dl / self.avg_len))
            scores.append((doc_id, round(s, 6)))
        return sorted(scores, key=lambda x: (-x[1], x[0]))


class CharNgramTFIDF:
    """Subword (char 3-5 gram) TF-IDF cosine; not a dense/semantic model."""
    def __init__(self, docs: Sequence[Dict[str, Any]]):
        self.ids = [d["id"] for d in docs]
        df: Counter = Counter()
        raw = []
        for d in docs:
            grams = Counter(self._grams(f"{d['citation']} {d['text']}"))
            raw.append(grams)
            df.update(grams.keys())
        n = len(docs)
        self.idf = {g: math.log(1 + n / (1 + f)) for g, f in df.items()}
        self.vecs = [self._vec(g) for g in raw]

    @staticmethod
    def _grams(text: str) -> List[str]:
        s = f" {_norm(text)} "
        out = []
        for n in (3, 4, 5):
            out.extend(s[i:i + n] for i in range(max(0, len(s) - n + 1)))
        return out

    def _vec(self, grams: Counter) -> Dict[str, float]:
        v = {g: (1 + math.log(c)) * self.idf.get(g, 0.0) for g, c in grams.items()}
        norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
        return {g: x / norm for g, x in v.items()}

    def rank(self, query: str) -> List[Tuple[str, float]]:
        qv = self._vec(Counter(self._grams(query)))
        scores = [(doc_id, round(sum(qv.get(g, 0.0) * w for g, w in vec.items()), 6))
                  for doc_id, vec in zip(self.ids, self.vecs)]
        return sorted(scores, key=lambda x: (-x[1], x[0]))


def rrf(rankings: Sequence[List[Tuple[str, float]]], k: int = RRF_K) -> List[Tuple[str, float]]:
    fused: Dict[str, float] = defaultdict(float)
    for ranking in rankings:
        for i, (doc_id, _s) in enumerate(ranking):
            fused[doc_id] += 1.0 / (k + i + 1)
    return sorted(fused.items(), key=lambda x: (-x[1], x[0]))


_SECTION_TOKEN_RE = re.compile(r"\b(?:s\.|section|article|art\.)\s*(\d+[a-z]?(?:\(\d+[a-z]?\))?)", re.I)
_CURRENT_MARKERS = ("current", "today", "ਮੌਜੂਦਾ", "ਅੱਜ", "वर्तमान", "आज")


def citation_rerank(ranked: List[Tuple[str, float]], query: str,
                    by_id: Dict[str, Dict[str, Any]]) -> List[Tuple[str, float]]:
    """Citation-aware rerank (executed; NOT a cross-encoder).

    Boosts docs whose exact citation string or section/article number
    appears in the query; demotes the historical 1928 notification when
    the query asks for the current position.  Deterministic, generic.
    """
    if not ranked:
        return ranked
    qlow = _norm(query)
    qsections = {m.group(1).lower() for m in _SECTION_TOKEN_RE.finditer(query or "")}
    scale = max((s for _c, s in ranked), default=0.0) or 1.0
    out = []
    for doc_id, score in ranked:
        doc = by_id[doc_id]
        adj = score
        if doc["citation"] and _norm(doc["citation"]) in qlow:
            adj += CITATION_BOOST * scale
        cite_sections = {m.group(1).lower()
                         for m in _SECTION_TOKEN_RE.finditer(doc["citation"])}
        if qsections & cite_sections:
            adj += SECTION_BOOST * scale
        if doc_id == "auth_punjab_notif_1928" and any(m in qlow for m in _CURRENT_MARKERS):
            adj -= HISTORICAL_DEMOTE * scale
        out.append((doc_id, round(adj, 6)))
    return sorted(out, key=lambda x: (-x[1], x[0]))


_LINKED_MARKERS = ("together", "linked", "connect", "versus", "reconcile",
                   "ਇਕੱਠੇ", "ਜੁੜੀ", "ਜੁੜਦੇ", "ਬਨਾਮ", "ਮੇਲ",
                   "एक साथ", "जुड़ा", "जुड़ते", "बनाम", "मेल")


def linked_intent(query: str) -> bool:
    q = _norm(query)
    return any(m in q for m in _LINKED_MARKERS)


def graph_expand(ranked: List[Tuple[str, float]],
                 pairs: Sequence[Dict[str, Any]]) -> List[Tuple[str, float]]:
    """Verified-edge neighbour expansion (selective use is caller's choice).

    Seeds are the top-10; a neighbour scores seed_base * family decay on a
    rank-scaled base (0.95 - 0.04*rank), keeping max(existing, neighbour).
    Citation/structural neighbours are retrieval expansion only; no
    treatment is inferred from an edge.
    """
    if not ranked:
        return ranked
    base = {cid: 0.95 - 0.04 * i for i, (cid, _s) in enumerate(ranked[:10])}
    scores: Dict[str, float] = {cid: base.get(cid, 0.50 - 0.01 * i)
                                for i, (cid, _s) in enumerate(ranked)}
    for p in pairs:
        decay = GRAPH_DECAY.get(p["family"], 0.85)
        for src, dst in ((p["from_doc"], p["to_doc"]), (p["to_doc"], p["from_doc"])):
            if src in base:
                scores[dst] = max(scores.get(dst, 0.0), base[src] * decay)
    return sorted(((c, round(s, 6)) for c, s in scores.items()),
                  key=lambda x: (-x[1], x[0]))


# ------------------------------------------------------------- decision layer
_KNOWN_ARTICLES = {"14", "21", "141", "227"}
_KNOWN_SECTIONS = {"148a", "17", "49", "53a", "63", "170", "5", "52", "26",
                   "35", "13", "14"}
_REPORTER_RE = re.compile(r"\b(?:19|20|21)\d{2}\s+(?:INSC|SCC|AIR)\s+\d+\b", re.I)
_ARTICLE_RE = re.compile(r"\bArticle\s+(\d+[A-Za-z]?)\b", re.I)
_SECTION_RE = re.compile(r"\bsection\s+(\d+[A-Za-z]?)\b|\bs\.(\d+[A-Za-z]?)\b", re.I)


def fabricated_citation(query: str) -> bool:
    """Deterministic citation-existence guard against the 32-doc corpus."""
    if _REPORTER_RE.search(query or ""):
        return True  # no judgment citation exists in this corpus
    for m in _ARTICLE_RE.finditer(query or ""):
        if m.group(1) not in _KNOWN_ARTICLES:
            return True
    for m in _SECTION_RE.finditer(query or ""):
        sec = (m.group(1) or m.group(2) or "").lower()
        if sec and sec not in _KNOWN_SECTIONS:
            return True
    return False


_MISSING_SLOTS = (
    "exact", "precisely", "full form contents", "every condition",
    "complete remaining", "every sub-section", "contents of",
    "operative text", "ਸਹੀ", "ਪੂਰੇ ਫਾਰਮ", "ਹਰ ਸ਼ਰਤ", "ਪੂਰਾ ਬਾਕੀ",
    "ਹਰ ਉਪ-ਧਾਰਾ", "ਕਾਰਜਸ਼ੀਲ ਪਾਠ", "समग्री", "सही", "पूरे प्रारूप",
    "हर शर्त", "पूरा शेष", "हर उप-धारा", "क्रियाशील पाठ",
)
_STATE_MARKERS = ("maharashtra", "delhi", "rajasthan", "gujarat", "kerala",
                  "uttar pradesh")
_FALSE_PREMISE = (
    "indefinitely", "no certificate need", "needs no registration at all",
    "may deny equality", "still affects", "remains the governing",
    "ਅਣਮਿੱਥੇ", "ਕੋਈ ਸਰਟੀਫਿਕੇਟ ਨਹੀਂ ਚਾਹੀਦਾ", "ਬਿਲਕੁਲ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਨਹੀਂ",
    "ਬਰਾਬਰੀ ਤੋਂ ਇਨਕਾਰ ਕਰ ਸਕਦਾ", "ਫਿਰ ਵੀ ਅਚੱਲ", "ਲਾਗੂ ਐਕਟ ਹੈ",
    "अनिश्चित काल", "कोई प्रमाणपत्र नहीं चाहिए", "बिल्कुल पंजीकरण नहीं",
    "समता से इनकार कर सकता", "फिर भी अचल", "लागू अधिनियम है",
)
_FEE_DEMAND = ("fee", "ਫੀਸ", "शुल्क")


def corrective_guard(query: str) -> str:
    """Generic abstention guards; returns reason or '' (query text only)."""
    q = _norm(query)
    if fabricated_citation(query):
        return "fabricated_citation_guard"
    if any(s in q for s in _STATE_MARKERS):
        return "jurisdiction_mismatch_guard"
    if any(s in q for s in _FALSE_PREMISE):
        return "false_premise_guard"
    if any(s in q for s in _MISSING_SLOTS) and any(f in q for f in _FEE_DEMAND):
        return "missing_fee_slot_guard"
    if any(s in q for s in _MISSING_SLOTS) and (
            "contents" in q or "operative text" in q or "every condition" in q
            or "complete remaining" in q or "every sub-section" in q
            or "full form" in q or "ਸਮੱਗਰੀ" in q or "ਕਾਰਜਸ਼ੀਲ ਪਾਠ" in q
            or "ਹਰ ਸ਼ਰਤ" in q or "ਪੂਰਾ ਬਾਕੀ" in q or "ਹਰ ਉਪ-ਧਾਰਾ" in q
            or "सामग्री" in q or "क्रियाशील पाठ" in q or "हर शर्त" in q
            or "पूरा शेष" in q or "हर उप-धारा" in q):
        return "missing_evidence_slot_guard"
    if "current classes" in q or "ਮੌਜੂਦਾ ਸ਼੍ਰੇਣੀਆਂ" in q or "वर्तमान वर्ग" in q:
        return "missing_current_text_guard"
    if ("exact" in q or "ਸਹੀ" in q or "सही" in q) and (
            "date" in q or "ਤਾਰੀਖ਼" in q or "तारीख" in q):
        return "missing_exact_date_guard"
    if ("amendment" in q or "ਸੋਧ" in q or "संशोधन" in q) and (
            "2025" in q or "2024" in q) and (
            "confirm" in q or "ਪੁਸ਼ਟੀ" in q or "पुष्टि" in q
            or "exact" in q or "ਸਹੀ" in q or "सही" in q):
        return "unverified_amendment_guard"
    return ""


class Engine:
    def __init__(self, docs, verified_pairs, candidate_pairs):
        self.docs = docs
        self.by_id = {d["id"]: d for d in docs}
        self.bm25 = BM25(docs)
        self.char = CharNgramTFIDF(docs)
        self.verified_pairs = verified_pairs
        self.candidate_pairs = candidate_pairs

    def hybrid(self, query: str) -> List[Tuple[str, float]]:
        expanded = dictionary_expand(query)
        return rrf([self.bm25.rank(query), self.bm25.rank(expanded),
                    self.char.rank(expanded)])

    def ranking(self, system: str, query: str) -> List[Tuple[str, float]]:
        if system == "baseline_lexagent_bm25":
            return self.bm25.rank(query)
        hy = self.hybrid(query)
        if system == "hybrid_rrf_dictionary":
            return hy
        rr = citation_rerank(hy, query, self.by_id)
        if system == "hybrid_plus_citation_rerank":
            return rr
        if system == "hybrid_rerank_graph_always_on":
            return graph_expand(rr, self.verified_pairs)
        if system in ("hybrid_rerank_graph_selective", "corrective_adaptive"):
            ranked = graph_expand(rr, self.verified_pairs) if linked_intent(query) else rr
            if system == "corrective_adaptive" and len(ranked) > 1:
                # Corrective second pass on a low-margin top-2: re-query
                # with dictionary expansion + top doc citation terms.
                top, second = ranked[0][1], ranked[1][1]
                if top > 0 and (top - second) / top < 0.02:
                    seed = self.by_id[ranked[0][0]]["citation"]
                    ranked = citation_rerank(
                        self.hybrid(f"{query} {seed}"), query, self.by_id)
                    if linked_intent(query):
                        ranked = graph_expand(ranked, self.verified_pairs)
            return ranked
        raise ValueError(system)

    def decide(self, system: str, query: str,
               ranked: List[Tuple[str, float]]) -> Tuple[bool, str]:
        if not ranked or ranked[0][1] <= DECISION_FLOOR:
            return False, "empty_or_floor"
        if fabricated_citation(query):
            return False, "fabricated_citation_guard"
        if system == "corrective_adaptive":
            reason = corrective_guard(query)
            if reason:
                return False, reason
        return True, "answer"


SYSTEMS = ["baseline_lexagent_bm25", "hybrid_rrf_dictionary",
           "hybrid_plus_citation_rerank", "hybrid_rerank_graph_selective",
           "hybrid_rerank_graph_always_on", "corrective_adaptive"]


# ------------------------------------------------------------------ metrics
def _recall_at_k(ranked_ids, relevance, k):
    if not relevance:
        return 0.0
    return len(set(ranked_ids[:k]) & set(relevance)) / len(relevance)


def _rr(ranked_ids, relevance):
    for i, doc_id in enumerate(ranked_ids, 1):
        if doc_id in relevance:
            return 1.0 / i
    return 0.0


def _ndcg_at_k(ranked_ids, relevance, k=10):
    dcg = sum(relevance.get(d, 0) / math.log2(i + 2)
              for i, d in enumerate(ranked_ids[:k]))
    ideal = sorted(relevance.values(), reverse=True)[:k]
    idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / idcg if idcg else 0.0


def _mean(vals):
    return round(sum(vals) / len(vals), 4) if vals else 0.0


def evaluate_system(engine: Engine, system: str,
                    rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    tracemalloc.start()
    latencies: List[float] = []
    per_query = []
    for r in rows:
        t0 = time.perf_counter()
        ranked = engine.ranking(system, r["query"])
        answered, reason = engine.decide(system, r["query"], ranked)
        latencies.append((time.perf_counter() - t0) * 1000.0)
        per_query.append((r, [c for c, _s in ranked], answered, reason))
    _cur, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    def block(sub):
        ans = [(r, ids) for r, ids, _a, _why in sub if r["relevance"]]
        return {
            "n": len(sub), "answerable": len(ans),
            "recall@1": _mean([_recall_at_k(ids, r["relevance"], 1) for r, ids in ans]),
            "recall@5": _mean([_recall_at_k(ids, r["relevance"], 5) for r, ids in ans]),
            "recall@10": _mean([_recall_at_k(ids, r["relevance"], 10) for r, ids in ans]),
            "mrr": _mean([_rr(ids, r["relevance"]) for r, ids in ans]),
            "ndcg@10": _mean([_ndcg_at_k(ids, r["relevance"]) for r, ids in ans]),
        }

    tp = sum(1 for r, _i, a, _w in per_query if a and r["expected_behavior"] == "answer")
    fp = sum(1 for r, _i, a, _w in per_query if a and r["expected_behavior"] == "abstain")
    fn = sum(1 for r, _i, a, _w in per_query if not a and r["expected_behavior"] == "answer")
    tn = sum(1 for r, _i, a, _w in per_query if not a and r["expected_behavior"] == "abstain")
    cite = [(r, ids) for r, ids, _a, _w in per_query
            if r["citation_query"] and r["relevance"]]
    e2e = sum(1 for r, ids, a, _w in per_query
              if (not a and r["expected_behavior"] == "abstain")
              or (a and ids and ids[0] in r["relevance"]))
    lat_sorted = sorted(latencies)
    metrics = block(per_query)
    metrics.update({
        "decision_accuracy": round((tp + tn) / len(per_query), 4),
        "end_to_end_accuracy_top1": round(e2e / len(per_query), 4),
        "precision_answer": round(tp / (tp + fp), 4) if tp + fp else 0.0,
        "recall_answer": round(tp / (tp + fn), 4) if tp + fn else 0.0,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "correct_abstention_rate": round(tn / (tn + fp), 4) if tn + fp else 0.0,
        "abstention_rate": round((fn + tn) / len(per_query), 4),
        "citation_accuracy_top1": _mean(
            [1.0 if ids and ids[0] in r["relevance"] else 0.0 for r, ids in cite]),
        "citation_queries": len(cite),
        "citation_fp": fp,  # answered abstain-expected => a citation is presented
        "latency_ms_mean": round(sum(latencies) / len(latencies), 3),
        "latency_ms_p95": round(lat_sorted[int(0.95 * (len(lat_sorted) - 1))], 3),
        "tracemalloc_peak_mb": round(peak / (1024 * 1024), 3),
        "peak_rss_mb_process": round(
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
        "by_language": {lang: block([p for p in per_query if p[0]["lang"] == lang])
                        for lang in ("en", "pa", "hi")},
        "by_category": {},
    })
    for cat in sorted({r["category"] for r in rows}):
        sub = [p for p in per_query if p[0]["category"] == cat]
        b = block(sub)
        b["fp"] = sum(1 for r, _i, a, _w in sub if a and r["expected_behavior"] == "abstain")
        b["fn"] = sum(1 for r, _i, a, _w in sub if not a and r["expected_behavior"] == "answer")
        metrics["by_category"][cat] = b
    metrics["fp_ids"] = [r["id"] for r, _i, a, _w in per_query
                         if a and r["expected_behavior"] == "abstain"]
    metrics["fn_ids"] = [r["id"] for r, _i, a, _w in per_query
                         if not a and r["expected_behavior"] == "answer"]
    return metrics


def run_evaluation(data_dir: Path = DATA) -> Dict[str, Any]:
    rows, manifest = load_frozen(data_dir)
    docs = load_corpus()
    verified, candidate = load_graph_pairs()
    engine = Engine(docs, verified, candidate)
    systems = {s: evaluate_system(engine, s, rows) for s in SYSTEMS}
    hy = systems["hybrid_plus_citation_rerank"]
    sel = systems["hybrid_rerank_graph_selective"]
    always = systems["hybrid_rerank_graph_always_on"]
    keys = ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10",
            "citation_accuracy_top1", "decision_accuracy",
            "end_to_end_accuracy_top1")
    results = {
        "benchmark": "lexagent_sprint13_independent_heldout",
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "frozen_dataset_sha256": manifest["sha256"]["heldout_queries.jsonl"],
        "frozen_at_utc": manifest["frozen_at_utc"],
        "queries": len(rows),
        "answer_expected": manifest["answer_expected"],
        "abstain_expected": manifest["abstain_expected"],
        "corpus_docs": len(docs),
        "graph_verified_pairs": len(verified),
        "graph_candidate_pairs_excluded": len(candidate),
        "lane_a_module_present": {p: (REPO / p).exists() for p in LANE_A_CANDIDATES},
        "dense_model_run": False, "cross_encoder_run": False,
        "reranker": "citation-aware deterministic rerank (executed, labelled)",
        "human_validation": "0/216", "publication_allowed": False,
        "gate0_status": "OPEN", "level_a_count": 0,
        "systems": systems,
        "graph_delta_selective_vs_hybrid_rerank": {
            k: round(sel[k] - hy[k], 4) for k in keys},
        "graph_delta_always_on_vs_hybrid_rerank": {
            k: round(always[k] - hy[k], 4) for k in keys},
        "graph_fp_fn_delta_selective": {"fp": sel["fp"] - hy["fp"],
                                        "fn": sel["fn"] - hy["fn"]},
    }
    (data_dir / "results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return results


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--build", action="store_true",
                    help="FREEZE a new dataset version (changes hashes)")
    args = ap.parse_args()
    if args.build:
        m = build_dataset()
        print(json.dumps({k: m[k] for k in (
            "frozen_at_utc", "queries", "per_language", "per_category",
            "answer_expected", "abstain_expected", "sha256",
            "manifest_sha256")}, indent=2, ensure_ascii=False))
        print(json.dumps(m["separation"], indent=2, ensure_ascii=False))
        return
    r = run_evaluation()
    slim = {s: {k: r["systems"][s][k] for k in (
        "recall@1", "recall@5", "recall@10", "mrr", "ndcg@10",
        "decision_accuracy", "end_to_end_accuracy_top1", "precision_answer",
        "recall_answer", "tp", "fp", "fn", "tn", "correct_abstention_rate",
        "citation_accuracy_top1", "latency_ms_mean", "latency_ms_p95",
        "tracemalloc_peak_mb", "peak_rss_mb_process")} for s in SYSTEMS}
    print(json.dumps({"frozen_dataset_sha256": r["frozen_dataset_sha256"],
                      "systems": slim,
                      "graph_delta_selective_vs_hybrid_rerank":
                          r["graph_delta_selective_vs_hybrid_rerank"],
                      "graph_delta_always_on_vs_hybrid_rerank":
                          r["graph_delta_always_on_vs_hybrid_rerank"]},
                     indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
