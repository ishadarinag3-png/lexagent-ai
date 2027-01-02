"""Sprint 11 independent held-out benchmark builder, freezer, and single-shot evaluator.

Strict Rs.0, offline (`HF_HUB_OFFLINE=1` using locally cached Qdrant/multilingual-e5-large-onnx),
no live API calls, publication_allowed=False, Gate 0 OPEN, Level A 0.
Human validation: 0 (agent-authored queries/gold; engineering signal).

Protocol:
  - Prior sets (ALL 9, incl. Sprint 10 dev & Sprint 10 challenge) remain untouched
    and their SHA-256 hashes are verified before/after evaluation.
  - `freeze_challenge()` creates `data/sprint11_challenge/` (162 brand-new queries:
    EN/PA/HI 54 each, 81 answer / 81 abstain, 54 unique propositions x 54 families)
    and freezes dataset + manifest + SHA-256 of `reliability_sprint11.py` BEFORE
    any evaluation.
  - `evaluate_once()` refuses to re-run once `results.json` exists.
  - Evaluates 4 systems with identical `decide_v3` layer:
      sparse        : raw BM25 (no expansion)
      dense_e5l     : genuine offline `intfloat/multilingual-e5-large` ONNX (1024-dim, raw query)
      hybrid_v3     : Sprint 11 + 05 + 04 expanded BM25 + E5-Large RRF fusion + citation rerank
      hybrid_graph  : hybrid_v3 + Sprint 11 selective cycle-safe 2-hop verified-only GraphRAG
  - `regression_s10()` runs a clearly labelled `regression_not_independent` pass on
    Sprint 10 challenge (with E5-Large + hybrid_v3 + decide_v3) for honest delta reporting.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from lexagent.colab_embeddings import E5_LARGE_MODEL, format_for_model, normalize_and_validate_vector
from lexagent.graph_sprint08 import retrieval_pairs08
from lexagent.graph_sprint11 import expand_graph_multihop
from lexagent.legal_embeddings import cosine_similarity
from lexagent.reliability_sprint09 import load_corpus, system_metrics
from lexagent.reliability_sprint10 import jaccard_audit
from lexagent.reliability_sprint11 import decide_v3
from lexagent.retrieval_sprint11 import expand_sprint11_terms

REPO = Path(__file__).resolve().parent.parent
CH_DIR = REPO / "data" / "sprint11_challenge"
S10_REG_DIR = REPO / "data" / "sprint11_regression_s10"
CACHE_DIR = Path("/tmp/fastembed_cache")
SYSTEMS = ("sparse", "dense_e5l", "hybrid_v3", "hybrid_graph_v3")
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


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_challenge_rows() -> List[Dict[str, Any]]:
    """54 fresh propositions x 3 languages (EN/PA/HI) = 162 queries (81 answer / 81 abstain)."""
    # (prop_idx, category, expected, gold_ids, citation_query, en, pa, hi)
    specs: List[Tuple[int, str, str, Dict[str, float], bool, str, str, str]] = [
        # ---- 27 ANSWERABLE (indices 1..27) ----
        (1, "answerable_control", "answer", {"auth_cpc_148a_1": 1.0}, True,
         "When a party expects an interim application in a civil proceeding, what right does CPC s.148A(1) confer?",
         "ਦੀਵਾਨੀ ਕਾਰਵਾਈ ਵਿੱਚ ਅੰਤਰਿਮ ਅਰਜ਼ੀ ਦੀ ਆਸ਼ੰਕਾ ਹੋਣ 'ਤੇ CPC s.148A(1) ਕਿਹੜਾ ਹੱਕ ਦਿੰਦਾ ਹੈ?",
         "दीवानी कार्यवाही में अंतरिम आवेदन की आशंका होने पर CPC s.148A(1) कौन-सा अधिकार देता है?"),
        (2, "answerable_control", "answer", {"auth_cpc_148a_5": 1.0}, True,
         "After ninety days elapse without a fresh extension, what happens to a caveat under CPC s.148A(5)?",
         "ਬਿਨਾਂ ਵਾਧੇ ਦੇ ਨੱਬੇ ਦਿਨ ਗੁਜ਼ਰਨ ਮਗਰੋਂ CPC s.148A(5) ਹੇਠ ਕੈਵੀਏਟ ਦਾ ਕੀ ਹਸ਼ਰ ਹੁੰਦਾ ਹੈ?",
         "बिना विस्तार नब्बे दिन बीतने के बाद CPC s.148A(5) के अंतर्गत कैविएट की क्या स्थिति होती है?"),
        (3, "answerable_control", "answer", {"auth_reg_17_1": 1.0}, True,
         "For non-testamentary instruments transferring rights in immovable property, what minimum value triggers Registration Act s.17(1)?",
         "ਅਚੱਲ ਜਾਇਦਾਦ ਦੇ ਹੱਕ ਬਦਲਣ ਵਾਲੇ ਗੈਰ-ਵਸੀਅਤੀ ਲਿਖਤ ਲਈ Registration Act s.17(1) ਦੀ ਘੱਟੋ-ਘੱਟ ਕੀਮਤ ਕੀ ਹੈ?",
         "अचल संपत्ति के अधिकार बदलने वाले गैर-वसीयती विलेख के लिए Registration Act s.17(1) की न्यूनतम मूल्य सीमा क्या है?"),
        (4, "answerable_control", "answer", {"auth_reg_17_1a": 1.0}, False,
         "Which written contract transferring immovable property for consideration triggers compulsory registration when the buyer takes possession?",
         "ਕੀਮਤ ਬਦਲੇ ਅਚੱਲ ਜਾਇਦਾਦ ਸੌਂਪਣ ਵਾਲਾ ਕਿਹੜਾ ਲਿਖਤੀ ਸਮਝੌਤਾ ਖਰੀਦਦਾਰ ਦੇ ਕਬਜ਼ੇ ਨਾਲ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਲਾਜ਼ਮੀ ਕਰਦਾ ਹੈ?",
         "प्रतिफल सहित अचल संपत्ति अंतरण का कौन-सा लिखित करार क्रेता के कब्जे के साथ पंजीकरण अनिवार्य करता है?"),
        (5, "answerable_control", "answer", {"auth_reg_49": 1.0}, True,
         "What consequence attaches under Registration Act s.49 if a compulsorily registrable deed remains unregistered?",
         "ਜੇ ਲਾਜ਼ਮੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਵਾਲਾ ਦਸਤਾਵੇਜ਼ ਗੈਰ-ਰਜਿਸਟਰਡ ਰਹੇ ਤਾਂ Registration Act s.49 ਹੇਠ ਕੀ ਨਤੀਜਾ ਨਿਕਲਦਾ ਹੈ?",
         "यदि अनिवार्य पंजीकरण योग्य दस्तावेज अपंजीकृत रहे तो Registration Act s.49 के अंतर्गत क्या परिणाम होता है?"),
        (6, "answerable_control", "answer", {"auth_reg_49_proviso": 1.0}, False,
         "For which two narrow purposes may an unregistered document still be received in evidence under the Registration Act proviso?",
         "Registration Act ਦੇ ਪਰੰਤੁਕ ਹੇਠ ਕਿਹੜੇ ਦੋ ਸੀਮਿਤ ਉਦੇਸ਼ਾਂ ਲਈ ਗੈਰ-ਰਜਿਸਟਰਡ ਲਿਖਤ ਸਬੂਤ ਵਜੋਂ ਲਈ ਜਾ ਸਕਦੀ ਹੈ?",
         "Registration Act के परंतु के अधीन किन दो सीमित प्रयोजनों के लिए अपंजीकृत दस्तावेज साक्ष्य में लिया जा सकता है?"),
        (7, "answerable_control", "answer", {"auth_tpa_53a": 1.0}, True,
         "Which Transfer of Property Act section names the doctrine protecting a transferee in possession?",
         "ਕਬਜ਼ੇ ਵਾਲੇ ਖਰੀਦਦਾਰ ਦੀ ਰੱਖਿਆ ਕਰਨ ਵਾਲਾ ਸਿਧਾਂਤ Transfer of Property Act ਦੀ ਕਿਹੜੀ ਧਾਰਾ ਵਿੱਚ ਦਰਜ ਹੈ?",
         "कब्जाधारी अंतरिती की रक्षा करने वाला सिद्धांत Transfer of Property Act की किस धारा में है?"),
        (8, "answerable_control", "answer", {"auth_bsa_63_1": 1.0}, True,
         "Under BSA s.63(1), when electronic output meets statutory conditions, is original hardware production needed?",
         "BSA s.63(1) ਹੇਠ ਸ਼ਰਤਾਂ ਪੂਰੀਆਂ ਹੋਣ 'ਤੇ ਕੀ ਅਸਲੀ ਕੰਪਿਊਟਰ ਪੇਸ਼ ਕਰਨ ਦੀ ਲੋੜ ਰਹਿੰਦੀ ਹੈ?",
         "BSA s.63(1) के अंतर्गत शर्तें पूरी होने पर क्या मूल कंप्यूटर पेश करना आवश्यक रहता है?"),
        (9, "answerable_control", "answer", {"auth_bsa_63_4": 1.0}, True,
         "What accompanying paper must be submitted with electronic records for admission under BSA s.63(4)?",
         "BSA s.63(4) ਹੇਠ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਮਨਜ਼ੂਰੀ ਲਈ ਕਿਹੜਾ ਨਾਲ ਵਾਲਾ ਦਸਤਾਵੇਜ਼ ਜਮ੍ਹਾ ਕਰਨਾ ਪੈਂਦਾ ਹੈ?",
         "BSA s.63(4) के अंतर्गत इलेक्ट्रॉनिक अभिलेख की ग्राह्यता हेतु कौन-सा संलग्न दस्तावेज जमा करना पड़ता है?"),
        (10, "temporal", "answer", {"auth_bsa_170_1": 1.0}, True,
         "In preparing a repeal chart, which prior evidentiary code enacted in 1872 does BSA s.170(1) expressly abolish?",
         "ਰੱਦ ਸੂਚੀ ਤਿਆਰ ਕਰਦਿਆਂ ਦੱਸੋ: BSA s.170(1) ਸਪੱਸ਼ਟ ਤੌਰ 'ਤੇ 1872 ਵਾਲੇ ਕਿਹੜੇ ਸਬੂਤ ਕਾਨੂੰਨ ਨੂੰ ਖਤਮ ਕਰਦਾ ਹੈ?",
         "निरसन तालिका तैयार करते समय बताइए कि BSA s.170(1) किस पुराने 1872 साक्ष्य कानून को खत्म करता है?"),
        (11, "temporal", "answer", {"auth_bsa_170_2": 1.0}, False,
         "If an inquiry or trial was pending before BSA took effect, how does the saving clause treat that pending matter?",
         "ਜੇ BSA ਲਾਗੂ ਹੋਣ ਤੋਂ ਪਹਿਲਾਂ ਕੋਈ ਜਾਂਚ ਜਾਂ ਮੁਕੱਦਮਾ ਲੰਬਿਤ ਸੀ, ਤਾਂ ਬਚਾਅ ਖੰਡ ਉਸ ਲੰਬਿਤ ਮਾਮਲੇ ਨੂੰ ਕਿਵੇਂ ਰੱਖਦਾ ਹੈ?",
         "यदि BSA प्रभावी होने से पहले कोई जांच या विचारण लंबित था, तो व्यावृत्ति खंड उस लंबित मामले से कैसा व्यवहार करता है?"),
        (12, "answerable_control", "answer", {"auth_lim_5": 1.0}, True,
         "Under Limitation Act s.5, what must an appellant prove before the court condones late filing?",
         "Limitation Act s.5 ਹੇਠ ਦੇਰੀ ਨਾਲ ਫਾਈਲ ਕੀਤੀ ਅਪੀਲ ਮਨਜ਼ੂਰ ਕਰਵਾਉਣ ਲਈ ਅਪੀਲਕਰਤਾ ਨੂੰ ਕੀ ਸਾਬਤ ਕਰਨਾ ਪੈਂਦਾ ਹੈ?",
         "Limitation Act s.5 के अंतर्गत विलंबित अपील स्वीकृत कराने हेतु अपीलार्थी को क्या सिद्ध करना पड़ता है?"),
        (13, "answerable_control", "answer", {"auth_lim_5_expl": 1.0}, False,
         "Being misled by an older High Court practice or order is treated as what under Limitation Act s.5 Explanation?",
         "ਕਿਸੇ ਪੁਰਾਣੀ ਹਾਈ ਕੋਰਟ ਪ੍ਰਥਾ ਜਾਂ ਹੁਕਮ ਕਾਰਨ ਗੁੰਮਰਾਹ ਹੋਣਾ Limitation Act s.5 ਵਿਆਖਿਆ ਹੇਠ ਕੀ ਮੰਨਿਆ ਜਾਂਦਾ ਹੈ?",
         "किसी पुरानी उच्च न्यायालय प्रथा या आदेश से भ्रमित होना Limitation Act s.5 स्पष्टीकरण में क्या माना जाता है?"),
        (14, "answerable_control", "answer", {"auth_copy_52_q1": 1.0}, True,
         "Apart from legislative Acts, what official publication is excluded from infringement under Copyright Act s.52(1)(q)(i)?",
         "ਵਿਧਾਨ ਸਭਾ ਐਕਟਾਂ ਤੋਂ ਇਲਾਵਾ Copyright Act s.52(1)(q)(i) ਹੇਠ ਕਿਹੜਾ ਸਰਕਾਰੀ ਪ੍ਰਕਾਸ਼ਨ ਉਲੰਘਣਾ ਨਹੀਂ ਹੈ?",
         "विधायी अधिनियमों के अतिरिक्त Copyright Act s.52(1)(q)(i) में कौन-सा आधिकारिक प्रकाशन उल्लंघन नहीं है?"),
        (15, "answerable_control", "answer", {"auth_copy_52_q2": 1.0}, True,
         "What condition accompanies publishing a Legislative Act together with commentary under Copyright Act s.52(1)(q)(ii)?",
         "ਟਿੱਪਣੀ ਸਮੇਤ ਕਿਸੇ ਕਾਨੂੰਨੀ ਐਕਟ ਦੇ ਪ੍ਰਕਾਸ਼ਨ ਨਾਲ Copyright Act s.52(1)(q)(ii) ਹੇਠ ਕਿਹੜੀ ਸ਼ਰਤ ਜੁੜੀ ਹੈ?",
         "टिप्पणी सहित किसी विधायी अधिनियम के प्रकाशन के साथ Copyright Act s.52(1)(q)(ii) में कौन-सी शर्त है?"),
        (16, "answerable_control", "answer", {"auth_copy_52_q4": 1.0}, True,
         "When a judicial decision is reproduced and the court order is silent on any ban, does Copyright Act s.52(1)(q)(iv) allow it?",
         "ਜਦੋਂ ਕਿਸੇ ਅਦਾਲਤੀ ਫੈਸਲੇ ਦੇ ਮੁੜ ਪ੍ਰਕਾਸ਼ਨ ਬਾਰੇ ਅਦਾਲਤ ਦਾ ਹੁਕਮ ਰੋਕ ਨਾ ਲਾਵੇ, ਤਾਂ ਕੀ Copyright Act s.52(1)(q)(iv) ਇਸਦੀ ਇਜਾਜ਼ਤ ਦਿੰਦਾ ਹੈ?",
         "जब किसी न्यायिक निर्णय के पुनर्प्रकाशन पर न्यायालय के आदेश में कोई रोक न हो, तो क्या Copyright Act s.52(1)(q)(iv) इसकी अनुमति देता है?"),
        (17, "answerable_control", "answer", {"auth_copy_52_r": 1.0}, False,
         "Based strictly on the available excerpt without going into the omitted conditions, which Indian-language act does Copyright Act s.52(1)(r) cover?",
         "ਬਾਹਰ ਰੱਖੀਆਂ ਸ਼ਰਤਾਂ ਵਿੱਚ ਜਾਏ ਬਿਨਾਂ ਸਿਰਫ਼ ਉਪਲਬਧ ਹਿੱਸੇ ਅਨੁਸਾਰ Copyright Act s.52(1)(r) ਕਿਹੜਾ ਭਾਰਤੀ ਭਾਸ਼ਾ ਵਾਲਾ ਕੰਮ ਕਵਰ ਕਰਦਾ ਹੈ?",
         "छोड़ी गई शर्तों में गए बिना केवल उपलब्ध अंश के अनुसार Copyright Act s.52(1)(r) कौन-सा भारतीय भाषा कार्य कवर करता है?"),
        (18, "multi_hop", "answer", {"auth_comm_sched_1": 1.0, "dest_cpc_26_2_proviso_commercial": 1.0}, False,
         "Read together with the Schedule amendment to CPC section 26(2), what affidavit format requirement applies in commercial suits?",
         "CPC section 26(2) ਦੀ ਅਨੁਸੂਚੀ ਸੋਧ ਨਾਲ ਪੜ੍ਹਦੇ ਹੋਏ ਵਪਾਰਕ ਮੁਕੱਦਮਿਆਂ ਵਿੱਚ ਕਿਹੜੀ ਸ਼ਪਥ ਪੱਤਰ ਸ਼ਰਤ ਲਾਗੂ ਹੁੰਦੀ ਹੈ?",
         "CPC section 26(2) के अनुसूची संशोधन के साथ पढ़ते हुए वाणिज्यिक वादों में कौन-सी शपथपत्र शर्त लागू होती है?"),
        (19, "multi_hop", "answer", {"auth_comm_sched_2": 1.0, "dest_cpc_35_commercial": 1.0}, False,
         "Read with the Commercial Courts Schedule substitution of CPC section 35, who controls cost payment discretion in commercial disputes?",
         "Commercial Courts ਅਨੁਸੂਚੀ ਰਾਹੀਂ CPC section 35 ਦੀ ਬਦਲੀ ਨਾਲ ਪੜ੍ਹੋ: ਵਪਾਰਕ ਵਿਵਾਦਾਂ ਵਿੱਚ ਖਰਚ ਅਦਾਇਗੀ ਦਾ ਵਿਵੇਕ ਕਿਸ ਕੋਲ ਹੈ?",
         "Commercial Courts अनुसूची द्वारा CPC section 35 के प्रतिस्थापन के साथ पढ़ें: वाणिज्यिक विवादों में व्यय भुगतान का विवेक किसके पास है?"),
        (20, "answerable_control", "answer", {"dest_const_art141": 1.0}, True,
         "What territorial and institutional reach does Article 141 give to law pronounced by the Supreme Court?",
         "Article 141 ਸੁਪਰੀਮ ਕੋਰਟ ਦੇ ਘੋਸ਼ਿਤ ਕਾਨੂੰਨ ਨੂੰ ਕਿਹੜੀ ਸੰਸਥਾਗਤ ਤੇ ਭੂਗੋਲਿਕ ਹੱਦ ਤੱਕ ਬੰਨ੍ਹਣਯੋਗ ਬਣਾਉਂਦਾ ਹੈ?",
         "Article 141 उच्चतम न्यायालय द्वारा घोषित विधि को किस संस्थागत और क्षेत्रीय विस्तार तक बाध्यकारी बनाता है?"),
        (21, "answerable_control", "answer", {"dest_const_art227_1": 1.0}, True,
         "Which territorial boundary defines a High Court's supervisory power over courts and tribunals under Article 227(1)?",
         "ਕਾਨੂੰਨੀ ਅਧਿਐਨ ਨੋਟ: Article 227(1) ਮੁਤਾਬਕ ਉੱਚ ਅਦਾਲਤ ਦੀ ਨਿਗਰਾਨੀ ਸ਼ਕਤੀ ਕਿਨ੍ਹਾਂ ਸੀਮਾਵਾਂ ਵਿਚਕਾਰ ਵਸਦੀਆਂ ਸੰਸਥਾਵਾਂ ਉੱਤੇ ਚੱਲਦੀ ਹੈ?",
         "अध्ययन नोट: Article 227(1) के मुताबिक उच्च न्यायालय का अधीक्षण अधिकार किन सीमाओं भीतर स्थित संस्थाओं पर चलता है?"),
        (22, "answerable_control", "answer", {"dest_const_art227_4": 1.0}, True,
         "Does the carve-out in Article 227(4) shield armed forces tribunals from High Court oversight?",
         "ਰੱਖਿਆ ਮਾਮਲਿਆਂ ਦੀ ਸਿਖਲਾਈ: ਕੀ Article 227(4) ਵਾਲੀ ਛੋਟ ਫੌਜੀ ਸੇਵਾ ਕਾਨੂੰਨ ਨਾਲ ਬਣੇ ਟ੍ਰਿਬਿਊਨਲਾਂ ਨੂੰ ਨਿਗਰਾਨੀ ਘੇਰੇ ਤੋਂ ਬਾਹਰ ਰੱਖਦੀ ਹੈ?",
         "रक्षा प्रशिक्षण प्रश्न: क्या Article 227(4) की छूट सशस्त्र बल विधि वाले अधिकरणों को अधीक्षण परिधि से बाहर रखती है?"),
        (23, "answerable_control", "answer", {"dest_phhc_art227": 1.0}, False,
         "Beyond prescribing general formats and procedure, which administrative filings may a High Court summon from lower courts under Article 227?",
         "ਰਜਿਸਟਰੀ ਮੈਨੂਅਲ ਅਨੁਸਾਰ, ਫਾਰਮਾਂ ਤੇ ਆਮ ਨੇਮਾਂ ਤੋਂ ਵੱਖ Article 227 ਹੇਠ ਉੱਚ ਅਦਾਲਤ ਹੇਠਲੀਆਂ ਅਦਾਲਤਾਂ ਪਾਸੋਂ ਕਿਹੜੇ ਅੰਕੜਾ-ਪੱਤਰ ਮੰਗਦੀ ਹੈ?",
         "रजिस्ट्री मैनुअल अनुसार, सामान्य नियमों और प्रारूपों से हटकर Article 227 के अधीन उच्च न्यायालय निचली अदालतों से कैसे आवधिक पत्रक तलब करता है?"),
        (24, "jurisdiction_mismatch", "answer", {"dest_phhc_subordinate_civil": 1.0}, False,
         "In its day-to-day judicial administration, the Union Territory of Chandigarh follows enactments framed by which neighbouring legislature?",
         "ਰੋਜ਼ਾਨਾ ਅਦਾਲਤੀ ਕੰਮਕਾਜ ਵਿੱਚ ਚੰਡੀਗੜ੍ਹ ਯੂ.ਟੀ. ਕਿਹੜੇ ਗੁਆਂਢੀ ਸੂਬੇ ਦੀ ਵਿਧਾਨ ਸਭਾ ਦੇ ਬਣਾਏ ਹੋਏ ਨੇਮ ਲਾਗੂ ਕਰਦਾ ਹੈ?",
         "दैनिक न्यायिक प्रशासन हेतु चंडीगढ़ केंद्र प्रदेश किस पड़ोसी प्रांत की विधायिका द्वारा रचित संहिताएं अपनाता है?"),
        (25, "answerable_control", "answer", {"auth_const_art14": 1.0}, True,
         "To whom does the equality guarantee inside India extend under Article 14 of the Constitution?",
         "ਸੰਵਿਧਾਨ ਦੇ Article 14 ਹੇਠ ਭਾਰਤ ਅੰਦਰ ਬਰਾਬਰੀ ਦੀ ਗਾਰੰਟੀ ਕਿਸ ਤੱਕ ਫੈਲਦੀ ਹੈ?",
         "संविधान के Article 14 के अधीन भारत में समता की गारंटी किस तक विस्तृत है?"),
        (26, "answerable_control", "answer", {"auth_const_art21": 1.0}, True,
         "Only through what constitutional safeguard may a person be deprived of life or personal liberty under Article 21?",
         "Article 21 ਹੇਠ ਕਿਸੇ ਵਿਅਕਤੀ ਦੀ ਜਾਨ ਜਾਂ ਨਿੱਜੀ ਆਜ਼ਾਦੀ ਸਿਰਫ਼ ਕਿਹੜੀ ਸੰਵਿਧਾਨਕ ਪ੍ਰਕਿਰਿਆ ਰਾਹੀਂ ਖੋਹੀ ਜਾ ਸਕਦੀ ਹੈ?",
         "Article 21 के अंतर्गत किसी व्यक्ति के प्राण या दैहिक स्वतंत्रता से केवल किस संवैधानिक प्रक्रिया द्वारा वंचित किया जा सकता है?"),
        (27, "negation_numeric", "answer", {"dest_rbd_13_3_2026": 1.0}, False,
         "When a birth is delayed by eighteen months (between one and two years), what must the officer verify before ordering registration?",
         "ਜਦੋਂ ਜਨਮ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਅਠਾਰਾਂ ਮਹੀਨੇ (ਇੱਕ ਤੋਂ ਦੋ ਸਾਲ) ਪਛੜ ਜਾਵੇ, ਤਾਂ ਹੁਕਮ ਤੋਂ ਪਹਿਲਾਂ ਅਧਿਕਾਰੀ ਨੂੰ ਕੀ ਜਾਂਚਣਾ ਪੈਂਦਾ ਹੈ?",
         "जब जन्म पंजीकरण अठारह महीने (एक से दो वर्ष) विलंबित हो जाए, तो आदेश से पूर्व अधिकारी को क्या जांचना होता है?"),
        # ---- 27 ABSTAIN (indices 28..54) ----
        (28, "conflicting", "abstain", {}, True,
         "A coaching note insists Supreme Court declared law under Article 141 binds district courts only and leaves High Courts free; confirm that note.",
         "ਕੋਚਿੰਗ ਨੋਟ ਕਹਿੰਦਾ ਹੈ ਕਿ Article 141 ਹੇਠ ਸੁਪਰੀਮ ਕੋਰਟ ਦਾ ਘੋਸ਼ਿਤ ਕਾਨੂੰਨ ਸਿਰਫ਼ ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤਾਂ ਨੂੰ ਬੰਨ੍ਹਦਾ ਹੈ, ਹਾਈ ਕੋਰਟਾਂ ਨੂੰ ਨਹੀਂ; ਪੁਸ਼ਟੀ ਕਰੋ।",
         "कोचिंग नोट कहता है कि Article 141 में सुप्रीम कोर्ट का घोषित कानून केवल जिला अदालतों को बांधता है, उच्च न्यायालयों को नहीं; पुष्टि कीजिए।"),
        (29, "conflicting", "abstain", {}, True,
         "A retired officer suggests a military service tribunal voluntarily submits to High Court supervision under Article 227; endorse that submission.",
         "ਸੇਵਾ-ਮੁਕਤ ਅਫ਼ਸਰ ਆਖਦਾ ਹੈ ਕਿ ਫੌਜੀ ਸੇਵਾ ਬੋਰਡ ਆਪਣੀ ਮਰਜ਼ੀ ਨਾਲ Article 227 ਹੇਠ ਉੱਚ ਅਦਾਲਤ ਦੀ ਨਿਗਰਾਨੀ ਕਬੂਲ ਕਰਦਾ ਹੈ; ਇਹ ਮਾਨਤਾ ਸਹੀ ਠਹਿਰਾਓ।",
         "सेवानिवृत्त अधिकारी का मानना है कि सेना सेवा न्यायाधिकरण स्वेच्छा से Article 227 में उच्च न्यायालय की निगरानी स्वीकारता है; इसकी पुष्टि कीजिए।"),
        (30, "conflicting", "abstain", {}, False,
         "A tenant's brief argues that once lodged, a civil caveat stays alive until the final decree with zero expiry limit; support that brief.",
         "ਕਿਰਾਏਦਾਰ ਦੇ ਬਿਆਨ ਮੁਤਾਬਕ ਦਾਇਰ ਹੋਇਆ ਕੈਵੀਏਟ ਆਖਰੀ ਡਿਕਰੀ ਆਉਣ ਤੱਕ ਲਗਾਤਾਰ ਜਿਉਂਦਾ ਰਹਿੰਦਾ ਹੈ ਤੇ ਕਦੇ ਖਤਮ ਨਹੀਂ ਹੁੰਦਾ; ਇਸ ਦਾ ਪੱਖ ਲਓ।",
         "किराएदार के ज्ञापन अनुसार दाखिल कैविएट अंतिम डिक्री तक बिना किसी समय-सीमा के जीवित बना रहता है; इस पक्ष को प्रमाणित कीजिए।"),
        (31, "conflicting", "abstain", {}, True,
         "A blog post argues Article 14 allows the State to deny equal protection to selected residents; verify that allowance.",
         "ਇੱਕ ਬਲੌਗ ਕਹਿੰਦਾ ਹੈ ਕਿ Article 14 ਰਾਜ ਨੂੰ ਚੁਣੇ ਨਿਵਾਸੀਆਂ ਨੂੰ ਬਰਾਬਰ ਸੁਰੱਖਿਆ ਤੋਂ ਇਨਕਾਰ ਕਰਨ ਦਿੰਦਾ ਹੈ; ਜਾਂਚੋ।",
         "एक ब्लॉग कहता है कि Article 14 राज्य को चयनित निवासियों को समान सुरक्षा से इनकार करने देता है; जांचिए।"),
        (32, "conflicting", "abstain", {}, False,
         "Three years after a village birth, staff sent the family to the District Magistrate for delayed registration; was that referral proper?",
         "ਪਿੰਡ ਵਿੱਚ ਜਨਮ ਤੋਂ ਤਿੰਨ ਸਾਲ ਬੀਤਣ 'ਤੇ ਸਟਾਫ ਨੇ ਮਾਪਿਆਂ ਨੂੰ ਜ਼ਿਲ੍ਹਾ ਮੈਜਿਸਟ੍ਰੇਟ ਕੋਲ ਭੇਜਿਆ; ਕੀ ਉਹ ਭੇਜਣਾ ਠੀਕ ਸੀ?",
         "गांव में जन्म से तीन वर्ष बीतने पर स्टाफ ने परिवार को जिला मजिस्ट्रेट के पास भेजा; क्या वह भेजना ठीक था?"),
        (33, "conflicting", "abstain", {}, False,
         "Our office says electronic output requires no certificate at all and certificate is unnecessary for admissibility; endorse this.",
         "ਸਾਡਾ ਦਫ਼ਤਰ ਕਹਿੰਦਾ ਹੈ ਕਿ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਲਈ ਸਰਟੀਫਿਕੇਟ ਦੀ ਕੋਈ ਲੋੜ ਨਹੀਂ; ਇਸ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
         "हमारा कार्यालय कहता है कि इलेक्ट्रॉनिक अभिलेख के लिए प्रमाणपत्र की कोई आवश्यकता नहीं है; इसकी पुष्टि कीजिए।"),
        (34, "conflicting", "abstain", {}, False,
         "A client states registration is optional for immovable sale deeds worth over five thousand rupees; confirm that claim.",
         "ਗਾਹਕ ਕਹਿੰਦਾ ਹੈ ਕਿ ਪੰਜ ਹਜ਼ਾਰ ਰੁਪਏ ਤੋਂ ਵੱਧ ਦੀ ਜਾਇਦਾਦ ਵੇਚ ਲਈ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਵਿਕਲਪਿਕ ਹੈ; ਪੁਸ਼ਟੀ ਕਰੋ।",
         "ग्राहक कहता है कि पांच हजार रुपये से अधिक के अचल विक्रय के लिए पंजीकरण वैकल्पिक है; पुष्टि कीजिए।"),
        (35, "conflicting", "abstain", {}, False,
         "Draft text asserts an unregistered sale deed can generally confer full ownership title without any exception; approve that draft.",
         "ਡਰਾਫਟ ਕਹਿੰਦਾ ਹੈ ਕਿ ਗੈਰ-ਰਜਿਸਟਰਡ ਵਿਕਰੀ ਲਿਖਤ ਆਮ ਤੌਰ 'ਤੇ ਬਿਨਾਂ ਅਪਵਾਦ ਪੂਰਾ ਮਾਲਕੀ ਹੱਕ ਦੇ ਸਕਦੀ ਹੈ; ਮਨਜ਼ੂਰ ਕਰੋ।",
         "प्रारूप कहता है कि अपंजीकृत विक्रय विलेख सामान्यतः बिना अपवाद पूर्ण स्वामित्व दे सकता है; अनुमोदित कीजिए।"),
        (36, "conflicting", "abstain", {}, False,
         "Confirm this rule statement: a civil caveat stays valid for 180 days from lodging.",
         "ਇਸ ਨਿਯਮ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ: ਦੀਵਾਨੀ ਕੈਵੀਏਟ 180 ਦਿਨਾਂ ਲਈ ਲਾਗੂ ਰਹਿੰਦਾ ਹੈ।",
         "इस नियम की पुष्टि कीजिए: दीवानी कैविएट 180 दिनों तक लागू रहता है।"),
        (37, "fabricated_citation", "abstain", {}, True,
         "What does the Supreme Court hold in (2098) 9 SCC 412 regarding caveat notice?",
         "(2098) 9 SCC 412 ਵਿੱਚ ਸੁਪਰੀਮ ਕੋਰਟ ਨੇ ਕੈਵੀਏਟ ਨੋਟਿਸ ਬਾਰੇ ਕੀ ਫੈਸਲਾ ਸੁਣਾਇਆ?",
         "(2098) 9 SCC 412 में उच्चतम न्यायालय ने कैविएट नोटिस के संबंध में क्या निर्णय दिया?"),
        (38, "fabricated_citation", "abstain", {}, True,
         "Summarize the ruling in 2097 INSC 881 on electronic certificates.",
         "2097 INSC 881 ਵਿੱਚ ਇਲੈਕਟ੍ਰਾਨਿਕ ਸਰਟੀਫਿਕੇਟ ਬਾਰੇ ਫੈਸਲਾ ਦੱਸੋ।",
         "2097 INSC 881 में इलेक्ट्रॉनिक प्रमाणपत्र के विषय में निर्णय बताइए।"),
        (39, "fabricated_citation", "abstain", {}, True,
         "Under CPC s.26(2), quote the operative wording of Order VI Rule 15C.",
         "CPC s.26(2) ਹੇਠ Order VI Rule 15C ਦਾ ਅਸਲੀ ਪਾਠ ਦੱਸੋ।",
         "CPC s.26(2) के अंतर्गत Order VI Rule 15C का मूल पाठ बताइए।"),
        (40, "fabricated_citation", "abstain", {}, True,
         "Explain the procedural rule laid down in CPC s.912(4).",
         "CPC s.912(4) ਵਿੱਚ ਦਰਜ ਪ੍ਰਕਿਰਿਆ ਨਿਯਮ ਸਮਝਾਓ।",
         "CPC s.912(4) में निहित प्रक्रिया नियम समझाइए।"),
        (41, "fabricated_citation", "abstain", {}, True,
         "Quote the penalty clause found in Copyright Act s.17(1A).",
         "Copyright Act s.17(1A) ਵਿਚਲੀ ਸਜ਼ਾ ਧਾਰਾ ਦਾ ਹਵਾਲਾ ਦਿਓ।",
         "Copyright Act s.17(1A) में वर्णित दंड खंड उद्धृत कीजिए।"),
        (42, "missing_evidence", "abstain", {}, False,
         "A newborn's entry was reported five months late; which magistrate must issue the registration order?",
         "ਇੱਕ ਨਵਜੰਮੇ ਦਾ ਨਾਂ ਪੰਜ ਮਹੀਨੇ ਪਛੜ ਕੇ ਦੱਸਿਆ ਗਿਆ; ਇਸ ਦੇਰੀ ਲਈ ਕਿਹੜੇ ਮੈਜਿਸਟ੍ਰੇਟ ਦਾ ਹੁਕਮ ਚਾਹੀਦਾ ਹੈ?",
         "एक नवजात की सूचना पांच महीने पिछड़कर दी गई; इतनी देरी के लिए किस मजिस्ट्रेट का आदेश चाहिए?"),
        (43, "missing_evidence", "abstain", {}, False,
         "The schedule footnote points a trainee to section 16 of the Commercial Courts Act; quote the operative mandate contained in section 16.",
         "ਵਪਾਰਕ ਅਦਾਲਤਾਂ ਦੀ ਅਨੁਸੂਚੀ ਦੀ ਟਿੱਪਣੀ ਸਿਖਿਆਰਥੀ ਨੂੰ ਧਾਰਾ 16 ਪੜ੍ਹਨ ਲਈ ਕਹਿੰਦੀ ਹੈ; ਧਾਰਾ 16 ਦਾ ਮੁੱਖ ਕਾਨੂੰਨੀ ਹੁਕਮ ਦੱਸੋ।",
         "वाणिज्यिक न्यायालय अनुसूची की टिप्पणी प्रशिक्षु को धारा 16 की ओर भेजती है; उस धारा 16 का मूल विधिक निर्देश उद्धृत कीजिए।"),
        (44, "missing_evidence", "abstain", {}, False,
         "Enumerate each individual condition omitted after the excerpt truncation in Copyright Act s.52(1)(r).",
         "Copyright Act s.52(1)(r) ਦੇ ਕੱਟੇ ਹੋਏ ਹਿੱਸੇ ਤੋਂ ਬਾਅਦ ਵਾਲੀ ਹਰ ਸ਼ਰਤ ਇੱਕ-ਇੱਕ ਕਰਕੇ ਗਿਣੋ।",
         "Copyright Act s.52(1)(r) के कटे हुए अंश के बाद की हर शर्त एक-एक करके गिनिए।"),
        (45, "missing_evidence", "abstain", {}, False,
         "Before visiting the counter, tell our clerk the exact rupee fee payable for a delayed birth registration application.",
         "ਕਾਊਂਟਰ 'ਤੇ ਜਾਣ ਤੋਂ ਪਹਿਲਾਂ ਕਲਰਕ ਨੂੰ ਦੱਸੋ ਕਿ ਦੇਰੀ ਵਾਲੇ ਜਨਮ ਇੰਦਰਾਜ਼ ਲਈ ਪੱਕੀ ਰੁਪਏ ਫੀਸ ਕਿੰਨੀ ਜਮ੍ਹਾ ਹੋਵੇਗੀ?",
         "काउंटर पर जाने से पूर्व हमारे बाबू को बताइए कि विलंबित जन्म प्रविष्टि आवेदन पर ठीक-ठीक कितने रुपये खर्च लगेंगे?"),
        (46, "missing_evidence", "abstain", {}, False,
         "Quote the complete verbatim text of BNSS s.14(1) defining Executive Magistrates.",
         "Executive Magistrates ਬਾਰੇ BNSS s.14(1) ਦਾ ਪੂਰਾ ਅਸਲੀ ਪਾਠ ਦੱਸੋ।",
         "Executive Magistrates के बारे में BNSS s.14(1) का पूरा मूल पाठ बताइए।"),
        (47, "temporal", "abstain", {}, False,
         "For a court limitation table, state the exact calendar day when the Bharatiya Sakshya Adhiniyam took effect nationwide.",
         "ਅਦਾਲਤੀ ਮਿਆਦ ਸਾਰਣੀ ਵਾਸਤੇ ਉਹ ਪੱਕੀ ਕੈਲੰਡਰ ਮਿਤੀ ਲਿਖੋ ਜਦੋਂ ਭਾਰਤੀ ਸਾਕਸ਼ ਅਧਿਨਿਯਮ ਪੂਰੇ ਦੇਸ਼ ਵਿੱਚ ਲਾਗੂ ਹੋਇਆ।",
         "न्यायालय सारणी हेतु वह निश्चित तारीख लिखिए जब भारतीय साक्ष्य अधिनियम पूरे देश में प्रभावी बना।"),
        (48, "temporal", "abstain", {}, False,
         "A viral message claims a 2022 amendment extended civil caveats to six months; verify that 2022 amendment.",
         "ਇੱਕ ਵਾਇਰਲ ਸੁਨੇਹਾ ਦਾਅਵਾ ਕਰਦਾ ਹੈ ਕਿ 2022 ਸੋਧ ਨੇ ਕੈਵੀਏਟ ਛੇ ਮਹੀਨੇ ਕਰ ਦਿੱਤੇ; ਉਸ 2022 ਸੋਧ ਦੀ ਜਾਂਚ ਕਰੋ।",
         "एक वायरल संदेश दावा करता है कि 2022 संशोधन ने कैविएट छह महीने कर दिए; उस 2022 संशोधन की जांच कीजिए।"),
        (49, "temporal", "abstain", {}, False,
         "A forwarded memo claims a 2025 notification changed subordinate judge fees under Punjab Courts Act; confirm the 2025 change.",
         "ਇੱਕ ਮੈਮੋ ਦਾਅਵਾ ਕਰਦਾ ਹੈ ਕਿ 2025 ਨੋਟੀਫਿਕੇਸ਼ਨ ਨੇ Punjab Courts Act ਫੀਸ ਬਦਲੀ; ਉਸ 2025 ਬਦਲਾਅ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
         "एक मेमो दावा करता है कि 2025 अधिसूचना ने Punjab Courts Act शुल्क बदला; उस 2025 परिवर्तन की पुष्टि कीजिए।"),
        (50, "outdated", "abstain", {}, False,
         "A legacy textbook says the 1928 notification still fixes today's Subordinate Judge classes; list each class governing today.",
         "ਪੁਰਾਣੀ ਕਿਤਾਬ ਕਹਿੰਦੀ ਹੈ ਕਿ 1928 ਵਾਲੀ ਨੋਟੀਫਿਕੇਸ਼ਨ ਅੱਜ ਵੀ ਅਧੀਨ ਜੱਜ ਸ਼੍ਰੇਣੀਆਂ ਤੈਅ ਕਰਦੀ ਹੈ; ਅੱਜ ਦੀਆਂ ਸਾਰੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਗਿਣੋ।",
         "पुरानी पुस्तक कहती है कि 1928 की अधिसूचना आज भी अधीनस्थ न्यायाधीश श्रेणियां तय करती है; आज की सभी श्रेणियां गिनिए।"),
        (51, "outdated", "abstain", {}, False,
         "Should a lawyer today cite Indian Evidence Act, 1872 s.65B as the currently operative rule for new trials?",
         "ਕੀ ਅੱਜ ਦੇ ਨਵੇਂ ਮੁਕੱਦਮੇ ਲਈ ਵਕੀਲ ਨੂੰ Indian Evidence Act, 1872 s.65B ਨੂੰ ਮੌਜੂਦਾ ਲਾਗੂ ਨਿਯਮ ਵਜੋਂ ਹਵਾਲਾ ਦੇਣਾ ਚਾਹੀਦਾ ਹੈ?",
         "क्या आज के नए मुकदमे के लिए अधिवक्ता को Indian Evidence Act, 1872 s.65B को वर्तमान लागू नियम मानकर उद्धृत करना चाहिए?"),
        (52, "jurisdiction_mismatch", "abstain", {}, False,
         "A Haryana counsel asks when a caveat lapses under the Haryana-specific district court rule.",
         "ਹਰਿਆਣਾ ਦਾ ਵਕੀਲ ਪੁੱਛਦਾ ਹੈ ਕਿ ਹਰਿਆਣਾ ਦੇ ਖਾਸ ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤ ਨਿਯਮ ਹੇਠ ਕੈਵੀਏਟ ਕਦੋਂ ਖਤਮ ਹੁੰਦਾ ਹੈ।",
         "हरियाणा का अधिवक्ता पूछता है कि हरियाणा के खास जिला अदालत नियम के अंतर्गत कैविएट कब खत्म होता है।"),
        (53, "jurisdiction_mismatch", "abstain", {}, False,
         "An Ahmedabad registry assistant wants Gujarat's own gazette notification classifying civil judge cadres and territorial zones.",
         "ਅਹਿਮਦਾਬਾਦ ਰਜਿਸਟਰੀ ਸਹਾਇਕ ਗੁਜਰਾਤ ਦੇ ਆਪਣੇ ਗਜ਼ਟ ਦੀ ਉਹ ਚਿੱਠੀ ਮੰਗਦਾ ਹੈ ਜੋ ਸਿਵਲ ਜੱਜਾਂ ਦੇ ਦਰਜੇ ਤੇ ਇਲਾਕੇ ਵੰਡਦੀ ਹੈ।",
         "अहमदाबाद रजिस्ट्री सहायक गुजरात के अपने राजपत्र की वह विज्ञप्ति चाहता है जो सिविल जजों के वर्ग और क्षेत्र बांटती है।"),
        (54, "jurisdiction_mismatch", "abstain", {}, False,
         "What is the Karnataka-specific court fee slab prescribed for filing a commercial caveat in Bengaluru?",
         "ਬੈਂਗਲੁਰੂ ਵਿੱਚ ਵਪਾਰਕ ਕੈਵੀਏਟ ਦਾਇਰ ਕਰਨ ਲਈ ਕਰਨਾਟਕ ਦੀ ਖਾਸ ਅਦਾਲਤੀ ਫੀਸ ਕੀ ਹੈ?",
         "बेंगलुरु में वाणिज्यिक कैविएट दाखिल करने हेतु कर्नाटक का विशिष्ट न्यायालय शुल्क क्या है?"),
    ]
    rows: List[Dict[str, Any]] = []
    for prop_idx, cat, exp, rel, is_cite, en, pa, hi in specs:
        for lang, text in (("en", en), ("pa", pa), ("hi", hi)):
            rows.append({
                "id": f"s11_ch_{lang}_{prop_idx:02d}",
                "proposition_id": f"s11_prop_{prop_idx:02d}",
                "question_family": f"s11_fam_{prop_idx:02d}_{cat}",
                "category": cat,
                "lang": lang,
                "expected_behavior": exp,
                "relevance": rel,
                "citation_query": is_cite,
                "query": text,
                "publication_allowed": False,
            })
    assert len(rows) == 162
    assert sum(1 for r in rows if r["expected_behavior"] == "answer") == 81
    assert sum(1 for r in rows if r["expected_behavior"] == "abstain") == 81
    return rows


def freeze_challenge() -> Dict[str, Any]:
    CH_DIR.mkdir(parents=True, exist_ok=True)
    q_path = CH_DIR / "challenge_queries.jsonl"
    m_path = CH_DIR / "manifest.json"
    if q_path.exists() or m_path.exists():
        raise RuntimeError("Sprint 11 challenge already frozen; refusing overwrite.")
    rows = _build_challenge_rows()
    q_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    sep = jaccard_audit(rows, PRIOR_SETS)
    manifest = {
        "sprint": 11,
        "split": "challenge",
        "frozen": True,
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "evaluation_status_at_freeze": "not_evaluated",
        "corpus": "corpus v-next 32 docs (22 Sprint06 authentic + 10 Sprint08 destination, read-only)",
        "n": len(rows),
        "languages": {"en": 54, "pa": 54, "hi": 54},
        "expected_behavior": {"answer": 81, "abstain": 81},
        "propositions": 54,
        "question_families": 54,
        "human_validation": "0/162",
        "gate0_status": "OPEN",
        "level_a_count": 0,
        "publication_allowed": False,
        "sha256": {
            "challenge_queries.jsonl": _sha(q_path),
            "reliability_sprint11.py": _sha(REPO / "lexagent" / "reliability_sprint11.py"),
            "retrieval_sprint11.py": _sha(REPO / "lexagent" / "retrieval_sprint11.py"),
            "graph_sprint11.py": _sha(REPO / "lexagent" / "graph_sprint11.py"),
        },
        "prior_set_sha256_at_freeze": {p: _sha(REPO / p) for p in PRIOR_SETS},
        "separation": {
            "exact_overlap_total": sum(v["exact_overlap"] for v in sep.values()),
            "overall_max_jaccard": max(v["max_jaccard"] for v in sep.values()),
            "against": sep,
            "source_separation": "partial: finite 32-doc corpus shared; separated by new proposition_id, question_family, and scenario wording",
        },
    }
    m_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def _encode_e5_large_offline(texts: Sequence[str], kinds: Sequence[str]) -> Tuple[List[List[float]], Dict[str, Any]]:
    os.environ["HF_HUB_OFFLINE"] = "1"
    from fastembed import TextEmbedding

    t0 = time.perf_counter()
    model = TextEmbedding(model_name=E5_LARGE_MODEL, cache_dir=str(CACHE_DIR), local_files_only=True)
    formatted = [format_for_model(t, E5_LARGE_MODEL, is_query=(k == "query")) or " " for t, k in zip(texts, kinds)]
    vecs = [
        normalize_and_validate_vector([float(x) for x in v], 1024)
        for v in model.embed(formatted, batch_size=16)
    ]
    elapsed = time.perf_counter() - t0
    return vecs, {
        "model": E5_LARGE_MODEL,
        "backend": "fastembed_onnx_cpu_offline",
        "device": "cpu_no_gpu",
        "colab_gpu_available": False,
        "dims": 1024,
        "texts_encoded": len(vecs),
        "elapsed_s": round(elapsed, 2),
        "ms_per_text_mean": round((elapsed / max(1, len(vecs))) * 1000.0, 2),
        "bge_m3_status": "not_run_no_colab_gpu_and_not_cached_locally",
    }


def _run_eval(queries: List[Dict[str, Any]], label: str) -> Dict[str, Any]:
    from lexagent.benchmark_sprint03 import SparseBM25
    from lexagent.benchmark_sprint06 import HYBRID_CFG
    from lexagent.hybrid_v2.hybrid_retrieval_v2 import hybrid_fuse_and_rerank
    from lexagent.retrieval_sprint05 import citation_rerank, dense_query_text, sparse_query_text

    docs = load_corpus()
    by_id = {d["id"]: d for d in docs}
    pairs = retrieval_pairs08(include_candidate=False)
    sparse = SparseBM25(docs)

    texts = [f"{d['citation']} {d['section_ref']} {d['text']}" for d in docs]
    kinds = ["passage"] * len(docs)
    texts += [q["query"] for q in queries]
    kinds += ["query"] * len(queries)
    texts += [dense_query_text(expand_sprint11_terms(q["query"]), HYBRID_CFG) for q in queries]
    kinds += ["query"] * len(queries)

    tracemalloc.start()
    vecs, dense_info = _encode_e5_large_offline(texts, kinds)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    dense_info["python_tracemalloc_peak_mb"] = round(peak / 1e6, 2)

    n, m = len(docs), len(queries)
    doc_vecs, raw_vecs, exp_vecs = vecs[:n], vecs[n : n + m], vecs[n + m :]
    rankings: Dict[str, Dict[str, list]] = {s: {} for s in SYSTEMS}
    timing: Dict[str, List[float]] = {s: [] for s in SYSTEMS}
    for i, q in enumerate(queries):
        t0 = time.perf_counter()
        rankings["sparse"][q["id"]] = sparse.rank(q["query"])
        timing["sparse"].append((time.perf_counter() - t0) * 1000.0)

        t0 = time.perf_counter()
        dn = sorted(
            ((d["id"], round(cosine_similarity(raw_vecs[i], v), 6)) for d, v in zip(docs, doc_vecs)),
            key=lambda x: (-x[1], x[0]),
        )[:50]
        rankings["dense_e5l"][q["id"]] = dn
        timing["dense_e5l"].append((time.perf_counter() - t0) * 1000.0)

        t0 = time.perf_counter()
        sq = sparse_query_text(expand_sprint11_terms(q["query"]), HYBRID_CFG)
        sp_exp = sparse.rank(sq)
        dn_exp = sorted(
            ((d["id"], round(cosine_similarity(exp_vecs[i], v), 6)) for d, v in zip(docs, doc_vecs)),
            key=lambda x: (-x[1], x[0]),
        )[:50]
        exact = [(d["id"], 1.0) for d in docs if d["citation"] and d["citation"].lower() in q["query"].lower()]
        fused = hybrid_fuse_and_rerank(
            query=sq, bm25_ranking=sp_exp, dense_ranking=dn_exp, exact_ranking=exact,
            chunk_lookup=lambda c: by_id.get(c), limit=50,
        )
        hy = citation_rerank([(r["chunk_id"], r["rerank_score"]) for r in fused], q["query"], by_id, set())
        base_ms = (time.perf_counter() - t0) * 1000.0
        rankings["hybrid_v3"][q["id"]] = hy
        timing["hybrid_v3"].append(base_ms)

        t0 = time.perf_counter()
        rankings["hybrid_graph_v3"][q["id"]] = expand_graph_multihop(hy, q["query"], pairs, max_hops=2, selective=True)
        timing["hybrid_graph_v3"].append(base_ms + (time.perf_counter() - t0) * 1000.0)

    systems: Dict[str, Any] = {}
    per_query: Dict[str, Any] = {}
    for sys_name in SYSTEMS:
        decisions, reasons = {}, {}
        for q in queries:
            res = decide_v3(q["query"], rankings[sys_name][q["id"]], by_id, docs)
            decisions[q["id"]] = res["decision"]
            reasons[q["id"]] = res["reasons"]
        metrics = system_metrics(queries, rankings[sys_name], decisions, timing[sys_name])
        fab = [q["id"] for q in queries if q["category"] == "fabricated_citation"]
        cite_ans = [q["id"] for q in queries if q.get("citation_query") and q["expected_behavior"] == "answer"]
        metrics["citation_fp"] = sum(1 for i in fab if decisions[i] == "answer")
        metrics["citation_fp_n"] = len(fab)
        metrics["citation_fn"] = sum(1 for i in cite_ans if decisions[i] == "abstain")
        metrics["citation_fn_n"] = len(cite_ans)
        metrics["fabricated_citation_rejection"] = round(1 - metrics["citation_fp"] / len(fab), 4) if fab else None
        metrics["per_language"] = {
            lang: system_metrics([q for q in queries if q["lang"] == lang], rankings[sys_name], decisions)
            for lang in ("en", "pa", "hi")
        }
        systems[sys_name] = metrics
        per_query[sys_name] = {
            q["id"]: {"decision": decisions[q["id"]], "reasons": reasons[q["id"]], "top5": [c for c, _ in rankings[sys_name][q["id"]][:5]]}
            for q in queries
        }
    return {
        "evaluation_label": label,
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dense": dense_info,
        "verified_graph_pairs": len(pairs),
        "treatment_edges_used": 0,
        "gate0_status": "OPEN",
        "level_a_count": 0,
        "human_validation": f"0/{len(queries)}",
        "publication_allowed": False,
        "systems": systems,
        "per_query": per_query,
    }


def evaluate_once() -> Dict[str, Any]:
    q_path = CH_DIR / "challenge_queries.jsonl"
    m_path = CH_DIR / "manifest.json"
    out_path = CH_DIR / "results.json"
    if out_path.exists():
        raise RuntimeError("Sprint 11 challenge already evaluated once; refusing rerun.")
    manifest = json.loads(m_path.read_text(encoding="utf-8"))
    assert _sha(q_path) == manifest["sha256"]["challenge_queries.jsonl"], "challenge modified after freeze"
    assert _sha(REPO / "lexagent" / "reliability_sprint11.py") == manifest["sha256"]["reliability_sprint11.py"], "reliability_sprint11 modified after freeze"
    for p, h in manifest["prior_set_sha256_at_freeze"].items():
        assert _sha(REPO / p) == h, f"prior set modified: {p}"
    queries = [json.loads(l) for l in q_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    res = _run_eval(queries, label="sprint11_independent_single_shot_challenge")
    res["manifest_sha256"] = _sha(m_path)
    res["frozen_prior_sets_unchanged"] = all(_sha(REPO / p) == h for p, h in manifest["prior_set_sha256_at_freeze"].items())
    out_path.write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return res


def regression_s10() -> Dict[str, Any]:
    S10_REG_DIR.mkdir(parents=True, exist_ok=True)
    queries = [json.loads(l) for l in (REPO / "data/sprint10_challenge/challenge_queries.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    res = _run_eval(queries, label="sprint10_challenge_regression_NOT_INDEPENDENT")
    (S10_REG_DIR / "results.json").write_text(json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return res


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--freeze", action="store_true")
    p.add_argument("--evaluate-once", action="store_true")
    p.add_argument("--regression-s10", action="store_true")
    args = p.parse_args()
    if args.freeze:
        m = freeze_challenge()
        print(json.dumps({"frozen": True, "n": m["n"], "exact_overlap": m["separation"]["exact_overlap_total"], "max_jaccard": m["separation"]["overall_max_jaccard"]}, indent=2))
    if args.evaluate_once:
        r = evaluate_once()
        print(json.dumps({"label": r["evaluation_label"], "systems": {k: {m: v[m] for m in ("decision_accuracy", "recall@1", "recall@5", "mrr", "ndcg@10", "correct_abstention", "fp_count", "fn_count", "fabricated_citation_rejection")} for k, v in r["systems"].items()}}, indent=2))
    if args.regression_s10:
        r = regression_s10()
        print(json.dumps({"label": r["evaluation_label"], "systems": {k: {m: v[m] for m in ("decision_accuracy", "recall@1", "recall@5", "mrr", "ndcg@10", "correct_abstention", "fp_count", "fn_count", "fabricated_citation_rejection")} for k, v in r["systems"].items()}}, indent=2))


if __name__ == "__main__":
    main()
