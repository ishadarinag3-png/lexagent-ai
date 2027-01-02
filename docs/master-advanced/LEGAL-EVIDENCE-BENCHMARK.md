# LexAgent Master Order — Lane D: Legal Evidence + Benchmark State

Date: 2027-01-02 · Repo: `~/workspace/projects/lexagent-ai` · Head verified `c190d54`
(clean tree before and after this lane; **no repo edits** — this report is the only write)
Boundaries honoured: strict ₹0 · `publication_allowed=false` · Gate 0 **OPEN** ·
Level A **0** · no publication, merge, deploy, live API, or India Code automated fetch.
India Code search snippets that surfaced incidentally were **not opened or relied on**.

Sprint10 baseline (as given, re-verified in `data/sprint10_legal/`): 500 Civil claims —
supported 14 / partially-supported 317 / awaiting-human-review 162 / contradicted 2 /
outdated 5; 15 draft-only corrections; human review 0/500; Gate 0 2/12 met
(3 partial, 7 unmet); fresh Sprint10 challenge FP30/FN3; graph delta 0;
e5-small INT8 peak ≈546 MB; BGE-M3 / E5-Large / Qwen not run; Colab unknown, not assumed.

---

## 1. Claim/evidence state — where the next evidence value actually is

### 1.1 Shape of the backlog (my triage of verbatim text, not a re-adjudication)

Chapter split of awaiting: Ch65 26 · Ch75 27 · Ch76 36 · Ch77 33 · Ch78 40 (=162).
Partial by chapter: 66 / 71 / 57 / 67 / 56 (=317). Language: 446/500 Punjabi, 54 English —
proposition checking is therefore mostly a Punjabi-reading task, which is the real
throughput constraint, not search.

Heuristic form-triage (regex over verbatim text; indicative only):

| Form | Awaiting /162 | Partial /317 |
|---|---:|---:|
| Substantive proposition (residual) | 64 | 274 |
| "Not located" inventory / fee-form gap statement | 38 | 9 |
| Specimen / hypothetical / checklist / template | 24 | 4 |
| Practice-guidance / inference-labelled | 18 | 6 |
| MCQ / question / assessment | 11 | 17 |
| Heading / structural | 7 | 7 |

**Key finding:** ~98/162 awaiting claims are not propositions at all. No primary source
can "support" a specimen, an MCQ stem, a heading, or a statement that something was not
located. Sprint07–10 anchor-hunting has been correctly excluding these, which is why
awaiting falls slowly (192 → 171 → 162). The highest-value next step is **not more
searching**; it is a taxonomy decision by Babbu/Sim: add terminal classes
(`non-propositional`, `gap-statement-confirmed`, `practice-guidance-labelled`) so these
~98 leave the verification denominator honestly instead of inflating "awaiting" forever.
That is a denominator change and must be owner-approved and disclosed, never silent.

### 1.2 Highest-value evidence groups among the substantive remainder

