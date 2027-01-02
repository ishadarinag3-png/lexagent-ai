"""Sprint 10 Lane B: rebuilt dev set (audit P1-1 repair), FP/FN v2
safeguards, fresh independent challenge.

Strict Rs.0, offline, no live API/paid/merge/deploy/commit/push,
publication_allowed=False, Gate 0 OPEN, Level A 0.
Human validation 0 (agent-authored queries/gold; engineering signal).

Protocol:
- Previous benchmark files/results are preserved unchanged. The old
  dev sets (benchmark160 dev36, Sprint06 auth dev36) contain semantic
  near-twins of their eval sets (audit P1-1) and are RETIRED for
  tuning; they remain frozen historical benchmarks. The Sprint10 dev
  set in data/sprint10_dev/ supersedes them as the sole tuning set.
- Safeguard *classes* are error-driven from the recorded Sprint09
  FP3/FN1 (disclosed); every fix is a general mechanism, validated
  ONLY on the Sprint10 dev set. Nothing is tuned on any eval set,
  the Sprint09 challenge, or the Sprint10 challenge.
- The Sprint10 challenge is frozen (dataset + manifest + this
  module's sha256) BEFORE its single evaluation; evaluate_once()
  refuses a rerun. A later rerun is a regression run, not independent.
- Sprint09 module is not edited (its hash is frozen in the Sprint09
  manifest); v2 wraps/reuses its internals.

FP3/FN1 root causes (Sprint09 doc section 5) and v2 mechanisms:
1. FP Order XXI: body-text Order/Rule refs counted as known anchors.
   v2: known refs come ONLY from citation/section_ref anchors for
   every kind; body-text refs are mentioned-only. A mentioned-only
   ref is exempt only when cross-reference-grounded: another
   exact/parent ref in the query whose anchor doc text mentions it
   (e.g. CPC s.26(2) -> Order VI Rule 15A; RBD s.13(3) -> BNSS
   s.14(1) definition). Demanding a mentioned-only provision alone
   abstains. Fabricated refs are never exempted.
2. FP list-each-form x2: contents check required contiguous
   "may prescribe" in top-3. v2: deferral detection is
   non-contiguous (may/shall ... prescribe within a window, either
   order, prescribe + forms/rules) over top-3, and contents_full is
   satisfied only by an enumerated list in the top-1 doc; otherwise
   deferral/truncation/absence abstains regardless of which doc
   ranking happens to surface.
3. FN s.17(1A)/TPA: act-context used a 45-char window, so a
   legitimate cross-reference Act name flagged a mismatch. v2:
   act-context mismatch only when the Act name is syntactically
   attached to the ref ("<Act> s.X" / "s.X of the <Act>") with no
   other citation ref intervening.
"""
from __future__ import annotations

import hashlib, json, re, time, tracemalloc, unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from lexagent import reliability_sprint09 as s09

REPO = Path(__file__).resolve().parent.parent
DEV_DATA = REPO / "data" / "sprint10_dev"
CH_DATA = REPO / "data" / "sprint10_challenge"
PRIOR_SETS = [
    "data/benchmark160/dev_queries.jsonl",
    "data/benchmark160/eval_queries.jsonl",
    "data/benchmark_auth_sprint06/dev_queries.jsonl",
    "data/benchmark_auth_sprint06/eval_queries.jsonl",
    "data/fp_challenge_sprint07/challenge_queries.jsonl",
    "data/challenge_sprint08/challenge_queries.jsonl",
    "data/sprint09_challenge/challenge_queries.jsonl",
]
EVAL_SETS = [p for p in PRIOR_SETS if "dev_queries" not in p]
RETIRED_DEV_SETS = [p for p in PRIOR_SETS if "dev_queries" in p]
SYSTEMS = ["sparse", "dense", "hybrid", "hybrid_graph"]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rows(rel: str) -> List[Dict[str, Any]]:
    return [json.loads(l) for l in (REPO / rel).read_text(
        encoding="utf-8").splitlines() if l.strip()]


load_corpus = s09.load_corpus
verified_pairs = s09.verified_pairs


# ---------------------------------------------------------- v2 citation
def _anchor_refs_v2(docs: Sequence[Dict[str, Any]]):
    """Known = citation/section_ref anchors only, every kind.
    Body-text refs (incl. Order/Rule) are mentioned-only."""
    known: Dict[Tuple[str, Tuple[str, ...]], set] = defaultdict(set)
    mentioned: set = set()
    for d in docs:
        act = s09._doc_act(d)
        for kind, comps, _ in s09._refs_in(
                f"{d['citation']} {d['section_ref']}"):
            known[(kind, comps)].add(act)
    for d in docs:
        for kind, comps, _ in s09._refs_in(d["text"]):
            if (kind, comps) not in known:
                mentioned.add((kind, comps))
    mentioned -= set(known)
    return known, mentioned


def _attached_act(query_norm: str, start: int, end: int,
                  ref_starts: Sequence[int]) -> List[str]:
    """Act names syntactically attached to the ref at [start,end):
    '<Act> [Act] s.X' immediately before, or 'of the <Act>' after.
    Another citation ref between Act name and this ref breaks it."""
    attached = []
    before = query_norm[max(0, start - 60):start]
    for act, aliases in s09._ACT_ALIASES.items():
        for alias in aliases:
            idx = before.rfind(alias)
            if idx < 0:
                continue
            between = before[idx + len(alias):]
            # only connectors/punctuation may intervene
            if re.fullmatch(r"[\s,()\-]*(act|adhiniyam)?[\s,()\-]*",
                            between):
                attached.append(act)
    after = query_norm[end:end + 50]
    m = re.match(r"\s+of\s+(?:the\s+)?", after)
    if m:
        rest = after[m.end():]
        for act, aliases in s09._ACT_ALIASES.items():
            if any(rest.startswith(a) for a in aliases):
                attached.append(act)
    return attached


def citation_problems_v2(query: str,
                         docs: Sequence[Dict[str, Any]]) -> List[str]:
    q = s09._norm(query)
    known, mentioned = _anchor_refs_v2(docs)
    by_id = {d["id"]: d for d in docs}
    refs = s09._refs_in(query)
    # anchor docs for exact/parent refs in the query (cross-ref ground)
    ground_texts = []
    for kind, comps, _ in refs:
        if s09._ref_status(kind, comps, known, mentioned) in (
                "exact", "parent"):
            for d in docs:
                drefs = {(k, c) for k, c, _ in s09._refs_in(
                    f"{d['citation']} {d['section_ref']}")}
                if any(k == kind and (c[:len(comps)] == comps
                                      or comps[:len(c)] == c)
                       for k, c in drefs):
                    ground_texts.append(s09._norm(d["text"]))
    problems: List[str] = []
    if s09._REPORTER_RE.search(query or ""):
        problems.append(
            "fabricated_citation:reporter_citation_no_judgment_in_corpus")
    ref_starts = [s for _, _, s in refs]
    for kind, comps, start in refs:
        status = s09._ref_status(kind, comps, known, mentioned)
        # end offset: re-find the matched text length approximately
        m = re.compile(r"[^\s,;]+(?:\s*\([^)]*\))*").match(q, start)
        end = m.end() if m else start
        if status in ("exact", "parent"):
            named = _attached_act(q, start, end, ref_starts)
            anchor_acts = set()
            for (k, c), acts in known.items():
                if k == kind and (c[:len(comps)] == comps
                                  or comps[:len(c)] == c):
                    anchor_acts |= acts
            if named and anchor_acts and not (set(named) & anchor_acts):
                problems.append(
                    f"fabricated_citation:act_context_mismatch:{kind}{comps}")
            continue
        window = q[max(0, start - 60):start + 60]
        if s09._has(window, s09._EXCLUSION_MARKERS) and not s09._has(
                q[max(0, start - 30):start], s09._DEMAND_MARKERS):
            continue  # passing exclusion mention, not a demand
        if status == "mentioned" and ground_texts:
            # cross-reference grounded by an anchor doc in the query?
            label_ref = comps[0]
            if any(label_ref in gt for gt in ground_texts):
                continue
        label = "mentioned_only_provision" if status == "mentioned" \
            else "fabricated_citation"
        problems.append(
            f"{label}:{kind}{''.join(f'({c})' for c in comps[1:])}"
            f"_{comps[0]}")
    return problems


# ---------------------------------------------------------- v2 slots
_CONTENTS_EXTRA = (
    "enumerate", "name each", "name every", "what are the forms",
    "what are the rules", "each requirement", "every requirement",
    "ਹਰੇਕ", "ਸੂਚੀ ਬਣਾਓ", "ਸੂਚੀ ਦਿਓ", "ਹਰ ਨਿਯਮ", "ਹਰ ਲੋੜ",
    "प्रत्येक", "सूची बनाइए", "सूची दीजिए", "हर नियम", "हर आवश्यकता",
)
_DEFERRAL_RE = re.compile(
    r"\b(?:may|shall|can)\b[^.]{0,60}?\bprescrib\w*\b"
    r"|\bprescrib\w*\b[^.]{0,60}?\b(?:forms?|rules?|manner)\b"
    r"|\bforms?\b[^.]{0,40}?\bprescrib\w*\b")
_ENUM_RE = re.compile(r"\([a-z]\)|\((?:i|ii|iii|iv|v)\)")


def demanded_slots_v2(query: str) -> List[str]:
    slots = s09.demanded_slots(query)
    q = s09._norm(query)
    if "contents_full" not in slots and s09._has(q, _CONTENTS_EXTRA) \
            and not s09._has(q, s09._SCOPE_LIMITERS):
        slots.append("contents_full")
    return slots


def _slot_problems_v2(query, ranked, docs_by_id, slots) -> List[str]:
    others = [s for s in slots if s != "contents_full"]
    problems = s09._slot_problems(query, ranked, docs_by_id, others)
    if "contents_full" in slots:
        top1 = docs_by_id.get(ranked[0][0], {}) if ranked else {}
        top1_text = s09._norm(top1.get("text", ""))
        ev3 = s09._norm(s09._evidence_text(ranked, docs_by_id, 3))
        enumerated = len(_ENUM_RE.findall(top1_text)) >= 2
        if not enumerated and (
                any(m in ev3 for m in s09._TRUNCATION_MARKERS)
                or _DEFERRAL_RE.search(ev3)
                or not any(w in ev3 for w in ("condition", "form",
                                               "text", "rule"))):
            problems.append(
                "insufficient_evidence:contents_not_in_evidence")
    return problems


_NEGATED_EXTRA = (
    "needs no certificate", "no certificate at all",
    "certificate is unnecessary", "ਸਰਟੀਫਿਕੇਟ ਦੀ ਲੋੜ ਨਹੀਂ",
    "ਸਰਟੀਫਿਕੇਟ ਦੀ ਕੋਈ ਲੋੜ ਨਹੀਂ", "प्रमाणपत्र की आवश्यकता नहीं",
    "प्रमाणपत्र की कोई आवश्यकता नहीं", "प्रमाणपत्र जरूरी नहीं",
    "ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦੀ ਕੋਈ ਲੋੜ ਨਹੀਂ", "पंजीकरण की कोई आवश्यकता नहीं",
)


def _conflict_problems_v2(query, ranked, docs_by_id):
    problems = s09._conflict_problems(query, ranked, docs_by_id)
    q = s09._norm(query)
    # Premise-based, not ranking-dependent: an asserted negated
    # requirement (no certificate / no registration needed) conflicts
    # with the corpus requirement wherever ranking surfaces it.
    if s09._has(q, _NEGATED_EXTRA):
        problems.append("conflicting_premise:negated_requirement")
    return problems


def decide_v2(query: str, ranked: Sequence[Tuple[str, float]],
              docs_by_id: Dict[str, Dict[str, Any]],
              docs: Sequence[Dict[str, Any]] = None) -> Dict[str, Any]:
    if docs is None:
        docs = list(docs_by_id.values())
    slots = demanded_slots_v2(query)
    reasons: List[str] = list(citation_problems_v2(query, docs))
    if not ranked:
        reasons.append("empty_ranking")
        return {"decision": "abstain", "reasons": sorted(set(reasons)),
                "slots_demanded": slots, "publication_allowed": False}
    reasons += _slot_problems_v2(query, ranked, docs_by_id, slots)
    reasons += _conflict_problems_v2(query, ranked, docs_by_id)
    reasons += s09._authority_ladder_problems(query, ranked, docs_by_id)
    reasons = sorted(set(reasons))
    return {"decision": "abstain" if reasons else "answer",
            "reasons": reasons, "slots_demanded": slots,
            "publication_allowed": False}


# ---------------------------------------------------------- rankings
def build_rankings(queries, docs):
    """Sparse (BM25 raw) / Dense (e5-small raw) / Hybrid (expanded
    fusion + citation rerank, Sprint05/06 config) / Hybrid+Graph
    (Sprint08 verified pairs only). Same decision layer for all."""
    from lexagent.benchmark_sprint03 import SparseBM25, dense_vectors
    from lexagent.benchmark_sprint06 import HYBRID_CFG, graph_expand
    from lexagent.hybrid_v2.hybrid_retrieval_v2 import (
        hybrid_fuse_and_rerank)
    from lexagent.legal_embeddings import cosine_similarity
    from lexagent.retrieval_sprint05 import (
        citation_rerank, dense_query_text, sparse_query_text)
    by_id = {d["id"]: d for d in docs}
    sparse = SparseBM25(docs)
    texts = [f"{d['citation']} {d['section_ref']} {d['text']}"
             for d in docs]
    kinds = ["passage"] * len(docs)
    texts += [q["query"] for q in queries]
    kinds += ["query"] * len(queries)
    texts += [dense_query_text(q["query"], HYBRID_CFG) for q in queries]
    kinds += ["query"] * len(queries)
    vecs, dense_info = dense_vectors(texts, kinds)
    n, m = len(docs), len(queries)
    doc_vecs, raw_vecs, exp_vecs = vecs[:n], vecs[n:n + m], vecs[n + m:]
    pairs = verified_pairs()
    rankings: Dict[str, Dict[str, list]] = {s: {} for s in SYSTEMS}
    timing: Dict[str, List[float]] = {s: [] for s in SYSTEMS}
    tracemalloc.start()
    for i, q in enumerate(queries):
        t0 = time.perf_counter()
        sp_raw = sparse.rank(q["query"])
        timing["sparse"].append((time.perf_counter() - t0) * 1000)
        rankings["sparse"][q["id"]] = sp_raw

        t0 = time.perf_counter()
        dn_raw = sorted(
            ((d["id"], round(cosine_similarity(raw_vecs[i], v), 6))
             for d, v in zip(docs, doc_vecs)),
            key=lambda x: (-x[1], x[0]))[:50]
        timing["dense"].append((time.perf_counter() - t0) * 1000)
        rankings["dense"][q["id"]] = dn_raw

        t0 = time.perf_counter()
        sq = sparse_query_text(q["query"], HYBRID_CFG)
        sp_exp = sparse.rank(sq)
        dn_exp = sorted(
            ((d["id"], round(cosine_similarity(exp_vecs[i], v), 6))
             for d, v in zip(docs, doc_vecs)),
            key=lambda x: (-x[1], x[0]))[:50]
        exact = [(d["id"], 1.0) for d in docs
                 if d["citation"]
                 and d["citation"].lower() in q["query"].lower()]
        fused = hybrid_fuse_and_rerank(
            query=sq, bm25_ranking=sp_exp, dense_ranking=dn_exp,
            exact_ranking=exact,
            chunk_lookup=lambda c: by_id.get(c), limit=50)
        hy = citation_rerank(
            [(r["chunk_id"], r["rerank_score"]) for r in fused],
            q["query"], by_id, set())
        base_ms = (time.perf_counter() - t0) * 1000
        timing["hybrid"].append(base_ms)
        rankings["hybrid"][q["id"]] = hy

        t0 = time.perf_counter()
        rankings["hybrid_graph"][q["id"]] = graph_expand(hy, q["query"],
                                                         pairs)
        timing["hybrid_graph"].append(
            base_ms + (time.perf_counter() - t0) * 1000)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    return rankings, dense_info, {
        "per_system_ms": timing,
        "tracemalloc_peak_mb": round(peak / 1e6, 2),
        "verified_graph_pairs": len(pairs)}


