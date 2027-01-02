"""Sprint13 Lane B: query intelligence (additive module, pure functions).

Covers decomposition, PA/EN/HI terminology expansion, normalization
(Gurmukhi/Devanagari/transliteration), parent-child expansion,
hierarchical statutory ranking, evidence sufficiency, and the bounded
corrective-retrieval/abstention decision. No retrieval files are touched.
"""
import pytest

from lexagent.query_intelligence import (
    build_parent_index,
    child_context,
    decide_corrective_retrieval,
    decompose_query,
    detect_script,
    expand_legal_terms,
    expand_to_parents,
    extract_citations,
    fuse_subquery_rankings,
    hierarchy_specificity,
    normalize_query,
    parse_hierarchy_ref,
    plan_query,
    rank_hierarchical,
    score_evidence_sufficiency,
    script_variants,
    transliterate_indic,
)

# --------------------------------------------------------------- normalize

def test_normalize_pa_hi_digits_and_section_sign():
    assert normalize_query("ਧਾਰਾ ੫") == "ਧਾਰਾ 5"
    assert normalize_query("धारा ५") == "धारा 5"
    assert normalize_query("§ 148A CPC") == "section 148 a cpc"


def test_normalize_folds_tippi_addak_nukta_zwj():
    # tippi/bindi and addak spelling variants collapse (search-only)
    assert normalize_query("ਸੰਮਨ") == normalize_query("ਸਮਨ")
    assert normalize_query("ਮੁਕੱਦਮਾ") == normalize_query("ਮੁਕਦਮਾ")
    # nukta: ਜ਼ਮਾਨਤ -> ਜਮਾਨਤ ; ज़मानत -> जमानत
    assert normalize_query("ਜ਼ਮਾਨਤ") == "ਜਮਾਨਤ"
    assert normalize_query("ज़मानत") == "जमानत"
    assert normalize_query("ਜ਼ਮਾਨਤ\u200d") == "ਜਮਾਨਤ"


def test_normalize_roman_transliteration_variants():
    assert normalize_query("Zamaanat") == normalize_query("jamanat") == "zamanat"
    assert normalize_query("adaalat mein muqaddama") == "adalat mein muqadma"
    assert normalize_query("dhaara 5 qanoon") == "dhara 5 kanoon"


def test_detect_script_and_transliteration_variants():
    assert detect_script("bail") == "en"
    assert detect_script("ਜ਼ਮਾਨਤ") == "pa"
    assert detect_script("जमानत") == "hi"
    assert detect_script("ਜ਼ਮਾਨਤ bail") == "pa+en"
    assert transliterate_indic("ਧਾਰਾ") == "धारा"
    assert transliterate_indic("धारा") == "ਧਾਰਾ"
    variants = script_variants("ਜ਼ਮਾਨਤ")
    assert len(variants) == 2 and variants[0] != variants[1]
    assert script_variants("bail") == ("bail",)
    assert script_variants("") == ()


# --------------------------------------------------------------- expansion

def test_expand_punjabi_to_english_with_statute_hint():
    r = expand_legal_terms("ਅਰਜ਼ੀ ਦਾਵਾ ਖਾਰਜ")
    assert r.script == "pa"
    assert "plaint" in r.expanded and "rejection" in r.expanded
    assert "Order VII Rule 11 CPC" in r.statute_hints
    assert any(m["source"] == "ਅਰਜ਼ੀ ਦਾਵਾ" for m in r.mapped_terms)


def test_expand_hindi_to_english_with_statute_hint():
    r = expand_legal_terms("वादपत्र खारिज")
    assert r.script == "hi"
    assert "plaint" in r.expanded
    assert "Order VII Rule 11 CPC" in r.statute_hints


def test_expand_english_to_pa_hi():
    r = expand_legal_terms("anticipatory bail")
    assert r.script == "en"
    assert "ਅਗਾਊਂ ਜ਼ਮਾਨਤ" in r.expanded or "अग्रिम जमानत" in r.expanded


def test_expand_roman_to_english_and_indic():
    r = expand_legal_terms("zamaanat di arji")
    assert "bail" in r.expanded
    assert "ਜ਼ਮਾਨਤ" in r.expanded and "जमानत" in r.expanded
    assert any(m["source"] == "zamanat" for m in r.mapped_terms)


