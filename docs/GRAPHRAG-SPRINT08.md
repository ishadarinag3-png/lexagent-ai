# Sprint 08 Lane C — GraphRAG destination documents

Strict ₹0, no commit/push/merge/deploy/paid/live API,
`publication_allowed=false`, Gate 0 **OPEN**, Level A **0**, human
validation **0/156**. India Code was **not fetched** (automated access
prohibited by its terms). Treatment is never inferred from citation
alone; verified treatment edges remain **0**. Relation families
(citation / amendment / hierarchy / structural / saving / temporal)
stay distinct; a graph neighbour is retrieval expansion only.

## 1. Destination documents obtained: 10 (corpus 22 → 32 v-next)

All in `data/graph_sprint08/destination_corpus.jsonl`, manifest with
URLs/dates/hashes/terms in `corpus_manifest_vnext.json`
(destination file sha256 `3cead3fd…795ad3`). Retrieval date
2027-01-02 for every doc; counsel/Gate0 review pending for every
source; silence in a source's terms is recorded as *not permission*.

| Doc | Source (official) | Capture | Text sha256[:12] |
|---|---|---|---|
| `dest_const_art141` | Legislative Dept Constitution ed. as on 10-9-2026 | single curl, byte sha256 `c2e0f5f7…2608` = Sprint04 BH-001, 3,389,876 B | `722f12518595` |
| `dest_const_art227_1` | same | same fetch | `893ca3c81ce6` |
| `dest_const_art227_4` | same | same fetch | `6874815914cf` |
| `dest_phhc_art227` | P&H HC jurisdiction page | page text (crawled 2026-12-15), verbatim incl. page wording; no byte hash | `236f6aa0a8f7` |
| `dest_phhc_subordinate_civil` | P&H HC jurisdiction page | statement about Punjab Courts Act, **not** Act text | `f24aad641520` |
| `dest_rbd_amdt12_s2` | e-Gazette Act 12/2026, CG-DL-E-06082026-275249 | official PDF page text; curl byte fetch blocked (HTTP 000, exit 52) — no byte hash claimed | `f1e6fd651456` |
| `dest_rbd_13_3_2026` | same Gazette | substituted s.13(3)+Explanation (marginal note omitted, labelled) | `5cab8293a630` |
| `dest_rbd_13_3a_2026` | same Gazette | substituted s.13(3A) | `f06a74dc6c51` |
| `dest_cpc_26_2_proviso_commercial` | Gate0 register G0-DOC-010 excerpt | exact substring, sha re-verified; **no new India Code fetch** | `00fb156d79f7` |
| `dest_cpc_35_commercial` | Gate0 register G0-DOC-010 excerpt | exact substring; register ellipses retained — full s.35 **not** obtained | `30f35c437525` |

Near-duplicate overlap is by design and labelled: CPC quoted text
sits inside the Schedule docs, the P&H HC Art.227 statement overlaps
Art.227(1), the RBD amendment instruction overlaps the substituted
text. Ranking effects are measured below, not hidden.

## 2. Blocked / not obtained: 8 entries (recorded, not fabricated)

- **SRA 1963 Ch.II** (edge 002), **IEA s.65B** (006/004/005): no
  official Gazette/Legislative text located; India Code automated
  fetch prohibited; secondary text not used as authentic corpus.
- **BNSS s.14(1)** (015): MHA/NCRB index gives the heading only;
  official Gazette URL not returned by search and not guessed.
  The RBD Explanation cross-reference to it *was* obtained.
- **CPC Order VI Rule 15A, Order XXI, s.35A, First Schedule, s.26
  main text** (018/020/009): only the quoted proviso / abridged
  s.35(1) exist in the register.
- **Punjab Courts Act 1918 consolidated text** (012/039/040):
  Punjab reproduction requires prior permission by mail, none
  sought/granted; P&H HC statement obtained instead, labelled.
- **Act 48 of 2001 ss.3/6** (003/038): official e-Gazette PDF
  located and identity read, but crawler OCR is degraded
  (“(IA)”, “followins”) and byte fetch blocked exit 52 —
  OCR-degraded text not added as authentic corpus.
- **Art.141 / Art.227(4) target concepts** (010/016): endpoint text
  obtained, target is a concept with no separate provision doc, so
  no pair (and no SCI judgment excerpt added — that would risk
  treatment-from-citation).

## 3. Graph: edges 40 → 42, verified pairs 6 → 13

Before (Sprint07): 40 edges, verified 21 / candidate 19, verified
retrieval pairs 6, verified edges with a corpus pair 6/21, verified
endpoint docs 7/22. (Sprint06 diagnosis was 14/17 verified edges
without a destination doc.)

