# Gate 0 Source Register — Sprint 03, Lane A

Date 2027-01-01. Branch `feat/agentic-hybrid-graphrag-integration`
(base head `98adbb0`). Strict ₹0, no merge/deploy/paid/schedule,
`publication_allowed=false`, **Gate 0 remains OPEN, Level A 0**.
No commit/push by this lane (coordinator integrates). Protected files
(`lexagent/security.py`, `lexagent/config.py`, `.github/workflows`)
untouched.

## What was built

- `data/gate0/source_register.json` — 11 real primary documents,
  metadata + short excerpts/anchors only. No bulk scraping, no
  CAPTCHA/access-control bypass; official sites only via
  search/page-text fetch, small numbers of documents.
- `data/gate0/graph_candidates.json` — 14 candidate/verified graph
  edges (amendment, saving, repeal, temporal/commencement, court
  hierarchy, cross-reference, reuse-basis) with provenance. Candidate
  edges must **not** enter `legal_rag.citation_edges` as verified.
- `lexagent/gate0_register.py` — stdlib-only validation reusing
  `legal_sources` source codes and `legal_rag` relation vocabulary as
  strings (no import of protected config/security, no DB/network).
- `tests/test_gate0_register.py` — hash format/match, required
  fields, no Level A claim without official-primary authenticity +
  approved counsel + cleared Gate 0, publication stays disallowed.

Hash honesty: every `sha256` hashes the **stored excerpt text only**
(UTF-8). Official PDF bytes were not downloaded, so no hash here is a
hash of an official document, and no excerpt is a certified copy.
Abridged excerpts carry ellipses; two entries (G0-DOC-008/009) store
no verbatim text at all rather than reconstructing it.

Reuse basis, recorded identically per entry: **candidate only,
pending counsel** — Copyright Act 1957 s.52(1)(q)(ii) (Act of a
Legislature reproduced with commentary/original matter),
s.52(1)(q)(i) (Official Gazette matter other than an Act),
s.52(1)(r) (Indian-language translation). No permission is asserted.
India Code/publisher reuse terms were not captured this sprint;
silence is recorded as silence (evidence-pack rule 4), and counsel
questions G0-CNS-Q01/Q02/Q07 remain open. No SCC Online / Manupatra /
Law Finder material, no Vaquill, no eCourts fetching.

## Documents registered (11)

| ID | Document | Anchors | Authenticity |
|---|---|---|---|
| G0-DOC-001 | CPC 1908 (5 of 1908) s.148A caveat | 148A(1)(2)(3)(5) | pending — official section URL redirected to India Code home; wording secondary-corroborated; claimed 2025 speed-post amendment **unverified, do not rely**; Punjab caveat fee still not established |
| G0-DOC-002 | Registration Act 1908 (16 of 1908) ss.17, 49 | 17(1), 17(1A), 49 + proviso | **official-primary** — India Code PDF read at anchors |
| G0-DOC-003 | Transfer of Property Act 1882 (4 of 1882) s.53A | 53A | **official-primary** — official PDF snippet; full section not read end-to-end |
| G0-DOC-004 | Bharatiya Sakshya Adhiniyam 2023 (47 of 2023) ss.63, 170 | 63(1)(2)(4), Schedule, 170(1)(2) | pending — official Act page opened, wording secondary; in force 1-7-2024 (S.O. 849(E)) |
| G0-DOC-005 | Constitution of India (as on 10-9-2026) | Arts.14, 21, 141, 227 | pending — official legislative.gov.in PDF identified, headings only captured |
| G0-DOC-006 | Limitation Act 1963 (36 of 1963) s.5 + Schedule | s.5, Arts.116/123/124 | pending — official Act Details confirm identity/commencement 1-1-1964 |
| G0-DOC-007 | Copyright Act 1957 (14 of 1957) s.52(1)(q),(r) | 52(1)(q)(i)(ii)(iv), (r) | pending — official bitstream (as on 15-6-2026), wording secondary |
| G0-DOC-008 | Registration of Births and Deaths Act 1969 (18 of 1969) s.13 | 13(3), 13(3A) | candidate — consolidated post-2026 text not retrieved; portal URL flagged as non-document |
| G0-DOC-009 | RBD (Amendment) Act 12 of 2026 + S.O. 5081(E) | s.1(2), s.2, commencement 1-10-2026 | candidate — direct e-Gazette URL not retrieved; identity from project record (CG-DL-E-06082026-275249 / CG-DL-E-16092026-276259) + secondary corroboration |
| G0-DOC-010 | Commercial Courts Act 2015 (4 of 2016) s.16 Schedule | CPC ss.26/35 amendments | **official-primary** — official Schedule text; commercial-disputes scope only |
| G0-DOC-011 | P&H HC Rules Vol.1 Ch.20 Part-B; Punjab Courts Act 1918 note | ss.26, 39(3) notifications | pending — historical limits superseded; current Punjab text/amendments owed |

