"""Bilingual Punjabi (Gurmukhi) & Hindi (Devanagari) -> English Indian legal terminology map.

Strictly a lexical query-expansion aid for cross-lingual retrieval — never treated as
independent evidence of law. Preserves exact statutory section/rule numbers and maps
common procedural, civil, criminal, evidence, and Punjab revenue vocabulary to canonical
English statutory terms used in India Code / CPC / BNS / BNSS / BSA / PHHC Rules.
"""

from __future__ import annotations

import re
from typing import Dict, List, Tuple

# Curated high-precision Punjabi Gurmukhi -> English Indian legal terms.
PA_LEGAL_TERMS: Tuple[Tuple[str, str], ...] = (
    ("ਅਰਜ਼ੀ-ਦਾਵਾ", "plaint"),
    ("ਅਰਜ਼ੀ ਦਾਵਾ", "plaint"),
    ("ਦਾਵਾ", "suit plaint"),
    ("ਖਾਰਜ", "rejection rejected dismissal"),
    ("ਅਸਵੀਕਾਰ", "rejection"),
    ("ਘੱਟ ਕੀਮਤ", "undervalued valuation"),
    ("ਮੁਲਾਂਕਣ", "valuation"),
    ("ਸਟੈਂਪ ਪੇਪਰ", "stamp-paper stamp"),
    ("ਸਟੈਂਪ", "stamp-paper stamp"),
    ("ਕੋਰਟ ਫੀਸ", "court-fee court fees"),
    ("ਅਪੀਲ", "appeal"),
    ("ਸਮਾਂ ਵਧਾਉਣ", "extension of time extended"),
    ("ਯੋਗ ਕਾਰਨ", "sufficient cause"),
    ("ਮਿਆਦ", "limitation period"),
    ("ਸੀਮਾ", "limitation period"),
    ("ਕਤਲ", "murder punishment for murder"),
    ("ਮੌਤ", "death"),
    ("ਉਮਰ ਕੈਦ", "imprisonment for life"),
    ("ਜੁਰਮਾਨਾ", "fine"),
    ("ਸਜ਼ਾ", "punishment sentence"),
    ("ਜ਼ਮਾਨਤ", "bail"),
    ("ਅਗਾਊਂ ਜ਼ਮਾਨਤ", "anticipatory bail"),
    ("ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ", "electronic record"),
    ("ਇਲੈਕਟ੍ਰਾਨਿਕ ਸਬੂਤ", "electronic evidence record"),
    ("ਇਲੈਕਟ੍ਰਾਨਿਕ", "electronic"),
    ("ਰਿਕਾਰਡ", "record"),
    ("ਸਬੂਤ", "evidence"),
    ("ਮਨਜ਼ੂਰੀ", "admissibility admissible"),
    ("ਸਰਟੀਫਿਕੇਟ", "certificate"),
    ("ਵਪਾਰਕ", "commercial"),
    ("ਮੁਕੱਦਮੇ", "suit suits"),
    ("ਮੁਕੱਦਮਾ", "suit"),
    ("ਵਿਚੋਲਗੀ", "pre-institution mediation mediation"),
    ("ਇਕਰਾਰਨਾਮਾ", "contract agreement"),
    ("ਇਕਰਾਰ", "contract agreement"),
    ("ਤੋੜਨ", "breach"),
    ("ਉਲੰਘਣਾ", "breach"),
    ("ਮੁਆਵਜ਼ਾ", "compensation"),
    ("ਨੁਕਸਾਨ", "loss damage"),
    ("ਰੋਕ", "injunction stay"),
    ("ਸਟੇਅ", "stay injunction"),
    ("ਹਲਫਨਾਮਾ", "affidavit"),
    ("ਸੰਮਨ", "summons"),
    ("ਗਵਾਹ", "witness"),
    ("ਤਕਸੀਮ", "partition"),
    ("ਵੰਡ", "partition"),
    ("ਮਾਲ ਮਹਿਕਮਾ", "revenue"),
    ("ਜ਼ਮੀਨ", "land"),
    ("ਜਮਾਂਬੰਦੀ", "jamabandi record of rights"),
    ("ਇੰਤਕਾਲ", "mutation"),
    ("ਨਕਲ", "certified copy copying"),
    ("ਡਿਗਰੀ", "decree"),
    ("ਅਦਾਲਤ", "court"),
    ("ਅਦਾਲਤੀ ਸਮਾਂ", "court hours"),
    ("ਪਟੀਸ਼ਨ ਬਾਕਸ", "petition box"),
    ("ਵੀਡੀਓ ਕਾਨਫਰੰਸਿੰਗ", "video conferencing"),
    ("ਗ੍ਰਿਫਤਾਰੀ", "arrest"),
    ("ਐਫਆਈਆਰ", "first information report FIR"),
    ("ਐੱਫਆਈਆਰ", "first information report FIR"),
    ("ਚਾਰਜਸ਼ੀਟ", "police report charge sheet"),
    ("ਖਾਸ ਪਾਲਣਾ", "specific performance"),
    ("ਇਨਸਾਫ਼", "justice"),
    ("ਮੁਦਈ", "plaintiff"),
    ("ਮੁਦਾਲਾ", "defendant"),
    ("ਪੂਰਵ ਨਿਰਣਾ", "res judicata"),
    ("ਪੂਰਵ-ਨਿਰਣਾ", "res judicata"),
    ("ਜਵਾਬ ਦਾਅਵਾ", "written statement"),
    ("ਲਿਖਤੀ ਬਿਆਨ", "written statement"),
    ("ਬਦਲਵੀਂ ਤਾਮੀਲ", "substituted service"),
    ("ਦਸਤੀ ਸੰਮਨ", "dasti summons personal service"),
    ("ਤਾਮੀਲ", "service summons"),
    ("ਅਧਿਕਾਰ ਖੇਤਰ", "jurisdiction territorial pecuniary"),
    ("ਪਲੀਡਿੰਗ", "pleading pleadings"),
    ("ਸੋਧ", "amendment"),
    ("ਅਰਜ਼ੀ ਵਾਪਸੀ", "return of plaint"),
    ("ਲਾਜ਼ਮੀ ਰੋਕ", "mandatory injunction"),
    ("ਵਕਫ਼ਾ", "proviso"),
    ("ਸ਼ਰਤ", "proviso condition"),
)

