"""Worker report for places anyone can read: this repository's Actions logs and artifacts are public."""
from datetime import datetime
import math
import re
from typing import Any, Dict, Optional

from lexagent.security import SECRET_PATTERNS

_ID_RE = re.compile(r"[A-Za-z0-9_.:/-]{1,120}")
_ISO_TS_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?")

_RUN_BOOL = ("ok",)
_RUN_ID = ("status", "run_id", "mode", "worker_id")
_RUN_ID_LIST = ("selected_agents", "completed_keys", "models_used")
_RUN_INT = (
    "live_llm_ok",
    "deterministic_only",
    "failed_count",
    "tokens_in",
    "tokens_out",
    "billed_minutes_estimate",
)
_RUN_NUM = ("estimated_cost_inr",)

_AGENT_ID = ("agent_id", "inference_type", "model")
_AGENT_BOOL = ("ok",)
_AGENT_INT = ("tokens_in", "tokens_out")
_AGENT_NUM = ("latency_ms",)


def _safe_id(value: Any) -> Optional[str]:
    if type(value) is not str:
        return None
    if not _ID_RE.fullmatch(value) or "://" in value:
        return None
    if any(pat.search(value) for pat in SECRET_PATTERNS):
        return None
    return value


def _safe_int(value: Any) -> Optional[int]:
    return value if type(value) is int and value >= 0 else None


def _safe_num(value: Any) -> Optional[int | float]:
    if type(value) is int or type(value) is float:
        return value if math.isfinite(value) and value >= 0 else None
    return None


def _safe_iso_timestamp(value: Any) -> Optional[str]:
    if type(value) is not str or not _ISO_TS_RE.fullmatch(value):
        return None
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return None
    return value


def _copy_fields(src: Dict[str, Any], *, bools=(), ids=(), id_lists=(), ints=(), nums=()) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key in bools:
        if key in src and type(src[key]) is bool:
            out[key] = src[key]
    for key in ids:
        if key in src:
            cleaned = _safe_id(src[key])
            if cleaned is not None:
                out[key] = cleaned
    for key in id_lists:
        if key in src and isinstance(src[key], list):
            out[key] = [cleaned for item in src[key] if (cleaned := _safe_id(item)) is not None]
    for key in ints:
        if key in src:
            cleaned = _safe_int(src[key])
            if cleaned is not None:
                out[key] = cleaned
    for key in nums:
        if key in src:
            cleaned = _safe_num(src[key])
            if cleaned is not None:
                out[key] = cleaned
    return out


def public_report(report: Dict[str, Any]) -> Dict[str, Any]:
    """Keep validated counters and outcomes; drop free-form text, secrets, URLs, and private website content."""
    if not isinstance(report, dict):
        return {}
    out = _copy_fields(
        report,
        bools=_RUN_BOOL,
        ids=_RUN_ID,
        id_lists=_RUN_ID_LIST,
        ints=_RUN_INT,
        nums=_RUN_NUM,
    )
    if "completed_at" in report:
        ts = _safe_iso_timestamp(report["completed_at"])
        if ts is not None:
            out["completed_at"] = ts
    if report.get("error"):
        out["has_error"] = True
    if "agent_outputs" in report and isinstance(report["agent_outputs"], list):
        agents = []
        for entry in report["agent_outputs"]:
            if not isinstance(entry, dict):
                continue
            item = _copy_fields(
                entry,
                bools=_AGENT_BOOL,
                ids=_AGENT_ID,
                ints=_AGENT_INT,
                nums=_AGENT_NUM,
            )
            raw_tools = entry.get("tool_calls")
            tools = []
            if isinstance(raw_tools, list):
                for call in raw_tools:
                    if not isinstance(call, dict):
                        continue
                    tool_name = _safe_id(call.get("tool"))
                    if tool_name is None:
                        continue
                    tc: Dict[str, Any] = {"tool": tool_name}
                    if type(call.get("ok")) is bool:
                        tc["ok"] = call["ok"]
                    tools.append(tc)
            item["tool_calls"] = tools
            agents.append(item)
        out["agent_outputs"] = agents
    return out
