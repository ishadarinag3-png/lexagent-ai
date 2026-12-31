# December 2026 judgment mission — operational evidence and remaining gates

Live mission `run_0321f68f23a2` read back on 31 December 2026 (IST): 7 of 10 tasks completed, 3 failed. Four actual SCI PDFs staged, all passed local integrity and SHA-256; none is fully authenticated or published. PHHC reachability, website monitoring, cybersecurity tasks failed. No paid services authorized.

| Citation | Decision date | SHA-256 as served | Official source |
|---|---|---|---|
| 2026 INSC 1416 | 2026-12-18 | 6c7c5b8ce778a3724515eda7cdd6993c79b82aacdf5acada09d663cc928686b0 | https://www.sci.gov.in/sci-get-pdf/?diary_no=174272025&type=j&order_date=2026-12-18&from=latest_judgements_order |
| 2026 INSC 1404 | 2026-12-18 | 17038a14e3c4395298cf79f0f34ed69d2d4802be8049faf88bec6b87268a89a9 | https://api.sci.gov.in/supremecourt/2026/13142/13142_2026_3_1501_77292_Judgement_18-Dec-2026.pdf |
| 2026 INSC 1409 | 2026-12-18 | 89046469739c880eab4ab8ff20fe57c4711407de40273a44280e52023f6f04f6 | https://api.sci.gov.in/supremecourt/2024/37492/37492_2024_7_1501_77296_Judgement_18-Dec-2026.pdf |
| 2026 INSC 1408 | 2026-12-18 | ebe277a03d18d9dd396f47646e2882aa716e148c53799bd7e3b1b475567a7ef9 | https://api.sci.gov.in/supremecourt/2026/31301/31301_2026_5_1502_77294_Judgement_18-Dec-2026.pdf |

The live hashes are for the viewer-served payloads; **not** hashes of the independently located direct API URLs. The linked official judge/citation metadata was independently corroborated by public court search. It is not a substitute for matching PDFs, signer authorization, revocation, or legal review. Four as-served signatures failed on malformed byte range; three leading-whitespace diagnostic variants verified with SHA-1 warning, and one failed certificate-validity check. No promotion or publication is warranted.

## This bounded patch

- Explicit current-month instruction is scoped to IST month before listing cap, and verifier query follows that month.
- Public latest listing is honestly labelled incomplete and bounded, not a complete month archive.
- Counts distinguish PDF integrity from authenticity and publication; local check is not legal verification.
- Existing permissions and lifecycle gates are unchanged.

## Release acceptance gates (not implemented by this patch)

1. Official full-month discovery for SCI and PHHC, pagination/coverage ledger, court controls respected, deduplication.
2. Independent canonical PDF re-fetch and evidence comparison, preserving as-served bytes and hashes; approved signature/authorization and revocation policy. Never promote unresolved items.
3. Independent legal review and exact citation / paragraph references; privacy, publication restrictions and judicial directions.
4. Owner-approved scoped V5 publishing workflow that writes only verified eligible records via isolated PR, run tests, deploy and verify live source link + citation. Civil Academy requires separate target authorization; do not cross-wire.
5. Free-tier authority, durable worker permissions, target repo access, and real operational readback. Do not claim autonomous publication before actual live site readback.

This branch does not implement full-month archive ingestion, full authenticity approval, or production publication. No live deploy performed.