New verified edges (2, structural only, primary evidence):
041 RBD s.13(3)↔s.13(3A) same-section sibling (Gazette Act 12/2026
s.2); 042 Art.227(1)↔Art.227(4) same-article sibling (official
Constitution edition). No other relation was asserted — in
particular no Art.141↔Art.227 edge (arrangement alone does not
support it) and no treatment edge.

New verified pairs for carried edges, using destination docs:
007 amendment RBD Amdt s.2 → s.13(3) and → s.13(3A) (2 pairs, 1
edge); 011 hierarchy Art.227(1) → P&H HC superintendence statement;
019 amendment Schedule para 2 → CPC s.35 (commercial only);
024 amendment Schedule para 1 → CPC s.26(2) proviso (commercial
only). Candidate pair added for 012 (1928 notification → current
jurisdiction statement) as labelled sensitivity only — weak mapping,
never verified.

After: **42 edges, verified 23 / candidate 19, treatment 0**;
verified pairs **13**, verified edges with pair **12/23**, verified
endpoint docs **15/32**, candidate pairs 7. Verified edges still
without a pair (11): 002, 003, 006, 009, 010, 012, 013, 015, 016,
018, 038 — several now have one endpoint obtained (010, 015, 016,
018, 009 partial) but the other endpoint/concept is blocked above.

## 4. Measurement: frozen Sprint06 benchmark on corpus v-next

Protocol unchanged: Sprint06 dev 36 / eval 156 queries and gold
frozen and hash-verified, destination docs are non-gold additions;
fusion/traversal tuned on dev only (chosen decay_scale 1.05,
hop_boost true; dev grid spread only 0.9394–0.9425, weakly
determined), eval measured once. Results:
`data/graph_sprint08/results_sprint08.json`.

| Path (corpus v-next, 32 docs) | R@1 | R@5 | R@10 | MRR | nDCG@10 |
|---|---:|---:|---:|---:|---:|
| Hybrid | 0.7727 | 0.9811 | 0.9848 | 0.9299 | 0.9378 |
| Hybrid+Graph verified | 0.7727 | 0.9811 | 0.9848 | 0.9242 | 0.9365 |
| Hybrid+Graph candidate sensitivity | 0.7727 | 0.9848 | 0.9848 | 0.9207 | 0.9341 |

**Graph delta (verified, within v-next): R@1/R@5/R@10 0.0,
MRR −0.0057, nDCG@10 −0.0013.** Honest and negative overall:
multi-hop nDCG improves 0.9669 → 0.9875, but difficult-terminology
(0.8814 → 0.8705) and paraphrase (0.8606 → 0.8497) nDCG fall —
destination neighbours (notably CPC/RBD near-duplicates) are boosted
above gold on non-hop queries, and the dev-chosen decay 1.05
amplifies it. No re-tuning on eval was done.

Corpus-growth effect, reported separately and **not** a graph delta:
Hybrid on v-next vs Sprint07 Hybrid on 22 docs is R@1 −0.0455,
MRR −0.0254, nDCG@10 −0.0196 (R@5/R@10 unchanged) — the 10 non-gold
destination docs outrank gold at rank 1 on some queries. Adding
destination docs without gold/queries for them cannot raise recall
on this frozen benchmark; it mainly tests distractor robustness.

Caveat: frozen abstention gold for Art.141/RBD topics is now stale
on v-next (text present); those queries have empty relevance, are
excluded from answerable metrics, and were not relabelled.

## 5. Files (Lane C owned only)

- `lexagent/graph_sprint08.py` — integrity validation, corpus
  v-next loader (frozen-hash assert), dev-tune + single measurement.
- `data/graph_sprint08/destination_corpus.jsonl` — 10 destination
  docs with provenance/hashes/terms.
- `data/graph_sprint08/corpus_manifest_vnext.json` — v-next manifest.
- `data/graph_sprint08/graph_sprint08.json` — counts, 2 new edges,
  20 pairs, obtained/blocked register.
- `data/graph_sprint08/results_sprint08.json` — measured results.
- `tests/test_sprint08_graph.py` — 9 tests (counts, provenance,
  exact-substring CPC, frozen corpus, no-treatment-from-citation,
  candidate discipline, blocked-not-fabricated).
- `docs/GRAPHRAG-SPRINT08.md` — this report.

Run (proxy-cleared):
`env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY .venv/bin/python -m lexagent.graph_sprint08 --measure`
and `.venv/bin/pytest tests/test_sprint08_graph.py -q`.

## Blockers / next

Gate 0 OPEN, Level A 0, `publication_allowed=false`. Destination
docs only pay off with (a) gold queries whose answers are the
destination provisions, (b) the blocked endpoints (SRA Ch.II, IEA
65B, BNSS 14(1), CPC Orders, Punjab Courts consolidated text) via
manual official capture within terms / Punjab permission / counsel,
and (c) fusion that does not boost neighbours on non-hop intent —
to be tuned on a dev set containing destination-answer queries,
never on this eval. Human validation 0/156. No commit/push.
