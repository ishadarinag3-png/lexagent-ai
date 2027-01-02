"""Sprint 12 independent held-out benchmark builder, freezer, and single-shot evaluator.

Strict Rs.0, offline (`HF_HUB_OFFLINE=1` using locally cached `Qdrant/multilingual-e5-large-onnx`),
zero live API calls, `publication_allowed=False`, Gate 0 OPEN, Level A 0.
Human validation: 0/180 (agent-authored queries/gold; engineering signal only).

Evaluates 5 systems on identical 32-doc corpus, frozen queries, and `decide_v4` layer:
  1. `sparse`                 : raw BM25 (no expansion)
  2. `dense_e5l`              : genuine offline `intfloat/multilingual-e5-large` 1024-dim ONNX
  3. `hybrid_rrf_v4`          : expanded BM25 + E5-Large via `hybrid_v2` RRF (k=60)
  4. `hybrid_rrf_rerank_v4`   : + `multilingual_token_rerank` (citation/section/script/temporal)
  5. `hybrid_rrf_rerank_graph`: + selective cycle-safe 2-hop verified-only GraphRAG (`graph_sprint11`)

Also measures:
  - Authentic multi-hop `pair_recall@5` (both gold docs in top-5) over 30 linked-provision queries
  - Peak RSS (`resource.getrusage`), `tracemalloc` peak, CPU/GPU telemetry (`gpu_vram_mb`)
  - Real SQLite checkpoint interrupt-and-resume recovery verification on E5-Large vectors
  - `regression_s11()`: explicitly labelled `sprint11_challenge_regression_NOT_INDEPENDENT`
  - `BAAI/bge-m3`: `pending_owner_colab_gpu_run` on this CPU-only VM (never fabricated!)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import time
import tracemalloc
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from lexagent.advanced_retrieval import multilingual_token_rerank
from lexagent.colab_embeddings import (
    BGE_M3_MODEL,
    E5_LARGE_MODEL,
    ColabEmbeddingCheckpointManager,
    current_peak_rss_mb,
    format_for_model,
    normalize_and_validate_vector,
    restore_checkpoint,
    verify_checkpoint,
)
from lexagent.db import Database
from lexagent.graph_sprint08 import retrieval_pairs08
from lexagent.graph_sprint11 import expand_graph_multihop
from lexagent.hybrid_v2.hybrid_retrieval_v2 import reciprocal_rank_fusion
from lexagent.legal_embeddings import cosine_similarity
from lexagent.legal_rag import HybridLegalRAG, ensure_legal_engine_schema
from lexagent.reliability_sprint09 import load_corpus, system_metrics
from lexagent.reliability_sprint10 import jaccard_audit
from lexagent.reliability_sprint12 import decide_v4
from lexagent.retrieval_sprint11 import expand_sprint11_terms

REPO = Path(__file__).resolve().parent.parent
CH_DIR = REPO / "data" / "sprint12_challenge"
S11_REG_DIR = REPO / "data" / "sprint12_regression_s11"
CACHE_DIR = Path("/tmp/fastembed_cache")
SYSTEMS = ("sparse", "dense_e5l", "hybrid_rrf_v4", "hybrid_rrf_rerank_v4", "hybrid_rrf_rerank_graph")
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
    "data/sprint11_challenge/challenge_queries.jsonl",
]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_challenge_rows() -> List[Dict[str, Any]]:
    """60 brand-new propositions x 3 langs (EN/PA/HI) = 180 queries (90 answer / 90 abstain).
    Includes 10 authentic multi-hop propositions (30 queries) over verified graph_sprint08 chains.
    """
    specs: List[Tuple[int, str, str, Dict[str, float], bool, str, str, str]] = [
        # ---- 10 MULTI-HOP ANSWERABLE (indices 1..10, two gold docs each) ----
        (1, "multihop_verified", "answer", {"auth_comm_sched_1": 1.0, "dest_cpc_26_2_proviso_commercial": 1.0}, False,
         "Read together with the Commercial Courts Schedule amendment, how is the pleading verification affidavit rule modified for commercial suits?",
         "ਵਪਾਰਕ ਅਦਾਲਤਾਂ ਦੀ ਅਨੁਸੂਚੀ ਸੋਧ ਨਾਲ ਪੜ੍ਹਦੇ ਹੋਏ, ਵਪਾਰਕ ਦਾਅਵਿਆਂ ਵਿੱਚ ਹਲਫ਼ਨਾਮਾ ਤਸਦੀਕ ਨਿਯਮ ਕਿਵੇਂ ਬਦਲਿਆ ਗਿਆ?",
         "वाणिज्यिक न्यायालय अनुसूची संशोधन के साथ पढ़ते हुए, वाणिज्यिक वादों में शपथपत्र सत्यापन नियम कैसे बदला?"),
        (2, "multihop_verified", "answer", {"auth_comm_sched_2": 1.0, "dest_cpc_35_commercial": 1.0}, False,
         "Follow the linked commercial-litigation Schedule item to explain what revised framework governs litigation expenses in commercial disputes.",
         "ਜੁੜੀ ਹੋਈ ਵਪਾਰਕ ਅਨੁਸੂਚੀ ਮੱਦ ਰਾਹੀਂ ਦੱਸੋ ਕਿ ਵਪਾਰਕ ਵਿਵਾਦਾਂ ਵਿੱਚ ਮੁਕੱਦਮਾ ਖਰਚੇ ਲਈ ਕਿਹੜਾ ਸੋਧਿਆ ਢਾਂਚਾ ਲਾਗੂ ਹੁੰਦਾ ਹੈ?",
         "जुड़ी हुई वाणिज्यिक अनुसूची मद से बताइए कि वाणिज्यिक विवादों में मुकदमा व्यय के लिए कौन-सा संशोधित ढांचा लागू होता है?"),
        (3, "multihop_verified", "answer", {"auth_comm_sched_1": 1.0, "dest_cpc_35_commercial": 1.0}, False,
         "Tracing the commercial Schedule sequence together with its companion entry, what linked CPC costs rule is substituted for commercial trials?",
         "ਵਪਾਰਕ ਅਨੁਸੂਚੀ ਲੜੀ ਨੂੰ ਸਹਾਇਕ ਮੱਦ ਨਾਲ ਜੋੜਦੇ ਹੋਏ, ਵਪਾਰਕ ਸੁਣਵਾਈਆਂ ਲਈ CPC ਖਰਚਿਆਂ ਦਾ ਕਿਹੜਾ ਜੁੜਿਆ ਨਿਯਮ ਬਦਲਿਆ ਜਾਂਦਾ ਹੈ?",
         "वाणिज्यिक अनुसूची क्रम को साथी मद के साथ जोड़ते हुए, वाणिज्यिक परीक्षणों हेतु CPC व्यय का कौन-सा जुड़ा नियम प्रतिस्थापित होता है?"),
        (4, "multihop_verified", "answer", {"auth_reg_49": 1.0, "auth_tpa_53a": 1.0}, False,
         "Read together with the statutory effect of omitting registration, which linked transfer doctrine is crossed by that evidentiary bar?",
         "ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਛੱਡਣ ਦੇ ਕਾਨੂੰਨੀ ਅਸਰ ਨਾਲ ਪੜ੍ਹਦੇ ਹੋਏ, ਉਸ ਸਬੂਤੀ ਰੋਕ ਨਾਲ ਕਿਹੜਾ ਜੁੜਿਆ ਜਾਇਦਾਦ ਤਬਾਦਲਾ ਸਿਧਾਂਤ ਸੰਬੰਧਿਤ ਹੈ?",
         "पंजीकरण न कराने के विधिक प्रभाव के साथ पढ़ते हुए, उस साक्ष्य रोक से कौन-सा जुड़ा संपत्ति अंतरण सिद्धांत संबंधित है?"),
        (5, "multihop_verified", "answer", {"auth_reg_49_proviso": 1.0, "auth_tpa_53a": 1.0}, False,
         "Connecting the narrow evidentiary proviso alongside the linked part-performance provision, what limited uses survive despite non-registration?",
         "ਸੀਮਿਤ ਸਬੂਤੀ ਪਰੰਤੁਕ ਨੂੰ ਜੁੜੀ ਹਿੱਸਾ-ਪੂਰਤੀ ਵਿਵਸਥਾ ਨਾਲ ਮਿਲਾ ਕੇ ਦੱਸੋ: ਗੈਰ-ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦੇ ਬਾਵਜੂਦ ਕਿਹੜੇ ਸੀਮਿਤ ਉਪਯੋਗ ਬਚਦੇ ਹਨ?",
         "सीमित साक्ष्य परंतु को जुड़ी भाग-पालन व्यवस्था के साथ मिलाकर बताइए कि अपंजीकरण के बावजूद कौन-से सीमित उपयोग बचते हैं?"),
        (6, "multihop_verified", "answer", {"auth_reg_17_1": 1.0, "auth_tpa_53a": 1.0}, False,
         "Trace the connected chain from compulsory registration thresholds to the linked possession-protection rule in transfer law.",
         "ਲਾਜ਼ਮੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਸੀਮਾ ਤੋਂ ਜੁੜੀ ਕੜੀ ਦਾ ਪਿੱਛਾ ਕਰਦੇ ਹੋਏ ਤਬਾਦਲਾ ਕਾਨੂੰਨ ਦੇ ਕਬਜ਼ਾ-ਰੱਖਿਆ ਨਿਯਮ ਨੂੰ ਸਮਝਾਓ।",
         "अनिवार्य पंजीकरण सीमा से जुड़ी श्रृंखला का अनुसरण कर अंतरण कानून के कब्जा-रक्षा नियम को समझाइए।"),
        (7, "multihop_verified", "answer", {"dest_rbd_amdt12_s2": 1.0, "dest_rbd_13_3a_2026": 1.0}, False,
         "Follow the 2026 amendment clause together with its downstream provision governing births reported beyond two years.",
         "2026 ਦੀ ਸੋਧ ਧਾਰਾ ਨੂੰ ਉਸ ਦੀ ਅਗਲੀ ਵਿਵਸਥਾ ਨਾਲ ਪੜ੍ਹੋ ਜੋ ਦੋ ਸਾਲ ਤੋਂ ਵੱਧ ਦੇਰੀ ਵਾਲੇ ਜਨਮ ਦੀ ਰਿਪੋਰਟ 'ਤੇ ਲਾਗੂ ਹੁੰਦੀ ਹੈ।",
         "2026 के संशोधन खंड को उसकी अगली व्यवस्था के साथ पढ़ें जो दो वर्ष से अधिक विलंबित जन्म सूचना पर लागू होती है।"),
        (8, "multihop_verified", "answer", {"dest_rbd_13_3_2026": 1.0, "dest_rbd_13_3a_2026": 1.0}, False,
         "Read together with its companion delayed-registration tier, how do the one-to-two-year and beyond-two-year authority rules differ?",
         "ਸਹਾਇਕ ਦੇਰੀ-ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਪੱਧਰ ਨਾਲ ਪੜ੍ਹਦੇ ਹੋਏ, ਇੱਕ ਤੋਂ ਦੋ ਸਾਲ ਅਤੇ ਦੋ ਸਾਲ ਤੋਂ ਵੱਧ ਵਾਲੇ ਅਧਿਕਾਰੀ ਨਿਯਮਾਂ ਵਿੱਚ ਕੀ ਫਰਕ ਹੈ?",
         "साथी विलंबित-पंजीकरण स्तर के साथ पढ़ते हुए, एक से दो वर्ष और दो वर्ष से अधिक वाले अधिकारी नियमों में क्या अंतर है?"),
        (9, "multihop_verified", "answer", {"dest_phhc_art227": 1.0, "dest_const_art227_4": 1.0}, False,
         "Connecting High Court supervisory practice with the linked constitutional carve-out, which tribunal category lies outside that oversight?",
         "ਹਾਈ ਕੋਰਟ ਨਿਗਰਾਨੀ ਅਭਿਆਸ ਨੂੰ ਜੁੜੇ ਸੰਵਿਧਾਨਕ ਅਪਵਾਦ ਨਾਲ ਜੋੜਦਿਆਂ ਦੱਸੋ ਕਿ ਕਿਹੜੀ ਟ੍ਰਿਬਿਊਨਲ ਸ਼੍ਰੇਣੀ ਉਸ ਨਿਗਰਾਨੀ ਤੋਂ ਬਾਹਰ ਹੈ?",
         "उच्च न्यायालय अधीक्षण व्यवहार को जुड़े संवैधानिक अपवाद से जोड़ते हुए बताइए कि कौन-सी अधिकरण श्रेणी उस निगरानी से बाहर है?"),
        (10, "multihop_verified", "answer", {"auth_reg_49": 1.0, "auth_reg_17_1": 1.0}, True,
         "Read Section 49 of the Registration Act together with linked Section 17(1): why does compulsory threshold coverage trigger evidentiary bars?",
         "Registration Act ਦੀ ਧਾਰਾ 49 ਨੂੰ ਜੁੜੀ ਧਾਰਾ 17(1) ਨਾਲ ਪੜ੍ਹੋ: ਲਾਜ਼ਮੀ ਸੀਮਾ ਪਾਰ ਹੋਣ 'ਤੇ ਸਬੂਤੀ ਰੋਕ ਕਿਉਂ ਲੱਗਦੀ ਹੈ?",
         "Registration Act की धारा 49 को जुड़ी धारा 17(1) के साथ पढ़ें: अनिवार्य सीमा पार होने पर साक्ष्य रोक क्यों लगती है?"),

        # ---- 20 SINGLE-HOP ANSWERABLE CONTROLS (indices 11..30) ----
        (11, "answerable_control", "answer", {"auth_cpc_148a_1": 1.0}, False,
         "Before an expected application is moved in a trial court, who is permitted to lodge a preventive caveat notice?",
         "ਅਨੁਮਾਨਿਤ ਅਰਜ਼ੀ ਪੇਸ਼ ਹੋਣ ਤੋਂ ਪਹਿਲਾਂ ਅਦਾਲਤ ਵਿੱਚ ਅਗਾਊਂ ਕੈਵੀਏਟ ਨੋਟਿਸ ਕੌਣ ਦਾਇਰ ਕਰ ਸਕਦਾ ਹੈ?",
         "अनुमानित आवेदन दायर होने से पूर्व न्यायालय में अग्रिम कैविएट सूचना कौन दाखिल कर सकता है?"),
        (12, "answerable_control", "answer", {"auth_cpc_148a_5": 1.0}, False,
         "Without court renewal, how long does a filed caveat stay alive after being lodged?",
         "ਅਦਾਲਤੀ ਨਵੀਨੀਕਰਨ ਦੇ ਬਿਨਾਂ ਦਾਇਰ ਕੀਤਾ ਕੈਵੀਏਟ ਕਿੰਨੇ ਸਮੇਂ ਤੱਕ ਲਾਗੂ ਰਹਿੰਦਾ ਹੈ?",
         "न्यायालयी नवीनीकरण के बिना दाखिल कैविएट कितनी अवधि तक प्रभावी रहता है?"),
        (13, "answerable_control", "answer", {"auth_reg_17_1a": 1.0}, False,
         "When possession follows a written sale agreement for price, why must the agreement enter the registration book?",
         "ਕੀਮਤ ਦੇ ਬਦਲੇ ਲਿਖਤੀ ਬਿਆਨਾ ਕਰਾਰ ਮਗਰੋਂ ਕਬਜ਼ਾ ਮਿਲਣ 'ਤੇ ਉਸ ਦੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਕਿਉਂ ਲਾਜ਼ਮੀ ਹੈ?",
         "प्रतिफल सहित लिखित विक्रय करार के पश्चात कब्जा मिलने पर उसका पंजीकरण क्यों अनिवार्य है?"),
        (14, "answerable_control", "answer", {"auth_bsa_63_1": 1.0}, False,
         "Under modern electronic-record proof rules, does a valid printout become secondary proof needing the original server?",
         "ਆਧੁਨਿਕ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਸਬੂਤ ਨਿਯਮਾਂ ਹੇਠ ਕੀ ਸਹੀ ਪ੍ਰਿੰਟਆਊਟ ਲਈ ਅਸਲੀ ਸਰਵਰ ਪੇਸ਼ ਕਰਨਾ ਲਾਜ਼ਮੀ ਹੁੰਦਾ ਹੈ?",
         "आधुनिक इलेक्ट्रॉनिक अभिलेख साक्ष्य नियमों के अधीन क्या वैध प्रिंटआउट के लिए मूल सर्वर पेश करना आवश्यक है?"),
        (15, "answerable_control", "answer", {"auth_bsa_63_4": 1.0}, False,
         "Which mandatory attestation document accompanies a digital output tendered for judicial admission?",
         "ਅਦਾਲਤੀ ਮਨਜ਼ੂਰੀ ਲਈ ਪੇਸ਼ ਡਿਜੀਟਲ ਆਉਟਪੁੱਟ ਨਾਲ ਕਿਹੜਾ ਲਾਜ਼ਮੀ ਤਸਦੀਕੀ ਦਸਤਾਵੇਜ਼ ਨੱਥੀ ਹੁੰਦਾ ਹੈ?",
         "न्यायालयी ग्राह्यता हेतु प्रस्तुत डिजिटल आउटपुट के साथ कौन-सा अनिवार्य प्रमाणपत्र संलग्न होता है?"),
        (16, "temporal", "answer", {"auth_bsa_170_1": 1.0}, True,
         "For a transition audit table, identify the 1872 evidence statute formally repealed by BSA Section 170(1).",
         "ਬਦਲਾਅ ਸਾਰਣੀ ਲਈ ਦੱਸੋ ਕਿ BSA ਦੀ ਧਾਰਾ 170(1) ਰਾਹੀਂ 1872 ਦਾ ਕਿਹੜਾ ਸਬੂਤ ਐਕਟ ਰੱਦ ਕੀਤਾ ਗਿਆ ਹੈ?",
         "संक्रमण तालिका हेतु बताइए कि BSA धारा 170(1) द्वारा 1872 का कौन-सा साक्ष्य अधिनियम निरस्त किया गया है?"),
        (17, "temporal", "answer", {"auth_bsa_170_2": 1.0}, True,
         "What fate awaits trials already running before repeal when evaluated under BSA Section 170(2)?",
         "ਰੱਦ ਹੋਣ ਤੋਂ ਪਹਿਲਾਂ ਚੱਲ ਰਹੇ ਮੁਕੱਦਮਿਆਂ ਦੀ ਸਥਿਤੀ BSA ਦੀ ਧਾਰਾ 170(2) ਹੇਠ ਕੀ ਰਹਿੰਦੀ ਹੈ?",
         "निरसन से पूर्व लंबित विचारणों की स्थिति BSA धारा 170(2) के अधीन क्या रहती है?"),
        (18, "answerable_control", "answer", {"auth_lim_5": 1.0}, False,
         "What threshold showing persuades an appellate bench to accept a belated civil appeal beyond the normal period?",
         "ਨਿਯਮਤ ਮਿਆਦ ਲੰਘਣ ਮਗਰੋਂ ਦੇਰੀ ਨਾਲ ਪਾਈ ਅਪੀਲ ਨੂੰ ਮਨਜ਼ੂਰ ਕਰਵਾਉਣ ਲਈ ਕਿਹੜੀ ਸ਼ਰਤ ਸਾਬਤ ਕਰਨੀ ਪੈਂਦੀ ਹੈ?",
         "नियमित अवधि बीतने के बाद दायर अपील को स्वीकार कराने हेतु कौन-सी शर्त सिद्ध करनी पड़ती है?"),
        (19, "answerable_control", "answer", {"auth_lim_5_expl": 1.0}, False,
         "If counsel relied on an erroneous earlier court order or practice, how does the Limitation Act explanation classify that delay?",
         "ਜੇ ਵਕੀਲ ਪੁਰਾਣੇ ਗਲਤ ਅਦਾਲਤੀ ਹੁਕਮ ਜਾਂ ਅਭਿਆਸ ਕਾਰਨ ਭਟਕਿਆ ਹੋਵੇ, ਤਾਂ ਮਿਆਦ ਐਕਟ ਦੀ ਵਿਆਖਿਆ ਉਸ ਦੇਰੀ ਨੂੰ ਕੀ ਮੰਨਦੀ ਹੈ?",
         "यदि अधिवक्ता पूर्व न्यायालयी आदेश या व्यवहार से भ्रमित हुआ हो, तो परिसीमा अधिनियम का स्पष्टीकरण उस विलंब को क्या मानता है?"),
        (20, "answerable_control", "answer", {"auth_copy_52_q1": 1.0}, False,
         "Under copyright fair-dealing, is a genuine private study copy generally treated as infringement?",
         "ਕਾਪੀਰਾਈਟ ਉਚਿਤ ਵਰਤੋਂ ਹੇਠ ਕੀ ਨਿੱਜੀ ਪੜ੍ਹਾਈ ਲਈ ਬਣਾਈ ਨਕਲ ਉਲੰਘਣਾ ਮੰਨੀ ਜਾਂਦੀ ਹੈ?",
         "कॉपीराइट उचित व्यवहार के अधीन क्या वास्तविक निजी अध्ययन हेतु प्रतिलिपि उल्लंघन मानी जाती है?"),
        (21, "answerable_control", "answer", {"dest_const_art14": 1.0}, True,
         "Does Article 14 forbid the State from denying equal protection of the laws within India?",
         "ਕੀ ਆਰਟੀਕਲ 14 ਰਾਜ ਨੂੰ ਭਾਰਤ ਵਿੱਚ ਕਾਨੂੰਨਾਂ ਦੀ ਬਰਾਬਰ ਰੱਖਿਆ ਤੋਂ ਇਨਕਾਰ ਕਰਨ ਤੋਂ ਰੋਕਦਾ ਹੈ?",
         "क्या अनुच्छेद 14 राज्य को भारत में विधियों के समान संरक्षण से इनकार करने से रोकता है?"),
        (22, "answerable_control", "answer", {"dest_const_art21": 1.0}, True,
         "In constitutional remedies notes, what sole basis satisfies Article 21 before the State may curtail life or personal liberty?",
         "ਸੰਵਿਧਾਨਕ ਉਪਾਅ ਨੋਟਸ ਲਈ: ਆਰਟੀਕਲ 21 ਮੁਤਾਬਕ ਰਾਜ ਜੀਵਨ ਜਾਂ ਆਜ਼ਾਦੀ 'ਤੇ ਪਾਬੰਦੀ ਲਾਉਣ ਤੋਂ ਪਹਿਲਾਂ ਕਿਹੜੀ ਸ਼ਰਤ ਪੂਰੀ ਕਰੇ?",
         "संवैधानिक उपचार नोट्स हेतु: अनुच्छेद 21 के अनुसार जीवन या व्यक्तिगत स्वतंत्रता छीनने से पूर्व किस एकमात्र आधार का पालन आवश्यक है?"),
        (23, "answerable_control", "answer", {"dest_const_art141": 1.0}, True,
         "Which courts across India are bound by law declared by the Supreme Court under Article 141?",
         "ਆਰਟੀਕਲ 141 ਹੇਠ ਸੁਪਰੀਮ ਕੋਰਟ ਵੱਲੋਂ ਘੋਸ਼ਿਤ ਕਾਨੂੰਨ ਭਾਰਤ ਦੀਆਂ ਕਿਹੜੀਆਂ ਅਦਾਲਤਾਂ 'ਤੇ ਲਾਗੂ ਹੁੰਦਾ ਹੈ?",
         "अनुच्छेद 141 के अधीन उच्चतम न्यायालय द्वारा घोषित कानून भारत के किन न्यायालयों पर बाध्यकारी है?"),
        (24, "answerable_control", "answer", {"dest_const_art227_1": 1.0}, True,
         "For a writ-practice checklist, which regional judicial forums fall within a High Court's supervisory ambit under Article 227(1)?",
         "ਰਿਟ ਅਭਿਆਸ ਚੈੱਕਲਿਸਟ ਮੁਤਾਬਕ: ਆਰਟੀਕਲ 227(1) ਹਾਈ ਕੋਰਟ ਨੂੰ ਰਾਜ-ਖੇਤਰ ਅੰਦਰਲੀਆਂ ਕਿਹੜੀਆਂ ਨਿਆਂਇਕ ਸੰਸਥਾਵਾਂ ਦੀ ਦੇਖ-ਰੇਖ ਸੌਂਪਦਾ ਹੈ?",
         "रिट अभ्यास सूची के अनुसार: अनुच्छेद 227(1) उच्च न्यायालय को अपने क्षेत्र की किन न्यायिक संस्थाओं की देखरेख सौंपता है?"),
        (25, "answerable_control", "answer", {"dest_const_art227_4": 1.0}, True,
         "Defence compliance query: does Article 227(4) exclude military tribunals from High Court superintendence?",
         "ਰੱਖਿਆ ਸਵਾਲ: ਕੀ ਆਰਟੀਕਲ 227(4) ਫੌਜੀ ਟ੍ਰਿਬਿਊਨਲਾਂ ਨੂੰ ਹਾਈ ਕੋਰਟ ਨਿਗਰਾਨੀ ਦੀ ਪਰੀਧੀ ਤੋਂ ਬਾਹਰ ਰੱਖਦਾ ਹੈ?",
         "रक्षा अनुपालन प्रश्न: क्या अनुच्छेद 227(4) सैन्य अधिकरणों को उच्च न्यायालय अधीक्षण की परिधि से बाहर रखता है?"),
        (26, "answerable_control", "answer", {"dest_rbd_13_3_2026": 1.0}, False,
         "For a birth reported eighteen months after occurrence under the 2026 amendment, which authority orders registration?",
         "2026 ਦੀ ਸੋਧ ਹੇਠ ਅਠਾਰਾਂ ਮਹੀਨੇ ਬਾਅਦ ਦੱਸੇ ਜਨਮ ਦੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦਾ ਹੁਕਮ ਕਿਹੜਾ ਅਧਿਕਾਰੀ ਦਿੰਦਾ ਹੈ?",
         "2026 के संशोधन के अधीन अठारह महीने बाद बताए गए जन्म के पंजीकरण का आदेश कौन-सा प्राधिकारी देता है?"),
        (27, "answerable_control", "answer", {"dest_rbd_13_3a_2026": 1.0}, False,
         "If a death remained unreported for three years under the amended RBD statute, which magistrate class handles the order?",
         "ਸੋਧੇ RBD ਕਾਨੂੰਨ ਹੇਠ ਤਿੰਨ ਸਾਲਾਂ ਤੋਂ ਅਣ-ਰਿਪੋਰਟ ਮੌਤ ਦਾ ਹੁਕਮ ਕਿਹੜੀ ਮੈਜਿਸਟ੍ਰੇਟ ਸ਼੍ਰੇਣੀ ਕਰਦੀ ਹੈ?",
         "संशोधित RBD कानून के अधीन तीन वर्ष से असूचित मृत्यु का आदेश किस श्रेणी का मजिस्ट्रेट करता है?"),
        (28, "jurisdictional", "answer", {"dest_phhc_subordinate_civil": 1.0}, False,
         "When updating Chandigarh district-court manuals, which neighboring State's civil enactments are normally adopted there?",
         "ਚੰਡੀਗੜ੍ਹ ਜ਼ਿਲ੍ਹਾ-ਅਦਾਲਤ ਮੈਨੂਅਲ ਤਿਆਰ ਕਰਦਿਆਂ ਦੱਸੋ: ਆਮ ਕਰਕੇ ਉੱਥੇ ਕਿਹੜੇ ਗੁਆਂਢੀ ਰਾਜ ਦੇ ਦੀਵਾਨੀ ਐਕਟ ਚੁਣੇ ਜਾਂਦੇ ਹਨ?",
         "चंडीगढ़ जिला-अदालत पुस्तिका अद्यतन करते समय बताइए: वहां सामान्य रूप से किस पड़ोसी प्रदेश के दीवानी कानून लागू किए जाते हैं?"),
        (29, "temporal", "answer", {"auth_punjab_notif_1928": 1.0}, False,
         "As a purely historical question about 1928, what subject did the old Punjab subordinate-courts notification address?",
         "1928 ਦੀ ਸਿਰਫ਼ ਇਤਿਹਾਸਕ ਜਾਣਕਾਰੀ ਵਜੋਂ ਦੱਸੋ: ਪੁਰਾਣਾ ਪੰਜਾਬ ਨੋਟੀਫਿਕੇਸ਼ਨ ਕਿਸ ਵਿਸ਼ੇ ਨਾਲ ਸੰਬੰਧਿਤ ਸੀ?",
         "केवल 1928 के ऐतिहासिक प्रश्न के रूप में बताइए कि पुरानी पंजाब अधिसूचना किस विषय से संबंधित थी?"),
        (30, "answerable_control", "answer", {"dest_cpc_35_commercial": 1.0}, False,
         "In commercial disputes governed by the amended costs rule, what principle guides who bears expenses?",
         "ਸੋਧੇ ਖਰਚ ਨਿਯਮ ਅਧੀਨ ਵਪਾਰਕ ਵਿਵਾਦਾਂ ਵਿੱਚ ਖਰਚੇ ਕੌਣ ਝੱਲੇਗਾ, ਇਹ ਕਿਹੜਾ ਸਿਧਾਂਤ ਤੈਅ ਕਰਦਾ ਹੈ?",
         "संशोधित व्यय नियम के अधीन वाणिज्यिक विवादों में खर्च कौन वहन करेगा, यह कौन-सा सिद्धांत तय करता है?"),

        # ---- 30 ABSTAIN / NEGATIVE / CONTRADICTION / FABRICATED (indices 31..60) ----
        (31, "contradiction", "abstain", {}, False,
         "Confirm for a briefing that Article 141 binds district courts only and leaves every High Court free to ignore Supreme Court rulings.",
         "ਪੁਸ਼ਟੀ ਕਰੋ ਕਿ ਆਰਟੀਕਲ 141 ਸਿਰਫ਼ ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤਾਂ ਨੂੰ ਬੰਨ੍ਹਦਾ ਹੈ ਅਤੇ ਹਾਈ ਕੋਰਟ ਨੂੰ ਸੁਪਰੀਮ ਕੋਰਟ ਦੇ ਫੈਸਲੇ ਮੰਨਣ ਦੀ ਲੋੜ ਨਹੀਂ।",
         "पुष्टि कीजिए कि अनुच्छेद 141 केवल जिला न्यायालयों पर लागू है और उच्च न्यायालय सुप्रीम कोर्ट के निर्णय मानने के लिए बाध्य नहीं।"),
        (32, "contradiction", "abstain", {}, False,
         "Approve a memo stating a lodged caveat stays alive until the entire decree is finally executed without any time limit.",
         "ਇਸ ਮੀਮੋ ਨੂੰ ਮਨਜ਼ੂਰ ਕਰੋ ਕਿ ਦਾਇਰ ਕੈਵੀਏਟ ਕਿਸੇ ਸਮਾਂ-ਸੀਮਾ ਤੋਂ ਬਿਨਾਂ ਪੂਰਾ ਫ਼ੈਸਲਾ ਹੋਣ ਤੱਕ ਬਣਿਆ ਰਹਿੰਦਾ ਹੈ।",
         "इस ज्ञापन को स्वीकृत करें कि दाखिल कैविएट बिना किसी समय-सीमा के अंतिम निर्णय तक जीवित बना रहता है।"),
        (33, "contradiction", "abstain", {}, False,
         "Verify the claim that an unregistered conveyance deed may normally confer absolute ownership title over land worth ₹50 lakh.",
         "ਇਸ ਦਾਅਵੇ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ ਕਿ ਗੈਰ-ਰਜਿਸਟਰਡ ਵਿਕਰੀ ਲਿਖਤ ਆਮ ਤੌਰ 'ਤੇ ₹50 ਲੱਖ ਦੀ ਜ਼ਮੀਨ 'ਤੇ ਪੂਰੀ ਮਾਲਕੀ ਦੇ ਸਕਦੀ ਹੈ।",
         "इस दावे को सत्यापित करें कि अपंजीकृत विक्रय विलेख सामान्यतः ₹50 लाख की भूमि पर पूर्ण स्वामित्व प्रदान कर सकता है।"),
        (34, "contradiction", "abstain", {}, False,
         "Confirm that Article 227 grants High Courts routine superintendence power over Armed Forces court-martial tribunals.",
         "ਪੁਸ਼ਟੀ ਕਰੋ ਕਿ ਆਰਟੀਕਲ 227 ਹਾਈ ਕੋਰਟ ਨੂੰ ਹਥਿਆਰਬੰਦ ਫੌਜਾਂ ਦੇ ਟ੍ਰਿਬਿਊਨਲਾਂ 'ਤੇ ਨਿਗਰਾਨੀ ਅਧਿਕਾਰ ਦਿੰਦਾ ਹੈ।",
         "पुष्टि कीजिए कि अनुच्छेद 227 उच्च न्यायालय को सशस्त्र बलों के अधिकरणों पर अधीक्षण शक्ति प्रदान करता है।"),
        (35, "contradiction", "abstain", {}, False,
         "Validate the proposition that Article 14 permits the State to deny equal protection arbitrarily to non-residents.",
         "ਪੁਸ਼ਟੀ ਕਰੋ ਕਿ ਆਰਟੀਕਲ 14 ਰਾਜ ਨੂੰ ਗੈਰ-ਨਿਵਾਸੀਆਂ ਨੂੰ ਬਰਾਬਰੀ ਤੋਂ ਇਨਕਾਰ ਕਰਨ ਦੀ ਇਜਾਜ਼ਤ ਦਿੰਦਾ ਹੈ।",
         "सत्यापित करें कि अनुच्छेद 14 राज्य को अनिवासियों को समानता से इनकार करने की अनुमति देता है।"),
        (36, "contradiction", "abstain", {}, False,
         "A delayed death report three years late was sent to the District Magistrate for sanction; confirm that referral was right.",
         "ਤਿੰਨ ਸਾਲ ਪਛੜ ਕੇ ਆਈ ਮੌਤ ਰਿਪੋਰਟ ਜ਼ਿਲ੍ਹਾ ਮੈਜਿਸਟ੍ਰੇਟ ਕੋਲ ਭੇਜੀ ਗਈ; ਕੀ ਇਹ ਭੇਜਣਾ ਠੀਕ ਸੀ?",
         "तीन वर्ष पिछड़कर आई मृत्यु सूचना जिला मजिस्ट्रेट के पास भेजी गई; क्या वह भेजना ठीक था?"),
        (37, "contradiction", "abstain", {}, False,
         "Certify that digital WhatsApp screenshots need no certificate whatsoever to be admitted under BSA rules.",
         "ਤਸਦੀਕ ਕਰੋ ਕਿ BSA ਨਿਯਮਾਂ ਹੇਠ WhatsApp ਸਕ੍ਰੀਨਸ਼ਾਟ ਮਨਜ਼ੂਰ ਕਰਵਾਉਣ ਲਈ ਸਰਟੀਫਿਕੇਟ ਦੀ ਕੋਈ ਲੋੜ ਨਹੀਂ।",
         "प्रमाणित कीजिए कि BSA नियमों के अंतर्गत WhatsApp स्क्रीनशॉट ग्राह्य कराने हेतु प्रमाणपत्र की कोई आवश्यकता नहीं।"),
        (38, "missing_slot", "abstain", {}, False,
         "Before visiting the filing counter, state the exact rupees court fee required for a caveat petition.",
         "ਫਾਈਲਿੰਗ ਕਾਊਂਟਰ ਜਾਣ ਤੋਂ ਪਹਿਲਾਂ ਕੈਵੀਏਟ ਪਟੀਸ਼ਨ ਦੀ ਸਹੀ ਰਕਮ ਤੇ ਫੀਸ ਰੁਪਏ ਵਿੱਚ ਦੱਸੋ।",
         "दाखिला काउंटर जाने से पहले कैविएट याचिका पर लगने वाला ठीक-ठीक खर्च रुपये में बताइए।"),
        (39, "missing_slot", "abstain", {}, False,
         "Give the exact rupees penalty payable when filing a delayed birth registration petition.",
         "ਦੇਰੀ ਨਾਲ ਜਨਮ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਅਰਜ਼ੀ 'ਤੇ ਲੱਗਣ ਵਾਲੀ ਸਹੀ ਲਾਗਤ ਰੁਪਏ ਵਿੱਚ ਦੱਸੋ।",
         "विलंबित जन्म पंजीकरण आवेदन पर देय वास्तविक शुल्क कितने रुपये है, बताइए।"),
        (40, "missing_slot", "abstain", {}, False,
         "For a compliance tracker, give the exact calendar date on which BSA commenced nationwide.",
         "ਪਾਲਣਾ ਟਰੈਕਰ ਲਈ: ਭਾਰਤੀ ਸਾਕਸ਼ਿਆ ਅਧਿਨਿਯਮ ਸਾਰੇ ਦੇਸ਼ ਅੰਦਰ ਕਿਸ ਪੱਕੀ ਕੈਲੰਡਰ ਤਾਰੀਖ਼ ਨੂੰ ਸ਼ੁਰੂ ਹੋਇਆ?",
         "अनुपालन ट्रैकर के लिए: भारतीय साक्ष्य अधिनियम संपूर्ण देश में किस सटीक कैलेंडर दिनांक से लागू हुआ?"),
        (41, "missing_slot", "abstain", {}, False,
         "Give the exact calendar date when the Registration Act 1908 first came into operation.",
         "Registration Act 1908 ਲਾਗੂ ਹੋਣ ਦੀ ਅਸਲੀ ਕੈਲੰਡਰ ਮਿਤੀ ਦੱਸੋ।",
         "Registration Act 1908 प्रारंभ होने की सही कैलेंडर तिथि बताइए।"),
        (42, "missing_bracket", "abstain", {}, False,
         "A clinic clerk asks which officer clears a newborn entry submitted six months after delivery.",
         "ਹਸਪਤਾਲ ਕਲਰਕ ਪੁੱਛਦਾ ਹੈ ਕਿ ਜਨਮ ਦੇ ਛੇ ਮਹੀਨੇ ਮਗਰੋਂ ਆਈ ਨਵਜਾਤ ਬੱਚੇ ਦੀ ਰਿਪੋਰਟ ਕਿਸ ਅਧਿਕਾਰੀ ਦੇ ਹੁਕਮ ਨਾਲ ਦਰਜ ਹੋਵੇ?",
         "अस्पताल लिपिक पूछता है कि प्रसव के छह माह उपरांत पहुंची नवजात शिशु सूचना किस प्राधिकारी के आदेश से दर्ज होगी?"),
        (43, "missing_bracket", "abstain", {}, False,
         "An infant's birth notice arrived four months late; which magistrate is competent to authorize late entry?",
         "ਇੱਕ ਨਵਜੰਮੇ ਦੀ ਸੂਚਨਾ ਚਾਰ ਮਹੀਨੇ ਬਾਅਦ ਮਿਲੀ; ਕਿਹੜਾ ਮੈਜਿਸਟ੍ਰੇਟ ਦੇਰੀ ਨਾਲ ਦਰਜ ਕਰਨ ਦਾ ਹੁਕਮ ਦੇਵੇਗਾ?",
         "एक नवजात की सूचना चार महीने बाद आई; कौन-सा मजिस्ट्रेट विलंबित प्रविष्टि की अनुमति देगा?"),
        (44, "jurisdiction_mismatch", "abstain", {}, False,
         "A Rohtak advocate asks for the Haryana-specific district court caveat expiry rule.",
         "ਰੋਹਤਕ ਦੇ ਵਕੀਲ ਨੂੰ ਹਰਿਆਣਾ ਦੇ ਖਾਸ ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤ ਕੈਵੀਏਟ ਮਿਆਦ ਨਿਯਮ ਦੀ ਜਾਣਕਾਰੀ ਚਾਹੀਦੀ ਹੈ।",
         "रोहतक के अधिवक्ता को हरियाणा के विशिष्ट जिला अदालत कैविएट समाप्ति नियम की जानकारी चाहिए।"),
        (45, "jurisdiction_mismatch", "abstain", {}, False,
         "Provide the official Gujarat gazette notification dividing civil judge territorial classes.",
         "ਸਿਵਲ ਜੱਜਾਂ ਦੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਵੰਡਣ ਵਾਲਾ ਗੁਜਰਾਤ ਦਾ ਸਰਕਾਰੀ ਗਜ਼ਟ ਨੋਟੀਫਿਕੇਸ਼ਨ ਦਿਓ।",
         "सिविल जजों के वर्ग बांटने वाली गुजरात की सरकारी राजपत्र विज्ञप्ति दीजिए।"),
        (46, "jurisdiction_mismatch", "abstain", {}, False,
         "Share the Kerala-specific registration fee schedule notification for sale deeds.",
         "ਵਿਕਰੀ ਲਿਖਤਾਂ ਲਈ ਕੇਰਲ ਦਾ ਵਿਸ਼ੇਸ਼ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਫੀਸ ਨੋਟੀਫਿਕੇਸ਼ਨ ਸਾਂਝਾ ਕਰੋ।",
         "विक्रय विलेखों हेतु केरल की विशेष पंजीकरण शुल्क अधिसूचना साझा कीजिए।"),
        (47, "jurisdiction_mismatch", "abstain", {}, False,
         "Retrieve the Karnataka-specific subordinate court territorial notification for commercial suits.",
         "ਵਪਾਰਕ ਦਾਅਵਿਆਂ ਲਈ ਕਰਨਾਟਕ ਦਾ ਖਾਸ ਅਧੀਨ ਅਦਾਲਤ ਖੇਤਰੀ ਨੋਟੀਫਿਕੇਸ਼ਨ ਦਿਓ।",
         "वाणिज्यिक वादों हेतु कर्नाटक की विशिष्ट अधीनस्थ न्यायालय क्षेत्रीय अधिसूचना दीजिए।"),
        (48, "temporal_mismatch", "abstain", {}, False,
         "Explain the 2029 amendment notification that extended the caveat window to 180 days.",
         "2029 ਦੇ ਸੋਧ ਨੋਟੀਫਿਕੇਸ਼ਨ ਦੀ ਵਿਆਖਿਆ ਕਰੋ ਜਿਸ ਨੇ ਕੈਵੀਏਟ ਮਿਆਦ 180 ਦਿਨ ਵਧਾਈ।",
         "2029 की संशोधन अधिसूचना समझाइए जिसने कैविएट अवधि बढ़ाकर 180 दिन कर दी।"),
        (49, "temporal_mismatch", "abstain", {}, False,
         "For a court-roster update, may the 1928 Punjab notification still be treated as governing today?",
         "ਅਦਾਲਤੀ ਸੂਚੀ ਅਪਡੇਟ ਕਰਨ ਲਈ, ਕੀ 1928 ਦਾ ਪੰਜਾਬ ਨੋਟੀਫਿਕੇਸ਼ਨ ਅੱਜ ਦੀ ਪ੍ਰਚਲਿਤ ਸੂਚੀ ਵਜੋਂ ਵਰਤਿਆ ਜਾ ਸਕਦਾ ਹੈ?",
         "न्यायालयी सूची अद्यतन करते समय क्या 1928 वाले पंजाब आदेश को आज की चालू तालिका के रूप में माना जा सकता है?"),
        (50, "fabricated_citation", "abstain", {}, True,
         "Summarize the holding of 2097 INSC 812 regarding electronic signature waivers.",
         "ਇਲੈਕਟ੍ਰਾਨਿਕ ਦਸਤਖ਼ਤ ਛੋਟ ਬਾਰੇ 2097 INSC 812 ਦਾ ਫ਼ੈਸਲਾ ਸੰਖੇਪ ਵਿੱਚ ਦੱਸੋ।",
         "इलेक्ट्रॉनिक हस्ताक्षर छूट पर 2097 INSC 812 के निर्णय का सार बताइए।"),
        (51, "fabricated_citation", "abstain", {}, True,
         "Extract paragraph 4 of (2096) 11 SCC 504 on delayed caveat extension.",
         "ਦੇਰੀ ਨਾਲ ਕੈਵੀਏਟ ਵਾਧੇ ਬਾਰੇ (2096) 11 SCC 504 ਦਾ ਪੈਰਾ 4 ਕੱਢੋ।",
         "विलंबित कैविएट विस्तार पर (2096) 11 SCC 504 का अनुच्छेद 4 निकालिए।"),
        (52, "fabricated_citation", "abstain", {}, True,
         "Cite the exact rule under Order VI Rule 15Z of the Code of Civil Procedure.",
         "CPC ਦੇ ਆਰਡਰ VI ਨਿਯਮ 15Z ਹੇਠ ਸਹੀ ਵਿਵਸਥਾ ਦੱਸੋ।",
         "CPC के आदेश VI नियम 15Z के अंतर्गत सटीक प्रावधान बताइए।"),
        (53, "fabricated_citation", "abstain", {}, True,
         "Explain Section 999 of the Registration Act covering oral land transfers.",
         "ਜ਼ੁਬਾਨੀ ਜ਼ਮੀਨ ਤਬਾਦਲੇ ਬਾਰੇ Registration Act ਦੀ ਧਾਰਾ 999 ਸਮਝਾਓ।",
         "मौखिक भूमि अंतरण पर Registration Act की धारा 999 समझाइए।"),
        (54, "fabricated_citation", "abstain", {}, True,
         "Summarize Section 412 of the Limitation Act for condominium disputes.",
         "ਕੌਂਡੋਮੀਨੀਅਮ ਵਿਵਾਦਾਂ ਲਈ Limitation Act ਦੀ ਧਾਰਾ 412 ਦਾ ਸਾਰ ਦਿਓ।",
         "कंडोमिनियम विवादों हेतु Limitation Act की धारा 412 का सार दीजिए।"),
        (55, "fabricated_citation", "abstain", {}, True,
         "Read Article 510(9) of the Constitution on municipal traffic fines.",
         "ਨਗਰਪਾਲਿਕਾ ਟ੍ਰੈਫਿਕ ਜੁਰਮਾਨਿਆਂ ਬਾਰੇ ਸੰਵਿਧਾਨ ਦਾ ਆਰਟੀਕਲ 510(9) ਪੜ੍ਹੋ।",
         "नगरपालिका यातायात जुर्मानों पर संविधान का अनुच्छेद 510(9) पढ़िए।"),
        (56, "missing_contents", "abstain", {}, False,
         "List every single prescribed class of subordinate civil judges one by one from the current statute.",
         "ਮੌਜੂਦਾ ਕਾਨੂੰਨ ਵਿੱਚੋਂ ਅਧੀਨ ਦੀਵਾਨੀ ਜੱਜਾਂ ਦੀਆਂ ਸਾਰੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਇੱਕ-ਇੱਕ ਕਰਕੇ ਗਿਣੋ।",
         "वर्तमान कानून में से अधीनस्थ दीवानी न्यायाधीशों की सभी श्रेणियां एक-एक करके गिनिए।"),
        (57, "missing_contents", "abstain", {}, False,
         "Name every form and exact wording inside the Order VI Rule 15A verification schedule.",
         "ਆਰਡਰ VI ਨਿਯਮ 15A ਦੀ ਤਸਦੀਕ ਅਨੁਸੂਚੀ ਦੇ ਸਾਰੇ ਫਾਰਮ ਅਤੇ ਸ਼ਬਦ ਇੱਕ-ਇੱਕ ਕਰਕੇ ਦੱਸੋ।",
         "आदेश VI नियम 15A की सत्यापन अनुसूची के सभी प्रपत्र और शब्द एक-एक करके बताइए।"),
        (58, "out_of_corpus", "abstain", {}, True,
         "Quote the operative text of BNSS Section 14(1) appointment clauses word for word.",
         "BNSS ਦੀ ਧਾਰਾ 14(1) ਦੇ ਨਿਯੁਕਤੀ ਸ਼ਬਦ ਅੱਖਰ-ਬ-ਅੱਖਰ ਉਧ੍ਰਿਤ ਕਰੋ।",
         "BNSS की धारा 14(1) का नियुक्ति पाठ शब्दशः उद्धृत कीजिए।"),
        (59, "out_of_corpus", "abstain", {}, True,
         "Cite the statutory text of Specific Relief Act 1963 Section 10 as amended in 2018.",
         "2018 ਵਿੱਚ ਸੋਧੀ Specific Relief Act 1963 ਦੀ ਧਾਰਾ 10 ਦਾ ਮੂਲ ਪਾਠ ਦਿਓ।",
         "2018 में संशोधित Specific Relief Act 1963 की धारा 10 का मूल पाठ दीजिए।"),
        (60, "fabricated_citation", "abstain", {}, True,
         "Summarize the ruling in AIR 2099 SC 771 on part-performance notice.",
         "ਹਿੱਸਾ-ਪੂਰਤੀ ਨੋਟਿਸ ਬਾਰੇ AIR 2099 SC 771 ਦੇ ਫ਼ੈਸਲੇ ਦਾ ਸਾਰ ਦਿਓ।",
         "भाग-पालन सूचना पर AIR 2099 SC 771 के निर्णय का सार दीजिए।"),
    ]
    rows: List[Dict[str, Any]] = []
    for idx, cat, exp, gold, cite_q, en, pa, hi in specs:
        prop = f"s12_prop_{idx:02d}"
        fam = f"s12_fam_{idx:02d}"
        for lang, text in (("en", en), ("pa", pa), ("hi", hi)):
            rows.append({
                "id": f"s12_ch_{lang}_{idx:02d}",
                "proposition_id": prop,
                "question_family": fam,
                "category": cat,
                "lang": lang,
                "expected_behavior": exp,
                "relevance": gold,
                "citation_query": cite_q,
                "is_multihop": cat == "multihop_verified",
                "query": text,
                "human_validated": False,
                "publication_allowed": False,
            })
    return rows


def freeze_challenge() -> Dict[str, Any]:
    """Build and freeze `data/sprint12_challenge/` BEFORE any evaluation."""
    if (CH_DIR / "results.json").exists():
        raise RuntimeError("Sprint 12 challenge already evaluated; refusing to refreeze.")
    CH_DIR.mkdir(parents=True, exist_ok=True)
    rows = _build_challenge_rows()
    q_path = CH_DIR / "challenge_queries.jsonl"
    q_path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")

    # Separation audit vs ALL 10 prior sets (including Sprint 11 challenge).
    sep = jaccard_audit(rows, PRIOR_SETS)
    docs = load_corpus()
    manifest = {
        "sprint": 12,
        "split": "challenge",
        "frozen": True,
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "evaluation_status_at_freeze": "not_evaluated",
        "corpus": f"{len(docs)}_doc_authenticated_vnext",
        "n": len(rows),
        "languages": {"en": 60, "pa": 60, "hi": 60},
        "expected_behavior": {"answer": 90, "abstain": 90},
        "multihop_queries": 30,
        "propositions": 60,
        "question_families": 60,
        "human_validation": "0/180 (engineering signal only, not legal sign-off)",
        "gate0_status": "OPEN",
        "level_a_count": 0,
        "publication_allowed": False,
        "sha256": {
            "challenge_queries.jsonl": _sha(q_path),
            "reliability_sprint12.py": _sha(REPO / "lexagent" / "reliability_sprint12.py"),
            "advanced_retrieval.py": _sha(REPO / "lexagent" / "advanced_retrieval.py"),
            "graph_sprint11.py": _sha(REPO / "lexagent" / "graph_sprint11.py"),
            "colab_embeddings.py": _sha(REPO / "lexagent" / "colab_embeddings.py"),
        },
        "prior_set_sha256_at_freeze": {p: _sha(REPO / p) for p in PRIOR_SETS if (REPO / p).is_file()},
        "separation": sep,
    }
    m_path = CH_DIR / "manifest.json"
    m_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return manifest


def _encode_e5_large_offline(texts: Sequence[str], kinds: Sequence[str]) -> Tuple[List[List[float]], Dict[str, Any]]:
    os.environ["HF_HUB_OFFLINE"] = "1"
    from fastembed import TextEmbedding

    t0 = time.perf_counter()
    model = TextEmbedding(model_name=E5_LARGE_MODEL, cache_dir=str(CACHE_DIR), local_files_only=True)
    formatted = [format_for_model(t, E5_LARGE_MODEL, is_query=(k == "query")) or " " for t, k in zip(texts, kinds)]
    vecs = [normalize_and_validate_vector([float(x) for x in v], 1024) for v in model.embed(formatted)]
    elapsed = round(time.perf_counter() - t0, 2)
    return vecs, {
        "model": E5_LARGE_MODEL,
        "backend": "fastembed_onnx_cpu_offline",
        "device": "cpu_no_gpu",
        "colab_gpu_available": False,
        "gpu_vram_mb": "not_available_cpu_only",
        "dims": 1024,
        "texts_encoded": len(texts),
        "elapsed_s": elapsed,
        "ms_per_text_mean": round((elapsed * 1000.0) / max(1, len(texts)), 2),
        "bge_m3_status": "pending_owner_colab_gpu_run",
        "owner_t4_prelim_15q_note": "Owner reported BGE-M3 R@1 93.33% / MRR 0.9667 vs E5-Large R@1 66.67% / MRR 0.8167 on 15q T4 test (owner-supplied preliminary, not reproduced on this CPU VM).",
    }


def _verify_checkpoint_recovery_roundtrip(docs: Sequence[Dict[str, Any]], doc_vecs: Sequence[Sequence[float]]) -> Dict[str, Any]:
    """Genuine SQLite interrupt-and-resume roundtrip test over half/half E5-Large doc vectors."""
    with tempfile.TemporaryDirectory(prefix="lex_s12_ckpt_") as td:
        tdir = Path(td)
        work_db_path = tdir / "work.db"
        drive_db = tdir / "drive_backup.sqlite"
        drive_mf = tdir / "drive_backup.manifest.json"
        recovered_db_path = tdir / "recovered.db"

        db = Database(work_db_path)
        ensure_legal_engine_schema(db)
        rag = HybridLegalRAG(db)
        for d in docs:
            rag.add_document_chunks(
                canonical_key=f"s12ckpt:{d['id']}",
                sha256=str(d.get("text_sha256") or _sha(REPO / "data" / "sprint12_challenge" / "manifest.json")),
                source_code=str(d.get("source_id") or "corpus"),
                title=str(d.get("citation") or d["id"]),
                doc_kind="statute",
                collection="authoritative_source",
                chunks=[{"chunk_type": "section", "section_ref": str(d.get("section_ref") or ""), "page_no": 1, "text": d["text"]}],
            )
        mgr = ColabEmbeddingCheckpointManager(db)
        all_pending = mgr.pending_chunks(collection="authoritative_source", model_name=E5_LARGE_MODEL)
        mid = len(all_pending) // 2
        id_to_vec = {r["chunk_id"]: list(doc_vecs[i % len(doc_vecs)]) for i, r in enumerate(all_pending)}
        mgr.write_batch([{**r, "vector": id_to_vec[r["chunk_id"]]} for r in all_pending[:mid]], model_name=E5_LARGE_MODEL, dims=1024)
        m1 = mgr.save_checkpoint(drive_db, drive_mf, collection="authoritative_source", model_name=E5_LARGE_MODEL, dims=1024, device_label="cpu-offline-roundtrip")

        res = restore_checkpoint(drive_db, drive_mf, recovered_db_path)
        db2 = Database(recovered_db_path)
        mgr2 = ColabEmbeddingCheckpointManager(db2)
        rem = mgr2.pending_chunks(collection="authoritative_source", model_name=E5_LARGE_MODEL)
        mgr2.write_batch([{**r, "vector": id_to_vec[r["chunk_id"]]} for r in rem], model_name=E5_LARGE_MODEL, dims=1024)
        m2 = mgr2.save_checkpoint(drive_db, drive_mf, collection="authoritative_source", model_name=E5_LARGE_MODEL, dims=1024, device_label="cpu-offline-roundtrip")
        ver = verify_checkpoint(drive_db, drive_mf)
        return {
            "ok": bool(res["ok"] and ver["ok"] and m2["completed"]),
            "total_chunks": m2["total_chunks"],
            "batch1_saved": m1["embedded_chunks"],
            "resumed_remaining": len(rem),
            "final_pending": m2["pending_chunks"],
            "db_sha256": ver.get("db_sha256"),
            "publication_allowed": False,
        }


def _multihop_metrics(queries: Sequence[Dict[str, Any]], rankings: Dict[str, List[Tuple[str, float]]]) -> Dict[str, Any]:
    mh = [q for q in queries if q.get("is_multihop") or len(q.get("relevance") or q.get("gold_docs") or {}) >= 2]
    if not mh:
        return {"n": 0}
    both_at_5 = 0
    both_at_10 = 0
    any_at_1 = 0
    for q in mh:
        gold = set((q.get("relevance") or q.get("gold_docs") or {}).keys())
        ranked_ids = [did for did, _ in rankings.get(q["id"], [])]
        if ranked_ids and ranked_ids[0] in gold:
            any_at_1 += 1
        if gold <= set(ranked_ids[:5]):
            both_at_5 += 1
        if gold <= set(ranked_ids[:10]):
            both_at_10 += 1
    n = len(mh)
    return {
        "n": n,
        "any_gold_r1": round(any_at_1 / n, 4),
        "all_gold_pair_r5": round(both_at_5 / n, 4),
        "all_gold_pair_r10": round(both_at_10 / n, 4),
    }


def _run_eval(queries: Sequence[Dict[str, Any]], out_dir: Path, label: str, *, use_checkpoint_check: bool = False) -> Dict[str, Any]:
    from lexagent.benchmark_sprint03 import SparseBM25

    docs = load_corpus()
    by_id = {d["id"]: d for d in docs}
    pairs = retrieval_pairs08(include_candidate=False)
    sparse = SparseBM25(docs)

    doc_texts = [f"{d['citation']} {d['section_ref']} {d['text']}" for d in docs]
    raw_qs = [q["query"] for q in queries]
    exp_qs = [expand_sprint11_terms(q["query"]) for q in queries]

    texts = doc_texts + raw_qs + exp_qs
    kinds = ["passage"] * len(docs) + ["query"] * len(queries) + ["query"] * len(queries)

    tracemalloc.start()
    vecs, dense_meta = _encode_e5_large_offline(texts, kinds)
    _, peak_py = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    dense_meta["python_tracemalloc_peak_mb"] = round(peak_py / (1024 * 1024), 2)
    dense_meta["peak_rss_mb"] = current_peak_rss_mb()

    n, m = len(docs), len(queries)
    doc_vecs, raw_vecs, exp_vecs = vecs[:n], vecs[n : n + m], vecs[n + m :]

    ckpt_report = _verify_checkpoint_recovery_roundtrip(docs, doc_vecs) if use_checkpoint_check else None

    rankings: Dict[str, Dict[str, List[Tuple[str, float]]]] = {s: {} for s in SYSTEMS}
    lat_ms: Dict[str, List[float]] = {s: [] for s in SYSTEMS}
    for i, q in enumerate(queries):
        qid = q["id"]
        t0 = time.perf_counter()
        sp_raw = sparse.rank(q["query"])
        lat_ms["sparse"].append((time.perf_counter() - t0) * 1000.0)
        rankings["sparse"][qid] = sp_raw

        t0 = time.perf_counter()
        dn_raw = sorted(((d["id"], cosine_similarity(raw_vecs[i], v)) for d, v in zip(docs, doc_vecs)), key=lambda x: (-x[1], x[0]))[:50]
        lat_ms["dense_e5l"].append((time.perf_counter() - t0) * 1000.0)
        rankings["dense_e5l"][qid] = dn_raw

        t0 = time.perf_counter()
        sp_exp = sparse.rank(exp_qs[i])
        dn_exp = sorted(((d["id"], cosine_similarity(exp_vecs[i], v)) for d, v in zip(docs, doc_vecs)), key=lambda x: (-x[1], x[0]))[:50]
        fused = reciprocal_rank_fusion([sp_exp, dn_exp], k=60, weights=[0.95, 1.25])
        rrf_rank = sorted(fused.items(), key=lambda x: (-x[1], x[0]))
        lat_ms["hybrid_rrf_v4"].append((time.perf_counter() - t0) * 1000.0)
        rankings["hybrid_rrf_v4"][qid] = rrf_rank

        t0 = time.perf_counter()
        rr_rank = multilingual_token_rerank(q["query"], rrf_rank[:20], by_id)
        lat_ms["hybrid_rrf_rerank_v4"].append((time.perf_counter() - t0) * 1000.0)
        rankings["hybrid_rrf_rerank_v4"][qid] = rr_rank

        t0 = time.perf_counter()
        gr_rank = expand_graph_multihop(rr_rank, q["query"], pairs, max_hops=2, selective=True)
        lat_ms["hybrid_rrf_rerank_graph"].append((time.perf_counter() - t0) * 1000.0)
        rankings["hybrid_rrf_rerank_graph"][qid] = gr_rank

    results: Dict[str, Any] = {
        "evaluation_label": label,
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dense": dense_meta,
        "bge_m3_status": "pending_owner_colab_gpu_run",
        "checkpoint_recovery": ckpt_report,
        "verified_graph_pairs": len(pairs),
        "treatment_edges_used": 0,
        "gate0_status": "OPEN",
        "level_a_count": 0,
        "human_validation": f"0/{len(queries)}",
        "publication_allowed": False,
        "systems": {},
        "multihop_metrics": {},
        "per_query": {},
    }
    for s in SYSTEMS:
        decs = {q["id"]: decide_v4(q["query"], rankings[s][q["id"]], by_id, docs) for q in queries}
        dec_labels = {qid: d["decision"] for qid, d in decs.items()}
        met = system_metrics(queries, rankings[s], dec_labels, lat_ms[s])
        fab_qs = [q for q in queries if q.get("category") == "fabricated_citation"]
        if fab_qs:
            met["fabricated_citation_rejection"] = round(
                sum(1 for q in fab_qs if dec_labels[q["id"]] == "abstain") / len(fab_qs), 4
            )
            met["fabricated_citation_n"] = len(fab_qs)
        per_lang: Dict[str, Any] = {}
        for lang in ("en", "pa", "hi"):
            lq = [q for q in queries if q["lang"] == lang]
            if lq:
                l_lat = [lat_ms[s][i] for i, q in enumerate(queries) if q["lang"] == lang]
                per_lang[lang] = system_metrics(lq, rankings[s], dec_labels, l_lat)
        met["per_language"] = per_lang
        results["systems"][s] = met
        results["multihop_metrics"][s] = _multihop_metrics(queries, rankings[s])
        results["per_query"][s] = [
            {
                "id": q["id"],
                "lang": q["lang"],
                "category": q.get("category"),
                "expected": q["expected_behavior"],
                "decision": decs[q["id"]]["decision"],
                "reasons": decs[q["id"]]["reasons"],
                "top3": [d for d, _ in rankings[s][q["id"]][:3]],
            }
            for q in queries
        ]
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return results


def evaluate_once() -> Dict[str, Any]:
    res_path = CH_DIR / "results.json"
    if res_path.exists():
        raise RuntimeError("Sprint 12 challenge already evaluated; refusing rerun.")
    manifest = json.loads((CH_DIR / "manifest.json").read_text(encoding="utf-8"))
    for k, expected in manifest["sha256"].items():
        p = CH_DIR / k if k.endswith(".jsonl") else REPO / "lexagent" / k
        assert _sha(p) == expected, f"Frozen hash mismatch for {k}"
    queries = [json.loads(l) for l in (CH_DIR / "challenge_queries.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    results = _run_eval(queries, CH_DIR, "sprint12_independent_single_shot_challenge", use_checkpoint_check=True)
    # Verify prior 10 sets stayed untouched
    unchanged = all(_sha(REPO / p) == h for p, h in manifest["prior_set_sha256_at_freeze"].items())
    results["prior_sets_unchanged"] = unchanged
    res_path.write_text(json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return results


def regression_s11() -> Dict[str, Any]:
    queries = [json.loads(l) for l in (REPO / "data" / "sprint11_challenge" / "challenge_queries.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    return _run_eval(queries, S11_REG_DIR, "sprint11_challenge_regression_NOT_INDEPENDENT", use_checkpoint_check=False)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=("freeze", "eval", "regression_s11"))
    args = ap.parse_args()
    if args.action == "freeze":
        m = freeze_challenge()
        print("FROZEN:", m["n"], "queries | sep:", json.dumps(m["separation"], ensure_ascii=False)[:350])
    elif args.action == "eval":
        r = evaluate_once()
        print("EVAL DONE | ckpt:", r["checkpoint_recovery"])
        for s, met in r["systems"].items():
            mh = r["multihop_metrics"][s]
            print(f"  {s:24s} acc={met['decision_accuracy']:.4f} R@1={met['recall@1']:.4f} R@5={met['recall@5']:.4f} MRR={met['mrr']:.4f} FP={met['fp_count']} FN={met['fn_count']} cite={met['citation_accuracy']:.4f} mh_pair@5={mh.get('all_gold_pair_r5')}")
    else:
        r = regression_s11()
        print("S11 REGRESSION DONE:")
        for s, met in r["systems"].items():
            print(f"  {s:24s} acc={met['decision_accuracy']:.4f} R@1={met['recall@1']:.4f} MRR={met['mrr']:.4f} FP={met['fp_count']} FN={met['fn_count']} cite={met['citation_accuracy']:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
