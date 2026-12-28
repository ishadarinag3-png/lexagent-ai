"""Chief Supervisory Agent: NL instruction → DAG planner, parallel specialist executor, A2A review loop, and recovery."""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence

from lexagent.agents import AGENT_BY_ID
from lexagent.config import Settings
from lexagent.db import Database, new_id, utc_now_iso
from lexagent.dev_tools import DevWorkspace
from lexagent.integrations import IntegrationManager
from lexagent.legal_research import LegalResearchEngine
from lexagent.memory import MemoryStore
from lexagent.model_router import ModelRouter
from lexagent.openhands import Proposal, propose
from lexagent.queue import TaskQueue
from lexagent.security import redact_secrets


SpecialistHandler = Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]


class PersistenceCheckpointError(RuntimeError):
    """A configured durable store could not confirm a checkpoint."""


class ChiefSupervisor:
    """Orchestrates the 21-agent workforce using real tools, DAG dependencies, A2A review, and checkpoints."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        memory: MemoryStore,
        queue: TaskQueue,
        router: ModelRouter,
        dev: DevWorkspace,
        legal: LegalResearchEngine,
        integrations: IntegrationManager,
        checkpoint_sink: Optional[Callable[[], Any]] = None,
    ):
        self.settings = settings
        self.db = db
        self.memory = memory
        self.queue = queue
        self.router = router
        self.dev = dev
        self.legal = legal
        self.integrations = integrations
        self.checkpoint_sink = checkpoint_sink
        self._custom_handlers: Dict[str, SpecialistHandler] = {}

    def register_custom_handler(self, task_kind: str, handler: SpecialistHandler) -> None:
        self._custom_handlers[task_kind] = handler

    def plan_instruction(self, instruction: str, *, categories: Optional[Sequence[str]] = None) -> Dict[str, Any]:
        """Decompose natural-language owner instruction into a minimal specialist DAG."""
        text = instruction.lower()
        tasks: List[Dict[str, Any]] = []
        selected: List[str] = ["chief-supervisor"]

        wants_legal = any(k in text for k in ("judgment", "court", "sci", "supreme court", "phhc", "high court", "case law", "statute", "bns", "bnss", "bsa", "ndps", "legal research"))
        wants_security = any(k in text for k in ("security", "audit", "secret", "vulnerability", "ssrf", "owasp", "injection", "rules"))
        wants_health = any(k in text for k in ("health", "monitor", "uptime", "integration", "status", "check", "backup", "integrity", "link"))
        wants_dev = any(k in text for k in ("repo", "architecture", "code", "bug", "fix", "repair", "frontend", "backend", "pr", "pull request", "test", "website", "performance", "bundle"))
        wants_cost = any(k in text for k in ("cost", "budget", "quota", "token", "free", "resource"))

        if categories is not None:
            wants_legal = wants_legal or "legal" in categories
            wants_security = wants_security or "security" in categories
            wants_health = wants_health or "health" in categories
            wants_dev = wants_dev or "development" in categories
            wants_cost = wants_cost or "cost" in categories

        if not any((wants_legal, wants_security, wants_health, wants_dev, wants_cost)):
            # Default balanced audit without waking unnecessary agents.
            wants_health = True
            wants_cost = True

        if wants_dev:
            tasks.append({"key": "arch", "agent": "software-architect", "title": "Map target repository architecture", "kind": "map_repo", "depends_on": []})
            tasks.append({"key": "perf", "agent": "performance-optimizer", "title": "Inspect repository size and hotspots", "kind": "perf_check", "depends_on": ["arch"]})
            tasks.append({"key": "qa", "agent": "qa-testing", "title": "Verify repository test/lint baseline", "kind": "qa_check", "depends_on": ["arch"]})
            selected.extend(["software-architect", "performance-optimizer", "qa-testing"])

        if wants_security:
            tasks.append({"key": "sec", "agent": "cybersecurity", "title": "Static security & secret-leak scan", "kind": "security_scan", "depends_on": []})
            tasks.append({"key": "db", "agent": "database-engineer", "title": "SQLite & audit-chain integrity check", "kind": "db_integrity", "depends_on": []})
            selected.extend(["cybersecurity", "database-engineer"])

        if wants_legal:
            tasks.append({"key": "sci", "agent": "sci-research", "title": "Discover public Supreme Court judgment candidates", "kind": "discover_sci", "depends_on": []})
            tasks.append({"key": "phhc", "agent": "phhc-research", "title": "Probe P&H High Court reachability", "kind": "probe_source", "input": {"source_code": "PHHC"}, "depends_on": []})
            tasks.append({"key": "rag", "agent": "rag-engineer", "title": "Verify hybrid legal search index", "kind": "rag_status", "depends_on": ["sci", "phhc"]})
            selected.extend(["sci-research", "phhc-research", "rag-engineer"])

        if wants_health:
            tasks.append({"key": "int", "agent": "website-monitor", "title": "Check live integration statuses", "kind": "check_integrations", "depends_on": []})
            selected.append("website-monitor")

        if wants_cost:
            tasks.append({"key": "cost", "agent": "resource-cost-manager", "title": "Audit ₹0 budget and quota ledger", "kind": "cost_audit", "depends_on": []})
            selected.append("resource-cost-manager")

        # Always finish with Independent Auditor reviewing all upstream task outputs.
        upstream_keys = [t["key"] for t in tasks]
        tasks.append({"key": "audit", "agent": "independent-auditor", "title": "Independent audit and verification", "kind": "independent_audit", "depends_on": upstream_keys})
        selected.append("independent-auditor")

        return {
            "instruction": redact_secrets(instruction),
            "selected_agents": list(dict.fromkeys(selected)),
            "tasks": tasks,
        }

    async def _select_plan(self, instruction: str, run_id: str) -> tuple[Dict[str, Any], str, str]:
        """Allow a configured free model to choose only validated read-only DAG templates."""
        fallback = self.plan_instruction(instruction)
        if not any(p["status"] == "ready" for p in self.router.list_status()["providers"]):
            return fallback, "rule_based", "No eligible model configured; local deterministic tools only."
        try:
            res = await self.router.complete(
                capability="complex",
                system_prompt=("Select appropriate read-only task categories for the owner instruction. "
                               "Return only JSON: {\"categories\":[\"legal\",\"security\",\"health\",\"development\",\"cost\"]}. "
                               "Select only the needed categories. No commands, URLs, tool arguments, or other keys. "
                               "Do not grant approvals or change security controls."),
                user_prompt=redact_secrets(instruction)[:4000],
                agent_id="chief-supervisor",
                task_id=run_id,
                max_tokens=120,
            )
            if not res.ok:
                return fallback, "rule_based_fallback", "Model planning unavailable: " + redact_secrets(res.error)[:160]
            obj = json.loads(res.text)
            allowed = {"legal", "security", "health", "development", "cost"}
            cats = obj.get("categories") if isinstance(obj, dict) and set(obj) == {"categories"} else None
            if (not isinstance(cats, list) or not 1 <= len(cats) <= 5
                    or any(not isinstance(c, str) or c not in allowed for c in cats)
                    or len(set(cats)) != len(cats)):
                raise ValueError("Invalid plan categories")
            return self.plan_instruction(instruction, categories=cats), "model_selected_templates", f"Validated categories via {res.provider}/{res.model}: {', '.join(cats)}"
        except Exception:
            return fallback, "rule_based_fallback", "Model plan could not be validated; deterministic read-only tools only."

    async def execute_instruction(self, instruction: str, *, initiated_by: str = "owner", source: str = "api") -> Dict[str, Any]:
        """Plan and execute a multi-agent DAG with parallel execution and real A2A handoffs."""
        mode = self.db.get_control_mode()["mode"]
        if mode != "running":
            return {"ok": False, "status": mode, "error": f"Execution blocked because system mode is '{mode}'."}

        run_id = new_id("run")
        plan, planning_source, llm_plan_note = await self._select_plan(instruction, run_id)
        now = utc_now_iso()
        self.db.execute(
            "INSERT INTO runs (id, goal, initiated_by, source, status, selected_agents_json, summary, report_json, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'running', ?, '', ?, ?, ?)",
            (run_id, redact_secrets(instruction), initiated_by, source, json.dumps(plan["selected_agents"]), json.dumps({"planning_source": planning_source, "llm_note": llm_plan_note}), now, now),
        )
        self.db.append_event("chief-supervisor", "run_started", f"Chief planned {len(plan['tasks'])} tasks for {len(plan['selected_agents'])} agents", {"run_id": run_id, "selected_agents": plan["selected_agents"]})

        key_to_task_id: Dict[str, str] = {}
        for t in plan["tasks"]:
            dep_ids = [key_to_task_id[dk] for dk in t["depends_on"] if dk in key_to_task_id]
            enq = self.queue.enqueue(
                goal=instruction,
                title=t["title"],
                assigned_agent=t["agent"],
                parent_id=run_id,
                depends_on=dep_ids,
                input_data={"kind": t["kind"], **t.get("input", {})},
                idempotency_key=f"{run_id}:{t['key']}",
                max_retries=2,
                timeout_seconds=AGENT_BY_ID[t["agent"]].budget.timeout_seconds,
            )
            key_to_task_id[t["key"]] = enq["id"]
            self.queue.send_message(
                "chief-supervisor",
                t["agent"],
                "delegate",
                {"title": t["title"], "kind": t["kind"], "depends_on": dep_ids},
                task_id=enq["id"],
            )

        return await self._finish_run(run_id, plan["selected_agents"], llm_plan_note, instruction, planning_source)

    async def resume_run(self, run_id: str) -> Dict[str, Any]:
        """Resume an existing mission from its queued tasks, not a fresh plan."""
        row = self.db.query_one("SELECT * FROM runs WHERE id = ? AND source != 'github_actions_cloud'", (run_id,))
        if not row:
            raise KeyError(f"Unknown run '{run_id}'")
        if row["status"].startswith("completed"):
            return {"ok": row["status"] == "completed", **json.loads(row["report_json"])}
        if self.db.get_control_mode()["mode"] != "running":
            return {"ok": False, "run_id": run_id, "status": self.db.get_control_mode()["mode"]}
        previous_report = json.loads(row["report_json"] or "{}")
        return await self._finish_run(run_id, json.loads(row["selected_agents_json"]), previous_report.get("llm_note", ""), row["goal"], previous_report.get("planning_source", "rule_based"))

    async def _finish_run(self, run_id: str, selected_agents: List[str], llm_note: str, instruction: str, planning_source: str = "rule_based") -> Dict[str, Any]:
        # Flush the queued plan before any tool runs, then flush wave checkpoints.
        # A configured but unavailable durable store is a blocker, not success.
        persistence_error = ""
        try:
            await self._persist_checkpoint()
            summary = await self.drain_parent(run_id)
        except PersistenceCheckpointError as exc:
            persistence_error = redact_secrets(str(exc))[:300]
            summary = self._summarize_parent(run_id)
        if self.db.get_control_mode()["mode"] != "running":
            final_status = "paused"
        elif persistence_error:
            final_status = "persistence_blocked"
        elif summary["pending"] or summary["running"]:
            final_status = "incomplete"
        elif summary["total_tasks"] and summary["completed"] == summary["total_tasks"]:
            final_status = "completed"
        else:
            final_status = "completed_with_issues"

        report = {
            "run_id": run_id,
            "status": final_status,
            "selected_agents": selected_agents,
            "planning_source": planning_source,
            "llm_note": llm_note,
            **({"persistence_error": persistence_error} if persistence_error else {}),
            **summary,
        }
        self.db.execute(
            "UPDATE runs SET status = ?, summary = ?, report_json = ?, updated_at = ?, completed_at = ? WHERE id = ?",
            (
                final_status,
                f"{summary['completed']} completed, {summary['failed']} failed, {summary['blocked']} blocked, {summary['pending']} pending.",
                json.dumps(report, ensure_ascii=False),
                utc_now_iso(),
                utc_now_iso() if final_status.startswith("completed") else None,
                run_id,
            ),
        )
        self.memory.write(
            "shared/executive",
            f"last_run_{run_id}",
            f"Goal: {instruction[:160]} | Outcome: {final_status} ({summary['completed']} ok, {summary['failed']} failed)",
            provenance="chief-supervisor",
            source_ref=run_id,
            verified_by="independent-auditor" if final_status == "completed" else "",
        )
        if not persistence_error:
            try:
                await self._persist_checkpoint()
            except PersistenceCheckpointError as exc:
                final_status = "persistence_blocked"
                report.update(status=final_status, persistence_error=redact_secrets(str(exc))[:300])
                self.db.execute("UPDATE runs SET status=?, report_json=?, completed_at=NULL, updated_at=? WHERE id=?",
                                (final_status, json.dumps(report, ensure_ascii=False), utc_now_iso(), run_id))
                self.memory.write("shared/executive", f"last_run_{run_id}",
                                  "Final checkpoint failed; durable completion is unconfirmed.",
                                  provenance="chief-supervisor", source_ref=run_id)
        return {"ok": final_status == "completed", **report}

    async def _persist_checkpoint(self) -> None:
        if self.checkpoint_sink is not None:
            try:
                await asyncio.to_thread(self.checkpoint_sink)
            except Exception as exc:
                raise PersistenceCheckpointError(str(exc)) from exc

    async def drain_parent(self, parent_id: str, max_waves: int = 12) -> Dict[str, Any]:
        """Execute ready tasks wave-by-wave in parallel until done, paused, or blocked."""
        for _ in range(max_waves):
            if self.db.get_control_mode()["mode"] != "running":
                break
            ready = self.queue.ready_tasks(parent_id=parent_id)
            if not ready:
                # One pass may have newly blocked a dependency of an earlier row.
                ready = self.queue.ready_tasks(parent_id=parent_id)
                if not ready:
                    break
            await asyncio.gather(*(self._run_single_task(t) for t in ready))
            await self._persist_checkpoint()

        return self._summarize_parent(parent_id)

    def _summarize_parent(self, parent_id: str) -> Dict[str, Any]:
        tasks = self.queue.list_tasks(parent_id=parent_id, limit=200)
        counts = {"completed": 0, "failed": 0, "blocked": 0, "pending": 0, "queued": 0, "running": 0, "awaiting_approval": 0, "paused": 0, "cancelled": 0}
        for t in tasks:
            s = t["status"]
            if s in counts:
                counts[s] += 1
        return {
            "total_tasks": len(tasks),
            "completed": counts["completed"],
            "failed": counts["failed"],
            "blocked": counts["blocked"],
            "pending": counts["pending"] + counts["queued"] + counts["awaiting_approval"] + counts["paused"],
            "running": counts["running"],
            "cancelled": counts["cancelled"],
            "tasks": [
                {
                    "id": t["id"],
                    "title": t["title"],
                    "agent": t["assigned_agent"],
                    "status": t["status"],
                    "attempts": t["attempts"],
                    "error": t["error_message"],
                    "result": t["result"],
                }
                for t in tasks
            ],
        }

    def _update_agent_metrics(self, agent_id: str, ok: bool, latency_ms: float) -> None:
        now = utc_now_iso()
        cur = self.db.query_one("SELECT * FROM agent_state WHERE agent_id = ?", (agent_id,))
        if not cur:
            self.db.execute(
                "INSERT INTO agent_state (agent_id, enabled, runs_completed, runs_failed, last_run_at, last_status, avg_latency_ms) "
                "VALUES (?, 1, ?, ?, ?, ?, ?)",
                (agent_id, 1 if ok else 0, 0 if ok else 1, now, "ok" if ok else "failed", latency_ms),
            )
            return
        completed = int(cur["runs_completed"]) + (1 if ok else 0)
        failed = int(cur["runs_failed"]) + (0 if ok else 1)
        total = max(1, completed + failed)
        avg = ((float(cur["avg_latency_ms"]) * (total - 1)) + latency_ms) / total
        self.db.execute(
            "UPDATE agent_state SET runs_completed = ?, runs_failed = ?, last_run_at = ?, last_status = ?, avg_latency_ms = ? WHERE agent_id = ?",
            (completed, failed, now, "ok" if ok else "failed", round(avg, 2), agent_id),
        )

    async def _run_single_task(self, task: Dict[str, Any]) -> None:
        agent_id = task["assigned_agent"]
        task_id = task["id"]
        evidence = self.queue.claim_lease_with_handoffs(task_id, agent_id, lease_seconds=max(60, task["timeout_seconds"]))
        if evidence is None:
            return
        # Use the freshly committed evidence, not caller-supplied task input.
        task = {**task, "dependency_evidence": evidence}
        if self.db.get_control_mode()["mode"] != "running":
            return
        started = time.monotonic()
        try:
            self.queue.save_checkpoint(task_id, {**task["checkpoint"], "stage": "executing", "agent": agent_id, "attempt": task["attempts"] + 1})
            result = await asyncio.wait_for(self._dispatch_tool(task), timeout=float(task["timeout_seconds"]))
            if not isinstance(result, dict) or result.get("ok") is not True:
                evidence = result if isinstance(result, dict) else {"error": "Tool returned a non-object result."}
                err = str(evidence.get("error") or "Specialist tool did not report a successful result.")
                new_status = self.queue.fail_or_retry(task_id, agent_id, err, checkpoint={"stage": "failed", "last_error": err}, result=evidence, retryable=evidence.get("retryable") is not False)
                self.queue.send_message(agent_id, "chief-supervisor", "escalation", {"ok": False, "error": err, "new_status": new_status}, task_id=task_id)
                self._update_agent_metrics(agent_id, False, (time.monotonic() - started) * 1000.0)
                return
            self.queue.heartbeat(task_id, agent_id)
            self.queue.complete(task_id, agent_id, result)
            self.queue.send_message(agent_id, "chief-supervisor", "report", {"ok": True, "summary": str(result)[:300]}, task_id=task_id)
            self._update_agent_metrics(agent_id, True, (time.monotonic() - started) * 1000.0)
        except Exception as exc:
            err = redact_secrets(str(exc))
            new_status = self.queue.fail_or_retry(task_id, agent_id, err, checkpoint={"stage": "failed", "last_error": err})
            self.queue.send_message(agent_id, "chief-supervisor", "escalation", {"ok": False, "error": err, "new_status": new_status}, task_id=task_id)
            self._update_agent_metrics(agent_id, False, (time.monotonic() - started) * 1000.0)

    async def _dispatch_tool(self, task: Dict[str, Any]) -> Dict[str, Any]:
        inp = task.get("input", {})
        kind = str(inp.get("kind", ""))
        if kind in self._custom_handlers:
            return await self._custom_handlers[kind](task)

        if kind == "map_repo":
            res = await asyncio.to_thread(self.dev.map_repository, 200)
            if res.get("ok"):
                self.memory.write(
                    "shared/architecture",
                    "target_repo_map",
                    f"Repo {res['repo']} branch={res['branch']} head={res['head']} files_sampled={res['total_files_sampled']}",
                    provenance="software-architect",
                    source_ref=res.get("head", ""),
                )
            return res

        if kind == "perf_check":
            res = await asyncio.to_thread(self.dev.map_repository, 500)
            return {"ok": res.get("ok", False), "error": res.get("error", ""), "total_bytes": res.get("total_bytes", 0), "counts_by_ext": res.get("counts_by_ext", {})}

        if kind == "qa_check":
            if not self.dev.is_available():
                return {"ok": False, "error": "Target repo not cloned locally."}
            # Lightweight safe presence check (does not mutate node_modules).
            tests_dir = self.dev.repo_path / "tests"
            unit_files = sorted(p.name for p in (tests_dir / "unit").glob("*.ts")) if (tests_dir / "unit").is_dir() else []
            return {"ok": False, "retryable": False, "unit_test_files": len(unit_files), "files": unit_files, "error": "Test inventory only; execute tests in an isolated CI runner before claiming QA passed."}

        if kind == "security_scan":
            if not self.dev.is_available():
                return {"ok": False, "error": "Target repo unavailable."}
            res = await asyncio.to_thread(self.dev.scan_security)
            self.memory.write(
                "dept/infra/security",
                "last_security_scan",
                f"Scanned {res['files_scanned']} files: {res['findings_count']} findings {res['counts_by_severity']}",
                provenance="cybersecurity",
            )
            return res

        if kind == "db_integrity":
            result = self.db.integrity_check()
            return {**result, "ok": result["sqlite_ok"] and result["audit_chain"]["ok"]}

        if kind == "discover_sci":
            return await asyncio.to_thread(self.legal.discover_sci_recent)

        if kind == "probe_source":
            result = await asyncio.to_thread(self.legal.probe_source, str(inp.get("source_code", "SCI")))
            available = result.get("reachable") is True and not result.get("manual_required") and 200 <= result.get("status_code", 0) < 300
            return {**result, "ok": available, "error": "" if available else result.get("error", "Official source requires manual access or returned non-success status.")}

        if kind == "rag_status":
            result = self.integrations.check_rag_search()
            return {**result, "ok": result.get("details", {}).get("in_sync") is True}

        if kind == "check_integrations":
            checks = await asyncio.to_thread(self.integrations.check_all)
            statuses = {c["integration_id"]: c["status"] for c in checks}
            return {"ok": bool(checks) and all(s in {"connected", "ready", "verified_read_only", "configured"} for s in statuses.values()), "retryable": False, "count": len(checks), "statuses": statuses, "error": "Inspect individual integration status for missing or degraded services."}

        if kind == "cost_audit":
            usage = self.router.daily_usage()
            return {"ok": usage["estimated_cost_inr"] <= self.settings.monthly_budget_inr, **usage}

        if kind == "independent_audit":
            siblings = self.queue.list_tasks(parent_id=task.get("parent_id"), limit=100)
            failed = [s["title"] for s in siblings if s["id"] != task["id"] and (s["status"] != "completed" or s["result"].get("ok") is not True)]
            chain = self.db.verify_event_chain()
            # The auditor sees the same durable negative/positive handoff
            # receipts as other specialists; they are evidence, not authority.
            handoffs = task.get("dependency_evidence", [])
            evidence_ok = all(h["result_ok"] and h["status"] == "completed" for h in handoffs)
            verdict = "approved" if (not failed and evidence_ok and chain["ok"]) else "issues_flagged"
            self.queue.send_message(
                "independent-auditor",
                "chief-supervisor",
                "review_result",
                {"verdict": verdict, "failed_siblings": failed, "audit_chain_ok": chain["ok"]},
                task_id=task["id"],
            )
            return {"ok": chain["ok"], "verdict": verdict, "failed_siblings": failed, "audit_chain": chain}

        # An unimplemented capability must never look like successful work.
        return {"ok": False, "retryable": False, "error": f"No specialized handler bound for kind='{kind}'", "agent": task["assigned_agent"]}

    def run_dev_summary_report(self) -> Dict[str, Any]:
        tasks = self.queue.list_tasks(limit=100)
        by_status: Dict[str, int] = {}
        for t in tasks:
            by_status[t["status"]] = by_status.get(t["status"], 0) + 1
        jdgs = self.legal.list_judgments(limit=200)
        jdg_status: Dict[str, int] = {}
        for j in jdgs:
            jdg_status[j["lifecycle_status"]] = jdg_status.get(j["lifecycle_status"], 0) + 1
        return {
            "generated_at": utc_now_iso(),
            "control_mode": self.db.get_control_mode(),
            "tasks_by_status": by_status,
            "judgments_by_status": jdg_status,
            "pending_approvals": len(self.queue.list_approvals(status="pending")),
            "usage": self.router.daily_usage(),
            "audit_chain": self.db.verify_event_chain(),
            "register_items": self.db.query_all("SELECT category, item_key, title, status, updated_at FROM dev_register ORDER BY category, item_key"),
        }

    def propose_openhands(self, proposal: Proposal) -> str:
        """Submitting a proposal does not complete a specialist task."""
        return propose(self.db, proposal)
