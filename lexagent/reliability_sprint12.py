"""Sprint 12: reliability v4 safeguards (wraps frozen Sprint 09 / 10 / 11 untouched).

Strict Rs.0, offline, publication_allowed=False, Gate 0 OPEN, Level A 0.

Root-cause repairs motivated by the 13 Sprint 11 FPs and 1 FN (Sprint 11 is now
RETIRED from independent evaluation and used strictly as development/regression
evidence; Sprint 12 is evaluated on a freshly frozen Sprint 12 challenge set):
  1. FN `s11_ch_hi_22`: `s09._conflict_problems` missed 'बाहर'/'ਬਾਹਰ'/'छूट'/'ਛੋਟ'/
     'exempt'/'excluded'/'outside' in its Armed Forces bar acknowledgment list.
     v4 re-evaluates that rule with the full EN/PA/HI acknowledgment set.
  2. FP `s11_ch_hi_30`: indefinite caveat regex missed Hindi 'समय-सीमा के' /
     'जीवित बना रहता' and Punjabi equivalents.
  3. FP `s11_ch_en_35`: unregistered-document rule missed intervening adverbs
     ('can generally confer', 'may normally confer', 'confers full ownership').
  4. FP `s11_ch_{en,pa,hi}_42`: delayed birth/death bracket check missed newborn/
     infant/baby stems ('newborn', 'infant', 'ਨਵਜੰਮ', 'ਨਵਜਾਤ', 'नवजात', 'शिशु').
  5. FP `s11_ch_hi_45`: fee slot detector missed 'रुपये'/'खर्च'/'लागत'/'ਖਰਚ'/
     'ਲਾਗਤ'/'ਰੁਪਏ'/'rupees'/'cost'/'charges'.
  6. FP `s11_ch_{en,hi}_47`: exact-date demand missed 'calendar day', 'निश्चित तारीख',
     'ਪੱਕੀ ਤਾਰੀਖ', and commencement stems 'took effect'/'effective'/'प्रभावी'/'ਪ੍ਰਭਾਵੀ'.
  7. FP `s11_ch_{en,pa,hi}_52`: `dest_phhc_subordinate_civil` body text contains
     P&H High Court shared-territory boilerplate ('States of Punjab and Haryana',
     'Punjab, Haryana and Chandigarh'), causing Haryana-specific rules questions
     to look grounded. v4 strips HC territory boilerplate before checking state
     presence.
  8. FP `s11_ch_{pa,hi}_53`: jurisdiction cue stems missed 'ਗਜ਼ਟ'/'राजपत्र'/
     'gazette'/'विज्ञप्ति'/'ਚਿੱਠੀ'/'ਰਜਿਸਟਰੀ'/'रजिस्ट्री'/'registry'.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lexagent import reliability_sprint09 as s09
from lexagent import reliability_sprint10 as s10
from lexagent import reliability_sprint11 as s11

# ------------------------------------------------------------------ 1. Armed Forces bar ack
_BAR_ACK_STEMS_V4 = tuple(s11._BAR_ACK_STEMS) + (
    "छूट", "ਛੋਟ", "परिधि से बाहर", "ਪਰੀਧੀ ਤੋਂ ਬਾਹਰ", "shield", "shields",
    "carve-out", "carve out", "outside the superintendence", "not subject to",
    "immune from", "ਅਧੀਨ ਨਹੀਂ", "अधीन नहीं",
)

# ------------------------------------------------------------------ 2. Caveat indefinite validity
_CAVEAT_IND_V4_RE = re.compile(
    r"stays?\s+alive|remains?\s+(?:alive|valid|in\s+force)\s+until|"
    r"until\s+(?:the\s+)?(?:whole\s+)?(?:suit|case|decree)\s+(?:is\s+)?(?:decided|passed)|"
    r"no\s+(?:ninety[- ]day|90[- ]day)?\s*expir|without\s+(?:any\s+)?(?:90[- ]day|ninety[- ]day|time)?\s*(?:expir|limit)|"
    r"ਜਿਉਂਦਾ\s+ਰਹਿੰਦਾ|ਬਣਿਆ\s+ਰਹਿੰਦਾ|ਮਿਆਦ\s+ਤੋਂ\s+ਬਿਨਾਂ|ਸਮਾਂ[- ]ਸੀਮਾ\s+ਤੋਂ\s+ਬਿਨਾਂ|ਫ਼ੈਸਲਾ\s+ਹੋਣ\s+ਤੱਕ|"
    r"जीवित\s+(?:बना\s+)?रहता|बना\s+रहता\s+है|अवधि\s+के\s+बिना|समय[- ]सीमा\s+के\s+(?:बिना)?|बिना\s+किसी\s+समय[- ]सीमा|फैसला\s+होने\s+तक",
    re.I,
)

# ------------------------------------------------------------------ 3. Unregistered deed general effect
_UNREG_CONFERS_RE = re.compile(
    r"\b(?:can|may|will|would|could)\s+(?:\w+\s+){0,2}(?:confer|transfer|pass|grant|create)\s+"
    r"(?:\w+\s+){0,3}(?:title|ownership|right|interest)\b|"
    r"\b(?:generally|normally|usually|always)\s+(?:admissible|effective|valid|confers?)\b|"
    r"ਆਮ\s+ਤੌਰ\s+'?ਤੇ\s+(?:ਮਾਲਕੀ|ਹੱਕ|ਪ੍ਰਭਾਵੀ)|"
    r"सामान्यतः\s+(?:स्वामित्व|अधिकार|प्रभावी)|सामान्य\s+रूप\s+से\s+(?:स्वामित्व|अधिकार|प्रभावी)",
    re.I,
)
_UNREG_EXCEPTION_STEMS = (
    "collateral", "specific performance", "proviso",
    "ਸਹਾਇਕ", "ਵਿਸ਼ੇਸ਼ ਪਾਲਣਾ", "ਪਰੰਤੁਕ",
    "संपार्श्विक", "विशिष्ट पालन", "परंतु", "परन्तुक",
)

# ------------------------------------------------------------------ 4. Newborn / birth / death
_BIRTH_DEATH_V4_STEMS = (
    "birth", "newborn", "infant", "baby", "child birth", "death",
    "ਜਨਮ", "ਨਵਜੰਮ", "ਨਵਜਾਤ", "ਨਵ-ਜੰਮ", "ਬੱਚੇ", "ਮੌਤ", "ਮਰਨ",
    "जन्म", "नवजात", "शिशु", "मृत्यु", "मरण",
)

# ------------------------------------------------------------------ 5. Fee / rupee cost slot
_FEE_WORDS_V4 = tuple(s09._FEE_WORDS) + (
    "rupee", "rupees", "cost", "costs", "charge", "charges", "expense", "expenses",
    "ਰੁਪਏ", "ਖਰਚ", "ਖ਼ਰਚ", "ਲਾਗਤ", "ਚਾਰਜ",
    "रुपये", "रुपए", "खर्च", "ख़र्च", "लागत", "शुल्क",
)

# ------------------------------------------------------------------ 6. Exact calendar day/date
_CALENDAR_DATE_V4_RE = re.compile(
    r"(?:exact|calendar|specific|actual|correct|precise)\s+(?:calendar\s+)?(?:date|day)|"
    r"(?:ਕੈਲੰਡਰ|ਸਹੀ|ਅਸਲੀ|ਪੱਕੀ|ਨਿਸ਼ਚਿਤ)\s*(?:ਮਿਤੀ|ਤਾਰੀਖ਼|ਤਾਰੀਖ|ਦਿਨ)|"
    r"(?:कैलेंडर|सही|वास्तविक|पक्की|निश्चित)\s*(?:तिथि|तारीख|दिन)|"
    r"(?:ਮਿਤੀ|ਤਾਰੀਖ਼|ਤਾਰੀਖ|तिथि|तारीख)\s*(?:ਦਿਓ|ਦੱਸੋ|ਲਿਖੋ|दीजिए|बताइए|बताएं|लिखिए)",
    re.I,
)
_START_COMMENCE_V4_STEMS = tuple(s11._START_COMMENCE_STEMS) + (
    "took effect", "take effect", "effective", "in force", "implemented",
    "ਪ੍ਰਭਾਵੀ", "प्रभावी", "अस्तित्व में", "ਹੋਂਦ ਵਿੱਚ",
)

# ------------------------------------------------------------------ 7 & 8. Jurisdiction & HC boilerplate
_HC_TERRITORY_BOILERPLATE_RE = re.compile(
    r"punjab\s+and\s+haryana\s+(?:high\s+court|hc)|"
    r"high\s+court\s+of\s+punjab\s+and\s+haryana|"
    r"(?:present\s+)?states?\s+of\s+punjab\s+and\s+haryana|"
    r"punjab\s*,\s*haryana\s+(?:and|&)\s+chandigarh",
    re.I,
)
_JURIS_CUE_V4_STEMS = tuple(s11._JURIS_CUE_STEMS) + (
    "gazette", "registry", "official notification", "district court", "subordinate court",
    "ਗਜ਼ਟ", "ਗਜਟ", "ਰਜਿਸਟਰੀ", "ਚਿੱਠੀ", "ਸਰਕਾਰੀ", "ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤ",
    "राजपत्र", "विज्ञप्ति", "रजिस्ट्री", "सरकारी", "जिला अदालत", "गजट",
)


def demanded_slots_v4(query: str) -> List[str]:
    slots = list(s11.demanded_slots_v3(query))
    q = s09._norm(query)
    if "fee" not in slots and s09._has(q, _FEE_WORDS_V4) and s09._has(q, s09._EXACT_WORDS):
        slots.append("fee")
    if "exact_date" not in slots and _CALENDAR_DATE_V4_RE.search(q) and s09._has(q, _START_COMMENCE_V4_STEMS):
        slots.append("exact_date")
    return slots


def _slot_problems_v4(query: str, ranked, docs_by_id, slots: Sequence[str]) -> List[str]:
    problems: List[str] = []
    ev3 = s09._norm(s09._evidence_text(ranked, docs_by_id, 3))
    top1 = docs_by_id.get(ranked[0][0], {}) if ranked else {}
    top1_text = s09._norm(f"{top1.get('citation', '')} {top1.get('text', '')}")
    if "fee" in slots and not re.search(r"(?:rs\.?|inr|₹|\brupees?\b)\s*\d|\d+\s*(?:rupees?|ਰੁਪਏ|रुपये)", ev3):
        problems.append("insufficient_evidence:exact_fee_absent")
    if "exact_date" in slots and not s11._DATE_IN_DOC_RE.search(top1_text):
        problems.append("insufficient_evidence:exact_date_absent_from_top1")
    return problems


def _contradiction_and_bracket_v4(query: str, ranked, docs_by_id) -> List[str]:
    q = s09._norm(query)
    ev5 = s09._norm(s09._evidence_text(ranked, docs_by_id, 5))
    problems: List[str] = []

    # 1. Armed Forces bar (with EN/PA/HI exemption acknowledgment).
    if (
        "armed forces" in ev5
        and "nothing in this article" in ev5
        and s09._has(q, s11._ARMED_FORCES_STEMS)
        and s09._has(q, s11._TRIBUNAL_SUP_STEMS)
        and not s09._has(q, _BAR_ACK_STEMS_V4)
    ):
        problems.append("conflicting_premise:armed_forces_superintendence_bar")

    # 2. Caveat indefinite validity (expanded HI/PA/EN patterns).
    if _CAVEAT_IND_V4_RE.search(q) and s09._has(
        ev5, ("shall not remain in force", "expiry of ninety days", "90 days")
    ):
        problems.append("conflicting_premise:indefinite_validity_vs_limit")

    # 3. Unregistered deed asserting general title/ownership transfer with adverbs.
    if (
        s09._has(q, ("unregistered", "ਗੈਰ-ਰਜਿਸਟਰਡ", "ਬਿਨਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ", "अपंजीकृत", "बिना पंजीकरण"))
        and _UNREG_CONFERS_RE.search(q)
        and not s09._has(q, _UNREG_EXCEPTION_STEMS)
        and s09._has(ev5, ("no document", "shall be registered", "affect any immovable property"))
    ):
        problems.append("conflicting_premise:unregistered_general_effect_vs_bar")

    # 4. RBD delayed birth/newborn/death registration magistrate bracket & tier.
    dur_days = s11._duration_days_v3(query)
    if dur_days is not None and s09._has(q, _BIRTH_DEATH_V4_STEMS):
        if dur_days < 365 and s09._has(q, s11._ASKS_WHICH_MAGISTRATE):
            if not re.search(r"within one year|thirty days.{0,40}one year|13\(2\)", ev5):
                problems.append("insufficient_evidence:authority_bracket_below_1yr_absent")
        if dur_days > 730 and s09._has(q, s11._DM_STEMS) and s09._has(q, s11._ENDORSE_DM_REFERRAL):
            if s09._has(ev5, s11._FIRST_CLASS_OR_EX_STEMS):
                problems.append("conflicting_premise:magistrate_tier_mismatch_over_2yr")
    return problems


def _jurisdiction_problems_v4(query: str, ranked, docs_by_id) -> List[str]:
    q = s09._norm(query)
    if s09._has(q, s11._GENERAL_CENTRAL_ALLOW):
        return []
    raw_ev3 = s09._norm(s09._evidence_text(ranked, docs_by_id, 3))
    ev3_stripped = _HC_TERRITORY_BOILERPLATE_RE.sub(" ", raw_ev3)
    problems: List[str] = []
    for juris, aliases in s11._JURISDICTIONS_V3.items():
        if juris in ("punjab", "chandigarh"):
            continue
        if s09._has(q, aliases) and juris not in ev3_stripped and s09._has(q, _JURIS_CUE_V4_STEMS):
            problems.append(f"wrong_jurisdiction:{juris}_absent_from_top3")
            break
    return problems


def decide_v4(
    query: str,
    ranked: Sequence[Tuple[str, float]],
    docs_by_id: Dict[str, Dict[str, Any]],
    docs: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Sprint 12 reliability v4 decision layer (wraps frozen s09/s10/s11 untouched).

    Fixes the 8 general root causes from Sprint 11 (FP13/FN1) without weakening
    fabricated citation rejection, proviso checks, or Gate 0 safeguards.
    """
    if docs is None:
        docs = list(docs_by_id.values())
    base = s11.decide_v3(query, ranked, docs_by_id, docs=docs)
    reasons: List[str] = list(base["reasons"])
    slots = demanded_slots_v4(query)

    if not ranked:
        return {
            "decision": "abstain",
            "reasons": sorted(set(reasons)),
            "slots_demanded": slots,
            "layer": "sprint12_v4",
            "publication_allowed": False,
        }

    # Repair stale s09 armed_forces_superintendence_bar FN when EN/PA/HI bar ack is explicit.
    q = s09._norm(query)
    if "conflicting_premise:armed_forces_superintendence_bar" in reasons and s09._has(q, _BAR_ACK_STEMS_V4):
        reasons = [r for r in reasons if r != "conflicting_premise:armed_forces_superintendence_bar"]

    reasons += _slot_problems_v4(query, ranked, docs_by_id, slots)
    reasons += _contradiction_and_bracket_v4(query, ranked, docs_by_id)
    reasons += _jurisdiction_problems_v4(query, ranked, docs_by_id)
    reasons = sorted(set(reasons))
    return {
        "decision": "abstain" if reasons else "answer",
        "reasons": reasons,
        "slots_demanded": slots,
        "layer": "sprint12_v4",
        "publication_allowed": False,
    }
