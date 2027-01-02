# Sprint09 Lane A — Production Runtime Path Integration

Strict ₹0 · no merge/deploy/paid/live API/website change ·
`publication_allowed=false` · Gate 0 OPEN · Level A unchanged.
No commit/push by this lane; coordinator integrates.

## Traced runtime entry (before)

```
lexagent/api.py:create_app
  -> legal_engine_api.install_legal_engine_routes
       POST /api/legal-engine/search        -> HybridLegalRAG.search (direct)
       POST /api/legal-engine/claims/verify -> legal_agent_bridge
            -> IndependentLegalVerifier.verify_claim_async
                 Stage1 router proposer (live if configured) / deterministic
                 Stage2 blind auditor -> rag.search + LegalGraph (always)
                 Stage3 adjudicate -> legal_claims row
            -> agent_messages handoffs + hash-chained execution_events
       GET  /api/legal-engine/corrections   -> CorrectionStore (manual only)
```

Eval-only improvements not in that path: Sprint05 `dictionary_expand` +
citation rerank, Sprint04 transliteration, Sprint07
`decide_safeguarded` FP safeguards, selective graph routing; dense
embedder failure could crash search; no draft correction or runtime
audit was produced by verify.

## Integrated path (after)

```
api.py -> legal_engine_api search/verify
  -> lexagent/runtime_pipeline.LegalRuntimePipeline (facade)
       search: expand_runtime_query (Sprint05 dictionary PA/HI<->EN +
               Sprint04 Gurmukhi<->Devanagari transliteration, also inside
               HybridLegalRAG.search so Stage1/Stage2/citation checks
               benefit) -> HybridLegalRAG hybrid scoring ->
               citation_rerank_hits (pin exact citation; demote explicit
               supersedes/overrules targets / overruled-repealed status)
               -> safeguard sufficiency decision -> selective graph
               evidence -> legal_runtime_audit row
       verify: legal_agent_bridge handoffs (Chief/statutory/blind
               judgment-verifier/auditor) -> IndependentLegalVerifier
               with DETERMINISTIC proposer default (no live LLM; the
               existing router proposer in legal_engine_api is untouched
               and no longer the verify-route default) -> Stage2 FP
               safeguards enforced (can only downgrade supported ->
               abstain) + selective graph -> legal_claims row ->
               draft correction (pending_owner_review, original text
               preserved, no corrected law invented) when not verified
               -> legal_runtime_audit row
       process_text: extract_claims -> per-claim verify pipeline above
```

## Design decisions

- **Expansion**: original query verbatim first, equivalents appended;
  import/runtime failure returns the original query with error recorded.
  Expansion is a retrieval aid, never evidence.
- **Citation rerank**: adaptation of `retrieval_sprint05.citation_rerank`
  to runtime hits; treatment only from explicit labelled
  supersedes/overrules `citation_edges` or `treatment_status` — never
  inferred from mere citation. Annotated in `scores.citation_rerank`.
- **Selective graph routing** (`graph_route_decision`): graph consulted
  only for amendment / treatment (incl. cited judgment) / temporal
  (incl. legacy IPC/CrPC/IEA transition) / conflict / multi-hop
  (phrasing or ≥2 section refs). `graph_evidence.enabled` = graph
  available (back-compat), `consulted` = routed, `route` recorded.
  No graph evidence still never implies good law.
- **FP safeguards**: `verification_safeguards_sprint07.decide_safeguarded`
  adapted via `safeguard_decision` (hits → ranked/docs_by_id, existing
  citation check passed as guard). Fail-closed: safeguard unavailable →
  abstain. Search exposes it as `sufficiency` (hits still returned —
  retrieval ≠ answer); verify enforces it in Stage 2.
- **e5/dense fail-closed**: broken/unavailable neural adapter,
  non-finite/empty vector, or stored-dims mismatch disables dense
  scoring only (`embedding_status` per hit); sparse FTS/TF-IDF/exact
  retrieval continues; models never mix (stored vectors filtered by
  `model_name`); invalid embedder contract at construction falls back
  to labelled subword (`neural_transformer=False`); dense indexing
  failure never loses the authoritative chunk. Default embedder remains
  local subword — e5 is opt-in only via existing
  `legal_embeddings` adapters, nothing downloaded or called live.
- **Audit**: new `legal_runtime_audit` table (kind, claim_id,
  query SHA-256 only, decision, reasons, graph route, expansion,
  embedding status, correction_id, `publication_allowed=0`). Existing
  `legal_claims`, `legal_corrections`, `agent_messages` and
  hash-chained `execution_events` are reused unchanged.
- **Draft correction**: created once per non-verified claim
  (idempotent by claim_id), severity by outcome, original preserved,
  proposed text is the original plus a labelled owner-review note —
  no corrected proposition is asserted without evidence.

## Files (Lane A exclusive)

- `lexagent/runtime_pipeline.py` (new facade)
- `lexagent/legal_rag.py` (expansion, rerank, dense fail-closed)
- `lexagent/legal_verifier.py` (selective graph, Stage-2 safeguards)
- `lexagent/legal_engine_api.py` (search/verify via facade, ai-status)
- `tests/test_sprint09_runtime.py` (9 tests)
- `docs/PRODUCTION-PATH-SPRINT09.md` (this file)

## Verification

- `tests/test_sprint09_runtime.py`: **9 passed** — dictionary/
  transliteration PA→EN search, citation pin/demote (unit + search),
  selective routing (5 reason classes), graph consulted only when
  routed, FP safeguard search abstention + verify downgrade
  (180-vs-30-days numeric premise), broken-e5 fail-closed,
  extraction→review-queue→audit, FastAPI TestClient E2E
  (search/verify/corrections/ai-status, deterministic_only).
- Related existing: legal intelligence/engine sprint, sprint02
  pipeline, sprint03 verification safety, legal graph, hybrid
  graphrag v2, FP sprint07, retrieval sprint05, graph sprint07:
  **90 passed**. Combined verification, legal eval/research/
  operational, live-activation audit, gate0 register: **36 passed**.

## Blockers / not done

- Missions route still uses the pre-existing verifier (router proposer
  wired); not migrated to the facade in this lane — owner decision
  needed before any live-LLM default anywhere.
- Gate 0 OPEN, Level A 0, human validation 0: verified statuses here
  are against synthetic/local corpus fixtures only.
- No e5 model was downloaded/run in this lane (₹0/offline); fail-closed
  behaviour is tested with a broken adapter, genuine e5 evidence
  remains the Sprint01–03 record.
- Full test suite not run (parallel lanes dirty in the same tree);
  coordinator should run `.venv/bin/pytest -v` and
  `.venv/bin/python -m lexagent.cli verify-audit` at integration.
