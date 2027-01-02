# DPDP Compliance Checklist & Procedure — Draft for Counsel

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

## Framework recorded Sprint 05 (verify before relying)

Digital Personal Data Protection Act 2023 (22 of 2023); DPDP Rules 2025
notified November 2025 with phased commencement published by MeitY
(Board first; consent-manager and data-fiduciary duties phased later).
Counsel must confirm, at design-freeze and again at launch, which
provisions/Rules are in force, any corrigenda, and whether the product
is a data fiduciary, processor, or both for each data flow. Design to
the stricter standard meanwhile. Gate 0 G0-CRIT-07/08 remain unmet
until privacy screening/disposition and this pack are counsel-approved
and implemented; a checklist alone does not close them.

## Checklist (owner / evidence / status — all open)

- [ ] **Roles map:** fiduciary/processor per flow (accounts, queries,
  uploads, judgment personal data, analytics, support). Owner
  `[OWNER]`; evidence `[DATA_FLOW_MAP]`.
- [ ] **Inventory & minimisation:** categories, source, purpose, basis,
  retention per category; no collection beyond necessity. Evidence
  `[RECORD_OF_PROCESSING]`.
- [ ] **Judgment personal-data rules:** exclusion/redaction for sealed,
  anonymised, prohibited, minor, sexual-offence-victim, and other
  counsel-specified matters; privacy hold-out disposition with leak-0
  evidence at a named head (G0-CRIT-07). Evidence `[SCREENING_REPORT]`.
- [ ] **Notice:** itemised, plain-language, standalone notice (data,
  purpose, rights, Board complaint route) in English + Punjabi/Hindi
  launch scope. Evidence `[NOTICE_TEXT_VERSION]`.
- [ ] **Consent:** free/specific/informed/unconditional/unambiguous,
  clear affirmative action, no pre-ticked boxes, withdrawal as easy as
  giving, proof retained. Consent-manager integration if/when required:
  `[DECISION]`.
- [ ] **Legitimate uses:** each non-consent basis identified per purpose
  with counsel sign-off; no blanket "research" assumption.
- [ ] **Children / guardians:** age assurance and verifiable parental
  consent design, no tracking/targeted advertising to children as
  required. Evidence `[DESIGN]`.
- [ ] **Rights handling:** access/correction/erasure/withdrawal/
  grievance/nomination SOP, identity verification, timelines, refusal
  grounds, Board escalation wording. Evidence `[SOP]`.
- [ ] **Security safeguards:** encryption, masking/tokenisation where
  apt, access control/least privilege, logging/monitoring, backups,
  processor contract clauses, vulnerability/patch process. Evidence
  `[SECURITY_EVIDENCE]`.
- [ ] **Breach procedure:** detection, containment, Board + affected
  principal intimation in prescribed form/timeline (confirm current
  Rule), 72-hour-type detailed-report readiness if applicable, CERT-In
  coordination if applicable, post-incident review. Evidence
  `[BREACH_PLAYBOOK_AND_DRILL]`.
- [ ] **Retention & erasure:** schedule per category, purpose-served
  erasure, backup expiry, legal-hold exceptions, deletion propagation
  to indexes/embeddings/caches. Evidence `[RETENTION_SCHEDULE]`.
- [ ] **Processors & transfers:** contracts, sub-processor list, AI
  provider training/data-use terms, hosting locations, cross-border
  basis and restricted-country check. Evidence `[PROCESSOR_REGISTER]`.
- [ ] **Significant data fiduciary:** assess notification risk and
  added duties (DPO, audit, DPIA-type assessment) with counsel.
- [ ] **Grievance officer:** named, India-resident if required, published
  contact, acknowledgement/resolution timelines aligned with IT Rules
  duties if intermediary status applies. Evidence `[APPOINTMENT]`.
- [ ] **Training & audit:** staff/agent handling rules, access reviews,
  annual/launch audit, register updates. Evidence `[AUDIT_LOG]`.

## Procedure (draft)

1. **Before collection:** confirm purpose/basis/notice version; collect
   minimum; record consent proof or legitimate-use ground.
2. **During processing:** least-privilege access; log access/exports;
   no secondary use (including model training) without fresh basis.
3. **Rights request:** acknowledge `[TIMELINE]`, verify identity,
   search systems including indexes/backups, act or give lawful refusal
   reasons, record outcome, inform about Board escalation.
4. **Breach:** contain, preserve evidence, assess affected principals,
   intimate Board/principals as prescribed, remediate, review.
5. **Erasure/takedown overlap:** where erasure concerns legal-source
   material, run `09-takedown-correction-procedure.md` in parallel;
   preservation only where law/order requires, access-restricted.
6. **Change control:** new purpose/processor/country/feature needs
   privacy review and, where required, fresh notice/consent before use.

Counsel decision: __________ · Babbu approval: __________ · Date: ______
