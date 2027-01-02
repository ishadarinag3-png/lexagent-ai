"""Chief Supervisory Agent: NL instruction → DAG planner, parallel specialist executor, A2A review loop, and recovery."""

from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import datetime, timezone, timedelta
from typing import Any, Awaitable, Callable, Dict, List, Optional, Sequence

from lexagent.agents import AGENT_BY_ID
from lexagent.config import Settings
from lexagent.db import Database, new_id, utc_now_iso
from lexagent.dev_tools import DevWorkspace
from lexagent.integrations import IntegrationManager
from lexagent.legal_research import LegalResearchEngine
from lexagent.memory import MemoryStore
from lexagent.mission_reply import mission_reply
from lexagent.model_router import ModelRouter
from lexagent.openhands import Proposal, propose
from lexagent.queue import TaskQueue
from lexagent.security import redact_secrets
from lexagent.website_mission import (
    content_inventory,
    is_mission_instruction,
    mission_plan,
    register_mission_handlers,
    route_inventory,
)


SpecialistHandler = Callable[[Dict[str, Any]], Awaitable[Dict[str, Any]]]


# Short or ambiguous keywords must be whole words: "pr" is not "prepare", "repo" is not "report".
_WHOLE_WORDS = frozenset({"ai", "api", "bns", "bsa", "bug", "ci", "fix", "pr", "repo", "sci", "ui", "ux"})


def _mentions(text: str, keywords: Sequence[str]) -> bool:
    return any(re.search(rf"(?<![a-z]){re.escape(k)}s?(?![a-z])" if k in _WHOLE_WORDS
                         else rf"(?<![a-z]){re.escape(k)}", text) for k in keywords)


class PersistenceCheckpointError(RuntimeError):
    """A configured durable store could not confirm a checkpoint."""


# Explicit mapping from DAG task kinds to registry `requires_approval_for` categories.
# Read-only discovery/audit/staging/inventory kinds are intentionally omitted so
# ordinary owner audits remain frictionless; mutating/irreversible kinds are ALWAYS gated.
ACTION_APPROVAL_MAP: Dict[str, str] = {
    "publish_judgment": "publish_judgment",
    "production_deploy": "production_deploy",
    "merge_to_main": "merge_to_main",
    "destructive_operation": "destructive_operation",
    "financial_commitment": "financial_commitment",
    "credential_change": "credential_change",
    "permission_change": "permission_change",
    "firestore_rules_deploy": "firestore_rules_deploy",
    "dependency_addition": "dependency_addition",
    "sensitive_db_write": "sensitive_db_write",
    "major_refactor": "major_refactor",
    "brand_palette_change": "brand_palette_change",
}


