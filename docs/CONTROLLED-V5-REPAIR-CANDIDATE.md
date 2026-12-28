# Controlled V5 repair candidate — 28 Dec 2026
Stacked on LexAgent PR #7, 8f735e434fd209dbb17682a64422381eb0d79370.

A closed, deterministic repair catalog (one recipe) is now available using
LEXAGENT_EXECUTION_MODE=repair + existing explicitly enabled dispatch flag,
canonical Firestore, current verified monthly allowance and owner approval.
Default stays mock. Audit mode remains available in repair mode. The new exact
instruction is returned by the scoped capability endpoint. Arbitrary code,
paths, commands, live model use, pushes, and publication are unavailable.
Disabling repair execution denies new claims and existing lease operations.
The worker denies all provider reservations in audit and repair modes.

## First recipe
V5 owner-task Origin validation: at pinned V5 PR #4 head
871163358b0089b3fd6d4898c58b303b4c8951d0, exact source blob
f7ba6db55008405fc70a51dbf571b25be2547883, localhost/HTTPS origin host comparison
accepted six malformed/non-origin inputs (empty string, path, query, credentials,
FTP, fragment). The recipe replaces only this function; requires canonical HTTP(S)
origin serialization and matching host. Absent Origin remains permitted for
authenticated non-browser Bearer clients. This is defensive request validation,
not a demonstrated authentication bypass, or a complete scheme-aware CSRF policy.
It does not change the owner-session guard itself.

Git verifies the pinned tracked blob and the worker verifies clean V5 remote
identity and revision before/after every specialist. The exact source SHA-256
and candidate/patch SHA-256 are checked. No repository script is executed:
the reviewed fixed function bodies run with a bounded Node harness in a private
temporary directory with minimal environment. A fixture copied from the pinned
V5 file contains only source, no actual credentials or legal material.
Changed source, wrong revision, missing Node, failures and proof mismatches
deny success. Candidate is in memory; the source checkout is unchanged.
Canonical Firestore retains bounded test counts and recipe/content/patch hashes,
not repository file contents. A separate publication action must reconstruct
and review the exact patch. An already-fixed blob is blocked, not overwritten.

12 fixed checks: original 6 failed, candidate 12/12 passed.
Candidate SHA-256 9fe1c79beea4d4f9236c4064382c4dbc84b17ea5f557b3576285b237f84e1806
Patch SHA-256 9f8f1b9d6803af0f8d0df1aa0f6adb6f23ce377d14183e3834b13a18da08d70f

211 offline pytest passed (including actual local Git and Node execution;
Firestore and HTTP worker transport mocked). Fresh SQLite integrity/audit and
Python compile checked. This does not test a deployed worker, provider billing,
production Firestore or V5's complete application. Owner-panel repair template
presentation and separately approved branch publication remain future wiring;
current draft provides structured capability/API path, no automatic remote writes.
No live dispatch, merge, deploy or paid service. Rollback by leaving draft
unmerged; disable repair mode and review records if later merged.