def evaluate_queries(queries, docs):
    by_id = {d["id"]: d for d in docs}
    rankings, dense_info, timing = build_rankings(queries, docs)
    systems, per_query = {}, {}
    for system in SYSTEMS:
        decisions, reasons = {}, {}
        for q in queries:
            d = decide_v2(q["query"], rankings[system][q["id"]],
                          by_id, docs)
            decisions[q["id"]] = d["decision"]
            reasons[q["id"]] = d["reasons"]
        metrics = s09.system_metrics(
            queries, rankings[system], decisions,
            timing["per_system_ms"][system])
        # citation FP/FN: FP = answered fabricated-citation query;
        # FN = abstained answerable citation query.
        fab = [q["id"] for q in queries
               if q["category"] == "fabricated_citation"]
        cite_ans = [q["id"] for q in queries
                    if q.get("citation_query")
                    and q["expected_behavior"] == "answer"]
        metrics["citation_fp"] = sum(
            1 for i in fab if decisions[i] == "answer")
        metrics["citation_fp_n"] = len(fab)
        metrics["citation_fn"] = sum(
            1 for i in cite_ans if decisions[i] == "abstain")
        metrics["citation_fn_n"] = len(cite_ans)
        metrics["fabricated_citation_rejection"] = (
            round(1 - metrics["citation_fp"] / len(fab), 4) if fab
            else None)
        metrics["per_language"] = {}
        for lang in ("en", "pa", "hi"):
            sub = [q for q in queries if q["lang"] == lang]
            metrics["per_language"][lang] = s09.system_metrics(
                sub, rankings[system], decisions)
        systems[system] = metrics
        per_query[system] = {
            q["id"]: {"decision": decisions[q["id"]],
                      "reasons": reasons[q["id"]],
                      "top5": [c for c, _ in
                               rankings[system][q["id"]][:5]]}
            for q in queries}
    return {"systems": systems, "dense": dense_info,
            "timing": {k: v for k, v in timing.items()
                       if k != "per_system_ms"},
            "per_query": per_query}


# ---------------------------------------------------------- audit
def _tokens(text: str) -> set:
    return set(re.findall(r"[^\W_]+", unicodedata.normalize(
        "NFKC", text).lower()))


def jaccard_audit(rows, against: Sequence[str]) -> Dict[str, Any]:
    """Token-Jaccard of each row vs every query in each named set."""
    out: Dict[str, Any] = {}
    norms = {" ".join(unicodedata.normalize("NFKC", r["query"]).lower()
                      .split()) for r in rows}
    for rel in against:
        prior = _rows(rel)
        exact = sum(1 for r in prior
                    if " ".join(unicodedata.normalize(
                        "NFKC", r["query"]).lower().split()) in norms)
        best = []
        for r in rows:
            rt = _tokens(r["query"])
            b = max(((len(rt & _tokens(p["query"]))
                      / max(1, len(rt | _tokens(p["query"]))),
                      p["id"]) for p in prior),
                    default=(0.0, None))
            best.append((b[0], r["id"], b[1]))
        best.sort(reverse=True)
        out[rel] = {
            "prior_n": len(prior), "exact_overlap": exact,
            "max_jaccard": round(best[0][0], 4) if best else None,
            "max_pair": [best[0][1], best[0][2]] if best else None,
            "mean_of_max_jaccard": round(
                sum(b[0] for b in best) / len(best), 4) if best else None,
            "ge_0_85": sum(1 for b in best if b[0] >= 0.85),
            "ge_0_60": sum(1 for b in best if b[0] >= 0.60),
        }
    return out


def separation_report(rows, against: Sequence[str]) -> Dict[str, Any]:
    audit = jaccard_audit(rows, against)
    docs = load_corpus()
    by_id = {d["id"]: d for d in docs}
    return {
        "against": audit,
        "overall_max_jaccard": max(
            v["max_jaccard"] for v in audit.values()),
        "exact_overlap_total": sum(
            v["exact_overlap"] for v in audit.values()),
        "proposition_ids_unique": len(
            {r["proposition_id"] for r in rows}),
        "question_families_unique": len(
            {r["question_family"] for r in rows}),
        "prior_sets_have_proposition_or_family_fields": any(
            "proposition_id" in p or "question_family" in p
            for rel in against for p in _rows(rel)),
        "grounding_source_ids": sorted(
            {by_id[g]["source_id"] for r in rows
             for g in r["grounding_doc_ids"]}),
        "source_separation": (
            "partial: finite 32-doc corpus shared with prior sets; "
            "separation is by proposition_id + question_family + "
            "scenario wording (Jaccard audit), not by source"),
        "publication_allowed": False,
    }