# Intent-based mapping from natural-language owner instructions to registry
# `requires_approval_for` actions. Read-only audits/status checks and negated
# clauses are NOT stamped; matched intents always gate the responsible agent's
# task (adding one before independent-auditor if absent from the plan).
# Format: (action, responsible_agent, whole-word phrase patterns)
_APPROVAL_INTENTS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("production_deploy", "devops-deployment", (
        r"deploy(?:s|ed|ing)?\s+to\s+production",
        r"production\s+deploy(?:ment)?",
        r"release\s+to\s+production",
        r"deploy(?:s|ed|ing)?\s+(?:the\s+)?(?:website|app|service|application|lexagent)",
        r"deploy(?:s|ed|ing)?",
    )),
    ("merge_to_main", "devops-deployment", (
        r"merge\s+(?:the\s+)?(?:pr|pull\s+request|branch)?\s*(?:to|into)\s+main",
        r"merge\s+(?:the\s+)?pr",
        r"merge\s+(?:the\s+)?pull\s+request",
        r"merge(?:s|d|ing)?",
    )),
    ("publish_judgment", "judgment-verifier", (
        r"publish(?:es|ed|ing)?\s+(?:the\s+)?judg(?:e)?ments?",
        r"publish(?:es|ed|ing)?\s+to\s+(?:the\s+)?website",
        r"publish(?:es|ed|ing)?",
        r"publication",
    )),
    ("credential_change", "cybersecurity", (
        r"(?:rotate|change|update|replace|set|regenerate|revoke)\s+(?:the\s+)?(?:api\s+key|secret|credential|owner\s+token|worker\s+token|token)s?",
        r"secret\s+rotation",
        r"credential\s+(?:change|rotation)",
        r"api\s+key\s+(?:rotation|change)",
    )),
    ("financial_commitment", "resource-cost-manager", (
        r"(?:enable|activate|upgrade|add|attach)\s+(?:paid\s+)?billing",
        r"purchase\s+(?:credits?|plan|tier|subscription|api)",
        r"paid\s+(?:plan|tier|model|api|billing|service|fallback|spend|upgrade)",
        r"spend\s+(?:money|budget|credits?|₹|\$)",
        r"billing\s+upgrade",
    )),
    ("destructive_operation", "database-engineer", (
        r"drop\s+(?:the\s+)?table",
        r"truncate\s+(?:the\s+)?table",
        r"wipe\s+(?:the\s+)?(?:db|database|data|records|storage|firestore)",
        r"delete\s+(?:the\s+)?(?:db|database|table|all\s+records|records|data|service|bucket|firestore)",
        r"destroy\s+(?:the\s+)?(?:db|database|resource|service|data|infrastructure)",
        r"purge\s+(?:the\s+)?(?:db|database|records|data)",
    )),
    ("firestore_rules_deploy", "database-engineer", (
        r"(?:deploy|publish|release|push|update)\s+(?:the\s+)?firestore\s+rules",
        r"firestore\s+rules\s+deploy(?:ment)?",
    )),
    ("permission_change", "cybersecurity", (
        r"(?:change|modify|update|grant|add|set|expand)\s+(?:the\s+)?(?:iam|role|roles|permissions?|access)",
        r"permission\s+change",
        r"change\s+(?:repo(?:sitory)?\s+)?visibility",
        r"make\s+(?:the\s+)?repo(?:sitory)?\s+public",
    )),
    ("dependency_addition", "software-architect", (
        r"(?:add|install|upgrade)\s+(?:a\s+|new\s+)?(?:dependenc(?:y|ies)|packages?|librar(?:y|ies))",
        r"pip\s+install",
        r"npm\s+install",
    )),
    ("sensitive_db_write", "database-engineer", (
        r"(?:write|mutate|modify|update|backfill)\s+(?:to\s+)?(?:the\s+)?(?:production|prod|shared)\s+(?:db|database|firestore)",
        r"migrate\s+(?:the\s+)?database",
        r"sensitive\s+(?:db|database)\s+write",
    )),
    ("major_refactor", "software-architect", (
        r"major\s+refactor(?:ing)?",
        r"rewrite\s+(?:the\s+)?(?:architecture|backend|frontend|application|app)",
        r"full\s+rewrite",
        r"replace\s+(?:the\s+)?backend",
        r"migrate\s+(?:the\s+)?framework",
    )),
    ("brand_palette_change", "ui-ux-designer", (
        r"(?:change|replace|update)\s+(?:the\s+)?(?:brand\s+)?(?:color\s+|colour\s+)?palette",
        r"(?:change|replace|update)\s+(?:the\s+)?brand\s+colou?rs?",
        r"brand\s+palette\s+change",
    )),
)

_NEGATION_PREFIX_RE = re.compile(
    r"(?<![a-z])(?:do\s+not|don't|does\s+not|doesn't|cannot|can't|never|without|no|not|avoid|stop|prevent|skip|defer|prohibit|forbid|freeze|block|disable|refuse|unapproved|unauthorized)"
    r"(?:\s+(?:any|the|to|a|an|ever|unauthorized|unapproved|further|new|live|paid|production|automatic|auto|enable|activate|upgrade|add|attach|execute|run|perform|make|allow|permit|start|trigger|push|apply|commit|use|call|send|create|write|modify|update|change|replace|rotate|delete|drop|wipe|destroy|merge|deploy|publish|grant|set|install))*[\s-]*$"
)
_READONLY_SUFFIX_RE = re.compile(
    r"^[\s-]*(?:status|statuses|readiness|health|check|checks|audit|report|reports|log|logs|history|info|eligibility|policy|policies|gate|gates|plan|proposal|review|inspection|inventory|documentation|doc|docs)\b"
)
_READONLY_PREFIX_RE = re.compile(
    r"(?<![a-z])(?:check|inspect|audit|review|verify|report|list|show|display|explain|describe|document|prepare|read-only|only\s+check|only\s+report)\s+(?:the\s+|current\s+|existing\s+|our\s+)*$"
)


def _validate_approval_intents() -> None:
    """Fail loudly at import time if _APPROVAL_INTENTS drifts from the registry."""
    for action, agent_id, patterns in _APPROVAL_INTENTS:
        if action not in ACTION_APPROVAL_MAP:
            raise RuntimeError(f"_APPROVAL_INTENTS action '{action}' missing from ACTION_APPROVAL_MAP")
        spec = AGENT_BY_ID.get(agent_id)
        if spec is None or action not in spec.requires_approval_for:
            raise RuntimeError(f"_APPROVAL_INTENTS ({action}, {agent_id}) drifted from AGENT_BY_ID")
        if not patterns:
            raise RuntimeError(f"_APPROVAL_INTENTS action '{action}' has empty patterns")


_validate_approval_intents()


