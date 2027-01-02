# Chief Approval-Mapping Proposal — Sprint 04 (Lane D, proposal only)

Date: 2027-01-02 IST · Branch: `feat/agentic-hybrid-graphrag-integration`
@ base head `4cf4d76` · Strict ₹0, no live API call, no merge/deploy/paid/
schedule, `publication_allowed=false`, Gate 0 OPEN, live-LLM 0/21.
**No chief/agents/queue code was edited by this lane.** This is an exact
patch proposal for the owning lane, pending Babbu decision D4
(`docs/AGENT-LIVE-BLOCKERS-SPRINT04.md`).

## Ownership finding: Codex-owned / conflict risk — proposal, not implementation

- `docs/AGENT-ACTIVATION-READINESS-SPRINT03.md:5-7`: "Codex-lane code
  (21-agent comms/orchestration/shared memory/routing/budget) read-only —
  this sprint adds tests/docs only."
- Same document `:178-179`: "Fixing this is Codex-lane code — not touched
  here", and decision D4 (`:193-195`) asks Babbu to "direct Codex lane to
  map registry `requires_approval_for` into Chief DAG tasks".
- `lexagent/chief.py:1` is the DAG planner/orchestrator ("NL instruction
  → DAG planner, parallel specialist executor, A2A review loop");
  `lexagent/agents.py:1` is the "Permanent 21-agent workforce registry".
  Both sit squarely in orchestration/registry territory.
- `docs/DEVELOPMENT-REGISTER.md` contains no contrary ownership or claim
  statement for chief/agents (checked Sprint 04); nothing in the repo
  clearly assigns this code to Lane D. Default therefore applies:
  **proposal only**, single-writer-per-file preserved, no concurrent edit.

## The gap, exactly (head `4cf4d76`)

1. Registry declares owner-gated actions per agent:
   `AgentSpec.requires_approval_for` (`lexagent/agents.py:31`), e.g.
   chief-supervisor `("production_deploy", "merge_to_main",
   "destructive_operation", "financial_commitment", "credential_change",
   "publish_judgment")` (`agents.py:68`), devops-deployment
   `("production_deploy", "merge_to_main", "credential_change")`
   (`agents.py:385`), publish_judgment on the legal agents
   (`agents.py:249,268,288,307,346`), etc.
2. `ChiefSupervisor.plan_instruction` (`lexagent/chief.py:79`) builds the
   DAG from instruction keywords and **never sets `requires_approval` on
   any task** — an instruction mentioning "deploy … merge … publish"
   produces the same ungated readiness/audit tasks as a read-only check.
   The only planner that sets the flag is `lexagent/website_mission.py:272`
   (`mission_pr` + `requires_public_exposure_approval`).
3. The gate itself works when set: `TaskQueue.admit_supervised_run`
   (`lexagent/queue.py:34`) validates the flag type (`queue.py:58`),
   admits the task as `awaiting_approval`/`pending`, and inserts an
   `approvals` row + `approval_requested` event (`queue.py:84-107`);
   Sprint 03 contract 9 verified exactly-once owner decision.
4. Parity gap: plain `TaskQueue.enqueue(requires_approval=True)`
   (`queue.py:129,138`) sets status/approval_status but inserts **no
   `approvals` row**, so there is nothing for an owner decision to act on
   through the approvals surface.
5. Vocabulary mismatch (why a naive map is wrong): registry values are
   *actions* (`production_deploy`, `publish_judgment`, …) while Chief
   task `kind`s are mostly read-only audits (`devops_readiness`,
   `discover_sci`, `rag_status`, `independent_audit`, …). Mapping kind →
   action by agent alone would either gate harmless audits or, worse,
   imply the gated action was approved when only an audit ran. The
   mapping must key on **intended effect**, not agent identity.

Risk today is bounded (execution defaults mock, real dispatch off,
live 0/21, publication false), but activation must not assume every
owner-gated action is gated by construction.

## Proposed patch (owning lane to implement after D4)

### 1. `lexagent/chief.py` — intent detection + gated task stamping

```diff
+# Owner-gated actions (registry vocabulary, agents.py requires_approval_for)
+# mapped to instruction phrases. Detection is fail-closed: a matched intent
+# stamps the responsible task requires_approval=True; it never authorises
+# the action itself, and unmatched effectful kinds (below) also gate.
+_APPROVAL_INTENTS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
+    # (action, responsible_agent, whole-word phrases)
+    ("production_deploy", "devops-deployment", ("deploy", "deployment", "release to production")),
+    ("merge_to_main", "devops-deployment", ("merge", "merge to main", "merge the pr")),
+    ("publish_judgment", "judgment-verifier", ("publish", "publication", "publish judgment")),
+    ("credential_change", "cybersecurity", ("credential", "api key", "secret rotation")),
+    ("financial_commitment", "resource-cost-manager", ("paid", "billing", "spend", "purchase")),
+    ("destructive_operation", "database-engineer", ("delete", "drop table", "wipe", "destroy")),
+    # ... remaining registry actions: dependency_addition, major_refactor,
+    # sensitive_db_write, firestore_rules_deploy, permission_change,
+    # brand_palette_change — each with one responsible agent.
+)
+
+def _approval_stamp(instruction: str, tasks: list[dict]) -> None:
+    """Stamp requires_approval on tasks whose agent is responsible for an
+    owner-gated action the instruction asks for. Read-only audit kinds are
+    never stamped merely because their agent *could* perform the action."""
+    text = instruction.lower()
+    for action, agent_id, phrases in _APPROVAL_INTENTS:
+        if action not in AGENT_BY_ID[agent_id].requires_approval_for:
+            continue  # registry is the source of truth; table cannot widen it
+        if not any(_mentions(text, (p,)) for p in phrases):
+            continue
+        for task in tasks:
+            if task["agent"] == agent_id:
+                task["requires_approval"] = True
+                task["approval_reason"] = (
+                    f"Instruction requests owner-gated action '{action}' "
+                    f"({agent_id}.requires_approval_for); explicit owner "
+                    "approval required before execution."
+                )
```

Call `_approval_stamp(instruction, tasks)` in `plan_instruction`
immediately before the `return`, after the auditor fan-in is appended
(auditor task itself is never stamped). If a matched intent's responsible
agent is not in the plan, the planner must add that agent's task (or
refuse the plan) — silently dropping a gated intent is the failure mode
being fixed; owning lane to choose, with a test either way. Negations
("do not deploy", "without publishing") must not stamp — reuse the
existing negation handling if present, else add a bounded negation check
with tests. `mission_plan` path (`website_mission.py:272`) is unchanged.