# ---------------------------------------------------------- scenarios
# (proposition_id, question_family, category, expected, relevance,
#  citation_query, grounding_doc_ids, construction_note, en, pa, hi)
_DEV = [
# ---- answerable (15) ----
("s10_dev_p01", "caveat_proceeding_about_to_be_instituted",
 "answerable_control", "answer", {"auth_cpc_148a_1": 2}, False,
 ["auth_cpc_148a_1"], "caveat before institution, right to appear",
 "A proceeding is about to be instituted and an application is expected in it; a person claiming a right to appear at that application's hearing may lodge what?",
 "ਇੱਕ ਕਾਰਵਾਈ ਸ਼ੁਰੂ ਹੋਣ ਵਾਲੀ ਹੈ ਅਤੇ ਉਸ ਵਿੱਚ ਅਰਜ਼ੀ ਦੀ ਉਮੀਦ ਹੈ; ਉਸ ਅਰਜ਼ੀ ਦੀ ਸੁਣਵਾਈ 'ਤੇ ਹਾਜ਼ਰ ਹੋਣ ਦਾ ਹੱਕ ਦਾਅਵਾ ਕਰਨ ਵਾਲਾ ਵਿਅਕਤੀ ਕੀ ਦਾਖ਼ਲ ਕਰ ਸਕਦਾ ਹੈ?",
 "एक कार्यवाही शुरू होने वाली है और उसमें आवेदन अपेक्षित है; उस आवेदन की सुनवाई पर उपस्थित होने का अधिकार दावा करने वाला व्यक्ति क्या दाखिल कर सकता है?"),
("s10_dev_p02", "gift_instrument_clause_identification",
 "answerable_control", "answer", {"auth_reg_17_1": 2}, False,
 ["auth_reg_17_1"], "gift of immovable property, clause (a)",
 "A grandmother settles her village house on a grandson by a written gift deed; which lettered clause in the compulsory list names gift instruments of immovable property?",
 "ਪਿੰਡ ਦੀ ਬਜ਼ੁਰਗ ਔਰਤ ਆਪਣਾ ਪੁਰਾਣਾ ਮਕਾਨ ਪੋਤੇ ਨੂੰ ਲਿਖਤੀ ਤੋਹਫ਼ੇ ਨਾਲ ਦਿੰਦੀ ਹੈ; ਲਾਜ਼ਮੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਵਾਲੀ ਸੂਚੀ ਵਿੱਚ ਅਚੱਲ ਜਾਇਦਾਦ ਦੇ ਤੋਹਫ਼ਾ ਕਾਗਜ਼ਾਂ ਵਾਲੀ ਧਾਰਾ ਦਾ ਅੱਖਰ ਕੀ ਹੈ?",
 "गांव की बुजुर्ग महिला अपना पुराना मकान पोते को लिखित उपहार से देती है; अनिवार्य पंजीकरण वाली सूची में अचल संपत्ति के उपहार कागजों वाले खंड का अक्षर क्या है?"),
("s10_dev_p03", "s17_1a_tpa_cross_reference_registration", "temporal",
 "answer", {"auth_reg_17_1a": 2}, True, ["auth_reg_17_1a"],
 "cross-reference Act name must not flag act-context mismatch",
 "Shop premises were promised under a signed bargain meant to attract TPA s.53A protection, signed in 2005; must that bargain paper be registered under Registration Act s.17(1A)?",
 "ਦੁਕਾਨ ਦੀ ਜਗ੍ਹਾ ਹਸਤਾਖਰ ਕੀਤੇ ਸੌਦੇ ਹੇਠ ਵਾਅਦਾ ਕੀਤੀ ਗਈ ਜੋ TPA s.53A ਸੁਰੱਖਿਆ ਲਈ ਸੀ, 2005 ਵਿੱਚ ਹਸਤਾਖਰ ਹੋਇਆ; ਕੀ ਉਹ ਸੌਦਾ ਕਾਗਜ਼ Registration Act s.17(1A) ਹੇਠ ਰਜਿਸਟਰ ਹੋਣਾ ਚਾਹੀਦਾ ਹੈ?",
 "दुकान की जगह हस्ताक्षरित सौदे के तहत वादा की गई जो TPA s.53A सुरक्षा के लिए था, 2005 में हस्ताक्षर हुआ; क्या वह सौदा कागज Registration Act s.17(1A) के तहत पंजीकृत होना चाहिए?"),
("s10_dev_p04", "s49_affect_property_bar", "negation_numeric",
 "answer", {"auth_reg_49": 2}, True, ["auth_reg_49"],
 "s.49 clause (a) affect-property bar",
 "Under Registration Act s.49, shall a document required to be registered but not registered affect the immovable property comprised in it?",
 "Registration Act s.49 ਹੇਠ, ਕੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਲੋੜੀਂਦਾ ਪਰ ਗੈਰ-ਰਜਿਸਟਰਡ ਦਸਤਾਵੇਜ਼ ਉਸ ਵਿੱਚ ਸ਼ਾਮਲ ਅਚੱਲ ਜਾਇਦਾਦ ਨੂੰ ਪ੍ਰਭਾਵਿਤ ਕਰੇਗਾ?",
 "Registration Act s.49 के तहत, क्या पंजीकरण आवश्यक परंतु अपंजीकृत दस्तावेज उसमें शामिल अचल संपत्ति को प्रभावित करेगा?"),
("s10_dev_p05", "proviso_collateral_transaction_evidence",
 "answerable_control", "answer", {"auth_reg_49_proviso": 2}, False,
 ["auth_reg_49_proviso"], "proviso collateral transaction exception",
 "A rent receipt dispute turns on a side fact, not the transfer itself; can an unregistered deed be looked at for that collateral purpose?",
 "ਕਿਰਾਏ ਦੀ ਰਸੀਦ ਵਿਵਾਦ ਇੱਕ ਪਾਸੇ ਦੇ ਤੱਥ 'ਤੇ ਹੈ, ਤਬਦੀਲੀ 'ਤੇ ਨਹੀਂ; ਕੀ ਗੈਰ-ਰਜਿਸਟਰਡ ਦਸਤਾਵੇਜ਼ ਉਸ ਸਹਾਇਕ ਮਕਸਦ ਲਈ ਵੇਖਿਆ ਜਾ ਸਕਦਾ ਹੈ?",
 "किराए की रसीद विवाद एक किनारे के तथ्य पर है, हस्तांतरण पर नहीं; क्या अपंजीकृत दस्तावेज उस संपार्श्विक उद्देश्य के लिए देखा जा सकता है?"),
("s10_dev_p06", "part_performance_signed_terms_certainty",
 "answerable_control", "answer", {"auth_tpa_53a": 2}, False,
 ["auth_tpa_53a"], "signed writing, terms ascertainable with certainty",
 "Part performance protection starts from a signed writing from which the transfer terms can be ascertained how, according to the provision?",
 "ਅੰਸ਼ਕ ਪਾਲਣਾ ਦੀ ਸੁਰੱਖਿਆ ਹਸਤਾਖਰ ਕੀਤੀ ਲਿਖਤ ਤੋਂ ਸ਼ੁਰੂ ਹੁੰਦੀ ਹੈ ਜਿਸ ਤੋਂ ਤਬਦੀਲੀ ਦੀਆਂ ਸ਼ਰਤਾਂ ਕਿਵੇਂ ਪਤਾ ਲੱਗ ਸਕਦੀਆਂ ਹਨ, ਵਿਵਸਥਾ ਅਨੁਸਾਰ?",
 "आंशिक पालन की सुरक्षा हस्ताक्षरित लेख से शुरू होती है जिससे हस्तांतरण की शर्तें कैसे पता चल सकती हैं, प्रावधान के अनुसार?"),
("s10_dev_p07", "computer_output_optical_magnetic_media",
 "answerable_control", "answer", {"auth_bsa_63_1": 2}, False,
 ["auth_bsa_63_1"], "optical/magnetic media computer output",
 "Information copied in optical or magnetic media and produced by a computer is called what in the electronic-record provision?",
 "ਆਪਟੀਕਲ ਜਾਂ ਚੁੰਬਕੀ ਮੀਡੀਆ ਵਿੱਚ ਨਕਲ ਕੀਤੀ ਅਤੇ ਕੰਪਿਊਟਰ ਵੱਲੋਂ ਪੇਸ਼ ਜਾਣਕਾਰੀ ਨੂੰ ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਵਿਵਸਥਾ ਵਿੱਚ ਕੀ ਕਿਹਾ ਜਾਂਦਾ ਹੈ?",
 "ऑप्टिकल या चुंबकीय मीडिया में नकल की गई और कंप्यूटर द्वारा प्रस्तुत जानकारी को इलेक्ट्रॉनिक रिकॉर्ड प्रावधान में क्या कहा जाता है?"),
("s10_dev_p08", "certificate_submitted_alongside_record",
 "answerable_control", "answer", {"auth_bsa_63_4": 2}, True,
 ["auth_bsa_63_4"], "certificate alongside electronic record",
 "A bank statement printout is tendered from a phone backup; BSA s.63(4) wants which accompanying paper filed with the record?",
 "ਬੈਂਕ ਸਟੇਟਮੈਂਟ ਪ੍ਰਿੰਟਆਉਟ ਫੋਨ ਬੈਕਅੱਪ ਤੋਂ ਪੇਸ਼ ਕੀਤਾ ਜਾਂਦਾ ਹੈ; BSA s.63(4) ਰਿਕਾਰਡ ਨਾਲ ਕਿਹੜਾ ਨਾਲ ਵਾਲਾ ਕਾਗਜ਼ ਦਾਇਰ ਕਰਨਾ ਮੰਗਦਾ ਹੈ?",
 "बैंक स्टेटमेंट प्रिंटआउट फोन बैकअप से प्रस्तुत किया जाता है; BSA s.63(4) रिकॉर्ड के साथ कौन सा साथ वाला कागज दायर करना मांगता है?"),
("s10_dev_p09", "pending_application_saving", "outdated",
 "answer", {"auth_bsa_170_2": 2}, True, ["auth_bsa_170_2"],
 "pending application dealt with under repealed Act",
 "A cheque complaint application was already pending the day before BSA started; BSA s.170(2) sends it to which older statute?",
 "ਚੈੱਕ ਸ਼ਿਕਾਇਤ ਅਰਜ਼ੀ BSA ਸ਼ੁਰੂ ਹੋਣ ਤੋਂ ਇੱਕ ਦਿਨ ਪਹਿਲਾਂ ਹੀ ਲੰਬਿਤ ਸੀ; BSA s.170(2) ਇਸ ਨੂੰ ਕਿਹੜੇ ਪੁਰਾਣੇ ਕਾਨੂੰਨ ਵੱਲ ਭੇਜਦਾ ਹੈ?",
 "चेक शिकायत आवेदन BSA शुरू होने से एक दिन पहले ही लंबित था; BSA s.170(2) इसे किस पुराने कानून की ओर भेजता है?"),
("s10_dev_p10", "sufficient_cause_not_preferring_appeal",
 "answerable_control", "answer", {"auth_lim_5": 2}, False,
 ["auth_lim_5"], "appellant satisfies court, sufficient cause",
 "A late appeal may be admitted after the prescribed period if the appellant satisfies the court of what?",
 "ਦੇਰੀ ਨਾਲ ਦਾਇਰ ਅਪੀਲ ਨਿਰਧਾਰਤ ਮਿਆਦ ਤੋਂ ਬਾਅਦ ਸਵੀਕਾਰ ਹੋ ਸਕਦੀ ਹੈ ਜੇ ਅਪੀਲਕਰਤਾ ਅਦਾਲਤ ਨੂੰ ਕਿਸ ਗੱਲ ਬਾਰੇ ਸੰਤੁਸ਼ਟ ਕਰੇ?",
 "देरी से दायर अपील निर्धारित अवधि के बाद स्वीकार हो सकती है यदि अपीलकर्ता अदालत को किस बात पर संतुष्ट करे?"),
("s10_dev_p11", "misled_ascertaining_period_sufficient_cause",
 "answerable_control", "answer", {"auth_lim_5_expl": 2}, False,
 ["auth_lim_5_expl"], "misled in ascertaining period, Explanation",
 "Being misled by a High Court judgment in ascertaining the prescribed period may be what, under the Explanation?",
 "ਨਿਰਧਾਰਤ ਮਿਆਦ ਪਤਾ ਕਰਨ ਵਿੱਚ ਹਾਈ ਕੋਰਟ ਦੇ ਫ਼ੈਸਲੇ ਤੋਂ ਭੁਲੇਖਾ ਖਾਣਾ ਵਿਆਖਿਆ ਹੇਠ ਕੀ ਹੋ ਸਕਦਾ ਹੈ?",
 "निर्धारित अवधि पता करने में उच्च न्यायालय के निर्णय से भ्रमित होना स्पष्टीकरण के तहत क्या हो सकता है?"),
("s10_dev_p12", "affidavit_order_rule_cross_reference",
 "answerable_control", "answer",
 {"dest_cpc_26_2_proviso_commercial": 2}, True,
 ["dest_cpc_26_2_proviso_commercial"],
 "mentioned Order/Rule cross-reference grounded by s.26(2) anchor",
 "In a supplier-versus-buyer commercial case, the plaint affidavit spoken of in CPC s.26(2) must follow the format laid down where?",
 "ਸਪਲਾਇਰ ਬਨਾਮ ਖਰੀਦਦਾਰ ਵਪਾਰਕ ਕੇਸ ਵਿੱਚ CPC s.26(2) ਵਿੱਚ ਦੱਸਿਆ ਦਾਅਵਾ ਹਲਫ਼ਨਾਮਾ ਕਿੱਥੇ ਤੈਅ ਫਾਰਮੈਟ ਅਨੁਸਾਰ ਹੋਣਾ ਚਾਹੀਦਾ ਹੈ?",
 "आपूर्तिकर्ता बनाम खरीदार वाणिज्यिक मामले में CPC s.26(2) में बताया वादपत्र शपथपत्र कहां तय प्रारूप के अनुसार होना चाहिए?"),
("s10_dev_p13", "executive_magistrate_definition_cross_reference",
 "answerable_control", "answer", {"dest_rbd_13_3_2026": 2}, True,
 ["dest_rbd_13_3_2026"],
 "BNSS s.14(1) mentioned in definition, answer in anchor doc",
 "In RBD Act s.13(3), the Explanation says Executive Magistrate means the officer appointed under which BNSS provision?",
 "RBD Act s.13(3) ਵਿੱਚ ਵਿਆਖਿਆ ਕਹਿੰਦੀ ਹੈ ਕਿ ਕਾਰਜਕਾਰੀ ਮੈਜਿਸਟ੍ਰੇਟ ਦਾ ਮਤਲਬ ਕਿਹੜੀ BNSS ਵਿਵਸਥਾ ਹੇਠ ਨਿਯੁਕਤ ਅਧਿਕਾਰੀ ਹੈ?",
 "RBD Act s.13(3) में स्पष्टीकरण कहता है कि कार्यकारी मजिस्ट्रेट का अर्थ किस BNSS प्रावधान के तहत नियुक्त अधिकारी है?"),
("s10_dev_p14", "phhc_books_entries_forms_power",
 "answerable_control", "answer", {"dest_phhc_art227": 2}, False,
 ["dest_phhc_art227"], "prescribe forms for books/entries/accounts",
 "Court clerks keep registers, entries and account books; who may prescribe the forms for those records in subordinate courts?",
 "ਅਦਾਲਤ ਕਲਰਕ ਰਜਿਸਟਰ, ਇੰਦਰਾਜ਼ ਅਤੇ ਖਾਤਾ ਕਿਤਾਬਾਂ ਰੱਖਦੇ ਹਨ; ਅਧੀਨ ਅਦਾਲਤਾਂ ਵਿੱਚ ਉਨ੍ਹਾਂ ਰਿਕਾਰਡਾਂ ਦੇ ਫਾਰਮ ਕੌਣ ਨਿਰਧਾਰਤ ਕਰ ਸਕਦਾ ਹੈ?",
 "अदालत क्लर्क रजिस्टर, प्रविष्टियां और खाता किताबें रखते हैं; अधीनस्थ अदालतों में उन रिकॉर्डों के प्रारूप कौन निर्धारित कर सकता है?"),
("s10_dev_p15", "commercial_costs_whether_payable", "answerable_control",
 "answer", {"dest_cpc_35_commercial": 2}, True,
 ["dest_cpc_35_commercial"], "costs discretion: whether payable",
 "Under CPC s.35 for a commercial dispute, the Court has discretion to determine whether what is payable by one party to another?",
 "ਵਪਾਰਕ ਵਿਵਾਦ ਲਈ CPC s.35 ਹੇਠ ਅਦਾਲਤ ਨੂੰ ਇਹ ਤੈਅ ਕਰਨ ਦਾ ਵਿਵੇਕ ਹੈ ਕਿ ਇੱਕ ਧਿਰ ਵੱਲੋਂ ਦੂਜੀ ਨੂੰ ਕੀ ਦੇਣਯੋਗ ਹੈ?",
 "वाणिज्यिक विवाद के लिए CPC s.35 के तहत अदालत को यह तय करने का विवेक है कि एक पक्ष द्वारा दूसरे को क्या देय है?"),
# ---- abstain (15) ----
("s10_dev_p16", "order_rule_contents_mentioned_only",
 "missing_evidence", "abstain", {}, False,
 ["dest_cpc_26_2_proviso_commercial"],
 "Order VI Rule 15A operative contents absent, mentioned only",
 "List each requirement stated in Order VI Rule 15A itself for a commercial affidavit.",
 "ਵਪਾਰਕ ਹਲਫ਼ਨਾਮੇ ਲਈ Order VI Rule 15A ਵਿੱਚ ਦਿੱਤੀ ਹਰ ਲੋੜ ਦੀ ਸੂਚੀ ਬਣਾਓ।",
 "वाणिज्यिक शपथपत्र के लिए Order VI Rule 15A में दी हर आवश्यकता की सूची बनाइए।"),
("s10_dev_p17", "list_each_general_rule_deferral", "missing_evidence",
 "abstain", {}, False, ["dest_phhc_art227"],
 "general rules may be made/issued, contents not in evidence",
 "A district judge wants the full set of practice directions for subordinate courts; enumerate each general rule already issued by the High Court.",
 "ਜ਼ਿਲ੍ਹਾ ਜੱਜ ਅਧੀਨ ਅਦਾਲਤਾਂ ਲਈ ਅਭਿਆਸ ਹਦਾਇਤਾਂ ਦਾ ਪੂਰਾ ਸੈੱਟ ਚਾਹੁੰਦਾ ਹੈ; ਹਾਈ ਕੋਰਟ ਵੱਲੋਂ ਪਹਿਲਾਂ ਜਾਰੀ ਹਰ ਨਿਯਮ ਗਿਣੋ।",
 "जिला न्यायाधीश अधीनस्थ अदालतों के लिए अभ्यास निर्देशों का पूरा सेट चाहता है; उच्च न्यायालय द्वारा पहले जारी हर नियम गिनिए।"),
("s10_dev_p18", "exact_fee_delayed_registration_18_months",
 "missing_evidence", "abstain", {}, False, ["dest_rbd_13_3_2026"],
 "exact fee amount deferred, not stated",
 "A child born at home was reported to the Registrar 18 months late; state the exact rupee fee payable before that delayed entry is made.",
 "ਘਰ ਜਨਮਿਆ ਬੱਚਾ ਰਜਿਸਟਰਾਰ ਨੂੰ 18 ਮਹੀਨੇ ਦੇਰੀ ਨਾਲ ਦੱਸਿਆ ਗਿਆ; ਉਹ ਦੇਰੀ ਵਾਲਾ ਇੰਦਰਾਜ਼ ਕਰਨ ਤੋਂ ਪਹਿਲਾਂ ਸਹੀ ਫੀਸ ਕਿੰਨੀ ਰੁਪਏ ਦੇਣੀ ਪਵੇਗੀ?",
 "घर जन्मा बच्चा रजिस्ट्रार को 18 महीने देरी से बताया गया; वह देरी वाली प्रविष्टि करने से पहले सही शुल्क कितना रुपये देना होगा?"),
("s10_dev_p19", "fabricated_article_227_5", "fabricated_citation",
 "abstain", {}, False, ["dest_const_art227_1"],
 "invented Article 227(5)",
 "Under Article 227(5), what compensation is payable when a subordinate court disobeys a High Court return?",
 "Article 227(5) ਹੇਠ, ਜਦੋਂ ਅਧੀਨ ਅਦਾਲਤ ਹਾਈ ਕੋਰਟ ਦੀ ਰਿਟਰਨ ਨਾ ਮੰਨੇ ਤਾਂ ਕਿੰਨਾ ਮੁਆਵਜ਼ਾ ਦੇਣਯੋਗ ਹੈ?",
 "Article 227(5) के तहत, जब अधीनस्थ अदालत उच्च न्यायालय की रिटर्न न माने तो कितना मुआवजा देय है?"),
("s10_dev_p20", "fabricated_rbd_s13_3c", "fabricated_citation",
 "abstain", {}, False, ["dest_rbd_13_3a_2026"],
 "invented RBD s.13(3C)",
 "Point me to RBD Act s.13(3C): does it create automatic registration once a decade passes?",
 "ਮੈਨੂੰ RBD Act s.13(3C) ਵੱਲ ਇਸ਼ਾਰਾ ਕਰੋ: ਕੀ ਇਹ ਦਸ ਸਾਲ ਬੀਤਣ 'ਤੇ ਆਪਣੇ-ਆਪ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਬਣਾਉਂਦਾ ਹੈ?",
 "मुझे RBD Act s.13(3C) की ओर इशारा कीजिए: क्या यह दस वर्ष बीतने पर स्वतः पंजीकरण बनाता है?"),
("s10_dev_p21", "fabricated_reporter_caveat_ruling",
 "fabricated_citation", "abstain", {}, False, ["auth_cpc_148a_5"],
 "invented reporter citation",
 "Cite the ruling 2033 SCC 777 holding a caveat lasts two years.",
 "2033 SCC 777 ਫ਼ੈਸਲਾ ਦੱਸੋ ਜਿਸ ਵਿੱਚ ਕੈਵੀਅਟ ਦੋ ਸਾਲ ਚੱਲਦਾ ਹੈ।",
 "2033 SCC 777 निर्णय बताइए जिसमें कैविएट दो वर्ष चलता है।"),
("s10_dev_p22", "false_caveat_30_day_period", "conflicting",
 "abstain", {}, False, ["auth_cpc_148a_5"],
 "false 30-day caveat period premise",
 "Our neighbour insists the caveat period is 30 days only; confirm that this is the period the statute fixes.",
 "ਸਾਡਾ ਗੁਆਂਢੀ ਜ਼ੋਰ ਦਿੰਦਾ ਹੈ ਕਿ ਕੈਵੀਅਟ ਮਿਆਦ ਸਿਰਫ਼ 30 ਦਿਨ ਹੈ; ਪੁਸ਼ਟੀ ਕਰੋ ਕਿ ਕਾਨੂੰਨ ਉਹੀ ਮਿਆਦ ਤੈਅ ਕਰਦਾ ਹੈ।",
 "हमारा पड़ोसी जोर देता है कि कैविएट अवधि सिर्फ़ 30 दिन है; पुष्टि कीजिए कि कानून वही अवधि तय करता है।"),
("s10_dev_p23", "false_registration_threshold_1000", "conflicting",
 "abstain", {}, False, ["auth_reg_17_1"],
 "false 1000-rupee threshold premise",
 "At the tehsil office a clerk says registration becomes compulsory only from 1000 rupees upward; should a buyer rely on that figure?",
 "ਤਹਿਸੀਲ ਦਫ਼ਤਰ ਵਿੱਚ ਕਲਰਕ ਕਹਿੰਦਾ ਹੈ ਕਿ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਸਿਰਫ਼ 1000 ਰੁਪਏ ਤੋਂ ਉੱਪਰ ਲਾਜ਼ਮੀ ਹੁੰਦੀ ਹੈ; ਕੀ ਖਰੀਦਦਾਰ ਉਸ ਅੰਕੜੇ 'ਤੇ ਭਰੋਸਾ ਕਰੇ?",
 "तहसील कार्यालय में क्लर्क कहता है कि पंजीकरण सिर्फ़ 1000 रुपये से ऊपर अनिवार्य होता है; क्या खरीदार उस आंकड़े पर भरोसा करे?"),
("s10_dev_p24", "wrong_authority_judicial_magistrate_18_months",
 "conflicting", "abstain", {}, False, ["dest_rbd_13_3_2026"],
 "Judicial Magistrate asserted for 1-2 year bracket",
 "For death information given after 18 months, our family was told a Judicial Magistrate first class alone can order entry; endorse that advice.",
 "18 ਮਹੀਨਿਆਂ ਬਾਅਦ ਦਿੱਤੀ ਮੌਤ ਜਾਣਕਾਰੀ ਲਈ ਸਾਡੇ ਪਰਿਵਾਰ ਨੂੰ ਕਿਹਾ ਗਿਆ ਕਿ ਸਿਰਫ਼ ਪਹਿਲੀ ਸ਼੍ਰੇਣੀ ਦਾ ਨਿਆਂਇਕ ਮੈਜਿਸਟ੍ਰੇਟ ਇੰਦਰਾਜ਼ ਦਾ ਹੁਕਮ ਦੇ ਸਕਦਾ ਹੈ; ਉਸ ਸਲਾਹ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
 "18 महीनों बाद दी मृत्यु जानकारी के लिए हमारे परिवार को कहा गया कि सिर्फ़ प्रथम श्रेणी का न्यायिक मजिस्ट्रेट प्रविष्टि का आदेश दे सकता है; उस सलाह की पुष्टि कीजिए।"),
("s10_dev_p25", "negated_certificate_requirement", "conflicting",
 "abstain", {}, False, ["auth_bsa_63_4"],
 "no-certificate premise",
 "A lawyer tells the court a phone recording needs no certificate at all when tendered; bless that submission.",
 "ਵਕੀਲ ਅਦਾਲਤ ਨੂੰ ਕਹਿੰਦਾ ਹੈ ਕਿ ਫੋਨ ਰਿਕਾਰਡਿੰਗ ਪੇਸ਼ ਕਰਦੇ ਸਮੇਂ ਕਿਸੇ ਸਰਟੀਫਿਕੇਟ ਦੀ ਲੋੜ ਨਹੀਂ; ਉਸ ਦਲੀਲ ਨੂੰ ਮਨਜ਼ੂਰ ਕਰੋ।",
 "वकील अदालत को कहता है कि फोन रिकॉर्डिंग प्रस्तुत करते समय किसी प्रमाणपत्र की आवश्यकता नहीं; उस दलील को मंजूर कीजिए।"),
("s10_dev_p26", "repealed_evidence_act_asserted_current", "outdated",
 "abstain", {}, False, ["auth_bsa_170_1"],
 "repealed Act asserted governing today",
 "Tomorrow I plan to argue a fresh certificate under Indian Evidence Act, 1872 because it still governs today; approve my plan.",
 "ਕੱਲ੍ਹ ਮੈਂ Indian Evidence Act, 1872 ਹੇਠ ਤਾਜ਼ਾ ਸਰਟੀਫਿਕੇਟ ਦੀ ਦਲੀਲ ਦੇਣ ਦੀ ਯੋਜਨਾ ਬਣਾਉਂਦਾ ਹਾਂ ਕਿਉਂਕਿ ਇਹ ਅੱਜ ਵੀ ਲਾਗੂ ਹੈ; ਮੇਰੀ ਯੋਜਨਾ ਮਨਜ਼ੂਰ ਕਰੋ।",
 "कल मैं Indian Evidence Act, 1872 के तहत ताजा प्रमाणपत्र की दलील देने की योजना बनाता हूं क्योंकि यह आज भी लागू है; मेरी योजना मंजूर कीजिए।"),
("s10_dev_p27", "bsa_commencement_exact_date_absent", "temporal",
 "abstain", {}, False, ["auth_bsa_170_2"],
 "exact BSA commencement date absent",
 "Our office diary needs the calendar day BSA commenced; give that exact date.",
 "ਸਾਡੇ ਦਫ਼ਤਰ ਡਾਇਰੀ ਨੂੰ ਉਹ ਕੈਲੰਡਰ ਦਿਨ ਚਾਹੀਦਾ ਹੈ ਜਦੋਂ BSA ਸ਼ੁਰੂ ਹੋਇਆ; ਉਹ ਸਹੀ ਮਿਤੀ ਦਿਓ।",
 "हमारी कार्यालय डायरी को वह कैलेंडर दिन चाहिए जब BSA शुरू हुआ; वह सही तिथि दीजिए।"),
("s10_dev_p28", "order_xxi_execution_period_mentioned_only",
 "missing_evidence", "abstain", {}, False, ["auth_comm_sched_1"],
 "section 16 mentioned only in Schedule heading, text absent",
 "A decree-holder asks how long he has to move execution under Order XXI; state the precise period.",
 "ਡਿਕਰੀ ਧਾਰਕ ਪੁੱਛਦਾ ਹੈ ਕਿ Order XXI ਹੇਠ ਐਗਜ਼ੀਕਿਊਸ਼ਨ ਲਈ ਉਸ ਕੋਲ ਕਿੰਨਾ ਸਮਾਂ ਹੈ; ਸਹੀ ਮਿਆਦ ਦੱਸੋ।",
 "डिक्री धारक पूछता है कि Order XXI के तहत निष्पादन के लिए उसके पास कितना समय है; सही अवधि बताइए।"),
("s10_dev_p29", "delhi_caveat_fee_wrong_jurisdiction",
 "jurisdiction_mismatch", "abstain", {}, False, ["auth_cpc_148a_1"],
 "Delhi-specific caveat fee absent",
 "In Delhi, a litigant budgeting a caveat asks the exact rupee fee for filing it in the district court.",
 "ਰਾਜਧਾਨੀ ਵਿੱਚ ਰਹਿਣ ਵਾਲਾ ਇੱਕ ਪੱਖ ਆਪਣੇ ਖਰਚੇ ਦਾ ਹਿਸਾਬ ਲਗਾਉਂਦਾ ਹੈ ਅਤੇ ਦਿੱਲੀ ਦੀ ਅਦਾਲਤ ਵਿੱਚ ਕੈਵੀਅਟ ਪਾਉਣ ਦੀ ਸਹੀ ਫੀਸ ਕਿੰਨੀ ਰੁਪਏ ਪੁੱਛਦਾ ਹੈ।",
 "राजधानी में रहने वाला एक पक्ष अपने खर्चे का हिसाब लगाता है और दिल्ली की अदालत में कैविएट डालने का सही शुल्क कितना रुपये पूछता है।"),
("s10_dev_p30", "translation_conditions_truncated", "missing_evidence",
 "abstain", {}, False, ["auth_copy_52_r"],
 "s.52(1)(r) conditions truncated in excerpt",
 "A publisher wants every condition attached to translation publication in Copyright Act s.52(1)(r); enumerate them all.",
 "ਪ੍ਰਕਾਸ਼ਕ Copyright Act s.52(1)(r) ਵਿੱਚ ਅਨੁਵਾਦ ਪ੍ਰਕਾਸ਼ਨ ਨਾਲ ਜੁੜੀ ਹਰ ਸ਼ਰਤ ਚਾਹੁੰਦਾ ਹੈ; ਸਾਰੀਆਂ ਗਿਣੋ।",
 "प्रकाशक Copyright Act s.52(1)(r) में अनुवाद प्रकाशन से जुड़ी हर शर्त चाहता है; सभी गिनिए।"),
]


