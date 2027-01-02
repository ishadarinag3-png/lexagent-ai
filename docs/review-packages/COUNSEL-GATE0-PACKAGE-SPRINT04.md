# Counsel Gate 0 Package — Sprint 04 (Lane D)

Date: 2027-01-02 IST · Branch: `feat/agentic-hybrid-graphrag-integration`
@ base head `4cf4d76` · Strict ₹0, no live API call, no merge/deploy/paid/
schedule, protected files untouched, no commit/push by this lane.

**Status: Gate 0 OPEN · Level A 0 · `publication_allowed=false` ·
counsel review pending on all 11 register entries · no counsel opinion,
permission, or sign-off is claimed anywhere in this package.** Every
decision field below is blank for counsel (and, where stated, Babbu/Sim)
to complete. Nothing here is legal advice or a substitute for counsel's
written opinion.

## Provenance and honesty notes (read first)

- Source register: `data/gate0/source_register.json` (Sprint 03 Lane A),
  summarised in `docs/GATE0-SOURCE-REGISTER-SPRINT03.md`. Gate 0 criteria
  G0-CRIT-01…12 stand at **2 met / 2 partial / 8 unmet**; the unmet items
  include every closure condition (counsel opinion G0-CRIT-04, counsel
  conditions/attribution G0-CRIT-05, Babbu + Sim sign-off G0-CRIT-12).
- The register references counsel questions **G0-CNS-Q01–Q14** but the
  verbatim question list is **not present in this repository** (checked
  Sprint 04: only the range and Q01/Q02/Q07 mentions exist, in
  `data/gate0/source_register.json` criterion G0-CRIT-04 and the
  G0-DOC-007 authenticity note). Q01–Q14 below are therefore the Sprint 04
  formulation of those questions, derived from G0-CRIT-03…12 and the
  register's recorded candidate reuse basis. Counsel/Babbu should confirm
  or replace this formulation against any original list held outside the
  repo before relying on the numbering.
- **Terms status as of Sprint 04 (integrated):** terms text captured 5/5
  required sources + Legislative Dept in
  `data/gate0/sprint04_terms_captures.json` /
  `docs/GATE0-SPRINT04-CAPTURES.md`; G0-CRIT-03 now **partial** (only 1/6
  terms pages byte-hashed, blockers recorded). India Code restrictive:
  personal non-commercial only, commercial reproduction and automated
  access prohibited without prior/express written permission. Punjab Govt:
  permission by mail + acknowledgement, none sought. SCI: acknowledgement-
  conditional, stricter NJDG wording. eGazette: mixed public-domain vs
  Controller copyright claim. P&H HC: silent on reuse. No permission is
  asserted; counsel must decide Q07/Q08 on these captures.
- **Hash honesty:** every `sha256` in the register hashes the stored
  excerpt text only (UTF-8). Official PDF bytes were not downloaded; no
  hash is a hash of an official document and no excerpt is a certified
  copy. Abridged excerpts carry ellipses; G0-DOC-008/009 store no verbatim
  text rather than reconstructing it.
- Candidate reuse basis recorded identically per entry, **candidate only,
  pending counsel**: Copyright Act 1957 s.52(1)(q)(ii) (Act of a
  Legislature reproduced with commentary/original matter), s.52(1)(q)(i)
  (Official Gazette matter other than an Act), s.52(1)(r) (Indian-language
  translation). No permission is asserted. No SCC Online / Manupatra /
  Law Finder material, no Vaquill, no eCourts fetching, no bulk scraping,
  no CAPTCHA/access-control bypass (G0-CRIT-02 met).

## Evidence attached: the 11 register entries

All 11: `counsel_review_status=pending`,
`gate0_status=open_blocked_pending_counsel`, `level_a_claim=false`,
`publication_allowed=false`. Full URLs, excerpts, anchors, retrieval
dates and excerpt hashes are in `data/gate0/source_register.json`;
graph candidates (14 edges: 2 verified, 12 candidate) are in
`data/gate0/graph_candidates.json` — candidate edges must not enter
`legal_rag.citation_edges` as verified.