# Curated high-precision Hindi Devanagari -> English Indian legal terms.
HI_LEGAL_TERMS: Tuple[Tuple[str, str], ...] = (
    ("वादपत्र", "plaint"),
    ("अस्वीकृति", "rejection rejected"),
    ("खारिज", "rejected dismissal"),
    ("कम मूल्यांकन", "undervalued valuation"),
    ("मूल्यांकन", "valuation"),
    ("स्टाम्प पेपर", "stamp-paper stamp"),
    ("स्टाम्प", "stamp-paper stamp"),
    ("न्याय शुल्क", "court-fee court fees"),
    ("कोर्ट फीस", "court-fee court fees"),
    ("पर्याप्त कारण", "sufficient cause"),
    ("समय सीमा", "limitation period"),
    ("अवधि", "period limitation"),
    ("बढ़ाना", "extended extension"),
    ("अपील", "appeal"),
    ("हत्या", "murder punishment for murder"),
    ("मृत्युदंड", "death"),
    ("आजीवन कारावास", "imprisonment for life"),
    ("जुर्माना", "fine"),
    ("सजा", "punishment sentence"),
    ("जमानत", "bail"),
    ("अग्रिम जमानत", "anticipatory bail"),
    ("इलेक्ट्रॉनिक साक्ष्य", "electronic record evidence"),
    ("इलेक्ट्रॉनिक रिकॉर्ड", "electronic record"),
    ("इलेक्ट्रॉनिक", "electronic"),
    ("स्वीकार्यता", "admissibility admissible"),
    ("प्रमाण पत्र", "certificate"),
    ("प्रमाणपत्र", "certificate"),
    ("संविदा भंग", "breach of contract"),
    ("संविदा", "contract agreement"),
    ("अनुबंध", "contract agreement"),
    ("मुआवजा", "compensation"),
    ("क्षतिपूर्ति", "compensation loss damage"),
    ("नुकसान", "loss damage"),
    ("व्यापारिक", "commercial"),
    ("वाणिज्यिक", "commercial"),
    ("मध्यस्थता", "pre-institution mediation mediation"),
    ("व्यादेश", "injunction"),
    ("निषेधाज्ञा", "injunction"),
    ("स्थगन", "stay"),
    ("शपथ पत्र", "affidavit"),
    ("समन", "summons"),
    ("गवाह", "witness"),
    ("बंटवारा", "partition"),
    ("विभाजन", "partition"),
    ("राजस्व", "revenue"),
    ("भूमि", "land"),
    ("डिक्री", "decree"),
    ("वादी", "plaintiff"),
    ("प्रतिवादी", "defendant"),
    ("विशिष्ट पालन", "specific performance"),
    ("गिरफ्तारी", "arrest"),
    ("प्रथम सूचना रिपोर्ट", "first information report FIR"),
    ("प्रमाणित प्रति", "certified copy"),
    ("न्यायालय", "court"),
    ("वीडियो कॉन्फ्रेंसिंग", "video conferencing"),
    ("पूर्व न्याय", "res judicata"),
    ("लिखित कथन", "written statement"),
    ("वैकल्पिक तामील", "substituted service"),
    ("तामील", "service summons"),
    ("अधिकार क्षेत्र", "jurisdiction territorial pecuniary"),
    ("अभिवचन", "pleading pleadings"),
    ("संशोधन", "amendment"),
    ("वादपत्र की वापसी", "return of plaint"),
    ("आज्ञापक व्यादेश", "mandatory injunction"),
    ("परंतु", "proviso"),
)