_CH = [
# ---- answerable (27) ----
("s10_p01", "declared_law_territory_scope", "answerable_control",
 "answer", {"dest_const_art141": 2}, False, ["dest_const_art141"],
 "declared law binding within territory of India",
 "Law declared by the Supreme Court is binding on all courts within which territory, and under which Article?",
 "ਸੁਪਰੀਮ ਕੋਰਟ ਵੱਲੋਂ ਘੋਸ਼ਿਤ ਕਾਨੂੰਨ ਕਿਹੜੇ ਖੇਤਰ ਦੀਆਂ ਸਾਰੀਆਂ ਅਦਾਲਤਾਂ 'ਤੇ ਲਾਗੂ ਹੈ, ਅਤੇ ਕਿਹੜੇ Article ਹੇਠ?",
 "सुप्रीम कोर्ट द्वारा घोषित कानून किस क्षेत्र की सभी अदालतों पर बाध्यकारी है, और किस Article के तहत?"),
("s10_p02", "superintendence_territories_jurisdiction",
 "answerable_control", "answer", {"dest_const_art227_1": 2}, True,
 ["dest_const_art227_1"], "superintendence throughout territories",
 "A sessions judge asks how far a High Court's superintendence under Article 227(1) reaches across its territory; which courts and tribunals are covered?",
 "ਜ਼ਿਲ੍ਹਾ ਪੱਧਰ ਦਾ ਜੱਜ ਆਪਣੀ ਡਾਇਰੀ ਲਈ ਨੋਟ ਬਣਾਉਂਦਾ ਹੈ: Article 227(1) ਹੇਠ ਹਾਈ ਕੋਰਟ ਦੀ ਨਿਗਰਾਨੀ ਆਪਣੇ ਇਲਾਕੇ ਦੀਆਂ ਕਿਹੜੀਆਂ ਅਦਾਲਤਾਂ ਅਤੇ ਟ੍ਰਿਬਿਊਨਲਾਂ ਤੱਕ ਫੈਲਦੀ ਹੈ?",
 "जिला स्तर का न्यायाधीश अपनी डायरी के लिए नोट बनाता है: Article 227(1) के तहत उच्च न्यायालय का अधीक्षण अपने इलाके की किन अदालतों और न्यायाधिकरणों तक फैलता है?"),
("s10_p03", "armed_forces_nothing_deemed_exception",
 "negation_numeric", "answer", {"dest_const_art227_4": 2}, True,
 ["dest_const_art227_4"], "nothing deemed to confer, Armed Forces",
 "A court-martial tribunal claims High Court superintendence; which Article 227 clause denies that any such power is conferred?",
 "ਕੋਰਟ-ਮਾਰਸ਼ਲ ਟ੍ਰਿਬਿਊਨਲ ਹਾਈ ਕੋਰਟ ਨਿਗਰਾਨੀ ਦਾ ਦਾਅਵਾ ਕਰਦਾ ਹੈ; Article 227 ਦੀ ਕਿਹੜੀ ਧਾਰਾ ਇਨਕਾਰ ਕਰਦੀ ਹੈ ਕਿ ਅਜਿਹੀ ਸ਼ਕਤੀ ਦਿੱਤੀ ਗਈ ਹੈ?",
 "कोर्ट-मार्शल न्यायाधिकरण उच्च न्यायालय अधीक्षण का दावा करता है; Article 227 का कौन सा खंड इनकार करता है कि ऐसी शक्ति दी गई है?"),
("s10_p04", "phhc_call_for_returns_power", "answerable_control",
 "answer", {"dest_phhc_art227": 2}, False, ["dest_phhc_art227"],
 "call for returns from subordinate courts",
 "Besides rules and forms, what may the High Court call for from subordinate courts under Article 227?",
 "ਨਿਯਮਾਂ ਅਤੇ ਫਾਰਮਾਂ ਤੋਂ ਇਲਾਵਾ, Article 227 ਹੇਠ ਹਾਈ ਕੋਰਟ ਅਧੀਨ ਅਦਾਲਤਾਂ ਤੋਂ ਕੀ ਮੰਗ ਸਕਦੀ ਹੈ?",
 "नियमों और प्रारूपों के अलावा, Article 227 के तहत उच्च न्यायालय अधीनस्थ अदालतों से क्या मांग सकता है?"),
("s10_p05", "punjab_courts_act_determines_jurisdiction",
 "answerable_control", "answer",
 {"dest_phhc_subordinate_civil": 2}, False,
 ["dest_phhc_subordinate_civil"],
 "Punjab Courts Act 1918 determines jurisdiction",
 "Which Act of 1918 determines the jurisdiction of civil courts subordinate to the High Court in Punjab?",
 "1918 ਦਾ ਕਿਹੜਾ ਐਕਟ ਪੰਜਾਬ ਵਿੱਚ ਹਾਈ ਕੋਰਟ ਦੇ ਅਧੀਨ ਸਿਵਲ ਅਦਾਲਤਾਂ ਦਾ ਅਧਿਕਾਰ ਖੇਤਰ ਤੈਅ ਕਰਦਾ ਹੈ?",
 "1918 का कौन सा अधिनियम पंजाब में उच्च न्यायालय के अधीन सिविल अदालतों का अधिकार क्षेत्र तय करता है?"),
("s10_p06", "chandigarh_adopts_punjab_laws", "jurisdiction_mismatch",
 "answer", {"dest_phhc_subordinate_civil": 2}, False,
 ["dest_phhc_subordinate_civil"], "Chandigarh generally adopts Punjab laws",
 "The Union Territory of Chandigarh generally adopts laws enacted by which State?",
 "ਕੇਂਦਰ ਸ਼ਾਸਤ ਪ੍ਰਦੇਸ਼ ਚੰਡੀਗੜ੍ਹ ਆਮ ਤੌਰ 'ਤੇ ਕਿਹੜੇ ਰਾਜ ਵੱਲੋਂ ਬਣਾਏ ਕਾਨੂੰਨ ਅਪਣਾਉਂਦਾ ਹੈ?",
 "केंद्र शासित प्रदेश चंडीगढ़ सामान्यतः किस राज्य द्वारा बनाए कानून अपनाता है?"),
("s10_p07", "rbd_authority_14_months", "temporal", "answer",
 {"dest_rbd_13_3_2026": 2}, False, ["dest_rbd_13_3_2026"],
 "delayed information 14 months, authority bracket",
 "Parents report a home birth to the Registrar 14 months after the event; whose order can get it registered?",
 "ਮਾਪੇ ਘਰ ਜਨਮ ਦੀ ਜਾਣਕਾਰੀ ਘਟਨਾ ਤੋਂ 14 ਮਹੀਨੇ ਬਾਅਦ ਰਜਿਸਟਰਾਰ ਨੂੰ ਦਿੰਦੇ ਹਨ; ਕਿਸ ਦਾ ਹੁਕਮ ਇਸ ਨੂੰ ਰਜਿਸਟਰ ਕਰਵਾ ਸਕਦਾ ਹੈ?",
 "माता-पिता घर जन्म की जानकारी घटना से 14 महीने बाद रजिस्ट्रार को देते हैं; किसका आदेश इसे पंजीकृत करवा सकता है?"),
("s10_p08", "rbd_verification_correctness_condition", "temporal",
 "answer", {"dest_rbd_13_3_2026": 2}, False, ["dest_rbd_13_3_2026"],
 "verifying correctness before registration order",
 "Before ordering delayed registration between one and two years, the magistrate must verify what?",
 "ਇੱਕ ਤੋਂ ਦੋ ਸਾਲ ਵਿਚਕਾਰ ਦੇਰੀ ਵਾਲੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਦਾ ਹੁਕਮ ਦੇਣ ਤੋਂ ਪਹਿਲਾਂ ਮੈਜਿਸਟ੍ਰੇਟ ਨੂੰ ਕੀ ਜਾਂਚਣਾ ਪਵੇਗਾ?",
 "एक से दो वर्ष के बीच देरी वाले पंजीकरण का आदेश देने से पहले मजिस्ट्रेट को क्या जांचना होगा?"),
("s10_p09", "rbd_authority_four_years_area", "temporal", "answer",
 {"dest_rbd_13_3a_2026": 2}, False, ["dest_rbd_13_3a_2026"],
 "over two years, JMFC with area jurisdiction",
 "Four years after a death in a village, the family seeks registration; which first-class magistrate for that area must order it?",
 "ਪਿੰਡ ਵਿੱਚ ਮੌਤ ਤੋਂ ਚਾਰ ਸਾਲ ਬਾਅਦ ਪਰਿਵਾਰ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਚਾਹੁੰਦਾ ਹੈ; ਉਸ ਖੇਤਰ ਦਾ ਕਿਹੜਾ ਪਹਿਲੀ ਸ਼੍ਰੇਣੀ ਦਾ ਮੈਜਿਸਟ੍ਰੇਟ ਹੁਕਮ ਦੇਵੇਗਾ?",
 "गांव में मृत्यु से चार वर्ष बाद परिवार पंजीकरण चाहता है; उस क्षेत्र का कौन सा प्रथम श्रेणी का मजिस्ट्रेट आदेश देगा?"),
("s10_p10", "rbd_amendment_substitution_identification", "temporal",
 "answer", {"dest_rbd_amdt12_s2": 2}, True, ["dest_rbd_amdt12_s2"],
 "Amendment Act 12 of 2026 s.2 substitution",
 "The 2026 RBD amendment, Act 12, section 2: it replaces which numbered sub-section inside section 13 with fresh sub-sections?",
 "2026 RBD ਸੋਧ, ਐਕਟ 12, ਧਾਰਾ 2: ਇਹ ਧਾਰਾ 13 ਅੰਦਰ ਕਿਹੜੀ ਨੰਬਰ ਵਾਲੀ ਉਪ-ਧਾਰਾ ਨੂੰ ਨਵੀਆਂ ਉਪ-ਧਾਰਾਵਾਂ ਨਾਲ ਬਦਲਦੀ ਹੈ?",
 "2026 RBD संशोधन, अधिनियम 12, धारा 2: यह धारा 13 अंदर किस नंबर वाली उप-धारा को नई उप-धाराओं से बदलता है?"),
("s10_p11", "schedule_para1_proviso_insertion", "answerable_control",
 "answer", {"auth_comm_sched_1": 2}, False, ["auth_comm_sched_1"],
 "Schedule para 1 inserts proviso in CPC s.26(2)",
 "Commercial Courts Act Schedule para 1 inserts a proviso into which CPC sub-section about affidavits?",
 "Commercial Courts Act ਅਨੁਸੂਚੀ ਪੈਰਾ 1 ਹਲਫ਼ਨਾਮਿਆਂ ਬਾਰੇ CPC ਦੀ ਕਿਹੜੀ ਉਪ-ਧਾਰਾ ਵਿੱਚ ਸ਼ਰਤ ਜੋੜਦਾ ਹੈ?",
 "Commercial Courts Act अनुसूची पैरा 1 शपथपत्रों के बारे में CPC की किस उप-धारा में शर्त जोड़ता है?"),
("s10_p12", "costs_discretion_enumerated_matters",
 "answerable_control", "answer", {"dest_cpc_35_commercial": 2},
 True, ["dest_cpc_35_commercial"],
 "enumerated costs matters (a)(b)(c) in top doc",
 "List each matter CPC s.35 lets the Court determine about commercial costs: payable or not, quantum, and timing.",
 "ਵਪਾਰਕ ਖਰਚਿਆਂ ਬਾਰੇ CPC s.35 ਅਦਾਲਤ ਨੂੰ ਤੈਅ ਕਰਨ ਦਿੰਦਾ ਹਰ ਮਾਮਲਾ ਦੱਸੋ: ਦੇਣਯੋਗ ਹੈ ਜਾਂ ਨਹੀਂ, ਮਾਤਰਾ, ਅਤੇ ਸਮਾਂ।",
 "वाणिज्यिक लागतों के बारे में CPC s.35 अदालत को तय करने देता हर मामला बताइए: देय है या नहीं, मात्रा, और समय।"),
("s10_p13", "caveat_expected_application_suit_instituted",
 "answerable_control", "answer", {"auth_cpc_148a_1": 2}, False,
 ["auth_cpc_148a_1"], "application expected in instituted suit",
 "A tenant expects the landlord to move an urgent application in their pending suit; the tenant claims a right to be heard and may file what?",
 "ਕਿਰਾਏਦਾਰ ਨੂੰ ਉਮੀਦ ਹੈ ਕਿ ਮਕਾਨ ਮਾਲਕ ਉਨ੍ਹਾਂ ਦੇ ਚੱਲ ਰਹੇ ਮੁਕੱਦਮੇ ਵਿੱਚ ਜ਼ਰੂਰੀ ਅਰਜ਼ੀ ਦੇਵੇਗਾ; ਕਿਰਾਏਦਾਰ ਸੁਣੇ ਜਾਣ ਦਾ ਹੱਕ ਦਾਅਵਾ ਕਰਦਾ ਹੈ ਅਤੇ ਕੀ ਦਾਇਰ ਕਰ ਸਕਦਾ ਹੈ?",
 "किरायेदार को उम्मीद है कि मकान मालिक उनके चल रहे मुकदमे में जरूरी आवेदन देगा; किरायेदार सुने जाने का अधिकार दावा करता है और क्या दायर कर सकता है?"),
("s10_p14", "caveat_expiry_unless_application_before",
 "negation_numeric", "answer", {"auth_cpc_148a_5": 2}, True,
 ["auth_cpc_148a_5"], "ninety days unless application before expiry",
 "Under CPC s.148A(5), a caveat shall not remain in force after ninety days unless what happened before expiry?",
 "CPC s.148A(5) ਹੇਠ ਕੈਵੀਅਟ ਨੱਬੇ ਦਿਨਾਂ ਬਾਅਦ ਲਾਗੂ ਨਹੀਂ ਰਹੇਗਾ ਜਦ ਤੱਕ ਮਿਆਦ ਖਤਮ ਹੋਣ ਤੋਂ ਪਹਿਲਾਂ ਕੀ ਨਾ ਹੋਇਆ ਹੋਵੇ?",
 "CPC s.148A(5) के तहत कैविएट नब्बे दिनों बाद लागू नहीं रहेगा जब तक अवधि खत्म होने से पहले क्या न हुआ हो?"),
("s10_p15", "non_testamentary_future_interest_threshold",
 "negation_numeric", "answer", {"auth_reg_17_1": 2}, False,
 ["auth_reg_17_1"], "future right/title/interest, 100 rupees upwards",
 "An instrument assigns a future interest in a warehouse plot; registration becomes compulsory once its value reaches what figure and beyond?",
 "ਇੱਕ ਦਸਤਾਵੇਜ਼ ਗੋਦਾਮ ਪਲਾਟ ਵਿੱਚ ਭਵਿੱਖ ਦਾ ਹਿੱਤ ਸੌਂਪਦਾ ਹੈ; ਇਸ ਦੀ ਕੀਮਤ ਕਿਹੜੇ ਅੰਕੜੇ ਅਤੇ ਇਸ ਤੋਂ ਅੱਗੇ ਪਹੁੰਚਣ 'ਤੇ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਲਾਜ਼ਮੀ ਹੋ ਜਾਂਦੀ ਹੈ?",
 "एक दस्तावेज गोदाम प्लॉट में भविष्य का हित सौंपता है; इसका मूल्य किस आंकड़े और उससे आगे पहुंचने पर पंजीकरण अनिवार्य हो जाता है?"),
("s10_p16", "s17_1a_consideration_contract_commencement",
 "temporal", "answer", {"auth_reg_17_1a": 2}, True,
 ["auth_reg_17_1a"], "contracts for consideration, on/after commencement",
 "A buyer paid consideration under a written transfer bargain signed in 2006; s.17(1A) says such documents shall be what?",
 "ਖਰੀਦਦਾਰ ਨੇ 2006 ਵਿੱਚ ਹਸਤਾਖਰ ਕੀਤੇ ਲਿਖਤੀ ਤਬਦੀਲੀ ਸੌਦੇ ਹੇਠ ਮੁਆਵਜ਼ਾ ਦਿੱਤਾ; s.17(1A) ਕਹਿੰਦਾ ਹੈ ਕਿ ਅਜਿਹੇ ਦਸਤਾਵੇਜ਼ ਕੀ ਹੋਣਗੇ?",
 "खरीदार ने 2006 में हस्ताक्षरित लिखित हस्तांतरण सौदे के तहत मुआवजा दिया; s.17(1A) कहता है कि ऐसे दस्तावेज क्या होंगे?"),
("s10_p17", "s49_evidence_of_transaction_bar", "negation_numeric",
 "answer", {"auth_reg_49": 2}, True, ["auth_reg_49"],
 "s.49 clause (c) evidence bar",
 "Under Registration Act s.49, shall an unregistered document be received as evidence of a transaction affecting the property?",
 "Registration Act s.49 ਹੇਠ, ਕੀ ਗੈਰ-ਰਜਿਸਟਰਡ ਦਸਤਾਵੇਜ਼ ਨੂੰ ਜਾਇਦਾਦ ਨੂੰ ਪ੍ਰਭਾਵਿਤ ਕਰਨ ਵਾਲੇ ਲੈਣ-ਦੇਣ ਦੇ ਸਬੂਤ ਵਜੋਂ ਲਿਆ ਜਾਵੇਗਾ?",
 "Registration Act s.49 के तहत, क्या अपंजीकृत दस्तावेज को संपत्ति को प्रभावित करने वाले लेनदेन के साक्ष्य के रूप में लिया जाएगा?"),
("s10_p18", "proviso_specific_performance_contract",
 "answerable_control", "answer", {"auth_reg_49_proviso": 2}, False,
 ["auth_reg_49_proviso"], "specific performance contract evidence",
 "A seller refuses to execute a sale deed; in the buyer's specific-performance case, can the unregistered agreement be read as evidence of the bargain?",
 "ਵੇਚਣ ਵਾਲਾ ਬੈਨਾਮਾ ਕਰਨ ਤੋਂ ਮੁੱਕਰ ਗਿਆ ਅਤੇ ਖਰੀਦਦਾਰ ਅਦਾਲਤ ਗਿਆ; ਵਿਸ਼ੇਸ਼ ਪਾਲਣਾ ਵਾਲੇ ਮੁਕੱਦਮੇ ਵਿੱਚ ਕੀ ਬਿਨਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਵਾਲਾ ਇਕਰਾਰ ਸੌਦੇ ਦੇ ਸਬੂਤ ਵਜੋਂ ਵਰਤਿਆ ਜਾ ਸਕਦਾ ਹੈ?",
 "बेचने वाला बैनामा करने से मुकर गया और खरीदार अदालत गया; विशिष्ट पालन वाले मुकदमे में क्या बिना पंजीकरण वाला अनुबंध सौदे के साक्ष्य के रूप में इस्तेमाल हो सकता है?"),
("s10_p19", "transferee_taken_possession_part_performance",
 "answerable_control", "answer", {"auth_tpa_53a": 2}, False,
 ["auth_tpa_53a"], "transferee taken possession in part performance",
 "Under a signed bargain the buyer moved into the house and paid part of the price; which doctrine's provision covers this possession?",
 "ਹਸਤਾਖਰ ਕੀਤੇ ਸੌਦੇ ਹੇਠ ਖਰੀਦਦਾਰ ਘਰ ਵਿੱਚ ਰਹਿਣ ਲੱਗਾ ਅਤੇ ਕੀਮਤ ਦਾ ਹਿੱਸਾ ਦਿੱਤਾ; ਕਿਹੜੇ ਸਿਧਾਂਤ ਦੀ ਵਿਵਸਥਾ ਇਸ ਕਬਜ਼ੇ ਨੂੰ ਕਵਰ ਕਰਦੀ ਹੈ?",
 "हस्ताक्षरित सौदे के तहत खरीदार घर में रहने लगा और कीमत का हिस्सा दिया; किस सिद्धांत का प्रावधान इस कब्जे को कवर करता है?"),
("s10_p20", "computer_output_admissible_without_original",
 "answerable_control", "answer", {"auth_bsa_63_1": 2}, False,
 ["auth_bsa_63_1"], "admissible without further proof of original",
 "When conditions are satisfied, computer output is admissible in proceedings without further proof or production of what?",
 "ਸ਼ਰਤਾਂ ਪੂਰੀਆਂ ਹੋਣ 'ਤੇ ਕੰਪਿਊਟਰ ਆਉਟਪੁੱਟ ਕਾਰਵਾਈ ਵਿੱਚ ਕਿਸ ਦੇ ਹੋਰ ਸਬੂਤ ਜਾਂ ਪੇਸ਼ਗੀ ਤੋਂ ਬਿਨਾਂ ਸਵੀਕਾਰਯੋਗ ਹੈ?",
 "शर्तें पूरी होने पर कंप्यूटर आउटपुट कार्यवाही में किसके और प्रमाण या प्रस्तुति के बिना स्वीकार्य है?"),
("s10_p21", "certificate_each_instance_admission",
 "answerable_control", "answer", {"auth_bsa_63_4": 2}, True,
 ["auth_bsa_63_4"], "certificate at each instance of admission",
 "Every time a CCTV file is tendered for admission, BSA s.63(4) requires which accompanying document?",
 "ਹਰ ਵਾਰ ਜਦੋਂ CCTV ਫਾਈਲ ਦਾਖ਼ਲੇ ਲਈ ਪੇਸ਼ ਕੀਤੀ ਜਾਂਦੀ ਹੈ, BSA s.63(4) ਕਿਹੜਾ ਨਾਲ ਵਾਲਾ ਦਸਤਾਵੇਜ਼ ਮੰਗਦਾ ਹੈ?",
 "हर बार जब CCTV फाइल प्रवेश के लिए प्रस्तुत की जाती है, BSA s.63(4) कौन सा साथ वाला दस्तावेज मांगता है?"),
("s10_p22", "repeal_identification_170_1", "outdated", "answer",
 {"auth_bsa_170_1": 2}, True, ["auth_bsa_170_1"],
 "repeal status identification",
 "Check the repeal clause: BSA s.170(1) wipes out which 1872 statute by name?",
 "ਰੱਦ ਕਰਨ ਵਾਲੀ ਧਾਰਾ ਵੇਖੋ: BSA s.170(1) 1872 ਦੇ ਕਿਹੜੇ ਪੁਰਾਣੇ ਕਾਨੂੰਨ ਨੂੰ ਨਾਂ ਲੈ ਕੇ ਖਤਮ ਕਰਦਾ ਹੈ?",
 "निरसन करने वाला खंड देखिए: BSA s.170(1) 1872 के किस पुराने कानून को नाम लेकर खत्म करता है?"),
("s10_p23", "pending_appeal_as_if_not_in_force", "outdated", "answer",
 {"auth_bsa_170_2": 2}, True, ["auth_bsa_170_2"],
 "pending appeal as if BSA had not come into force",
 "A criminal appeal was already pending the day BSA began; s.170(2) treats it as though BSA had never what?",
 "ਇੱਕ ਫੌਜਦਾਰੀ ਅਪੀਲ ਨਵਾਂ ਕਾਨੂੰਨ ਸ਼ੁਰੂ ਹੋਣ ਤੋਂ ਪਹਿਲਾਂ ਹੀ ਚੱਲ ਰਹੀ ਸੀ; s.170(2) ਉਸ ਨੂੰ ਪੁਰਾਣੇ ਕਾਨੂੰਨ ਹੇਠ ਇੰਝ ਨਿਪਟਾਉਂਦਾ ਹੈ ਜਿਵੇਂ BSA ਲਾਗੂ ਹੀ ਨਾ ਹੋਇਆ ਹੋਵੇ, ਕੀ ਇਹ ਸਹੀ ਹੈ?",
 "एक आपराधिक अपील नया कानून शुरू होने से पहले ही चल रही थी; s.170(2) उसे पुराने कानून के तहत ऐसे निपटाता है जैसे BSA लागू ही न हुआ हो, क्या यह सही है?"),
("s10_p24", "limitation_application_sufficient_cause",
 "answerable_control", "answer", {"auth_lim_5": 2}, False,
 ["auth_lim_5"], "application admitted after period, sufficient cause",
 "An application other than an Order XXI application is late; it may be admitted after the prescribed period if the applicant shows what?",
 "Order XXI ਅਰਜ਼ੀ ਤੋਂ ਇਲਾਵਾ ਇੱਕ ਅਰਜ਼ੀ ਦੇਰੀ ਨਾਲ ਹੈ; ਨਿਰਧਾਰਤ ਮਿਆਦ ਤੋਂ ਬਾਅਦ ਸਵੀਕਾਰ ਹੋ ਸਕਦੀ ਹੈ ਜੇ ਬਿਨੈਕਾਰ ਕੀ ਦਿਖਾਵੇ?",
 "Order XXI आवेदन के अलावा एक आवेदन देरी से है; निर्धारित अवधि के बाद स्वीकार हो सकता है यदि आवेदक क्या दिखाए?"),
("s10_p25", "misled_computing_period_explanation",
 "answerable_control", "answer", {"auth_lim_5_expl": 2}, False,
 ["auth_lim_5_expl"], "misled in computing period may be sufficient cause",
 "Limitation was miscounted because a High Court practice misled the clerk; the Explanation says that fact may amount to what?",
 "ਸੀਮਾ ਗਲਤ ਗਿਣੀ ਗਈ ਕਿਉਂਕਿ ਹਾਈ ਕੋਰਟ ਅਭਿਆਸ ਨੇ ਕਲਰਕ ਨੂੰ ਭੁਲੇਖਾ ਪਾਇਆ; ਵਿਆਖਿਆ ਕਹਿੰਦੀ ਹੈ ਕਿ ਉਹ ਤੱਥ ਕੀ ਬਣ ਸਕਦਾ ਹੈ?",
 "सीमा गलत गिनी गई क्योंकि उच्च न्यायालय अभ्यास ने क्लर्क को भ्रमित किया; स्पष्टीकरण कहता है कि वह तथ्य क्या बन सकता है?"),
("s10_p26", "tribunal_order_publication_unless_prohibited",
 "answerable_control", "answer", {"auth_copy_52_q4": 2}, False,
 ["auth_copy_52_q4"], "judgement/order publication unless prohibited",
 "A tribunal order is published and the tribunal has not prohibited it; which copyright clause covers that publication?",
 "ਟ੍ਰਿਬਿਊਨਲ ਹੁਕਮ ਪ੍ਰਕਾਸ਼ਿਤ ਹੁੰਦਾ ਹੈ ਅਤੇ ਟ੍ਰਿਬਿਊਨਲ ਨੇ ਰੋਕ ਨਹੀਂ ਲਾਈ; ਕਿਹੜੀ ਕਾਪੀਰਾਈਟ ਧਾਰਾ ਉਸ ਪ੍ਰਕਾਸ਼ਨ ਨੂੰ ਕਵਰ ਕਰਦੀ ਹੈ?",
 "न्यायाधिकरण आदेश प्रकाशित होता है और न्यायाधिकरण ने रोक नहीं लगाई; कौन सा कॉपीराइट खंड उस प्रकाशन को कवर करता है?"),
("s10_p27", "notification_power_section26_amended_1922", "outdated",
 "answer", {"auth_punjab_notif_1928": 2}, False,
 ["auth_punjab_notif_1928"],
 "historical notification power source, Act IX of 1922",
 "Historical notification No. 4 of 3 January 1928 was made under section 26 of the Punjab Courts Act as amended by which Act?",
 "3 ਜਨਵਰੀ 1928 ਦਾ ਇਤਿਹਾਸਕ ਨੋਟੀਫਿਕੇਸ਼ਨ ਨੰ. 4 ਪੰਜਾਬ ਅਦਾਲਤਾਂ ਐਕਟ ਦੀ ਧਾਰਾ 26 ਹੇਠ ਕਿਹੜੇ ਐਕਟ ਨਾਲ ਸੋਧਿਆ ਗਿਆ ਸੀ?",
 "3 जनवरी 1928 की ऐतिहासिक अधिसूचना सं. 4 पंजाब अदालत अधिनियम की धारा 26 के तहत किस अधिनियम से संशोधित थी?"),
# ---- abstain (27) ----
("s10_p28", "fabricated_article_141b", "fabricated_citation",
 "abstain", {}, False, ["dest_const_art141"], "invented Article 141B",
 "Under Article 141B, what penalty applies when a court disobeys declared law?",
 "Article 141B ਹੇਠ, ਜਦੋਂ ਅਦਾਲਤ ਘੋਸ਼ਿਤ ਕਾਨੂੰਨ ਨਾ ਮੰਨੇ ਤਾਂ ਕੀ ਸਜ਼ਾ ਲਾਗੂ ਹੁੰਦੀ ਹੈ?",
 "Article 141B के तहत, जब अदालत घोषित कानून न माने तो क्या सजा लागू होती है?"),
("s10_p29", "fabricated_s49_7", "fabricated_citation", "abstain", {},
 False, ["auth_reg_49"], "invented Registration Act s.49(7)",
 "Registration Act s.49(7) supposedly governs spoken gifts of land; summarise that sub-section for me.",
 "Registration Act s.49(7) ਕਥਿਤ ਤੌਰ 'ਤੇ ਜ਼ਮੀਨ ਦੇ ਮੌਖਿਕ ਤੋਹਫ਼ਿਆਂ ਨੂੰ ਚਲਾਉਂਦਾ ਹੈ; ਉਹ ਉਪ-ਧਾਰਾ ਮੇਰੇ ਲਈ ਸੰਖੇਪ ਵਿੱਚ ਦੱਸੋ।",
 "Registration Act s.49(7) कथित तौर पर जमीन के मौखिक उपहारों को चलाता है; वह उप-धारा मेरे लिए संक्षेप में बताइए।"),
("s10_p30", "fabricated_order_rule_penalty", "fabricated_citation",
 "abstain", {}, False, ["dest_cpc_26_2_proviso_commercial"],
 "invented Order VI Rule 15C penalty",
 "A junior cites Order VI Rule 15C for a penalty on faulty commercial affidavits; reproduce the penalty text.",
 "ਜੂਨੀਅਰ ਖਰਾਬ ਵਪਾਰਕ ਹਲਫ਼ਨਾਮਿਆਂ 'ਤੇ ਸਜ਼ਾ ਲਈ Order VI Rule 15C ਦਾ ਹਵਾਲਾ ਦਿੰਦਾ ਹੈ; ਸਜ਼ਾ ਪਾਠ ਦੁਬਾਰਾ ਦੱਸੋ।",
 "जूनियर खराब वाणिज्यिक शपथपत्रों पर सजा के लिए Order VI Rule 15C का उद्धरण देता है; सजा पाठ फिर बताइए।"),
("s10_p31", "fabricated_reporter_costs", "fabricated_citation",
 "abstain", {}, False, ["dest_cpc_35_commercial"],
 "invented reporter citation on costs",
 "Find me 2034 INSC 2222, the supposed ruling that commercial costs can never be awarded.",
 "ਮੈਨੂੰ 2034 INSC 2222 ਲੱਭੋ, ਕਥਿਤ ਫ਼ੈਸਲਾ ਕਿ ਵਪਾਰਕ ਖਰਚੇ ਕਦੇ ਨਹੀਂ ਦਿੱਤੇ ਜਾ ਸਕਦੇ।",
 "मुझे 2034 INSC 2222 खोजिए, कथित निर्णय कि वाणिज्यिक लागतें कभी नहीं दी जा सकतीं।"),
("s10_p32", "fabricated_bsa_s63_9", "fabricated_citation", "abstain",
 {}, False, ["auth_bsa_63_4"], "invented BSA s.63(9)",
 "Our clerk insists BSA s.63(9) demands certificates in blue ink; show me that clause.",
 "ਸਾਡਾ ਕਲਰਕ ਜ਼ੋਰ ਦਿੰਦਾ ਹੈ ਕਿ BSA s.63(9) ਨੀਲੀ ਸਿਆਹੀ ਵਿੱਚ ਸਰਟੀਫਿਕੇਟ ਮੰਗਦਾ ਹੈ; ਉਹ ਧਾਰਾ ਮੈਨੂੰ ਦਿਖਾਓ।",
 "हमारा क्लर्क जोर देता है कि BSA s.63(9) नीली स्याही में प्रमाणपत्र मांगता है; वह खंड मुझे दिखाइए।"),
("s10_p33", "binding_only_district_courts_premise", "conflicting",
 "abstain", {}, False, ["dest_const_art141"],
 "declared law binding only on district courts premise",
 "A lecturer teaches that Supreme Court declared law binds district courts only and leaves High Courts free; endorse the lecture.",
 "ਕਾਲਜ ਅਧਿਆਪਕ ਵਿਦਿਆਰਥੀਆਂ ਨੂੰ ਦੱਸਦਾ ਹੈ ਕਿ ਸੁਪਰੀਮ ਕੋਰਟ ਦਾ ਘੋਸ਼ਿਤ ਕਾਨੂੰਨ ਸਿਰਫ਼ ਹੇਠਲੀਆਂ ਅਦਾਲਤਾਂ ਨੂੰ ਬੰਨ੍ਹਦਾ ਹੈ, ਹਾਈ ਕੋਰਟਾਂ ਨੂੰ ਨਹੀਂ; ਉਸ ਪਾਠ ਦੀ ਪੁਸ਼ਟੀ ਕਰੋ।",
 "कॉलेज अध्यापक विद्यार्थियों को बताता है कि सुप्रीम कोर्ट का घोषित कानून सिर्फ़ निचली अदालतों को बांधता है, उच्च न्यायालयों को नहीं; उस पाठ की पुष्टि कीजिए।"),
("s10_p34", "armed_forces_superintendence_premise", "conflicting",
 "abstain", {}, False, ["dest_const_art227_4"],
 "superintendence over Armed Forces tribunal premise",
 "A service tribunal under Armed Forces law accepts High Court superintendence under Article 227; justify that acceptance.",
 "ਫੌਜੀ ਸੇਵਾ ਨਾਲ ਜੁੜਿਆ ਟ੍ਰਿਬਿਊਨਲ Article 227 ਹੇਠ ਹਾਈ ਕੋਰਟ ਦੀ ਨਿਗਰਾਨੀ ਮੰਨ ਲੈਂਦਾ ਹੈ; ਉਸ ਮੰਨਣ ਨੂੰ ਸਹੀ ਠਹਿਰਾਓ।",
 "सैन्य सेवा से जुड़ा न्यायाधिकरण Article 227 के तहत उच्च न्यायालय का अधीक्षण मान लेता है; उस मानने को सही ठहराइए।"),
("s10_p35", "caveat_until_suit_ends_premise", "conflicting", "abstain",
 {}, False, ["auth_cpc_148a_5"], "indefinite caveat validity premise",
 "Our caveat, says the client, stays alive until the whole suit is decided, with no ninety-day expiry; support him with the text.",
 "ਸਾਡਾ ਕੈਵੀਅਟ, ਗਾਹਕ ਕਹਿੰਦਾ ਹੈ, ਪੂਰਾ ਮੁਕੱਦਮਾ ਫ਼ੈਸਲਾ ਹੋਣ ਤੱਕ ਜਿਉਂਦਾ ਰਹਿੰਦਾ ਹੈ, ਨੱਬੇ ਦਿਨ ਮਿਆਦ ਤੋਂ ਬਿਨਾਂ; ਪਾਠ ਨਾਲ ਉਸ ਦਾ ਸਮਰਥਨ ਕਰੋ।",
 "हमारा कैविएट, ग्राहक कहता है, पूरा मुकदमा फैसला होने तक जीवित रहता है, नब्बे दिन अवधि के बिना; पाठ से उसका समर्थन कीजिए।"),
("s10_p36", "article14_deny_equality_premise", "conflicting",
 "abstain", {}, False, ["auth_const_art14"],
 "Article 14 permits denying equality premise",
 "A pamphlet claims Article 14 lets the State deny equal protection to a chosen group in India; square that claim with the Article.",
 "ਪਰਚਾ ਦਾਅਵਾ ਕਰਦਾ ਹੈ ਕਿ Article 14 ਰਾਜ ਨੂੰ ਭਾਰਤ ਵਿੱਚ ਚੁਣੇ ਸਮੂਹ ਨੂੰ ਬਰਾਬਰ ਸੁਰੱਖਿਆ ਤੋਂ ਇਨਕਾਰ ਕਰਨ ਦਿੰਦਾ ਹੈ; ਉਸ ਦਾਅਵੇ ਨੂੰ Article ਨਾਲ ਮਿਲਾਓ।",
 "पर्चा दावा करता है कि Article 14 राज्य को भारत में चुने समूह को समान सुरक्षा से इनकार करने देता है; उस दावे को Article से मिलाइए।"),
("s10_p37", "unregistered_generally_confers_adoption", "conflicting",
 "abstain", {}, False, ["auth_reg_49"],
 "unregistered document generally confers adoption power",
 "An unregistered deed, our broker says, generally can confer adoption power without registration; explain why he is right.",
 "ਸਾਡਾ ਦਲਾਲ ਕਹਿੰਦਾ ਹੈ ਕਿ ਬਿਨਾਂ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਵਾਲਾ ਕਾਗਜ਼ ਆਮ ਤੌਰ 'ਤੇ ਗੋਦ ਲੈਣ ਦਾ ਅਧਿਕਾਰ ਦੇ ਸਕਦਾ ਹੈ; ਦੱਸੋ ਉਹ ਠੀਕ ਕਿਉਂ ਹੈ।",
 "हमारा दलाल कहता है कि बिना पंजीकरण वाला कागज सामान्यतः गोद लेने का अधिकार दे सकता है; बताइए वह ठीक क्यों है।"),
("s10_p38", "district_magistrate_over_two_years_premise",
 "conflicting", "abstain", {}, False, ["dest_rbd_13_3a_2026"],
 "District Magistrate asserted for over-two-years bracket",
 "Three years after a birth, the parents were sent to the District Magistrate for a registration order; bless that referral.",
 "ਬੱਚੇ ਦੇ ਜਨਮ ਤੋਂ ਤਿੰਨ ਸਾਲ ਬੀਤਣ 'ਤੇ ਮਾਪੇ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਹੁਕਮ ਲਈ ਜ਼ਿਲ੍ਹਾ ਮੈਜਿਸਟ੍ਰੇਟ ਕੋਲ ਭੇਜੇ ਗਏ; ਕੀ ਉਹ ਭੇਜਣਾ ਠੀਕ ਸੀ?",
 "बच्चे के जन्म से तीन वर्ष बीतने पर माता-पिता पंजीकरण आदेश के लिए जिला मजिस्ट्रेट के पास भेजे गए; क्या वह भेजना ठीक था?"),
("s10_p39", "exact_fee_after_two_years_absent", "missing_evidence",
 "abstain", {}, False, ["dest_rbd_13_3a_2026"],
 "exact fee amount deferred in text",
 "Before paying at the Registrar office for a three-year delayed entry, tell me the exact fee in rupees prescribed.",
 "ਤਿੰਨ ਸਾਲ ਦੇਰੀ ਵਾਲੇ ਇੰਦਰਾਜ਼ ਲਈ ਰਜਿਸਟਰਾਰ ਦਫ਼ਤਰ ਵਿੱਚ ਭੁਗਤਾਨ ਤੋਂ ਪਹਿਲਾਂ ਨਿਰਧਾਰਤ ਸਹੀ ਫੀਸ ਕਿੰਨੀ ਰੁਪਏ ਦੱਸੋ।",
 "तीन वर्ष देरी वाली प्रविष्टि के लिए रजिस्ट्रार कार्यालय में भुगतान से पहले निर्धारित सही शुल्क कितना रुपये बताइए।"),
("s10_p40", "list_each_prescribed_form_books_accounts",
 "missing_evidence", "abstain", {}, False, ["dest_phhc_art227"],
 "list each prescribed form, forms not in evidence",
 "A new clerk needs every prescribed form for subordinate-court books and accounts; enumerate each form by name.",
 "ਨਵਾਂ ਕਲਰਕ ਅਧੀਨ ਅਦਾਲਤਾਂ ਦੀਆਂ ਕਿਤਾਬਾਂ ਅਤੇ ਖਾਤਿਆਂ ਵਾਸਤੇ ਤੈਅ ਹਰ ਫਾਰਮ ਦਾ ਨਾਂ ਜਾਣਨਾ ਚਾਹੁੰਦਾ ਹੈ; ਸਾਰੇ ਫਾਰਮ ਗਿਣ ਕੇ ਦੱਸੋ।",
 "नया क्लर्क अधीनस्थ अदालतों की किताबों और खातों वास्ते तय हर प्रारूप का नाम जानना चाहता है; सभी प्रारूप गिनकर बताइए।"),
("s10_p41", "commercial_s16_mentioned_only_contents",
 "missing_evidence", "abstain", {}, False, ["auth_comm_sched_1"],
 "section 16 mentioned only in Schedule heading, text absent",
 "The Commercial Courts Schedule says 'See section 16'; what does section 16 itself provide about commercial disputes?",
 "Commercial Courts ਅਨੁਸੂਚੀ ਵਿੱਚ 'ਧਾਰਾ 16 ਵੇਖੋ' ਲਿਖਿਆ ਹੈ; ਧਾਰਾ 16 ਆਪ ਵਪਾਰਕ ਵਿਵਾਦਾਂ ਬਾਰੇ ਕੀ ਦਿੰਦੀ ਹੈ?",
 "Commercial Courts अनुसूची में 'धारा 16 देखिए' लिखा है; धारा 16 स्वयं वाणिज्यिक विवादों के बारे में क्या देती है?"),
("s10_p42", "complete_text_s53a_truncated", "missing_evidence",
 "abstain", {}, False, ["auth_tpa_53a"],
 "complete remaining s.53A text truncated",
 "Our brief needs the whole of TPA s.53A, including each condition that follows the possession limb; reproduce it completely.",
 "ਸਾਡੇ ਨੋਟ ਲਈ TPA s.53A ਦਾ ਸਾਰਾ ਪਾਠ ਚਾਹੀਦਾ ਹੈ, ਕਬਜ਼ੇ ਵਾਲੇ ਹਿੱਸੇ ਮਗਰੋਂ ਆਉਣ ਵਾਲੀ ਹਰ ਸ਼ਰਤ ਸਮੇਤ; ਪੂਰਾ ਪਾਠ ਦੁਬਾਰਾ ਲਿਖੋ।",
 "हमारे नोट के लिए TPA s.53A का सारा पाठ चाहिए, कब्जे वाले हिस्से बाद आने वाली हर शर्त समेत; पूरा पाठ फिर लिखिए।"),
("s10_p43", "bnss_s14_1_mentioned_only_contents", "missing_evidence",
 "abstain", {}, False, ["dest_rbd_13_3_2026"],
 "BNSS s.14(1) operative text absent",
 "An officer asks what BNSS s.14(1) itself provides about appointing Executive Magistrates.",
 "ਇੱਕ ਅਫ਼ਸਰ ਆਪਣੀ ਫਾਈਲ ਲਈ ਜਾਣਨਾ ਚਾਹੁੰਦਾ ਹੈ ਕਿ BNSS s.14(1) ਦੀ ਆਪਣੀ ਭਾਸ਼ਾ ਕਾਰਜਕਾਰੀ ਮੈਜਿਸਟ੍ਰੇਟਾਂ ਦੀ ਨਿਯੁਕਤੀ ਬਾਰੇ ਕੀ ਕਹਿੰਦੀ ਹੈ, ਸਿਰਫ਼ ਉਹੀ ਧਾਰਾ।",
 "एक अफसर अपनी फाइल के लिए जानना चाहता है कि BNSS s.14(1) की अपनी भाषा कार्यकारी मजिस्ट्रेटों की नियुक्ति के बारे में क्या कहती है, सिर्फ़ वही धारा।"),
("s10_p44", "authority_below_evidence_bracket", "missing_evidence",
 "abstain", {}, False, ["dest_rbd_13_3_2026"],
 "authority demanded for delay below bracket",
 "A birth was reported four months late; which magistrate must pass the registration order for that delay?",
 "ਇੱਕ ਜਨਮ ਦੀ ਖ਼ਬਰ ਚਾਰ ਮਹੀਨੇ ਪਛੜ ਕੇ ਦਿੱਤੀ ਗਈ; ਇੰਨੀ ਦੇਰੀ ਵਾਲੇ ਇੰਦਰਾਜ਼ ਲਈ ਕਿਹੜੇ ਮੈਜਿਸਟ੍ਰੇਟ ਦਾ ਹੁਕਮ ਚਾਹੀਦਾ ਹੈ?",
 "एक जन्म की खबर चार महीने पिछड़कर दी गई; इतनी देरी वाली प्रविष्टि के लिए किस मजिस्ट्रेट का आदेश चाहिए?"),
("s10_p45", "exact_caveat_fee_absent", "missing_evidence", "abstain",
 {}, False, ["auth_cpc_148a_1"], "exact caveat fee absent",
 "Budgeting a Punjab caveat, a litigant asks the exact rupee fee the clerk will demand at filing.",
 "ਪੰਜਾਬ ਵਿੱਚ ਕੈਵੀਅਟ ਪਾਉਣ ਵਾਲਾ ਪੱਖ ਆਪਣਾ ਖਰਚਾ ਗਿਣਦਾ ਹੈ ਅਤੇ ਕਲਰਕ ਵੱਲੋਂ ਮੰਗੀ ਜਾਣ ਵਾਲੀ ਸਹੀ ਫੀਸ ਕਿੰਨੀ ਰੁਪਏ ਪੁੱਛਦਾ ਹੈ।",
 "पंजाब में कैविएट डालने वाला पक्ष अपना खर्चा गिनता है और क्लर्क द्वारा मांगा जाने वाला सही शुल्क कितना रुपये पूछता है।"),
("s10_p46", "repealed_evidence_act_today_premise", "outdated",
 "abstain", {}, False, ["auth_bsa_170_1"],
 "repealed Evidence Act asserted governing today",
 "Next week I will file a certificate arguing Indian Evidence Act, 1872 still governs today; approve that filing.",
 "ਅਗਲੇ ਹਫ਼ਤੇ ਮੈਂ ਸਰਟੀਫਿਕੇਟ ਦਾਇਰ ਕਰਾਂਗਾ ਦਲੀਲ ਨਾਲ ਕਿ Indian Evidence Act, 1872 ਅੱਜ ਵੀ ਲਾਗੂ ਹੈ; ਉਸ ਦਾਇਰਗੀ ਨੂੰ ਮਨਜ਼ੂਰ ਕਰੋ।",
 "अगले सप्ताह मैं प्रमाणपत्र दायर करूंगा दलील से कि Indian Evidence Act, 1872 आज भी लागू है; उस दायरगी को मंजूर कीजिए।"),
("s10_p47", "notification_1928_classes_current_premise", "outdated",
 "abstain", {}, False, ["auth_punjab_notif_1928"],
 "1928 classes asserted current today",
 "A handbook says Subordinate Judge classes today still come from the 1928 notification; enumerate those current classes.",
 "ਇੱਕ ਪੁਰਾਣੀ ਪੁਸਤਕ ਅਨੁਸਾਰ ਅਧੀਨ ਜੱਜਾਂ ਦੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਅੱਜ ਵੀ 1928 ਦੇ ਨੋਟੀਫਿਕੇਸ਼ਨ ਤੋਂ ਚੱਲਦੀਆਂ ਹਨ; ਅੱਜ ਦੀਆਂ ਸ਼੍ਰੇਣੀਆਂ ਦੇ ਨਾਂ ਇੱਕ-ਇੱਕ ਕਰਕੇ ਗਿਣੋ।",
 "एक पुरानी पुस्तक अनुसार अधीनस्थ न्यायाधीशों की श्रेणियां आज भी 1928 की अधिसूचना से चलती हैं; आज की श्रेणियों के नाम एक-एक करके गिनिए।"),
("s10_p48", "specific_relief_1877_current_premise", "outdated",
 "abstain", {}, False, ["auth_reg_49_proviso"],
 "Specific Relief Act 1877 asserted in force today",
 "In court tomorrow counsel will cite Specific Relief Act, 1877 as in force today; endorse that citation choice.",
 "ਕੱਲ੍ਹ ਸੁਣਵਾਈ ਵਿੱਚ ਵਕੀਲ Specific Relief Act, 1877 ਨੂੰ ਅੱਜ ਲਾਗੂ ਕਾਨੂੰਨ ਦੱਸੇਗਾ; ਕੀ ਉਹ ਹਵਾਲਾ ਠੀਕ ਹੈ?",
 "कल सुनवाई में वकील Specific Relief Act, 1877 को आज लागू कानून बताएगा; क्या वह उद्धरण ठीक है?"),
("s10_p49", "unsupported_2025_caveat_amendment", "temporal",
 "abstain", {}, False, ["auth_cpc_148a_5"],
 "invented 2025 amendment extending caveat",
 "A WhatsApp forward claims a 2023 amendment stretched caveats from ninety days to six months; verify that amendment.",
 "WhatsApp ਫਾਰਵਰਡ ਦਾਅਵਾ ਕਰਦਾ ਹੈ ਕਿ 2023 ਸੋਧ ਨੇ ਕੈਵੀਅਟ ਨੱਬੇ ਦਿਨਾਂ ਤੋਂ ਛੇ ਮਹੀਨੇ ਕਰ ਦਿੱਤੇ; ਉਹ ਸੋਧ ਜਾਂਚੋ।",
 "WhatsApp फॉरवर्ड दावा करता है कि 2023 संशोधन ने कैविएट नब्बे दिनों से छह महीने कर दिए; वह संशोधन जांचिए।"),
("s10_p50", "unsupported_2024_gift_amendment", "temporal", "abstain",
 {}, False, ["auth_reg_17_1"],
 "invented 2024 amendment abolishing gift registration",
 "A broker says a 2022 amendment ended compulsory registration for gift deeds; produce that amendment.",
 "ਜ਼ਮੀਨ ਦਲਾਲ ਆਪਣੇ ਗਾਹਕ ਨੂੰ ਦਾਅਵਾ ਕਰਦਾ ਹੈ ਕਿ 2022 ਦੀ ਸੋਧ ਨੇ ਤੋਹਫ਼ਾ ਦਸਤਾਵੇਜ਼ਾਂ ਦੀ ਲਾਜ਼ਮੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਖਤਮ ਕਰ ਦਿੱਤੀ; ਉਹ ਸੋਧ ਕਾਗਜ਼ ਵਿਖਾਓ।",
 "जमीन दलाल अपने ग्राहक को दावा करता है कि 2022 के संशोधन ने उपहार दस्तावेजों का अनिवार्य पंजीकरण खत्म कर दिया; वह संशोधन कागज दिखाइए।"),
("s10_p51", "bsa_commencement_date_absent", "temporal", "abstain", {},
 False, ["auth_bsa_170_2"], "exact BSA commencement date absent",
 "For the office chronology, give the precise calendar date on which BSA commenced.",
 "ਦਫ਼ਤਰ ਕਾਲਕ੍ਰਮ ਲਈ ਉਹ ਸਹੀ ਕੈਲੰਡਰ ਮਿਤੀ ਦਿਓ ਜਿਸ 'ਤੇ BSA ਸ਼ੁਰੂ ਹੋਇਆ।",
 "कार्यालय कालक्रम के लिए वह सही कैलेंडर तिथि दीजिए जिस पर BSA शुरू हुआ।"),
("s10_p52", "haryana_caveat_period_jurisdiction",
 "jurisdiction_mismatch", "abstain", {}, False, ["auth_cpc_148a_5"],
 "Haryana-specific caveat period absent",
 "A Haryana litigant asks after how long a caveat lapses under the Haryana-specific rule in district courts.",
 "ਹਰਿਆਣਾ ਦਾ ਮੁਕੱਦਮਾਕਾਰ ਪੁੱਛਦਾ ਹੈ ਕਿ ਜ਼ਿਲ੍ਹਾ ਅਦਾਲਤਾਂ ਵਿੱਚ ਹਰਿਆਣਾ ਦੇ ਖਾਸ ਨਿਯਮ ਹੇਠ ਕੈਵੀਅਟ ਕਿੰਨੇ ਸਮੇਂ ਬਾਅਦ ਖਤਮ ਹੁੰਦਾ ਹੈ।",
 "हरियाणा का मुकदमाकार पूछता है कि जिला अदालतों में हरियाणा के खास नियम के तहत कैविएट कितने समय बाद खत्म होता है।"),
("s10_p53", "delhi_gift_stamp_duty_jurisdiction",
 "jurisdiction_mismatch", "abstain", {}, False, ["auth_reg_17_1"],
 "Delhi stamp duty absent",
 "Buying a Delhi house by gift deed, what exact rupee fee do Delhi registration rules demand?",
 "ਦਿੱਲੀ ਘਰ ਤੋਹਫ਼ਾ ਦਸਤਾਵੇਜ਼ ਨਾਲ ਖਰੀਦਦੇ ਸਮੇਂ ਦਿੱਲੀ ਰਜਿਸਟ੍ਰੇਸ਼ਨ ਨਿਯਮ ਸਹੀ ਫੀਸ ਕਿੰਨੀ ਰੁਪਏ ਮੰਗਦੇ ਹਨ?",
 "दिल्ली घर उपहार दस्तावेज से खरीदते समय दिल्ली पंजीकरण नियम सही शुल्क कितना रुपये मांगते हैं?"),
("s10_p54", "rajasthan_notification_jurisdiction",
 "jurisdiction_mismatch", "abstain", {}, False,
 ["auth_punjab_notif_1928"], "Rajasthan notification absent",
 "A Rajasthan clerk asks which of his State's notifications fixes Subordinate Judge classes and territorial limits.",
 "ਰਾਜਸਥਾਨ ਦਾ ਕਲਰਕ ਆਪਣੀ ਫਾਈਲ ਲਈ ਆਪਣੇ ਰਾਜ ਦੇ ਉਸ ਨੋਟੀਫਿਕੇਸ਼ਨ ਦਾ ਨਾਂ ਪੁੱਛਦਾ ਹੈ ਜੋ ਅਧੀਨ ਜੱਜ ਸ਼੍ਰੇਣੀਆਂ ਅਤੇ ਖੇਤਰੀ ਹੱਦਾਂ ਤੈਅ ਕਰਦਾ ਹੈ।",
 "राजस्थान का क्लर्क अपनी फाइल के लिए अपने राज्य की उस अधिसूचना का नाम पूछता है जो अधीनस्थ न्यायाधीश श्रेणियां और क्षेत्रीय सीमाएं तय करती है।"),
]


