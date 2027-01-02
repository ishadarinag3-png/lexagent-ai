"""Synthetic-fixture tests for lexagent.legal_graph (GraphRAG foundation).

Every fixture here is synthetic and labelled as such (provenance=
"synthetic_fixture", canonical keys prefixed "synthetic-").  No real
judgment, statute text, or citation is asserted; citation-shaped strings
are invented test tokens.  publication_allowed stays False throughout.
"""

from __future__ import annotations

import hashlib

import pytest

from lexagent.db import Database
from lexagent.legal_graph import (
    LegalGraph,
    classify_treatment,
    ensure_graph_schema,
    extract_references,
    graph_augmented_search,
)
from lexagent.legal_rag import HybridLegalRAG

SYNTHETIC = "synthetic_fixture"


@pytest.fixture()
def db(tmp_path):
    return Database(tmp_path / "synthetic_legal_graph.db")


@pytest.fixture()
def graph(db):
    return LegalGraph(db)


def _refs(text):
    return {r["ref"]: r for r in extract_references(text)}


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------


def test_extract_insc_bnss_order_article_court():
    text = (
        "Synthetic fixture: In 2024  insc   123 the Supreme Court of India "
        "considered s. 173 BNSS and Section 482 of the BNSS, Order VII Rule 11 CPC, "
        "Article 21 of the Constitution, and the Punjab and Haryana High Court view. "
        "See also AIR 2023 SC 456 and (2022) 5 SCC 789."
    )
    refs = _refs(text)
    assert refs["2024 INSC 123"]["node_type"] == "judgment"
    assert refs["2024 INSC 123"]["kind"] == "citation"
    assert refs["BNSS s.173"]["node_type"] == "section"
    assert refs["BNSS s.482"]["node_type"] == "section"
    assert refs["CPC Order VII Rule 11"]["node_type"] == "rule"
    assert refs["Constitution Art.21"]["node_type"] == "section"
    assert refs["Supreme Court of India"]["node_type"] == "court"
    assert refs["Punjab and Haryana High Court"]["node_type"] == "court"
    # The longer court name must not also yield a bare "High Court".
    assert "High Court" not in refs
    assert refs["AIR 2023 SC 456"]["node_type"] == "judgment"
    assert refs["(2022) 5 SCC 789"]["node_type"] == "judgment"
    # Spans point back into the source text.
    start, end = refs["2024 INSC 123"]["span"]
    assert "insc" in text[start:end].lower()
    assert refs["BNSS s.173"]["evidence_text"]


def test_extract_section_of_named_act_and_amendment():
    text = (
        "Synthetic fixture: Section 302 of the Indian Penal Code was read with "
        "the Synthetic Widgets Amendment Act, 2024, as amended by the "
        "Synthetic Gadgets Amendment Act, 2025."
    )
    refs = _refs(text)
    assert "IPC s.302" in refs
    amendments = [r for r in refs.values() if r["node_type"] == "amendment"]
    assert any("2024" in r["ref"] for r in amendments)
    assert any("2025" in r["ref"] for r in amendments)


# ---------------------------------------------------------------------------
# Treatment classification: evidence phrase required
# ---------------------------------------------------------------------------


def test_mere_citation_is_cites_unverified():
    relation, classification, evidence = classify_treatment(
        "Synthetic fixture: The court referred to 2010 INSC 2 and discussed it at length.",
        "2010 INSC 2",
    )
    assert (relation, classification, evidence) == ("cites", "unverified", "")


def test_explicit_overruled_sentence_is_verified():
    relation, classification, evidence = classify_treatment(
        "Synthetic fixture: The decision in 2010 INSC 2 is overruled. "
        "A separate sentence mentions 2011 INSC 3.",
        "2010 INSC 2",
    )
    assert relation == "overrules"
    assert classification == "verified"
    assert "is overruled" in evidence


