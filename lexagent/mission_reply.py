"""Plain-language result of a local Chief mission, built only from recorded task results."""
from typing import Any, Dict

from lexagent.agents import AGENT_BY_ID


def mission_reply(report: Dict[str, Any]) -> str:
    status = str(report.get("status", "unknown")).replace("_", " ")
    lines = [f"Mission {status}: {report.get('completed', 0)} of {report.get('total_tasks', 0)} specialist tasks succeeded."]
    diag = report.get("diagnostics") or {}
    root_failures = diag.get("root_failures") or []
    if root_failures:
        for rf in root_failures:
            agent_name = AGENT_BY_ID[rf["agent"]].name if rf.get("agent") in AGENT_BY_ID else str(rf.get("agent_name") or rf.get("agent") or "Agent")
            why = " ".join(str(rf.get("error") or "unknown error").split())[:180]
            lines.append(f"• Root cause — {agent_name} ({rf.get('title', 'task')}): {why}")
            deps = rf.get("affected_dependents") or []
            if deps:
                dep_names = ", ".join(
                    AGENT_BY_ID[d["agent"]].name if d.get("agent") in AGENT_BY_ID else str(d.get("agent_name") or d.get("agent"))
                    for d in deps
                )
                lines.append(f"  ↳ Blocked dependent task(s) ({len(deps)}): {dep_names}")
            if rf.get("recommended_repair"):
                lines.append(f"  ↳ Recommended repair: {rf['recommended_repair']}")
    else:
        tasks = report.get("tasks") or []
        for task in tasks:
            if task["status"] in {"failed", "blocked"}:
                why = " ".join(str(task.get("error") or "waiting on an earlier task that did not succeed").split())[:140]
                lines.append(f"• {AGENT_BY_ID[task['agent']].name} {task['status']}: {why}")
    results = [t.get("result") or {} for t in (report.get("tasks") or [])]
    for item in (s for r in results for s in r.get("staged") or [] if s.get("ok")):
        lines.append(f"• Downloaded, authenticity NOT confirmed: {item['listing'][:90]} ({item['decision_date']})"
                     + (" — mentions bail" if item.get("mentions_bail") else ""))
    for result in results:
        if result.get("pr_url"):
            lines.append(f"• Draft pull request for your approval: {result['pr_url']}")
    return "\n".join(lines)
