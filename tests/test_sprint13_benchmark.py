"""Sprint13 benchmark tests: frozen-set integrity + synthetic system units.

Stdlib unittest; loads the module by path so it also runs standalone
(``python3 tests/test_sprint13_benchmark.py``) without repo fixtures.
Under pytest it collects normally.  No test evaluates/tunes on the
held-out set beyond hash/count/separation integrity checks.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import unittest
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "benchmark_sprint13", REPO / "lexagent" / "benchmark_sprint13.py")
bs = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bs)


def _doc(doc_id, citation, text):
    return {"id": doc_id, "citation": citation, "section_ref": citation,
            "text": text, "source_id": "TEST", "authenticity_status": "test",
            "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "publication_allowed": False}


class FrozenDatasetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.manifest = bs.load_frozen()

    def test_counts_and_balance(self):
        self.assertEqual(len(self.rows), 216)
        self.assertEqual(Counter(r["lang"] for r in self.rows),
                         {"en": 72, "pa": 72, "hi": 72})
        self.assertEqual(Counter(r["category"] for r in self.rows),
                         {c: 36 for c in ("multi_hop", "temporal",
                                          "jurisdictional", "contradictory",
                                          "unanswerable",
                                          "multilingual_paraphrase")})
        self.assertEqual(self.manifest["answer_expected"], 132)
        self.assertEqual(self.manifest["abstain_expected"], 84)
        self.assertEqual(self.manifest["human_validation"], "0/216")
        self.assertFalse(self.manifest["publication_allowed"])
        self.assertEqual(self.manifest["evaluation_status_at_freeze"],
                         "not_evaluated")

    def test_hash_and_separation(self):
        qpath = bs.DATA / "heldout_queries.jsonl"
        self.assertEqual(hashlib.sha256(qpath.read_bytes()).hexdigest(),
                         self.manifest["sha256"]["heldout_queries.jsonl"])
        sep = self.manifest["separation"]
        self.assertEqual(sep["exact_overlap_total"], 0)
        self.assertLess(sep["overall_max_token_jaccard"], 0.85)
        self.assertEqual(len({r["proposition_id"] for r in self.rows}), 72)
        self.assertEqual(len({r["question_family"] for r in self.rows}), 72)
        self.assertTrue(all(r["human_reviewed"] is False for r in self.rows))
        self.assertTrue(all(r["publication_allowed"] is False
                            for r in self.rows))

    def test_gold_grounding_in_corpus(self):
        docs = bs.load_corpus()
        self.assertEqual(len(docs), 32)
        ids = {d["id"] for d in docs}
        for r in self.rows:
            self.assertTrue(set(r["relevance"]) <= ids, r["id"])
            self.assertTrue(set(r["grounding_doc_ids"]) <= ids, r["id"])
            self.assertEqual(r["expected_behavior"] == "answer",
                             bool(r["relevance"]), r["id"])


class SystemUnitTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.docs = [
            _doc("d_caveat", "CPC s.148A(5)",
                 "caveat shall not remain in force after ninety days"),
            _doc("d_gift", "Registration Act s.17(1)",
                 "instruments of gift of immovable property shall be registered"),
            _doc("d_costs", "CPC s.35 commercial costs",
                 "commercial dispute costs quantum when they are to be paid"),
        ]
        cls.pairs = [{"edge_id": "T-1", "from_doc": "d_caveat",
                      "to_doc": "d_costs", "family": "citation",
                      "status": "verified"}]
        cls.engine = bs.Engine(cls.docs, cls.pairs, [])

    def test_dictionary_expand_pa_hi(self):
        self.assertIn("caveat", bs.dictionary_expand("ਕੈਵੀਏਟ ਬਾਰੇ"))
        self.assertIn("registration", bs.dictionary_expand("पंजीकरण बारे"))

    def test_hybrid_and_rerank_rank_gold_first(self):
        ranked = self.engine.ranking("hybrid_plus_citation_rerank",
                                     "CPC s.148A(5) caveat ninety days")
        self.assertEqual(ranked[0][0], "d_caveat")

    def test_graph_selective_only_on_linked_intent(self):
        plain = self.engine.ranking("hybrid_rerank_graph_selective",
                                    "caveat ninety days")
        linked = self.engine.ranking(
            "hybrid_rerank_graph_selective",
            "read together, caveat ninety days and linked costs")
        self.assertTrue(bs.linked_intent("read together linked"))
        self.assertFalse(bs.linked_intent("caveat ninety days"))
        # graph expansion rescales scores; plain path keeps hybrid scale
        self.assertNotEqual([s for _c, s in plain], [s for _c, s in linked])

    def test_fabricated_citation_guard(self):
        self.assertTrue(bs.fabricated_citation("ruling 2032 INSC 9911"))
        self.assertTrue(bs.fabricated_citation("Article 999 guarantees"))
        self.assertFalse(bs.fabricated_citation("Article 141 binding"))
        self.assertFalse(bs.fabricated_citation("section 53A part performance"))

    def test_corrective_guards(self):
        self.assertEqual(bs.corrective_guard(
            "Maharashtra-specific fee for delayed birth registration"),
            "jurisdiction_mismatch_guard")
        self.assertEqual(bs.corrective_guard(
            "no certificate need accompany an electronic record"),
            "false_premise_guard")
        self.assertEqual(bs.corrective_guard(
            "exact caveat fee in rupees"), "missing_fee_slot_guard")
        self.assertEqual(bs.corrective_guard(
            "how long does a caveat remain in force"), "")

    def test_metrics_helpers(self):
        self.assertEqual(bs._recall_at_k(["a", "b"], {"a": 2, "b": 2}, 1), 0.5)
        self.assertEqual(bs._rr(["x", "a"], {"a": 2}), 0.5)
        self.assertAlmostEqual(bs._ndcg_at_k(["a"], {"a": 2}), 1.0)

    def test_no_dense_or_cross_encoder_claims(self):
        src = (REPO / "lexagent" / "benchmark_sprint13.py").read_text(
            encoding="utf-8")
        self.assertIn('"dense_model_run": False', src)
        self.assertIn('"cross_encoder_run": False', src)
        # stdlib-only: no repo imports
        self.assertNotIn("from lexagent", src)
        self.assertNotIn("import lexagent", src)


if __name__ == "__main__":
    unittest.main()