def test_bare_third_person_overrules_claim_is_not_verified():
    # Commentary asserting treatment is not judicial evidence of treatment.
    for text in (
        "Synthetic fixture: The article says 2020 INSC 1 overrules 2010 INSC 2.",
        "Synthetic fixture: 2020 INSC 1 cites 2010 INSC 2 and therefore overrules it.",
        "Synthetic fixture: Commentators think 2010 INSC 2 distinguishes 2009 INSC 4.",
    ):
        for ref in ("2010 INSC 2", "2009 INSC 4"):
            relation, classification, _ = classify_treatment(text, ref)
            assert classification == "unverified", text
            assert relation == "cites", text


def test_treatment_phrase_in_other_sentence_does_not_verify():
    relation, classification, _ = classify_treatment(
        "Synthetic fixture: The earlier view is overruled. "
        "We also note the decision in 2010 INSC 2.",
        "2010 INSC 2",
    )
    assert (relation, classification) == ("cites", "unverified")


def test_judicial_voice_variants_verify():
    cases = [
        ("2010 INSC 2 stands overruled.", "overrules"),
        ("We overrule 2010 INSC 2.", "overrules"),
        ("2010 INSC 2 is distinguished on its facts.", "distinguishes"),
        ("We distinguish 2010 INSC 2.", "distinguishes"),
        ("We follow 2010 INSC 2.", "follows"),
        ("2010 INSC 2 is affirmed.", "affirms"),
        ("2010 INSC 2 stands affirmed.", "affirms"),
    ]
    for sentence, expected in cases:
        relation, classification, evidence = classify_treatment(
            f"Synthetic fixture: {sentence}", "2010 INSC 2"
        )
        assert (relation, classification) == (expected, "verified"), sentence
        assert evidence


# ---------------------------------------------------------------------------
# Schema, edges, mirroring
# ---------------------------------------------------------------------------


def test_schema_idempotent_and_edge_validation(graph, db):
    ensure_graph_schema(db)
    ensure_graph_schema(db)  # idempotent
    with pytest.raises(ValueError):
        graph.add_edge("2020 INSC 1", "2010 INSC 2", "not_a_relation")
    with pytest.raises(ValueError):
        graph.add_edge("2020 INSC 1", "2010 INSC 2", "cites", classification="maybe")
    # Verified treatment without evidence must raise, never silently store.
    with pytest.raises(ValueError):
        graph.add_edge(
            "2020 INSC 1", "2010 INSC 2", "overrules", classification="verified"
        )
    edge = graph.add_edge(
        "2020 INSC 1",
        "2010 INSC 2",
        "overrules",
        classification="verified",
        evidence_text="Synthetic fixture: 2010 INSC 2 is overruled.",
        provenance=SYNTHETIC,
    )
    assert edge["created"] is True
    assert edge["publication_allowed"] is False
    # Re-adding the same edge is idempotent.
    again = graph.add_edge(
        "2020 INSC 1",
        "2010 INSC 2",
        "overrules",
        classification="verified",
        evidence_text="Synthetic fixture: 2010 INSC 2 is overruled.",
        provenance=SYNTHETIC,
    )
    assert again["created"] is False
    assert again["id"] == edge["id"]


def test_mirroring_into_citation_edges(graph, db):
    graph.add_edge("2020 INSC 1", "2010 INSC 2", "cites", provenance=SYNTHETIC)
    graph.add_edge(
        "2020 INSC 1",
        "2009 INSC 4",
        "overrules",
        classification="unverified",
        provenance=SYNTHETIC,
    )
    graph.add_edge(
        "2021 INSC 5",
        "2010 INSC 2",
        "overrules",
        classification="verified",
        evidence_text="Synthetic fixture: 2010 INSC 2 is overruled.",
        provenance=SYNTHETIC,
    )
    rows = db.query_all(
        "SELECT from_ref, to_ref, relation, verified_by FROM citation_edges ORDER BY relation, from_ref"
    )
    mirrored = {(r["from_ref"], r["to_ref"], r["relation"]) for r in rows}
    assert ("2020 INSC 1", "2010 INSC 2", "cites") in mirrored
    assert ("2021 INSC 5", "2010 INSC 2", "overrules") in mirrored
    # Unverified treatment must NOT leak into the legacy table, which cannot
    # represent classification and would be read as established treatment.
    assert ("2020 INSC 1", "2009 INSC 4", "overrules") not in mirrored


