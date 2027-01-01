# Controlled legal activation — 1 January 2027 IST

## Scope and operational distinction

Draft only, stacked on the existing legal-engine sprint. No edits to Academy
repositories, security/config/Firestore rules, or production services. No merging,
billing, deployment, credential changes or unrelated schedule reactivation.
No private manuscripts, claim texts, source hashes, local DB or owner details
are included in this public LexAgent repository.

The last main-branch scheduled Chief run (52762872355) failed at runtime install:
requirements.txt was missing in that checkout. Main now contains the lock file.
The current main Chief workflow is manual-only; daily discovery, health and weekly
workflows were manually disabled. The proposed workflow repairs explicitly check
the lock file, install with the selected interpreter and run pip check; the Chief
workflow now blocks before inference unless verified key/project/billing checks
succeed. No live workflow dispatch is claimed. The existing daily court workflow
is proposed to run without the Gemini secret or live DB ingestion. It remains
disabled on main until reviewed and separately activated.

## Actual isolated work

A fresh owner-private SQLite store, separate from every Criminal or production
database, processed the pinned seven-chapter Civil pilot from the private Academy's
current main snapshot. LexVerify's blob validation and extraction located 1,068
structural text units, including 22 with source observations. LexAgent's existing
coordinated verification bridge actually processed those 22; 110 persisted agent
handoffs and 22 audited events. All 22 abstained because there were no independently
authenticated primary-source bytes in this isolated corpus. There were no live
model calls, no human legal approval, and no publication. Re-running the same
snapshot and evidence skipped completed items. Source observations remain distinct
from verified RAG evidence, and interrupted tasks are held rather than repeated.
The result is work performed, not certification of legal accuracy.

Both direct court discovery requests were blocked by DNS resolution. No CAPTCHA,
TLS, or network controls were bypassed. Web search independently recovered the
following official-source leads, not downloaded/authenticated binary records:

| Judgment | Date | Pinpoint | Draft relevance |
|---|---|---|---|
| Pratap Singh v. Ramratan and Others, 2026 INSC 1360 | 15 Dec 2026 | para 8/p. 6 | Explain in the review of Chapter 90 that subsequent events outside the plaint are not a Rule 11 basis unless brought into the plaint by amendment. |
| Delhi International Airport Ltd. & Ors. v. Onkar Infotech Pvt. Ltd. & Anr., 2026 INSC 1374 | 16 Dec 2026 | pp. 45–46, operative directions (iv)–(v) | Distinguish a pure legal threshold jurisdiction issue from a mixed question requiring evidence; avoid treating all jurisdiction objections as immediate rejection. |

Official links:
- https://api.sci.gov.in/supremecourt/2026/43003/43003_2026_14_1501_77207_Judgement_15-Dec-2026.pdf#page=6
- https://api.sci.gov.in/supremecourt/2025/50855/50855_2025_11_1502_77235_Judgement_16-Dec-2026.pdf#page=46

No January 2027 result was established by the narrowly targeted search on January 1.
No later-treatment clearance, PDF binary hash, or automatic legal verification is claimed.

## Local worker setup (not installed by this change)

Use separate, reviewed checkouts for LexAgent and the private LexVerify engine.
Use an existing private export of the seven Academy files named chapter-N.html.
The LexVerify manifest must match each Git blob SHA; do not put Academy files into
this public repository. Install the existing reviewed Python requirements in the
LexAgent checkout's .venv; the LexVerify package is imported from its checkout
through PYTHONPATH. Its deterministic extraction, review and public source capture
do not require Gemini. Install no model or paid services.

Create an owner-only configuration directory and write civil-review.env with
absolute paths (replace examples with real paths):

```sh
mkdir -p ~/.config/lexagent ~/.config/systemd/user
chmod 700 ~/.config/lexagent
```

```ini
LEXAGENT_SOURCE=/home/you/lexagent-review
LEXVERIFY_SOURCE=/home/you/lexverify-review
LEXVERIFY_INPUT=/home/you/private-pinned-academy-input
LEXVERIFY_STATE=/home/you/.local/state/lexagent-civil-review
```

Set chmod 600 on the env file. Use a NEW state directory or a previously created
worker-scoped directory with mode 0700. Never point it at production data.
Run the script manually with those variables loaded first; inspect latest-report.json.
The optional `--discover` makes only bounded public SCI/PHHC requests, captures
a maximum of 3 exact PDF byte records (identity remains pending), and never publishes.
The default reviews only source-linked units. `--all-units` is opt-in and includes
structural text units that need human categorization. Stable jobs deduplicate by
commit/unit/evidence; changing source evidence requires a new review. Interrupted
jobs remain blocked for operator inspection.

After owner review, the two systemd unit templates can be installed on Linux Mint:
```sh
cp "$LEXAGENT_SOURCE"/scripts/systemd/lexagent-civil-review.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now lexagent-civil-review.timer
systemctl --user list-timers lexagent-civil-review.timer
```
The timer runs only the isolated research worker, 08:30 IST, with a persistent
catch-up on the next login. A user timer needs the computer on and the user
manager running; enabling linger is a separate owner decision. No public port,
Tailscale exposure or authentication changes are required. The script clears
model credentials from its environment and wires no model transport.
Existing main schedules stay paused.

## Gemini blocker and safety

A GitHub secret's presence is not proof of a free project. No API key, explicit
read-only Google credential file, or confirmed project number was available in
this execution environment. The guard requires the designated project number,
exact key-project binding and explicit billing disabled/unlinked state. It does
not probe ambient metadata credentials. Owner must separately provide approved
read-only Google credentials (e.g. provisioned via authorized identity setup),
plus a dedicated key and free-model eligibility, then perform a bounded smoke
request using the existing LexVerify gate. Never link a billing account, send
credentials in chat, or route to Vertex/paid fallback. Failure remains blocked;
no API inference was attempted.

## Test evidence

11 focused tests passed (checkpoint, handoffs, isolation, pause, lock, interruption,
bounds, project binding, denied billing, missing credentials). Fresh DB audit
and actual mission hash-chain passed. Calendar syntax verified via systemd-analyze.
Initial offline full-suite pass: 453 passed, two workspace-reconstruction failures
resolved by fetching exact frontend and packaging files; both failed tests passed
on targeted retest. The full suite is rerun with outbound network blocked to avoid
credential transmission. Real Google, official TLS access and GitHub workflow
execution not certified by local tests.

## Follow-up dashboard observation (1 January 2027 IST)

Read-only inspection of the authorized Google AI Studio dashboard showed existing
Gemini API keys in projects labeled Free tier. The inspected default project
showed Gemini Helium limits of 5 RPM, 250,000 input TPM and 20 RPD; the 28-day
peak was 17 RPD, not today's remaining quota. These limits are time- and
project-dependent and shared across keys in the same project. A free-tier label
is not a substitute for the runtime key-binding and billing-disabled proof.
The deployed Command Centre showed owner authentication active but model
billing unverified and zero agents actively working. Its activity timeline
showed four Supreme Court PDF candidates staged on the previous mission,
all pending verification, and failed High Court research retry steps.
This is a prior live observation, not a new model run or an authentication
of those judgments. No key or identifying account detail was copied into the
repository. No production setting was altered.

Next operational gate: privately provision the designated key and explicit
read-only Google credential on an isolated runner, check the binding and
billing guard, confirm the current model quota, and use at most one smoke
request before any bounded pilot. Stop on failure or quota exhaustion;
do not use paid fallbacks, shared production storage or confidential client
material. The local deterministic research timer may run separately once
installed on the owner's machine. It requires no model credentials.