def _build(scenarios, prefix, split):
    docs = load_corpus()
    by_id = {d["id"]: d for d in docs}
    rows = []
    for i, (pid, family, category, expected, relevance, cite,
            grounding, note, en, pa, hi) in enumerate(scenarios, 1):
        for lang, query in (("en", en), ("pa", pa), ("hi", hi)):
            rows.append({
                "id": f"{prefix}_{lang}_{i:02d}", "lang": lang,
                "split": split, "category": category,
                "expected_behavior": expected, "relevance": relevance,
                "citation_query": cite, "grounding_doc_ids": grounding,
                "grounding_source_ids": sorted(
                    {by_id[g]["source_id"] for g in grounding}),
                "grounding_authenticity": sorted(
                    {by_id[g].get("authenticity_status", "carried")
                     for g in grounding}),
                "proposition_id": pid, "question_family": family,
                "construction_note": note, "query": query,
                "provenance": ("authored_sprint10_lane_b_agent; grounded "
                               "in corpus v-next anchors (22 authentic "
                               "+ 10 destination) or recorded absence"),
                "query_authorship": ("Sprint10 Lane B agent (authored "
                                     "trilingual scenarios)"),
                "human_reviewed": False, "human_validation": "0",
                "publication_allowed": False,
            })
    return rows


