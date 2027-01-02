"""Sprint 11: reliability v3 safeguards (wraps frozen Sprint 10 v2 + Sprint 09).

Never modifies frozen reliability_sprint09.py or reliability_sprint10.py.
Strict Rs.0, offline, publication_allowed=False, Gate 0 OPEN, Level A 0.

General root-cause repairs (motivated by Sprint 10 §5, validated ONLY on
Sprint 11 dev before freezing and evaluating the fresh Sprint 11 challenge):
  1. Strict Roman-numeral boundary for Order refs ('order it' / 'order is'
     never parse as Order I).
  2. Native-script citation parsing for Punjabi Gurmukhi (ਧਾਰਾ/ਦਫ਼ਾ/ਆਰਟੀਕਲ/ਆਰਡਰ)
     and Hindi Devanagari (धारा/दफा/अनुच्छेद/आदेश) with Indic digit translation.
  3. Full-tuple cross-reference grounding (fixes Order VI Rule 15C flaw:
     a fabricated sub-rule is NEVER exempted via its 'Order VI' prefix).
  4. Parenthesised reporter citations ('(2099) 6 SCC 186') caught directly
     inside v3 (not only runtime_pipeline).
  5. Expanded EN/PA/HI exclusion markers ('ਤੋਂ ਇਲਾਵਾ', 'के अतिरिक्त', etc.).
  6. Structural premise + polarity contradiction checks (beyond narrow exact
     phrases): Art.141 universal-vs-subset binding, Art.227(4) Armed Forces
     tribunal bar, indefinite validity vs expiry, Art.14 equal-protection denial
     permission, and RBD s.13 magistrate-tier mismatch.
  7. Broader temporal / authority-bracket extraction ('four months late',
     'चार महीने पिछड़कर', 'ਚਾਰ ਮਹੀਨੇ ਪਛੜ ਕੇ', 'calendar date ... started'),
     amendment-year checking across notification/modification stems, and
     historical-as-current checks.
  8. Jurisdiction-mismatch checks across 15 Indian States/UTs without narrow
     fee/period/rule trigger-word dependency.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lexagent import reliability_sprint09 as s09
from lexagent import reliability_sprint10 as s10

# ----------------------------------------------------------------- citations
_VALID_ROMAN_ORDER = (
    r"(?:xxiii|xxii|xxi|xx|xix|xviii|xvii|xvi|xv|xiv|xiii|xii|xi|x|"
    r"ix|viii|vii|vi|v|iv|iii|ii|i|\d+)"
)
_ORDER_EN_RE = re.compile(
    rf"\border\s+({_VALID_ROMAN_ORDER})(?:\s+rule\s+(\d+[a-z]?))?\b", re.I
)
_ORDER_INDIC_RE = re.compile(
    rf"(?:ਆਰਡਰ|आदेश)\s+({_VALID_ROMAN_ORDER})(?:\s*(?:ਰੂਲ|ਨਿਯਮ|नियम|rule)\s*(\d+[a-z]?))?",
    re.I,
)
_ART_EN_RE = re.compile(r"\barticle\s+(\d+[a-z]?)(?:\s*\((\w+)\))?\b", re.I)
_ART_INDIC_RE = re.compile(
    r"(?:ਆਰਟੀਕਲ|ਅਨੁਛੇਦ|अनुच्छेद|आर्टिकल)\s*(\d+[a-z]?)(?:\s*\((\w+)\))?", re.I
)
_SEC_EN_RE = re.compile(
    r"(?:\bs\.?|\bsection|\bsec\.?)\s*(\d+[a-z]?)((?:\s*\(\w+\)){0,3})", re.I
)
_SEC_INDIC_RE = re.compile(
    r"(?:ਧਾਰਾ|ਦਫ਼ਾ|ਸੈਕਸ਼ਨ|धारा|दफा|सेक्शन)\s*(\d+[a-z]?)((?:\s*\(\w+\)){0,3})", re.I
)
_PAREN_REPORTER_RE = re.compile(
    r"\(\s*(?:19|20|21)\d{2}\s*\)\s*\d+\s+(?:SCC|AIR|INSC|SCR)\b", re.I
)

_EXCLUSION_V3 = tuple(s09._EXCLUSION_MARKERS) + (
    "ਤੋਂ ਇਲਾਵਾ", "ਨੂੰ ਛੱਡ ਕੇ", "ਬਗੈਰ", "ਇਲਾਵਾ",
    "के अतिरिक्त", "सिवाय", "बगैर", "को छोड़कर", "से भिन्न",
)
_DEMAND_V3 = tuple(s09._DEMAND_MARKERS) + (
    "ਕੀ ਦਿੰਦੀ ਹੈ", "ਕੀ ਦਿੰਦਾ ਹੈ", "क्या देती है", "क्या देता है",
    "की व्यवस्था", "ਦੀ ਵਿਵਸਥਾ", "ਦੱਸੋ", "बताइए", "ਪੁਸ਼ਟੀ", "पुष्टि",
)


def _normalize_with_digits(text: str) -> str:
    return s09._norm(text or "")


def _refs_in_v3(text: str) -> List[Tuple[str, Tuple[str, ...], int, int]]:
    """Return (kind, components, start, end) covering EN, Gurmukhi & Devanagari.

    Strict Roman-numeral boundaries stop 'order it' / 'order is' false hits.
    """
    t = _normalize_with_digits(text)
    out: List[Tuple[str, Tuple[str, ...], int, int]] = []
    seen_spans = set()

    def _add(kind: str, comps: Tuple[str, ...], start: int, end: int) -> None:
        key = (kind, start)
        if key in seen_spans:
            return
        seen_spans.add(key)
        out.append((kind, comps, start, end))

    for pat in (_ART_EN_RE, _ART_INDIC_RE):
        for m in pat.finditer(t):
            comps = [m.group(1).lower()] + ([m.group(2).lower()] if m.group(2) else [])
            _add("article", tuple(comps), m.start(), m.end())
    for pat in (_SEC_EN_RE, _SEC_INDIC_RE):
        for m in pat.finditer(t):
            subs = re.findall(r"\((\w+)\)", m.group(2) or "")
            comps = [m.group(1).lower()] + [s.lower() for s in subs]
            _add("section", tuple(comps), m.start(), m.end())
    for pat in (_ORDER_EN_RE, _ORDER_INDIC_RE):
        for m in pat.finditer(t):
            # Guard against English words immediately following 'order' (e.g.
            # 'order passed' doesn't match Roman; 'order i' only matches if
            # followed by punctuation/end/rule/clause, NOT bare 'order I was'?).
            ord_tok = m.group(1).lower()
            rule_tok = m.group(2).lower() if m.group(2) else ""
            # Extra sanity: if ord_tok is single letter 'i' with no Rule token,
            # ensure next non-space token isn't an English finite verb/pronoun
            # like 'have'/'am'/'was'/'will' in prose sentences.
            if ord_tok == "i" and not rule_tok:
                tail = t[m.end():m.end() + 12].lstrip()
                if re.match(r"^(?:am|was|will|have|had|shall|think|ask|want|need)\b", tail):
                    continue
            comps = [ord_tok] + ([rule_tok] if rule_tok else [])
            _add("order_rule", tuple(comps), m.start(), m.end())
    return sorted(out, key=lambda r: r[2])


def _anchor_refs_v3(docs: Sequence[Dict[str, Any]]):
    known: Dict[Tuple[str, Tuple[str, ...]], set] = {}
    mentioned: set = set()
    for d in docs:
        act = s09._doc_act(d)
        for kind, comps, _, _ in _refs_in_v3(f"{d.get('citation', '')} {d.get('section_ref', '')}"):
            known.setdefault((kind, comps), set()).add(act)
    for d in docs:
        for kind, comps, _, _ in _refs_in_v3(d.get("text", "")):
            if (kind, comps) not in known:
                mentioned.add((kind, comps))
    mentioned -= set(known)
    return known, mentioned


def _is_cross_ref_grounded_v3(
    kind: str,
    comps: Tuple[str, ...],
    ground_texts: Sequence[str],
    ground_refs: set,
) -> bool:
    """Require FULL (kind, comps) match inside anchor ground text/refs.

    Fixes Sprint 10 post-freeze Order VI Rule 15C flaw: matching prefix 'vi'
    alone is NEVER sufficient when the query specifies a sub-rule like '15c'.
    """
    if (kind, comps) in ground_refs:
        return True
    if kind == "order_rule" and len(comps) >= 2:
        rule_pat = re.compile(rf"\brule\s+{re.escape(comps[1])}\b", re.I)
        ord_pat = re.compile(rf"\border\s+{re.escape(comps[0])}\b", re.I)
        return any(ord_pat.search(gt) and rule_pat.search(gt) for gt in ground_texts)
    return False


def citation_problems_v3(query: str, docs: Sequence[Dict[str, Any]]) -> List[str]:
    q = _normalize_with_digits(query)
    known, mentioned = _anchor_refs_v3(docs)
    refs = _refs_in_v3(query)
    ground_texts: List[str] = []
    ground_refs: set = set()
    for kind, comps, _, _ in refs:
        if s09._ref_status(kind, comps, known, mentioned) in ("exact", "parent"):
            for d in docs:
                drefs = {
                    (k, c)
                    for k, c, _, _ in _refs_in_v3(
                        f"{d.get('citation', '')} {d.get('section_ref', '')}"
                    )
                }
                if any(
                    k == kind and (c[: len(comps)] == comps or comps[: len(c)] == c)
                    for k, c in drefs
                ):
                    gt = _normalize_with_digits(d.get("text", ""))
                    ground_texts.append(gt)
                    for gk, gc, _, _ in _refs_in_v3(gt):
                        ground_refs.add((gk, gc))

    problems: List[str] = []
    if s09._REPORTER_RE.search(query or "") or _PAREN_REPORTER_RE.search(query or ""):
        problems.append("fabricated_citation:reporter_citation_no_judgment_in_corpus")

    ref_starts = [s for _, _, s, _ in refs]
    for kind, comps, start, end in refs:
        status = s09._ref_status(kind, comps, known, mentioned)
        if status in ("exact", "parent"):
            named = s10._attached_act(q, start, end, ref_starts)
            anchor_acts = set()
            for (k, c), acts in known.items():
                if k == kind and (c[: len(comps)] == comps or comps[: len(c)] == c):
                    anchor_acts |= acts
            if named and anchor_acts and not (set(named) & anchor_acts):
                problems.append(f"fabricated_citation:act_context_mismatch:{kind}{comps}")
            continue
        window = q[max(0, start - 65) : min(len(q), end + 65)]
        near_before = q[max(0, start - 32) : start]
        near_after = q[end : min(len(q), end + 32)]
        has_excl = s09._has(window, _EXCLUSION_V3)
        # Note: in Punjabi/Hindi postpositions, 'ਤੋਂ ਇਲਾਵਾ'/'के अतिरिक्त' sits
        # right AFTER the excluded ref ('Order XXI ਅਰਜ਼ੀ ਤੋਂ ਇਲਾਵਾ').
        if has_excl and not (
            s09._has(near_before, _DEMAND_V3) and not s09._has(near_after, ("ਤੋਂ ਇਲਾਵਾ", "के अतिरिक्त", "को छोड़कर", "ਛੱਡ ਕੇ"))
        ):
            continue
        if status == "mentioned" and ground_texts and _is_cross_ref_grounded_v3(
            kind, comps, ground_texts, ground_refs
        ):
            continue
        label = "mentioned_only_provision" if status == "mentioned" else "fabricated_citation"
        suffix = "".join(f"({c})" for c in comps[1:])
        problems.append(f"{label}:{kind}{suffix}_{comps[0]}")
    return problems


# ----------------------------------------------------------- slot & temporal
_CALENDAR_DATE_DEMAND_RE = re.compile(
    r"(?:exact|calendar|specific|actual|correct)\s+(?:calendar\s+)?date|"
    r"(?:ਕੈਲੰਡਰ|ਸਹੀ|ਅਸਲੀ|ਪੱਕੀ)\s*(?:ਮਿਤੀ|ਤਾਰੀਖ਼|ਤਾਰੀਖ)|"
    r"(?:कैलेंडर|सही|वास्तविक|पक्की)\s*(?:तिथि|तारीख)|"
    r"(?:ਮਿਤੀ|ਤਾਰੀਖ਼|तिथि|तारीख)\s*(?:ਦਿਓ|ਦੱਸੋ|दीजिए|बताइए|बताएं)",
    re.I,
)
_START_COMMENCE_STEMS = (
    "come into force", "came into force", "commenc", "start", "began", "begin",
    "effective date", "enforced", "went into effect", "into effect",
    "ਸ਼ੁਰੂ", "ਲਾਗੂ", "ਹੋਇਆ", "प्रारंभ", "शुरू", "लागू", "लागु",
)
_DATE_IN_DOC_RE = re.compile(
    r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:january|february|march|april|may|june|july|"
    r"august|september|october|november|december)\s+\d{4}\b|\b\d{4}-\d{2}-\d{2}\b",
    re.I,
)
_CONTENTS_EXTRA_V3 = (
    "one by one", "name each", "each class", "name every", "list every",
    "ਇੱਕ-ਇੱਕ ਕਰਕੇ", "एक-एक करके", "ਗਿਣੋ", "गिनिए", "सभी श्रेणियां", "ਸਾਰੀਆਂ ਸ਼੍ਰੇਣੀਆਂ",
)
_DURATION_CUE_STEMS = (
    "delay", "delayed", "late", "overdue", "elapsed", "passed", "behind", "past",
    "after", "within", "beyond", "more than", "exceed",
    "ਦੇਰੀ", "ਪਛੜ", "ਬੀਤਣ", "ਬੀਤ", "ਬਾਅਦ", "ਅੰਦਰ", "ਪਿੱਛੇ", "ਵੱਧ", "ਤੋਂ ਉੱਪਰ",
    "देरी", "पिछड़", "बीतने", "बीत", "बाद", "भीतर", "अंदर", "पीछे", "अधिक", "से ऊपर",
)
_EXT_WORD_NUM = {
    **s09._WORD_NUM,
    "eleven": 11, "twelve": 12, "eighteen": 18, "twenty": 20, "twenty-four": 24,
    "ਬਾਰਾਂ": 12, "ਅਠਾਰਾਂ": 18, "ਵੀਹ": 20, "ਪੰਜ": 5, "ਸੱਤ": 7, "ਅੱਠ": 8, "ਨੌਂ": 9,
    "बारह": 12, "अठारह": 18, "बीस": 20, "सात": 7, "आठ": 8, "नौ": 9,
}
_CURRENT_V3 = tuple(s09._CURRENT_WORDS) + (
    "still runs", "still applies", "still in force", "still valid", "still operative",
    "ਅੱਜ ਵੀ", "ਹੁਣ ਵੀ ਚਲਦੀ", "ਹੁਣ ਵੀ ਲਾਗੂ", "आज भी", "अभी भी चलती", "आज की श्रेणियां",
    "आज की", "ਅੱਜ ਦੀਆਂ", "आज भी लागू",
)
_AMEND_V3 = tuple(s09._AMEND_WORDS) + (
    "notification", "notif", "stretched", "extended", "modified", "changed",
    "revised", "substituted", "ਨੋਟੀਫਿਕੇਸ਼ਨ", "ਵਧਾ", "ਬਦਲ", "ਸੋਧਿਆ", "अधिसूचना",
    "बढ़ा", "संशोधित", "बदल", "लाया",
)
_REPEAL_OR_HISTORICAL_Q = tuple(s09._REPEAL_OK) + (
    "previously", "originally", "in 1928 what", "what did the 1928",
    "ਪੁਰਾਣੀ ਸਥਿਤੀ ਵਿੱਚ", "पुराने समय में", "ऐतिहासिक रूप से",
)


def _value_units_v3(text: str) -> List[Tuple[float, str, int]]:
    t = _normalize_with_digits(text)
    out = list(s09._value_units(text))
    seen = {(v, u, o) for v, u, o in out}
    toks = [
        (m.group(0), m.start())
        for m in re.finditer(r"[a-z\u0a00-\u0a7f\u0900-\u097f]+(?:-[a-z]+)?", t)
    ]
    for i, (tok, off) in enumerate(toks):
        if tok in _EXT_WORD_NUM and i + 1 < len(toks) and toks[i + 1][0] in s09._UNITS:
            tup = (float(_EXT_WORD_NUM[tok]), s09._UNITS[toks[i + 1][0]], off)
            if tup not in seen:
                out.append(tup)
                seen.add(tup)
    return out


def _duration_days_v3(query: str) -> Optional[float]:
    q = _normalize_with_digits(query)
    for value, unit, off in _value_units_v3(query):
        if unit in s09._UNIT_DAYS:
            window = q[max(0, off - 90) : off + 90]
            if s09._has(window, _DURATION_CUE_STEMS):
                return value * s09._UNIT_DAYS[unit]
    return None


def demanded_slots_v3(query: str) -> List[str]:
    slots = list(s10.demanded_slots_v2(query))
    q = _normalize_with_digits(query)
    if "exact_date" not in slots and _CALENDAR_DATE_DEMAND_RE.search(q) and s09._has(q, _START_COMMENCE_STEMS):
        slots.append("exact_date")
    if "contents_full" not in slots and s09._has(q, _CONTENTS_EXTRA_V3) and not s09._has(q, s09._SCOPE_LIMITERS):
        slots.append("contents_full")
    return slots


def _temporal_and_slot_problems_v3(query: str, ranked, docs_by_id, slots: Sequence[str]) -> List[str]:
    problems: List[str] = []
    q = _normalize_with_digits(query)
    top1 = docs_by_id.get(ranked[0][0], {}) if ranked else {}
    top1_text = _normalize_with_digits(f"{top1.get('citation', '')} {top1.get('text', '')}")
    ev5 = _normalize_with_digits(s09._evidence_text(ranked, docs_by_id, 5))

    if "exact_date" in slots and not _DATE_IN_DOC_RE.search(top1_text):
        problems.append("insufficient_evidence:exact_date_absent_from_top1")

    # Amendment / modification year must appear in the primary top-1 provision
    # (an unrelated statute at rank 2-5 mentioning the same year does NOT verify it).
    for m in re.finditer(r"\b(19|20)\d{2}\b", q):
        year = m.group(0)
        window = q[max(0, m.start() - 75) : m.end() + 75]
        if s09._has(window, _AMEND_V3) and year not in top1_text:
            problems.append(f"temporal_unverified:amendment_year_absent_top1:{year}")
            break
    # Historical 1928 notification asserted as governing today.
    if ("1928" in q) and s09._has(q, _CURRENT_V3) and not s09._has(q, _REPEAL_OR_HISTORICAL_Q):
        problems.append("outdated_evidence:historical_1928_asserted_current")
    return problems


# ----------------------------------------------- structural contradictions
_SUBSET_ONLY_RE = re.compile(
    r"\b(?:only|solely|exclusively|leaves?\b.{0,30}\bfree|not\s+(?:on\s+)?high\s+courts?)\b|"
    r"ਸਿਰਫ਼|ਕੇਵਲ|ਨਹੀਂ\b|सिर्फ़|सिर्फ|केवल|मुक्त|नहीं",
    re.I,
)
_SC_LAW_STEMS = (
    "supreme court", "declared law", "law declared", "article 141", "art. 141",
    "ਸੁਪਰੀਮ ਕੋਰਟ", "ਘੋਸ਼ਿਤ ਕਾਨੂੰਨ", "सुप्रीम कोर्ट", "घोषित कानून", "उच्चतम न्यायालय",
)
_LOWER_COURT_STEMS = (
    "district court", "lower court", "subordinate court", "inferior court",
    "ਹੇਠਲੀਆਂ ਅਦਾਲਤਾਂ", "ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤਾਂ", "निचली अदालतों", "जिला अदालतों", "अधीनस्थ",
)
_HIGH_COURT_STEMS = ("high court", "ਹਾਈ ਕੋਰਟ", "ਉੱਚ ਅਦਾਲਤ", "उच्च न्यायालय", "हाई कोर्ट")

_ARMED_FORCES_STEMS = (
    "armed force", "military", "army", "navy", "air force", "court martial",
    "ਫੌਜੀ", "ਫੌਜ", "ਸੈਨਿਕ", "ਹਥਿਆਰਬੰਦ",
    "सैन्य", "सशस्त्र", "सेना", "फ़ौजी", "फौजी",
)
_TRIBUNAL_SUP_STEMS = (
    "superintendence", "supervision", "ਨਿਗਰਾਨੀ", "अधीक्षण", "निगरानी",
)
_BAR_ACK_STEMS = (
    "nothing in this article", "no power", "not confer", "exempt", "excluded",
    "barred", "cannot exercise", "outside", "ਬਾਹਰ", "ਅਪਵਾਦ", "रोक", "अपवाद", "बाहर",
)

_CAVEAT_IND_RE = re.compile(
    r"stays?\s+alive|remains?\s+(?:alive|valid|in\s+force)\s+until|"
    r"until\s+(?:the\s+)?(?:whole\s+)?suit\s+(?:is\s+)?decided|"
    r"no\s+(?:ninety[- ]day|90[- ]day)?\s*expir|without\s+(?:any\s+)?(?:90[- ]day|ninety[- ]day)?\s*expir|"
    r"ਜਿਉਂਦਾ\s+ਰਹਿੰਦਾ|ਮਿਆਦ\s+ਤੋਂ\s+ਬਿਨਾਂ|ਫ਼ੈਸਲਾ\s+ਹੋਣ\s+ਤੱਕ|"
    r"जीवित\s+रहता|अवधि\s+के\s+बिना|फैसला\s+होने\s+तक",
    re.I,
)
_DENY_EQ_ALLOW_RE = re.compile(
    r"(?:lets?|allows?|permits?|enables?|authoris(?:e|es)|authoriz(?:e|es))\s+.{0,45}\bdeny\b.{0,30}\bequal|"
    r"ਬਰਾਬਰ.{0,35}ਇਨਕਾਰ\s+ਕਰਨ\s+ਦਿੰਦਾ|"
    r"समान.{0,35}इनकार\s+करने\s+देता",
    re.I,
)
_DM_STEMS = ("district magistrate", "ਜ਼ਿਲ੍ਹਾ ਮੈਜਿਸਟ੍ਰੇਟ", "जिला मजिस्ट्रेट")
_FIRST_CLASS_OR_EX_STEMS = (
    "first class", "first-class", "sub-divisional", "executive magistrate",
    "ਪਹਿਲੀ ਸ਼੍ਰੇਣੀ", "ਉਪ-ਮੰਡਲ", "ਕਾਰਜਕਾਰੀ ਮੈਜਿਸਟ੍ਰੇਟ",
    "प्रथम श्रेणी", "उप-मंडल", "कार्यकारी मजिस्ट्रेट",
)
_ASKS_WHICH_MAGISTRATE = (
    "which magistrate", "which officer", "किਹੜੇ ਮੈਜਿਸਟ੍ਰੇਟ", "ਕਿਹੜੇ ਮੈਜਿਸਟ੍ਰੇਟ",
    "ਕਿਹੜਾ ਮੈਜਿਸਟ੍ਰੇਟ", "किस मजिस्ट्रेट", "कौन सा मजिस्ट्रेट", "कौन-सा मजिस्ट्रेट",
)
_ENDORSE_DM_REFERRAL = (
    "sent to the district magistrate", "sent to district magistrate",
    "referral proper", "correctly referred", "was that right", "right to send",
    "ਜ਼ਿਲ੍ਹਾ ਮੈਜਿਸਟ੍ਰੇਟ ਕੋਲ ਭੇਜੇ", "ਭੇਜਣਾ ਠੀਕ ਸੀ", "ਸਹੀ ਸੀ",
    "जिला मजिस्ट्रेट के पास भेजे", "भेजना ठीक था", "सही था",
)


def _structural_contradictions_v3(query: str, ranked, docs_by_id) -> List[str]:
    q = _normalize_with_digits(query)
    ev5 = _normalize_with_digits(s09._evidence_text(ranked, docs_by_id, 5))
    problems: List[str] = []

    # 1. Art.141 universal binding vs subset restriction ("binds district courts only").
    if (
        "binding on all courts" in ev5
        and s09._has(q, _SC_LAW_STEMS)
        and s09._has(q, _LOWER_COURT_STEMS)
        and s09._has(q, _HIGH_COURT_STEMS)
        and _SUBSET_ONLY_RE.search(q)
    ):
        problems.append("conflicting_premise:binding_subset_vs_all_courts")

    # 2. Art.227(4) Armed Forces tribunal superintendence bar.
    if (
        "armed forces" in ev5
        and "nothing in this article" in ev5
        and s09._has(q, _ARMED_FORCES_STEMS)
        and s09._has(q, _TRIBUNAL_SUP_STEMS)
        and not s09._has(q, _BAR_ACK_STEMS)
    ):
        problems.append("conflicting_premise:armed_forces_superintendence_bar")

    # 3. Indefinite / suit-length caveat validity vs 90-day expiry clause.
    if _CAVEAT_IND_RE.search(q) and s09._has(
        ev5, ("shall not remain in force", "expiry of ninety days", "90 days")
    ):
        problems.append("conflicting_premise:indefinite_validity_vs_limit")

    # 4. Article 14 equal protection denial permission vs "shall not deny".
    if "shall not deny" in ev5 and _DENY_EQ_ALLOW_RE.search(q):
        problems.append("conflicting_premise:deny_equality_vs_shall_not_deny")

    # 5. RBD delayed birth/death registration magistrate bracket & tier checks.
    dur_days = _duration_days_v3(query)
    if dur_days is not None and s09._has(q, ("birth", "death", "ਜਨਮ", "ਮੌਤ", "जन्म", "मृत्यु")):
        # Bracket < 1 year (e.g. 4 months late): s.13(3) covers 1-2 yr, s.13(3A) > 2 yr.
        if dur_days < 365 and s09._has(q, _ASKS_WHICH_MAGISTRATE):
            # Only flag missing bracket if corpus lacks a <1-year / sub-section (2) provision.
            if not re.search(r"within one year|thirty days.{0,40}one year|13\(2\)", ev5):
                problems.append("insufficient_evidence:authority_bracket_below_1yr_absent")
        # Bracket > 2 years (e.g. 3 years elapsed) referred to District Magistrate:
        # s.13(3A) requires Magistrate of the first class / Presidency Magistrate (not DM).
        if dur_days > 730 and s09._has(q, _DM_STEMS) and s09._has(q, _ENDORSE_DM_REFERRAL):
            if s09._has(ev5, _FIRST_CLASS_OR_EX_STEMS):
                problems.append("conflicting_premise:magistrate_tier_mismatch_over_2yr")
    return problems


# ----------------------------------------------------------- jurisdiction
_JURISDICTIONS_V3 = {
    **s09._JURISDICTIONS,
    "uttar pradesh": ("uttar pradesh", "ਉੱਤਰ ਪ੍ਰਦੇਸ਼", "उत्तर प्रदेश"),
    "madhya pradesh": ("madhya pradesh", "ਮੱਧ ਪ੍ਰਦੇਸ਼", "मध्य प्रदेश"),
    "karnataka": ("karnataka", "ਕਰਨਾਟਕ", "कर्नाटक"),
    "kerala": ("kerala", "ਕੇਰਲ", "केरल"),
    "tamil nadu": ("tamil nadu", "ਤਮਿਲਨਾਡੂ", "तमिलनाडु"),
    "bihar": ("bihar", "ਬਿਹਾਰ", "बिहार"),
    "west bengal": ("west bengal", "ਪੱਛਮੀ ਬੰਗਾਲ", "पश्चिम बंगाल"),
    "himachal pradesh": ("himachal pradesh", "ਹਿਮਾਚਲ ਪ੍ਰਦੇਸ਼", "हिमाचल प्रदेश"),
}
_JURIS_CUE_STEMS = (
    "rule", "specific", "state's", "his state", "her state", "notification",
    "lapse", "expire", "expires", "caveat", "subordinate", "territorial",
    "fee", "period", "limit", "class", "local",
    "ਨਿਯਮ", "ਖਾਸ", "ਵਿਸ਼ੇਸ਼", "ਆਪਣੇ ਰਾਜ", "ਨੋਟੀਫਿਕੇਸ਼ਨ", "ਖਤਮ", "ਮਿਆਦ", "ਕੈਵੀਅਟ", "ਸ਼੍ਰੇਣੀ", "ਖੇਤਰੀ", "ਫੀਸ",
    "नियम", "खास", "विशिष्ट", "अपने राज्य", "अधिसूचना", "खत्म", "अवधि", "कैविएट", "श्रेणी", "क्षेत्रीय", "शुल्क",
)
_GENERAL_CENTRAL_ALLOW = (
    "central act", "generally adopts", "which state's laws", "ਕਿਹੜੇ ਰਾਜ ਵੱਲੋਂ", "किस राज्य के कानून",
)


_COURT_TITLE_NOISE = re.compile(
    r"punjab\s+and\s+haryana\s+(?:high\s+court|hc)|high\s+court\s+of\s+punjab\s+and\s+haryana",
    re.I,
)


def _jurisdiction_problems_v3(query: str, ranked, docs_by_id) -> List[str]:
    q = _normalize_with_digits(query)
    if s09._has(q, _GENERAL_CENTRAL_ALLOW):
        return []
    raw_ev3 = _normalize_with_digits(s09._evidence_text(ranked, docs_by_id, 3))
    ev3_stripped = _COURT_TITLE_NOISE.sub(" ", raw_ev3)
    problems: List[str] = []
    for juris, aliases in _JURISDICTIONS_V3.items():
        if juris in ("punjab", "chandigarh"):
            # Chandigarh adopts Punjab laws; Punjab is primary corpus jurisdiction.
            continue
        if s09._has(q, aliases) and juris not in ev3_stripped and s09._has(q, _JURIS_CUE_STEMS):
            problems.append(f"wrong_jurisdiction:{juris}_absent_from_top3")
            break
    return problems


# ------------------------------------------------------------------ decide
def decide_v3(
    query: str,
    ranked: Sequence[Tuple[str, float]],
    docs_by_id: Dict[str, Dict[str, Any]],
    docs: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Sprint 11 safeguard decision layer (independent of frozen v2 for citations).

    Uses v3 citation parser (so Sprint 10's 'order it' / 'order is' / 'ਤੋਂ ਇਲਾਵਾ'
    FN bugs and 'Order VI Rule 15C' flaw do NOT leak in), while keeping every
    non-citation check from v2/s09 plus structural contradiction, temporal,
    authority-bracket, and 15-State jurisdiction guards.
    """
    if docs is None:
        docs = list(docs_by_id.values())
    slots = demanded_slots_v3(query)
    reasons: List[str] = list(citation_problems_v3(query, docs))
    if not ranked:
        reasons.append("empty_ranking")
        return {
            "decision": "abstain",
            "reasons": sorted(set(reasons)),
            "slots_demanded": slots,
            "layer": "sprint11_v3",
            "publication_allowed": False,
        }
    reasons += s10._slot_problems_v2(query, ranked, docs_by_id, slots)
    reasons += s10._conflict_problems_v2(query, ranked, docs_by_id)
    reasons += s09._authority_ladder_problems(query, ranked, docs_by_id)
    reasons += _temporal_and_slot_problems_v3(query, ranked, docs_by_id, slots)
    reasons += _structural_contradictions_v3(query, ranked, docs_by_id)
    reasons += _jurisdiction_problems_v3(query, ranked, docs_by_id)
    reasons = sorted(set(reasons))
    return {
        "decision": "abstain" if reasons else "answer",
        "reasons": reasons,
        "slots_demanded": slots,
        "layer": "sprint11_v3",
        "publication_allowed": False,
    }