def _clause_requests_action(text: str, patterns: Sequence[str]) -> bool:
    """Return True if any pattern appears in an affirmative, non-read-only clause."""
    for pat in patterns:
        rx = re.compile(rf"(?<![a-z])(?:{pat})(?![a-z])")
        for m in rx.finditer(text):
            raw_prefix = text[max(0, m.start() - 64):m.start()]
            # Restrict negation/read-only context to the current clause so "do not merge, deploy now" still gates deploy.
            clause_prefix = re.split(r"[,;.\n]|\b(?:but|however|instead|then|and)\b", raw_prefix)[-1]
            suffix = text[m.end():m.end() + 28]
            if _NEGATION_PREFIX_RE.search(clause_prefix):
                continue
            if _READONLY_SUFFIX_RE.search(suffix) and not re.search(r"\b(?:enable|activate|execute|run|perform|force)\b", clause_prefix):
                continue
            if _READONLY_PREFIX_RE.search(clause_prefix) and _READONLY_SUFFIX_RE.search(suffix):
                continue
            return True
    return False


def _approval_stamp(instruction: str, tasks: List[Dict[str, Any]], selected: List[str]) -> None:
    """Stamp requires_approval=True on tasks for owner-gated intents in instruction.

    Registry (`AGENT_BY_ID[agent_id].requires_approval_for`) is authoritative:
    removing an action from the spec prevents stamping. If a matched intent's
    responsible agent is absent from `tasks`, insert a gated task right before
    `independent-auditor` and wire it into the auditor's fan-in `depends_on`.
    `independent-auditor` itself is never stamped.
    """
    text = (instruction or "").lower()
    audit_task = next((t for t in reversed(tasks) if t.get("agent") == "independent-auditor"), None)
    for action, agent_id, patterns in _APPROVAL_INTENTS:
        spec = AGENT_BY_ID.get(agent_id)
        if spec is None or action not in spec.requires_approval_for:
            continue
        if not _clause_requests_action(text, patterns):
            continue
        reason = (
            f"Instruction requests owner-gated action '{action}' "
            f"({agent_id}.requires_approval_for); explicit owner approval required before execution."
        )
        matched_tasks = [t for t in tasks if t.get("agent") == agent_id and t.get("agent") != "independent-auditor"]
        if not matched_tasks:
            key = f"gate_{action}"
            existing_keys = {t["key"] for t in tasks}
            if key in existing_keys:
                key = f"gate_{action}_{len(existing_keys)}"
            new_task: Dict[str, Any] = {
                "key": key,
                "agent": agent_id,
                "title": f"Owner-gated request: {action.replace('_', ' ')}",
                "kind": action,
                "depends_on": [],
                "requires_approval": True,
                "approval_reason": reason,
            }
            if audit_task is not None:
                idx = tasks.index(audit_task)
                tasks.insert(idx, new_task)
                if key not in audit_task["depends_on"]:
                    audit_task["depends_on"].append(key)
            else:
                tasks.append(new_task)
            if agent_id not in selected:
                selected.append(agent_id)
        else:
            for task in matched_tasks:
                task["requires_approval"] = True
                prev = task.get("approval_reason", "")
                if f"'{action}'" not in prev:
                    task["approval_reason"] = f"{prev} | {reason}" if prev else reason