| # | Group (claims touched) | Settling primary source | Lawful route (India Code restriction respected) |
|---|---|---|---|
| G1 | **Punjab fees/forms/copying** — 31 awaiting + 11 partial mention fee/form; the single largest blocker family | Punjab Gazette Court-fees schedule as in force; Punjab Registration Dept fee table (Registration Act s.78: fees fixed by State Govt, s.79 publication); P&H HC / district copying schedule | Punjab Govt Gazette / Revenue & Registration Dept / P&H HC official site; failing web publication: RTI or written request to Registrar (Rules), P&H HC and Punjab Registration Dept. Secondary calculators and unidentified-jurisdiction district charts must stay rejected. |
| G2 | **PLRA ss.35/36/44/45/158** (CH75-N025/N026/N049/N070 + limbs) | Punjab Land Revenue Act 1887 consolidated text as amended in Punjab, or SCI/P&H HC judgment quoting the section (s.34 was closed exactly this way in Sprint10) | Punjab Govt (Revenue/Rural Development) official reproduction; P&H HC judgments quoting text; Punjab Gazette amendments. Not India Code automated fetch. |
| G3 | **Consolidated central Acts** — ISA s.5, HSA, CPC provisions, CPA 2019 ss.34/38, BNSS s.96, Registration s.18(e)/46 | Gazette as-enacted text + amending Acts (eGazette), or official state/UT reproduction (the Sprint10 UT-Lakshadweep/WB route worked), or SCI judgment quoting the provision | eGazette (manual, small, per-document); state govt reproductions; MHA/NCRB for BSA/BNSS; SCI/P&H HC quotations. India Code only manually per its terms or with written permission — never automated/commercial without it. |
| G4 | **Case-law identity/proposition** — CH65-09 citation, Rajnesh v Neha (CH76-N047), CH76-N025 (Rajnesh para 72.6(f) quote), CH78 case-law gap | Official SCI judgment PDF (sci.gov.in / SCR) | SCI website manual search by case number/CNR; SCR citation. Secondary databases only as a finding aid, never as evidence. |
| G5 | **P&H HC Rules & Orders pinpoints** — copying agency (CH78-N001), caveat/CIS (CH65-N028/N058/N080), delegation notifications (CH75-N029/N078) | HC Rules Vol. IV/V official PDFs; HC notifications/circulars | highcourtchd.gov.in / new.phhc.gov.in official pages; written request to Registrar (Rules) for delegation/caveat circulars not web-published. |
| G6 | **BCI Rules exact sub-rules** (CH65-N076; preamble already anchored Sprint10) | BCI official Rules PDF / Gazette Part III | Bar Council of India official site; State Bar Council (Punjab & Haryana) reproduction. |
| G7 | **Proposition-level promotion of the 317 partial** | Already-anchored primary text read against each Punjabi proposition + human sign-off | No new source needed for most: this is reading labour (Sim/Babbu + Muse draft mapping), batch by statute: BSA (107 partial mention BSA/Evidence), CPC (47), BNSS/BNS (20), Succession (11). BSA-first gives the largest promotion yield per source already in hand. |

Priority order: **G7 (BSA batch) > taxonomy decision (§1.1) > G1 written requests
(long lead time, start now) > G2/G5 > G3/G4/G6 opportunistic.**

### 1.3 Small primary-evidence batch attempted this lane (10 targets, 2027-01-02)

Method: `browser.search`/`browser.open` on official sources only; secondary text
rejected as evidence (noted only as "identity seen, not relied on"). No claim was
promoted by this lane; anchors below are for the legal lane to adjudicate.
Anchor match would still cap at partially-supported; `supported` needs proposition
check + human review.

