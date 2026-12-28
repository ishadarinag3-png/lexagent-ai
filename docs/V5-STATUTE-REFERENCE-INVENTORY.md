# V5 textual statute reference inventory — 28 December 2026

Pinned CLPA V5 PR #5 head: `bec8e407243366a66cf02c0ceff09d318a46fb27`. Four GitHub files were retrieved at that exact revision and their raw bytes checked against their Git blob identifiers. This is a **textual mention inventory only**, not a full corpus, legal coverage or authentication audit. No existing material was edited.

- `components/home/StatuteTransitionSection.tsx` (SHA-256 `3d37fc64e6c44e9d206f76276956da28f6224e770c3e9b041771a15e2a0342f9`): BNS 0, BNSS 1, BSA 0 distinct candidate references.
- `lib/legal-data.ts` (SHA-256 `f91984bcadfac14af72ea46c091fdf5e22f1d290b7a842e8879fb5e29f655565`): BNS 1, BNSS 22, BSA 4 distinct candidate references.
- `lib/practice-lab/special-statutes-guides.ts` (SHA-256 `188560fbd06dda1b5aaac2d646bd7e7747b8a1bd3811be7c05ba524692d2f9d8`): BNS 7, BNSS 18, BSA 2 distinct candidate references.
- `lib/practice-lab/special-statutes.ts` (SHA-256 `d79bd75b1c8041b28b2fca9f576646caa6c497d11e887e463c3243a3488b9914`): BNS 0, BNSS 0, BSA 1 distinct candidate references.

Unique candidates across those four files: BNS 7, BNSS 33, BSA 4. Unmatched sections are **not** established gaps; the rest of V5, external corpus, section text, amendments, applicability, and historical versions remain unverified.

The offline CLI reads only approved paths that match pinned Git blobs. It intentionally never runs Git status or filters; local remote identity is not a proof of GitHub provenance. No network or publishing performed. Production legal publication remains gated.