def test_expand_is_deterministic_and_capped():
    q = "ਜ਼ਮਾਨਤ ਅਪੀਲ ਮਿਆਦ ਸਬੂਤ ਗਵਾਹ ਅਦਾਲਤ"
    assert expand_legal_terms(q) == expand_legal_terms(q)
    assert len(expand_legal_terms(q, max_added=3).added_terms) <= 3


# --------------------------------------------------------------- citations

def test_extract_citations_en_pa_hi():
    cites = extract_citations("Section 5 Limitation Act and Order VII Rule 11 CPC")
    assert {"kind": "section", "value": "5", "raw": "Section 5"} in cites
    assert any(c["kind"] == "order_rule" and c["value"] == "Order VII Rule 11"
               for c in cites)
    assert extract_citations("ਧਾਰਾ ੫")[0]["value"] == "5"
    assert extract_citations("धारा ५")[0]["value"] == "5"
    # deduped, order preserved; extraction never verifies existence
    assert len(extract_citations("Section 5, section 5")) == 1
    assert extract_citations("no citation here") == ()


# --------------------------------------------------------------- decomposition

def test_decompose_simple_query_single_subquery():
    plan = decompose_query("bail conditions")
    assert len(plan.subqueries) == 1
    assert plan.subqueries[0].kind == "original" and plan.subqueries[0].hop == 0
    assert not plan.is_multi_hop
    assert plan.publication_allowed is False
    # a terminology statute hint alone adds one hop-2 anchor subquery
    anchored = decompose_query("anticipatory bail")
    assert [s.kind for s in anchored.subqueries] == ["original", "statute_anchor"]
    assert "Section 482 BNSS" in anchored.subqueries[1].text


def test_decompose_multi_hop_english():
    plan = decompose_query(
        "What is the limitation for appeal and when is sufficient cause "
        "accepted under Section 5?")
    kinds = [s.kind for s in plan.subqueries]
    assert plan.is_multi_hop
    assert kinds[0] == "original" and "clause" in kinds
    assert "statute_anchor" in kinds
    anchor = next(s for s in plan.subqueries if s.kind == "statute_anchor")
    assert anchor.hop == 2 and anchor.depends_on  # depends on clauses
    assert "section 5" in anchor.text
    assert decompose_query(plan.original) == plan  # deterministic


def test_decompose_multi_hop_punjabi_and_hindi():
    pa = decompose_query("ਅਪੀਲ ਲਈ ਮਿਆਦ ਕੀ ਹੈ ਅਤੇ ਯੋਗ ਕਾਰਨ ਕਦੋਂ ਮੰਨਿਆ ਜਾਂਦਾ ਹੈ")
    assert pa.script == "pa" and pa.is_multi_hop
    assert sum(s.kind == "clause" for s in pa.subqueries) >= 2
    hi = decompose_query("अपील के लिए समय सीमा क्या है और पर्याप्त कारण कब माना जाता है")
    assert hi.script == "hi" and hi.is_multi_hop
    assert sum(s.kind == "clause" for s in hi.subqueries) >= 2


def test_decompose_proviso_hop_and_cap():
    plan = decompose_query(
        "Section 5 proviso exception and appeal procedure and definition "
        "of sufficient cause")
    assert any(s.kind == "proviso" and s.hop == 2 for s in plan.subqueries)
    capped = decompose_query(
        "appeal and bail and evidence and witness and partition",
        max_subqueries=3)
    assert len(capped.subqueries) == 3
    with pytest.raises(ValueError):
        decompose_query("bail", max_subqueries=0)
    assert plan_query("ਜ਼ਮਾਨਤ").script == "pa"


def test_fuse_subquery_rankings_uses_rrf():
    plan = decompose_query("limitation for appeal and sufficient cause")
    rankings = {s.id: {"doc_a": 0.9, "doc_b": 0.5} for s in plan.subqueries}
    rankings[plan.subqueries[1].id] = {"doc_b": 0.9, "doc_c": 0.4}
    fused = fuse_subquery_rankings(plan, rankings)
    # doc_b appears in every ranking -> RRF puts it first
    assert fused[0][0] == "doc_b"
    assert fuse_subquery_rankings(plan, {}) == []
    assert fuse_subquery_rankings(plan, {"unknown": {"x": 1.0}}) == []


