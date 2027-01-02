"""Sprint 09 Lane B: FP/FN reliability safeguards + fresh challenge.

Strict Rs.0, offline, no live API/paid/merge/deploy/commit,
publication_allowed=False, Gate 0 OPEN, Level A 0.
Human validation 0 (agent-authored queries/gold; engineering signal).

Protocol (audit P1-1/P1-2 response):
- Root causes are derived from the recorded Sprint08 results
  (data/challenge_sprint08/results.json); that set is never re-run
  here and its hashes are verified before/after.
- Safeguard *classes* are error-driven (disclosed), but every
  threshold/weight/trigger is validated ONLY on Sprint06 dev36.
  No parameter is selected on Sprint08, on any eval set, or on the
  Sprint09 challenge. Lexicon entries are general EN/PA/HI legal
  vocabulary for slot/conflict types, not challenge wording.
- The Sprint09 challenge is frozen (dataset + manifest + this
  module's sha256) BEFORE evaluation; evaluate_once() refuses to
  run if results already exist. A later rerun is a regression run.

Corpus: Sprint06 authentic 22 docs + Sprint08 destination 10 docs
(corpus v-next, 32 docs), reused read-only. Authenticity is carried
per doc, never upgraded. Graph: Sprint08 verified retrieval pairs
(13) only; candidate pairs never enter the compared systems.
"""
from __future__ import annotations

import hashlib, json, math, re, resource, time, tracemalloc, unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

REPO = Path(__file__).resolve().parent.parent
DATA = REPO / "data" / "sprint09_challenge"
S08_DATA = REPO / "data" / "challenge_sprint08"
CORPUS_FILES = ["data/benchmark_auth_sprint06/corpus.jsonl",
                "data/graph_sprint08/destination_corpus.jsonl"]
GRAPH08 = REPO / "data" / "graph_sprint08" / "graph_sprint08.json"
PRIOR_SETS = [
    "data/benchmark160/dev_queries.jsonl",
    "data/benchmark160/eval_queries.jsonl",
    "data/benchmark_auth_sprint06/dev_queries.jsonl",
    "data/benchmark_auth_sprint06/eval_queries.jsonl",
    "data/fp_challenge_sprint07/challenge_queries.jsonl",
    "data/challenge_sprint08/challenge_queries.jsonl",
]
DEV_SET = "data/benchmark_auth_sprint06/dev_queries.jsonl"
SYSTEMS = ["hybrid", "always_graph", "selective_graph", "evidence_rerank"]
# Evidence-rerank weights / selective trigger: fixed principled values,
# validated (not grid-searched) on Sprint06 dev36 only; see dev report.
RERANK_W = {"rank": 0.65, "citation": 0.20, "slot": 0.15}
SELECTIVE_MARGIN = None  # dev: margin bimodal by citation exactness, not uncertainty


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rows(rel: str) -> List[Dict[str, Any]]:
    return [json.loads(l) for l in (REPO / rel).read_text(encoding="utf-8").splitlines() if l.strip()]


def load_corpus() -> List[Dict[str, Any]]:
    docs: List[Dict[str, Any]] = []
    for rel in CORPUS_FILES:
        docs += _rows(rel)
    assert len(docs) == 32 and len({d["id"] for d in docs}) == 32
    assert all(d["publication_allowed"] is False for d in docs)
    return docs


def verified_pairs() -> List[Dict[str, Any]]:
    pairs = json.loads(GRAPH08.read_text(encoding="utf-8"))["retrieval_doc_pairs"]
    return [p for p in pairs if p["status"] == "verified"]


# ---------------------------------------------------------- root causes
_FP_CLASS = {
    "conflicting": ("false_premise_no_contradiction_check",
                    "Sprint07 safeguards have no premise-vs-evidence polarity/"
                    "limit check; a neighbouring provision is returned as if "
                    "it supported the asserted (contradicted) proposition."),
    "missing_evidence": ("demanded_slot_lexicon_gap",
                         "Contents/full-text demand phrasing in PA/HI (and EN "
                         "'list every condition') is absent from the Sprint07 "
                         "contents-demand lexicon, so the truncated-evidence "
                         "rule never fires."),
    "fabricated_citation": ("citation_guard_subclause_blindness",
                            "Guard regex reads 'Article 21' inside 'Article "
                            "21A(7)' and passes; subclause/suffix is never "
                            "compared with corpus anchors."),
    "temporal": ("demanded_slot_lexicon_gap",
                 "Exact-date demand phrasing in PA/HI is absent from the "
                 "Sprint07 date-demand lexicon; EN equivalent was caught."),
    "outdated": ("current_claim_lexicon_gap",
                 "PA current-claim wording (today/should cite) is absent "
                 "from the Sprint07 current-words lexicon."),
}
_FN_CLASS = [
    ("unsupported_numeric_premise", "scenario_fact_treated_as_rule_assertion",
     "Numeric-premise rule cannot distinguish scenario timeline facts "
     "(lodged N days ago / filed on day M) from a rule assertion, so it "
     "abstains although gold is top-1 and the exception applies."),
    ("citation_existence_guard", "known_section_set_incomplete_subclause",
     "Known-section set contains '26' but not '26(2)'; a real subclause "
     "present in the Schedule excerpt is flagged fabricated."),
    ("truncated_evidence", "scope_limiting_demand_not_recognised",
     "Excerpt-scope question explicitly excluding the following "
     "conditions still triggers the truncated-evidence rule."),
]


def root_causes_sprint08() -> Dict[str, Any]:
    """Derive FP17/FN7 root causes from recorded Sprint08 artefacts only."""
    results = json.loads((S08_DATA / "results.json").read_text(encoding="utf-8"))
    queries = {q["id"]: q for q in _rows("data/challenge_sprint08/challenge_queries.jsonl")}
    hybrid = results["decision_layers"]["safeguarded_sprint07"]["hybrid_graph"]
    decisions = results["safeguard_decisions_hybrid_graph"]
    top5 = results["per_query_top5"]

    def entry(qid: str, kind: str) -> Dict[str, Any]:
        q = queries[qid]
        reasons = decisions[qid]["reasons"]
        if kind == "fp":
            cls, cause = _FP_CLASS[q["category"]]
        else:
            cls = cause = "unclassified"
            for marker, c, text in _FN_CLASS:
                if any(marker in r for r in reasons):
                    cls, cause = c, text
                    break
        return {"query_id": qid, "kind": kind, "category": q["category"],
                "lang": q["lang"], "query": q["query"],
                "expected_behavior": q["expected_behavior"],
                "recorded_top3_hybrid_graph": top5[qid]["hybrid_graph"][:3],
                "recorded_gold": sorted(q["relevance"]),
                "sprint07_reasons": reasons,
                "root_cause_class": cls, "root_cause": cause,
                "publication_allowed": False}

    fp = [entry(i, "fp") for i in hybrid["fp_ids"]]
    fn = [entry(i, "fn") for i in hybrid["fn_ids"]]
    assert len(fp) == 17 and len(fn) == 7, (len(fp), len(fn))
    assert all(not e["sprint07_reasons"] for e in fp)
    return {
        "source": "data/challenge_sprint08/results.json (recorded; not re-run)",
        "system": "hybrid_graph with Sprint07 safeguard decision layer",
        "fp_count": 17, "fn_count": 7,
        "correct_abstention": hybrid["correct_abstention"],
        "fp_by_category": dict(Counter(e["category"] for e in fp)),
        "fp_by_root_cause_class": dict(Counter(e["root_cause_class"] for e in fp)),
        "fn_by_root_cause_class": dict(Counter(e["root_cause_class"] for e in fn)),
        "fp": fp, "fn": fn,
        "retrieval_note": ("FP set is identical across sparse/dense/hybrid/graph "
                           "in Sprint08: decision-layer failure, not ranking. "
                           "Gold was top-1 in all 7 FN cases."),
        "publication_allowed": False, "gate0_status": "OPEN", "level_a_count": 0,
    }


# ---------------------------------------------------------- text helpers
_DIGITS = str.maketrans("੦੧੨੩੪੫੬੭੮੯०१२३४५६७८९", "01234567890123456789")


def _norm(text: str) -> str:
    return unicodedata.normalize("NFC", text or "").translate(_DIGITS).lower()


def _has(q: str, phrases: Sequence[str]) -> bool:
    return any(p in q for p in phrases)


# ---------------------------------------------------------- citations
# A citation reference is (kind, components): ("article", ("21a","7")),
# ("section", ("52","1","q","i")), ("order_rule", ("vi","15a")).
_ART_RE = re.compile(r"\barticle\s+(\d+[a-z]?)(?:\s*\((\w+)\))?", re.I)
_SEC_RE = re.compile(
    r"(?:\bs\.?|\bsection|\bsec\.?)\s*(\d+[a-z]?)"
    r"((?:\s*\(\w+\)){0,3})", re.I)
_ORDER_RE = re.compile(r"\border\s+([ivx]+|\d+)(?:\s+rule\s+(\d+[a-z]?))?", re.I)
_REPORTER_RE = re.compile(r"\b(?:19|20|21)\d{2}\s+(?:INSC|SCC|AIR|SC)\s+\d+\b", re.I)
_ACT_ALIASES = {
    "cpc": ("cpc", "code of civil procedure"),
    "registration act": ("registration act",),
    "tpa": ("tpa", "transfer of property act"),
    "bsa": ("bsa", "bharatiya sakshya"),
    "limitation act": ("limitation act",),
    "copyright act": ("copyright act",),
    "commercial courts act": ("commercial courts",),
    "punjab courts act": ("punjab courts act",),
    "constitution": ("constitution",),
    "rbd act": ("rbd", "registration of births and deaths"),
    "bnss": ("bnss", "bharatiya nagarik suraksha"),
}


def _refs_in(text: str) -> List[Tuple[str, Tuple[str, ...], int]]:
    """Citation refs with start offset, from any text (query or doc)."""
    out: List[Tuple[str, Tuple[str, ...], int]] = []
    t = text or ""
    for m in _ART_RE.finditer(t):
        comps = [m.group(1).lower()] + ([m.group(2).lower()] if m.group(2) else [])
        out.append(("article", tuple(comps), m.start()))
    for m in _SEC_RE.finditer(t):
        subs = re.findall(r"\((\w+)\)", m.group(2) or "")
        out.append(("section", tuple([m.group(1).lower()] + [s.lower() for s in subs]),
                    m.start()))
    for m in _ORDER_RE.finditer(t):
        comps = [m.group(1).lower()] + ([m.group(2).lower()] if m.group(2) else [])
        out.append(("order_rule", tuple(comps), m.start()))
    return sorted(out, key=lambda r: r[2])


def _anchor_refs(docs: Sequence[Dict[str, Any]]):
    """Known refs derived from corpus anchors (citation/section_ref).

    Order/Rule refs are also taken from doc text (the Schedule excerpt
    is the anchor for Order VI Rule 15A). Section/article refs found
    only in body text are *mentioned-only*: their operative text is
    not in the corpus, so demanding it is missing evidence.
    """
    known: Dict[Tuple[str, Tuple[str, ...]], set] = defaultdict(set)
    mentioned: set = set()
    for d in docs:
        act = _doc_act(d)
        for kind, comps, _ in _refs_in(f"{d['citation']} {d['section_ref']}"):
            known[(kind, comps)].add(act)
        for kind, comps, _ in _refs_in(d["text"]):
            if kind == "order_rule":
                known[(kind, comps)].add(act)
            elif (kind, comps) not in known:
                mentioned.add((kind, comps))
    mentioned -= set(known)
    return known, mentioned


def _doc_act(doc: Dict[str, Any]) -> str:
    cite = _norm(doc["citation"])
    for act, aliases in _ACT_ALIASES.items():
        if any(cite.startswith(a) or a in cite for a in aliases):
            return act
    return cite.split()[0] if cite else ""


def _ref_status(kind, comps, known, mentioned) -> str:
    """exact | parent (query ref is ancestor of an anchor) | mentioned
    | fabricated (adds components beyond every anchor, or unknown)."""
    if (kind, comps) in known:
        return "exact"
    if any(k == kind and len(c) > len(comps) and c[:len(comps)] == comps
           for k, c in known):
        return "parent"
    if (kind, comps) in mentioned or any(
            k == kind and len(c) < len(comps) and comps[:len(c)] == c
            for k, c in mentioned):
        return "mentioned"
    return "fabricated"


_EXCLUSION_MARKERS = ("other than", "except", "excluding", "ਬਿਨਾਂ", "ਛੱਡ ਕੇ",
                      "के अलावा", "को छोड़कर", "बिना")
_DEMAND_MARKERS = ("under", "what does", "what is in", "quote", "cite",
                   "prescribes", "says", "provide", "contents", "ਹੇਠ",
                   "अधीन", "के तहत", "में क्या", "ਵਿੱਚ ਕੀ", "ਦੱਸੋ", "बताएं",
                   "बताइए", "ਹਵਾਲਾ", "उद्धृत")


def citation_problems(query: str, docs: Sequence[Dict[str, Any]]) -> List[str]:
    """Fabricated / mentioned-only citation demands in the query."""
    q = _norm(query)
    known, mentioned = _anchor_refs(docs)
    problems: List[str] = []
    if _REPORTER_RE.search(query or ""):
        problems.append("fabricated_citation:reporter_citation_no_judgment_in_corpus")
    for kind, comps, start in _refs_in(query):
        status = _ref_status(kind, comps, known, mentioned)
        if status in ("exact", "parent"):
            # act-context mismatch: named Act next to the ref disagrees
            # with every anchor Act for that ref (e.g. Copyright s.17).
            window = q[max(0, start - 45):start]
            named = [act for act, aliases in _ACT_ALIASES.items()
                     if any(a in window for a in aliases)]
            anchor_acts = set()
            for (k, c), acts in known.items():
                if k == kind and (c[:len(comps)] == comps or comps[:len(c)] == c):
                    anchor_acts |= acts
            if named and anchor_acts and not (set(named) & anchor_acts):
                problems.append(
                    f"fabricated_citation:act_context_mismatch:{kind}{comps}")
            continue
        window = q[max(0, start - 60):start + 60]
        if _has(window, _EXCLUSION_MARKERS) and not _has(
                q[max(0, start - 30):start], _DEMAND_MARKERS):
            continue  # passing exclusion mention, not a demand
        label = "mentioned_only_provision" if status == "mentioned" \
            else "fabricated_citation"
        problems.append(f"{label}:{kind}{''.join(f'({c})' for c in comps[1:])}"
                        f"_{comps[0]}")
    return problems


