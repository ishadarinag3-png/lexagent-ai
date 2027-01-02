"""Sprint 11 multilingual retrieval expansion (general EN / PA / HI legal vocabulary).

Retrieval aid ONLY -- never evidence of law. Extends Sprint 05 dictionary and
Sprint 04 transliteration without modifying any frozen prior module.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from lexagent.benchmark_sprint04 import expand_query as transliterate_expand
from lexagent.retrieval_sprint05 import dictionary_expand

# General civil/constitutional/procedural EN/PA/HI legal triples missing from Sprint 05.
SPRINT11_LEGAL_TRIPLES: Tuple[Tuple[str, str, str], ...] = (
    ("ਅਧੀਨ ਅਦਾਲਤ", "अधीनस्थ न्यायालय", "subordinate court; subordinate courts"),
    ("ਹੇਠਲੀਆਂ ਅਦਾਲਤਾਂ", "निचली अदालतों", "lower courts; subordinate courts"),
    ("ਉੱਚ ਅਦਾਲਤ", "उच्च न्यायालय", "high court; high courts"),
    ("ਹਾਈ ਕੋਰਟ", "हाई कोर्ट", "high court"),
    ("ਸੁਪਰੀਮ ਕੋਰਟ", "सुप्रीम कोर्ट", "supreme court"),
    ("ਘੋਸ਼ਿਤ ਕਾਨੂੰਨ", "घोषित कानून", "law declared"),
    ("ਨਿਗਰਾਨੀ", "अधीक्षण", "superintendence"),
    ("ਵਿਵਰਣ", "विवरण", "returns; statements"),
    ("ਸ਼ਪਥ ਪੱਤਰ", "शपथपत्र", "affidavit; affidavits"),
    ("ਹਿੱਸਾ ਪੂਰਤੀ", "भाग पालन", "part performance"),
    ("ਕਬਜ਼ਾ", "कब्ज़ा", "possession"),
    ("ਕਬਜਾ", "कब्जा", "possession"),
    ("ਸੌਦਾ", "सौदा", "contract; agreement to transfer"),
    ("ਖਰੀਦਦਾਰ", "खरीदार", "transferee; buyer; purchaser"),
    ("ਕੰਪਿਊਟਰ ਆਉਟਪੁੱਟ", "कंप्यूटर आउटपुट", "computer output; electronic record"),
    ("ਹੋਰ ਸਬੂਤ", "आगे का साक्ष्य", "further proof"),
    ("ਪੇਸ਼ਗੀ", "प्रस्तुति", "production of original"),
    ("ਮੂਲ", "मूल", "original"),
    ("ਵਪਾਰਕ ਵਿਵਾਦ", "वाणिज्यिक विवाद", "commercial dispute; commercial disputes"),
    ("ਅਨੁਸੂਚੀ", "अनुसूची", "schedule"),
    ("ਪਹਿਲੀ ਸ਼੍ਰੇਣੀ", "प्रथम श्रेणी", "first class; first-class"),
    ("ਉਪ-ਮੰਡਲ ਮੈਜਿਸਟ੍ਰੇਟ", "उप-मंडल मजिस्ट्रेट", "sub-divisional magistrate"),
    ("ਜ਼ਿਲ੍ਹਾ ਮੈਜਿਸਟ੍ਰੇਟ", "जिला मजिस्ट्रेट", "district magistrate"),
    ("ਜਨਮ", "जन्म", "birth"),
    ("ਮੌਤ", "मृत्यु", "death"),
    ("ਮਰਨ", "मृत्यु", "death"),
    ("ਭਵਿੱਖ ਦਾ ਹਿੱਤ", "भविष्य का हित", "future interest; immovable property"),
    ("ਇੱਕ ਸੌ ਰੁਪਏ", "एक सौ रुपये", "one hundred rupees"),
    ("ਕੀਮਤ", "मूल्य", "value"),
    ("ਕੇਂਦਰ ਸ਼ਾਸਤ ਪ੍ਰਦੇਸ਼", "केंद्र शासित प्रदेश", "union territory"),
    ("ਚੰਡੀਗੜ੍ਹ", "चंडीगढ़", "chandigarh"),
    ("ਪੰਜਾਬ", "पंजाब", "punjab"),
    ("ਹਰਿਆਣਾ", "हरियाणा", "haryana"),
    ("ਟ੍ਰਿਬਿਊਨਲ", "न्यायाधिकरण", "tribunal"),
    ("ਹਥਿਆਰਬੰਦ ਫੌਜਾਂ", "सशस्त्र बल", "armed forces"),
    ("ਫੌਜੀ ਸੇਵਾ", "सैन्य सेवा", "armed forces"),
    ("ਇੰਤਜ਼ਾਰ", "प्रतीक्षा", "delay"),
    ("ਪਛੜ ਕੇ", "पिछड़कर", "delayed; late"),
    ("ਸ਼੍ਰੇਣੀਆਂ", "श्रेणियां", "classes of subordinate judges"),
)


def expand_sprint11_terms(query: str) -> str:
    """Append matching cross-lingual legal glosses while preserving original verbatim."""
    q = query or ""
    ql = q.lower()
    additions: List[str] = []
    seen = set()
    for pa, hi, en_raw in SPRINT11_LEGAL_TRIPLES:
        en_variants = [x.strip() for x in en_raw.split(";") if x.strip()]
        matched = (pa in q) or (hi in q) or any(ev in ql for ev in en_variants)
        if not matched:
            continue
        for cand in (en_variants[0], pa, hi):
            cl = cand.lower()
            if cl not in ql and cl not in seen:
                additions.append(cand)
                seen.add(cl)
    if not additions:
        return q
    return f"{q} " + " ".join(additions[:16])


def expand_query_v3(query: str) -> Dict[str, object]:
    """Combined Sprint 05 dict + Sprint 11 terms + Sprint 04 transliteration."""
    original = query or ""
    step1 = expand_sprint11_terms(original)
    step2 = dictionary_expand(step1, reverse=True)
    expanded = transliterate_expand(step2)
    return {
        "original": original,
        "expanded": expanded,
        "applied": expanded != original,
        "components": [
            "sprint11_legal_triples",
            "dictionary_expand_sprint05",
            "transliteration_sprint04",
        ],
        "error": "",
    }