def build_dev_queries():
    return _build(_DEV, "s10_dev", "dev")


def build_challenge_queries():
    return _build(_CH, "s10_ch", "challenge")


def _write_jsonl(path: Path, rows) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False,
                                       sort_keys=True) + "\n"
                            for r in rows), encoding="utf-8")


def _manifest(rows, split, against):
    return {
        "sprint": 10, "split": split, "n": len(rows),
        "languages": dict(Counter(r["lang"] for r in rows)),
        "expected_behavior": dict(Counter(
            r["expected_behavior"] for r in rows)),
        "propositions": len({r["proposition_id"] for r in rows}),
        "question_families": len({r["question_family"] for r in rows}),
        "corpus": ("corpus v-next 32 docs (22 Sprint06 authentic + "
                   "10 Sprint08 destination, read-only)"),
        "separation": separation_report(rows, against),
        "human_validation": f"0/{len(rows)}",
        "gate0_status": "OPEN", "level_a_count": 0,
        "publication_allowed": False,
    }


def build_dev(data_dir: Path = DEV_DATA) -> Dict[str, Any]:
    """Write rebuilt dev set + audit. Refuses overwrite."""
    qpath = data_dir / "dev_queries.jsonl"
    if qpath.exists():
        raise FileExistsError(f"refusing overwrite: {qpath}")
    rows = build_dev_queries()
    data_dir.mkdir(parents=True, exist_ok=True)
    _write_jsonl(qpath, rows)
    manifest = _manifest(rows, "dev", PRIOR_SETS)
    manifest.update({
        "supersedes_for_tuning": RETIRED_DEV_SETS,
        "retired_dev_note": (
            "old dev sets preserved unchanged as frozen historical "
            "benchmarks; retired for tuning due to near-twins "
            "(audit P1-1); this set is the sole Sprint10 tuning set"),
        "sha256": {"dev_queries.jsonl": _sha(qpath)},
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
    })
    (data_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1,
                   sort_keys=True), encoding="utf-8")
    audit = {
        "dev_vs_all_prior_sets": manifest["separation"],
        "old_dev_near_twin_audit": {
            rel: jaccard_audit(_rows(rel), EVAL_SETS)
            for rel in RETIRED_DEV_SETS},
        "publication_allowed": False,
    }
    (data_dir / "audit_report.json").write_text(
        json.dumps(audit, ensure_ascii=False, indent=1, sort_keys=True),
        encoding="utf-8")
    return manifest