def test_ingest_chunk_text_classifies_and_links_statute(graph):
    created = graph.ingest_chunk_text(
        "2020 INSC 1",
        "judgment",
        "Synthetic fixture: The decision in 2010 INSC 2 is overruled. "
        "Information under s. 173 BNSS shall be recorded. "
        "The article says 2020 INSC 1 overrules 2009 INSC 4.",
        evidence_chunk_id="synthetic-chunk-1",
        provenance=SYNTHETIC,
    )
    by_pair = {(e["from_ref"], e["to_ref"], e["relation"]): e for e in created}
    overrule = by_pair[("2020 INSC 1", "2010 INSC 2", "overrules")]
    assert overrule["classification"] == "verified"
    assert "is overruled" in overrule["evidence_text"]
    # Bare third-person claim downgrades to cites/unverified in extraction.
    bare = by_pair[("2020 INSC 1", "2009 INSC 4", "cites")]
    assert bare["classification"] == "unverified"
    ref_edge = by_pair[("2020 INSC 1", "BNSS s.173", "references")]
    assert ref_edge["classification"] == "unverified"
    assert ("BNSS s.173", "BNSS", "part_of") in by_pair
    # Self-reference (2020 INSC 1 mentioning itself) creates no self edge.
    assert all(e["from_ref"] != e["to_ref"] for e in created)


# ---------------------------------------------------------------------------
# Subsequent treatment: chains, precedence, missing evidence
# ---------------------------------------------------------------------------


def _verified_treatment(graph, src, dst, relation="overrules"):
    phrase = {
        "overrules": "is overruled",
        "distinguishes": "is distinguished",
        "follows": "is affirmed",
        "amends": "is amended",
    }[relation]
    return graph.add_edge(
        src,
        dst,
        relation,
        classification="verified",
        evidence_text=f"Synthetic fixture: {dst} {phrase}.",
        provenance=SYNTHETIC,
        from_type="judgment",
        to_type="judgment",
    )


def test_overruled_chain_multi_hop(graph):
    # A (2010) overruled by B (2020), B overruled by C (2024).
    _verified_treatment(graph, "2020 INSC 1", "2010 INSC 2")
    _verified_treatment(graph, "2024 INSC 9", "2020 INSC 1")
    result = graph.subsequent_treatment("2010 INSC 2")
    assert result["status"] == "overruled"
    assert result["publication_allowed"] is False
    assert ["2010 INSC 2", "2020 INSC 1", "2024 INSC 9"] in result["chains"]
    assert graph.subsequent_treatment("2020 INSC 1")["status"] == "overruled"


def test_missing_evidence_is_unknown_incomplete(graph):
    graph.add_edge("2020 INSC 1", "2010 INSC 2", "cites", provenance=SYNTHETIC)
    graph.add_edge(
        "2021 INSC 5", "2010 INSC 2", "overrules",
        classification="unverified", provenance=SYNTHETIC,
    )
    result = graph.subsequent_treatment("2010 INSC 2")
    # Never assume good law, and unverified treatment never sets status.
    assert result["status"] == "unknown_incomplete"
    assert result["verified_edges"] == []
    assert len(result["unverified_edges"]) == 1
    assert graph.subsequent_treatment("1999 INSC 1")["status"] == "unknown_incomplete"


def test_status_precedence(graph):
    _verified_treatment(graph, "2020 INSC 1", "2010 INSC 2", "distinguishes")
    _verified_treatment(graph, "2021 INSC 5", "2010 INSC 2", "follows")
    assert graph.subsequent_treatment("2010 INSC 2")["status"] == "distinguished"
    _verified_treatment(graph, "2024 INSC 9", "2010 INSC 2", "overrules")
    assert graph.subsequent_treatment("2010 INSC 2")["status"] == "overruled"


