# Lawful Alternatives & Statutory Reuse Research Note — For Counsel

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

## Purpose and limits

Research note only, to frame counsel questions Q01–Q14
(`docs/review-packages/COUNSEL-GATE0-PACKAGE-SPRINT04.md`). It does not
decide any question. Website terms and statute must both be considered:
a statutory exception, if counsel finds one applies, does not by itself
override a portal's access terms, and portal permission does not by
itself settle third-party rights. Until counsel advises in writing,
Gate 0 stays OPEN and `publication_allowed=false`.

## Copyright Act 1957 — provisions counsel is asked to rule on

- **s.52(1)(q)(i)** — reproduction/publication of matter published in
  any Official Gazette **except an Act of a Legislature**. Candidate
  basis for notifications/commencement orders (e.g. S.O. 5081(E)).
  Open: does it cover storage, chunking, embeddings, RAG display, and
  commercial use, or only reproduction/publication as such? Boundary
  with Gazette-published Acts (G0-DOC-009)?
- **s.52(1)(q)(ii)** — reproduction/publication of an Act of a
  Legislature **only together with commentary or other original
  matter**. Open: what original matter suffices in a search/RAG
  product (commentary per Act/section? headnotes? interface?);
  bare-text display, embeddings, and paid use?
- **s.52(1)(q)(iii)** — qualifying government committee/commission
  reports laid before the Legislature, unless reproduction is
  prohibited by Government. Relevance to law-commission / committee
  material only; prohibition check required per report.
- **s.52(1)(q)(iv)** — reproduction/publication of any judgment/order
  of a court, tribunal, or other judicial authority, **unless
  prohibited** by that authority. Open: headnotes/editorial additions
  are not the judgment; sealed/anonymised/prohibited matters excluded;
  bulk/indexing/commercial display; court website terms (SCI
  acknowledgement condition, NJDG stricter wording, P&H HC silence).
- **s.52(1)(r)** — Indian-language translation of an Act and rules/
  orders under it, only if (i) no Government translation in that
  language has been produced/published, or (ii) a Government translation
  is not available for sale to the public; **and** the translation must
  carry a prominent statement that it has not been authorised or
  accepted as authentic by Government. Open per Act/language: existence
  and sale-availability of Government Punjabi/Hindi translations must be
  evidenced, not assumed; AI-assisted translation status; judgments are
  not within the clause as worded — counsel to confirm.
- **s.52(1)(a)** — fair dealing (not a computer programme) for private/
  personal use including research, criticism/review, reporting current
  events; storing in electronic medium for those purposes. Open:
  private research vs public/commercial product; amount taken;
  systematic corpus building is not to be assumed fair dealing.
- **s.52(1)(d)** — reproduction for judicial proceedings / reports of
  judicial proceedings, with acknowledgement condition (proviso).
  Narrow, proceeding-linked; not a corpus basis unless counsel advises.
- **Other s.52 clauses** (education, library, accessible formats,
  transient/incidental storage for technical processes, etc.): counsel
  to advise whether any clause genuinely fits a commercial LegalTech
  corpus. Do not stretch classroom/library/disability exceptions to a
  paid product. Accessible-format duties are addressed in the DPDP/
  product checklist as a design question, not as a reuse licence.
- **Ownership/term:** "Government work" (s.2(k): made/published by or
  under direction/control of Government/department, Legislature, or
  court/tribunal/judicial authority); Government first owner absent
  contrary agreement (s.17(d)); term for Government works where
  Government is first owner (s.28: 60 years from the calendar year
  after first publication). Open: which register entries are Government
  works, who the owner is per publisher, and whether any licence/
  waiver/open-data policy applies. Expiry must be proved per work;
  recent Acts/judgments are plainly within term if copyright subsists.
- **Compilation / publisher-added matter:** arrangement, consolidated
  text, amendment notes, headnotes, footnotes, metadata, and database
  structure may carry separate rights (cf. originality in edited
  judgments — counsel to advise on current authority). Mitigation to
  price into design: strip publisher-added matter, independently create
  metadata/headnotes, keep provenance per chunk. No proprietary
  database content may be used to fill gaps.