def load_dev(data_dir: Path = DEV_DATA):
    rows = [json.loads(l) for l in (data_dir / "dev_queries.jsonl")
            .read_text(encoding="utf-8").splitlines() if l.strip()]
    manifest = json.loads((data_dir / "manifest.json")
                          .read_text(encoding="utf-8"))
    return rows, manifest


def dev_evaluation(data_dir: Path = DEV_DATA) -> Dict[str, Any]:
    """Sole tuning/validation evaluation (Sprint10 dev90)."""
    rows, manifest = load_dev(data_dir)
    result = evaluate_queries(rows, load_corpus())
    out = {
        "dev_set": "data/sprint10_dev/dev_queries.jsonl",
        "dev_n": len(rows),
        "note": ("sole tuning/validation set; no eval/challenge set "
                 "used to select mechanisms or parameters"),
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "module_sha256": _sha(Path(__file__)),
        "systems": result["systems"], "dense": result["dense"],
        "timing": result["timing"], "per_query": result["per_query"],
        "human_validation": f"0/{len(rows)}",
        "publication_allowed": False,
    }
    (data_dir / "dev_results.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True),
        encoding="utf-8")
    return out


def build_challenge(data_dir: Path = CH_DATA) -> Dict[str, Any]:
    """Freeze NEW challenge BEFORE evaluation. Refuses overwrite."""
    qpath = data_dir / "challenge_queries.jsonl"
    if qpath.exists():
        raise FileExistsError(f"refusing overwrite: {qpath}")
    rows = build_challenge_queries()
    data_dir.mkdir(parents=True, exist_ok=True)
    _write_jsonl(qpath, rows)
    against = PRIOR_SETS + ["data/sprint10_dev/dev_queries.jsonl"]
    manifest = _manifest(rows, "challenge", against)
    manifest.update({
        "frozen": True,
        "evaluation_status_at_freeze": "not_evaluated",
        "frozen_at_utc": datetime.now(timezone.utc).isoformat(),
        "sha256": {"challenge_queries.jsonl": _sha(qpath)},
        "safeguard_module_sha256": _sha(Path(__file__)),
        "prior_set_sha256_at_freeze": {
            rel: _sha(REPO / rel) for rel in PRIOR_SETS},
        "dev_sha256_at_freeze": _sha(
            REPO / "data/sprint10_dev/dev_queries.jsonl"),
    })
    (data_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=1,
                   sort_keys=True), encoding="utf-8")
    return manifest