| Target claim(s) | Result | Source / anchor |
|---|---|---|
| Registration Act s.18(e) + s.46 — CH75-N015, CH75-N064, CH75-09, CH75-12, CH75-N032, CH75-N053, CH75-N074 (partial) | ✅ **Anchored** (closes Sprint10 "s.18(e) clause text not located" and "s.46 not excerpt-captured") | WB Registration Directorate official reproduction, retrieved 2027-01-02 (page crawled 2026-12-05): https://wbregistration.gov.in/(S(ueymez3djy4kj1hoxou1aiou))/writereaddata/TheRegistrationAct.pdf — s.18(e) "wills" in optional list; s.46 saving of court powers. Caveats: old text (pre-2019 J&K wording), Punjab state amendments still to check; "no adverse inference" limb still needs SCI authority. |
| P&H HC copying-agency rule pinpoint — CH78-N001 (awaiting) | ✅ **Anchored** | Official P&H HC e-copying portal, retrieved 2027-01-02 (crawled 2026-12-21): https://new.phhc.gov.in/e-copying/uncertified_copy — "Grant of copy is subject to Rules and Orders of High Court of Punjab and Haryana **Volume V Chapter 5 Part A and B** under the heading of Grant of Copies and Translation." District-court copying fees/timelines (CH78-01, CH78-N060) remain not located. |
| eCourts e-filing features — CH76-N030 (awaiting) | ✅ **Anchored** (search-index excerpts) | Official eFiling Services 3.0 User Manual (district-court S3WAAS host): https://cdnbbsr.s3waas.gov.in/s3ec031a04f965818a8533f5613003c7db/uploads/2026/06/2026060134.pdf — objectives include upload pleadings, e-sign, record oath, online payments; §3.2.5 in-system video oath. Corroborated by Lok Sabha answer (Dept. of Justice): https://sansad.in/getFile/loksabhaquestions/annex/178/AU571.pdf?source=pqals — e-filing 3.0 at filing.ecourts.gov.in, upload/e-sign, video oath. Punjab-district enablement still to confirm locally. |
| PLRA s.158 — CH75-N026 (awaiting) | ❌ Blocked | Punjab Rural Development official Acts index lists "The Punjab Land Revenue Act, 1887" but no section text was captured from it: https://rdp.punjab.gov.in/en/acts/ (retrieved 2027-01-02). All section-text hits were secondary — rejected. Route: P&H HC judgment quoting s.158, or Punjab Gazette/Revenue Dept text. |
| CPA 2019 ss.34(2)/38 + State Commission Rule 4 — CH76-N026 (awaiting) | ❌ Blocked + ⚠️ numbering flag | No official section text located (secondary only, rejected). Secondary texts consistently show s.34 = District Commission jurisdiction, s.47 = State Commission, s.38 = District procedure — so the claim's "State Commission Rule 4 / s.34(2) territorial" framing needs a numbering check against primary text before any anchor move; possible draft-correction candidate, **not asserted** until Gazette/eGazette text is in hand. |
| Rajnesh v Neha — CH76-N047, CH76-N025 (awaiting) | ❌ Blocked | No official SCI PDF located in search; secondary identity only (Crl. Appeal 730/2020, 04-11-2020), not relied on. Reaffirmation dates in the claim remain unverified. Route: SCI manual search by case number. |
| CH65-09 citation [2011] 8 SCR 829 / (2011) 6 SCC 321 (awaiting) | ❌ Blocked | Secondary identification only, not asserted (unchanged from Sprint10). Route: SCR/SCI official text. |
| BCI Rules Part VI Ch.II sub-rules — CH65-N076 (awaiting) | ❌ Blocked | No BCI-official PDF located; an India Code-hosted copy surfaced in search and was **not opened/relied on** (automated-access restriction). Route: BCI / Punjab & Haryana State Bar Council official reproduction. |
| BNSS s.96 operative text — CH77-N022 (partial) | ❌ Blocked | Secondary section text only; no MHA/NCRB operative text captured (heading-only position unchanged). Route: eGazette BNSS Act 46/2023 or MHA/NCRB PDF, manual per-document. |
| Punjab court fee (caveat/vakalatnama) — CH65-N074 + fee family (awaiting) | ❌ Blocked | Re-confirmed Sprint10: unidentified-jurisdiction district chart (cdnbbsr) rejected; secondary calculators citing the 2009 Punjab Second Amendment rejected (no Gazette/schedule text, stay history unresolved on primary source); Pakistan-Punjab material wrong country. Settling document unchanged: Punjab Gazette schedule / P&H HC or Punjab Govt notification. **No figures recorded.** |
| ISA s.5 lex situs — CH75-17 limb (partial) | ❌ Blocked | Secondary text only; also note s.4 application bar (Part II does not apply to Hindu/Muslim/Buddhist/Sikh/Jaina deceased) must be read with s.5 before the NRI-will proposition is promoted — proposition check owed, not just an anchor. |

Batch yield: **3/10 targets anchored** (touching ~9 claims), 7 blocked honestly,
1 numbering flag raised. This matches the Sprint07–10 pattern: official-reproduction
routes (state directorates, HC portals, manuals) succeed; consolidated-Act and
Punjab-schedule routes are structurally blocked until permission/Gazette/written-request
channels are used.

---

## 2. Benchmark / ablation readiness

### 2.1 Frozen inventory (all hash-frozen, human validation 0 everywhere)

| Set | n | Corpus | Role / status |
|---|---:|---|---|
| benchmark160 dev/eval | 36 / 162 | 94 docs (92 synthetic, 2 real) | Sprint03; eval frozen. Hybrid R@1 0.5816 → +Graph 0.7801 — **synthetic-corpus graph gain, do not quote as authentic** |
| benchmark_auth_sprint06 dev/eval | 36 / 156 | 22 authentic register excerpts | Frozen; Hybrid R@1 0.8182, +Graph 0.8182 (delta 0.0000, MRR +0.0002) |
| fp_challenge_sprint07 | 72 | Sprint06 corpus | FP-elimination challenge |
| challenge_sprint08 | 156 | 22 docs | Fresh held-out; safeguarded FP17/FN19 (sparse) |
| sprint09_challenge | 162 | 32 docs (22+10 destination) | Fresh; Hybrid FP3/FN1, abstention 0.963; graph delta 0 |
| sprint10_dev | 90 | 32 docs | **Sole tuning set**; Hybrid FP0/FN0 in-sample |
| sprint10_challenge | 162 | 32 docs | Fresh; Hybrid & +Graph FP30/FN3, abstention 0.6296, R@1 0.8765, MRR 0.9234, graph delta 0 (MRR −0.0006) |