# ---------------------------------------------------------------------------
# Traversal: cycles, limits, verified-only, temporal
# ---------------------------------------------------------------------------


def test_cycle_traversal_terminates(graph):
    graph.add_edge("2020 INSC 1", "2010 INSC 2", "cites", provenance=SYNTHETIC)
    graph.add_edge("2010 INSC 2", "2020 INSC 1", "cites", provenance=SYNTHETIC)
    result = graph.traverse("2020 INSC 1", max_depth=4)
    assert {n["ref"] for n in result["nodes"]} == {"2020 INSC 1", "2010 INSC 2"}
    assert result["cycles_detected"] >= 1
    assert result["publication_allowed"] is False
    paths = {n["ref"]: n["path"] for n in result["nodes"]}
    assert paths["2010 INSC 2"] == ["2020 INSC 1", "2010 INSC 2"]


def test_traversal_max_nodes_truncation(graph):
    for i in range(2, 12):
        graph.add_edge("2020 INSC 1", f"20{i:02d} INSC {i}", "cites", provenance=SYNTHETIC)
    result = graph.traverse("2020 INSC 1", max_depth=2, max_nodes=4)
    assert len(result["nodes"]) == 4
    assert result["truncated"] is True


def test_traversal_verified_only(graph):
    graph.add_edge("2020 INSC 1", "2010 INSC 2", "cites", provenance=SYNTHETIC)
    _verified_treatment(graph, "2020 INSC 1", "2009 INSC 4")
    all_refs = {n["ref"] for n in graph.traverse("2020 INSC 1")["nodes"]}
    assert {"2010 INSC 2", "2009 INSC 4"} <= all_refs
    verified_refs = {
        n["ref"] for n in graph.traverse("2020 INSC 1", verified_only=True)["nodes"]
    }
    assert "2009 INSC 4" in verified_refs
    assert "2010 INSC 2" not in verified_refs


def test_statutory_amendment_temporal(graph):
    graph.upsert_node(
        "BNSS s.173", "section",
        effective_from="2024-07-01", effective_to="2026-12-31",
    )
    graph.add_edge(
        "Synthetic Amendment Act, 2027",
        "BNSS s.173",
        "amends",
        classification="verified",
        evidence_text="Synthetic fixture: BNSS s.173 is amended with effect from 2027-01-01.",
        provenance=SYNTHETIC,
        effective_from="2027-01-01",
        from_type="amendment",
        to_type="section",
    )
    before = graph.traverse(
        "Synthetic Amendment Act, 2027", as_of_date="2026-06-01"
    )
    assert {n["ref"] for n in before["nodes"]} == {"Synthetic Amendment Act, 2027"}
    after = graph.traverse(
        "Synthetic Amendment Act, 2027", as_of_date="2027-06-01"
    )
    assert "BNSS s.173" in {n["ref"] for n in after["nodes"]}
    # Subsequent treatment respects the same temporal window.
    assert graph.subsequent_treatment("BNSS s.173", as_of_date="2026-06-01")["status"] == (
        "unknown_incomplete"
    )
    assert graph.subsequent_treatment("BNSS s.173", as_of_date="2027-06-01")["status"] == (
        "amended"
    )
    # Node temporal validity: inside, outside, and unknown windows.
    assert graph.temporal_validity("BNSS s.173", "2025-01-01")["valid"] is True
    assert graph.temporal_validity("BNSS s.173", "2027-01-01")["valid"] is False
    assert graph.temporal_validity("BNSS s.999", "2025-01-01")["valid"] is None
    graph.upsert_node("2020 INSC 1", "judgment")
    assert graph.temporal_validity("2020 INSC 1", "2025-01-01")["valid"] is None


# ---------------------------------------------------------------------------
# Impacted chapters (multi-hop)
# ---------------------------------------------------------------------------


