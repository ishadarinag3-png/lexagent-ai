# Blind Review Pack — Sprint 04 (Lane D)

Date: 2027-01-02 IST · Branch: `feat/agentic-hybrid-graphrag-integration`
@ base head `4cf4d76` · Strict ₹0, no live API call, no merge/deploy/paid/
schedule, protected files untouched, no commit/push by this lane.

**Human review status: queries 0/162 · claims 0/100.** Nothing in this
pack has been human-reviewed, verified to Level A, or cleared for
publication: Gate 0 OPEN, Level A 0, `publication_allowed=false`,
live-LLM 0/21. This pack exists so a human reviewer can create the first
human labels without seeing the system's labels.

## Files and separation of answer keys

| File | Contents | Who sees it |
|---|---|---|
| `data/review/blind_pack_sprint04.json` | 162 queries + 100 claims, shuffled (seed 20270102), blank reviewer fields, 94-doc corpus index (id/citation/section only). **No answers**: no `expected_behavior`, `relevance`, `category`, `provenance`, `verification_status`, `adjudication`, `known_flag`, or ledger entries. | Reviewer |
| `data/review/blind_keys_sprint04.json` | Sprint 03 system/ledger labels for the same 162 + 100 items. | Coordinator only, until review is locked |
| This document | Instructions. Contains no answer keys. | Reviewer + coordinator |

The keys are **Sprint 03 system/ledger labels, not ground truth**:
benchmark relevance/expected-behaviour labels are construction labels
(corpus 94 docs: 2 real, 92 synthetic), and claim adjudications are
8 supported-by-ledger-not-independently-reverified / 14 abstain-partial /
76 abstain-no-primary-evidence / 2 abstain-primary-pending, with 0/100
independently verified. Scoring blind review against the keys measures
agreement with Sprint 03 labels; disagreements are findings, not
automatically reviewer errors, and must be adjudicated by a human
(Babbu/Sim) before any label changes.

Sources frozen by hash in `data/benchmark160/manifest.json`
(eval 162 = en/pa/hi 54 each; dev 36 not in this pack; thresholds were
calibrated on dev only, no tuning on eval) and
`data/pilot100/manifest.json` (100 verbatim claims, Ch65/75/76/77/78 ×
20, en 30 / pa 70; source-file hashes recorded there). The pack copies
query/claim text verbatim; it does not edit, translate, or summarise it.

## Reviewer instructions — queries (162)

For each query, using only the query text and the corpus
(`data/benchmark160/corpus.jsonl`, indexed in the pack):

1. `expected_behavior`: `answer` if the corpus contains material that
   directly answers the query, else `abstain` (including fabricated or
   outdated citations and questions the corpus cannot support). Do not
   use outside legal knowledge to answer from memory; judge against the
   corpus only.
2. `relevant_doc_ids`: every corpus doc id that directly supports an
   answer (empty if abstaining). Near-miss/topically-related docs that
   do not answer the query are not relevant.
3. `confidence`: `high` / `medium` / `low`. `notes`: one line, required
   when confidence is low or behaviour is abstain.

Do not open `blind_keys_sprint04.json`, `data/benchmark160/eval_queries.jsonl`
(labelled), or Sprint 03 results before your review is locked and handed
to the coordinator. If you recognise a query's construction category,
still label from the corpus evidence alone and note it.

## Reviewer instructions — claims (100)

For each verbatim manuscript claim (chapter/language/source line given;
Punjabi claims are Gurmukhi as in the manuscripts):

1. `verdict`: `supported` only if you can cite primary evidence
   (official Act/Gazette/court text) that supports the claim as written;
   `contradicted` if primary evidence contradicts it; otherwise
   `abstain_insufficient_evidence`. Ledger entries and secondary sources
   alone never make a claim `supported`.
2. `primary_evidence_citation`: exact source + anchor (Act/section,
   Gazette number/date, judgment citation) for supported/contradicted;
   blank for abstain, with `notes` stating what evidence is missing.
3. `confidence`: `high` / `medium` / `low`. Flag temporal problems
   (amendment/commencement dates), fee figures, and citation form in
   `notes` even when abstaining.

Do not open the keys file, `data/pilot100/claims.jsonl` label fields, or
`data/pilot100/adjudication_sprint03.json` before lock. A blind
`supported` verdict does **not** make a claim Level A and does not
authorise publication or manuscript correction; that still requires
Gate 0 closure, primary-evidence concordance, and Babbu/Sim sign-off.

## Coordinator protocol

1. Give the reviewer only `blind_pack_sprint04.json` + this document.
2. On return, verify 162/162 queries and 100/100 claims have reviewer
   fields completed (or record exact completion fractions — partial
   review is reported as e.g. 37/162, never rounded up).
3. Only then open `blind_keys_sprint04.json` and compute agreement;
   list every disagreement for human adjudication. Do not overwrite
   Sprint 03 labels or the frozen benchmark on the basis of one review.
4. Update human-review counts only from completed, locked reviews.
   Until then they remain **0/162 and 0/100**.
5. `publication_allowed` stays `false` regardless of review outcome.