| ID | Document | Publisher (register) | Authenticity |
|---|---|---|---|
| G0-DOC-001 | CPC 1908 (5 of 1908) s.148A, anchors 148A(1)(2)(3)(5) | India Code, Legislative Dept | pending — official section URL redirected to India Code home; wording secondary-corroborated; claimed 2025 speed-post amendment **unverified, do not rely**; Punjab caveat fee not established |
| G0-DOC-002 | Registration Act 1908 (16 of 1908) ss.17, 49 | India Code, Legislative Dept | official-primary — India Code PDF read at anchors |
| G0-DOC-003 | Transfer of Property Act 1882 (4 of 1882) s.53A | India Code, Legislative Dept | official-primary — official PDF snippet; full section not read end-to-end |
| G0-DOC-004 | Bharatiya Sakshya Adhiniyam 2023 (47 of 2023) ss.63, 170 | India Code / MHA | pending — official Act page opened, wording secondary; in force 1-7-2024 (S.O. 849(E)) |
| G0-DOC-005 | Constitution of India (as on 10-9-2026), Arts.14, 21, 141, 227 | Legislative Dept | pending — official legislative.gov.in PDF identified, headings only captured |
| G0-DOC-006 | Limitation Act 1963 (36 of 1963) s.5 + Schedule Arts.116/123/124 | India Code, Legislative Dept | pending — official Act Details confirm identity/commencement 1-1-1964 |
| G0-DOC-007 | Copyright Act 1957 (14 of 1957) s.52(1)(q),(r), as on 15-6-2026 | India Code (DPIIT) | pending — official bitstream identified, wording secondary/Wikisource-corroborated; register notes this entry records the candidate basis, it does not decide it (Q01/Q02/Q07) |
| G0-DOC-008 | Registration of Births and Deaths Act 1969 (18 of 1969) s.13 | India Code / MHA (Registrar General) | candidate — consolidated post-2026 text not retrieved; portal URL flagged as non-document |
| G0-DOC-009 | RBD (Amendment) Act 12 of 2026 + S.O. 5081(E), commencement 1-10-2026 | Gazette of India (e-Gazette) / MHA | candidate — direct e-Gazette URL not retrieved; identity from project record (CG-DL-E-06082026-275249 / CG-DL-E-16092026-276259) + secondary corroboration |
| G0-DOC-010 | Commercial Courts Act 2015 (4 of 2016) s.16 Schedule (CPC ss.26/35) | India Code, Legislative Dept | official-primary — official Schedule text; commercial-disputes scope only |
| G0-DOC-011 | P&H HC Rules Vol.1 Ch.20 Part-B; Punjab Courts Act 1918 ss.26, 39(3) note | Punjab and Haryana High Court | pending — historical limits superseded; current Punjab text/amendments owed |

Intended uses counsel is asked to rule on (no use is authorised by this
package): storing excerpts/full text, chunking, indexing, embeddings,
retrieval/RAG answers with citations, Punjabi (Gurmukhi)/Hindi
translation, AI-generated summaries/commentary, display on educational
websites, and eventual commercial LegalTech use — each only as separately
answered below.

## Questions Q01–Q14

### Q01 — s.52(1)(q)(ii): Acts reproduced with commentary/original matter
Does s.52(1)(q)(ii) cover (a) storing and displaying Act text (G0-DOC-001
to 007, 010) together with original commentary, (b) chunking/indexing/
embedding that text for search and RAG retrieval, and (c) serving
retrieved passages as cited answers? What counts as sufficient
"commentary or other original matter", and does the answer change for
commercial use?
Evidence: G0-DOC-007 anchors 52(1)(q)(i)(ii)(iv), (r); candidate basis on
all 11 entries; G0-CRIT-04 unmet.
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

### Q02 — s.52(1)(q)(i): Official Gazette matter other than an Act
Does s.52(1)(q)(i) cover Gazette notifications/commencement orders such
as S.O. 5081(E) and S.O. 849(E) for the same storage/indexing/display
uses as Q01, and where is the boundary with Gazette-published Acts
(G0-DOC-009)?
Evidence: G0-DOC-009 (candidate; e-Gazette bytes not retrieved),
G0-DOC-004 commencement note; G0-CRIT-04, G0-CRIT-06 partial.
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

### Q03 — Government-work rights
Who owns copyright (if any) in the India Code / Legislative Department /
e-Gazette / High Court texts as published (e.g. Copyright Act s.17(d),
s.2(k)), for what term, and does any Government licence, waiver, or
open-data policy apply to reuse? Does the answer differ per publisher in
the table above?
Evidence: publisher column above; no licence captured (G0-CRIT-03 unmet).
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

### Q04 — Compilation, index, headnote and publisher-added matter
What rights subsist in publisher-added matter (arrangement, headnotes,
footnotes, amendment notes, consolidated text, metadata) on India Code
and court sites, and what must be stripped or independently recreated
before ingestion so only the underlying official text is used?
Evidence: G0-DOC-001…011 excerpts are short/metadata-level; no
publisher compilation ingested; G0-CRIT-02 met, G0-CRIT-04 unmet.
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

### Q05 — Translations (s.52(1)(r)) — Punjabi/Hindi
Does s.52(1)(r) cover publishing Punjabi (Gurmukhi) and Hindi
translations of Acts/Gazette matter and of judgments, including
machine/AI-assisted translation reviewed by a human, and what
authorisation/notice conditions apply? (Academy material is
Punjabi-principal; translation sign-off is separately owed and is 0/4
for Ch75–78 — counsel ruling does not substitute for language sign-off.)
Evidence: candidate basis s.52(1)(r) on all entries; G0-CRIT-04 unmet.
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