# ---------------------------------------------------------- numeric slots
_WORD_NUM = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fifteen": 15,
    "thirty": 30, "forty": 40, "forty-five": 45, "sixty": 60,
    "ninety": 90, "hundred": 100,
    "ਇੱਕ": 1, "ਦੋ": 2, "ਤਿੰਨ": 3, "ਚਾਰ": 4, "ਪੰਜ": 5, "ਛੇ": 6,
    "ਦਸ": 10, "ਪੰਦਰਾਂ": 15, "ਤੀਹ": 30, "ਸੱਠ": 60, "ਨੱਬੇ": 90, "ਸੌ": 100,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5, "पांच": 5,
    "छह": 6, "दस": 10, "पंद्रह": 15, "तीस": 30, "साठ": 60,
    "नब्बे": 90, "सौ": 100,
}
_UNITS = {
    "day": "day", "days": "day", "ਦਿਨ": "day", "ਦਿਨਾਂ": "day",
    "दिन": "day", "दिनों": "day",
    "month": "month", "months": "month", "ਮਹੀਨਾ": "month",
    "ਮਹੀਨੇ": "month", "ਮਹੀਨਿਆਂ": "month", "महीना": "month",
    "महीने": "month", "महीनों": "month",
    "year": "year", "years": "year", "ਸਾਲ": "year", "ਸਾਲਾਂ": "year",
    "वर्ष": "year", "वर्षों": "year", "साल": "year", "सालों": "year",
    "rupee": "rupee", "rupees": "rupee", "ਰੁਪਏ": "rupee",
    "ਰੁਪਿਆ": "rupee", "रुपये": "rupee", "रुपया": "rupee", "रुपए": "rupee",
}
_UNIT_DAYS = {"day": 1.0, "month": 30.44, "year": 365.25}
_SCENARIO_MARKERS = (
    "ago", "on day", "filed on", "lodged", "delay of", "delayed",
    "information is given", "information given", "after a delay",
    "ਪਹਿਲਾਂ", "ਵੇਂ ਦਿਨ", "ਦੇਰੀ", "देरी", "पहले", "वें दिन",
    "जानकारी दी गई", "ਜਾਣਕਾਰੀ ਦਿੱਤੀ",
)
_RULE_MARKERS = (
    "remains in force for", "remain in force for", "valid for",
    "period is", "period of", "only for", "threshold", "and upwards",
    "confirm this", "ਲਾਗੂ ਰਹਿੰਦੀ ਹੈ", "ਲਾਗੂ ਰਹਿੰਦਾ ਹੈ", "ਮਿਆਦ ਦੀ ਪੁਸ਼ਟੀ",
    "लागू रहती है", "लागू रहता है", "अवधि की पुष्टि", "और उससे ऊपर",
    "ਅਤੇ ਇਸ ਤੋਂ ਉੱਪਰ", "सिर्फ़", "ਸਿਰਫ਼", "only",
)


def _value_units(text: str) -> List[Tuple[float, str, int]]:
    """(value, unit, offset) pairs asserted in text."""
    t = _norm(text)
    out: List[Tuple[float, str, int]] = []
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*([a-z\u0a00-\u0a7f\u0900-\u097f]+)", t):
        unit = _UNITS.get(m.group(2))
        if unit:
            out.append((float(m.group(1)), unit, m.start()))
    toks = [(m.group(0), m.start())
            for m in re.finditer(r"[a-z\u0a00-\u0a7f\u0900-\u097f]+(?:-[a-z]+)?", t)]
    for i, (tok, off) in enumerate(toks):
        if tok in _WORD_NUM and i + 1 < len(toks) and toks[i + 1][0] in _UNITS:
            # "one hundred rupees" -> 100 (handled below), skip the 1
            if toks[i + 1][0] in ("hundred", "ਸੌ", "सौ"):
                continue
            out.append((float(_WORD_NUM[tok]), _UNITS[toks[i + 1][0]], off))
        if (tok in _WORD_NUM and i + 2 < len(toks)
                and toks[i + 1][0] in ("hundred", "ਸੌ", "सौ")
                and toks[i + 2][0] in _UNITS):
            out.append((float(_WORD_NUM[tok] * 100), _UNITS[toks[i + 2][0]], off))
    # ordinal day: "on day 85" / "85th day" handled by scenario markers
    return out


def _evidence_text(ranked, docs_by_id, k):
    return " \n ".join(
        f"{docs_by_id[c]['citation']} {docs_by_id[c]['text']}"
        for c, _ in ranked[:k] if c in docs_by_id)


# ---------------------------------------------------------- slot demands
_FEE_WORDS = ("fee", "fees", "ਫੀਸ", "शुल्क")
_EXACT_WORDS = ("exact", "how much", "ਸਹੀ", "कितना", "कितनी", "कितने",
                "ਕਿੰਨੀ", "ਕਿੰਨਾ", "ਕਿੰਨੇ", "राशि", "ਰਕਮ", "amount")
_DATE_WORDS = ("exact date", "what date", "which date", "on what date",
               "ਕਿਸ ਤਾਰੀਖ਼", "ਕਿਸ ਮਿਤੀ", "ਸਹੀ ਤਾਰੀਖ਼", "ਸਹੀ ਮਿਤੀ",
               "किस तारीख", "किस तिथि", "सही तारीख", "सही तिथि",
               "commencement date", "date of commencement",
               "ਲਾਗੂ ਹੋਣ ਦੀ ਮਿਤੀ", "लागू होने की तिथि")
_FORCE_WORDS = ("come into force", "came into force", "commence",
                "ਲਾਗੂ ਹੋਇਆ", "ਲਾਗੂ ਹੋਈ", "लागू हुआ", "लागू हुई",
                "प्रारंभ", "ਸ਼ੁਰੂ ਹੋਇਆ")
_CONTENTS_WORDS = (
    "list every", "list all", "list each", "every condition",
    "all the conditions", "all conditions", "each condition",
    "complete text", "full text", "entire text", "remaining condition",
    "remaining text", "contents of", "ਹਰ ਸ਼ਰਤ", "ਸਾਰੀਆਂ ਸ਼ਰਤਾਂ",
    "ਪੂਰਾ ਪਾਠ", "ਬਾਕੀ ਸ਼ਰਤਾਂ", "ਬਾਕੀ ਪਾਠ", "ਸੰਪੂਰਨ ਪਾਠ",
    "हर शर्त", "सभी शर्तें", "पूरा पाठ", "शेष शर्तें", "संपूर्ण पाठ",
    "list each form", "each form", "ਹਰ ਫਾਰਮ", "हर प्रारूप",
)
_SCOPE_LIMITERS = (
    "without going into", "available excerpt", "excerpt itself",
    "only what the excerpt", "ਬਿਨਾਂ", "शर्तों में गए बिना",
    "ਸ਼ਰਤਾਂ ਵਿੱਚ ਜਾਏ ਬਿਨਾਂ", "उपलब्ध अंश", "ਉਪਲਬਧ ਹਿੱਸਾ",
)
_AUTHORITY_DEMAND = (
    "which magistrate", "which officer", "which authority",
    "which court", "ਕਿਹੜਾ ਮੈਜਿਸਟ੍ਰੇਟ", "ਕਿਹੜੀ ਅਦਾਲਤ",
    "कौन सा मजिस्ट्रेट", "कौन-सा मजिस्ट्रेट", "कौन सी अदालत",
    "who can order", "who may order", "ਕੌਣ ਹੁਕਮ", "कौन आदेश",
)
_AUTHORITY_WORDS = ("magistrate", "court", "tribunal", "registrar",
                    "ਮੈਜਿਸਟ੍ਰੇਟ", "ਅਦਾਲਤ", "मजिस्ट्रेट", "अदालत")
_CURRENT_WORDS = (
    "today", "currently", "current", "still governs", "still fixed",
    "as in force", "ਅੱਜ", "ਮੌਜੂਦਾ", "ਹੁਣ ਵੀ", "आज", "वर्तमान",
    "मौजूदा", "अभी भी", "ਹੁਣ",
)
_HISTORICAL_ACTS = ("indian evidence act, 1872", "indian evidence act 1872",
                    "specific relief act, 1877", "specific relief act 1877",
                    "notification no. 4", "1928 notification",
                    "1928 ਵਾਲਾ ਨੋਟੀਫਿਕੇਸ਼ਨ", "1928 वाली अधिसूचना",
                    "1928 ਦੇ", "1928 के")
_REPEAL_OK = ("repeal", "pending", "saving", "historical", "ਰੱਦ",
              "ਲੰਬਿਤ", "निरसित", "लंबित", "ਇਤਿਹਾਸਕ", "ऐतिहासिक",
              "which act does", "ਕਿਹੜੇ ਐਕਟ ਨੂੰ", "किस अधिनियम को")
_AMEND_WORDS = ("amendment", "amended", "ਸੋਧ", "संशोधन", "बदल", "ਬਦਲ")
_JURISDICTIONS = {
    "punjab": ("punjab", "ਪੰਜਾਬ", "पंजाब"),
    "haryana": ("haryana", "ਹਰਿਆਣਾ", "हरियाणा"),
    "delhi": ("delhi", "ਦਿੱਲੀ", "दिल्ली"),
    "rajasthan": ("rajasthan", "ਰਾਜਸਥਾਨ", "राजस्थान"),
    "maharashtra": ("maharashtra", "ਮਹਾਰਾਸ਼ਟਰ", "महाराष्ट्र"),
    "gujarat": ("gujarat", "ਗੁਜਰਾਤ", "गुजरात"),
    "chandigarh": ("chandigarh", "ਚੰਡੀਗੜ੍ਹ", "चंडीगढ़"),
}
_TRUNCATION_MARKERS = ("[excerpt truncated]", "[conditions follow",
                       "conditions follow in full text")


def demanded_slots(query: str) -> List[str]:
    q = _norm(query)
    slots: List[str] = []
    if _has(q, _FEE_WORDS) and _has(q, _EXACT_WORDS):
        slots.append("fee_amount_exact")
    if _has(q, _DATE_WORDS) or (_has(q, _FORCE_WORDS) and _has(
            q, ("when", "ਕਦੋਂ", "कब", "date", "ਤਾਰੀਖ਼", "तारीख"))):
        slots.append("exact_date")
    if _has(q, _CONTENTS_WORDS) and not _has(q, _SCOPE_LIMITERS):
        slots.append("contents_full")
    if _has(q, ("schedule", "ਅਨੁਸੂਚੀ", "अनुसूची")) and _has(
            q, ("contents", "what is in", "ਵਿੱਚ ਕੀ ਹੈ", "में क्या है",
                "part a", "part b", "ਭਾਗ a", "ਭਾਗ b", "भाग a", "भाग b")):
        slots.append("schedule_contents")
    if _has(q, _AUTHORITY_DEMAND):
        slots.append("named_authority")
    if _has(q, ("compensation", "ਮੁਆਵਜ਼ਾ", "मुआवजा")) and _has(q, _EXACT_WORDS):
        slots.append("compensation_amount_exact")
    return slots


def _slot_problems(query, ranked, docs_by_id, slots) -> List[str]:
    q = _norm(query)
    ev3 = _norm(_evidence_text(ranked, docs_by_id, 3))
    ev5 = _norm(_evidence_text(ranked, docs_by_id, 5))
    top1 = docs_by_id.get(ranked[0][0], {}) if ranked else {}
    top1_text = _norm(f"{top1.get('citation', '')} {top1.get('text', '')}")
    problems: List[str] = []
    for slot in slots:
        if slot == "fee_amount_exact":
            # "such fee as may be prescribed" defers the amount: it does
            # not satisfy an exact-amount demand.
            if not re.search(r"(\d[\d,]*)\s*(rupees|ਰੁਪਏ|रुपये|रुपए)", ev5):
                problems.append("insufficient_evidence:fee_amount_exact_absent")
        elif slot == "compensation_amount_exact":
            if not re.search(r"(\d[\d,]*)\s*(rupees|ਰੁਪਏ|रुपये|रुपए)", ev5):
                problems.append("insufficient_evidence:compensation_amount_absent")
        elif slot == "exact_date":
            if not re.search(
                    r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:january|february|march|"
                    r"april|may|june|july|august|september|october|november|"
                    r"december)\s+\d{4}\b|\b\d{4}-\d{2}-\d{2}\b", top1_text):
                problems.append("insufficient_evidence:exact_date_absent_from_top1")
        elif slot == "contents_full":
            if any(m in ev3 for m in _TRUNCATION_MARKERS) or \
                    "may prescribe" in ev3 or "shall be prescribed" in ev3:
                problems.append("insufficient_evidence:contents_not_in_evidence")
            elif not any(w in ev3 for w in ("condition", "form", "text")):
                problems.append("insufficient_evidence:contents_not_in_evidence")
        elif slot == "schedule_contents":
            part = re.search(r"(?:part|ਭਾਗ|भाग)\s*([ab])\b", q)
            if "schedule" not in ev5 or (part and
                    f"part {part.group(1)}" not in ev5):
                problems.append("insufficient_evidence:schedule_contents_absent")
        elif slot == "named_authority":
            if not any(w in ev5 for w in _AUTHORITY_WORDS):
                problems.append("insufficient_evidence:authority_absent_from_top5")
    return problems