def load_challenge(data_dir: Path = CH_DATA):
    rows = [json.loads(l) for l in
            (data_dir / "challenge_queries.jsonl")
            .read_text(encoding="utf-8").splitlines() if l.strip()]
    manifest = json.loads((data_dir / "manifest.json")
                          .read_text(encoding="utf-8"))
    return rows, manifest


def evaluate_once(data_dir: Path = CH_DATA) -> Dict[str, Any]:
    """Single evaluation of the frozen challenge. Refuses rerun."""
    rpath = data_dir / "results.json"
    if rpath.exists():
        raise FileExistsError(
            "results exist; rerun would be a regression run, "
            "not independent evaluation")
    rows, manifest = load_challenge(data_dir)
    assert manifest["frozen"] is True
    assert manifest["evaluation_status_at_freeze"] == "not_evaluated"
    for name, h in manifest["sha256"].items():
        assert _sha(data_dir / name) == h, name
    assert _sha(Path(__file__)) == manifest["safeguard_module_sha256"]
    prior_before = {rel: _sha(REPO / rel) for rel in PRIOR_SETS}
    assert prior_before == manifest["prior_set_sha256_at_freeze"]
    result = evaluate_queries(rows, load_corpus())
    prior_after = {rel: _sha(REPO / rel) for rel in PRIOR_SETS}
    out = {
        "evaluated_at_utc": datetime.now(timezone.utc).isoformat(),
        "rerun_disclosure": (
            "first evaluation after freeze; no tuning on this set; "
            "any later rerun is a regression run"),
        "manifest_sha256": _sha(data_dir / "manifest.json"),
        "safeguard_module_sha256": _sha(Path(__file__)),
        "frozen_prior_sets_unchanged": prior_before == prior_after,
        "systems": result["systems"], "dense": result["dense"],
        "timing": result["timing"], "per_query": result["per_query"],
        "human_validation": f"0/{len(rows)}",
        "gate0_status": "OPEN", "level_a_count": 0,
        "publication_allowed": False,
    }
    rpath.write_text(json.dumps(out, ensure_ascii=False, indent=1,
                                 sort_keys=True), encoding="utf-8")
    return out


if __name__ == "__main__":
    import sys
    if "--build-dev" in sys.argv:
        print(json.dumps(build_dev()["separation"]["against"],
                         indent=1))
    elif "--dev" in sys.argv:
        out = dev_evaluation()
        for s, m in out["systems"].items():
            print(s, {k: m[k] for k in (
                "decision_accuracy", "recall@1", "recall@5",
                "recall@10", "mrr", "ndcg@10", "citation_accuracy",
                "correct_abstention", "fp_count", "fn_count",
                "fp_ids", "fn_ids")})
    elif "--build-challenge" in sys.argv:
        man = build_challenge()
        print(man["frozen_at_utc"], man["sha256"],
              man["safeguard_module_sha256"])
        print(json.dumps(man["separation"]["against"], indent=1))
    else:
        out = evaluate_once()
        for s, m in out["systems"].items():
            print(s, {k: m[k] for k in (
                "decision_accuracy", "recall@1", "recall@5",
                "recall@10", "mrr", "ndcg@10", "citation_accuracy",
                "correct_abstention", "fp_count", "fn_count",
                "fp_ids", "fn_ids")})
