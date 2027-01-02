# Sprint 13 Lane B — Query Intelligence

Additive, non-overlapping module: `lexagent/query_intelligence.py`
(tests: `tests/test_sprint13_query_intelligence.py`, 27 tests).
Branch `feat/advanced-legal-intelligence-research`, base head `4ea6804`.
Not committed/pushed by this lane; not wired into the runtime path.

## Ownership boundary

Antigravity owns retrieval engineering (`legal_rag.py`,
`runtime_pipeline.py`, `fusion.py`, embeddings anywhere) — none of those
files were touched. This module only **reuses** `lexagent.fusion`
(`fuse_signal_scores` / `rank_signal`, i.e. the benchmark RRF) and
`lexagent.legal_terminology` (PA/HI tables, `expand_multilingual_query`,
`TOPIC_STATUTE_HINTS`). `retrieval_sprint05.py` was read but deliberately
not imported (it pulls the benchmark/embedding stack); its search-only
folding set and Gurmukhi↔Devanagari 0x100-offset transliteration
convention are mirrored in stdlib form.

Invariants: pure functions, stdlib only, no I/O/network/model calls, ₹0,
deterministic (stable tie-breaks everywhere), inputs never mutated.
Normalization is search-only and must never overwrite raw legal text.
Terminology expansion and statute hints are retrieval aids/anchors,
never evidence of law and never verification that a citation exists.
`publication_allowed=False` on every plan/decision; Gate 0 stays OPEN,
Level A 0. Sufficiency measures retrieval coverage, never legal truth.

## API

| Function | Purpose |
|---|---|
| `detect_script(text)` | `pa` / `hi` / `en` / `+`-joined mix |
| `normalize_query(text)` | NFC; PA/HI digits→ASCII; ZWJ/ZWNJ dropped; `§`→`section`; addak/tippi/bindi/nukta folded (ਜ਼ਮਾਨਤ→ਜਮਾਨਤ, ज़मानत→जमानत); citation split `148A`→`148 a`; Latin lowercased; roman legal spellings canonicalised (`zamaanat`/`jamanat`→`zamanat`, `adaalat`→`adalat`, `dhaara`→`dhara`, …) |
| `transliterate_indic(text)` | Gurmukhi↔Devanagari (0x100 offset) |
| `script_variants(text)` | unique normalized variants incl. script-swapped |
| `expand_legal_terms(query, max_added=24)` | PA/HI→EN via `legal_terminology`; EN→PA/HI reverse from same tables; roman→EN+PA+HI (`zamanat`→bail/ਜ਼ਮਾਨਤ/जमानत). Returns `ExpansionResult` (expanded, script, mapped_terms, statute_hints, added_terms). Hint parity fix: HI gloss "rejected" folds to "rejection" so ਵਾਦਪੱਤਰ/वादपत्र ਖਾਰਜ/खारिज both anchor Order VII Rule 11 CPC |
| `extract_citations(text)` | section/article/order-rule/rule/chapter anchors in text order, deduped; PA/HI digits folded (`ਧਾਰਾ ੫`→section 5) |
| `decompose_query(query, max_subqueries=8)` / `plan_query(...)` | deterministic multi-hop `QueryPlan`: hop 0 expanded original; EN/PA/HI conjoined clauses (`and`/`ਅਤੇ`/`और`, `;`, `?`, …) at hop 1; statute-anchor (citation/hint), proviso, procedure, definition subqueries at hop 2 depending on the clauses. Simple query = 1 subquery; hint-only query = original + anchor |
| `fuse_subquery_rankings(plan, {subquery_id: {doc_id: score}}, k=60)` | plan-weighted RRF via `fusion.fuse_signal_scores`; unknown ids ignored |
| `build_parent_index(chunks)` | group chunks by `parent_id`, children ordered by position/id |
| `expand_to_parents(ranked_chunks, chunks, limit=10, context_window=1)` | collapse child hits to parents: score = best child + 0.05·Σ(other hits), bonus capped 0.10; returns hit `child_ids`, `context_child_ids` (±window siblings), joined context `text`, `best_child_id` |
| `child_context(chunk_id, chunks, window=1)` | ordered sibling window |
| `parse_hierarchy_ref(text_or_mapping)` | `HierarchyRef(act, chapter, section, subsection, proviso)`; PA/HI section words/digits folded |
| `hierarchy_specificity(ref)` | 0 none, 1 act, 2 chapter, 3 section, 4 subsection, 5 proviso |
| `rank_hierarchical(candidates, target="")` | act>chapter>section>proviso ranking: base score + match bonuses (act .20, chapter .20, section .40, subsection .20, proviso .40 when asked) + .02·specificity − .05 proviso penalty when target stops at section. No target ⇒ deeper first. Every result carries an auditable `breakdown` |
| `score_evidence_sufficiency(plan_or_subs, evidence)` | overall = .50·coverage + .25·strength (mean top-3 scores) + .15·diversity (distinct sources) + .10·primary_ratio (primary/official/statute/judgment or `verified=True` = 1.0, secondary .5, unknown .25). Coverage per subquery via explicit `covers`/`subquery_ids` or ≥25% content-token overlap. No evidence = 0.0. Bands: `sufficient` needs overall ≥.75 **and** coverage ≥.8; `partial` ≥.45; else `insufficient`. Returns covered/missing subquery ids |
| `decide_corrective_retrieval(sufficiency, plan=None, attempt=0, max_attempts=2, has_contradiction=False)` | `accept` / `retrieve_more` (attempt 0: `expand_terminology`+`decompose_missing`; later: `script_variants`+`broaden_hierarchy`; `next_queries` = missing subquery texts) / `abstain` when attempts exhausted / `abstain_human_review` on contradiction. Never answers from insufficient evidence |

Dataclasses: `SubQuery`, `QueryPlan` (`is_multi_hop`), `ExpansionResult`,
`HierarchyRef` (`level`, `specificity`), `SufficiencyScore`,
`CorrectiveDecision` — all frozen.

## Intended integration (for the retrieval owner, not done here)

```
plan = plan_query(user_query)
rankings = {s.id: retrieve(s.text) for s in plan.subqueries}   # existing engine
fused = fuse_subquery_rankings(plan, rankings)                  # RRF
parents = expand_to_parents(fused, chunks)
ranked = rank_hierarchical(parents_as_candidates, target=plan.original)
suff = score_evidence_sufficiency(plan, evidence_items)
decision = decide_corrective_retrieval(suff, plan, attempt=n)
# accept -> answer with citations; retrieve_more -> loop with
# decision.next_queries/strategies (bounded); abstain -> say so.
```

## Verification

Proxy-cleared: `.venv/bin/python -m pytest
tests/test_sprint13_query_intelligence.py -q` → **27 passed, exit 0**
(0.30s). Coverage includes PA and HI for normalization, expansion,
citations, decomposition, sufficiency and corrective decisions;
determinism, RRF cross-subquery win, parent bonus/context, hierarchy
specificity + proviso penalty, coverage-gated sufficiency band, and
accept/retrieve-more/abstain/human-review paths. No live retrieval,
benchmark, or frozen-eval data was used or tuned on.