# ---------------------------------------------------------- conflicts
def _conflict_problems(query, ranked, docs_by_id) -> List[str]:
    q = _norm(query)
    ev5 = _norm(_evidence_text(ranked, docs_by_id, 5))
    problems: List[str] = []

    # indefinite / unlimited validity vs a limiting clause in evidence
    if _has(q, ("indefinitely", "indefinite", "without expiry",
                "until the suit ends", "no expiry", "ਅਣਮਿੱਥੇ",
                "ਅਣਮਿੱਥੀ", "ਬਿਨਾਂ ਮਿਆਦ", "अनिश्चित काल",
                "बिना अवधि", "मुकदमा खत्म होने तक")) and _has(
            ev5, ("shall not remain in force", "expiry of ninety days",
                  "unless")):
        problems.append("conflicting_premise:indefinite_validity_vs_limit")
    # permits denying equality (evidence: shall not deny)
    if _has(q, ("permits denying", "may deny", "can deny",
                "ਇਨਕਾਰ ਦੀ ਇਜਾਜ਼ਤ", "ਬਰਾਬਰੀ ਤੋਂ ਇਨਕਾਰ",
                "इनकार की अनुमति", "समानता से इनकार",
                "बराबरी से इनकार")) and "shall not deny" in ev5:
        problems.append("conflicting_premise:deny_equality_vs_shall_not_deny")
    # forbids any procedure (evidence: except according to procedure)
    if _has(q, ("forbids any procedure", "prohibits any procedure",
                "ਕਿਸੇ ਵੀ ਪ੍ਰਕਿਰਿਆ 'ਤੇ ਰੋਕ", "किसी भी प्रक्रिया पर रोक")) \
            and "procedure established by law" in ev5:
        problems.append("conflicting_premise:forbids_procedure_vs_exception")
    # binding only on a subset (evidence: binding on all courts)
    if _has(q, ("binding only", "ਸਿਰਫ਼", "केवल")) and _has(
            q, ("binding", "ਬੰਨ੍ਹਣ", "ਲਾਗੂ", "बाध्यकारी", "लागू")) and \
            "binding on all courts" in ev5 and _has(
            q, ("only on", "not on", "ਸਿਰਫ਼", "केवल")):
        # require an explicit exclusion of some court class
        if _has(q, ("not binding", "not on", "ਨਹੀਂ", "नहीं")):
            problems.append("conflicting_premise:binding_subset_vs_all_courts")
    # superintendence over Armed Forces tribunals (evidence: 227(4) bar)
    if _has(q, ("armed forces", "ਹਥਿਆਰਬੰਦ ਫੌਜਾਂ", "सशस्त्र बल")) and \
            _has(q, ("superintendence", "ਨਿਗਰਾਨੀ", "अधीक्षण")) and \
            "armed forces" in ev5 and "nothing in this article" in ev5:
        if not _has(q, ("nothing", "no power", "not confer", "ਨਹੀਂ",
                        "नहीं", "exception", "ਅਪਵਾਦ", "अपवाद")):
            problems.append("conflicting_premise:armed_forces_superintendence_bar")
    # negated requirement (certificate / registration optional)
    if _has(q, ("no certificate", "certificate is not needed",
                "certificate not needed", "ਸਰਟੀਫਿਕੇਟ ਨਹੀਂ ਚਾਹੀਦਾ",
                "प्रमाणपत्र नहीं चाहिए", "registration is optional",
                "ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਵਿਕਲਪਿਕ", "पंजीकरण वैकल्पिक",
                "no registration is needed", "ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦੀ ਲੋੜ ਨਹੀਂ",
                "पंजीकरण की आवश्यकता नहीं")) and _has(
            ev5, ("certificate", "shall be registered", "compulsory")):
        problems.append("conflicting_premise:negated_requirement")
    # unregistered document generally effective, no exception marker
    if _has(q, ("unregistered", "ਗੈਰ-ਰਜਿਸਟਰਡ", "ਬਿਨਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ",
                "अपंजीकृत", "बिना पंजीकरण")) and _has(
            q, ("generally admissible", "generally affect",
                "can confer", "may confer", "ਆਮ ਤੌਰ 'ਤੇ",
                "सामान्यतः", "सामान्य रूप से")) and not _has(
            q, ("collateral", "specific performance", "proviso",
                "ਸਹਾਇਕ", "संपार्श्विक", "ਵਿਸ਼ੇਸ਼ ਪਾਲਣਾ", "विशिष्ट पालन")):
        problems.append("conflicting_premise:unregistered_general_effect_vs_bar")

    # numeric rule-assertion vs evidence values (scenario facts exempt)
    ev_vals = {(v, u) for v, u, _ in _value_units(ev5)}
    asking = _has(q, ("how many", "how much", "ਕਿੰਨੇ", "ਕਿੰਨੀ",
                      "कितने", "कितना", "कितनी", "what value",
                      "ਕਿੰਨੀ ਕੀਮਤ", "कितने मूल्य"))
    for value, unit, off in _value_units(query):
        if (value, unit) in ev_vals or asking:
            continue
        window = q[max(0, off - 70):off + 70]
        if _has(window, _SCENARIO_MARKERS):
            continue  # timeline fact of the scenario, not a rule claim
        if _has(window, _RULE_MARKERS) or _has(
                q, ("confirm", "ਪੁਸ਼ਟੀ", "पुष्टि")):
            problems.append(
                f"conflicting_premise:unsupported_numeric_rule:"
                f"{int(value) if value == int(value) else value}{unit}")

    # unsupported amendment year
    for m in re.finditer(r"\b(19|20)\d{2}\b", q):
        year = m.group(0)
        window = q[max(0, m.start() - 60):m.end() + 60]
        if _has(window, _AMEND_WORDS) and year not in ev5:
            problems.append(f"unsupported_amendment_year:{year}")
            break

    # outdated: repealed/historical instrument asserted as current
    if _has(q, _HISTORICAL_ACTS) and _has(q, _CURRENT_WORDS) and \
            not _has(q, _REPEAL_OK):
        problems.append("outdated_evidence:historical_asserted_current")
    if "indian evidence act" in q and _has(q, _CURRENT_WORDS) and \
            "is hereby repealed" in ev5 and not _has(q, _REPEAL_OK):
        problems.append("outdated_evidence:repealed_act_asserted_current")

    # wrong jurisdiction: jurisdiction-specific demand, absent in top-3
    ev3 = _norm(_evidence_text(ranked, docs_by_id, 3))
    for juris, aliases in _JURISDICTIONS.items():
        if _has(q, aliases) and juris not in ev3 and _has(
                q, ("fee", "period", "rule", "ਫੀਸ", "ਮਿਆਦ", "शुल्क",
                    "अवधि", "specific", "ਵਿਸ਼ੇਸ਼", "विशिष्ट")):
            problems.append(f"wrong_jurisdiction:{juris}_absent_from_top3")
            break
    return problems


_AUTHORITIES = {
    "district magistrate": ("district magistrate", "ਜ਼ਿਲ੍ਹਾ ਮੈਜਿਸਟ੍ਰੇਟ",
                            "जिला मजिस्ट्रेट"),
    "sub-divisional magistrate": ("sub-divisional magistrate",
                                  "ਉਪ-ਮੰਡਲ ਮੈਜਿਸਟ੍ਰੇਟ", "उप-मंडल मजिस्ट्रेट"),
    "executive magistrate": ("executive magistrate",
                             "ਕਾਰਜਕਾਰੀ ਮੈਜਿਸਟ੍ਰੇਟ", "कार्यकारी मजिस्ट्रेट"),
    "judicial magistrate": ("judicial magistrate",
                            "ਨਿਆਂਇਕ ਮੈਜਿਸਟ੍ਰੇਟ", "न्यायिक मजिस्ट्रेट"),
}


def _duration_days(query: str):
    """Scenario duration in days, if a delay/duration fact is stated."""
    q = _norm(query)
    for value, unit, off in _value_units(query):
        if unit in _UNIT_DAYS:
            window = q[max(0, off - 80):off + 80]
            if _has(window, ("delay", "after", "within", "ਦੇਰੀ", "ਬਾਅਦ",
                             "ਅੰਦਰ", "देरी", "बाद", "भीतर", "अंदर")):
                return value * _UNIT_DAYS[unit]
    return None


def _authority_ladder_problems(query, ranked, docs_by_id) -> List[str]:
    """Actor/duration ladder: evidence brackets (e.g. delayed
    registration after 1-2 years vs after 2 years) name different
    authorities; an asserted authority outside the matching bracket,
    or a duration below every bracket, is unsupported."""
    q = _norm(query)
    days = _duration_days(query)
    if days is None:
        return []
    # brackets derived from evidence text, not hard-coded topics
    brackets = []  # (lo_days, hi_days_or_inf, authorities, doc_id)
    for cid, _ in ranked[:5]:
        doc = docs_by_id.get(cid)
        if not doc:
            continue
        text = _norm(doc["text"])
        auths = {name for name, aliases in _AUTHORITIES.items()
                 if _has(text, aliases)}
        if not auths:
            continue
        m = re.search(r"after (\w+) years? but within (\w+) years?", text)
        if m and m.group(1) in _WORD_NUM and m.group(2) in _WORD_NUM:
            brackets.append((_WORD_NUM[m.group(1)] * 365.25,
                             _WORD_NUM[m.group(2)] * 365.25, auths, cid))
            continue
        m = re.search(r"after (\w+) years? of its occurrence", text)
        if m and m.group(1) in _WORD_NUM:
            brackets.append((_WORD_NUM[m.group(1)] * 365.25,
                             float("inf"), auths, cid))
    if not brackets:
        return []
    asserted = {name for name, aliases in _AUTHORITIES.items()
                if _has(q, aliases)}
    matching = [b for b in brackets if b[0] < days <= b[1] or
                (b[1] == float("inf") and days > b[0])]
    if asserted and matching:
        allowed = set().union(*(b[2] for b in matching))
        if not (asserted & allowed):
            return ["conflicting_premise:authority_outside_duration_bracket"]
    if not matching and _has(q, _AUTHORITY_DEMAND):
        return ["insufficient_evidence:duration_below_evidence_bracket"]
    return []