All 11: `counsel_review_status=pending`,
`gate0_status=open_blocked_pending_counsel`, `level_a_claim=false`.

## Gate 0 criteria checklist: 2/12 met

Criteria derived from
`CLPAV4/reports/GATE0-PER-SOURCE-EVIDENCE-PACK-2026-12-25.md`
(closure = counsel written opinion + conditions implemented, privacy
complete/excluded leak 0, Babbu + Sim sign-off) and repo/memory
Gate 0 records. Full list with evidence in the register JSON.

- **Met (2):** per-document register with identity/URL/hash/date/
  anchors/licence-basis/counsel/Gate 0 status; no bulk ingestion,
  CAPTCHA bypass, proprietary or Vaquill material.
- **Partial (2):** authenticity (3/11 official-primary at excerpt
  level, 6 pending, 2 candidate; Level A still 0); lawful small-fetch
  acquisition method recorded (channel not counsel-confirmed).
- **Unmet (8):** terms/reuse captures hashed per source; counsel
  opinion (G0-CNS-Q01–Q14); counsel conditions/attribution; privacy
  hold-out disposition; DPDP process; takedown propagation; Sim
  per-source review/evidence folders; Babbu + Sim Gate 0 sign-off.

2/12 is a checklist fraction, not Gate 0 progress toward closure:
the unmet items include every closure condition.

## Graph candidates (14)

Verified (official-text provenance, 2): Act 48 of 2001 amending
Registration Act ss.17(1A)/49 (w.e.f. 24-9-2001); Commercial Courts
Schedule amending CPC (commercial disputes only). Candidate (12):
Registration s.17(1A)→TPA s.53A cross-reference; s.49 proviso saving
(Specific Relief/collateral); BSA s.170 repeal + pending-proceedings
saving over IEA 1872; BSA s.63↔IEA s.65B transition
(`bare_act_verified=False` unchanged); RBD Amendment 2026→s.13(3)/(3A)
and S.O. 5081(E) commencement 1-10-2026; Art.141/227 and Punjab
Courts Act hierarchy anchors (text not captured); CPC s.148A(5)
90-day temporal rule; s.52(1)(q)(ii) reuse-basis candidate.

## Blockers / next steps

1. Retrieve and hash official bytes: CPC central PDF (incl. checking
   the claimed 2025 s.148A(2) change), BSA PDF ss.63/170, Constitution
   Arts.14/21/141 operative text, RBD consolidated s.13 and the two
   e-Gazette PDFs (Act 12 of 2026; S.O. 5081(E)), Punjab Courts Act
   current text + Punjab amendments to Registration Act/CPC.
2. Capture India Code / SCI / P&H HC / eCourts terms-reuse pages with
   hashes (G0-SRC-001–004) for Sim; silence recorded, not permission.
3. Counsel pack: s.52(1)(q) scope for indexing/RAG/embeddings/
   translation/AI summaries, attribution, takedown, DPDP/privacy.
4. Only after counsel + authenticity concordance may any entry move
   toward Level A; validator rejects the claim before then.