# Phrase-level canonical statutory hints triggered ONLY when explicit legal topic terms align.
TOPIC_STATUTE_HINTS: Tuple[Tuple[Tuple[str, ...], str], ...] = (
    (("plaint", "rejection"), "Order VII Rule 11 CPC"),
    (("return", "plaint"), "Order VII Rule 10 CPC"),
    (("substituted service",), "Order V Rule 20 CPC"),
    (("written statement",), "Order VIII Rule 1 CPC"),
    (("res judicata",), "Section 11 CPC"),
    (("mandatory injunction",), "Article 135 Limitation Act"),
    (("sufficient cause", "appeal", "limitation"), "Section 5 Limitation Act"),
    (("murder", "imprisonment for life"), "Section 103 BNS"),
    (("electronic", "certificate", "admissible"), "Section 63 BSA"),
    (("electronic", "admissibility", "certificate"), "Section 63 BSA"),
    (("commercial", "mediation"), "Section 12A Commercial Courts Act"),
    (("breach", "compensation"), "Section 73 Contract Act"),
    (("anticipatory bail",), "Section 482 BNSS"),
    (("partition", "revenue"), "Section 115 Punjab Land Revenue Act"),
    (("specific performance",), "Specific Relief Act"),
    (("injunction", "refused"), "Section 41 Specific Relief Act"),
    (("petition box",), "Rules and Orders Punjab High Court"),
    (("court hours",), "Rules and Orders Punjab High Court"),
    (("video conferencing",), "Video Conferencing Rules BNSS 530"),
)

_GURMUKHI_RE = re.compile(r"[\u0A00-\u0A7F]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_PA_DIGITS = str.maketrans("੦੧੨੩੪੫੬੭੮੯", "0123456789")
_HI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def expand_multilingual_query(query: str) -> Dict[str, object]:
    """Expand Punjabi Gurmukhi / Hindi Devanagari queries with canonical English legal terms.

    Returns dict with original query, matched term mappings, statutory hints, and expanded string.
    """
    raw = (query or "").strip()
    norm = raw.translate(_PA_DIGITS).translate(_HI_DIGITS)
    has_pa = bool(_GURMUKHI_RE.search(norm))
    has_hi = bool(_DEVANAGARI_RE.search(norm))
    if not (has_pa or has_hi):
        return {"original": raw, "expanded": raw, "script": "en", "mapped_terms": [], "statute_hints": []}

    mapped: List[Dict[str, str]] = []
    added_tokens: List[str] = []
    seen_en = set()

    table = (PA_LEGAL_TERMS if has_pa else ()) + (HI_LEGAL_TERMS if has_hi else ())
    # Longest phrases first so multi-word legal terms take precedence over single-word overlaps.
    for src_term, en_gloss in sorted(table, key=lambda kv: -len(kv[0])):
        if src_term in norm:
            mapped.append({"source": src_term, "english": en_gloss})
            for tok in en_gloss.split():
                tl = tok.lower()
                if tl not in seen_en:
                    seen_en.add(tl)
                    added_tokens.append(tok)

    en_bag = " ".join(added_tokens).lower() + " " + norm.lower()
    hints: List[str] = []
    for req_words, hint in TOPIC_STATUTE_HINTS:
        if all(w in en_bag for w in req_words) and hint not in hints:
            hints.append(hint)

    expanded_parts = [norm]
    if added_tokens:
        expanded_parts.append(" ".join(added_tokens))
    if hints:
        expanded_parts.append(" ".join(hints))
    script = "pa+hi" if (has_pa and has_hi) else ("pa" if has_pa else "hi")
    return {
        "original": raw,
        "expanded": " ".join(expanded_parts),
        "script": script,
        "mapped_terms": mapped,
        "statute_hints": hints,
    }