def test_impacted_chapters_multi_hop(graph):
    # Chapter applies to the section; judgment references the section.
    graph.add_edge(
        "synthetic-chapter-fir", "BNSS s.173", "applies_to_chapter",
        provenance=SYNTHETIC, from_type="study_chapter", to_type="section",
    )
    graph.add_edge(
        "synthetic-chapter-judgment", "2020 INSC 1", "applies_to_chapter",
        provenance=SYNTHETIC, from_type="study_chapter", to_type="judgment",
    )
    graph.add_edge(
        "synthetic-chapter-unrelated", "BNS s.103", "applies_to_chapter",
        provenance=SYNTHETIC, from_type="study_chapter", to_type="section",
    )
    graph.ingest_chunk_text(
        "2020 INSC 1",
        "judgment",
        "Synthetic fixture: Information under s. 173 BNSS shall be recorded.",
        provenance=SYNTHETIC,
    )
    impacted = graph.impacted_chapters("2020 INSC 1")
    assert "synthetic-chapter-judgment" in impacted
    assert "synthetic-chapter-fir" in impacted  # via references -> BNSS s.173
    assert "synthetic-chapter-unrelated" not in impacted
    # Parent Act reaches chapters applying to its sections (reverse part_of).
    assert "synthetic-chapter-fir" in graph.impacted_chapters("BNSS")


# ---------------------------------------------------------------------------
# Graph-augmented search
# ---------------------------------------------------------------------------


def _add_synthetic_doc(rag, key, citation, text, section_ref=""):
    return rag.add_document_chunks(
        canonical_key=f"synthetic-{key}",
        sha256=hashlib.sha256(f"synthetic-{key}".encode()).hexdigest(),
        source_code="synthetic_fixture",
        title=f"Synthetic fixture {key}",
        doc_kind="judgment",
        collection="authoritative_source",
        citation=citation,
        chunks=[{"text": text, "section_ref": section_ref, "chunk_type": "paragraph"}],
    )


def test_graph_augmented_search_promotes_graph_linked_chunk(db):
    rag = HybridLegalRAG(db)
    graph = LegalGraph(db, rag)
    # Graph: the queried judgment references BNSS s.173.
    graph.ingest_chunk_text(
        "2020 INSC 1",
        "judgment",
        "Synthetic fixture: Information under s. 173 BNSS shall be recorded "
        "before bail conditions are considered.",
        provenance=SYNTHETIC,
    )
    # Competitor: strong lexical match, no graph-linked reference.
    _add_synthetic_doc(
        rag,
        "competitor",
        "2018 INSC 7",
        "Synthetic fixture: bail conditions bail conditions bail conditions "
        "shall govern the hearing and the court shall record reasons.",
    )
    # Graph-linked: weaker lexical match, but actually mentions BNSS s.173.
    _add_synthetic_doc(
        rag,
        "linked",
        "2019 INSC 9",
        "Synthetic fixture: bail conditions shall be considered after the "
        "information is recorded under BNSS s.173 by the officer in charge "
        "of the police station within the local jurisdiction of the court.",
        section_ref="BNSS s.173",
    )

    query = "bail conditions 2020 INSC 1"
    plain = rag.search(query, limit=8)
    assert plain, "synthetic corpus must be searchable"
    plain_citations = [r["citation"] for r in plain]

    augmented = graph_augmented_search(rag, query, limit=8, graph_boost=0.3, graph=graph)
    assert augmented
    top = augmented[0]
    assert top["citation"] == "2019 INSC 9", (
        f"plain={plain_citations} augmented={[r['citation'] for r in augmented]}"
    )
    assert "BNSS s.173" in top["graph_refs"]
    assert top["graph_boost"] > 0
    assert top["scores"]["graph_augmented"] > top["scores"]["hybrid"]
    assert top["publication_allowed"] is False
    # No fabrication: the competitor contains no reached ref, so no boost.
    competitor = next(r for r in augmented if r["citation"] == "2018 INSC 7")
    assert competitor["graph_boost"] == 0
    assert competitor["graph_refs"] == []
    # The graph-linked chunk ranks strictly better than in plain search
    # (or was already first only if plain search also put it first, which
    # the lexical setup is designed to prevent).
    assert plain_citations.index("2019 INSC 9") > 0