def resolve_task_approval(agent_id: str, task_kind: str) -> tuple[bool, str]:
    """Map registry `requires_approval_for` policy onto a Chief DAG task kind."""
    action = ACTION_APPROVAL_MAP.get((task_kind or "").strip().lower(), "")
    if not action:
        return False, ""
    spec = AGENT_BY_ID.get(agent_id)
    if spec is None:
        # Unknown agent attempting a gated action fails closed.
        return True, f"Unknown agent '{agent_id}' requested approval-gated action '{action}'."
    if action in spec.requires_approval_for or action in AGENT_BY_ID["chief-supervisor"].requires_approval_for:
        return True, f"Registry approval policy requires owner approval for '{action}' ({agent_id})."
    return True, f"Approval-gated action '{action}' requires explicit owner approval."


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
        register_mission_handlers(self)

    @staticmethod
    def approval_policy_report() -> Dict[str, Any]:
        """Expose transparent registry-to-DAG approval mapping for audit and Codex coordination."""
        return {
            "mapped_kinds": dict(ACTION_APPROVAL_MAP),
            "intent_actions": {action: agent_id for action, agent_id, _ in _APPROVAL_INTENTS},
            "agents": {
                aid: list(spec.requires_approval_for)
                for aid, spec in AGENT_BY_ID.items()
                if spec.requires_approval_for
            },
        }

    def register_custom_handler(self, task_kind: str, handler: SpecialistHandler) -> None:
        self._custom_handlers[task_kind] = handler

    def plan_instruction(self, instruction: str, *, categories: Optional[Sequence[str]] = None) -> Dict[str, Any]:
        """Decompose natural-language owner instruction into a minimal specialist DAG."""
        if is_mission_instruction(instruction):
            plan = mission_plan(instruction)
            for t in plan.get("tasks", []):
                if not t.get("requires_approval"):
                    req, reason = resolve_task_approval(t["agent"], t["kind"])
                    if req:
                        t["requires_approval"] = True
                        t["approval_reason"] = reason
            return plan
        text = instruction.lower()
        tasks: List[Dict[str, Any]] = []
        selected: List[str] = ["chief-supervisor"]

        wants_legal = _mentions(text, ("judgment", "judgement", "bail", "फैसल", "निर्णय", "जमानत", "ਫੈਸਲ", "ਜ਼ਮਾਨਤ", "court", "sci", "supreme court", "phhc", "high court", "case law", "statute", "bns", "bnss", "bsa", "ndps", "legal research", "verif", "citation", "upload"))
        wants_security = _mentions(text, ("security", "audit", "secret", "vulnerability", "ssrf", "owasp", "injection", "rules"))
        wants_health = _mentions(text, ("health", "monitor", "uptime", "integration", "status", "check", "backup", "integrity", "link", "progress report", "summary report"))
        wants_dev_explicit = _mentions(text, ("repo", "repository", "architecture", "code", "bug", "fix", "repair", "frontend", "backend", "ui", "ux", "design", "mobile", "iphone", "deploy", "workflow", "ci", "pr", "pull request", "test", "performance", "bundle", "study material", "content", "improve", "refactor", "build", "feature"))
        mentions_website = _mentions(text, ("वेबसाइट", "ਵੈੱਬਸਾਈਟ", "website"))
        wants_dev = wants_dev_explicit or (mentions_website and not (wants_health or wants_security))
        wants_cost = _mentions(text, ("cost", "budget", "quota", "token", "free", "resource", "progress report", "summary report"))
        wants_all = _mentions(text, ("all 21", "full team", "every agent", "complete checkup"))

        if wants_all:
            wants_legal = wants_security = wants_health = wants_dev = wants_cost = True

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
            if wants_all or _mentions(text, ("frontend", "ui", "ux", "design", "mobile", "iphone", "website", "responsive", "accessibility")):
                tasks.append({"key": "fe", "agent": "frontend-dev", "title": "Inspect frontend screens and routes", "kind": "frontend_audit", "depends_on": ["arch"]})
                tasks.append({"key": "ux", "agent": "ui-ux-designer", "title": "Review mobile UX, palette, and accessibility", "kind": "ui_ux_audit", "depends_on": ["fe"]})
                selected.extend(["frontend-dev", "ui-ux-designer"])
            if wants_all or _mentions(text, ("backend", "api", "server", "route", "website")):
                tasks.append({"key": "be", "agent": "backend-dev", "title": "Inspect backend API and handlers", "kind": "backend_audit", "depends_on": ["arch"]})
                selected.append("backend-dev")
            if wants_all or _mentions(text, ("bug", "fix", "repair", "error", "fail", "crash", "diagnos", "triage")):
                tasks.append({"key": "dbg", "agent": "debugging-repair", "title": "Triage recent errors and failed tasks", "kind": "bug_triage", "depends_on": []})
                selected.append("debugging-repair")
            if wants_all or _mentions(text, ("deploy", "devops", "workflow", "ci", "release", "pr", "pull request", "github actions")):
                tasks.append({"key": "devops", "agent": "devops-deployment", "title": "Check CI workflows and release readiness", "kind": "devops_readiness", "depends_on": []})
                selected.append("devops-deployment")

        if wants_security:
            tasks.append({"key": "sec", "agent": "cybersecurity", "title": "Static security & secret-leak scan", "kind": "security_scan", "depends_on": []})
            tasks.append({"key": "db", "agent": "database-engineer", "title": "SQLite & audit-chain integrity check", "kind": "db_integrity", "depends_on": []})
            selected.extend(["cybersecurity", "database-engineer"])

        if wants_legal:
            month = datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%Y-%m") if _mentions(text, ("this month", "current month", "ਇਸ ਮਹੀਨੇ")) else None
            tasks.append({"key": "sci", "agent": "sci-research", "title": "Discover public Supreme Court judgment candidates", "kind": "discover_sci", "depends_on": [],
                          "input": {"stage": 4, **({"month": month} if month else {}), "criminal_only": _mentions(text, ("criminal", "bail", "crl", "जमानत", "ਜ਼ਮਾਨਤ"))}})
            tasks.append({"key": "phhc", "agent": "phhc-research", "title": "Probe P&H High Court reachability", "kind": "probe_source", "input": {"source_code": "PHHC"}, "depends_on": []})
            tasks.append({"key": "jver", "agent": "judgment-verifier", "title": "Verify staged judgment PDFs and hashes", "kind": "verify_staged_judgments", "depends_on": ["sci"],
                          "input": {"month": month} if month else {}})
            tasks.append({"key": "stat", "agent": "statutory-research", "title": "Review referenced statutes and provisions", "kind": "statutory_inventory", "depends_on": []})
            tasks.append({"key": "rag", "agent": "rag-engineer", "title": "Verify hybrid legal search index", "kind": "rag_status", "depends_on": ["sci", "jver"]})
            selected.extend(["sci-research", "phhc-research", "judgment-verifier", "statutory-research", "rag-engineer"])

        if wants_health:
            tasks.append({"key": "int", "agent": "website-monitor", "title": "Check live integration statuses", "kind": "check_integrations", "depends_on": []})
            tasks.append({"key": "fsint", "agent": "fullstack-integrator", "title": "Check end-to-end integration wiring", "kind": "fullstack_check", "depends_on": []})
            selected.extend(["website-monitor", "fullstack-integrator"])
            if "database-engineer" not in selected and _mentions(text, ("health", "progress report", "summary report", "backup", "integrity")):
                tasks.append({"key": "db", "agent": "database-engineer", "title": "SQLite & audit-chain integrity check", "kind": "db_integrity", "depends_on": []})
                selected.append("database-engineer")
            if "debugging-repair" not in selected and _mentions(text, ("progress report", "summary report")):
                tasks.append({"key": "dbg", "agent": "debugging-repair", "title": "Triage recent errors and failed tasks", "kind": "bug_triage", "depends_on": []})
                selected.append("debugging-repair")

        if ("route" in text or "broken link" in text) and "route_inventory" not in [t["kind"] for t in tasks]:
            tasks.append({"key": "routes", "agent": "website-monitor", "title": "Inventory V5 routes and broken references", "kind": "route_inventory", "depends_on": []})
            if "website-monitor" not in selected:
                selected.append("website-monitor")
        if wants_all or _mentions(text, ("study material", "content inventory", "duplicate content", "lesson", "notes")):
            tasks.append({"key": "content", "agent": "legal-content", "title": "Inventory study material and exact duplicates", "kind": "content_inventory", "depends_on": []})
            selected.append("legal-content")

        if wants_cost:
            tasks.append({"key": "cost", "agent": "resource-cost-manager", "title": "Audit ₹0 budget and quota ledger", "kind": "cost_audit", "depends_on": []})
            selected.append("resource-cost-manager")

        # Always finish with Independent Auditor reviewing all upstream task outputs.
        upstream_keys = [t["key"] for t in tasks]
        tasks.append({"key": "audit", "agent": "independent-auditor", "title": "Independent audit and verification", "kind": "independent_audit", "depends_on": upstream_keys})
        selected.append("independent-auditor")

        # Enforce registry-to-DAG approval mapping on every planned task, both by
        # task kind and by affirmative owner-gated instruction intent.
        for t in tasks:
            if not t.get("requires_approval"):
                req, reason = resolve_task_approval(t["agent"], t["kind"])
                if req:
                    t["requires_approval"] = True
                    t["approval_reason"] = reason
        _approval_stamp(instruction, tasks, selected)

        return {
            "instruction": redact_secrets(instruction),
            "selected_agents": list(dict.fromkeys(selected)),
            "tasks": tasks,
        }

    async def _select_plan(self, instruction: str, run_id: str) -> tuple[Dict[str, Any], str, str]:
        """Allow a configured free model to choose only validated read-only DAG templates."""
        fallback = self.plan_instruction(instruction)
        if is_mission_instruction(instruction):
            return fallback, "deterministic_mission_catalog", "Catalog mission: deterministic local tools only, no model call."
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
        control = self.db.get_control_mode()
        mode = control["mode"]
        if mode != "running":
            return {"ok": False, "status": mode, "error": f"Execution blocked because system mode is '{mode}'."}

        run_id = new_id("run")
        plan, planning_source, llm_plan_note = await self._select_plan(instruction, run_id)
        if not self.queue.admit_supervised_run(
            run_id=run_id, instruction=instruction, initiated_by=initiated_by, source=source,
            plan=plan, planning_source=planning_source, llm_note=llm_plan_note,
            control_stamp=control["updated_at"],
        ):
            return {"ok": False, "status": "planning_interrupted",
                    "error": "Execution control changed during planning; submit a new instruction."}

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
        selected = json.loads(row["selected_agents_json"])
        # Older checkpoints may predate atomic admission. Never execute an
        # incomplete recovered plan or silently replan it with different tools.
        tasks = self.queue.list_tasks(parent_id=run_id, limit=len(AGENT_BY_ID) + 1)
        assigned = [t["assigned_agent"] for t in tasks]
        auditors = [t for t in tasks if t["assigned_agent"] == "independent-auditor"]
        if (not isinstance(selected, list) or len(assigned) != len(set(assigned))
                or set(assigned) != set(selected) - {"chief-supervisor"}
                or len(auditors) != 1 or auditors[0]["input"].get("kind") != "independent_audit"
                or set(auditors[0]["depends_on"]) != {t["id"] for t in tasks if t != auditors[0]}):
            return {"ok": False, "run_id": run_id, "status": "plan_incomplete",
                    "error": "Persisted mission is incomplete; inspect the checkpoint before submitting new work."}
        return await self._finish_run(run_id, selected, previous_report.get("llm_note", ""), row["goal"], previous_report.get("planning_source", "rule_based"))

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
        report["reply"] = mission_reply(report)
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

    @staticmethod
    def _recommended_repair(agent_id: str, error: str) -> str:
        low = error.lower()
        if "no such file or directory: 'gh'" in low or "gh cli not installed" in low:
            return "Install the gh CLI in this runtime or guard remote gh subprocess calls with shutil.which('gh')."
        if any(p in low for p in ("target repository not found", "target repo unavailable", "not checked out", "not cloned locally", "not connected locally")):
            return "Verify Criminal Law V5 repository access and checkout path (never substitute V4)."
        if "403" in low or "not accessible by integration" in low:
            return "Grant narrow repository read/PR access to ishadarinag3-png/crimimal-law-updation-v5-antigravity."
        if "budget" in low or "quota" in low or "execution control" in low:
            return "Verify free-tier quota evidence and obtain owner authorization before provisioning budget authority."
        if "no eligible model" in low or "gemini" in low:
            return "Configure a verified free-tier LLM key and confirm eligible model availability."
        if "test inventory only" in low:
            return "Run the target repository test suite inside an isolated CI runner before marking QA passed."
        if "inspect individual integration status" in low or "degraded/unconfigured integrations" in low:
            return "Review the degraded or unconfigured integration IDs listed above (e.g., missing gh CLI, target repo checkout, hosting URL, or Telegram token)."
        return f"Inspect the error recorded by {AGENT_BY_ID[agent_id].name if agent_id in AGENT_BY_ID else agent_id} before retrying dependents."

    @classmethod
    def build_failure_diagnostics(cls, tasks: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
        """Trace blocked tasks transitively to their original failing upstream agent(s)."""
        by_id = {t["id"]: t for t in tasks if t.get("id")}
        dependents_map: Dict[str, List[str]] = {tid: [] for tid in by_id}
        for t in tasks:
            tid = t.get("id")
            for dep in (t.get("depends_on") or []):
                if dep in dependents_map and tid:
                    dependents_map[dep].append(tid)

        root_tasks: List[Dict[str, Any]] = []
        for t in tasks:
            if t.get("status") != "failed":
                continue
            deps = [by_id[d] for d in (t.get("depends_on") or []) if d in by_id]
            if any(d.get("status") in {"failed", "blocked", "cancelled"} for d in deps):
                continue
            root_tasks.append(t)

        root_failures: List[Dict[str, Any]] = []
        for rt in root_tasks:
            rid = rt["id"]
            seen = set()
            stack = list(dependents_map.get(rid, []))
            affected: List[Dict[str, str]] = []
            while stack:
                cur_id = stack.pop(0)
                if cur_id in seen:
                    continue
                seen.add(cur_id)
                cur = by_id.get(cur_id)
                if cur and cur.get("status") == "blocked":
                    agent_id = cur.get("agent") or cur.get("assigned_agent") or ""
                    affected.append({
                        "task_id": cur_id,
                        "agent": agent_id,
                        "agent_name": AGENT_BY_ID[agent_id].name if agent_id in AGENT_BY_ID else agent_id,
                        "title": str(cur.get("title") or ""),
                    })
                    stack.extend(dependents_map.get(cur_id, []))
            agent_id = rt.get("agent") or rt.get("assigned_agent") or ""
            err = redact_secrets(str(rt.get("error") or rt.get("error_message") or "Task failed without recorded error message."))
            root_failures.append({
                "task_id": rid,
                "agent": agent_id,
                "agent_name": AGENT_BY_ID[agent_id].name if agent_id in AGENT_BY_ID else agent_id,
                "title": str(rt.get("title") or ""),
                "error": err,
                "attempts": int(rt.get("attempts") or 0),
                "affected_dependents": affected,
                "recommended_repair": cls._recommended_repair(agent_id, err),
            })

        blocked_count = sum(1 for t in tasks if t.get("status") == "blocked")
        return {
            "root_failure_count": len(root_failures),
            "blocked_count": blocked_count,
            "root_failures": root_failures,
        }

    def _summarize_parent(self, parent_id: str) -> Dict[str, Any]:
        tasks = self.queue.list_tasks(parent_id=parent_id, limit=200)
        counts = {"completed": 0, "failed": 0, "blocked": 0, "pending": 0, "queued": 0, "running": 0, "awaiting_approval": 0, "paused": 0, "cancelled": 0}
        for t in tasks:
            s = t["status"]
            if s in counts:
                counts[s] += 1
        serialized = [
            {
                "id": t["id"],
                "title": t["title"],
                "agent": t["assigned_agent"],
                "status": t["status"],
                "attempts": t["attempts"],
                "depends_on": t.get("depends_on") or [],
                "error": t["error_message"],
                "result": t["result"],
            }
            for t in tasks
        ]
        diagnostics = self.build_failure_diagnostics(serialized)
        return {
            "total_tasks": len(tasks),
            "completed": counts["completed"],
            "failed": counts["failed"],
            "blocked": counts["blocked"],
            "pending": counts["pending"] + counts["queued"] + counts["awaiting_approval"] + counts["paused"],
            "running": counts["running"],
            "cancelled": counts["cancelled"],
            "diagnostics": diagnostics,
            "tasks": serialized,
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
        claim = self.queue.claim_supervised(task_id, agent_id, lease_seconds=max(60, task["timeout_seconds"]))
        if claim is None:
            return
        task = {**claim["task"], "dependency_evidence": claim["evidence"]}
        if not self.queue.prepare_supervised(task_id, agent_id, claim):
            return
        started = time.monotonic()
        try:
            result = await asyncio.wait_for(self._dispatch_tool(task), timeout=float(task["timeout_seconds"]))
        except Exception as exc:
            # Only tool exceptions are classified as tool failures. A failed
            # commit is uncertain persistence, never a second outcome.
            status = self.queue.finish_supervised(task_id, agent_id, claim, {"ok": False},
                                                  error=redact_secrets(str(exc)))
        else:
            if not isinstance(result, dict) or result.get("ok") is not True:
                evidence = result if isinstance(result, dict) else {"error": "Tool returned a non-object result."}
                err = str(evidence.get("error") or "Specialist tool did not report a successful result.")
                status = self.queue.finish_supervised(task_id, agent_id, claim, evidence,
                    error=err, retryable=evidence.get("retryable") is not False)
            else:
                status = self.queue.finish_supervised(task_id, agent_id, claim, result)
        if status is not None:
            self._update_agent_metrics(agent_id, status == "completed",
                                       (time.monotonic() - started) * 1000.0)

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

        if kind == "route_inventory":
            if not self.dev.is_available():
                return {"ok": False, "error": "Target repo not cloned locally."}
            return await asyncio.to_thread(route_inventory, self.dev.repo_path)

        if kind == "content_inventory":
            if not self.dev.is_available():
                return {"ok": False, "error": "Target repo not cloned locally."}
            return await asyncio.to_thread(content_inventory, self.dev.repo_path)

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
            kwargs = {"month": inp["month"]} if inp.get("month") else {}
            found = await asyncio.to_thread(self.legal.discover_sci_recent, 20 if inp.get("stage") else 10, **kwargs)
            if inp.get("stage") and found.get("ok"):
                found["staged"] = await asyncio.to_thread(
                    self.legal.stage_listed, found["candidates"], int(inp["stage"]), bool(inp.get("criminal_only")))
                if not any(s["ok"] for s in found["staged"]):
                    return {**found, "ok": False, "error": "No official judgment PDF could be downloaded."}
            return found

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
            ok_set = {"connected", "ready", "verified_read_only", "configured"}
            degraded = [f"{k}={v}" for k, v in statuses.items() if v not in ok_set]
            return {
                "ok": bool(checks) and not degraded,
                "retryable": False,
                "count": len(checks),
                "statuses": statuses,
                "degraded": degraded,
                "error": "" if not degraded else f"Degraded/unconfigured integrations: {', '.join(degraded)}",
            }

        if kind == "cost_audit":
            usage = self.router.daily_usage()
            return {"ok": usage["estimated_cost_inr"] <= self.settings.monthly_budget_inr, **usage}

        if kind == "frontend_audit":
            if not self.dev.is_available():
                return {"ok": False, "retryable": False, "target_repo_available": False, "error": f"Target repository {self.settings.target_repo} is not connected locally yet (grant GitHub access to audit frontend files)."}
            fe_files = [
                str(p.relative_to(self.dev.repo_path))
                for p in self.dev.repo_path.rglob("*")
                if p.is_file() and p.suffix.lower() in {".tsx", ".jsx", ".css", ".html"} and "node_modules" not in p.parts
            ][:60]
            return {"ok": True, "frontend_files_found": len(fe_files), "sample_files": fe_files[:12]}

        if kind == "backend_audit":
            if not self.dev.is_available():
                return {"ok": False, "retryable": False, "target_repo_available": False, "error": f"Target repository {self.settings.target_repo} is not connected locally yet (grant GitHub access to audit backend files)."}
            be_files = [
                str(p.relative_to(self.dev.repo_path))
                for p in self.dev.repo_path.rglob("*")
                if p.is_file() and ("api" in p.parts or p.name.startswith("route.") or p.suffix.lower() in {".py", ".ts"}) and "node_modules" not in p.parts
            ][:60]
            return {"ok": True, "backend_files_found": len(be_files), "sample_files": be_files[:12]}

        if kind == "ui_ux_audit":
            if not self.dev.is_available():
                return {"ok": False, "retryable": False, "target_repo_available": False, "error": f"Target repository {self.settings.target_repo} is not connected locally yet (grant GitHub access to audit UI/UX)."}
            css_files = [p for p in self.dev.repo_path.rglob("*.css") if "node_modules" not in p.parts][:20]
            has_viewport = any(
                "viewport" in p.read_text(encoding="utf-8", errors="ignore").lower()
                for p in list(self.dev.repo_path.rglob("*.html"))[:10] + list(self.dev.repo_path.rglob("layout.tsx"))[:5]
                if "node_modules" not in p.parts
            )
            return {"ok": True, "stylesheets_found": len(css_files), "viewport_meta_detected": has_viewport}

        if kind == "fullstack_check":
            checks = self.integrations.list_saved()
            if not checks:
                checks = await asyncio.to_thread(self.integrations.check_all)
            connected = [c["integration_id"] for c in checks if c.get("status") in {"connected", "ready", "verified_read_only", "configured"}]
            attention = [c["integration_id"] for c in checks if c["integration_id"] not in connected]
            return {
                "ok": len(connected) > 0,
                "connected_count": len(connected),
                "attention_needed": attention,
                "total_checked": len(checks),
            }

        if kind == "bug_triage":
            failed_tasks = self.db.query_all(
                "SELECT id, title, assigned_agent, status, error_message FROM tasks WHERE status IN ('failed', 'blocked') ORDER BY updated_at DESC LIMIT 10"
            )
            recent_errs = self.db.query_all(
                "SELECT event_type, agent_id, summary, created_at FROM execution_events WHERE event_type LIKE '%fail%' OR event_type LIKE '%error%' OR event_type LIKE '%blocked%' ORDER BY seq DESC LIMIT 10"
            )
            return {
                "ok": True,
                "open_failed_or_blocked_tasks": len(failed_tasks),
                "recent_error_events": len(recent_errs),
                "items": [{"title": t["title"], "agent": t["assigned_agent"], "status": t["status"]} for t in failed_tasks[:5]],
            }

        if kind == "verify_staged_judgments":
            sql = "SELECT id, case_title FROM judgments WHERE is_sample = 0 AND lifecycle_status IN ('downloaded', 'pending_verification')"
            params = ()
            if inp.get("month"):
                sql += " AND decision_date LIKE ?"
                params = (str(inp["month"]) + "-%",)
            pending = self.db.query_all(sql + " ORDER BY updated_at DESC LIMIT 5", params)
            results = []
            for row in pending:
                vr = await asyncio.to_thread(self.legal.verify_judgment, row["id"])
                results.append({
                    "id": row["id"],
                    "title": row["case_title"],
                    "status": vr.get("status", "unknown"),
                    "local_integrity_ok": bool(vr.get("local_integrity_ok", vr.get("integrity_ok", False))),
                    **self.legal.provenance(row["id"]),
                })
            return {"ok": True, "checked_count": len(results), "results": results,
                    "integrity_passed_count": sum(r["local_integrity_ok"] for r in results),
                    "authenticity_confirmed_count": sum(r["authenticity_confirmed"] is True for r in results),
                    "published_count": 0, "publication_performed": False}

        if kind == "statutory_inventory":
            rows = self.db.query_all("SELECT statutes_json, is_sample FROM judgments LIMIT 200")
            counts: Dict[str, int] = {}
            sample_count = 0
            for r in rows:
                if r.get("is_sample"):
                    sample_count += 1
                try:
                    sts = json.loads(r.get("statutes_json") or "[]")
                except Exception:
                    sts = []
                for st in sts:
                    name = str(st).strip()
                    if name:
                        counts[name] = counts.get(name, 0) + 1
            top = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:15]
            return {"ok": True, "unique_statutes": len(counts), "sample_records_preserved": sample_count, "top_statutes": [{"name": k, "count": v} for k, v in top]}

        if kind == "devops_readiness":
            from pathlib import Path as _Path
            lex_wf_dir = _Path(__file__).resolve().parent.parent / ".github" / "workflows"
            if not lex_wf_dir.is_dir():
                lex_wf_dir = self.settings.data_dir.parent / ".github" / "workflows"
            if not lex_wf_dir.is_dir():
                lex_wf_dir = self.dev.repo_path.parent / "lexagent-ai" / ".github" / "workflows"
            lex_wfs = sorted(p.name for p in lex_wf_dir.glob("*.y*ml")) if lex_wf_dir.is_dir() else []
            target_wf_dir = self.dev.repo_path / ".github" / "workflows"
            target_wfs = sorted(p.name for p in target_wf_dir.glob("*.y*ml")) if self.dev.is_available() and target_wf_dir.is_dir() else []
            return {
                "ok": bool(self.dev.is_available() or lex_wfs),
                "retryable": False,
                "target_repo_available": self.dev.is_available(),
                "target_workflows": target_wfs,
                "lexagent_workflows": lex_wfs,
                "error": "" if self.dev.is_available() else f"Target repository {self.settings.target_repo} is not connected locally; LexAgent workflows inspected only.",
            }

        if kind == "independent_audit":
            siblings = self.queue.list_tasks(parent_id=task.get("parent_id"), limit=100)
            failed = [s["title"] for s in siblings if s["id"] != task["id"] and (s["status"] != "completed" or s["result"].get("ok") is not True)]
            chain = self.db.verify_event_chain()
            # The auditor sees the same durable negative/positive handoff
            # receipts as other specialists; they are evidence, not authority.
            handoffs = task.get("dependency_evidence", [])
            evidence_ok = all(h["result_ok"] and h["status"] == "completed" for h in handoffs)
            verdict = "approved" if (not failed and evidence_ok and chain["ok"]) else "issues_flagged"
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