Statutory wording above is paraphrased for issue-spotting from the
Sprint 04 register (G0-DOC-007, wording secondary-corroborated) and
Sprint 05 search-index corroboration; counsel must verify against the
official India Code / Copyright Office text before relying on it. See
`10-sources-and-verification-log.md`.

## IT Act / intermediary considerations — labelled for counsel

- If the future product hosts user content (uploads, comments, shared
  notes), counsel must advise whether it is an "intermediary"
  (IT Act 2000 s.2(1)(w)), what s.79 safe-harbour conditions and the
  IT (Intermediary Guidelines and Digital Media Ethics Code) Rules 2021
  (as amended) require: published terms/privacy policy, grievance
  officer, acknowledgement/resolution timelines, removal on court order
  / authorised government intimation, record preservation, and
  assistance to lawful authorities. Sprint 05 secondary sources report
  materially shortened timelines from 2026 amendments; **verify the
  current consolidated MeitY text** — do not hard-code timelines from
  this note. See `09-takedown-correction-procedure.md`.
- Safe harbour, if available, concerns third-party content; it does not
  license the operator's own corpus. Copyright takedown by a
  rights-holder and court/government orders need distinct workflows.
- Also for counsel: CERT-In incident-reporting directions, s.69A
  blocking orders, electronic-evidence/record rules for logs, and
  advocate professional-conduct / advertising limits on a commercial
  product operated by a practising advocate (Q14).

## DPDP considerations — labelled for counsel

See `07-privacy-policy-draft.md` and
`08-dpdp-compliance-checklist-and-procedure.md`. Headline issues:
data-fiduciary vs processor roles; personal data inside judgments
(names, addresses, identifiers) vs user account/query data; consent vs
legitimate uses; notice in English/Eighth Schedule languages (Punjabi
included); children's data; security safeguards; breach intimation to
the Data Protection Board and affected principals; retention/erasure;
rights handling; cross-border transfer; research/archiving exemptions
must not be assumed. DPDP Rules 2025 were notified in November 2025
with phased commencement (MeitY); counsel must confirm which duties
are in force at launch and design to the stricter standard meanwhile.

## Lawful alternatives if permission is refused or conditioned

1. **Link-out model:** store only metadata, citations, and original
   commentary; link users to the official source for full text.
   Embeddings over metadata/commentary only. (Still needs counsel
   clearance for metadata/headnote reuse and deep-linking terms.)
2. **Commentary-first model:** original section-wise commentary with
   short, counsel-cleared quotations, structured to meet s.52(1)(q)(ii)
   if counsel advises it applies; no bare-Act corpus.
3. **Licensed / permitted channel:** written permission, standard
   licence, API/dataset access, or purchase of authorised publications
   on Babbu-approved terms (₹0 until he approves spend). Government
   Open Data License – India (GODL) covers datasets published under
   NDSAP/OGD Platform — it does **not** automatically cover India Code,
   Gazette, or court websites; only use GODL where the specific dataset
   is published under it, with attribution.
4. **User-supplied documents:** users upload their own documents for
   private verification; operator does not build a public corpus from
   uploads without rights clearance and DPDP basis.
5. **Public-domain / expired-term subset:** only works proved per-item
   to be out of copyright or expressly open-licensed, with evidence in
   the register. "Available free of cost" and "public domain" access
   wording on a portal is not proof for a specific work.
6. **Manual, small-scale research use:** continue Sprint 03/04 method
   (small official fetches, metadata + short excerpts, provenance) for
   internal verification only, within portal terms and counsel limits;
   no bulk ingestion, no automated access where prohibited.
7. **Original educational material:** Academy commentary, specimens,
   and practice material created originally (with language sign-off),
   citing official sources without reproducing protected compilations.

Each alternative still requires counsel sign-off, attribution wording
(Q10), takedown readiness (Q11), privacy disposition (Q12), and
Babbu + Sim Gate 0 sign-off (Q14) before publication.
