"""Plain-language result of a local Chief mission, built only from recorded task results."""
from typing import Any, Dict

from lexagent.agents import AGENT_BY_ID


def mission_reply(report: Dict[str, Any]) -> str:
    status = str(report.get("status", "unknown")).replace("_", " ")
    lines = [f"Mission {status}: {report.get('completed', 0)} of {report.get('total_tasks', 0)} specialist tasks succeeded."]
    tasks = report.get("tasks") or []
    for task in tasks:
        if task["status"] in {"failed", "blocked"}:
            why = " ".join(str(task.get("error") or "waiting on an earlier task that did not succeed").split())[:140]
            lines.append(f"• {AGENT_BY_ID[task['agent']].name} {task['status']}: {why}")
    results = [t.get("result") or {} for t in tasks]
    for item in (s for r in results for s in r.get("staged") or [] if s.get("ok")):
        lines.append(f"• Downloaded, authenticity NOT confirmed: {item['listing'][:90]} ({item['decision_date']})"
                     + (" — mentions bail" if item.get("mentions_bail") else ""))
    for result in results:
        if result.get("pr_url"):
            lines.append(f"• Draft pull request for your approval: {result['pr_url']}")
    return "\n".join(lines)