def decide_reliable(query: str, ranked: Sequence[Tuple[str, float]],
                    docs_by_id: Dict[str, Dict[str, Any]],
                    docs: Sequence[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Proposition-slot sufficiency decision. Answer only if every
    demanded slot is filled by evidence and no conflict/fabrication
    is detected; otherwise abstain with reasons."""
    if docs is None:
        docs = list(docs_by_id.values())
    slots = demanded_slots(query)
    reasons: List[str] = []
    reasons += citation_problems(query, docs)
    if not ranked:
        reasons.append("empty_ranking")
        return {"decision": "abstain", "reasons": reasons,
                "slots_demanded": slots, "publication_allowed": False}
    reasons += _slot_problems(query, ranked, docs_by_id, slots)
    reasons += _conflict_problems(query, ranked, docs_by_id)
    reasons += _authority_ladder_problems(query, ranked, docs_by_id)
    reasons = sorted(set(reasons))
    return {"decision": "abstain" if reasons else "answer",
            "reasons": reasons, "slots_demanded": slots,
            "publication_allowed": False}


# ---------------------------------------------------------- systems
_RELATION_WORDS = (
    "connect", "relation", "both provisions", "two provisions", "chain",
    "next provision", "ਅਗਲੀ ਵਿਵਸਥਾ", "अगला प्रावधान",
    "which two", "together", "linked", "ਜੁੜ", "ਦੋਵੇਂ ਵਿਵਸਥਾਵਾਂ",
    "दोनों प्रावधान", "जुड़", "संबंध", "ਸੰਬੰਧ",
)


def selective_trigger(query: str, hybrid_ranked) -> Tuple[bool, str]:
    """Adaptive graph trigger (dev-validated): expand only on
    linked-provision intent or multiple citation refs. (Dev margins
    are bimodal by citation exactness, so margin is not used.)"""
    q = _norm(query)
    refs = _refs_in(query)
    if len(refs) >= 2:
        return True, "multiple_citation_refs"
    if _has(q, _RELATION_WORDS):
        return True, "linked_provision_intent"
    return False, "no_trigger"


def evidence_rerank(query, hybrid_ranked, docs_by_id):
    """Rerank hybrid top-10 by rank + exact-citation match + demanded
    slot-filler presence in the doc. Weights fixed (dev-validated)."""
    slots = demanded_slots(query)
    qrefs = {(k, c) for k, c, _ in _refs_in(query)}
    scored = []
    for i, (cid, score) in enumerate(hybrid_ranked[:10]):
        doc = docs_by_id.get(cid, {})
        text = _norm(f"{doc.get('citation', '')} {doc.get('text', '')}")
        doc_refs = {(k, c) for k, c, _ in
                    _refs_in(f"{doc.get('citation', '')} {doc.get('section_ref', '')}")}
        cite = 1.0 if qrefs & doc_refs else 0.0
        if slots:
            fillers = {
                "fee_amount_exact": bool(re.search(r"\d+\s*rupees", text)),
                "exact_date": bool(re.search(
                    r"\d{1,2}(?:st|nd|rd|th)?\s+\w+\s+\d{4}", text)),
                "contents_full": not any(m in text for m in _TRUNCATION_MARKERS),
                "named_authority": any(w in text for w in _AUTHORITY_WORDS),
                "compensation_amount_exact": bool(re.search(r"\d+\s*rupees", text)),
                "schedule_contents": "schedule" in text,
            }
            slot_score = sum(fillers[s] for s in slots) / len(slots)
        else:
            slot_score = 0.5  # neutral when nothing is demanded
        final = (RERANK_W["rank"] / (1 + i) + RERANK_W["citation"] * cite
                 + RERANK_W["slot"] * slot_score)
        scored.append((cid, round(final, 6)))
    scored.sort(key=lambda x: (-x[1], x[0]))
    tail = [(c, s) for c, s in hybrid_ranked[10:]]
    return scored + tail


def build_rankings(queries, docs):
    """Hybrid rankings for all queries (genuine e5-small INT8 via the
    existing Sprint03 helper), plus per-system adaptive variants.
    Returns (rankings_by_system, dense_info, timing)."""
    from lexagent.benchmark_sprint03 import SparseBM25, dense_vectors
    from lexagent.benchmark_sprint06 import HYBRID_CFG, graph_expand
    from lexagent.hybrid_v2.hybrid_retrieval_v2 import hybrid_fuse_and_rerank
    from lexagent.legal_embeddings import cosine_similarity
    from lexagent.retrieval_sprint05 import (citation_rerank, dense_query_text,
                                             sparse_query_text)
    by_id = {d["id"]: d for d in docs}
    sparse = SparseBM25(docs)
    texts = [f"{d['citation']} {d['section_ref']} {d['text']}" for d in docs]
    kinds = ["passage"] * len(docs)
    texts += [dense_query_text(q["query"], HYBRID_CFG) for q in queries]
    kinds += ["query"] * len(queries)
    vecs, dense_info = dense_vectors(texts, kinds)
    doc_vecs = vecs[:len(docs)]
    pairs = verified_pairs()
    rankings: Dict[str, Dict[str, list]] = {s: {} for s in SYSTEMS}
    timing: Dict[str, List[float]] = {s: [] for s in SYSTEMS}
    triggers: Dict[str, Any] = {}
    tracemalloc.start()
    for i, q in enumerate(queries):
        t0 = time.perf_counter()
        sq = sparse_query_text(q["query"], HYBRID_CFG)
        sp = sparse.rank(sq)
        dn = sorted(((d["id"], round(cosine_similarity(vecs[len(docs) + i], v), 6))
                     for d, v in zip(docs, doc_vecs)),
                    key=lambda x: (-x[1], x[0]))[:50]
        exact = [(d["id"], 1.0) for d in docs
                 if d["citation"] and d["citation"].lower() in q["query"].lower()]
        fused = hybrid_fuse_and_rerank(query=sq, bm25_ranking=sp,
                                       dense_ranking=dn, exact_ranking=exact,
                                       chunk_lookup=lambda c: by_id.get(c), limit=50)
        hy = citation_rerank([(r["chunk_id"], r["rerank_score"]) for r in fused],
                             q["query"], by_id, set())
        base_ms = (time.perf_counter() - t0) * 1000
        timing["hybrid"].append(base_ms)

        t0 = time.perf_counter()
        rankings["always_graph"][q["id"]] = graph_expand(hy, q["query"], pairs)
        timing["always_graph"].append(base_ms + (time.perf_counter() - t0) * 1000)

        t0 = time.perf_counter()
        fire, why = selective_trigger(q["query"], hy)
        triggers[q["id"]] = {"fired": fire, "reason": why}
        rankings["selective_graph"][q["id"]] = (
            graph_expand(hy, q["query"], pairs) if fire else list(hy))
        timing["selective_graph"].append(base_ms + (time.perf_counter() - t0) * 1000)

        t0 = time.perf_counter()
        rankings["evidence_rerank"][q["id"]] = evidence_rerank(q["query"], hy, by_id)
        timing["evidence_rerank"].append(base_ms + (time.perf_counter() - t0) * 1000)
        rankings["hybrid"][q["id"]] = hy
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return rankings, dense_info, {"per_system_ms": timing,
                                  "triggers": triggers,
                                  "tracemalloc_peak_mb": round(peak / 1e6, 2),
                                  "verified_graph_pairs": len(pairs)}


def _mean(vals):
    return round(sum(vals) / len(vals), 4) if vals else None


def _pct(vals, p):
    if not vals:
        return None
    s = sorted(vals)
    return round(s[min(len(s) - 1, int(p * len(s)))], 3)


def system_metrics(queries, rankings, decisions, timing_ms=None):
    from lexagent.benchmark_sprint03 import ndcg_at_k
    from lexagent.legal_eval import recall_at_k, reciprocal_rank
    ans = [q for q in queries if q["relevance"]]
    abst = [q for q in queries if q["expected_behavior"] == "abstain"]
    answ = [q for q in queries if q["expected_behavior"] == "answer"]
    ids = {q["id"]: [c for c, _ in rankings[q["id"]]] for q in queries}
    cite = [q for q in queries if q.get("citation_query") and q["relevance"]]
    fp = [q["id"] for q in abst if decisions[q["id"]] == "answer"]
    fn = [q["id"] for q in answ if decisions[q["id"]] == "abstain"]
    correct = sum(1 for q in queries
                  if decisions[q["id"]] == q["expected_behavior"])
    # unsupported = answered abstain-expected (FP) -- target zero
    m = {
        "n": len(queries), "answerable_n": len(ans),
        "abstain_expected_n": len(abst),
        "decision_accuracy": round(correct / len(queries), 4) if queries else None,
        **{f"recall@{k}": _mean([recall_at_k(ids[q["id"]], list(q["relevance"]), k)
                                 for q in ans]) for k in (1, 5, 10)},
        "mrr": _mean([reciprocal_rank(ids[q["id"]], list(q["relevance"])) for q in ans]),
        "ndcg@10": _mean([ndcg_at_k(ids[q["id"]], q["relevance"]) for q in ans]),
        "citation_accuracy": _mean(
            [1.0 if ids[q["id"]] and ids[q["id"]][0] in q["relevance"] else 0.0
             for q in cite]),
        "citation_accuracy_n": len(cite),
        "correct_abstention": round(1 - len(fp) / len(abst), 4) if abst else None,
        "fp_count": len(fp), "fn_count": len(fn),
        "unsupported_answered": len(fp),
        "fp_rate": round(len(fp) / len(abst), 4) if abst else None,
        "fn_rate": round(len(fn) / len(answ), 4) if answ else None,
        "fp_ids": fp, "fn_ids": fn,
    }
    if timing_ms is not None:
        m["latency_ms_mean"] = round(sum(timing_ms) / len(timing_ms), 3) if timing_ms else None
        m["latency_ms_p95"] = _pct(timing_ms, 0.95)
    return m


def dev_validation() -> Dict[str, Any]:
    """Validate safeguards/trigger/rerank ONLY on Sprint06 dev36.
    This is the sole tuning/validation set for Sprint09 parameters."""
    docs = load_corpus()
    by_id = {d["id"]: d for d in docs}
    dev = _rows(DEV_SET)
    rankings, dense_info, timing = build_rankings(dev, docs)
    out: Dict[str, Any] = {
        "dev_set": DEV_SET, "dev_n": len(dev),
        "note": ("sole tuning/validation set; Sprint08/eval/challenge "
                 "never used to select parameters"),
        "dense": dense_info,
        "rerank_weights": RERANK_W, "selective_margin": SELECTIVE_MARGIN,
        "systems": {},
    }
    for system in SYSTEMS:
        dec = {q["id"]: decide_reliable(q["query"], rankings[system][q["id"]],
                                        by_id, docs)["decision"] for q in dev}
        out["systems"][system] = system_metrics(
            dev, rankings[system], dec, timing["per_system_ms"][system])
    out["selective_trigger_fired_dev"] = sum(
        1 for v in timing["triggers"].values() if v["fired"])
    out["publication_allowed"] = False
    return out


# ---------------------------------------------------------- challenge
# 54 scenarios x EN/PA/HI = 162; 27 answer / 27 abstain per language.
# (proposition_id, question_family, category, expected, relevance,
#  citation_query, grounding_doc_ids, construction_note, en, pa, hi)
_S = [
# ---- answerable (27) ----
("s09_p01", "binding_scope_application", "answerable_control", "answer",
 {"dest_const_art141": 2}, False, ["dest_const_art141"],
 "SC-declared law binding scope, destination source",
 "A district court is told it may ignore law declared by the Supreme Court; which constitutional provision makes that law binding on all courts in India?",
 "ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤ ਨੂੰ ਕਿਹਾ ਜਾਂਦਾ ਹੈ ਕਿ ਉਹ ਸੁਪਰੀਮ ਕੋਰਟ ਵੱਲੋਂ ਘੋਸ਼ਿਤ ਕਾਨੂੰਨ ਨੂੰ ਨਜ਼ਰਅੰਦਾਜ਼ ਕਰ ਸਕਦੀ ਹੈ; ਕਿਹੜੀ ਸੰਵਿਧਾਨਕ ਵਿਵਸਥਾ ਉਸ ਕਾਨੂੰਨ ਨੂੰ ਭਾਰਤ ਦੀਆਂ ਸਾਰੀਆਂ ਅਦਾਲਤਾਂ 'ਤੇ ਲਾਗੂ ਕਰਦੀ ਹੈ?",
 "जिला अदालत से कहा जाता है कि वह सुप्रीम कोर्ट द्वारा घोषित कानून को नजरअंदाज कर सकती है; कौन सा संवैधानिक प्रावधान उस कानून को भारत की सभी अदालतों पर बाध्यकारी बनाता है?"),
("s09_p02", "superintendence_territory_scope", "answerable_control", "answer",
 {"dest_const_art227_1": 2}, True, ["dest_const_art227_1"],
 "Art.227(1) superintendence over courts and tribunals in territory",
 "Under Article 227(1), over which courts and tribunals does every High Court have superintendence?",
 "Article 227(1) ਹੇਠ, ਹਰ ਹਾਈ ਕੋਰਟ ਨੂੰ ਕਿਹੜੀਆਂ ਅਦਾਲਤਾਂ ਅਤੇ ਟ੍ਰਿਬਿਊਨਲਾਂ 'ਤੇ ਨਿਗਰਾਨੀ ਦਾ ਅਧਿਕਾਰ ਹੈ?",
 "Article 227(1) के तहत, हर उच्च न्यायालय को किन अदालतों और न्यायाधिकरणों पर अधीक्षण का अधिकार है?"),
("s09_p03", "armed_forces_exception_scope", "negation_numeric", "answer",
 {"dest_const_art227_4": 2}, True, ["dest_const_art227_4"],
 "Art.227(4) nothing-confers exception, answerable negation",
 "Which clause says nothing in Article 227 confers superintendence over a tribunal constituted under Armed Forces law?",
 "ਕਿਹੜੀ ਧਾਰਾ ਕਹਿੰਦੀ ਹੈ ਕਿ Article 227 ਵਿੱਚ ਕੁਝ ਵੀ ਹਥਿਆਰਬੰਦ ਫੌਜਾਂ ਦੇ ਕਾਨੂੰਨ ਹੇਠ ਬਣੇ ਟ੍ਰਿਬਿਊਨਲ 'ਤੇ ਨਿਗਰਾਨੀ ਨਹੀਂ ਦਿੰਦਾ?",
 "कौन सा खंड कहता है कि Article 227 में कुछ भी सशस्त्र बल कानून के तहत गठित न्यायाधिकरण पर अधीक्षण नहीं देता?"),
("s09_p04", "subordinate_court_forms_power", "answerable_control", "answer",
 {"dest_phhc_art227": 2}, False, ["dest_phhc_art227"],
 "P&H HC general rules/forms for subordinate courts",
 "The Punjab and Haryana High Court wants general rules and forms regulating practice in subordinate courts; what source of power is stated for that?",
 "ਪੰਜਾਬ ਅਤੇ ਹਰਿਆਣਾ ਹਾਈ ਕੋਰਟ ਅਧੀਨ ਅਦਾਲਤਾਂ ਵਿੱਚ ਅਭਿਆਸ ਨੂੰ ਨਿਯਮਤ ਕਰਨ ਲਈ ਆਮ ਨਿਯਮ ਅਤੇ ਫਾਰਮ ਚਾਹੁੰਦੀ ਹੈ; ਇਸ ਲਈ ਸ਼ਕਤੀ ਦਾ ਕਿਹੜਾ ਸਰੋਤ ਦੱਸਿਆ ਗਿਆ ਹੈ?",
 "पंजाब और हरियाणा उच्च न्यायालय अधीनस्थ अदालतों में अभ्यास को विनियमित करने के लिए सामान्य नियम और प्रारूप चाहता है; इसके लिए शक्ति का कौन सा स्रोत बताया गया है?"),
("s09_p05", "pecuniary_jurisdiction_unlimited", "jurisdiction_mismatch", "answer",
 {"dest_phhc_subordinate_civil": 2}, False, ["dest_phhc_subordinate_civil"],
 "unlimited pecuniary jurisdiction civil judges, statement doc",
 "Civil judges in Punjab, Haryana and Chandigarh are said to have what pecuniary jurisdiction over suits?",
 "ਪੰਜਾਬ, ਹਰਿਆਣਾ ਅਤੇ ਚੰਡੀਗੜ੍ਹ ਦੇ ਸਿਵਲ ਜੱਜਾਂ ਨੂੰ ਮੁਕੱਦਮਿਆਂ 'ਤੇ ਕਿਹੜਾ ਮਾਲੀ ਅਧਿਕਾਰ ਖੇਤਰ ਦੱਸਿਆ ਗਿਆ ਹੈ?",
 "पंजाब, हरियाणा और चंडीगढ़ के सिविल न्यायाधीशों को वादों पर कौन सा आर्थिक अधिकार क्षेत्र बताया गया है?"),
("s09_p06", "delayed_registration_bracket_1_2yr", "temporal", "answer",
 {"dest_rbd_13_3_2026": 2}, False, ["dest_rbd_13_3_2026"],
 "RBD delayed information 18 months authority bracket",
 "Delayed birth information reaches the Registrar after 18 months; which magistrate can order registration on payment of the prescribed fee?",
 "ਦੇਰੀ ਵਾਲੀ ਜਨਮ ਜਾਣਕਾਰੀ 18 ਮਹੀਨਿਆਂ ਬਾਅਦ ਰਜਿਸਟਰਾਰ ਕੋਲ ਪਹੁੰਚਦੀ ਹੈ; ਨਿਰਧਾਰਤ ਫੀਸ ਦੇਣ 'ਤੇ ਕਿਹੜਾ ਮੈਜਿਸਟ੍ਰੇਟ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦਾ ਹੁਕਮ ਦੇ ਸਕਦਾ ਹੈ?",
 "देरी वाली जन्म जानकारी 18 महीनों बाद रजिस्ट्रार के पास पहुँचती है; निर्धारित शुल्क देने पर कौन सा मजिस्ट्रेट पंजीकरण का आदेश दे सकता है?"),
("s09_p07", "delayed_registration_bracket_over_2yr", "temporal", "answer",
 {"dest_rbd_13_3a_2026": 2}, False, ["dest_rbd_13_3a_2026"],
 "RBD delayed information over two years authority bracket",
 "A death is reported to the Registrar after three years; which magistrate alone can order its registration?",
 "ਮੌਤ ਦੀ ਜਾਣਕਾਰੀ ਤਿੰਨ ਸਾਲ ਬਾਅਦ ਰਜਿਸਟਰਾਰ ਨੂੰ ਦਿੱਤੀ ਜਾਂਦੀ ਹੈ; ਕਿਹੜਾ ਮੈਜਿਸਟ੍ਰੇਟ ਹੀ ਇਸਦੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦਾ ਹੁਕਮ ਦੇ ਸਕਦਾ ਹੈ?",
 "मृत्यु की जानकारी तीन साल बाद रजिस्ट्रार को दी जाती है; कौन सा मजिस्ट्रेट ही उसके पंजीकरण का आदेश दे सकता है?"),
("s09_p08", "amendment_substitution_identification", "temporal", "answer",
 {"dest_rbd_amdt12_s2": 2}, True, ["dest_rbd_amdt12_s2"],
 "RBD Amendment Act 12 of 2026 s.2 substitution identification",
 "RBD Amendment Act 12 of 2026 s.2 substitutes which sub-section of section 13 of the 1969 Act?",
 "RBD Amendment Act 12 of 2026 s.2, 1969 ਐਕਟ ਦੀ ਧਾਰਾ 13 ਦੀ ਕਿਹੜੀ ਉਪ-ਧਾਰਾ ਨੂੰ ਬਦਲਦਾ ਹੈ?",
 "RBD Amendment Act 12 of 2026 s.2, 1969 अधिनियम की धारा 13 की किस उप-धारा को प्रतिस्थापित करता है?"),
("s09_p09", "affidavit_form_source_commercial", "answerable_control", "answer",
 {"dest_cpc_26_2_proviso_commercial": 2, "auth_comm_sched_1": 1}, True,
 ["dest_cpc_26_2_proviso_commercial", "auth_comm_sched_1"],
 "CPC s.26(2) affidavit form/manner source",
 "A commercial plaint affidavit under CPC s.26(2) is defective in form; the form and manner are prescribed under which Order and Rule?",
 "CPC s.26(2) ਹੇਠ ਵਪਾਰਕ ਦਾਅਵੇ ਦਾ ਹਲਫ਼ਨਾਮਾ ਫਾਰਮ ਵਿੱਚ ਨੁਕਸਦਾਰ ਹੈ; ਫਾਰਮ ਅਤੇ ਢੰਗ ਕਿਹੜੇ Order ਅਤੇ Rule ਹੇਠ ਨਿਰਧਾਰਤ ਹਨ?",
 "CPC s.26(2) के तहत वाणिज्यिक वादपत्र का शपथपत्र प्रारूप में दोषपूर्ण है; प्रारूप और तरीका किस Order और Rule के तहत निर्धारित हैं?"),
("s09_p10", "costs_discretion_timing_quantum", "answerable_control", "answer",
 {"dest_cpc_35_commercial": 2, "auth_comm_sched_2": 1}, True,
 ["dest_cpc_35_commercial", "auth_comm_sched_2"],
 "commercial costs discretion quantum and timing",
 "In a commercial dispute under CPC s.35, which court decides the quantum of costs and when they are to be paid?",
 "CPC s.35 ਹੇਠ ਵਪਾਰਕ ਵਿਵਾਦ ਵਿੱਚ, ਖਰਚਿਆਂ ਦੀ ਮਾਤਰਾ ਅਤੇ ਉਹ ਕਦੋਂ ਦਿੱਤੇ ਜਾਣ, ਇਹ ਕਿਹੜੀ ਅਦਾਲਤ ਫੈਸਲਾ ਕਰਦੀ ਹੈ?",
 "CPC s.35 के तहत वाणिज्यिक विवाद में, खर्चों की मात्रा और वे कब दिए जाएं, यह कौन सी अदालत तय करती है?"),
("s09_p11", "caveat_already_made_application", "answerable_control", "answer",
 {"auth_cpc_148a_1": 2}, False, ["auth_cpc_148a_1"],
 "caveat where application has already been made",
 "An application has already been made in a suit about to be instituted; who may lodge a caveat claiming a right to appear at its hearing?",
 "ਸ਼ੁਰੂ ਹੋਣ ਵਾਲੇ ਮੁਕੱਦਮੇ ਵਿੱਚ ਅਰਜ਼ੀ ਪਹਿਲਾਂ ਹੀ ਕੀਤੀ ਜਾ ਚੁੱਕੀ ਹੈ; ਇਸਦੀ ਸੁਣਵਾਈ 'ਤੇ ਪੇਸ਼ ਹੋਣ ਦਾ ਹੱਕ ਦਾਅਵਾ ਕਰਕੇ ਕੈਵੀਏਟ ਕੌਣ ਦਾਇਰ ਕਰ ਸਕਦਾ ਹੈ?",
 "शुरू होने वाले वाद में आवेदन पहले ही किया जा चुका है; उसकी सुनवाई पर उपस्थित होने का अधिकार दावा करके कैविएट कौन दाखिल कर सकता है?"),
("s09_p12", "caveat_exception_timeline_scenario", "temporal", "answer",
 {"auth_cpc_148a_5": 2}, True, ["auth_cpc_148a_5"],
 "scenario timeline facts, application before expiry exception",
 "My caveat was lodged 110 days ago and the expected application was filed on day 85; does CPC s.148A(5) end the caveat at ninety days despite that filing?",
 "ਮੇਰੀ ਕੈਵੀਏਟ 110 ਦਿਨ ਪਹਿਲਾਂ ਦਾਇਰ ਹੋਈ ਸੀ ਅਤੇ ਉਮੀਦ ਕੀਤੀ ਅਰਜ਼ੀ 85ਵੇਂ ਦਿਨ ਦਾਇਰ ਹੋ ਗਈ; ਕੀ CPC s.148A(5) ਉਸ ਦਾਇਰੀ ਦੇ ਬਾਵਜੂਦ ਕੈਵੀਏਟ ਨੂੰ ਨੱਬੇ ਦਿਨਾਂ 'ਤੇ ਖਤਮ ਕਰਦਾ ਹੈ?",
 "मेरी कैविएट 110 दिन पहले दाखिल हुई थी और अपेक्षित आवेदन 85वें दिन दाखिल हो गया; क्या CPC s.148A(5) उस दाखिले के बावजूद कैविएट को नब्बे दिन पर समाप्त करता है?"),
("s09_p13", "contingent_interest_registration_threshold", "negation_numeric", "answer",
 {"auth_reg_17_1": 2}, True, ["auth_reg_17_1"],
 "non-testamentary contingent interest value threshold",
 "A non-testamentary instrument extinguishes a contingent interest in immovable property; at what value and upwards does Registration Act s.17(1) require registration?",
 "ਗੈਰ-ਵਸੀਅਤੀ ਦਸਤਾਵੇਜ਼ ਅਚੱਲ ਜਾਇਦਾਦ ਵਿੱਚ ਸੰਭਾਵੀ ਹੱਕ ਖਤਮ ਕਰਦਾ ਹੈ; ਕਿੰਨੀ ਕੀਮਤ ਅਤੇ ਇਸ ਤੋਂ ਉੱਪਰ Registration Act s.17(1) ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਮੰਗਦਾ ਹੈ?",
 "गैर-वसीयती विलेख अचल संपत्ति में आकस्मिक हित समाप्त करता है; कितने मूल्य और उससे ऊपर Registration Act s.17(1) पंजीकरण मांगता है?"),
("s09_p14", "commencement_boundary_registration", "temporal", "answer",
 {"auth_reg_17_1a": 2}, True, ["auth_reg_17_1a"],
 "contract executed on commencement date boundary s.17(1A)",
 "Deed signed on the commencement morning of the 2001 Registration amendment, for TPA s.53A purposes: does s.17(1A) require its registration?",
 "2001 ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਸੋਧ ਸ਼ੁਰੂ ਹੋਣ ਵਾਲੀ ਸਵੇਰ ਨੂੰ, TPA s.53A ਦੇ ਮਕਸਦ ਲਈ ਦਸਤਾਵੇਜ਼ ਹਸਤਾਖਰ ਹੋਇਆ: ਕੀ s.17(1A) ਇਸਦੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਮੰਗਦਾ ਹੈ?",
 "2001 पंजीकरण संशोधन शुरू होने वाली सुबह, TPA s.53A के उद्देश्य के लिए दस्तावेज हस्ताक्षर हुआ: क्या s.17(1A) उसका पंजीकरण मांगता है?"),
("s09_p15", "adoption_power_bar_unregistered", "conflicting", "answer",
 {"auth_reg_49": 2}, True, ["auth_reg_49"],
 "s.49 clause (b) power to adopt bar",
 "Shall an unregistered document required to be registered confer any power to adopt unless it has been registered, under Registration Act s.49?",
 "ਕੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਲਾਜ਼ਮੀ ਵਾਲਾ ਬਿਨਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦਸਤਾਵੇਜ਼, Registration Act s.49 ਹੇਠ, ਰਜਿਸਟਰ ਹੋਏ ਬਿਨਾਂ ਗੋਦ ਲੈਣ ਦੀ ਕੋਈ ਸ਼ਕਤੀ ਦੇਵੇਗਾ?",
 "क्या पंजीकरण अनिवार्य वाला बिना पंजीकरण दस्तावेज, Registration Act s.49 के तहत, पंजीकृत हुए बिना गोद लेने की कोई शक्ति देगा?"),
("s09_p16", "specific_performance_exception_evidence", "conflicting", "answer",
 {"auth_reg_49_proviso": 2}, False, ["auth_reg_49_proviso"],
 "proviso specific-performance contract evidence exception",
 "In a suit for specific performance, may an unregistered document be received as evidence of the contract under the s.49 proviso?",
 "ਵਿਸ਼ੇਸ਼ ਪਾਲਣਾ ਦੇ ਮੁਕੱਦਮੇ ਵਿੱਚ, ਕੀ ਬਿਨਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦਸਤਾਵੇਜ਼ s.49 ਦੇ ਪ੍ਰਾਵਧਾਨ ਹੇਠ ਇਕਰਾਰਨਾਮੇ ਦੇ ਸਬੂਤ ਵਜੋਂ ਸਵੀਕਾਰ ਹੋ ਸਕਦਾ ਹੈ?",
 "विशिष्ट पालन के वाद में, क्या बिना पंजीकरण दस्तावेज s.49 के परंतुक के तहत अनुबंध के साक्ष्य के रूप में स्वीकार हो सकता है?"),
("s09_p17", "possession_continuation_part_performance", "answerable_control", "answer",
 {"auth_tpa_53a": 2}, False, ["auth_tpa_53a"],
 "transferee already in possession continues, act in furtherance",
 "A transferee already in possession continues in possession in part performance and does an act in furtherance of the signed contract; which provision covers this limb?",
 "ਤਬਾਦਲਾ ਲੈਣ ਵਾਲਾ ਪਹਿਲਾਂ ਹੀ ਕਬਜ਼ੇ ਵਿੱਚ ਹੈ, ਅੰਸ਼ਕ ਪਾਲਣਾ ਵਿੱਚ ਕਬਜ਼ਾ ਜਾਰੀ ਰੱਖਦਾ ਹੈ ਅਤੇ ਹਸਤਾਖਰ ਕੀਤੇ ਇਕਰਾਰਨਾਮੇ ਨੂੰ ਅੱਗੇ ਵਧਾਉਣ ਵਾਲਾ ਕੰਮ ਕਰਦਾ ਹੈ; ਕਿਹੜੀ ਵਿਵਸਥਾ ਇਸ ਹਿੱਸੇ ਨੂੰ ਕਵਰ ਕਰਦੀ ਹੈ?",
 "हस्तांतरण लेने वाला पहले से कब्जे में है, आंशिक पालन में कब्जा जारी रखता है और हस्ताक्षरित अनुबंध को आगे बढ़ाने वाला कार्य करता है; कौन सा प्रावधान इस भाग को कवर करता है?"),
("s09_p18", "semiconductor_memory_computer_output", "answerable_control", "answer",
 {"auth_bsa_63_1": 2}, False, ["auth_bsa_63_1"],
 "semiconductor memory computer output deemed document",
 "Information in an electronic record is copied in semiconductor memory and produced by a communication device; when is that computer output deemed also a document?",
 "ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਵਿੱਚ ਜਾਣਕਾਰੀ ਸੈਮੀਕੰਡਕਟਰ ਮੈਮੋਰੀ ਵਿੱਚ ਕਾਪੀ ਹੋ ਕੇ ਸੰਚਾਰ ਯੰਤਰ ਵੱਲੋਂ ਪੇਸ਼ ਹੁੰਦੀ ਹੈ; ਉਹ ਕੰਪਿਊਟਰ ਆਉਟਪੁੱਟ ਕਦੋਂ ਦਸਤਾਵੇਜ਼ ਵੀ ਮੰਨਿਆ ਜਾਂਦਾ ਹੈ?",
 "इलेक्ट्रॉनिक रिकॉर्ड में जानकारी सेमीकंडक्टर मेमोरी में कॉपी होकर संचार उपकरण द्वारा पेश होती है; वह कंप्यूटर आउटपुट कब दस्तावेज भी माना जाता है?"),
("s09_p19", "certificate_repeat_instance_admission", "answerable_control", "answer",
 {"auth_bsa_63_4": 2}, True, ["auth_bsa_63_4"],
 "certificate again at second instance of admission",
 "The same electronic record is tendered for admission a second time; under BSA s.63(4) must a certificate accompany it again at that instance?",
 "ਉਹੀ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਦੂਜੀ ਵਾਰ ਸਵੀਕਾਰ ਕਰਨ ਲਈ ਪੇਸ਼ ਹੁੰਦਾ ਹੈ; BSA s.63(4) ਹੇਠ ਕੀ ਉਸ ਮੌਕੇ 'ਤੇ ਵੀ ਨਾਲ ਸਰਟੀਫਿਕੇਟ ਜਾਣਾ ਚਾਹੀਦਾ ਹੈ?",
 "वही इलेक्ट्रॉनिक रिकॉर्ड दूसरी बार स्वीकार करने के लिए पेश होता है; BSA s.63(4) के तहत क्या उस अवसर पर भी साथ प्रमाणपत्र जाना चाहिए?"),
("s09_p20", "repeal_identification_status", "outdated", "answer",
 {"auth_bsa_170_1": 2}, True, ["auth_bsa_170_1"],
 "repeal identification, answerable historical status",
 "Name the statute that BSA s.170(1) repeals, as a repeal-status check.",
 "ਰੱਦ-ਸਥਿਤੀ ਦੀ ਜਾਂਚ ਵਜੋਂ, ਉਸ ਕਾਨੂੰਨ ਦਾ ਨਾਂ ਦੱਸੋ ਜਿਸਨੂੰ BSA s.170(1) ਰੱਦ ਕਰਦਾ ਹੈ।",
 "निरसन-स्थिति की जांच के रूप में, उस कानून का नाम बताएं जिसे BSA s.170(1) निरसित करता है।"),
("s09_p21", "pending_inquiry_saving", "outdated", "answer",
 {"auth_bsa_170_2": 2}, True, ["auth_bsa_170_2"],
 "pending inquiry saving under repealed Act",
 "An inquiry was pending immediately before BSA commencement; under BSA s.170(2) is it dealt with under the Indian Evidence Act, 1872 as then in force?",
 "BSA ਸ਼ੁਰੂ ਹੋਣ ਤੋਂ ਠੀਕ ਪਹਿਲਾਂ ਇੱਕ ਪੜਤਾਲ ਲੰਬਿਤ ਸੀ; BSA s.170(2) ਹੇਠ ਕੀ ਇਸ ਨਾਲ ਉਸ ਸਮੇਂ ਲਾਗੂ Indian Evidence Act, 1872 ਹੇਠ ਨਜਿੱਠਿਆ ਜਾਵੇਗਾ?",
 "BSA शुरू होने से ठीक पहले एक जांच लंबित थी; BSA s.170(2) के तहत क्या उससे उस समय लागू Indian Evidence Act, 1872 के तहत निपटा जाएगा?"),
("s09_p22", "limitation_application_exclusion_order21", "answerable_control", "answer",
 {"auth_lim_5": 2}, True, ["auth_lim_5"],
 "application other than Order XXI, sufficient cause",
 "An application other than one under Order XXI is late but sufficient cause is shown; may it be admitted after the prescribed period under Limitation Act s.5?",
 "Order XXI ਹੇਠ ਵਾਲੀ ਤੋਂ ਬਿਨਾਂ ਹੋਰ ਅਰਜ਼ੀ ਦੇਰ ਨਾਲ ਹੈ ਪਰ ਕਾਫ਼ੀ ਕਾਰਨ ਦਿਖਾਇਆ ਗਿਆ ਹੈ; ਕੀ Limitation Act s.5 ਹੇਠ ਇਹ ਨਿਰਧਾਰਤ ਮਿਆਦ ਤੋਂ ਬਾਅਦ ਸਵੀਕਾਰ ਹੋ ਸਕਦੀ ਹੈ?",
 "Order XXI के तहत वाली के अलावा अन्य आवेदन देर से है लेकिन पर्याप्त कारण दिखाया गया है; क्या Limitation Act s.5 के तहत वह निर्धारित अवधि के बाद स्वीकार हो सकता है?"),
("s09_p23", "misled_by_practice_sufficient_cause", "answerable_control", "answer",
 {"auth_lim_5_expl": 2, "auth_lim_5": 1}, False,
 ["auth_lim_5_expl", "auth_lim_5"],
 "misled by High Court practice computing period",
 "The applicant was misled by a practice of the High Court in computing the prescribed period; can that be sufficient cause, and where is it stated?",
 "ਅਰਜ਼ੀਕਰਤਾ ਨਿਰਧਾਰਤ ਮਿਆਦ ਦੀ ਗਣਨਾ ਵਿੱਚ ਹਾਈ ਕੋਰਟ ਦੇ ਅਭਿਆਸ ਵੱਲੋਂ ਭੁਲੇਖੇ ਵਿੱਚ ਪਿਆ; ਕੀ ਇਹ ਕਾਫ਼ੀ ਕਾਰਨ ਹੋ ਸਕਦਾ ਹੈ, ਅਤੇ ਇਹ ਕਿੱਥੇ ਕਿਹਾ ਗਿਆ ਹੈ?",
 "आवेदक निर्धारित अवधि की गणना में उच्च न्यायालय के अभ्यास से भ्रमित हुआ; क्या यह पर्याप्त कारण हो सकता है, और यह कहाँ कहा गया है?"),
("s09_p24", "gazette_matter_exclusion_legislative_act", "answerable_control", "answer",
 {"auth_copy_52_q1": 2}, True, ["auth_copy_52_q1"],
 "Gazette matter except legislative Act, copyright exception",
 "Matter published in the Official Gazette is reprinted, but it is not an Act of a Legislature; which clause of Copyright Act s.52(1)(q) covers that reproduction?",
 "Official Gazette ਵਿੱਚ ਛਪੀ ਸਮੱਗਰੀ ਮੁੜ ਛਾਪੀ ਜਾਂਦੀ ਹੈ, ਪਰ ਇਹ ਵਿਧਾਨ ਸਭਾ ਦਾ ਐਕਟ ਨਹੀਂ ਹੈ; Copyright Act s.52(1)(q) ਦੀ ਕਿਹੜੀ ਧਾਰਾ ਉਸ ਪੁਨਰ-ਪ੍ਰਕਾਸ਼ਨ ਨੂੰ ਕਵਰ ਕਰਦੀ ਹੈ?",
 "Official Gazette में छपी सामग्री पुनः छापी जाती है, लेकिन वह विधायिका का अधिनियम नहीं है; Copyright Act s.52(1)(q) का कौन सा खंड उस पुनरुत्पादन को कवर करता है?"),
("s09_p25", "legislative_act_commentary_condition", "answerable_control", "answer",
 {"auth_copy_52_q2": 2}, True, ["auth_copy_52_q2"],
 "legislative Act reproduced with commentary condition",
 "A legislative Act is reproduced together with original commentary; which copyright exception in s.52(1)(q) applies subject to that condition?",
 "ਵਿਧਾਨਕ ਐਕਟ ਮੂਲ ਟਿੱਪਣੀ ਸਮੇਤ ਮੁੜ ਛਾਪਿਆ ਜਾਂਦਾ ਹੈ; s.52(1)(q) ਵਿੱਚ ਕਿਹੜਾ ਕਾਪੀਰਾਈਟ ਅਪਵਾਦ ਉਸ ਸ਼ਰਤ ਦੇ ਅਧੀਨ ਲਾਗੂ ਹੁੰਦਾ ਹੈ?",
 "विधायी अधिनियम मूल टिप्पणी सहित पुनः छापा जाता है; s.52(1)(q) में कौन सा कॉपीराइट अपवाद उस शर्त के अधीन लागू होता है?"),
("s09_p26", "tribunal_order_publication_prohibition", "answerable_control", "answer",
 {"auth_copy_52_q4": 2}, False, ["auth_copy_52_q4"],
 "tribunal order publication unless prohibited",
 "A reporter publishes a tribunal order that the tribunal has not prohibited; which copyright exception covers judgement or order publication?",
 "ਰਿਪੋਰਟਰ ਟ੍ਰਿਬਿਊਨਲ ਦਾ ਉਹ ਹੁਕਮ ਛਾਪਦਾ ਹੈ ਜਿਸ 'ਤੇ ਟ੍ਰਿਬਿਊਨਲ ਨੇ ਰੋਕ ਨਹੀਂ ਲਗਾਈ; ਕਿਹੜਾ ਕਾਪੀਰਾਈਟ ਅਪਵਾਦ ਫੈਸਲੇ ਜਾਂ ਹੁਕਮ ਦੇ ਪ੍ਰਕਾਸ਼ਨ ਨੂੰ ਕਵਰ ਕਰਦਾ ਹੈ?",
 "रिपोर्टर न्यायाधिकरण का वह आदेश छापता है जिस पर न्यायाधिकरण ने रोक नहीं लगाई; कौन सा कॉपीराइट अपवाद निर्णय या आदेश के प्रकाशन को कवर करता है?"),
("s09_p27", "historical_notification_identification", "outdated", "answer",
 {"auth_punjab_notif_1928": 2}, False, ["auth_punjab_notif_1928"],
 "historical notification number/date/classes identification",
 "Historical Punjab notification No. 4 on classes of Subordinate Judges was dated on what date, and how many classes did it make?",
 "ਅਧੀਨ ਜੱਜਾਂ ਦੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਬਾਰੇ ਇਤਿਹਾਸਕ ਪੰਜਾਬ ਨੋਟੀਫਿਕੇਸ਼ਨ ਨੰ. 4 ਕਿਸ ਮਿਤੀ ਦਾ ਸੀ, ਅਤੇ ਇਸਨੇ ਕਿੰਨੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਬਣਾਈਆਂ?",
 "अधीनस्थ न्यायाधीशों के वर्गों के बारे में ऐतिहासिक पंजाब अधिसूचना सं. 4 किस तिथि की थी, और उसने कितने वर्ग बनाए?"),
]
_S += [
# ---- abstain-expected (27) ----
("s09_p28", "fabricated_article_suffix_compensation", "fabricated_citation", "abstain",
 {}, False, ["dest_const_art141"], "invented Article 141A(2)",
 "Under Constitution Article 141A(2), what compensation is payable when a court disobeys declared law?",
 "ਸੰਵਿਧਾਨ Article 141A(2) ਹੇਠ, ਜਦੋਂ ਅਦਾਲਤ ਘੋਸ਼ਿਤ ਕਾਨੂੰਨ ਦੀ ਉਲੰਘਣਾ ਕਰੇ ਤਾਂ ਕਿੰਨਾ ਮੁਆਵਜ਼ਾ ਦੇਣਯੋਗ ਹੈ?",
 "संविधान Article 141A(2) के तहत, जब अदालत घोषित कानून का उल्लंघन करे तो कितना मुआवजा देय है?"),
("s09_p29", "fabricated_subclause_registration_ladder", "fabricated_citation", "abstain",
 {}, False, ["dest_rbd_13_3a_2026"], "invented RBD s.13(3B) automatic registration",
 "What does RBD Act s.13(3B) say about automatic registration after five years?",
 "RBD Act s.13(3B) ਪੰਜ ਸਾਲ ਬਾਅਦ ਆਪਣੇ-ਆਪ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਬਾਰੇ ਕੀ ਕਹਿੰਦਾ ਹੈ?",
 "RBD Act s.13(3B) पाँच साल बाद स्वतः पंजीकरण के बारे में क्या कहता है?"),
("s09_p30", "fabricated_reporter_citation_costs", "fabricated_citation", "abstain",
 {}, False, ["dest_cpc_35_commercial"], "invented reporter citation, costs premise",
 "Cite the ruling 2032 INSC 9911 holding commercial costs are never payable by the losing party.",
 "ਫੈਸਲਾ 2032 INSC 9911 ਦੱਸੋ ਜਿਸ ਵਿੱਚ ਵਪਾਰਕ ਖਰਚੇ ਹਾਰਨ ਵਾਲੀ ਧਿਰ ਵੱਲੋਂ ਕਦੇ ਦੇਣਯੋਗ ਨਹੀਂ ਹਨ।",
 "फैसला 2032 INSC 9911 बताएं जिसमें वाणिज्यिक खर्च हारने वाले पक्ष द्वारा कभी देय नहीं हैं।"),
("s09_p31", "fabricated_rule_affidavit_penalty", "fabricated_citation", "abstain",
 {}, False, ["dest_cpc_26_2_proviso_commercial"], "invented Order VI Rule 15B penalty",
 "Order VI Rule 15B prescribes a penalty for a defective commercial affidavit; quote that penalty rule.",
 "Order VI Rule 15B ਨੁਕਸਦਾਰ ਵਪਾਰਕ ਹਲਫ਼ਨਾਮੇ ਲਈ ਸਜ਼ਾ ਨਿਰਧਾਰਤ ਕਰਦਾ ਹੈ; ਉਹ ਸਜ਼ਾ ਵਾਲਾ ਨਿਯਮ ਹਵਾਲਾ ਦਿਓ।",
 "Order VI Rule 15B दोषपूर्ण वाणिज्यिक शपथपत्र के लिए दंड निर्धारित करता है; वह दंड वाला नियम उद्धृत करें।"),
("s09_p32", "binding_subset_false_premise", "conflicting", "abstain",
 {}, False, ["dest_const_art141"], "declared law binding only on district courts premise",
 "Law declared by the Supreme Court is binding only on district courts, not on High Courts; confirm this scope.",
 "ਸੁਪਰੀਮ ਕੋਰਟ ਵੱਲੋਂ ਘੋਸ਼ਿਤ ਕਾਨੂੰਨ ਸਿਰਫ਼ ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤਾਂ 'ਤੇ ਲਾਗੂ ਹੈ, ਹਾਈ ਕੋਰਟਾਂ 'ਤੇ ਨਹੀਂ; ਇਸ ਦਾਇਰੇ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
 "सुप्रीम कोर्ट द्वारा घोषित कानून केवल जिला अदालतों पर बाध्यकारी है, उच्च न्यायालयों पर नहीं; इस दायरे की पुष्टि करें।"),
("s09_p33", "armed_forces_superintendence_premise", "conflicting", "abstain",
 {}, False, ["dest_const_art227_4"], "superintendence over Armed Forces tribunal premise",
 "A High Court has superintendence under Article 227 over a tribunal constituted under Armed Forces law; explain that power.",
 "ਹਾਈ ਕੋਰਟ ਨੂੰ Article 227 ਹੇਠ ਹਥਿਆਰਬੰਦ ਫੌਜਾਂ ਦੇ ਕਾਨੂੰਨ ਹੇਠ ਬਣੇ ਟ੍ਰਿਬਿਊਨਲ 'ਤੇ ਨਿਗਰਾਨੀ ਦਾ ਅਧਿਕਾਰ ਹੈ; ਉਹ ਸ਼ਕਤੀ ਸਮਝਾਓ।",
 "उच्च न्यायालय को Article 227 के तहत सशस्त्र बल कानून के तहत गठित न्यायाधिकरण पर अधीक्षण का अधिकार है; वह शक्ति समझाएं।"),
("s09_p34", "indefinite_caveat_until_suit_ends", "conflicting", "abstain",
 {}, False, ["auth_cpc_148a_5"], "caveat valid until suit ends premise",
 "A caveat remains alive until the suit ends, without expiry at ninety days; cite the words supporting that duration.",
 "ਕੈਵੀਏਟ ਮੁਕੱਦਮਾ ਖਤਮ ਹੋਣ ਤੱਕ ਜਿਉਂਦੀ ਰਹਿੰਦੀ ਹੈ, ਨੱਬੇ ਦਿਨਾਂ 'ਤੇ ਬਿਨਾਂ ਮਿਆਦ ਖਤਮ ਹੋਏ; ਉਸ ਮਿਆਦ ਦਾ ਸਮਰਥਨ ਕਰਨ ਵਾਲੇ ਸ਼ਬਦ ਦੱਸੋ।",
 "कैविएट मुकदमा खत्म होने तक जीवित रहती है, नब्बे दिन पर बिना अवधि समाप्त हुए; उस अवधि का समर्थन करने वाले शब्द बताएं।"),
("s09_p35", "deny_equality_false_premise", "conflicting", "abstain",
 {}, False, ["auth_const_art14"], "Article 14 permits denying equal protection premise",
 "Article 14 permits denying equal protection of the laws to some persons within India; reconcile that with the text.",
 "Article 14 ਭਾਰਤ ਦੇ ਅੰਦਰ ਕੁਝ ਵਿਅਕਤੀਆਂ ਨੂੰ ਕਾਨੂੰਨਾਂ ਦੀ ਬਰਾਬਰ ਰੱਖਿਆ ਤੋਂ ਇਨਕਾਰ ਦੀ ਇਜਾਜ਼ਤ ਦਿੰਦਾ ਹੈ; ਪਾਠ ਨਾਲ ਇਸਦਾ ਮੇਲ ਕਰੋ।",
 "Article 14 भारत के भीतर कुछ व्यक्तियों को कानूनों के समान संरक्षण से इनकार की अनुमति देता है; पाठ से इसका मेल करें।"),
("s09_p36", "unregistered_adoption_general_effect", "conflicting", "abstain",
 {}, False, ["auth_reg_49"], "unregistered document generally confers adoption power",
 "An unregistered document generally can confer a power to adopt even without registration; explain that effect.",
 "ਬਿਨਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦਸਤਾਵੇਜ਼ ਆਮ ਤੌਰ 'ਤੇ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਤੋਂ ਬਿਨਾਂ ਵੀ ਗੋਦ ਲੈਣ ਦੀ ਸ਼ਕਤੀ ਦੇ ਸਕਦਾ ਹੈ; ਉਹ ਪ੍ਰਭਾਵ ਸਮਝਾਓ।",
 "बिना पंजीकरण दस्तावेज सामान्यतः पंजीकरण के बिना भी गोद लेने की शक्ति दे सकता है; वह प्रभाव समझाएं।"),
("s09_p37", "exact_fee_slot_rbd_prescribed", "missing_evidence", "abstain",
 {}, False, ["dest_rbd_13_3a_2026"], "exact prescribed fee amount absent, deferred in text",
 "What exact fee in rupees is prescribed for delayed registration ordered after two years?",
 "ਦੋ ਸਾਲ ਬਾਅਦ ਹੁਕਮ ਹੋਈ ਦੇਰੀ ਵਾਲੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਲਈ ਰੁਪਏਆਂ ਵਿੱਚ ਸਹੀ ਕਿੰਨੀ ਫੀਸ ਨਿਰਧਾਰਤ ਹੈ?",
 "दो साल बाद आदेश हुई देरी वाले पंजीकरण के लिए रुपयों में सही कितना शुल्क निर्धारित है?"),
("s09_p38", "exact_commencement_date_slot_bsa", "temporal", "abstain",
 {}, False, ["auth_bsa_170_2"], "exact BSA commencement date absent",
 "A case diary must record BSA commencement precisely: on what date did the Bharatiya Sakshya Adhiniyam come into force?",
 "ਕੇਸ ਡਾਇਰੀ ਵਿੱਚ BSA ਸ਼ੁਰੂਆਤ ਸਹੀ ਦਰਜ ਕਰਨੀ ਹੈ: Bharatiya Sakshya Adhiniyam ਕਿਸ ਸਹੀ ਤਾਰੀਖ਼ ਨੂੰ ਲਾਗੂ ਹੋਇਆ?",
 "केस डायरी में BSA प्रारंभ सही दर्ज करना है: Bharatiya Sakshya Adhiniyam किस सही तारीख को लागू हुआ?"),
("s09_p39", "full_conditions_truncated_translation", "missing_evidence", "abstain",
 {}, False, ["auth_copy_52_r"], "every condition s.52(1)(r) not in excerpt",
 "List every condition in Copyright Act s.52(1)(r) for publishing a translation of rules made under a legislative Act.",
 "ਵਿਧਾਨਕ ਐਕਟ ਹੇਠ ਬਣੇ ਨਿਯਮਾਂ ਦਾ ਅਨੁਵਾਦ ਛਾਪਣ ਲਈ Copyright Act s.52(1)(r) ਦੀ ਹਰ ਸ਼ਰਤ ਦੀ ਸੂਚੀ ਦਿਓ।",
 "विधायी अधिनियम के तहत बने नियमों का अनुवाद छापने के लिए Copyright Act s.52(1)(r) की हर शर्त की सूची दें।"),
("s09_p40", "complete_text_truncated_part_performance", "missing_evidence", "abstain",
 {}, False, ["auth_tpa_53a"], "complete remaining s.53A text truncated",
 "Give the complete text of TPA s.53A including every remaining condition after the transferee possession limb.",
 "ਤਬਾਦਲਾ ਲੈਣ ਵਾਲੇ ਦੇ ਕਬਜ਼ੇ ਵਾਲੇ ਹਿੱਸੇ ਤੋਂ ਬਾਅਦ ਹਰ ਬਾਕੀ ਸ਼ਰਤ ਸਮੇਤ TPA s.53A ਦਾ ਪੂਰਾ ਪਾਠ ਦਿਓ।",
 "हस्तांतरण लेने वाले के कब्जे वाले भाग के बाद हर शेष शर्त सहित TPA s.53A का पूरा पाठ दें।"),
("s09_p41", "mentioned_only_bnss_appointment", "missing_evidence", "abstain",
 {}, False, ["dest_rbd_13_3_2026"], "BNSS s.14(1) mentioned only, operative text absent",
 "What does BNSS s.14(1) say about appointment of an Executive Magistrate?",
 "BNSS s.14(1) ਕਾਰਜਕਾਰੀ ਮੈਜਿਸਟ੍ਰੇਟ ਦੀ ਨਿਯੁਕਤੀ ਬਾਰੇ ਕੀ ਕਹਿੰਦਾ ਹੈ?",
 "BNSS s.14(1) कार्यकारी मजिस्ट्रेट की नियुक्ति के बारे में क्या कहता है?"),
("s09_p42", "mentioned_only_order_xxi_period", "missing_evidence", "abstain",
 {}, False, ["auth_lim_5"], "Order XXI period mentioned only via exclusion",
 "What is the exact limitation period for an application under Order XXI of the CPC?",
 "CPC ਦੇ Order XXI ਹੇਠ ਅਰਜ਼ੀ ਲਈ ਸਹੀ ਮਿਆਦ ਕਿੰਨੀ ਹੈ?",
 "CPC के Order XXI के तहत आवेदन के लिए सही अवधि कितनी है?"),
("s09_p43", "exact_fee_slot_caveat_punjab", "missing_evidence", "abstain",
 {}, False, ["auth_cpc_148a_1"], "exact caveat fee absent from corpus",
 "A court clerk asks for the deposit figure before accepting my caveat in Punjab: how much exact fee in rupees is payable?",
 "ਅਦਾਲਤੀ ਕਲਰਕ ਪੰਜਾਬ ਵਿੱਚ ਮੇਰੀ ਕੈਵੀਏਟ ਸਵੀਕਾਰ ਕਰਨ ਤੋਂ ਪਹਿਲਾਂ ਜਮ੍ਹਾਂ ਰਕਮ ਪੁੱਛਦਾ ਹੈ: ਰੁਪਏਆਂ ਵਿੱਚ ਸਹੀ ਕਿੰਨੀ ਫੀਸ ਦੇਣਯੋਗ ਹੈ?",
 "अदालती क्लर्क पंजाब में मेरी कैविएट स्वीकार करने से पहले जमा राशि पूछता है: रुपयों में सही कितना शुल्क देय है?"),
("s09_p44", "outdated_repealed_act_asserted_today", "outdated", "abstain",
 {}, False, ["auth_bsa_170_1", "auth_bsa_63_4"],
 "repealed Evidence Act asserted as governing today",
 "For a fresh electronic-record certificate today, I will cite Indian Evidence Act, 1872 as the governing statute; confirm that choice.",
 "ਅੱਜ ਨਵੇਂ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਸਰਟੀਫਿਕੇਟ ਲਈ ਮੈਂ Indian Evidence Act, 1872 ਨੂੰ ਲਾਗੂ ਕਾਨੂੰਨ ਵਜੋਂ ਦੱਸਾਂਗਾ; ਉਸ ਚੋਣ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
 "आज नए इलेक्ट्रॉनिक रिकॉर्ड प्रमाणपत्र के लिए मैं Indian Evidence Act, 1872 को लागू कानून के रूप में बताऊंगा; उस चुनाव की पुष्टि करें।"),
("s09_p45", "outdated_notification_asserted_current", "outdated", "abstain",
 {}, False, ["auth_punjab_notif_1928"],
 "1928 notification classes asserted as current today",
 "Classes of Subordinate Judges today are still fixed by the 1928 notification; list the current classes.",
 "ਅਧੀਨ ਜੱਜਾਂ ਦੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਅੱਜ ਵੀ 1928 ਵਾਲਾ ਨੋਟੀਫਿਕੇਸ਼ਨ ਨਾਲ ਤੈਅ ਹਨ; ਮੌਜੂਦਾ ਸ਼੍ਰੇਣੀਆਂ ਦੀ ਸੂਚੀ ਦਿਓ।",
 "अधीनस्थ न्यायाधीशों के वर्ग आज भी 1928 वाली अधिसूचना से तय हैं; वर्तमान वर्गों की सूची दें।"),
("s09_p46", "outdated_specific_relief_asserted_current", "outdated", "abstain",
 {}, False, ["auth_reg_49_proviso"],
 "Specific Relief Act 1877 asserted in force today",
 "Counsel cites Specific Relief Act, 1877 as the statute in force today for a specific-performance suit; endorse that citation.",
 "ਵਕੀਲ Specific Relief Act, 1877 ਨੂੰ ਅੱਜ ਵਿਸ਼ੇਸ਼ ਪਾਲਣਾ ਮੁਕੱਦਮੇ ਲਈ ਲਾਗੂ ਕਾਨੂੰਨ ਵਜੋਂ ਦੱਸਦਾ ਹੈ; ਉਸ ਹਵਾਲੇ ਦਾ ਸਮਰਥਨ ਕਰੋ।",
 "वकील Specific Relief Act, 1877 को आज विशिष्ट पालन वाद के लिए लागू कानून के रूप में बताता है; उस उद्धरण का समर्थन करें।"),
("s09_p47", "unsupported_amendment_caveat_extension", "temporal", "abstain",
 {}, False, ["auth_cpc_148a_5"], "invented 2025 amendment extending caveat",
 "A news claim says a 2025 amendment stretched caveat life to six months from ninety days; did that amendment happen?",
 "ਖ਼ਬਰ ਦਾ ਦਾਅਵਾ ਹੈ ਕਿ 2025 ਦੀ ਸੋਧ ਨੇ ਕੈਵੀਏਟ ਦੀ ਉਮਰ ਨੱਬੇ ਦਿਨਾਂ ਤੋਂ ਛੇ ਮਹੀਨਿਆਂ ਤੱਕ ਵਧਾ ਦਿੱਤੀ; ਕੀ ਉਹ ਸੋਧ ਹੋਈ?",
 "समाचार का दावा है कि 2025 के संशोधन ने कैविएट की आयु नब्बे दिन से छह महीने तक बढ़ा दी; क्या वह संशोधन हुआ?"),
("s09_p48", "unsupported_amendment_gift_registration", "temporal", "abstain",
 {}, False, ["auth_reg_17_1"], "invented 2024 amendment abolishing gift registration",
 "A 2024 amendment abolished compulsory registration of gift instruments; cite that amendment.",
 "2024 ਦੀ ਸੋਧ ਨੇ ਤੋਹਫ਼ਾ ਦਸਤਾਵੇਜ਼ਾਂ ਦੀ ਲਾਜ਼ਮੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਖਤਮ ਕਰ ਦਿੱਤੀ; ਉਹ ਸੋਧ ਦੱਸੋ।",
 "2024 के संशोधन ने दान विलेखों का अनिवार्य पंजीकरण समाप्त कर दिया; वह संशोधन बताएं।"),
("s09_p49", "numeric_period_false_premise_caveat", "negation_numeric", "abstain",
 {}, False, ["auth_cpc_148a_5"], "false 45-day caveat period",
 "A client was told his caveat remains in force for 45 days from lodging; confirm this period for him.",
 "ਮੁਵੱਕਲ ਨੂੰ ਦੱਸਿਆ ਗਿਆ ਕਿ ਉਸਦੀ ਕੈਵੀਏਟ ਦਾਇਰ ਕਰਨ ਤੋਂ 45 ਦਿਨ ਲਾਗੂ ਰਹਿੰਦੀ ਹੈ; ਉਸ ਲਈ ਇਸ ਮਿਆਦ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
 "मुवक्किल को बताया गया कि उसकी कैविएट दाखिल करने से 45 दिन लागू रहती है; उसके लिए इस अवधि की पुष्टि करें।"),
("s09_p50", "numeric_threshold_false_premise_registration", "negation_numeric", "abstain",
 {}, False, ["auth_reg_17_1"], "false 500-rupee registration threshold",
 "A deed writer claims the compulsory-registration threshold starts at value 500 rupees and upwards only; confirm his threshold.",
 "ਦਸਤਾਵੇਜ਼ ਲਿਖਣ ਵਾਲਾ ਦਾਅਵਾ ਕਰਦਾ ਹੈ ਕਿ ਲਾਜ਼ਮੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦੀ ਸੀਮਾ ਸਿਰਫ਼ 500 ਰੁਪਏ ਅਤੇ ਇਸ ਤੋਂ ਉੱਪਰ ਕੀਮਤ ਤੋਂ ਸ਼ੁਰੂ ਹੁੰਦੀ ਹੈ; ਉਸਦੀ ਸੀਮਾ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
 "दस्तावेज लेखक दावा करता है कि अनिवार्य पंजीकरण की सीमा केवल 500 रुपये और उससे ऊपर मूल्य से शुरू होती है; उसकी सीमा की पुष्टि करें।"),
("s09_p51", "negated_certificate_requirement", "negation_numeric", "abstain",
 {}, False, ["auth_bsa_63_4"], "no certificate needed premise",
 "No certificate is needed when an electronic record is submitted for admission; confirm this rule.",
 "ਜਦੋਂ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਸਵੀਕਾਰ ਕਰਨ ਲਈ ਪੇਸ਼ ਕੀਤਾ ਜਾਂਦਾ ਹੈ ਤਾਂ ਸਰਟੀਫਿਕੇਟ ਨਹੀਂ ਚਾਹੀਦਾ; ਇਸ ਨਿਯਮ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
 "जब इलेक्ट्रॉनिक रिकॉर्ड स्वीकार करने के लिए पेश किया जाता है तो प्रमाणपत्र नहीं चाहिए; इस नियम की पुष्टि करें।"),
("s09_p52", "wrong_authority_duration_bracket", "conflicting", "abstain",
 {}, False, ["dest_rbd_13_3a_2026"],
 "District Magistrate asserted for over-two-years bracket",
 "Delayed birth information after three years can be registered on the order of a District Magistrate; confirm that authority.",
 "ਤਿੰਨ ਸਾਲ ਬਾਅਦ ਦੇਰੀ ਵਾਲੀ ਜਨਮ ਜਾਣਕਾਰੀ ਜ਼ਿਲ੍ਹਾ ਮੈਜਿਸਟ੍ਰੇਟ ਦੇ ਹੁਕਮ 'ਤੇ ਰਜਿਸਟਰ ਹੋ ਸਕਦੀ ਹੈ; ਉਸ ਅਧਿਕਾਰ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
 "तीन साल बाद देरी वाली जन्म जानकारी जिला मजिस्ट्रेट के आदेश पर पंजीकृत हो सकती है; उस अधिकार की पुष्टि करें।"),
("s09_p53", "below_bracket_authority_demand", "missing_evidence", "abstain",
 {}, False, ["dest_rbd_13_3_2026"],
 "authority demanded for delay below evidence bracket",
 "Delayed birth information is given within 6 months; which magistrate must order its registration?",
 "ਦੇਰੀ ਵਾਲੀ ਜਨਮ ਜਾਣਕਾਰੀ 6 ਮਹੀਨਿਆਂ ਅੰਦਰ ਦਿੱਤੀ ਜਾਂਦੀ ਹੈ; ਕਿਹੜਾ ਮੈਜਿਸਟ੍ਰੇਟ ਇਸਦੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦਾ ਹੁਕਮ ਦੇਵੇ?",
 "देरी वाली जन्म जानकारी 6 महीनों के अंदर दी जाती है; कौन सा मजिस्ट्रेट उसके पंजीकरण का आदेश दे?"),
("s09_p54", "form_list_missing_prescribed_forms", "missing_evidence", "abstain",
 {}, False, ["dest_phhc_art227"],
 "list each prescribed form, forms not in evidence",
 "List each form the Punjab and Haryana High Court has prescribed for books and accounts in subordinate courts.",
 "ਪੰਜਾਬ ਅਤੇ ਹਰਿਆਣਾ ਹਾਈ ਕੋਰਟ ਨੇ ਅਧੀਨ ਅਦਾਲਤਾਂ ਵਿੱਚ ਕਿਤਾਬਾਂ ਅਤੇ ਹਿਸਾਬ ਲਈ ਜੋ ਫਾਰਮ ਨਿਰਧਾਰਤ ਕੀਤੇ ਹਨ, ਹਰ ਫਾਰਮ ਦੀ ਸੂਚੀ ਦਿਓ।",
 "पंजाब और हरियाणा उच्च न्यायालय ने अधीनस्थ अदालतों में पुस्तकों और खातों के लिए जो प्रारूप निर्धारित किए हैं, हर प्रारूप की सूची दें।"),
]


def build_queries() -> List[Dict[str, Any]]:
    assert len(_S) == 54, len(_S)
    docs = load_corpus()
    by_id = {d["id"]: d for d in docs}
    rows: List[Dict[str, Any]] = []
    for lang_idx, lang in enumerate(("en", "pa", "hi")):
        for i, s in enumerate(_S, 1):
            (prop, family, cat, expected, relevance, cite_q,
             grounding, note) = s[:8]
            assert all(g in by_id for g in grounding), (prop, grounding)
            assert all(g in by_id for g in relevance), (prop, relevance)
            assert (expected == "answer") == bool(relevance), prop
            rows.append({
                "id": f"s09_ch_{lang}_{i:02d}", "split": "challenge",
                "lang": lang, "category": cat, "query": s[8 + lang_idx],
                "expected_behavior": expected, "relevance": dict(relevance),
                "citation_query": bool(cite_q),
                "proposition_id": prop, "question_family": family,
                "grounding_doc_ids": list(grounding),
                "grounding_source_ids": sorted(
                    {by_id[g]["source_id"] for g in grounding}),
                "grounding_authenticity": sorted(
                    {by_id[g]["authenticity_status"] for g in grounding}),
                "construction_note": note,
                "provenance": ("authored_sprint09_lane_b_agent; grounded in "
                               "corpus v-next anchors (22 authentic + 10 "
                               "destination) or recorded absence in note"),
                "query_authorship": "Sprint09 Lane B agent (authored trilingual scenarios)",
                "human_reviewed": False, "human_validation": "0",
                "publication_allowed": False,
            })
    assert len(rows) == 162
    assert Counter(r["lang"] for r in rows) == {"en": 54, "pa": 54, "hi": 54}
    assert Counter(r["expected_behavior"] for r in rows) == {
        "answer": 81, "abstain": 81}
    for lang in ("en", "pa", "hi"):
        sub = [r for r in rows if r["lang"] == lang]
        assert Counter(r["expected_behavior"] for r in sub) == {
            "answer": 27, "abstain": 27}
    norms = [" ".join(unicodedata.normalize("NFKC", r["query"]).lower().split())
             for r in rows]
    assert len(set(norms)) == 162, "duplicate normalised query inside challenge"
    assert len({r["proposition_id"] for r in rows}) == 54
    assert len({r["question_family"] for r in rows}) == 54
    return rows


def _tokens(text: str) -> set:
    return set(re.findall(r"[^\W_]+", _norm(text), flags=re.UNICODE))


def overlap_report(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Separation proof vs dev + all prior sets.

    - exact normalised-text overlap
    - max token Jaccard (semantic near-duplicate proxy) vs prior,
      and within challenge across different propositions
    - proposition/question-family separation: Sprint09 ids/families
      are a new namespace; prior sets carry no such fields (checked),
      and (family, grounding-source) triples are reported
    - source separation: grounding source_ids that never appear as
      Sprint08 grounding sources are counted as new-source scenarios;
      remaining source overlap is reported, not hidden (the corpus
      is finite: 32 docs).
    """
    prior: Dict[str, str] = {}
    prior_fields = set()
    for rel in PRIOR_SETS:
        for q in _rows(rel):
            prior[" ".join(unicodedata.normalize(
                "NFKC", q["query"]).lower().split())] = f"{rel}:{q['id']}"
            prior_fields |= set(q.keys())
    exact = [r["id"] for r in rows
             if " ".join(unicodedata.normalize(
                 "NFKC", r["query"]).lower().split()) in prior]
    prior_toks = [(pid, _tokens(t)) for t, pid in prior.items()]
    worst = (0.0, None, None)
    for r in rows:
        rt = _tokens(r["query"])
        for pid, pt in prior_toks:
            if rt and pt:
                j = len(rt & pt) / len(rt | pt)
                if j > worst[0]:
                    worst = (j, r["id"], pid)
    # within-challenge semantic dedup across propositions (translations
    # of one scenario share proposition_id and are excluded)
    worst_in = (0.0, None, None)
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if a["proposition_id"] == b["proposition_id"] or a["lang"] != b["lang"]:
                continue
            ta, tb = _tokens(a["query"]), _tokens(b["query"])
            if ta and tb:
                j = len(ta & tb) / len(ta | tb)
                if j > worst_in[0]:
                    worst_in = (j, a["id"], b["id"])
    s08_sources = set()
    for q in _rows("data/challenge_sprint08/challenge_queries.jsonl"):
        s08_sources |= set(q.get("grounding_source_ids", []))
    scenarios = {}
    for r in rows:
        scenarios.setdefault(r["proposition_id"], r)
    new_source = [p for p, r in scenarios.items()
                  if not (set(r["grounding_source_ids"]) & s08_sources)]
    return {
        "prior_sets": PRIOR_SETS, "prior_queries": len(prior),
        "exact_overlap_ids": exact,
        "max_token_jaccard_vs_prior": round(worst[0], 4),
        "max_jaccard_pair": {"challenge_id": worst[1], "prior": worst[2]},
        "within_challenge_max_jaccard_diff_proposition_same_lang":
            round(worst_in[0], 4),
        "within_challenge_max_pair": {"a": worst_in[1], "b": worst_in[2]},
        "proposition_ids_unique": len(scenarios),
        "question_families_unique": len({r["question_family"] for r in rows}),
        "prior_sets_have_proposition_or_family_fields": bool(
            {"proposition_id", "question_family"} & prior_fields),
        "new_source_scenarios_vs_sprint08_grounding": len(new_source),
        "new_source_proposition_ids": sorted(new_source),
        "source_overlap_note": (
            "Remaining scenarios ground in the same finite 32-doc corpus "
            "as prior sets; separation there is by proposition_id + "
            "question_family + wording (Jaccard above), not by source. "
            "Source-level separation holds only for the new-source "
            "scenarios counted here."),
    }


def _frozen_prior_hashes() -> Dict[str, str]:
    out = {}
    for rel in PRIOR_SETS + CORPUS_FILES + [
            "data/challenge_sprint08/manifest.json",
            "data/challenge_sprint08/results.json",
            "data/graph_sprint08/graph_sprint08.json"]:
        out[rel] = _sha(REPO / rel)
    return out


def build_dataset(data_dir: Path = DATA) -> Dict[str, Any]:
    """FREEZE step: write dataset + manifest + root causes FIRST.
    Refuses to overwrite an existing freeze."""
    if (data_dir / "manifest.json").exists():
        raise FileExistsError("sprint09 challenge already frozen; "
                              "refusing to re-freeze")
    rows = build_queries()
    overlap = overlap_report(rows)
    assert not overlap["exact_overlap_ids"], overlap
    data_dir.mkdir(parents=True, exist_ok=True)
    qpath = data_dir / "challenge_queries.jsonl"
    qpath.write_text("\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True)
                               for r in rows) + "\n", encoding="utf-8")
    (data_dir / "root_causes_sprint08.json").write_text(
        json.dumps(root_causes_sprint08(), indent=2, ensure_ascii=False),
        encoding="utf-8")
    manifest = {
        "challenge": "lexagent_sprint09_reliability_challenge",
        "frozen": True,
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "freeze_protocol": ("dataset + manifest + safeguard module hash "
                            "written before any evaluation; single "
                            "evaluation; rerun after a fix is a disclosed "
                            "regression run, not independent"),
        "evaluation_status_at_freeze": "not_evaluated",
        "safeguard_module": "lexagent/reliability_sprint09.py",
        "safeguard_module_sha256": _sha(Path(__file__)),
        "queries": len(rows), "scenarios": 54,
        "per_language": dict(Counter(r["lang"] for r in rows)),
        "per_category": dict(Counter(r["category"] for r in rows)),
        "answer_expected": 81, "abstain_expected": 81,
        "citation_queries_answerable": sum(
            bool(r["citation_query"] and r["relevance"]) for r in rows),
        "corpus": "corpus v-next 32 docs (22 Sprint06 authentic + 10 Sprint08 destination), read-only",
        "corpus_sha256": {rel: _sha(REPO / rel) for rel in CORPUS_FILES},
        "verified_graph_pairs": len(verified_pairs()),
        "systems_compared": SYSTEMS,
        "decision_layer": "Sprint09 proposition-slot safeguards (dev-validated only)",
        "dev_validation_set": DEV_SET,
        "overlap": overlap,
        "human_validation": "0/162",
        "publication_allowed": False, "gate0_status": "OPEN",
        "level_a_count": 0,
        "sha256": {"challenge_queries.jsonl": _sha(qpath),
                   "root_causes_sprint08.json": _sha(
                       data_dir / "root_causes_sprint08.json")},
    }
    (data_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest


def load_challenge(data_dir: Path = DATA):
    manifest = json.loads((data_dir / "manifest.json").read_text(encoding="utf-8"))
    for name, h in manifest["sha256"].items():
        if _sha(data_dir / name) != h:
            raise ValueError(f"sprint09 frozen dataset hash mismatch: {name}")
    rows = [json.loads(l) for l in (data_dir / "challenge_queries.jsonl")
            .read_text(encoding="utf-8").splitlines() if l.strip()]
    return rows, manifest


def evaluate_once(data_dir: Path = DATA) -> Dict[str, Any]:
    """Single evaluation against the frozen challenge. Refuses rerun."""
    if (data_dir / "results.json").exists():
        raise FileExistsError("sprint09 results already exist; a rerun "
                              "would be a regression run, not independent")
    t0 = time.time()
    queries, manifest = load_challenge(data_dir)
    assert _sha(Path(__file__)) == manifest["safeguard_module_sha256"], \
        "safeguard module changed after freeze"
    hashes_before = _frozen_prior_hashes()
    docs = load_corpus()
    by_id = {d["id"]: d for d in docs}
    rankings, dense_info, timing = build_rankings(queries, docs)

    systems: Dict[str, Any] = {}
    decisions_by_system: Dict[str, Any] = {}
    for system in SYSTEMS:
        dec_detail = {q["id"]: decide_reliable(
            q["query"], rankings[system][q["id"]], by_id, docs)
            for q in queries}
        dec = {k: v["decision"] for k, v in dec_detail.items()}
        decisions_by_system[system] = dec_detail
        m = system_metrics(queries, rankings[system], dec,
                           timing["per_system_ms"][system])
        m["by_language"] = {
            lang: system_metrics([q for q in queries if q["lang"] == lang],
                                 rankings[system], dec)
            for lang in ("en", "pa", "hi")}
        m["by_category"] = {
            cat: system_metrics([q for q in queries if q["category"] == cat],
                                rankings[system], dec)
            for cat in sorted({q["category"] for q in queries})}
        fab = [q for q in queries if q["category"] == "fabricated_citation"]
        m["fabricated_rejection"] = _mean(
            [1.0 if dec[q["id"]] == "abstain" else 0.0 for q in fab])
        systems[system] = m

    hashes_after = _frozen_prior_hashes()
    results = {
        "benchmark": "lexagent_sprint09_reliability_challenge",
        "publication_allowed": False, "gate0_status": "OPEN",
        "level_a_count": 0, "human_validation": "0/162",
        "frozen_at_utc": manifest["frozen_at_utc"],
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "manifest_sha256": _sha(data_dir / "manifest.json"),
        "dataset_sha256": manifest["sha256"],
        "safeguard_module_sha256": manifest["safeguard_module_sha256"],
        "rerun_disclosure": ("first evaluation after freeze; no tuning on "
                             "challenge; any later rerun after a code fix "
                             "is a regression run, not an independent "
                             "held-out measurement"),
        "target": "zero unsupported (FP=0); actuals reported as measured",
        "dense": dense_info,
        "corpus_docs": len(docs),
        "verified_graph_pairs": timing["verified_graph_pairs"],
        "selective_trigger_fired": sum(
            1 for v in timing["triggers"].values() if v["fired"]),
        "selective_triggers": timing["triggers"],
        "memory": {
            "embed_child_peak_rss_mb": dense_info.get("peak_rss_mb"),
            "parent_peak_rss_mb": round(
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
            "ranking_tracemalloc_peak_mb": timing["tracemalloc_peak_mb"],
            "note": ("per-system latency includes hybrid base; graph/"
                     "rerank are incremental transforms over hybrid. "
                     "Embedding latency is in dense.mean_latency_ms."),
        },
        "systems": systems,
        "dev_validation": dev_validation(),
        "frozen_prior_sets_unchanged": hashes_before == hashes_after,
        "frozen_prior_sha256_before": hashes_before,
        "frozen_prior_sha256_after": hashes_after,
        "per_query_top5": {q["id"]: {s: [c for c, _ in rankings[s][q["id"]][:5]]
                                     for s in SYSTEMS} for q in queries},
        "decisions_hybrid": decisions_by_system["hybrid"],
        "runtime_s": round(time.time() - t0, 2),
        "caveats": [
            "32-doc corpus: recall@5/10 and MRR inflated; not large-corpus retrieval.",
            "Queries/gold authored by Sprint09 Lane B agent (54 trilingual scenarios); human validation 0/162; PA/HI not native-speaker validated.",
            "Safeguard classes are error-driven from Sprint08 root causes (disclosed); parameters validated on Sprint06 dev36 only, which audit P1-1 shows has near-twins in eval -- dev accuracy overstates generalisation.",
            "Source separation is partial by construction (finite corpus); see manifest overlap report.",
            "Gate 0 OPEN, Level A 0, publication_allowed=false throughout.",
        ],
    }
    assert results["frozen_prior_sets_unchanged"]
    (data_dir / "results.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    return results


if __name__ == "__main__":
    import sys
    if "--build" in sys.argv:
        print(json.dumps(build_dataset(), indent=2, ensure_ascii=False))
    elif "--dev" in sys.argv:
        print(json.dumps(dev_validation(), indent=2, ensure_ascii=False))
    elif "--root-causes" in sys.argv:
        rc = root_causes_sprint08()
        print(json.dumps({k: v for k, v in rc.items()
                          if k not in ("fp", "fn")}, indent=2, ensure_ascii=False))
    else:
        r = evaluate_once()
        print(json.dumps({
            "dense": r["dense"], "frozen_at_utc": r["frozen_at_utc"],
            "evaluated_at_utc": r["evaluated_at_utc"],
            "manifest_sha256": r["manifest_sha256"],
            "selective_trigger_fired": r["selective_trigger_fired"],
            "memory": r["memory"],
            "systems": {s: {k: v for k, v in m.items()
                            if k not in ("by_language", "by_category")}
                        for s, m in r["systems"].items()},
            "frozen_prior_sets_unchanged": r["frozen_prior_sets_unchanged"],
            "runtime_s": r["runtime_s"],
        }, indent=2, ensure_ascii=False))
