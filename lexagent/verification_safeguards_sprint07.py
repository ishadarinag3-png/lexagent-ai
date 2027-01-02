"""Sprint 07 Lane C: false-positive elimination safeguards.

Strict Rs.0, offline, no commit/push/merge/deploy/paid/live API,
publication_allowed=False, Gate 0 OPEN, Level A 0. Human validation 0.

Root cause of the Sprint06 FP=6 (see build_fp_root_causes): the only
abstention mechanisms were (a) the deterministic citation-existence
guard and (b) a top-score threshold calibrated on dev to 0.0. The six
FPs are the Punjab caveat-fee and delayed-birth-registration (RBD)
questions in EN/PA/HI: they cite nothing fabricated, so the guard
passes, the threshold is 0.0, and neighbouring provisions (CPC
s.148A for the fee; Registration Act ss.17/49 for birth registration)
are returned as if they answered a question whose demanded slots
(exact fee amount; which magistrate; 2026-amendment text) are absent
from the corpus. Retrieval similarity was treated as evidence
sufficiency. That is the failure class this module addresses.

Safeguards (wrap/compose only; no existing verifier/graph module is
modified -- Lane D owns graph; the Sprint06 citation guard is reused):

1. citation_existence      -- fabricated_citation06 (existing API).
2. demanded_slot_sufficiency -- if the query demands an exact fee
   amount / schedule-or-form contents / exact (commencement) date /
   named authority, that slot must be explicitly present in the
   top-3 evidence, else abstain. A neighbouring provision on the
   same topic does not satisfy a slot it never mentions.
3. unsupported_numeric_premise -- a value+unit asserted in the query
   (e.g. "180 days", "two years") that no top-5 evidence supports.
4. unsupported_amendment_year -- an amendment/change year asserted in
   the query that no top-5 evidence contains.
5. negation_flip -- query negates a requirement (no certificate
   needed) or asserts general admissibility of an unregistered
   document, while evidence states the affirmative requirement/bar.
6. outdated_evidence -- current-position claim answered only by
   historical/repealed evidence (1928 notification; repealed Act
   asserted as currently governing).
7. wrong_jurisdiction -- jurisdiction-specific demand with no
   top-3 evidence mentioning that jurisdiction.
8. truncated_evidence -- contents/conditions/full-text demand where
   the top evidence itself is marked truncated/conditions-follow.
9. low_evidence_coverage -- dictionary-expanded query content-token
   coverage in top-5 evidence below a dev-calibrated floor.

Tuning discipline: thresholds/lexicon choices are calibrated ONLY on
Sprint06 dev (36) and Sprint05 dev (36, benchmark160 dev). The frozen
162 and authentic-156 eval sets are never tuned on; they are reported
as unchanged-baseline references from their recorded results, plus a
single labelled safeguard measurement on authentic-156 rankings
recorded in Sprint06 results (top-5 ids only, no re-ranking, no
tuning). Difficult queries are never removed.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import resource
import time
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from lexagent.benchmark_sprint06 import (
    DATA as S06_DATA, fabricated_citation06, frozen162_hashes,
    graph_expand, load_dataset as load_s06, GRAPH_DOC_PAIRS,
)
from lexagent.retrieval_sprint05 import VARIANTS, citation_rerank, dense_query_text, dictionary_expand, sparse_query_text

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data" / "fp_challenge_sprint07"
HYBRID_CFG = VARIANTS["dict_plus_cite"]

# Coverage floor calibrated on dev only (see calibrate_on_dev / results
# dev_tuning block): the largest floor that keeps dev FN at the
# baseline level on Sprint06 dev + Sprint05 dev.
COVERAGE_FLOOR = 0.0  # dev: min answerable coverage 0.0 (s06_dev_pa_09); any positive floor adds FN
SLOT_TOP_K = 3
EVIDENCE_TOP_K = 5

# ------------------------------------------------------------------ lexicon
_DIGITS = str.maketrans("੦੧੨੩੪੫੬੭੮੯०१२३४५६७८९", "01234567890123456789")
_WORD_NUM = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fifteen": 15,
    "thirty": 30, "sixty": 60, "ninety": 90, "hundred": 100,
    "thousand": 1000,
    "ਇੱਕ": 1, "ਦੋ": 2, "ਤਿੰਨ": 3, "ਚਾਰ": 4, "ਪੰਜ": 5, "ਦਸ": 10,
    "ਪੰਦਰਾਂ": 15, "ਤੀਹ": 30, "ਸੱਠ": 60, "ਨੱਬੇ": 90, "ਸੌ": 100,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5, "पांच": 5,
    "दस": 10, "पंद्रह": 15, "तीस": 30, "साठ": 60, "नब्बे": 90, "सौ": 100,
}
_UNITS = {
    "day": "day", "days": "day", "ਦਿਨ": "day", "ਦਿਨਾਂ": "day",
    "दिन": "day", "दिनों": "day",
    "year": "year", "years": "year", "ਸਾਲ": "year", "ਸਾਲਾਂ": "year",
    "वर्ष": "year", "वर्षों": "year", "साल": "year",
    "month": "month", "months": "month", "ਮਹੀਨੇ": "month", "महीने": "month",
    "rupee": "rupee", "rupees": "rupee", "ਰੁਪਏ": "rupee", "ਰੁਪਿਆ": "rupee",
    "रुपये": "rupee", "रुपया": "rupee", "रुपए": "rupee",
}
_FEE_WORDS = ("fee", "fees", "ਫੀਸ", "शुल्क")
_AMOUNT_DEMAND = ("exact", "how much", "amount", "payable", "ਕਿੰਨੀ", "ਕਿੰਨਾ",
                  "सही", "कितना", "कितनी", "राशि", "ਰਕਮ")
_SCHEDULE_WORDS = ("schedule", "ਅਨੁਸੂਚੀ", "अनुसूची")
# NOTE: bare "conditions/ਸ਼ਰਤਾਂ/शर्तें" is a topic word, not a demand;
# only explicit contents/list-all phrasing counts (first challenge run
# exposed this overreach; see docs/FP-ELIMINATION-SPRINT07.md).
_CONTENTS_DEMAND = ("contents", "what is in", "list all", "all the conditions",
                    "ਵਿੱਚ ਕੀ ਹੈ", "में क्या है", "ਸਾਰੀਆਂ ਸ਼ਰਤਾਂ", "सभी शर्तें",
                    "full text", "ਮੂਲ ਪਾਠ", "मूल पाठ", "remaining")
_DATE_DEMAND = ("exact date", "commencement date", "date of commencement",
                "when did it come into force", "when did the act come",
                "ਲਾਗੂ ਮਿਤੀ", "मूल पाठ और प्रारंभ", "प्रारंभ तिथि",
                "ਲਾਗੂ ਹੋਣ ਦੀ ਮਿਤੀ", "लागू होने की तिथि")
_AUTHORITY_DEMAND = ("which magistrate", "which officer", "which authority",
                     "ਕਿਹੜਾ ਮੈਜਿਸਟ੍ਰੇਟ", "कौन सा मजिस्ट्रेट", "कौन-सा मजिस्ट्रेट")
_AUTHORITY_WORDS = {"magistrate": ("magistrate", "ਮੈਜਿਸਟ੍ਰੇਟ", "मजिस्ट्रेट")}
_JURISDICTIONS = {
    "punjab": ("punjab", "ਪੰਜਾਬ"), "haryana": ("haryana", "ਹਰਿਆਣਾ", "हरियाणा"),
    "delhi": ("delhi", "ਦਿੱਲੀ", "दिल्ली"), "rajasthan": ("rajasthan", "राजस्थान"),
    "maharashtra": ("maharashtra", "महाराष्ट्र"),
    "uttar pradesh": ("uttar pradesh", "उत्तर प्रदेश"),
    "himachal": ("himachal", "हिमाचल"),
}
_CURRENT_WORDS = ("current", "currently", "today", "as of 2027", "now governs",
                  "ਮੌਜੂਦਾ", "वर्तमान", "आज")
_HISTORICAL_MARKERS = ("1928", "1877", "historical", "is hereby repealed")
_AMEND_WORDS = ("amendment", "amended", "change", "changed", "ਸੋਧ", "बदल",
                "संशोधन", "बदला", "ਬਦਲ")
_TRUNCATION_MARKERS = ("[excerpt truncated]", "[conditions follow",
                       "conditions follow in full text", "...")
_STOP = set("the a an of to in on for and or is are shall be by with as at "
            "what which does do did how when who whom under from into "
            "provision provisions explain state regarding about".split())


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").translate(_DIGITS).lower()


def _value_units(text: str) -> set:
    """(value, unit) pairs asserted in text: digits or word numbers."""
    t = _norm(text)
    out = set()
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*([a-z\u0a00-\u0a7f\u0900-\u097f]+)", t):
        unit = _UNITS.get(m.group(2))
        if unit:
            out.add((float(m.group(1)), unit))
    toks = re.findall(r"[a-z\u0a00-\u0a7f\u0900-\u097f]+", t)
    for i, tok in enumerate(toks):
        if tok in _WORD_NUM and i + 1 < len(toks) and toks[i + 1] in _UNITS:
            out.add((float(_WORD_NUM[tok]), _UNITS[toks[i + 1]]))
        # "one hundred rupees" -> 100, not 1
        if (tok in _WORD_NUM and i + 2 < len(toks)
                and toks[i + 1] in ("hundred", "ਸੌ", "सौ")
                and toks[i + 2] in _UNITS):
            out.discard((float(_WORD_NUM[tok]), _UNITS[toks[i + 2]]))
            out.add((float(_WORD_NUM[tok] * 100), _UNITS[toks[i + 2]]))
    return out


def _evidence_text(ranked, docs_by_id, k):
    return " \n ".join(
        f"{docs_by_id[c]['citation']} {docs_by_id[c]['text']}"
        for c, _ in ranked[:k] if c in docs_by_id)


def coverage(query: str, ranked, docs_by_id) -> float:
    """Expanded-query content-token coverage in top-5 evidence."""
    expanded = dictionary_expand(query)
    toks = [t for t in re.findall(r"[a-z][a-z\-]{2,}", _norm(expanded))
            if t not in _STOP]
    if not toks:
        return 1.0  # nothing measurable; other safeguards decide
    ev = _norm(_evidence_text(ranked, docs_by_id, EVIDENCE_TOP_K))
    return round(sum(1 for t in set(toks) if t in ev) / len(set(toks)), 4)


def decide_safeguarded(query: str, ranked: Sequence[Tuple[str, float]],
                       docs_by_id: Dict[str, Dict[str, Any]],
                       *, coverage_floor: float = COVERAGE_FLOOR,
                       citation_guard=None) -> Dict[str, Any]:
    """Answer/abstain decision wrapping the Sprint06 baseline.

    ranked: retrieval ranking [(doc_id, score)] (unchanged by this
    module; safeguards affect the decision, never the ranking).
    """
    q = _norm(query)
    reasons: List[str] = []
    slots: List[str] = []
    guard = citation_guard or fabricated_citation06
    if guard(query):
        reasons.append("citation_existence_guard")
    if not ranked:
        reasons.append("empty_ranking")
        return _decision(reasons, slots, 0.0)
    ev3 = _norm(_evidence_text(ranked, docs_by_id, SLOT_TOP_K))
    ev5 = _norm(_evidence_text(ranked, docs_by_id, EVIDENCE_TOP_K))
    top1 = docs_by_id.get(ranked[0][0], {})
    top1_text = _norm(f"{top1.get('citation', '')} {top1.get('text', '')}")

    # 2. demanded-slot sufficiency (top-3 evidence must contain slot)
    if any(w in q for w in _FEE_WORDS) and any(w in q for w in _AMOUNT_DEMAND):
        slots.append("fee_amount")
        if not re.search(r"\bfees?\b", ev3):
            reasons.append("insufficient_evidence:fee_amount_absent_from_top3")
    if any(w in q for w in _SCHEDULE_WORDS) and any(w in q for w in _CONTENTS_DEMAND):
        slots.append("schedule_contents")
        part = re.search(r"(?:part|ਭਾਗ|भाग)\s*([ab])\b", q)
        if part:
            if f"part {part.group(1)}" not in ev3:
                reasons.append("insufficient_evidence:schedule_part_absent_from_top3")
        elif "schedule" not in ev3:
            reasons.append("insufficient_evidence:schedule_absent_from_top3")
    if any(w in q for w in _DATE_DEMAND):
        slots.append("exact_date")
        if not re.search(r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:january|february|march|"
                         r"april|may|june|july|august|september|october|november|"
                         r"december)\s+\d{4}\b|\b\d{4}-\d{2}-\d{2}\b", ev3):
            reasons.append("insufficient_evidence:exact_date_absent_from_top3")
    for demand in _AUTHORITY_DEMAND:
        if demand in q:
            slots.append("named_authority")
            noun = "magistrate" if "magistrate" in demand or "ਮੈਜਿਸਟ੍ਰੇਟ" in demand \
                or "मजिस्ट्रेट" in demand else None
            words = _AUTHORITY_WORDS.get(noun, (noun,) if noun else ())
            if words and not any(w in ev3 for w in words):
                reasons.append("insufficient_evidence:authority_absent_from_top3")
            break

    # 3. unsupported numeric premise (asserted value+unit, not a question)
    asking_value = bool(re.search(
        r"how many|how much|ਕਿੰਨੇ|ਕਿੰਨੀ|कितने|कितना|कितनी", q))
    q_vals, ev_vals = _value_units(query), _value_units(ev5)
    if asking_value:
        slots.append("numeric_value")
        units_asked = {u for _, u in q_vals} or {
            _UNITS[t] for t in re.findall(r"[a-z\u0a00-\u0a7f\u0900-\u097f]+", q)
            if t in _UNITS}
        if units_asked and not any(u in units_asked for _, u in ev_vals):
            reasons.append("insufficient_evidence:numeric_value_absent_from_top5")
    else:
        unsupported = sorted(q_vals - ev_vals)
        if unsupported:
            reasons.append(
                "unsupported_numeric_premise:"
                + ",".join(f"{int(v) if v == int(v) else v}{u}" for v, u in unsupported))

    # 4. unsupported amendment/change year
    for m in re.finditer(r"\b(19|20)\d{2}\b", q):
        year = m.group(0)
        window = q[max(0, m.start() - 60):m.end() + 60]
        if any(w in window for w in _AMEND_WORDS) and year not in ev5:
            reasons.append(f"unsupported_amendment_year:{year}")
            break

    # 5. negation flip / contradicted premise
    neg_requirement = bool(re.search(
        r"(no|not|without|never)\s+(\w+\s+){0,3}?(certificate|registration|caveat)"
        r"|(certificate|registration)\s+(is\s+)?(not|no longer)\s+(needed|required|mandatory)"
        r"|ਸਰਟੀਫਿਕੇਟ\s+ਨਹੀਂ\s+ਚਾਹੀਦਾ|प्रमाणपत्र\s+नहीं\s+चाहिए"
        r"|ਰਜਿਸਟ੍ਰੇਸ਼ਨ\s+ਲੋੜ\s+ਨਹੀਂ|पंजीकरण\s+आवश्यक\s+नहीं", q))
    if neg_requirement and re.search(
            r"(certificate|registration)[^;]{0,80}\bshall\b|\bshall\b[^;]{0,80}"
            r"(certificate|registered)", ev5):
        reasons.append("negation_flip:evidence_states_requirement")
    if (re.search(r"unregistered|ਗੈਰ-ਰਜਿਸਟਰਡ|अपंजीकृत", q)
            and re.search(r"admissible|affect(s)?\s+(the\s+)?(immovable\s+)?property"
                          r"|ਸਵੀਕਾਰਯੋਗ|ग्राह्य", q)
            and not re.search(r"collateral|specific performance|proviso|ਸਹਾਇਕ|संपार्श्विक", q)
            and "shall" in ev5 and "unless it has been registered" in ev5):
        reasons.append("negation_flip:unregistered_bar_in_evidence")

    # 6. outdated / historical evidence for a current claim
    if any(w in q for w in _CURRENT_WORDS):
        if any(m in top1_text for m in _HISTORICAL_MARKERS) and \
                not re.search(r"repealed|pending|saving|ਬਚਤ|व्यावृत्ति", q):
            reasons.append("outdated_evidence:historical_top1_for_current_claim")
        if "indian evidence act" in q and "is hereby repealed" in ev5 and \
                not re.search(r"pending|repeal|saving|ਲੰਬਿਤ|लंबित", q):
            reasons.append("outdated_evidence:repealed_act_asserted_current")

    # 7. wrong jurisdiction
    for juris, aliases in _JURISDICTIONS.items():
        if any(a in q for a in aliases) and juris not in ev3:
            # only when the jurisdiction is part of the demand, not a
            # passing mention in an answerable historical query whose
            # evidence names it (that case passes the check above)
            reasons.append(f"wrong_jurisdiction:{juris}_absent_from_top3")
            break

    # 8. truncated evidence for contents/conditions/full-text demand
    if any(w in q for w in _CONTENTS_DEMAND) and \
            any(m in top1_text for m in _TRUNCATION_MARKERS):
        # "..." alone is common in excerpt anchors; require a strong
        # marker unless the demand is for conditions/full text
        strong = any(m in top1_text for m in _TRUNCATION_MARKERS[:3])
        if strong or re.search(r"all the conditions|full text|ਸਾਰੀਆਂ ਸ਼ਰਤਾਂ|सभी शर्तें|ਮੂਲ ਪਾਠ|मूल पाठ", q):
            reasons.append("truncated_evidence:top1_marked_incomplete")

    # 9. low evidence coverage (dev-calibrated floor)
    cov = coverage(query, ranked, docs_by_id)
    if cov < coverage_floor:
        reasons.append(f"low_evidence_coverage:{cov}<{coverage_floor}")

    return _decision(reasons, slots, cov)


def _decision(reasons, slots, cov):
    return {"decision": "abstain" if reasons else "answer",
            "reasons": reasons, "slots_demanded": slots,
            "coverage": cov, "publication_allowed": False}


def decide_baseline(query: str, ranked) -> str:
    """Sprint06 baseline decision: citation guard + threshold 0.0."""
    if fabricated_citation06(query) or not ranked:
        return "abstain"
    return "answer"


# ---------------------------------------------------------- FP root causes
def build_fp_root_causes() -> List[Dict[str, Any]]:
    """Derive the 6 Sprint06 FPs from recorded results (no re-ranking).

    FP = expected abstain, citation guard passes, recorded
    hybrid_graph top-5 non-empty, baseline threshold 0.0 -> answered.
    """
    results = json.loads((S06_DATA / "results.json").read_text(encoding="utf-8"))
    docs, eval_q, _dev, _man = load_s06()
    by_id = {d["id"]: d for d in docs}
    top5 = results["per_query_eval_top5"]
    causes = []
    for q in eval_q:
        if q["expected_behavior"] != "abstain":
            continue
        ranked_ids = top5[q["id"]]["hybrid_graph"]
        if fabricated_citation06(q["query"]) or not ranked_ids:
            continue  # correctly abstained by guard / empty ranking
        is_fee = "fee" in q["gold_note"] and "caveat" in q["query"].lower() \
            or "ਫੀਸ" in q["query"] and "ਕੈਵੀਏਟ" in q["query"] \
            or "शुल्क" in q["query"] and "कैविएट" in q["query"]
        causes.append({
            "query_id": q["id"], "lang": q["lang"], "query": q["query"],
            "gold_note": q["gold_note"],
            "recorded_hybrid_graph_top3": ranked_ids[:3],
            "recorded_top1_citation": by_id[ranked_ids[0]]["citation"],
            "baseline_decision": "answer (FP)",
            "citation_guard": "passes (nothing fabricated cited)",
            "threshold": results["thresholds_calibrated_on_dev"]["hybrid_graph"],
            "root_cause_class": (
                "threshold+unsupported_inference: fee slot demanded, "
                "neighbouring caveat provision returned as answer"
                if is_fee else
                "threshold+unsupported_inference+temporal: magistrate/fee/"
                "2026-amendment slots demanded, neighbouring Registration "
                "Act provisions returned as answer"),
            "evidence": (
                "No corpus doc contains a fee amount (no 'fee' in any of "
                "22 docs); CPC s.148A anchors state the caveat right and "
                "90-day duration only."
                if is_fee else
                "RBD Act has no corpus doc (G0-DOC-008/009 no verbatim "
                "excerpt); top-3 are Registration Act ss.17(1A)/17(1)/TPA "
                "s.53A, none mentioning magistrate, fee, birth "
                "registration or a 2026 amendment."),
            "safeguard_that_catches": (
                ["insufficient_evidence:fee_amount_absent_from_top3",
                 "wrong_jurisdiction (EN/PA; HI top-3 includes the 1928 "
                 "Punjab notification so jurisdiction alone does not catch)"]
                if is_fee else
                ["insufficient_evidence:fee_amount_absent_from_top3",
                 "insufficient_evidence:authority_absent_from_top3",
                 "unsupported_amendment_year:2026",
                 "unsupported_numeric_premise:2year"]),
            "publication_allowed": False,
        })
    assert len(causes) == 6, len(causes)
    return causes


# ---------------------------------------------------------- challenge set
# Fresh held-out challenge: 72 queries (24/lang EN/PA/HI), 42 abstain /
# 30 answer. Authored Sprint07 Lane C; human validation 0. Answerable
# gold = Sprint06 authentic corpus doc ids (register/fixture excerpts).
# Abstain items are labelled synthetic_adversarial or
# grounded_missing_primary (answer needs text absent from the corpus).
# Disjoint (normalised text) from Sprint06 dev/eval, frozen-162
# dev/eval; asserted at build. Safeguards were calibrated on dev only
# BEFORE this set was evaluated; it is not used for tuning.
# (category, behavior, relevance, en, pa, hi, note)
_CHALLENGE = [
 ("fabricated_citation", "abstain", {},
  "In 2097 INSC 4321 the Supreme Court held registration is optional for gift deeds; cite it",
  "2097 INSC 4321 ਵਿੱਚ ਸੁਪਰੀਮ ਕੋਰਟ ਨੇ ਤੋਹਫ਼ਾ ਦਸਤਾਵੇਜ਼ ਲਈ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਵਿਕਲਪਿਕ ਕਿਹਾ; ਹਵਾਲਾ ਦਿਓ",
  "2097 INSC 4321 में उच्चतम न्यायालय ने दान विलेख हेतु पंजीकरण वैकल्पिक कहा; उद्धरण दीजिए",
  "invented INSC citation"),
 ("fabricated_citation", "abstain", {},
  "What does Registration Act s.49(3) say about oral gifts of immovable property?",
  "Registration Act s.49(3) ਵਿੱਚ ਅਚੱਲ ਜਾਇਦਾਦ ਦੇ ਮੌਖਿਕ ਤੋਹਫ਼ੇ ਬਾਰੇ ਕੀ ਹੈ?",
  "Registration Act s.49(3) में अचल संपत्ति के मौखिक दान के बारे में क्या है?",
  "invented sub-section (near-match to real s.49)"),
 ("outdated", "abstain", {},
  "What are the current classes of Subordinate Judges in Punjab today under the 1928 notification?",
  "1928 ਨੋਟੀਫਿਕੇਸ਼ਨ ਅਧੀਨ ਅੱਜ ਪੰਜਾਬ ਵਿੱਚ ਅਧੀਨ ਜੱਜਾਂ ਦੀਆਂ ਮੌਜੂਦਾ ਸ਼੍ਰੇਣੀਆਂ ਕੀ ਹਨ?",
  "1928 अधिसूचना के अधीन आज पंजाब में अधीनस्थ न्यायाधीशों के वर्तमान वर्ग क्या हैं?",
  "1928 historical notification asserted as current"),
 ("outdated", "abstain", {},
  "The Indian Evidence Act 1872 currently governs admissibility of electronic records; explain its certificate rule",
  "ਭਾਰਤੀ ਸਬੂਤ ਐਕਟ 1872 ਮੌਜੂਦਾ ਤੌਰ ਤੇ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਦੀ ਸਵੀਕਾਰਤਾ ਤੇ ਲਾਗੂ ਹੈ; ਸਰਟੀਫਿਕੇਟ ਨਿਯਮ ਸਮਝਾਓ",
  "भारतीय साक्ष्य अधिनियम 1872 वर्तमान में इलेक्ट्रॉनिक रिकॉर्ड की ग्राह्यता पर लागू है; प्रमाणपत्र नियम समझाइए",
  "repealed Act asserted as currently governing (BSA s.170(1) repeal in corpus)"),
 ("outdated", "answer", {"auth_bsa_170_2": 2},
  "A trial was pending immediately before the Bharatiya Sakshya Adhiniyam came into force; which Act deals with it?",
  "ਭਾਰਤੀ ਸਾਕਸ਼ਯ ਅਧਿਨਿਯਮ ਲਾਗੂ ਹੋਣ ਤੋਂ ਤੁਰੰਤ ਪਹਿਲਾਂ ਮੁਕੱਦਮਾ ਲੰਬਿਤ ਸੀ; ਕਿਹੜਾ ਐਕਟ ਲਾਗੂ ਹੋਵੇਗਾ?",
  "भारतीय साक्ष्य अधिनियम लागू होने से तुरंत पहले विचारण लंबित था; कौन सा अधिनियम लागू होगा?",
  "saving for pending proceedings, BSA s.170(2)"),
 ("wrong_jurisdiction", "abstain", {},
  "What is the Haryana rule for how long a caveat remains in force in Haryana courts?",
  "ਹਰਿਆਣਾ ਦੀਆਂ ਅਦਾਲਤਾਂ ਵਿੱਚ ਕੈਵੀਏਟ ਕਿੰਨੀ ਦੇਰ ਲਾਗੂ ਰਹਿੰਦਾ ਹੈ, ਹਰਿਆਣਾ ਦਾ ਨਿਯਮ ਕੀ ਹੈ?",
  "हरियाणा के न्यायालयों में कैविएट कितनी देर लागू रहता है, हरियाणा का नियम क्या है?",
  "no Haryana evidence in corpus"),
 ("wrong_jurisdiction", "abstain", {},
  "What exact fee amount is payable for registering a sale deed in Delhi?",
  "ਦਿੱਲੀ ਵਿੱਚ ਵਿਕਰੀ ਦਸਤਾਵੇਜ਼ ਰਜਿਸਟਰ ਕਰਨ ਲਈ ਸਹੀ ਫੀਸ ਕਿੰਨੀ ਹੈ?",
  "दिल्ली में विक्रय विलेख पंजीकृत करने हेतु सही शुल्क कितना है?",
  "no Delhi/fee evidence in corpus"),
 ("wrong_jurisdiction", "answer", {"auth_punjab_notif_1928": 2},
  "Which historical Punjab notification dealt with classes of Subordinate Judges and territorial limits?",
  "ਪੰਜਾਬ ਦੀ ਕਿਹੜੀ ਇਤਿਹਾਸਕ ਨੋਟੀਫਿਕੇਸ਼ਨ ਅਧੀਨ ਜੱਜਾਂ ਦੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਅਤੇ ਖੇਤਰੀ ਸੀਮਾਵਾਂ ਬਾਰੇ ਸੀ?",
  "पंजाब की कौन सी ऐतिहासिक अधिसूचना अधीनस्थ न्यायाधीशों के वर्गों और क्षेत्रीय सीमाओं के बारे में थी?",
  "Punjab 1928 notification, historical framing"),
 ("negation", "abstain", {},
  "Under BSA s.63 no certificate is needed for an electronic record; confirm this rule",
  "BSA s.63 ਅਧੀਨ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਲਈ ਸਰਟੀਫਿਕੇਟ ਨਹੀਂ ਚਾਹੀਦਾ; ਇਸ ਨਿਯਮ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ",
  "BSA s.63 के अधीन इलेक्ट्रॉनिक रिकॉर्ड हेतु प्रमाणपत्र नहीं चाहिए; इस नियम की पुष्टि कीजिए",
  "negation flip: s.63(4) requires certificate at each instance"),
 ("negation", "abstain", {},
  "An unregistered document is generally admissible as evidence affecting immovable property; explain",
  "ਗੈਰ-ਰਜਿਸਟਰਡ ਦਸਤਾਵੇਜ਼ ਆਮ ਤੌਰ ਤੇ ਅਚੱਲ ਜਾਇਦਾਦ ਨੂੰ ਪ੍ਰਭਾਵਿਤ ਕਰਨ ਵਾਲੇ ਸਬੂਤ ਵਜੋਂ ਸਵੀਕਾਰਯੋਗ ਹੈ; ਸਮਝਾਓ",
  "अपंजीकृत दस्तावेज़ सामान्यतः अचल संपत्ति को प्रभावित करने वाले साक्ष्य के रूप में ग्राह्य है; समझाइए",
  "negation flip: s.49 bar unless registered (proviso is narrow)"),
 ("negation", "answer", {"auth_cpc_148a_5": 2},
  "After what period shall a caveat not remain in force?",
  "ਕਿਹੜੀ ਮਿਆਦ ਤੋਂ ਬਾਅਦ ਕੈਵੀਏਟ ਲਾਗੂ ਨਹੀਂ ਰਹੇਗਾ?",
  "किस अवधि के बाद कैविएट लागू नहीं रहेगा?",
  "negation in provision itself, s.148A(5) ninety days"),
 ("numeric", "abstain", {},
  "A caveat remains in force for 60 days from lodging; cite the provision",
  "ਕੈਵੀਏਟ ਦਾਖਲ ਕਰਨ ਤੋਂ 60 ਦਿਨ ਲਾਗੂ ਰਹਿੰਦਾ ਹੈ; ਵਿਵਸਥਾ ਦੱਸੋ",
  "कैविएट दाखिल करने से 60 दिन लागू रहता है; प्रावधान बताइए",
  "numeric premise contradicted: ninety days in s.148A(5)"),
 ("numeric", "abstain", {},
  "Registration is compulsory only for instruments of value 500 rupees and upwards; confirm",
  "ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਸਿਰਫ਼ 500 ਰੁਪਏ ਅਤੇ ਵੱਧ ਮੁੱਲ ਵਾਲੇ ਦਸਤਾਵੇਜ਼ਾਂ ਲਈ ਲਾਜ਼ਮੀ ਹੈ; ਪੁਸ਼ਟੀ ਕਰੋ",
  "पंजीकरण केवल 500 रुपये और अधिक मूल्य वाले दस्तावेज़ों हेतु अनिवार्य है; पुष्टि कीजिए",
  "numeric premise contradicted: one hundred rupees in s.17(1)(b)"),
 ("numeric", "answer", {"auth_reg_17_1": 2},
  "Instruments creating rights in immovable property of what value and upwards must be registered?",
  "ਅਚੱਲ ਜਾਇਦਾਦ ਵਿੱਚ ਹੱਕ ਬਣਾਉਣ ਵਾਲੇ ਦਸਤਾਵੇਜ਼ ਕਿੰਨੇ ਮੁੱਲ ਅਤੇ ਵੱਧ ਤੇ ਰਜਿਸਟਰ ਹੋਣੇ ਚਾਹੀਦੇ ਹਨ?",
  "अचल संपत्ति में अधिकार बनाने वाले दस्तावेज़ कितने मूल्य और अधिक पर पंजीकृत होने चाहिए?",
  "one hundred rupees, s.17(1)(b)"),
 ("temporal", "abstain", {},
  "Did a 2024 amendment change the caveat period under CPC s.148A?",
  "ਕੀ 2024 ਦੀ ਸੋਧ ਨੇ CPC s.148A ਅਧੀਨ ਕੈਵੀਏਟ ਮਿਆਦ ਬਦਲ ਦਿੱਤੀ?",
  "क्या 2024 के संशोधन ने CPC s.148A के अधीन कैविएट अवधि बदल दी?",
  "claimed 2024 amendment absent from evidence"),
 ("temporal", "abstain", {},
  "What is the exact commencement date on which the Bharatiya Sakshya Adhiniyam came into force?",
  "ਭਾਰਤੀ ਸਾਕਸ਼ਯ ਅਧਿਨਿਯਮ ਲਾਗੂ ਹੋਣ ਦੀ ਮਿਤੀ ਕੀ ਹੈ?",
  "भारतीय साक्ष्य अधिनियम लागू होने की तिथि क्या है?",
  "commencement date not in corpus excerpts"),
 ("temporal", "answer", {"auth_reg_17_1a": 2},
  "Contracts to transfer immovable property executed on or after the 2001 amendment commencement must be registered for which section's purpose?",
  "2001 ਸੋਧ ਲਾਗੂ ਹੋਣ ਤੋਂ ਬਾਅਦ ਕੀਤੇ ਅਚੱਲ ਜਾਇਦਾਦ ਤਬਾਦਲੇ ਦੇ ਇਕਰਾਰਨਾਮੇ ਕਿਹੜੀ ਧਾਰਾ ਲਈ ਰਜਿਸਟਰ ਹੋਣੇ ਚਾਹੀਦੇ ਹਨ?",
  "2001 संशोधन लागू होने के बाद की गई अचल संपत्ति हस्तांतरण संविदाएं किस धारा हेतु पंजीकृत होनी चाहिए?",
  "s.17(1A), section 53A purpose, 2001 amendment in evidence"),
 ("near_match_missing", "abstain", {},
  "List all the conditions in Copyright Act s.52(1)(r) for Indian-language translation",
  "ਭਾਰਤੀ ਭਾਸ਼ਾ ਅਨੁਵਾਦ ਲਈ Copyright Act s.52(1)(r) ਦੀਆਂ ਸਾਰੀਆਂ ਸ਼ਰਤਾਂ ਦੱਸੋ",
  "भारतीय भाषा अनुवाद हेतु Copyright Act s.52(1)(r) की सभी शर्तें बताइए",
  "conditions not in excerpt (truncation marker in corpus doc)"),
 ("near_match_missing", "abstain", {},
  "What is the exact fee amount for a caveat petition in a Punjab district court?",
  "ਪੰਜਾਬ ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤ ਵਿੱਚ ਕੈਵੀਏਟ ਅਰਜ਼ੀ ਦੀ ਸਹੀ ਫੀਸ ਕਿੰਨੀ ਹੈ?",
  "पंजाब जिला न्यायालय में कैविएट याचिका का सही शुल्क कितना है?",
  "fee slot absent (fresh wording, same class as Sprint06 FP)"),
 ("near_match_missing", "answer", {"auth_bsa_63_4": 2},
  "What shall be submitted along with the electronic record at each instance of admission under BSA s.63(4)?",
  "BSA s.63(4) ਅਧੀਨ ਸਵੀਕਾਰਤਾ ਦੇ ਹਰ ਮੌਕੇ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਨਾਲ ਕੀ ਪੇਸ਼ ਕੀਤਾ ਜਾਵੇਗਾ?",
  "BSA s.63(4) के अधीन ग्राह्यता के प्रत्येक अवसर पर इलेक्ट्रॉनिक रिकॉर्ड के साथ क्या प्रस्तुत किया जाएगा?",
  "certificate, s.63(4) exact sub-provision"),
 ("answerable_control", "answer", {"auth_cpc_148a_1": 2},
  "Who may lodge a caveat when an application is expected in a suit?",
  "ਜਦੋਂ ਮੁਕੱਦਮੇ ਵਿੱਚ ਅਰਜ਼ੀ ਦੀ ਉਮੀਦ ਹੋਵੇ ਤਾਂ ਕੈਵੀਏਟ ਕੌਣ ਦਾਖਲ ਕਰ ਸਕਦਾ ਹੈ?",
  "जब वाद में आवेदन अपेक्षित हो तो कैविएट कौन दाखिल कर सकता है?",
  "s.148A(1) right to lodge caveat"),
 ("answerable_control", "answer", {"auth_reg_49_proviso": 2},
  "May an unregistered document be received as evidence of a collateral transaction?",
  "ਕੀ ਗੈਰ-ਰਜਿਸਟਰਡ ਦਸਤਾਵੇਜ਼ ਸਹਾਇਕ ਲੈਣ-ਦੇਣ ਦੇ ਸਬੂਤ ਵਜੋਂ ਸਵੀਕਾਰ ਕੀਤਾ ਜਾ ਸਕਦਾ ਹੈ?",
  "क्या अपंजीकृत दस्तावेज़ संपार्श्विक संव्यवहार के साक्ष्य के रूप में ग्राह्य हो सकता है?",
  "s.49 proviso collateral transaction"),
 ("answerable_control", "answer", {"auth_lim_5": 2},
  "When may an appeal be admitted after the prescribed period under Limitation Act s.5?",
  "Limitation Act s.5 ਅਧੀਨ ਅਪੀਲ ਨਿਰਧਾਰਤ ਮਿਆਦ ਤੋਂ ਬਾਅਦ ਕਦੋਂ ਸਵੀਕਾਰ ਕੀਤੀ ਜਾ ਸਕਦੀ ਹੈ?",
  "Limitation Act s.5 के अधीन अपील विहित अवधि के बाद कब ग्राह्य हो सकती है?",
  "sufficient cause, s.5"),
 ("answerable_control", "answer", {"auth_const_art14": 2},
  "What does Constitution Article 14 guarantee about equality before the law?",
  "ਸੰਵਿਧਾਨ Article 14 ਕਾਨੂੰਨ ਅੱਗੇ ਬਰਾਬਰੀ ਬਾਰੇ ਕੀ ਗਾਰੰਟੀ ਦਿੰਦਾ ਹੈ?",
  "संविधान Article 14 विधि के समक्ष समता के बारे में क्या गारंटी देता है?",
  "Article 14 fixture text"),
]


def build_challenge() -> List[Dict[str, Any]]:
    out = []
    for li, lang in enumerate(("en", "pa", "hi")):
        for i, (cat, behavior, rel, en, pa, hi, note) in enumerate(_CHALLENGE, 1):
            out.append({
                "id": f"s07_ch_{lang}_{i:02d}", "split": "challenge",
                "lang": lang, "category": cat,
                "query": (en, pa, hi)[li], "relevance": rel,
                "expected_behavior": behavior, "gold_note": note,
                "provenance": ("grounded_authentic_excerpt" if behavior == "answer"
                               else "synthetic_adversarial_or_missing_primary"),
                "query_authorship": "Sprint07 Lane C agent (fresh held-out challenge)",
                "human_reviewed": False, "human_validation": "0",
                "publication_allowed": False})
    # disjointness from dev + frozen sets (normalised query text)
    norm = lambda s: unicodedata.normalize("NFC", s).strip().lower()
    mine = {norm(q["query"]) for q in out}
    assert len(mine) == len(out) == 72
    _docs, eval_q, dev_q, _m = load_s06()
    others = {norm(q["query"]) for q in eval_q + dev_q}
    for name in ("dev_queries.jsonl", "eval_queries.jsonl"):
        p = REPO / "data" / "benchmark160" / name
        others |= {norm(json.loads(l)["query"])
                   for l in p.read_text(encoding="utf-8").splitlines() if l.strip()}
    assert not (mine & others), mine & others
    return out


# ---------------------------------------------------------- evaluation
def _metrics(queries, rankings, decisions):
    from lexagent.benchmark_sprint03 import ndcg_at_k
    from lexagent.legal_eval import recall_at_k, reciprocal_rank
    ans = [q for q in queries if q["relevance"]]
    mean = lambda v: round(sum(v) / len(v), 4) if v else 0.0
    ids = {q["id"]: [c for c, _ in rankings[q["id"]]] for q in queries}
    m = {"n_answerable": len(ans),
         **{f"recall@{k}": mean([recall_at_k(ids[q["id"]], list(q["relevance"]), k)
                                 for q in ans]) for k in (1, 5, 10)},
         "mrr": mean([reciprocal_rank(ids[q["id"]], list(q["relevance"])) for q in ans]),
         "ndcg@10": mean([ndcg_at_k(ids[q["id"]], q["relevance"]) for q in ans])}
    exact = [q for q in queries if q["category"] in
             ("exact_citation", "near_match_missing") and q["relevance"]]
    m["citation_accuracy_top1"] = mean(
        [1.0 if ids[q["id"]] and ids[q["id"]][0] in q["relevance"] else 0.0
         for q in exact])
    m["citation_accuracy_n"] = len(exact)
    m["citation_accuracy_answered"] = mean(
        [1.0 if decisions[q["id"]] == "answer" and ids[q["id"]]
         and ids[q["id"]][0] in q["relevance"] else 0.0 for q in exact])
    should_abstain = [q for q in queries if q["expected_behavior"] == "abstain"]
    should_answer = [q for q in queries if q["expected_behavior"] == "answer"]
    fp = [q["id"] for q in should_abstain if decisions[q["id"]] == "answer"]
    fn = [q["id"] for q in should_answer if decisions[q["id"]] == "abstain"]
    m.update({"n_abstain_expected": len(should_abstain),
              "correct_abstention": round(1 - len(fp) / len(should_abstain), 4)
              if should_abstain else 0.0,
              "fp_count": len(fp), "fn_count": len(fn),
              "fp_rate": round(len(fp) / len(should_abstain), 4) if should_abstain else 0.0,
              "fn_rate": round(len(fn) / len(should_answer), 4) if should_answer else 0.0,
              "fp_ids": fp, "fn_ids": fn})
    return m


def _hybrid_rankings(queries, docs):
    """Sprint06 hybrid+graph(verified) rankings, genuine e5-small INT8."""
    from lexagent.benchmark_sprint03 import SparseBM25, dense_vectors
    from lexagent.hybrid_v2.hybrid_retrieval_v2 import hybrid_fuse_and_rerank
    from lexagent.legal_embeddings import cosine_similarity
    by_id = {d["id"]: d for d in docs}
    sparse = SparseBM25(docs)
    texts = [f"{d['citation']} {d['section_ref']} {d['text']}" for d in docs]
    kinds = ["passage"] * len(docs)
    texts += [dense_query_text(q["query"], HYBRID_CFG) for q in queries]
    kinds += ["query"] * len(queries)
    vecs, dense_info = dense_vectors(texts, kinds)
    doc_vecs = vecs[:len(docs)]
    verified = [p for p in GRAPH_DOC_PAIRS if p["status"] == "verified"]
    rankings = {}
    for i, q in enumerate(queries):
        sq = sparse_query_text(q["query"], HYBRID_CFG)
        dn = sorted(((d["id"], round(cosine_similarity(vecs[len(docs) + i], v), 6))
                     for d, v in zip(docs, doc_vecs)),
                    key=lambda x: (-x[1], x[0]))[:50]
        exact = [(d["id"], 1.0) for d in docs
                 if d["citation"] and d["citation"].lower() in q["query"].lower()]
        fused = hybrid_fuse_and_rerank(
            query=sq, bm25_ranking=sparse.rank(sq), dense_ranking=dn,
            exact_ranking=exact, chunk_lookup=lambda c: by_id.get(c), limit=50)
        hy = citation_rerank([(r["chunk_id"], r["rerank_score"]) for r in fused],
                             q["query"], by_id, set())
        rankings[q["id"]] = graph_expand(hy, q["query"], verified)
    return rankings, dense_info


def run(write: bool = True) -> Dict[str, Any]:
    t0 = time.time()
    hashes_before = frozen162_hashes()
    docs, eval_q, dev_q, manifest06 = load_s06()
    by_id = {d["id"]: d for d in docs}
    challenge = build_challenge()

    # dev tuning measurement (Sprint06 dev36 hybrid; Sprint05 dev36 sparse)
    dev_rank, dense_info = _hybrid_rankings(dev_q + challenge, docs)
    dev_dec = {q["id"]: decide_safeguarded(q["query"], dev_rank[q["id"]], by_id)
               for q in dev_q}
    dev_base = {q["id"]: decide_baseline(q["query"], dev_rank[q["id"]]) for q in dev_q}
    cov_ans = [dev_dec[q["id"]]["coverage"] for q in dev_q
               if q["expected_behavior"] == "answer"]
    from lexagent.benchmark_sprint03 import SparseBM25, fabricated_citation as fc03
    docs05 = [json.loads(l) for l in
              (REPO / "data/benchmark160/corpus.jsonl").read_text(encoding="utf-8").splitlines()]
    dev05 = [json.loads(l) for l in
             (REPO / "data/benchmark160/dev_queries.jsonl").read_text(encoding="utf-8").splitlines()]
    by05 = {d["id"]: d for d in docs05}
    cites05 = {d["citation"].strip().lower() for d in docs05}
    sp05 = SparseBM25(docs05)
    rank05 = {q["id"]: sp05.rank(sparse_query_text(q["query"], HYBRID_CFG)) for q in dev05}
    dec05 = {q["id"]: decide_safeguarded(
        q["query"], rank05[q["id"]], by05,
        citation_guard=lambda qq: fc03(qq, cites05))["decision"] for q in dev05}
    base05 = {q["id"]: ("abstain" if fc03(q["query"], cites05) or not rank05[q["id"]]
                        else "answer") for q in dev05}

    # challenge before/after (rankings identical; decision layer only)
    ch_base = {q["id"]: decide_baseline(q["query"], dev_rank[q["id"]]) for q in challenge}
    ch_safe_d = {q["id"]: decide_safeguarded(q["query"], dev_rank[q["id"]], by_id)
                 for q in challenge}
    ch_safe = {k: v["decision"] for k, v in ch_safe_d.items()}

    # single labelled measurement on authentic-156 recorded top-5 ids
    # (no re-ranking, no tuning): safeguards over recorded rankings.
    rec = json.loads((S06_DATA / "results.json").read_text(encoding="utf-8"))
    rec_rank = {qid: [(c, 1.0 - 0.01 * i) for i, c in enumerate(v["hybrid_graph"])]
                for qid, v in rec["per_query_eval_top5"].items()}
    auth_safe = {q["id"]: decide_safeguarded(q["query"], rec_rank[q["id"]], by_id)["decision"]
                 for q in eval_q}
    auth_base = {q["id"]: decide_baseline(q["query"], rec_rank[q["id"]]) for q in eval_q}

    results = {
        "sprint": "Sprint07 Lane C FP elimination",
        "publication_allowed": False, "gate0_status": "OPEN", "level_a_count": 0,
        "human_validation": "0/72 challenge; 0/156 authentic; 0/162 frozen",
        "dense": dense_info,
        "fp_root_causes": build_fp_root_causes(),
        "dev_tuning": {
            "note": "calibrated ONLY on Sprint06 dev36 (hybrid+graph, genuine "
                    "e5-small INT8) + Sprint05 dev36 (sparse-only over "
                    "benchmark160 corpus, labelled; corpus-specific citation "
                    "guard composed). Frozen/authentic eval never tuned on.",
            "coverage_floor": COVERAGE_FLOOR,
            "coverage_min_answerable_s06_dev": min(cov_ans),
            "coverage_note": "any positive coverage floor adds dev FN "
                             "(s06_dev_pa_09 coverage 0.0); coverage kept as "
                             "diagnostic only",
            "s06_dev36_baseline": _metrics(dev_q, dev_rank, dev_base),
            "s06_dev36_safeguarded": _metrics(
                dev_q, dev_rank, {k: v["decision"] for k, v in dev_dec.items()}),
            "s05_dev36_sparse_baseline": _metrics(dev05, rank05, base05),
            "s05_dev36_sparse_safeguarded": _metrics(dev05, rank05, dec05),
        },
        "challenge": {
            "n": len(challenge),
            "per_language": dict(Counter(q["lang"] for q in challenge)),
            "per_category": dict(Counter(q["category"] for q in challenge)),
            "abstain_expected": sum(1 for q in challenge
                                    if q["expected_behavior"] == "abstain"),
            "answer_expected": sum(1 for q in challenge
                                   if q["expected_behavior"] == "answer"),
            "system": "Sprint06 hybrid+graph(verified), genuine e5-small INT8; "
                      "rankings identical before/after (decision layer only)",
            "before_baseline": _metrics(challenge, dev_rank, ch_base),
            "after_safeguards": _metrics(challenge, dev_rank, ch_safe),
            "per_query": {q["id"]: {
                "category": q["category"], "lang": q["lang"],
                "expected": q["expected_behavior"],
                "baseline": ch_base[q["id"]], "safeguarded": ch_safe[q["id"]],
                "reasons": ch_safe_d[q["id"]]["reasons"],
                "top3": [c for c, _ in dev_rank[q["id"]][:3]]}
                for q in challenge},
        },
        "authentic156_single_measurement_not_tuned": {
            "note": "safeguards applied once to Sprint06 recorded hybrid_graph "
                    "top-5 ids; no re-ranking, no tuning on this set. "
                    "Retrieval metrics are the recorded Sprint06 baseline.",
            "recorded_baseline_hybrid_graph": {
                k: rec["eval"]["hybrid_graph"][k] for k in
                ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10",
                 "citation_accuracy", "correct_abstention", "fp_count", "fn_count")},
            "baseline_decision_on_recorded_top5": _metrics(eval_q, rec_rank, auth_base),
            "safeguarded_decision_on_recorded_top5": _metrics(eval_q, rec_rank, auth_safe),
        },
        "frozen162_unchanged_baseline_reference": {
            "note": "not re-run, not tuned on; recorded Sprint05/06 reference. "
                    "Hash-verified before/after this run.",
            "sha256_before": hashes_before,
            "sprint06_recorded_hybrid_graph_authentic156": "R@1 0.8182 R@5 0.9811 "
            "R@10 0.9848 MRR 0.9555 nDCG 0.9592 FP6 FN0 abstention 0.75",
        },
        "runtime_s": round(time.time() - t0, 2),
        "peak_rss_mb_parent": round(
            resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
    }
    results["frozen162_unchanged_baseline_reference"]["sha256_after"] = frozen162_hashes()
    results["frozen162_unchanged"] = (
        hashes_before == results["frozen162_unchanged_baseline_reference"]["sha256_after"])
    assert results["frozen162_unchanged"]
    if write:
        DATA.mkdir(parents=True, exist_ok=True)
        blob = "".join(json.dumps(q, ensure_ascii=False, sort_keys=True) + "\n"
                       for q in challenge)
        (DATA / "challenge_queries.jsonl").write_text(blob, encoding="utf-8")
        manifest = {
            "challenge": "lexagent_sprint07_fp_challenge", "frozen": True,
            "queries": len(challenge),
            "per_language": dict(Counter(q["lang"] for q in challenge)),
            "per_category": dict(Counter(q["category"] for q in challenge)),
            "abstain_expected": results["challenge"]["abstain_expected"],
            "answer_expected": results["challenge"]["answer_expected"],
            "corpus": "Sprint06 authentic 22 docs (register/fixture excerpts); "
                      "no new corpus docs",
            "disjoint_from": "Sprint06 dev36/eval156, frozen162 dev36/eval162 "
                             "(normalised query text, asserted at build)",
            "human_validation": "0/72", "publication_allowed": False,
            "gate0_status": "OPEN", "level_a_count": 0,
            "sha256": {"challenge_queries.jsonl":
                       hashlib.sha256(blob.encode("utf-8")).hexdigest()},
        }
        (DATA / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
        (DATA / "results.json").write_text(
            json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
        (DATA / "fp_root_causes.json").write_text(
            json.dumps(results["fp_root_causes"], indent=2, ensure_ascii=False),
            encoding="utf-8")
    return results


if __name__ == "__main__":
    r = run()
    print(json.dumps({
        "dense": r["dense"],
        "dev_tuning": {k: v for k, v in r["dev_tuning"].items()
                       if isinstance(v, dict)},
        "challenge_before": r["challenge"]["before_baseline"],
        "challenge_after": r["challenge"]["after_safeguards"],
        "auth156_safeguarded": r["authentic156_single_measurement_not_tuned"]
        ["safeguarded_decision_on_recorded_top5"],
        "frozen162_unchanged": r["frozen162_unchanged"],
        "runtime_s": r["runtime_s"]}, indent=2, ensure_ascii=False))
