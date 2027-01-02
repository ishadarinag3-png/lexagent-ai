# Gate 0 Sprint 04 Lane A — Official Terms Captures & Byte Hashes

Date 2027-01-02. Branch `feat/agentic-hybrid-graphrag-integration`
(head `4cf4d76`). Strict ₹0, `publication_allowed=false`,
**Gate 0 remains OPEN, Level A 0**. No merge/deploy/paid/schedule/
website change; protected/Codex files and original PR branches
untouched; `source_register.json` not edited (coordinator merges).
No commit/push by this lane.

Files: `data/gate0/sprint04_terms_captures.json` (6 captures),
`data/gate0/sprint04_byte_hashes.json` (12 entries: 3 captured,
9 blocked), `tests/test_gate0_sprint04_captures.py`.

Method: official sites only, via `browser.search`/`browser.open`
text fetch, plus single small `curl` fetches (≤5 MiB) to official
URLs found that way. No bulk scraping, no CAPTCHA bypass, no
assumed reuse. Downloaded bytes were held in `/tmp`, hashed, and
deleted — **no full texts committed**, only metadata, hashes and
short terms excerpts. Byte hashes below are SHA-256 of **actual
fetched bytes**, distinct from Sprint 03 excerpt hashes. A byte
hash proves what was fetched on the date; it is not Level A,
counsel approval, or reuse permission.

## Per-source outcome

| Source | Terms URL | Reuse position found | Byte hash |
|---|---|---|---|
| India Code | indiacode.gov.in/info/term-of-use (updated 2026-06-22) | **Restrictive**: personal, non-commercial access/download/print only; commercial modification/reproduction/distribution/republication prohibited without prior written permission; **automated access prohibited without express written permission** | Blocked — not fetched, per its own terms; `browser.open` returned only a consent line; terms text via search index |
| Gazette / eGazette | egazette.gov.in/Aboutus.aspx (no dedicated terms page found) | **Mixed/unclear**: Gazette parts "accessed free of cost… available in the public domain", yet Controller of Publications claims copyright and warns infringement is an offence; silent on commercial/indexing/RAG reuse | Blocked — curl HTTP 000, exit 52 empty reply, 0 bytes (About page and RBD PDF) |
| Supreme Court of India | scr.sci.gov.in …/footerlinks/cp | **Conditional**: no reproduction without due & prominent source acknowledgement; not misleading/derogatory; third-party copyright excluded (authorisation from courts concerned). Stricter NJDG wording: no reproduction whatsoever without SCI authorisation. Silent on commercial/bulk/embeddings | Blocked — `browser.open` failed, not retried; text via search index |
| Punjab & Haryana HC | new.phhc.gov.in/disclaimer | **Silent** on reuse of Court's own content (accuracy/liability/links only; cannot authorise linked-site copyright). Silence ≠ permission | Blocked — curl exit 52, 0 bytes (disclaimer and Chap.20 PDF) |
| Punjab Government | punjab.gov.in/copyrights/ | **Permission-required**: reproduce free of charge only after proper permission by mail, accurately, source prominently acknowledged; third-party excluded. No permission sought/granted here | Blocked — curl exit 52, 0 bytes; text via `browser.open` (crawl 2026-08-12, re-verify) |
| Legislative Department (supplementary, Constitution host) | legislative.gov.in/policies | **Silent** on reuse/copyright in Terms text; sitemap lists a Copyright Policy whose URL was not located (not guessed) | Captured — see below |

## Byte hashes captured (3)

| Entry | Document | Bytes | SHA-256 (actual bytes) |
|---|---|---|---|
| BH-001 | G0-DOC-005 Constitution of India, as on 10-9-2026, legislative.gov.in PDF (402 pp., title page verified; metadata title date differs, recorded) | 3,389,876 | `c2e0f5f7a670d362038190d6792a688a37c25b3918b62f924cb7fe7444ae2608` |
| BH-002 | Legislative Dept. policies page (HTML shell; terms text via browser) | 8,352 | `ad623e4e3f1277015e92a095da05e11989d66029c3e2395964c7b0ef4ac3f936` |
| BH-003 | legislative.gov.in/robots.txt (`Allow: /`) | 25 | `1cbdbc6504be7abe1267d01d7f565bfcfe5851ba3f6a3754d1d61c8f8a2c6aa3` |

## Blocked (9), exact evidence in JSON

- **RBD Amendment Gazette (G0-DOC-009)**: direct official PDF URL
  located — `egazette.gov.in/WriteReadData/2026/275249.pdf`
  (CG-DL-E-06082026-275249); search index reproduces the Gazette
  text (Part II–S.1, No. 27, 6 Aug 2026, s.13(3)/(3A)). Curl:
  HTTP 000, exit 52, 0 bytes. Identity now corroborated at
  search-index level; byte hash still owed via a permitted channel.
- **CPC s.148A (G0-DOC-001) & Registration Act (G0-DOC-002)**:
  not fetched — India Code terms prohibit automated access and
  limit downloads to personal non-commercial use. Byte hashes need
  prior written permission or a counsel-approved manual channel.
  Claimed 2025 s.148A(2) amendment remains **unverified**.
- P&H HC Chap.20 PDF, eGazette About, Punjab copyrights, PHHC
  disclaimer: curl exit 52 empty reply, 0 bytes each (hosts appear
  to refuse this egress; no bypass attempted).
- India Code terms, SCI copyright policy: as table above.

## Effect on Gate 0 criteria

Criterion G0-CRIT-03 (terms/reuse captures hashed per source):
terms text now captured for all five required sources (+1
supplementary), but only 1 of 6 terms pages is byte-hashed; the
rest are blocked with evidence. Coordinator to decide whether
this moves the criterion to partial — this lane does not change
the 2/12 count, Gate 0 stays **OPEN**, Level A **0**,
`publication_allowed=false`. Every reuse position above is
pending counsel (G0-CNS-Q01/Q02/Q07); no permission asserted.
Key new counsel inputs: India Code written-permission requirement
for commercial + automated access; Punjab mail-permission route;
SCI acknowledgement condition vs NJDG stricter wording; eGazette
"public domain" vs copyright claim.

Next steps: (1) counsel opinion on terms vs s.52(1)(q)/(r);
(2) written-permission requests (India Code, Punjab) if counsel
advises; (3) byte-hash RBD Gazette + India Code PDFs via
permitted/manual channel; (4) locate Legislative Dept. Copyright
Policy and main sci.gov.in policy URLs; (5) Sim review.