# --------------------------------------------------------------- parent-child

CHUNKS = [
    {"id": "c2", "parent_id": "p1", "text": "second", "position": 2},
    {"id": "c1", "parent_id": "p1", "text": "first", "position": 1},
    {"id": "c3", "parent_id": "p1", "text": "third", "position": 3},
    {"id": "c4", "parent_id": "p2", "text": "other parent", "position": 1},
    {"id": "c5", "text": "orphan is own parent", "position": 1},
]


def test_build_parent_index_orders_children():
    index = build_parent_index(CHUNKS)
    assert [c["id"] for c in index["p1"]["children"]] == ["c1", "c2", "c3"]
    assert index["c5"]["children"][0]["id"] == "c5"
    assert CHUNKS[0]["id"] == "c2"  # input not mutated


def test_expand_to_parents_context_and_bonus():
    ranked = [("c2", 0.80), ("c4", 0.85), ("missing", 0.99)]
    out = expand_to_parents(ranked, CHUNKS, context_window=1)
    assert [r["parent_id"] for r in out] == ["p2", "p1"]
    p1 = out[1]
    assert p1["child_ids"] == ["c2"] and p1["best_child_id"] == "c2"
    assert p1["context_child_ids"] == ["c1", "c2", "c3"]
    assert p1["text"] == "first second third"
    # two hits in one parent earn a capped bonus
    out2 = expand_to_parents([("c1", 0.80), ("c3", 0.80), ("c4", 0.81)],
                             CHUNKS, context_window=0)
    assert out2[0]["parent_id"] == "p1" and out2[0]["score"] == 0.84
    assert out2[0]["child_ids"] == ["c1", "c3"]
    with pytest.raises(ValueError):
        expand_to_parents(ranked, CHUNKS, limit=0)


def test_child_context_window():
    assert [c["id"] for c in child_context("c2", CHUNKS, window=1)] == \
        ["c1", "c2", "c3"]
    assert [c["id"] for c in child_context("c1", CHUNKS, window=0)] == ["c1"]
    assert child_context("nope", CHUNKS) == []


# --------------------------------------------------------------- hierarchy

def test_parse_hierarchy_ref_text_and_mapping():
    ref = parse_hierarchy_ref("Section 5(2) proviso, Chapter II, Limitation Act")
    assert (ref.act, ref.chapter, ref.section, ref.subsection, ref.proviso) == \
        ("Limitation Act", "II", "5", "2", True)
    assert ref.level == "proviso" and ref.specificity == 5
    assert parse_hierarchy_ref("ਧਾਰਾ ੫").section == "5"
    assert parse_hierarchy_ref({"act": "BNS Act", "section": "103"}).level == "section"
    assert hierarchy_specificity("Chapter III") == 2
    assert hierarchy_specificity("") == 0


def test_rank_hierarchical_specificity_order():
    cands = [
        {"id": "act", "act": "Limitation Act"},
        {"id": "chapter", "act": "Limitation Act", "chapter": "II"},
        {"id": "section", "act": "Limitation Act", "chapter": "II", "section": "5"},
        {"id": "proviso", "act": "Limitation Act", "chapter": "II",
         "section": "5", "proviso": True},
    ]
    ranked = rank_hierarchical(cands)
    assert [r["id"] for r in ranked] == ["proviso", "section", "chapter", "act"]
    assert all("breakdown" in r for r in ranked)


def test_rank_hierarchical_target_match_and_proviso_penalty():
    cands = [
        {"id": "s5", "section": "5", "score": 0.1},
        {"id": "s5p", "section": "5", "proviso": True, "score": 0.1},
        {"id": "s6", "section": "6", "score": 0.1},
    ]
    # proviso asked for -> proviso chunk wins
    assert rank_hierarchical(cands, "Section 5 proviso")[0]["id"] == "s5p"
    # section only -> plain section chunk wins over its proviso
    ranked = rank_hierarchical(cands, "Section 5")
    assert ranked[0]["id"] == "s5"
    assert ranked[-1]["id"] == "s6"
    assert rank_hierarchical(cands, "Section 5") == ranked  # deterministic