Scripts: `lexagent/benchmark_sprint03/04/06/08.py`, `retrieval_sprint05.py`
(variant ablation), `graph_sprint07/08.py`, `reliability_sprint09/10.py`;
tests: `test_benchmark_sprint03/06`, `test_retrieval_sprint05`,
`test_sprint04_graph_benchmark`, `test_graph_sprint07`, `test_sprint08_graph`,
`test_sprint09/10_reliability`. Metrics already implemented: R@1/5/10, MRR, nDCG@10,
citation accuracy, correct abstention, FP/FN counts+rates, per-language/category,
latency, peak RSS. Graph: 42 edges (23 verified, 19 candidate), 13 verified
retrieval pairs, 0 verified treatment edges; destination docs still blocked for
Specific Relief Ch.II, IEA s.65B, BNSS s.14(1), CPC Order VI (per Sprint08 results).

**Structural limits:** corpus is 32 short excerpts — R@5/R@10 are inflated by
construction; queries are agent-authored (templated frames), human validation 0/162,
0/156, 0/90; dev/eval near-twins (P1-1) mean dev FP0/FN0 does not generalise —
proven by Sprint10 fresh FP30. Any ablation on these sets measures *relative*
system behaviour on a toy corpus, not production legal-search quality.

### 2.2 Quick offline run performed this lane (in-memory, no repo writes)

The `--dev` CLI writes `dev_results.json`, so I called the same evaluation
in-memory instead (read-mostly constraint):

```
cd ~/workspace/projects/lexagent-ai
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/python -c \
  "from lexagent.reliability_sprint10 import load_dev, load_corpus, evaluate_queries; \
   rows,_=load_dev(); print(evaluate_queries(rows, load_corpus())['systems'])"
```

Result: **25.3 s**, dev90/32 docs, e5-small INT8 peak RSS 545.9 MB, reproduced
stored Sprint10 dev metrics exactly — sparse R@1 0.5111/FN16; dense 0.8000;
hybrid 0.8889, MRR 0.9111, FP0/FN0; hybrid_graph 0.8889, MRR 0.9081 (graph
slightly negative on dev). Git tree clean afterwards. In-sample only (P1-1).

### 2.3 Ablation design: existing vs improved Hybrid vs +Graph

Protocol (non-negotiable): tune **only** on sprint10_dev (90); freeze a **new**
challenge (≥162, proposition-family-disjoint, separation-checked vs all prior sets)
before evaluating improved arms; old eval/challenge sets are regression-only.
Report per-language (EN/PA/HI) and per-category; bootstrap CIs clustered by
proposition family; McNemar for FP/FN decision changes. Primary endpoint:
**unsupported-answer FP count** (target 0); secondary: FN, R@1, MRR, citation
accuracy, abstention, latency p50/p95, peak RSS, ₹ cost (must stay 0).

| Arm | Change vs previous | Question it answers |
|---|---|---|
| A0 Existing | Sprint10 hybrid (dict+translit expansion, BM25+e5-small fusion, citation rerank) + Sprint10 safeguards | Baseline reproduction |
| A1 | A0 − dictionary expansion; A0 − citation rerank; A0 sparse-only; A0 dense-only | Component attribution (Sprint05 variants already support this) |
| B1 Improved hybrid | Chunking/section-aware segmentation + PA/HI gloss fields on corpus docs | Does corpus representation beat query tricks? |
| B2 | B1 + fusion-weight / threshold sweep on dev only | Calibration headroom |
| B3 | B2 + small cross-encoder rerank of top-20 (only if a licence-clean model is already cached or owner approves a ₹0 download; see §2.4) | Rerank gain vs RAM/latency cost |
| C1 | B-best + always-graph (verified pairs only) | Graph delta, honest |
| C2 | B-best + selective-graph (triggered) | Does selectivity avoid graph harm (Sprint09/10 evidence: delta 0, slight MRR harm) |
| C3 | C2 + candidate edges (sensitivity only, labelled) | Candidate-edge risk/benefit |
| D | Best arm with safeguards off | Safeguard contribution to FP/FN (decision layer vs ranking layer) |

Pre-register: arms, primary endpoint, freeze hashes, and the rule "no tuning on
challenge; a post-fix rerun is a regression run." Human validation: even 30/162
Babbu/Sim-adjudicated queries would break the current 0-denominator — highest-value
benchmark spend is human labels, not models.