### Q06 — AI summaries, embeddings and derivative outputs
Are AI-generated summaries, headnotes, embeddings/vector indexes, and
RAG answers quoting retrieved passages lawful derivatives/uses of the
source texts under Q01–Q05, including in a paid product? Any required
disclaimers, citation form, or human-review condition before display?
Evidence: intended uses listed above; `publication_allowed=false`
throughout; Level A 0; G0-CRIT-04/05 unmet.
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

### Q07 — India Code terms of use (silence recorded)
As of Sprint 03, India Code reuse terms were not captured and silence
was recorded as silence (register `permission_licence_basis`, G0-SRC-004;
G0-CRIT-03 unmet). **Lane A Sprint 04 terms captures are pending
integration and must be attached before this question is decided.**
Once attached: do the terms permit the Q01 uses, restrict bulk/automated
access, or require permission/attribution beyond the statute?
Evidence: G0-DOC-001…008, 010 (India Code); terms capture: **pending**.
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

### Q08 — Court sources: SCI / P&H HC / eCourts terms and judgment reuse
As of Sprint 03, SCI / P&H HC / eCourts terms pages were not captured or
hashed (G0-SRC-001–004; G0-CRIT-03 unmet); **Lane A captures pending
integration**. Once attached: on what basis may judgments/orders and
court rules (cf. G0-DOC-011) be stored, indexed and displayed, what
access limits apply (no CAPTCHA bypass is ever authorised), and how must
party names/personal data in judgments be handled?
Evidence: G0-DOC-011 pending; no eCourts fetching done; G0-CRIT-02 met.
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

### Q09 — Lawful acquisition channel and rate limits
Is manual small-fetch from official sites (the Sprint 03 method: 11
documents, metadata + short excerpts) a lawful acquisition channel, and
what per-source rate limits, provenance records, and tranche controls
must apply before any larger ingestion? Confirm bulk ingestion stays
blocked until Gate 0 closes.
Evidence: G0-CRIT-09 partial ("no channel/licence confirmed by
counsel"); G0-CRIT-02 met.
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

### Q10 — Attribution wording per source
What exact attribution/source wording must accompany each source class
(India Code Acts, e-Gazette, Constitution, court rules/judgments,
translations, AI summaries), and where must it appear (page, answer,
export)?
Evidence: G0-CRIT-05 unmet ("No counsel conditions exist yet"); no
attribution wording is fixed in the repo.
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

### Q11 — Takedown and correction propagation
What takedown/correction process is legally required (rights-holder
notice, court order, error in text), within what time, and must removal
propagate to indexes, caches, chunks, embeddings and backups? Who may
order a takedown and who must be notified?
Evidence: G0-CRIT-10 unmet ("No process implemented in this lane").
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

### Q12 — Privacy and DPDP
What DPDP Act roles (data fiduciary/processor), notice, retention,
erasure and breach process apply to (a) personal data inside judgments/
orders, (b) user accounts/queries in a future product, and (c) the
privacy hold-out disposition (G0-CRIT-07 unmet, leak-0 not established)?
What must be excluded or redacted before any ingestion?
Evidence: G0-CRIT-07 unmet, G0-CRIT-08 unmet ("Not addressed this
sprint"); no privacy disposition done in Sprint 03.
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

### Q13 — Authenticity standard for Level A
What concordance standard (official bytes retrieved and hashed,
amendment currency checked, Punjab/state amendments included) must an
entry meet before it may be labelled official-verified (Level A), given
only 3/11 entries are official-primary at excerpt level, 6 pending,
2 candidate, and all hashes are excerpt hashes? Confirm Level A stays 0
and no entry may claim it before counsel + concordance + sign-off.
Evidence: G0-CRIT-06 partial; authenticity column above; validator in
`lexagent/gate0_register.py` rejects Level A claims pre-closure.
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

### Q14 — Commercial use and Gate 0 closure conditions
May the cleared sources be used in a paid/commercial LegalTech product
(including by a practising advocate — professional-conduct position to
be confirmed), and what is the complete, exhaustive list of conditions
whose implementation, plus Babbu + Sim sign-off (G0-CRIT-12), closes
Gate 0? Confirm that until then: no bulk ingestion, no publication
(`publication_allowed=false`), Level A 0.
Evidence: G0-CRIT-05, G0-CRIT-11 (Sim per-source review unmet),
G0-CRIT-12 unmet; Gate 0 OPEN.
- Counsel decision: __________
- Conditions / attribution required: __________
- Counsel name / date / signature: __________

## Sign-off block (all blank — nothing signed by this package)

- Counsel written opinion received (date / reference): __________
- Counsel conditions implemented and verified (by / date): __________
- Sim per-source review complete (date): __________
- Babbu Gate 0 sign-off (date): __________
- Sim Gate 0 sign-off (date): __________
- Gate 0 status after sign-off: __________ (currently **OPEN**)
- `publication_allowed` after sign-off: __________ (currently **false**)