# --------------------------------------------------------------- sufficiency

def test_sufficiency_no_evidence_is_zero():
    plan = decompose_query("limitation for appeal and sufficient cause")
    s = score_evidence_sufficiency(plan, [])
    assert s.overall == 0.0 and s.band == "insufficient"
    assert set(s.missing_ids) == {sub.id for sub in plan.subqueries}


def test_sufficiency_full_coverage_primary_evidence():
    plan = decompose_query("limitation for appeal and sufficient cause")
    ev = [{"id": f"e{i}", "text": sub.text, "score": 0.95,
           "source_level": "statute", "source_id": f"src{i}"}
          for i, sub in enumerate(plan.subqueries)]
    s = score_evidence_sufficiency(plan, ev)
    assert s.coverage == 1.0 and s.missing_ids == ()
    assert s.band == "sufficient" and s.overall >= 0.75


def test_sufficiency_partial_and_explicit_covers_pa():
    plan = decompose_query("ਅਪੀਲ ਲਈ ਮਿਆਦ ਕੀ ਹੈ ਅਤੇ ਯੋਗ ਕਾਰਨ ਕਦੋਂ ਮੰਨਿਆ ਜਾਂਦਾ ਹੈ")
    ev = [{"id": "e1", "text": "ਅਪੀਲ ਮਿਆਦ limitation appeal", "score": 0.9,
           "source_level": "primary", "covers": [plan.subqueries[1].id]}]
    s = score_evidence_sufficiency(plan, ev)
    assert plan.subqueries[1].id in s.covered_ids
    assert s.missing_ids  # other subqueries still uncovered
    assert s.band == "partial"  # 0.6 coverage can never be 'sufficient'
    # plain string subqueries also accepted
    s2 = score_evidence_sufficiency(["bail conditions"],
                                    [{"id": "x", "text": "bail conditions",
                                      "score": 1.0, "verified": True}])
    assert s2.coverage == 1.0 and s2.primary_ratio == 1.0


# --------------------------------------------------------------- corrective

def test_corrective_accept_when_sufficient():
    plan = decompose_query("anticipatory bail")
    ev = [{"id": "e1", "text": plan.subqueries[0].text, "score": 0.95,
           "source_level": "statute", "source_id": "a"},
          {"id": "e2", "text": plan.subqueries[0].text, "score": 0.9,
           "source_level": "judgment", "source_id": "b"},
          {"id": "e3", "text": plan.subqueries[0].text, "score": 0.9,
           "source_level": "official", "source_id": "c"}]
    s = score_evidence_sufficiency(plan, ev)
    d = decide_corrective_retrieval(s, plan)
    assert d.action == "accept" and d.publication_allowed is False


def test_corrective_retrieve_more_then_abstain():
    plan = decompose_query("limitation for appeal and sufficient cause")
    s = score_evidence_sufficiency(plan, [])
    d0 = decide_corrective_retrieval(s, plan, attempt=0, max_attempts=2)
    assert d0.action == "retrieve_more"
    assert d0.strategies == ("expand_terminology", "decompose_missing")
    assert d0.next_queries  # targets missing subqueries
    d1 = decide_corrective_retrieval(s, plan, attempt=1, max_attempts=2)
    assert d1.action == "retrieve_more"
    assert d1.strategies == ("script_variants", "broaden_hierarchy")
    d2 = decide_corrective_retrieval(s, plan, attempt=2, max_attempts=2)
    assert d2.action == "abstain"
    with pytest.raises(ValueError):
        decide_corrective_retrieval(s, plan, attempt=-1)


def test_corrective_contradiction_abstains_for_human_review_hi():
    plan = decompose_query("जमानत की शर्तें और अपील की समय सीमा")
    ev = [{"id": "e1", "text": plan.subqueries[0].text, "score": 0.99,
           "source_level": "statute"}]
    s = score_evidence_sufficiency(plan, ev)
    d = decide_corrective_retrieval(s, plan, has_contradiction=True)
    assert d.action == "abstain_human_review"