### 2.4 What can run locally ₹0 now vs blocked

Machine at audit: 7.8 GiB total, **~1.5 GiB available**, 4 cores.

- ✅ **Now:** sparse/BM25, e5-small INT8 (546 MB peak, batch 1), hybrid fusion,
  citation rerank, graph expansion, safeguards, all frozen sets (full dev90 in
  25 s; challenge162 comparable). Chunking/gloss/fusion ablations are pure code.
- ⚠️ **Maybe, conditional:** a small ONNX cross-encoder (MiniLM-class, ~100 MB
  quantized) could fit beside e5-small, but no such model is in repo/cache,
  multilingual PA/HI quality is unproven, and download+licence need owner approval.
  BGE-reranker-large class: blocked on RAM.
- ❌ **Blocked:** BGE-M3, E5-Large, Qwen embeddings (not run; RAM + runtime
  absent — Sprint01 probe: missing fastembed/sentence-transformers for large
  models); live LLM agents (billing/credential binding unverified, owner approval
  absent); Colab (availability unknown, not assumed — and uploading corpus/queries
  to a third-party notebook needs an explicit data decision first).

---

## 3. Realistic completion by dimension (denominators stated)

Percentages are judgement against the stated denominator, not measurements.
Two numbers where "built" and "production-ready" diverge sharply.

| Dimension | Denominator | State | % |
|---|---|---|---:|
| Software (dev candidate) | Reviewable offline RC: runtime pipeline wired (Sprint09), civil adapter 500/500 located, 798 tests + 3 subtests passing at Sprint10 head, CI green | Built and tested; duplication/dead code retained (P2) | **~70%** |
| Software (production) | Deployed, durable DB, auth hardening, live-model path lawful, monitoring, PC-off operation proven | Not deployed; live path blocked (P1-6); PC-off unproven | **~20%** |
| Retrieval | Production legal search over a lawful, representative corpus with human-validated quality | 32-doc toy corpus; R@1 0.8765 on fresh 162 but FP30; human validation 0/162 | **~25%** (benchmark harness itself ~80%) |
| Graph | Verified, treatment-aware GraphRAG that beats Hybrid | 23/42 edges verified, 13 pairs, treatment 0, delta 0.0 on every authentic set | **~30%** built, **0%** proven benefit |
| Verification (Civil pilot) | 500 claims proposition-verified + human-approved | Anchored ≥partial 331/500 (66.2%); supported 14/500 (2.8%); human-approved 0/500; corrections approved 0/15; Level A 0 | **~15%** (anchor stage ~66%, promotion stage ~3%) |
| Verification (whole Academy) | 118 chapters / 472 installments recovered+verified | 5/118 chapters in pilot (4.2%); Ch79 0/4; loop stopped by owner | **~4%** |
| Agents live | 21 agents executing live models lawfully | Live 0/21; deterministic/mock contracts 10/10 groups | **0%** live (~50% contract scaffolding) |
| Production / Gate 0 | 12 Gate 0 criteria closed + counsel + permissions + sign-off | 2/12 met, 3 partial, 7 unmet; 5 permission letters unsent; counsel Q01–Q14 unanswered; Level A 0 | **~17%** met (29% if partials half-counted); **0%** closed |

**Overall honest headline:** a strong offline development candidate (~70% of an
RC) sitting on ~15–25% of the legal-evidence, corpus, and compliance work that
production requires. The binding constraints are human (Sim/Babbu review,
counsel, permission letters, Punjab schedules), not engineering.

## 4. Recommended next actions (owner decisions flagged)

1. **Owner:** approve/reject the non-propositional taxonomy (§1.1) — removes ~98
   from the awaiting denominator transparently.
2. **Owner:** dispatch decision on the 5 Gate 0 permission letters + Punjab
   fee-schedule written requests (G1) — longest lead time, start first.
3. Legal lane: adjudicate the 3 new anchors (§1.3); BSA-first proposition batch
   over the 317 partial (G7); CPA numbering check once Gazette text is in hand.
4. Benchmark lane: pre-register §2.3 ablation; freeze new challenge before any
   improved-arm evaluation; seek 30+ human-adjudicated labels.
5. Do not spend on large embeddings/Colab/cross-encoders until corpus size and
   human labels make the measurement meaningful.

`publication_allowed=false` throughout. Nothing in this report promotes a claim,
closes Gate 0, or authorises publication, deployment, or spend.