### 2. `lexagent/queue.py` — `enqueue` approval-row parity

```diff
         status = "awaiting_approval" if requires_approval else (...)
         approval_status = "pending" if requires_approval else "none"
-        self.db.execute("INSERT INTO tasks (...) VALUES (...)", (...))
+        with self.db.transaction() as conn:
+            conn.execute("INSERT INTO tasks (...) VALUES (...)", (...))
+            if requires_approval:
+                aid = new_id("apr")
+                conn.execute(
+                    "INSERT INTO approvals (id, task_id, action_type, title,"
+                    " rationale, payload_json, requested_by, status, created_at)"
+                    " VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
+                    (aid, task_id, "enqueue", redact_secrets(title)[:240],
+                     "requires_approval=True at enqueue", "{}", assigned_agent,
+                     utc_now_iso()))
         # existing task_enqueued event unchanged
```

(Mirror `admit_supervised_run` `queue.py:97-107` exactly, including
redaction; add an `approval_requested` event for parity.)

### 3. No change to `lexagent/agents.py`

Registry stays the source of truth. Optionally (owning lane's call) add a
startup assertion that every `_APPROVAL_INTENTS` action exists in some
agent's `requires_approval_for`, so table/registry drift fails loudly.

## Tests the owning lane should add (deterministic, ₹0, no live call)

New file suggestion: `tests/test_chief_approval_mapping.py`.

1. Deploy instruction ("deploy the website to production") → plan has
   devops task with `requires_approval is True` and reason naming
   `production_deploy`; admitted run leaves it `awaiting_approval`, not
   ready/claimable, with exactly one pending `approvals` row.
2. Read-only instruction ("check deployment status / CI health") → no
   task stamped (audit kinds ungated); negated instruction ("do not
   deploy, only report") → no stamp.
3. Publish instruction → judgment-verifier (or chosen responsible agent)
   stamped for `publish_judgment`; merge instruction → `merge_to_main`;
   credential/billing/delete intents likewise, each reason naming the
   registry action.
4. Registry supremacy: an intent whose action is removed from the
   agent's `requires_approval_for` (monkeypatched spec) does not stamp;
   table/registry drift assertion fires.
5. Gated intent with responsible agent absent from the keyword-selected
   plan → agent added-and-stamped or plan refused (whichever behaviour
   is implemented), never silently ungated.
6. Auditor fan-in unchanged: last task still `independent-auditor` over
   all upstream keys, itself unstamped; minimal-team selection unchanged
   for ungated instructions (Sprint 03 contract 2 still passes).
7. `enqueue(requires_approval=True)` creates task `awaiting_approval`
   plus exactly one pending `approvals` row; owner approval makes it
   ready exactly once, replay raises (parity with contract 9);
   `enqueue(requires_approval=False)` creates no approval row.
8. Emergency stop still blocks a stamped task after approval
   (contract 8 interaction), and approval of one gated task does not
   unblock another.

## Acceptance / non-goals

- Sprint 03 contract suites still pass unchanged; new tests pass
  proxy-cleared; no live call, no credential, ₹0.
- Stamping is a gate, not an authorisation: approval still requires the
  owner's exactly-once decision, and D1–D5 blockers
  (`docs/AGENT-LIVE-BLOCKERS-SPRINT04.md`) still govern any live run.
- Non-goals: changing registry actions, executor behaviour, website
  mission gating, or any protected file (`lexagent/security.py`,
  `lexagent/config.py`, workflows).
