# Takedown & Correction Procedure — Draft for Counsel

> **DRAFT — DO NOT SEND — FOR COUNSEL REVIEW ONLY**
> Sprint 05 Lane C · Date prepared: 2027-01-02 · Strict ₹0
> **Gate 0 remains OPEN (2/12 met, 3 partial, 7 unmet) · Level A 0 ·
> `publication_allowed=false`**
> This document is not legal advice. No permission is asserted, and
> none has been sought or obtained by preparing this draft. Nothing
> in this pack authorises ingestion, publication, commercial use, or
> automated access. Counsel (and Babbu/Sim where stated) must approve
> any final text and any decision to send, file, publish, or rely on it.


## Sender placeholders — complete before any counsel-approved sending

- Full legal name: `[BABBU_FULL_LEGAL_NAME]`
- Capacity / enrolment (if counsel advises stating it): `[BABBU_CAPACITY_AND_ENROLMENT_DETAILS]`
- Organisation / project legal form (sole proprietor, firm, company, other — counsel to confirm): `[ORGANISATION_LEGAL_NAME_AND_FORM]`
- Postal address: `[BABBU_POSTAL_ADDRESS]`
- Email: `[BABBU_EMAIL]` · Phone: `[BABBU_PHONE]`
- Proposed product / service name: `[PRODUCT_NAME]`
- Proposed domain(s) / app name(s): `[PRODUCT_DOMAIN_OR_APP]`
- Date of letter: `[DATE]` · Reference: `[REFERENCE_NUMBER]`

## Scope and status

Draft procedure for Gate 0 G0-CRIT-10 / counsel Q11. Not implemented,
not published, and no contact channel is live under this draft.
`publication_allowed=false` until Gate 0 closes. Counsel must align
service levels with the IT Act/Rules and DPDP duties actually in force
at launch (Sprint 05 secondary sources report shortened 2026 timelines;
verify the consolidated MeitY text — the stricter lawful deadline
prevails over this draft).

## Intake channels (placeholders)

- Rights-holder / authority notice: `[TAKEDOWN_EMAIL_AND_FORM]`
- Court / government order: `[LEGAL_ORDERS_CHANNEL]`
- Personal-data / privacy request: `[PRIVACY_CHANNEL]` (see DPDP pack)
- Error/correction report: `[CORRECTIONS_CHANNEL]`
- Grievance officer: `[GRIEVANCE_OFFICER_NAME_AND_CONTACT]`

A valid notice should identify: claimant and authority to act, work/
material and official source, exact URL/chunk/document ID in the
product, ground (copyright, court prohibition, privacy, inaccuracy,
other law), and contact for reply. Incomplete notices get a request
for particulars; manifestly urgent court/prohibition/privacy matters
are disabled first and particulars sought in parallel.

## Roles

- **Intake owner** `[ROLE]`: log, acknowledge, triage, clock-start.
- **Decision owner** `[ROLE — Babbu/counsel as specified]`: grant,
  refuse, or condition; only this role may order restoration.
- **Technical owner** `[ROLE]`: disable/propagate/verify across systems.
- **Counsel** `[NAME_PLACEHOLDER]`: court orders, disputed rights,
  restoration, authority correspondence. Sim review where Gate 0
  requires it: `[SIM_REVIEW_STEP]`.

## Draft service levels (counsel to confirm / shorten if law requires)

| Trigger | Acknowledge | Interim disable | Decide / complete |
|---|---|---|---|
| Court order / authorised govt intimation | 2 hours | Within lawful deadline; draft target 3 hours | Per order |
| Prohibited-publication / sealed / minor / intimate-image complaint | 2 hours | Draft target 2–24 hours by severity | 7 days |
| Rights-holder copyright notice (specific) | 24 hours | 72 hours if prima facie specific | 7 days |
| Privacy / DPDP erasure request | 24 hours | Restrict processing pending decision where apt | Per DPDP timeline counsel confirms |
| Accuracy / amendment-currency correction | 24 hours | Flag as disputed immediately | Correct/withdraw in 7 days |

Clocks run from receipt at a published channel, in IST, including
weekends for court/urgent rows: `[ON_CALL_ROTA]`. Missing a lawful
deadline is an incident: escalate to Babbu/counsel same day.

## Propagation checklist (every disable/correction)

- [ ] Public pages, search results, RAG answers, exports, APIs, apps
- [ ] Source store, chunks, full-text index, vector/embeddings index,
  graph edges, caches/CDN, sitemaps, recommendations
- [ ] Backups: tombstone now, purge on backup rotation within
  `[BACKUP_PURGE_DAYS]`; restore procedure must re-apply tombstones
- [ ] Derived summaries/translations/headnotes of removed material
- [ ] Register update: source ID, ground, dates, decision, evidence;
  `publication_allowed` stays false for removed material
- [ ] Verification: re-query by title/ID/phrase; record zero-result
  evidence; second-person check for court/privacy matters

## Preservation, counter-notice, restoration

Preserve removed material and records only where law, court order, or
counsel requires (draft: access-restricted legal hold,
`[PRESERVATION_PERIOD — counsel to confirm, incl. IT Rules record
duties]`), never for continued public use. Affected uploader/source
contributor, if any, gets notice and a counter-notice route
`[COUNTER_NOTICE_PROCESS]` unless law/order prohibits notice.
Restoration only on written decision-owner + counsel approval after
the ground is resolved (permission produced, order vacated, error
corrected), with register update and re-verification.

## Audit

Append-only log per notice: received/acknowledged/disabled/decided/
propagated/verified timestamps, actors, material IDs, ground, outcome,
correspondence references. Monthly review `[REVIEW_OWNER]`, metrics
(counts by ground, median times, misses), and Gate 0 evidence export.
No log entry may assert a permission that was not produced in writing.
